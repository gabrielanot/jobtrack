"""
Database connection management and schema migrations.

The schema is versioned with SQLite's `PRAGMA user_version`: MIGRATIONS[n]
upgrades a database from version n to n + 1. Released migrations are never
edited; schema changes are appended as a new entry.
"""

import logging
import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends

from .config import DATABASE_PATH

logger = logging.getLogger(__name__)

MIGRATIONS: tuple[str, ...] = (
    # 1 - Baseline. Uses IF NOT EXISTS because databases created before
    #     versioning existed already have these tables at user_version 0.
    """
    CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company TEXT NOT NULL,
        position TEXT NOT NULL,
        location TEXT,
        job_url TEXT,
        salary_min INTEGER,
        salary_max INTEGER,
        status TEXT DEFAULT 'wishlist',
        date_added DATE DEFAULT CURRENT_DATE,
        date_applied DATE,
        notes TEXT,
        job_description TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS contacts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER,
        name TEXT,
        role TEXT,
        email TEXT,
        phone TEXT,
        FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS interviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER,
        interview_date DATETIME,
        interview_type TEXT,
        notes TEXT,
        FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS resumes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        filename TEXT NOT NULL,
        file_path TEXT NOT NULL,
        content TEXT,
        file_type TEXT,
        upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        ats_score INTEGER,
        ats_analysis TEXT,
        notes TEXT
    );
    """,
    # 2 - Interviews and contacts become usable resources: they must belong
    #     to a job, interviews gain an outcome, and both record when they
    #     were logged. SQLite cannot add these constraints in place, so the
    #     tables are rebuilt. Rows whose job no longer exists are dropped:
    #     they are leftovers from before ON DELETE CASCADE was enforced.
    #     New timestamps are ISO 8601 UTC ("...Z"); interview_date is the
    #     local wall-clock time the candidate entered.
    """
    CREATE TABLE interviews_new (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        interview_date TEXT,
        interview_type TEXT NOT NULL DEFAULT 'other',
        outcome TEXT NOT NULL DEFAULT 'pending',
        notes TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    INSERT INTO interviews_new (id, job_id, interview_date, interview_type, notes)
        SELECT id, job_id, interview_date, COALESCE(interview_type, 'other'), notes
        FROM interviews
        WHERE job_id IN (SELECT id FROM jobs);
    DROP TABLE interviews;
    ALTER TABLE interviews_new RENAME TO interviews;
    CREATE INDEX idx_interviews_job ON interviews(job_id);
    CREATE INDEX idx_interviews_date ON interviews(interview_date);

    CREATE TABLE contacts_new (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        role TEXT,
        email TEXT,
        phone TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    INSERT INTO contacts_new (id, job_id, name, role, email, phone)
        SELECT id, job_id, COALESCE(name, ''), role, email, phone
        FROM contacts
        WHERE job_id IN (SELECT id FROM jobs);
    DROP TABLE contacts;
    ALTER TABLE contacts_new RENAME TO contacts;
    CREATE INDEX idx_contacts_job ON contacts(job_id);
    """,
    # 3 - Append-only log of status changes, the basis for funnel and
    #     time-in-stage analysis. Existing jobs get one starting row with
    #     their current status, dated by their last update: the best
    #     available estimate, since earlier changes were never recorded.
    """
    CREATE TABLE job_status_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        from_status TEXT,
        to_status TEXT NOT NULL,
        changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    CREATE INDEX idx_status_history_job ON job_status_history(job_id, changed_at);

    INSERT INTO job_status_history (job_id, from_status, to_status, changed_at)
        SELECT id, NULL, status,
               strftime('%Y-%m-%dT%H:%M:%SZ', COALESCE(updated_at, created_at, 'now'))
        FROM jobs
        WHERE status IS NOT NULL;
    """,
)


class Database:
    """Handle SQLite database operations"""

    # Seconds a connection waits for another one's write lock before giving
    # up with "database is locked" (sqlite3's own default).
    busy_timeout: float = 5.0

    def __init__(self, db_path: str):
        self.db_path = db_path

    def connect(self) -> sqlite3.Connection:
        """Open a connection with dict-like rows and foreign keys enforced."""
        # check_same_thread=False: FastAPI may run a request's dependency and
        # endpoint on different worker threads; each request has its own connection.
        conn = sqlite3.connect(self.db_path, timeout=self.busy_timeout, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        # SQLite ignores foreign keys (and ON DELETE CASCADE) unless enabled per connection.
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def close(self):
        """Kept for callers of the old API; connections are closed by their owner."""

    def schema_version(self) -> int:
        """Return the schema version stored in the database file."""
        conn = self.connect()
        try:
            return conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()

    def initialize_schema(self) -> None:
        """Apply every migration the database has not seen yet."""
        conn = self.connect()
        try:
            current = conn.execute("PRAGMA user_version").fetchone()[0]
            for version in range(current + 1, len(MIGRATIONS) + 1):
                # One transaction per migration: it applies fully or not at all.
                conn.executescript(
                    f"BEGIN;\n{MIGRATIONS[version - 1]}\nPRAGMA user_version = {version};\nCOMMIT;"
                )
                logger.info("Database migrated to schema version %d", version)
        finally:
            conn.close()


# Global database instance
db = Database(DATABASE_PATH)


def get_db() -> Iterator[sqlite3.Connection]:
    """FastAPI dependency: one connection per request, always closed."""
    connection = db.connect()
    try:
        yield connection
    finally:
        connection.close()


# Annotated dependency so endpoints just declare `conn: DbConn`.
DbConn = Annotated[sqlite3.Connection, Depends(get_db)]
