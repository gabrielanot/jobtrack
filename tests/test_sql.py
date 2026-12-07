"""
SQL and Database Tests for JobTrack
"""

import sqlite3

from backend.app.database import MIGRATIONS, Database

# The schema as it was created before migrations were versioned.
LEGACY_SCHEMA = """
    CREATE TABLE jobs (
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
    CREATE TABLE contacts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER, name TEXT, role TEXT, email TEXT, phone TEXT,
        FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    );
    CREATE TABLE interviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER, interview_date DATETIME, interview_type TEXT, notes TEXT,
        FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
    );
    CREATE TABLE resumes (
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
"""


def make_legacy_db(tmp_path) -> Database:
    """Create a pre-migrations database file holding one job."""
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY_SCHEMA)
    conn.execute(
        "INSERT INTO jobs (company, position, status) VALUES ('Acme', 'Engineer', 'applied')"
    )
    # One child row of the existing job, and one left behind by a deleted job.
    conn.executemany(
        "INSERT INTO interviews (job_id, interview_date, interview_type) VALUES (?, ?, ?)",
        [(1, "2026-01-15 10:00:00", "Phone call"), (99, "2026-01-16 10:00:00", None)],
    )
    conn.executemany(
        "INSERT INTO contacts (job_id, name) VALUES (?, ?)", [(1, "Sam"), (99, "Ghost")]
    )
    conn.commit()
    conn.close()
    return Database(str(path))


def test_database_schema(test_db):
    """Test that database schema initializes correctly"""
    conn = test_db.connect()
    try:
        # Jobs table exists but is empty
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0

        columns = [row[1] for row in conn.execute("PRAGMA table_info(jobs)")]
        assert "job_description" in columns
    finally:
        conn.close()


def test_tables_exist(test_db):
    """Test that all required tables are created"""
    conn = test_db.connect()
    try:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"jobs", "contacts", "interviews", "resumes"} <= tables

        columns = [row[1] for row in conn.execute("PRAGMA table_info(resumes)")]
        assert "content" in columns
        assert "file_type" in columns
    finally:
        conn.close()


def test_new_database_is_at_latest_version(test_db):
    assert test_db.schema_version() == len(MIGRATIONS)


def test_initialize_schema_is_idempotent(test_db):
    test_db.initialize_schema()
    assert test_db.schema_version() == len(MIGRATIONS)


def test_legacy_database_is_upgraded_and_keeps_its_data(tmp_path):
    legacy = make_legacy_db(tmp_path)
    assert legacy.schema_version() == 0

    legacy.initialize_schema()

    assert legacy.schema_version() == len(MIGRATIONS)
    conn = legacy.connect()
    try:
        job = conn.execute("SELECT company, status FROM jobs").fetchone()
        assert (job["company"], job["status"]) == ("Acme", "applied")

        # The job's current status becomes the first entry of its history.
        history = conn.execute("SELECT * FROM job_status_history").fetchall()
        assert [(h["job_id"], h["from_status"], h["to_status"]) for h in history] == [
            (1, None, "applied")
        ]
        assert history[0]["changed_at"].endswith("Z")

        # Children of existing jobs survive the table rebuild; orphans do not.
        interviews = conn.execute("SELECT * FROM interviews").fetchall()
        assert [(i["job_id"], i["interview_type"], i["outcome"]) for i in interviews] == [
            (1, "Phone call", "pending")
        ]
        contacts = conn.execute("SELECT job_id, name FROM contacts").fetchall()
        assert [tuple(c) for c in contacts] == [(1, "Sam")]
    finally:
        conn.close()


def test_deleting_a_job_cascades_to_its_children(test_db):
    conn = test_db.connect()
    try:
        with conn:
            job_id = conn.execute(
                "INSERT INTO jobs (company, position) VALUES ('Acme', 'Engineer')"
            ).lastrowid
            conn.execute("INSERT INTO contacts (job_id, name) VALUES (?, 'Sam')", (job_id,))
            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        assert conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0] == 0
    finally:
        conn.close()
