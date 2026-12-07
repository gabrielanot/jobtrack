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
)


class Database:
    """Handle SQLite database operations"""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def connect(self) -> sqlite3.Connection:
        """Open a connection with dict-like rows and foreign keys enforced."""
        # check_same_thread=False: FastAPI may run a request's dependency and
        # endpoint on different worker threads; each request has its own connection.
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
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
