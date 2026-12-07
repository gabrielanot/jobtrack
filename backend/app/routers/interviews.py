"""Interview endpoints: the rounds of a job's hiring process."""

from fastapi import APIRouter
from pydantic import NaiveDatetime

from .. import crud
from ..database import DbConn
from ..models import Interview, InterviewCreate, InterviewUpdate, ScheduledInterview

router = APIRouter(prefix="/api", tags=["interviews"])

TABLE = "interviews"
LABEL = "Interview"


@router.get("/jobs/{job_id}/interviews", response_model=list[Interview])
def get_job_interviews(job_id: int, conn: DbConn):
    """Get the interviews of one job, in chronological order"""
    crud.fetch_or_404(conn, "jobs", job_id, "Job")
    rows = conn.execute(
        "SELECT * FROM interviews WHERE job_id = ? ORDER BY interview_date, id", (job_id,)
    )
    return [dict(row) for row in rows]


@router.post("/jobs/{job_id}/interviews", response_model=Interview, status_code=201)
def create_interview(job_id: int, interview: InterviewCreate, conn: DbConn):
    """Log an interview for a job"""
    crud.fetch_or_404(conn, "jobs", job_id, "Job")
    with conn:
        interview_id = crud.insert(
            conn, TABLE, {"job_id": job_id, **interview.model_dump(mode="json")}
        )
    return crud.fetch_or_404(conn, TABLE, interview_id, LABEL)


@router.get("/interviews", response_model=list[ScheduledInterview])
def get_interviews(conn: DbConn, scheduled_from: NaiveDatetime | None = None):
    """
    Get interviews across all jobs, in chronological order.

    Pass `scheduled_from` (the caller's local time) to list only upcoming ones;
    the server never guesses the candidate's timezone.
    """
    cutoff = scheduled_from.isoformat() if scheduled_from else None
    rows = conn.execute(
        """
        SELECT i.*, j.company, j.position
        FROM interviews i
        JOIN jobs j ON j.id = i.job_id
        WHERE ? IS NULL OR i.interview_date >= ?
        ORDER BY i.interview_date, i.id
        """,
        (cutoff, cutoff),
    )
    return [dict(row) for row in rows]


@router.put("/interviews/{interview_id}", response_model=Interview)
def update_interview(interview_id: int, interview_update: InterviewUpdate, conn: DbConn):
    """Update an interview, e.g. to reschedule it or record its outcome"""
    crud.fetch_or_404(conn, TABLE, interview_id, LABEL)
    changes = interview_update.model_dump(mode="json", exclude_unset=True)
    with conn:
        crud.update(conn, TABLE, interview_id, changes)
    return crud.fetch_or_404(conn, TABLE, interview_id, LABEL)


@router.delete("/interviews/{interview_id}", status_code=204)
def delete_interview(interview_id: int, conn: DbConn):
    """Delete an interview"""
    with conn:
        crud.delete_or_404(conn, TABLE, interview_id, LABEL)
