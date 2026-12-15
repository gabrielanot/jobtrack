"""
AI endpoint tests.

The Claude API is replaced by a stand-in client, so these cover how requests
are built and how responses and failures are handled, not the model's output.
"""

import logging
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest
from fastapi.testclient import TestClient

from backend.app import ats_service, config
from backend.app.ats_service import ATSAnalysis, JobPosting
from backend.app.database import db
from backend.app.main import app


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
    assert "Settings" in response.json()["detail"]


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


# ---------- Model setting ----------


def test_the_default_model_is_supported():
    assert config.SUPPORTED_MODELS[0] == "claude-opus-5-5"
    assert set(config.SUPPORTED_MODELS) == {
        "claude-opus-5-5",
        "claude-opus-5",
        "claude-sonnet-5-5",
        "claude-fable-5-2",
        "claude-fable-5-1",
    }


@pytest.mark.parametrize("model", config.SUPPORTED_MODELS)
def test_every_supported_model_is_used_as_configured(client, ai, monkeypatch, model):
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", model)
    ai.reply = structured(ANALYSIS)

    assert client.post("/api/analyze-ats", json=ATS_REQUEST).status_code == 200
    assert ai.requests[0]["model"] == model


def test_unsupported_model_turns_the_ai_features_off_with_a_clear_message(client, ai, monkeypatch):
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", "claude-haiku-4-5")

    response = client.post("/api/analyze-ats", json=ATS_REQUEST)

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "ANTHROPIC_MODEL" in detail
    assert "'claude-haiku-4-5'" in detail
    assert all(model in detail for model in config.SUPPORTED_MODELS)
    assert ai.requests == []  # nothing was sent to Anthropic
    meta = client.get("/api/meta").json()
    assert meta["ai_enabled"] is False
    assert (meta["ai_problem_code"], meta["ai_problem"]) == ("unsupported_model", detail)
    settings = client.get("/api/settings").json()["ai"]
    assert settings["configured"] is False
    assert (settings["problem_code"], settings["problem"]) == ("unsupported_model", detail)
    assert settings["model"] == "claude-haiku-4-5"


def test_unsupported_model_leaves_job_tracking_working(client, ai, monkeypatch):
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", "not-a-model")

    response = client.post("/api/jobs", json={"company": "Acme", "position": "Engineer"})

    assert response.status_code == 201


def test_unsupported_model_is_reported_at_startup(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(db, "db_path", str(tmp_path / "api.db"))
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", "claude-haiku-4-5")

    with caplog.at_level(logging.WARNING), TestClient(app) as started:
        assert started.get("/api").status_code == 200

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("ANTHROPIC_MODEL" in m and "claude-opus-5-5" in m for m in warnings)


def test_supported_model_logs_no_model_warning(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(db, "db_path", str(tmp_path / "api.db"))

    with caplog.at_level(logging.WARNING), TestClient(app):
        pass

    assert not any("ANTHROPIC_MODEL" in record.getMessage() for record in caplog.records)


def configured_model(**env) -> str:
    """ANTHROPIC_MODEL as config reads it from a fresh process with this environment."""
    result = subprocess.run(
        [sys.executable, "-c", "from backend.app import config; print(config.ANTHROPIC_MODEL)"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, **env},
        check=True,
    )
    return result.stdout.strip()


@pytest.mark.parametrize("value", ["", "   ", "\t"])
def test_an_empty_model_setting_means_the_default(value):
    assert configured_model(ANTHROPIC_MODEL=value) == "claude-opus-5-5"


def test_the_model_setting_is_trimmed():
    assert configured_model(ANTHROPIC_MODEL=" claude-sonnet-5-5 ") == "claude-sonnet-5-5"


def test_meta_says_why_the_ai_features_are_off(client, ai, monkeypatch):
    meta = client.get("/api/meta").json()
    assert (meta["ai_enabled"], meta["ai_problem"], meta["ai_problem_code"]) == (True, None, None)

    monkeypatch.setattr(
        ats_service,
        "_client",
        lambda: SimpleNamespace(api_key=None, auth_token=None, credentials=None),
    )
    meta = client.get("/api/meta").json()
    assert meta["ai_enabled"] is False
    assert meta["ai_problem_code"] == "no_key"
    assert "Add your Anthropic API key" in meta["ai_problem"]
