"""
AI features backed by the Claude API: ATS analysis, cover letters and
extraction of job details from postings.

Every request goes through _send, the one place that knows the model, the
request options and how API failures are reported.
"""

import http.client
import ipaddress
import socket
import urllib.error
import urllib.request
from functools import lru_cache
from html.parser import HTMLParser
from typing import Any, TypeVar
from urllib.parse import urlparse

import anthropic
from pydantic import BaseModel, Field

from . import rate_limit, user_settings
from .config import ANTHROPIC_MODEL, SUPPORTED_MODELS

# Thinking is always on for current models and counts toward max_tokens, so the
# limit must leave room for it on top of the reply.
MAX_TOKENS = 16000

# If the model's safety classifiers decline a request, let the API retry it on
# its default fallback model instead of failing the call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Upper bound on the page text sent for extraction (roughly 50k tokens). Larger
# pages are rejected rather than silently cut, which could drop the posting.
MAX_PAGE_CHARS = 200_000

# Upper bound on the bytes downloaded for one page, read before any parsing.
MAX_PAGE_BYTES = 5 * 1024 * 1024

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
)


ResultT = TypeVar("ResultT", bound=BaseModel)


class AIServiceError(Exception):
    """An AI request could not be completed. `status_code` is the HTTP status to report."""

    status_code = 502


class AINotConfiguredError(AIServiceError):
    """No Claude API credentials are available."""

    status_code = 503


class AIRateLimitedError(AIServiceError):
    """Too many requests to Anthropic recently. `retry_after` is in whole seconds."""

    status_code = 429

    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


class InvalidAPIKeyError(AIServiceError):
    """Anthropic rejected an API key the user entered."""

    status_code = 400


class JobPageError(Exception):
    """A job posting URL could not be read."""


# ==================== STRUCTURED RESULTS ====================
# The API constrains its reply to these schemas, so results never need
# hand-parsing. Fields without a default are always present in the reply.


class ATSAnalysis(BaseModel):
    score: int = Field(description="ATS compatibility score from 0 to 100")
    missing_keywords: list[str] = Field(
        description="Keywords from the job description that the resume lacks"
    )
    suggestions: list[str] = Field(
        description="Specific changes that would improve the resume for this role"
    )
    summary: str = Field(description="Two or three sentences summarising the match")


class JobDetails(BaseModel):
    company: str | None = Field(description="Company name, or null if not stated")
    position: str | None = Field(description="Job title exactly as posted, or null")
    location: str | None = Field(
        description="Location, including Remote or Hybrid when stated, or null"
    )
    salary_min: int | None = Field(description="Minimum salary as a whole number, or null")
    salary_max: int | None = Field(
        description="Maximum salary as a whole number (the minimum if only one is given), or null"
    )


class JobPosting(JobDetails):
    job_description: str | None = Field(
        description=(
            "The complete job description as posted: responsibilities, requirements and "
            "benefits, without site navigation or unrelated page content. Null if absent."
        )
    )


# ==================== CLIENT ====================


@lru_cache(maxsize=1)
def _client_with(api_key: str | None) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()


def _client() -> anthropic.Anthropic:
    """
    The shared API client.

    It uses the key saved in Settings, or else the credentials the SDK finds in
    the environment (ANTHROPIC_API_KEY, from .env or the shell).
    """
    return _client_with(user_settings.saved_api_key())


def has_credentials() -> bool:
    """Whether Claude API credentials are available."""
    client = _client()
    return bool(client.api_key or client.auth_token or client.credentials)


def model_problem() -> str | None:
    """Why the configured model cannot be used, naming the setting to change, or None."""
    if ANTHROPIC_MODEL in SUPPORTED_MODELS:
        return None
    return (
        f"The AI features are off because ANTHROPIC_MODEL is set to {ANTHROPIC_MODEL!r}, "
        f"which JobTrack does not support. Set ANTHROPIC_MODEL to one of "
        f"{', '.join(SUPPORTED_MODELS)}, or remove it to use {SUPPORTED_MODELS[0]}."
    )


# What keeps the AI features off, as reported by setup_problem_code(). The
# frontend words the missing key itself; any other problem it shows as sent.
NO_KEY = "no_key"
UNSUPPORTED_MODEL = "unsupported_model"


def setup_problem_code() -> str | None:
    """
    What keeps the AI features off (NO_KEY or UNSUPPORTED_MODEL), or None if nothing.

    The model is checked first: adding a key would not help if the model is wrong.
    """
    if model_problem():
        return UNSUPPORTED_MODEL
    if not has_credentials():
        return NO_KEY
    return None


def setup_problem() -> str | None:
    """Why the AI features cannot be used, in words the user can act on, or None."""
    code = setup_problem_code()
    if code == UNSUPPORTED_MODEL:
        return model_problem()
    if code == NO_KEY:
        return "AI features are not set up yet. Add your Anthropic API key in Settings."
    return None


def is_configured() -> bool:
    """Whether the AI features can be used: credentials are available and the model is supported."""
    return setup_problem() is None


