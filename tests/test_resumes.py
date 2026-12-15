"""Resume endpoint tests."""

import pathlib

import pytest

from backend.app.database import db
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


def add_row(file_path):
    """Insert a resume row directly, as older versions of the API could."""
    conn = db.connect()
    try:
        with conn:
            return conn.execute(
                "INSERT INTO resumes (filename, file_path) VALUES ('cv', ?)", (file_path,)
            ).lastrowid
    finally:
        conn.close()


def test_registering_a_resume_ignores_a_file_path(client, tmp_path):
    response = client.post(
        "/api/resumes", json={"filename": "mine.pdf", "file_path": str(tmp_path / "mine.pdf")}
    )

    assert response.status_code == 201
    assert response.json()["file_path"] == ""


def test_delete_resume_leaves_files_outside_the_upload_dir(client, tmp_path):
    outside = tmp_path / "mine.pdf"
    outside.write_bytes(b"%PDF")
    resume_id = add_row(str(outside))

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert outside.exists()


def test_a_file_shared_by_two_resumes_is_kept_until_both_are_deleted(client, upload_dir):
    original = upload(client).json()["id"]
    stored = client.get(f"/api/resumes/{original}").json()["file_path"]
    duplicate = add_row(stored)

    assert client.delete(f"/api/resumes/{duplicate}").status_code == 204
    assert pathlib.Path(stored).exists()

    assert client.delete(f"/api/resumes/{original}").status_code == 204
    assert not pathlib.Path(stored).exists()


def test_delete_succeeds_when_the_file_cannot_be_removed(client, upload_dir, monkeypatch):
    resume_id = upload(client).json()["id"]

    def refuse(self, missing_ok=False):
        raise PermissionError("read-only volume")

    monkeypatch.setattr(pathlib.Path, "unlink", refuse)

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert client.get(f"/api/resumes/{resume_id}").status_code == 404


def test_delete_never_removes_a_directory(client, upload_dir):
    upload_dir.mkdir(parents=True, exist_ok=True)
    folder = upload_dir / "folder"
    folder.mkdir()
    resume_id = add_row(str(folder))

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert folder.is_dir()


@pytest.mark.parametrize(
    ("filename", "content"),
    [("broken.pdf", b"not a pdf"), ("broken.docx", b"not a docx"), ("old.pdf", b"%PDF-1.4 cut")],
)
def test_upload_of_a_damaged_file_is_refused_not_a_server_error(client, filename, content):
    response = client.post("/api/resumes/upload", files={"file": (filename, content)})
    assert response.status_code == 400
    assert "could not be read" in response.json()["detail"]


def test_upload_keeps_accented_letters_of_a_latin1_text_file(client, upload_dir):
    content = "Café résumé, São Paulo".encode("cp1252")
    response = client.post("/api/resumes/upload", files={"file": ("cv.txt", content)})
    assert response.status_code == 201
    assert response.json()["content_preview"] == "Café résumé, São Paulo"


def test_upload_reads_utf8_text_with_a_byte_order_mark(client, upload_dir):
    content = "﻿Café".encode()
    response = client.post("/api/resumes/upload", files={"file": ("cv.txt", content)})
    assert response.json()["content_preview"] == "Café"
