"""Resume endpoint tests."""

import pytest

from backend.app.routers import resumes


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """Keep uploaded files out of the working tree."""
    target = tmp_path / "uploads"
    monkeypatch.setattr(resumes, "UPLOAD_DIR", target)
    return target


def upload(client, name="cv.txt", body=b"Python developer with SQL experience"):
    return client.post("/api/resumes/upload", files={"file": (name, body, "text/plain")})


def test_upload_stores_file_and_extracted_text(client, upload_dir):
    response = upload(client)
    assert response.status_code == 201

    data = response.json()
    assert data["filename"] == "cv.txt"
    assert data["file_type"] == "txt"
    assert len(list(upload_dir.iterdir())) == 1

    content = client.get(f"/api/resumes/{data['id']}/content").json()
    assert content["content"] == "Python developer with SQL experience"


def test_upload_rejects_unsupported_and_empty_files(client):
    assert upload(client, name="cv.exe").status_code == 400
    assert upload(client, body=b"   ").status_code == 400


def test_update_resume_notes(client):
    resume_id = upload(client).json()["id"]

    response = client.put(f"/api/resumes/{resume_id}", json={"notes": "Backend version"})
    assert response.status_code == 200
    assert response.json()["notes"] == "Backend version"


def test_missing_resume_returns_404(client):
    assert client.get("/api/resumes/999").status_code == 404
    assert client.put("/api/resumes/999", json={"notes": "x"}).status_code == 404


def test_delete_resume_removes_record_and_stored_file(client, upload_dir):
    resume_id = upload(client).json()["id"]
    assert len(list(upload_dir.iterdir())) == 1

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert client.get(f"/api/resumes/{resume_id}").status_code == 404
    assert list(upload_dir.iterdir()) == []
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 404


def test_delete_resume_leaves_files_outside_the_upload_dir(client, tmp_path):
    outside = tmp_path / "mine.pdf"
    outside.write_bytes(b"%PDF")
    resume_id = client.post(
        "/api/resumes", json={"filename": "mine.pdf", "file_path": str(outside)}
    ).json()["id"]

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert outside.exists()
