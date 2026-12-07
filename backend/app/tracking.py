"""
Tracking of what happens to each application over time.

Status changes are appended to job_status_history and never updated, so the
log can answer questions the jobs table alone cannot: how far applications
get, where they stop, and how long each stage takes. Every status change in
the application goes through record_status_change; it is the one place to
extend when more events need tracking.
"""

import sqlite3
from typing import Any

from .domain import FUNNEL, funnel_depth, label


def record_status_change(
    conn: sqlite3.Connection, job_id: int, from_status: str | None, to_status: str
) -> None:
    """Append a status change to the log. `from_status` is None for a new job."""
    conn.execute(
        "INSERT INTO job_status_history (job_id, from_status, to_status) VALUES (?, ?, ?)",
        (job_id, from_status, to_status),
    )


def status_history(conn: sqlite3.Connection, job_id: int) -> list[dict[str, Any]]:
    """The status changes of one job, oldest first."""
    rows = conn.execute(
        "SELECT * FROM job_status_history WHERE job_id = ? ORDER BY changed_at, id", (job_id,)
    )
    return [dict(row) for row in rows]


def funnel(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """
    Count the jobs that ever reached each funnel step.

    A job counts for a step if any status it has held proves it got that far,
    so an application rejected after interviewing still counts as interviewed.
    `conversion` is the share of the previous step's jobs that reached this
    one (None for the first step, or when the previous step is empty).
    """
    deepest: dict[int, int] = {}
    for row in conn.execute("SELECT DISTINCT job_id, to_status FROM job_status_history"):
        depth = funnel_depth(row["to_status"])
        deepest[row["job_id"]] = max(depth, deepest.get(row["job_id"], 0))

    steps = []
    previous = None
    for depth, stage in enumerate(FUNNEL, start=1):
        count = sum(1 for reached in deepest.values() if reached >= depth)
        steps.append(
            {
                "stage": stage.value,
                "label": label(stage.value),
                "count": count,
                "conversion": round(count / previous, 3) if previous else None,
            }
        )
        previous = count
    return steps
