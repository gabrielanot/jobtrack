"""Analytics endpoints."""

from fastapi import APIRouter

from .. import tracking
from ..database import DbConn

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("")
def get_stats(conn: DbConn):
    """Get analytics and statistics"""
    by_status = {
        row["status"]: row["count"]
        for row in conn.execute("SELECT status, COUNT(*) AS count FROM jobs GROUP BY status")
    }
    recent_activity = [
        dict(row)
        for row in conn.execute("""
            SELECT DATE(date_added) AS date, COUNT(*) AS count
            FROM jobs
            WHERE date_added >= date('now', '-30 days')
            GROUP BY DATE(date_added)
            ORDER BY date
        """)
    ]
    return {
        "total_jobs": sum(by_status.values()),
        "by_status": by_status,
        "recent_activity": recent_activity,
        "funnel": tracking.funnel(conn),
    }
