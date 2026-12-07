"""Job application endpoints."""

import sqlite3

from fastapi import APIRouter

from .. import crud
from ..database import DbConn
from ..models import Job, JobCreate, JobUpdate

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

TABLE = "jobs"
LABEL = "Job"


def _stamp_date_applied(conn: sqlite3.Connection, job_id: int) -> None:
    """
    Record today as the application date the first time a job leaves the wishlist.

    Uses the database clock (UTC), the same one that sets date_added, so the
    two dates are always comparable.
    """
    conn.execute(
        """
        UPDATE jobs SET date_applied = CURRENT_DATE
        WHERE id = ? AND date_applied IS NULL AND status != 'wishlist'
        """,
        (job_id,),
    )


@router.get("", response_model=list[Job])
def get_jobs(conn: DbConn, status: str | None = None):
    """Get all jobs, optionally filtered by status"""
    if status:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY date_added DESC", (status,)
        )
    else:
        rows = conn.execute("SELECT * FROM jobs ORDER BY date_added DESC")
    return [dict(row) for row in rows]


@router.get("/with-descriptions")
def get_jobs_with_descriptions(conn: DbConn):
    """Get all jobs that have job descriptions saved"""
    rows = conn.execute("""
        SELECT id, company, position, job_description
        FROM jobs
        WHERE job_description IS NOT NULL AND job_description != ''
        ORDER BY date_added DESC
    """)
    return [dict(row) for row in rows]


@router.post("", response_model=Job, status_code=201)
def create_job(job: JobCreate, conn: DbConn):
    """Create a new job application"""
    with conn:
        job_id = crud.insert(conn, TABLE, job.model_dump(mode="json"))
        _stamp_date_applied(conn, job_id)
    return crud.fetch_or_404(conn, TABLE, job_id, LABEL)


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: int, conn: DbConn):
    """Get a specific job by ID"""
    return crud.fetch_or_404(conn, TABLE, job_id, LABEL)


@router.put("/{job_id}", response_model=Job)
def update_job(job_id: int, job_update: JobUpdate, conn: DbConn):
    """Update a job application"""
    crud.fetch_or_404(conn, TABLE, job_id, LABEL)
    changes = job_update.model_dump(mode="json", exclude_unset=True)
    with conn:
        crud.update(conn, TABLE, job_id, changes, touch_updated_at=True)
        # An explicit date_applied in the request always wins over the automatic one.
        if "status" in changes and "date_applied" not in changes:
            _stamp_date_applied(conn, job_id)
    return crud.fetch_or_404(conn, TABLE, job_id, LABEL)


@router.delete("/{job_id}", status_code=204)
def delete_job(job_id: int, conn: DbConn):
    """Delete a job application"""
    with conn:
        crud.delete_or_404(conn, TABLE, job_id, LABEL)
