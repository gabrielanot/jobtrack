"""
SQL and Database Tests for JobTrack
"""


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
