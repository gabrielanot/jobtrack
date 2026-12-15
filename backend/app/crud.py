"""
Small SQL helpers shared by the routers.

Table and column names are interpolated into the SQL text, so they must only
ever come from code (table constants and Pydantic field names), never from
request data. Values are always bound as parameters.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException

# SQLite integers are 64-bit: a larger id cannot match a row (and cannot be bound).
MAX_ID = 2**63 - 1


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """
    One transaction that holds the database write lock from its first statement.

    Use it when a write depends on what was just read: SQLite's default
    (deferred) transaction only locks at the first write, so two requests can
    both read the same row before either writes, and one acts on stale data.
    BEGIN IMMEDIATE makes the second request wait (up to the connection's busy
    timeout) until the first has committed, so its reads see the result.

    Commits when the block ends normally and rolls back on any exception,
    including a 404 or a validation error raised after a write.
    """
    # `with conn` commits or rolls back whatever transaction is open, including
    # one started explicitly: the sqlite3 module only adds its own implicit
    # BEGIN when no transaction is open.
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield conn


def fetch_or_404(conn: sqlite3.Connection, table: str, row_id: int, label: str) -> dict[str, Any]:
    """Return one row as a dict, or raise a 404 naming the resource."""
    if not 0 < row_id <= MAX_ID:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return dict(row)


def insert(conn: sqlite3.Connection, table: str, values: dict[str, Any]) -> int:
    """Insert a row and return its id."""
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values())
    )
    return cursor.lastrowid


def update(
    conn: sqlite3.Connection,
    table: str,
    row_id: int,
    values: dict[str, Any],
    *,
    touch_updated_at: bool = False,
) -> None:
    """Update the given columns of one row. Does nothing when `values` is empty."""
    if not values:
        return
    assignments = [f"{column} = ?" for column in values]
    if touch_updated_at:
        assignments.append("updated_at = CURRENT_TIMESTAMP")
    conn.execute(
        f"UPDATE {table} SET {', '.join(assignments)} WHERE id = ?",
        (*values.values(), row_id),
    )


def delete_or_404(conn: sqlite3.Connection, table: str, row_id: int, label: str) -> None:
    """Delete one row, or raise a 404 naming the resource."""
    if not 0 < row_id <= MAX_ID:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    cursor = conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail=f"{label} not found")
