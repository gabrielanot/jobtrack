"""Job application endpoints."""

import sqlite3
from typing import Any

from fastapi import APIRouter
from fastapi.exceptions import RequestValidationError

from .. import crud, tracking
from ..database import DbConn
from ..domain import funnel_depth
from ..models import Job, JobCreate, JobUpdate, StatusChange, salary_range_error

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


def _check_salary_range(current: dict[str, Any], changes: dict[str, Any]) -> None:
    """
    Refuse a partial update that would leave the job's salary range inverted.

    The request model can only compare the bounds it was sent; a request that
    changes one bound must be compared with the other bound as saved. Only
    updates that touch the salary are checked, so a job saved with an inverted
    range before this rule existed can still have its other fields edited.
    """
    if not {"salary_min", "salary_max"} & changes.keys():
        return
    error = salary_range_error(
        changes.get("salary_min", current["salary_min"]),
        changes.get("salary_max", current["salary_max"]),
    )
    if error:
        # Same shape as the model's own validation errors, so clients handle both alike.
        # Only the salary is echoed back: the rest of the request (a long job
        # description, say) has nothing to do with the error.
        salary = {key: changes[key] for key in ("salary_min", "salary_max") if key in changes}
        raise RequestValidationError(
            [{"type": "salary_range", "loc": ("body",), "msg": error, "input": salary}]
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
    changes = job_update.model_dump(mode="json", exclude_unset=True)
    # The read and the writes share one locked transaction, so a concurrent
    # update cannot change the status between them and leave the history
    # with a from_status the job never had.
    with crud.write_transaction(conn):
        current = crud.fetch_or_404(conn, TABLE, job_id, LABEL)
        _check_salary_range(current, changes)
        new_status = changes.get("status", current["status"])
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
