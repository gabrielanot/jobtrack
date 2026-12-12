"""Resume endpoints."""

import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile

from .. import crud
from ..config import MAX_UPLOAD_BYTES, UPLOAD_DIR
from ..database import DbConn
from ..file_service import parse_resume_file
from ..models import Resume, ResumeCreate, ResumeUpdate

router = APIRouter(prefix="/api/resumes", tags=["resumes"])

TABLE = "resumes"
LABEL = "Resume"
PREVIEW_CHARS = 500

logger = logging.getLogger(__name__)


@router.get("", response_model=list[Resume])
def get_resumes(conn: DbConn):
    """Get all uploaded resumes"""
    return [dict(row) for row in conn.execute("SELECT * FROM resumes ORDER BY upload_date DESC")]


@router.post("", response_model=Resume, status_code=201)
def create_resume(resume: ResumeCreate, conn: DbConn):
    """Register a resume by hand, without uploading a file"""
    # The column requires a value; an empty path means no file is stored.
    values = {**resume.model_dump(), "file_path": ""}
    with conn:
        resume_id = crud.insert(conn, TABLE, values)
    return crud.fetch_or_404(conn, TABLE, resume_id, LABEL)


@router.post("/upload", status_code=201)
def upload_resume(file: UploadFile, conn: DbConn):
    """
    Upload a resume file (PDF, DOCX, or TXT).

    Extracts text content and stores both the file and extracted text.
    """
    content = file.file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 10MB.")

    try:
        extracted_text, file_type = parse_resume_file(file.filename, content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    if not extracted_text.strip():
        raise HTTPException(
            status_code=400,
            detail="Could not extract text from file. The file may be empty or image-based.",
        )

    # Store under a generated name so uploads can never collide or escape the directory.
    file_ext = file.filename.rsplit(".", 1)[-1] if "." in file.filename else file_type
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    file_path = UPLOAD_DIR / f"{uuid.uuid4()}.{file_ext}"
    file_path.write_bytes(content)

    values = {
        "filename": file.filename,
        "file_path": str(file_path),
        "content": extracted_text,
        "file_type": file_type,
    }
    with conn:
        resume_id = crud.insert(conn, TABLE, values)
    created = crud.fetch_or_404(conn, TABLE, resume_id, LABEL)

    preview = extracted_text[:PREVIEW_CHARS]
    if len(extracted_text) > PREVIEW_CHARS:
        preview += "..."
    return {
        "id": created["id"],
        "filename": created["filename"],
        "file_type": file_type,
        "content_preview": preview,
        "content_length": len(extracted_text),
        "upload_date": created["upload_date"],
        "message": "Resume uploaded and parsed successfully",
    }


@router.get("/{resume_id}", response_model=Resume)
def get_resume(resume_id: int, conn: DbConn):
    """Get a specific resume"""
    return crud.fetch_or_404(conn, TABLE, resume_id, LABEL)


@router.put("/{resume_id}", response_model=Resume)
def update_resume(resume_id: int, resume_update: ResumeUpdate, conn: DbConn):
    """Update resume ATS analysis"""
    crud.fetch_or_404(conn, TABLE, resume_id, LABEL)
    with conn:
        crud.update(conn, TABLE, resume_id, resume_update.model_dump(exclude_unset=True))
    return crud.fetch_or_404(conn, TABLE, resume_id, LABEL)


@router.get("/{resume_id}/content")
def get_resume_content(resume_id: int, conn: DbConn):
    """Get the extracted text content of a resume"""
    resume = crud.fetch_or_404(conn, TABLE, resume_id, LABEL)
    return {key: resume[key] for key in ("id", "filename", "content")}


@router.delete("/{resume_id}", status_code=204)
def delete_resume(resume_id: int, conn: DbConn):
    """Delete a resume and the uploaded file stored for it"""
    resume = crud.fetch_or_404(conn, TABLE, resume_id, LABEL)
    with conn:
        crud.delete_or_404(conn, TABLE, resume_id, LABEL)
        # Databases from before file_path was refused on registration can
        # have rows sharing one path; the file stays while any still uses it.
        shared = conn.execute(
            "SELECT 1 FROM resumes WHERE file_path = ? LIMIT 1", (resume["file_path"],)
        ).fetchone()
    if resume["file_path"] and not shared:
        _remove_stored_file(Path(resume["file_path"]))


def _remove_stored_file(path: Path) -> None:
    """
    Remove an uploaded file, if it is one this app stored.

    The resume is already deleted, so a file that cannot be removed is
    logged rather than reported as a failed request.
    """
    if path.parent.resolve() != UPLOAD_DIR.resolve() or not path.is_file():
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove the stored resume file %s", path, exc_info=True)
