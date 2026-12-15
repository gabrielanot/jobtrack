"""Job application endpoints."""

import sqlite3

from fastapi import APIRouter, HTTPException

from .. import crud, tracking
from ..database import DbConn
from ..domain import funnel_depth
from ..models import Job, JobCreate, JobUpdate, StatusChange, check_salary_range

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

TABLE = "jobs"
LABEL = "Job"


def _stamp_date_applied(conn: sqlite3.Connection, job_id: int, status: str) -> None:
    """
    Record today as the application date, once, when a status shows the candidate applied.

    Uses the database clock (UTC), the same one that sets date_added, so the
    two dates are always comparable.
    """
    if funnel_depth(status) > 0:
        conn.execute(
            "UPDATE jobs SET date_applied = CURRENT_DATE WHERE id = ? AND date_applied IS NULL",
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
        tracking.record_status_change(conn, job_id, None, job.status)
        _stamp_date_applied(conn, job_id, job.status)
    return crud.fetch_or_404(conn, TABLE, job_id, LABEL)


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: int, conn: DbConn):
    """Get a specific job by ID"""
    return crud.fetch_or_404(conn, TABLE, job_id, LABEL)


@router.get("/{job_id}/history", response_model=list[StatusChange])
def get_job_history(job_id: int, conn: DbConn):
    """Get the status changes of a job, oldest first"""
    crud.fetch_or_404(conn, TABLE, job_id, LABEL)
    return tracking.status_history(conn, job_id)


@router.put("/{job_id}", response_model=Job)
def update_job(job_id: int, job_update: JobUpdate, conn: DbConn):
    """Update a job application"""
    current = crud.fetch_or_404(conn, TABLE, job_id, LABEL)
    changes = job_update.model_dump(mode="json", exclude_unset=True)
    new_status = changes.get("status", current["status"])
    try:
        # A change to one end of the range must still fit the stored other end.
        check_salary_range(
            changes.get("salary_min", current["salary_min"]),
            changes.get("salary_max", current["salary_max"]),
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    with conn:
        crud.update(conn, TABLE, job_id, changes, touch_updated_at=True)
        if new_status != current["status"]:
            tracking.record_status_change(conn, job_id, current["status"], new_status)
            # An explicit date_applied in the request, even null, wins over the automatic one.
            if "date_applied" not in changes:
                _stamp_date_applied(conn, job_id, new_status)
    return crud.fetch_or_404(conn, TABLE, job_id, LABEL)


@router.delete("/{job_id}", status_code=204)
def delete_job(job_id: int, conn: DbConn):
    """Delete a job application"""
    with conn:
        crud.delete_or_404(conn, TABLE, job_id, LABEL)
