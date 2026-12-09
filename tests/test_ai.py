"""
AI endpoint tests.

The Claude API is replaced by a stand-in client, so these cover how requests
are built and how responses and failures are handled, not the model's output.
"""

from types import SimpleNamespace

import anthropic
import pytest

from backend.app import ats_service
from backend.app.ats_service import ATSAnalysis, JobPosting


class FakeMessages:
    """Records each request and replies with a prepared response or error."""

    def __init__(self):
        self.requests = []
        self.reply = None

    def _respond(self, **request):
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    create = _respond
    parse = _respond


@pytest.fixture
def ai(monkeypatch):
    """Replace the API client with a configured stand-in and return its messages API."""
    messages = FakeMessages()
    client = SimpleNamespace(
        api_key="test-key",
        auth_token=None,
        credentials=None,
        beta=SimpleNamespace(messages=messages),
    )
    monkeypatch.setattr(ats_service, "_client", lambda: client)
    return messages


def structured(parsed, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed, content=[])


def text_reply(*blocks):
    return SimpleNamespace(stop_reason="end_turn", content=list(blocks))


ANALYSIS = ATSAnalysis(
    score=82, missing_keywords=["Kubernetes"], suggestions=["Quantify results"], summary="Good fit."
)
ATS_REQUEST = {"resume_text": "Python developer", "job_description": "Needs Python, Kubernetes"}


def test_ats_analysis_returns_the_structured_result(client, ai):
    ai.reply = structured(ANALYSIS)

    response = client.post("/api/analyze-ats", json=ATS_REQUEST)

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "score": 82,
        "missing_keywords": ["Kubernetes"],
        "suggestions": ["Quantify results"],
        "summary": "Good fit.",
    }


def test_requests_use_the_configured_model_and_structured_output(client, ai):
    ai.reply = structured(ANALYSIS)

    client.post("/api/analyze-ats", json=ATS_REQUEST)

    (request,) = ai.requests
    assert request["model"] == ats_service.ANTHROPIC_MODEL
    assert request["output_format"] is ATSAnalysis
    assert request["output_config"] == {"effort": "medium"}
    assert request["fallbacks"] == "default"
    assert request["betas"] == [ats_service.FALLBACK_BETA]
    assert "Python developer" in request["messages"][0]["content"]
    assert "Needs Python, Kubernetes" in request["messages"][0]["content"]


def test_ats_score_is_kept_within_range(client, ai):
    ai.reply = structured(ANALYSIS.model_copy(update={"score": 140}))

    assert client.post("/api/analyze-ats", json=ATS_REQUEST).json()["score"] == 100


def test_ats_analysis_is_saved_on_the_named_resume(client, ai):
    ai.reply = structured(ANALYSIS)
    resume = client.post("/api/resumes", json={"filename": "cv.pdf", "file_path": "cv.pdf"}).json()

    client.post("/api/analyze-ats", json={**ATS_REQUEST, "resume_id": resume["id"]})

    assert client.get(f"/api/resumes/{resume['id']}").json()["ats_score"] == 82


def test_cover_letter_joins_text_and_ignores_thinking_blocks(client, ai):
    ai.reply = text_reply(
        SimpleNamespace(type="thinking", thinking=""),
        SimpleNamespace(type="text", text="Dear Acme team,\n\nI am applying..."),
    )

    response = client.post(
        "/api/generate-cover-letter",
        json={**ATS_REQUEST, "company_name": "Acme", "tone": "enthusiastic"},
    )

    assert response.json() == {
        "success": True,
        "cover_letter": "Dear Acme team,\n\nI am applying...",
    }
    content = ai.requests[0]["messages"][0]["content"]
    assert "Company: Acme" in content
    assert "Tone: enthusiastic" in content


def test_extract_from_url_reads_the_page_and_returns_the_posting(client, ai, monkeypatch):
    monkeypatch.setattr(
        ats_service, "fetch_page_text", lambda url: "Acme is hiring a Data Engineer"
    )
    ai.reply = structured(
        JobPosting(
            company="Acme",
            position="Data Engineer",
            location=None,
            salary_min=None,
            salary_max=None,
            job_description="Build pipelines.",
        )
    )

    response = client.post("/api/ats/extract-from-url", json={"url": "https://example.com/job"})

    assert response.status_code == 200
    assert response.json()["position"] == "Data Engineer"
    assert response.json()["job_description"] == "Build pipelines."
    assert "Acme is hiring a Data Engineer" in ai.requests[0]["messages"][0]["content"]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/job", "not a url"])
def test_extract_from_url_only_fetches_web_pages(client, ai, url):
    response = client.post("/api/ats/extract-from-url", json={"url": url})

    assert response.status_code == 400
    assert ai.requests == []


def test_page_text_skips_scripts_and_styles():
    parser = ats_service._TextExtractor()
    parser.feed("<h1>Data Engineer</h1><script>var x = 1;</script><style>p {}</style><p>Remote</p>")

    assert parser.text() == "Data Engineer Remote"


def test_missing_credentials_are_reported_as_unavailable(client, ai, monkeypatch):
    unconfigured = SimpleNamespace(api_key=None, auth_token=None, credentials=None)
    monkeypatch.setattr(ats_service, "_client", lambda: unconfigured)

    response = client.post("/api/analyze-ats", json=ATS_REQUEST)

    assert response.status_code == 503
    assert "ANTHROPIC_API_KEY" in response.json()["detail"]


def test_declined_and_truncated_replies_are_errors(client, ai):
    ai.reply = structured(None, stop_reason="refusal")
    response = client.post("/api/analyze-ats", json=ATS_REQUEST)
    assert response.status_code == 502
    assert "declined" in response.json()["detail"]

    ai.reply = structured(None, stop_reason="max_tokens")
    assert client.post("/api/analyze-ats", json=ATS_REQUEST).status_code == 502


def test_api_failures_are_reported_as_bad_gateway(client, ai):
    ai.reply = anthropic.APIConnectionError(request=None)

    response = client.post(
        "/api/generate-cover-letter", json={**ATS_REQUEST, "company_name": "Acme"}
    )

    assert response.status_code == 502
    assert "Could not reach the Claude API" in response.json()["detail"]