def credentials_source() -> str | None:
    """Where the credentials in use come from: "app" (Settings), "environment" or None."""
    if user_settings.saved_api_key():
        return "app"
    return "environment" if has_credentials() else None


def _rate_limited(wait: float) -> AIRateLimitedError:
    seconds, message = rate_limit.describe_wait(rate_limit.ai_limiter, wait)
    return AIRateLimitedError(message, retry_after=seconds)


def _count_request_to_anthropic() -> None:
    """
    Count one request toward the AI rate limit, or raise AIRateLimitedError.

    Called right before a request is sent, after every check that could
    refuse it, so that refused and invalid requests never use up the limit.
    """
    wait = rate_limit.ai_limiter.try_acquire()
    if wait is not None:
        raise _rate_limited(wait)


def _refuse_if_rate_limited() -> None:
    """
    Raise AIRateLimitedError if the AI limit is already reached, counting nothing.

    For work done before a request to Anthropic (downloading a job page), so
    a client looping past the limit cannot keep the app fetching pages.
    """
    wait = rate_limit.ai_limiter.wait_time()
    if wait is not None:
        raise _rate_limited(wait)


def check_api_key(api_key: str) -> bool:
    """
    Ask Anthropic whether an API key works, without spending tokens.

    Returns True if the key was accepted and False if it could not be checked
    (no connection, service error). Raises InvalidAPIKeyError if it was rejected,
    and AIRateLimitedError if too many AI requests were made recently.
    """
    _count_request_to_anthropic()
    try:
        anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=15).models.list(limit=1)
    except anthropic.AuthenticationError as e:
        raise InvalidAPIKeyError(
            "Anthropic did not accept this API key. Check that you copied all of it."
        ) from e
    except (anthropic.APIConnectionError, anthropic.APIStatusError):
        return False
    return True


def _send(*, system: str, content: str, effort: str, output_format: type[BaseModel] | None = None):
    """
    Send one request and return the response, translating failures to AIServiceError.

    With `output_format`, the reply is constrained to that schema and parsed.
    """
    if problem := setup_problem():
        raise AINotConfiguredError(problem)
    _count_request_to_anthropic()

    messages = _client().beta.messages
    request: dict[str, Any] = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": MAX_TOKENS,
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
        "output_config": {"effort": effort},
        "system": system,
        "messages": [{"role": "user", "content": content}],
    }
    try:
        if output_format is None:
            response = messages.create(**request)
        else:
            response = messages.parse(output_format=output_format, **request)
    except anthropic.AuthenticationError as e:
        raise AIServiceError(
            "Anthropic did not accept the API key. Check the key in Settings."
        ) from e
    except anthropic.RateLimitError as e:
        raise AIServiceError("The Claude API rate limit was reached. Try again shortly.") from e
    except anthropic.APIStatusError as e:
        raise AIServiceError(f"The Claude API returned an error: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIServiceError("Could not reach the Claude API. Check your connection.") from e

    if response.stop_reason == "refusal":
        raise AIServiceError("The AI model declined this request.")
    if response.stop_reason == "max_tokens":
        raise AIServiceError("The AI response was cut off before it finished. Try again.")
    return response


def _ask_for_text(**request: Any) -> str:
    response = _send(**request)
    return "".join(block.text for block in response.content if block.type == "text").strip()


def _ask_for(output_format: type[ResultT], **request: Any) -> ResultT:
    response = _send(output_format=output_format, **request)
    if response.parsed_output is None:
        raise AIServiceError("The AI response could not be read. Try again.")
    return response.parsed_output


# ==================== FEATURES ====================


def analyze_resume_ats(resume_text: str, job_description: str) -> dict:
    """Analyze a resume against a job description for ATS compatibility."""
    analysis = _ask_for(
        ATSAnalysis,
        system=(
            "You are an expert in Applicant Tracking Systems (ATS) and a career coach. "
            "Compare the candidate's resume with the job description. Score how well an ATS "
            "would match them, list the job description's keywords the resume is missing, "
            "and suggest specific improvements to the resume for this role. Base everything "
            "on the two documents only."
        ),
        content=(
            f"<resume>\n{resume_text}\n</resume>\n\n"
            f"<job_description>\n{job_description}\n</job_description>"
        ),
        effort="medium",
    )
    # The schema cannot bound the number, so keep it in range here.
    analysis.score = max(0, min(100, analysis.score))
    return analysis.model_dump()


def generate_cover_letter(
    resume_text: str, job_description: str, company_name: str, tone: str = "professional"
) -> str:
    """Generate a personalized cover letter."""
    return _ask_for_text(
        system=(
            "You are an expert career coach and professional writer. Write a cover letter "
            "for the candidate whose resume is given, applying for the described role.\n\n"
            "- Three to four paragraphs, with a strong opening and a call to action.\n"
            "- Highlight the experience from the resume that is most relevant to the role, "
            "and show enthusiasm for this specific role and company.\n"
            "- Use only facts found in the resume; the letter is sent as written, so it "
            "must be complete, with no placeholders such as [Your Name].\n"
            "- Reply with the letter only, with no introduction or notes around it."
        ),
        content=(
            f"Company: {company_name}\nTone: {tone}\n\n"
            f"<resume>\n{resume_text}\n</resume>\n\n"
            f"<job_description>\n{job_description}\n</job_description>"
        ),
        effort="medium",
    )


def extract_job_details(job_description: str) -> dict:
    """Extract structured job details from the text of a job posting."""
    details = _ask_for(
        JobDetails,
        system=(
            "Extract the job details from the job posting. Use null for anything the "
            "posting does not state; never guess."
        ),
        content=f"<job_posting>\n{job_description}\n</job_posting>",
        effort="low",
    )
    return details.model_dump()


def fetch_and_extract_from_url(url: str) -> dict:
    """Fetch a job posting page and extract its details, including the description."""
    # Only the request to Anthropic counts toward the limit (in _send), but
    # once the limit is reached the page is not even fetched.
    _refuse_if_rate_limited()
    page_text = fetch_page_text(url)
    posting = _ask_for(
        JobPosting,
        system=(
            "The text below was taken from a web page showing a job posting. Extract the "
            "job details from it. Use null for anything the page does not state; never guess."
        ),
        content=f"<page_text>\n{page_text}\n</page_text>",
        effort="low",
    )
    return posting.model_dump()


# ==================== JOB PAGE FETCHING ====================


class _TextExtractor(HTMLParser):
    """Collect the visible text of an HTML page, skipping scripts and styles."""

    SKIPPED_TAGS = frozenset({"script", "style", "noscript"})

    def __init__(self):
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIPPED_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIPPED_TAGS and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        text = data.strip()
        if text and not self._skip_depth:
            self._parts.append(text)

    def text(self) -> str:
        return " ".join(self._parts)


class _BlockedAddressError(OSError):
    """The page's host resolved to an address that is not on the public internet."""


def _require_public_address(address: str) -> None:
    """Refuse loopback, private, link-local and other non-public addresses."""
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if not ip.is_global:
        raise _BlockedAddressError(f"{ip} is not a public address")


def _create_public_connection(address, *args, **kwargs) -> socket.socket:
    """socket.create_connection, refusing to talk to non-public addresses."""
    # Refuse before connecting, so the answer for a non-public host is the
    # same whether or not something listens on that port: otherwise the
    # import could be used to probe the local network. urllib opens every
    # connection here, so redirect targets are checked too.
    host, port = address[0], address[1]
    for *_, sockaddr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        _require_public_address(sockaddr[0])
    sock = socket.create_connection(address, *args, **kwargs)
    try:
        # Checked on the connected socket, so every redirect is covered and a
        # DNS answer that changes between lookups cannot slip past the check.
        _require_public_address(sock.getpeername()[0])
    except BaseException:
        sock.close()
        raise
    return sock


class _PublicHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _create_public_connection


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # HTTPSConnection opens the TCP socket the same way before the TLS
        # handshake, so nothing is sent to a refused address.
        self._create_connection = _create_public_connection


class _PublicHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_PublicHTTPConnection, req)


