"""
API Tests for JobTrack
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.app import config


def test_root(client):
    """Test root endpoint"""
    response = client.get("/api")
    assert response.status_code == 200
    assert "JobTrack API" in response.json()["message"]


def test_create_job(client):
    """Test creating a job"""
    job_data = {
        "company": "Tech Corp",
        "position": "Product Manager",
        "location": "Remote",
        "status": "wishlist",
    }

    response = client.post("/api/jobs", json=job_data)
    assert response.status_code == 201

    data = response.json()
    assert data["company"] == "Tech Corp"
    assert data["position"] == "Product Manager"
    assert "id" in data


def test_get_jobs(client):
    """Test getting all jobs"""
    # Create a job first
    client.post("/api/jobs", json={"company": "Test Company", "position": "Developer"})

    response = client.get("/api/jobs")
    assert response.status_code == 200

    jobs = response.json()
    assert len(jobs) > 0


def test_get_job_by_id(client):
    """Test getting a specific job"""
    # Create a job
    create_response = client.post(
        "/api/jobs", json={"company": "Example Corp", "position": "Engineer"}
    )
    job_id = create_response.json()["id"]

    # Get the job
    response = client.get(f"/api/jobs/{job_id}")
    assert response.status_code == 200
    assert response.json()["company"] == "Example Corp"


def test_update_job(client):
    """Test updating a job"""
    # Create a job
    create_response = client.post("/api/jobs", json={"company": "Old Company", "position": "Role"})
    job_id = create_response.json()["id"]

    # Update the job
    response = client.put(f"/api/jobs/{job_id}", json={"status": "applied"})
    assert response.status_code == 200
    assert response.json()["status"] == "applied"


def test_delete_job(client):
    """Test deleting a job"""
    # Create a job
    create_response = client.post("/api/jobs", json={"company": "Delete Me", "position": "Test"})
    job_id = create_response.json()["id"]

    # Delete the job
    response = client.delete(f"/api/jobs/{job_id}")
    assert response.status_code == 204

    # Verify it's gone
    get_response = client.get(f"/api/jobs/{job_id}")
    assert get_response.status_code == 404


def test_get_stats(client):
    """Test analytics endpoint"""
    response = client.get("/api/stats")
    assert response.status_code == 200

    data = response.json()
    assert "total_jobs" in data
    assert "by_status" in data


def test_frontend_is_served(client):
    """The single-page frontend is served at the root"""
    response = client.get("/")
    assert response.status_code == 200
    assert "JobTrack" in response.text


def test_frontend_assets_are_served(client):
    """The page's stylesheet and script are served from /static"""
    page = client.get("/").text
    for asset in ("/static/styles.css", "/static/app.js"):
        assert asset in page
        assert client.get(asset).status_code == 200


def test_missing_job_returns_404(client):
    """Unknown ids are reported as 404 for every item operation"""
    assert client.get("/api/jobs/999").status_code == 404
    assert client.put("/api/jobs/999", json={"status": "applied"}).status_code == 404
    assert client.delete("/api/jobs/999").status_code == 404


def test_meta_lists_interview_vocabularies(client):
    """The frontend builds its options from /api/meta"""
    meta = client.get("/api/meta").json()
    assert {"value": "phone_screen", "label": "Phone screen"} in meta["interview_types"]
    assert [o["value"] for o in meta["interview_outcomes"]] == [
        "pending",
        "passed",
        "failed",
        "cancelled",
    ]
    assert isinstance(meta["ai_enabled"], bool)


def test_other_websites_cannot_call_the_api(client):
    """The frontend is same-origin; no other origin may read or send requests."""
    origin = {"Origin": "https://evil.example"}

    read = client.get("/api/jobs", headers=origin)
    preflight = client.options(
        "/api/jobs", headers={**origin, "Access-Control-Request-Method": "DELETE"}
    )

    assert "access-control-allow-origin" not in read.headers
    assert "access-control-allow-origin" not in preflight.headers


UPLOAD = {"file": ("planted.txt", b"Planted by another website", "text/plain")}


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
    ],
)
def test_other_websites_cannot_make_changes(client, headers):
    """A browser lets any site send a file upload here; it must be refused."""
    response = client.post("/api/resumes/upload", files=UPLOAD, headers=headers)

    assert response.status_code == 403
    assert client.get("/api/resumes").json() == []


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"},
        {"Sec-Fetch-Site": "none"},
        {"Origin": "http://testserver"},
    ],
)
def test_the_app_itself_can_make_changes(client, headers, upload_dir):
    project_uploads = config.PROJECT_ROOT / "uploads" / "resumes"
    before = set(project_uploads.iterdir()) if project_uploads.is_dir() else set()

    response = client.post("/api/resumes/upload", files=UPLOAD, headers=headers)

    assert response.status_code == 201
    # Stored in the test's own folder, not the project's uploads folder.
    assert len(list(upload_dir.iterdir())) == 1
    after = set(project_uploads.iterdir()) if project_uploads.is_dir() else set()
    assert after == before


def test_the_api_starts_without_the_frontend_folder(tmp_path):
    """An install without frontend/ must still serve the API."""
    script = (
        "from pathlib import Path\n"
        "from backend.app import config\n"
        f"config.FRONTEND_DIR = Path({str(tmp_path / 'missing')!r})\n"
        "from fastapi.testclient import TestClient\n"
        "from backend.app.main import app\n"
        "print(TestClient(app).get('/api').status_code)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "DATABASE_PATH": str(tmp_path / "api.db")},
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "200"
