"""
Small SQL helpers shared by the routers.

Table and column names are interpolated into the SQL text, so they must only
ever come from code (table constants and Pydantic field names), never from
request data. Values are always bound as parameters.
"""

import sqlite3
from typing import Any

from fastapi import HTTPException

# SQLite integers are 64-bit: a larger id cannot match a row (and cannot be bound).
MAX_ID = 2**63 - 1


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