class _PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PublicHTTPSConnection, req, context=self._context)


def _build_opener() -> urllib.request.OpenerDirector:
    """
    An opener for public web pages only.

    Built by hand rather than with build_opener, which also adds handlers for
    file://, ftp:// and data: URLs that a redirect could reach. Proxies from
    the environment are ignored, since the address check needs a direct
    connection to the site.
    """
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.ProxyHandler({}),
        urllib.request.UnknownHandler(),
        _PublicHTTPHandler(),
        _PublicHTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPRedirectHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)
    return opener


def fetch_page_text(url: str) -> str:
    """Download a public web page and return its visible text."""
    if urlparse(url).scheme not in ("http", "https"):
        raise JobPageError("Only http and https URLs can be imported.")

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with _build_opener().open(request, timeout=10) as response:
            body = response.read(MAX_PAGE_BYTES + 1)
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as e:
        raise JobPageError(
            f"Could not access URL (HTTP {e.code}). LinkedIn and some sites block automated access."
        ) from e
    except urllib.error.URLError as e:
        if isinstance(e.reason, _BlockedAddressError):
            raise JobPageError("Only pages on the public internet can be imported.") from e
        raise JobPageError(f"Could not connect to URL: {e.reason}") from e
    except (OSError, ValueError) as e:
        raise JobPageError(f"Could not connect to URL: {e}") from e

    if len(body) > MAX_PAGE_BYTES:
        raise JobPageError("That page is too large to import. Paste the job description instead.")
    try:
        html = body.decode(charset, errors="ignore")
    except LookupError:
        html = body.decode("utf-8", errors="ignore")

    parser = _TextExtractor()
    parser.feed(html)
    page_text = parser.text()

    if not page_text:
        raise JobPageError("No readable text was found at that URL.")
    if len(page_text) > MAX_PAGE_CHARS:
        raise JobPageError("That page is too large to import. Paste the job description instead.")
    return page_text
