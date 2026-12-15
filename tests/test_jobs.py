"""Job lifecycle tests."""

import sqlite3
import threading
from contextlib import suppress
from datetime import UTC, datetime
from itertools import pairwise

import pytest
from fastapi import HTTPException

from backend.app import crud
from backend.app.database import db
from backend.app.models import JobUpdate
from backend.app.routers import jobs as jobs_router


def today() -> str:
    """Today's date on the database clock (UTC)."""
    return datetime.now(UTC).date().isoformat()


def create_job(client, **overrides):
    payload = {"company": "Acme", "position": "Engineer"}
    return client.post("/api/jobs", json={**payload, **overrides}).json()


def set_status(client, job_id, status):
    return client.put(f"/api/jobs/{job_id}", json={"status": status}).json()


def test_wishlist_job_has_no_application_date(client):
    assert create_job(client)["date_applied"] is None


def test_application_date_is_set_when_job_leaves_the_wishlist(client):
    job = create_job(client)

    assert set_status(client, job["id"], "applied")["date_applied"] == today()


def test_application_date_is_set_for_a_job_created_as_applied(client):
    assert create_job(client, status="applied")["date_applied"] == today()


def test_explicit_application_date_is_kept(client):
    job = create_job(client, status="applied", date_applied="2026-01-05")
    assert job["date_applied"] == "2026-01-05"

    job = create_job(client)
    response = client.put(
        f"/api/jobs/{job['id']}", json={"status": "applied", "date_applied": "2026-02-01"}
    )
    assert response.json()["date_applied"] == "2026-02-01"


def test_application_date_is_not_overwritten_by_later_stages(client):
    job = create_job(client, status="applied", date_applied="2026-01-05")

    assert set_status(client, job["id"], "interviewing")["date_applied"] == "2026-01-05"


def test_editing_other_fields_does_not_set_the_application_date(client):
    job = create_job(client)

    updated = client.put(f"/api/jobs/{job['id']}", json={"notes": "Looks promising"}).json()
    assert updated["date_applied"] is None


# ---------- Stages ----------


def test_every_stage_is_accepted(client):
    stages = [stage["value"] for stage in client.get("/api/meta").json()["stages"]]
    assert stages[:2] == ["wishlist", "applied"]

    job = create_job(client)
    for stage in stages:
        assert set_status(client, job["id"], stage)["status"] == stage


def test_unknown_status_is_rejected(client):
    response = client.post(
        "/api/jobs", json={"company": "Acme", "position": "Engineer", "status": "maybe"}
    )
    assert response.status_code == 422

    job = create_job(client)
    assert client.put(f"/api/jobs/{job['id']}", json={"status": "maybe"}).status_code == 422
    assert client.put(f"/api/jobs/{job['id']}", json={"status": None}).status_code == 422
    assert client.put(f"/api/jobs/{job['id']}", json={"company": None}).status_code == 422


def test_job_saved_with_an_unvalidated_status_can_still_be_read(client):
    job = create_job(client)
    conn = db.connect()
    with conn:
        conn.execute("UPDATE jobs SET status = 'on hold' WHERE id = ?", (job["id"],))
    conn.close()

    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "on hold"
    assert set_status(client, job["id"], "applied")["status"] == "applied"


def test_meta_marks_closing_stages(client):
    closed = {s["value"] for s in client.get("/api/meta").json()["stages"] if s["closed"]}
    assert closed == {"accepted", "declined", "rejected", "withdrawn", "ghosted"}


# ---------- Application date and closing stages ----------


def test_rejection_implies_the_job_was_applied_for(client):
    job = create_job(client)

    assert set_status(client, job["id"], "rejected")["date_applied"] == today()


def test_withdrawing_from_the_wishlist_sets_no_application_date(client):
    job = create_job(client)

    assert set_status(client, job["id"], "withdrawn")["date_applied"] is None


def test_application_date_can_be_cleared_while_changing_status(client):
    job = create_job(client)

    response = client.put(
        f"/api/jobs/{job['id']}", json={"status": "applied", "date_applied": None}
    )
    assert response.json()["date_applied"] is None


def test_resaving_an_unchanged_status_does_not_set_the_application_date(client):
    job = create_job(client, status="applied", date_applied="2026-01-05")
    client.put(f"/api/jobs/{job['id']}", json={"date_applied": None})

    # e.g. the edit form, which always sends the current status along
    updated = client.put(f"/api/jobs/{job['id']}", json={"status": "applied", "notes": "x"})
    assert updated.json()["date_applied"] is None


# ---------- Status history ----------


def history(client, job_id):
    entries = client.get(f"/api/jobs/{job_id}/history").json()
    return [(entry["from_status"], entry["to_status"]) for entry in entries]


def test_new_job_starts_its_history(client):
    job = create_job(client, status="applied")

    assert history(client, job["id"]) == [(None, "applied")]


def test_each_status_change_is_appended_to_the_history(client):
    job = create_job(client)
    set_status(client, job["id"], "applied")
    set_status(client, job["id"], "interviewing")
    set_status(client, job["id"], "rejected")

    assert history(client, job["id"]) == [
        (None, "wishlist"),
        ("wishlist", "applied"),
        ("applied", "interviewing"),
        ("interviewing", "rejected"),
    ]
    entries = client.get(f"/api/jobs/{job['id']}/history").json()
    assert all(entry["changed_at"].endswith("Z") for entry in entries)


def test_history_ignores_updates_that_keep_the_status(client):
    job = create_job(client)
    set_status(client, job["id"], "wishlist")
    client.put(f"/api/jobs/{job['id']}", json={"notes": "Looks promising"})

    assert history(client, job["id"]) == [(None, "wishlist")]


def test_history_is_removed_with_its_job(client):
    job = create_job(client)
    client.delete(f"/api/jobs/{job['id']}")

    assert client.get(f"/api/jobs/{job['id']}/history").status_code == 404
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM job_status_history").fetchone()[0] == 0
    conn.close()


def test_concurrent_status_changes_record_the_status_each_one_replaced(client, monkeypatch):
    """
    Two updates of one job at the same moment, each on its own connection.

    Each request waits after reading the job until the other has read it too
    (or until it is clear the other cannot read yet). Without a lock taken
    before the read, both read "wishlist", and the second one written would
    claim to have moved the job from "wishlist" although it was already
    "applied" or "rejected" by then.
    """
    job = create_job(client)
    both_read = threading.Barrier(2, timeout=0.5)
    waited = threading.local()
    real_fetch = crud.fetch_or_404

    def fetch_then_wait_for_the_other_request(*args, **kwargs):
        row = real_fetch(*args, **kwargs)
        if not getattr(waited, "done", False):
            waited.done = True
            # A broken barrier means the other request is waiting for the lock.
            with suppress(threading.BrokenBarrierError):
                both_read.wait()
        return row

    monkeypatch.setattr(crud, "fetch_or_404", fetch_then_wait_for_the_other_request)
    errors = []

    def change_status(status):
        conn = db.connect()
        try:
            jobs_router.update_job(job["id"], JobUpdate(status=status), conn)
        except Exception as error:  # noqa: BLE001 - reported by the assertion below
            errors.append(error)
        finally:
            conn.close()

    threads = [threading.Thread(target=change_status, args=(s,)) for s in ("applied", "rejected")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    steps = history(client, job["id"])
    assert len(steps) == 3
    # Each change starts from the status the one before it left.
    for previous, following in pairwise(steps):
        assert following[0] == previous[1]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == steps[-1][1]


def test_write_transaction_rolls_back_and_releases_the_lock_on_error(client, job_id):
    conn = db.connect()
    with pytest.raises(HTTPException), crud.write_transaction(conn):
        conn.execute("UPDATE jobs SET notes = 'half done' WHERE id = ?", (job_id,))
        crud.fetch_or_404(conn, "jobs", job_id + 1000, "Job")
    assert not conn.in_transaction
    conn.close()

    # The lock is released: another request can write straight away.
    assert set_status(client, job_id, "applied")["notes"] is None


def test_updating_a_missing_job_is_a_404_and_changes_nothing(client, job_id):
    response = client.put(f"/api/jobs/{job_id + 1000}", json={"status": "applied"})

    assert response.status_code == 404
    assert set_status(client, job_id, "applied")["status"] == "applied"


# ---------- Salary range ----------


def salary_error(response):
    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["type"] == "salary_range"
    return error["msg"]


def test_salary_range_must_not_be_inverted_on_create(client):
    response = client.post(
        "/api/jobs",
        json={"company": "Acme", "position": "Engineer", "salary_min": 150000, "salary_max": 1},
    )

    assert salary_error(response) == (
        "The minimum salary (150000) cannot be higher than the maximum salary (1)."
    )
    assert client.get("/api/jobs").json() == []


def test_salary_range_may_have_one_bound_or_equal_bounds(client):
    assert create_job(client, salary_min=90000)["salary_min"] == 90000
    assert create_job(client, salary_max=90000)["salary_max"] == 90000
    equal = create_job(client, salary_min=90000, salary_max=90000)
    assert (equal["salary_min"], equal["salary_max"]) == (90000, 90000)


def test_salary_range_must_not_be_inverted_on_update(client, job_id):
    response = client.put(f"/api/jobs/{job_id}", json={"salary_min": 200, "salary_max": 100})

    assert "cannot be higher" in salary_error(response)


def test_updating_one_bound_is_checked_against_the_saved_one(client):
    job = create_job(client, salary_min=100000, salary_max=120000)
    url = f"/api/jobs/{job['id']}"

    assert "(150000)" in salary_error(client.put(url, json={"salary_min": 150000}))
    assert "(90000)" in salary_error(client.put(url, json={"salary_max": 90000}))
    # Nothing was saved, and no half-done update was left behind.
    saved = client.get(url).json()
    assert (saved["salary_min"], saved["salary_max"]) == (100000, 120000)

    assert client.put(url, json={"salary_min": 110000}).status_code == 200
    assert client.put(url, json={"salary_max": None, "salary_min": 500000}).status_code == 200


def test_rejected_salary_update_changes_nothing_else(client):
    job = create_job(client, salary_max=100)
    url = f"/api/jobs/{job['id']}"

    response = client.put(url, json={"salary_min": 200, "status": "applied", "notes": "x"})

    assert response.status_code == 422
    saved = client.get(url).json()
    assert (saved["status"], saved["notes"]) == ("wishlist", None)
    assert history(client, job["id"]) == [(None, "wishlist")]


def test_job_saved_with_an_inverted_range_can_still_be_edited(client):
    job = create_job(client)
    conn = db.connect()
    with conn:
        conn.execute(
            "UPDATE jobs SET salary_min = 200, salary_max = 100 WHERE id = ?", (job["id"],)
        )
    conn.close()
    url = f"/api/jobs/{job['id']}"

    assert client.get(url).json()["salary_min"] == 200
    assert client.put(url, json={"notes": "Still interested"}).status_code == 200
    assert client.put(url, json={"salary_max": 300}).status_code == 200


def test_salary_error_echoes_only_the_salary(client):
    job = create_job(client, salary_max=100)

    response = client.put(
        f"/api/jobs/{job['id']}",
        json={"salary_min": 200, "job_description": "Long posting. " * 1000, "notes": "x"},
    )

    salary_error(response)
    assert response.json()["detail"][0]["input"] == {"salary_min": 200}
    assert "Long posting" not in response.text


# ---------- A locked database ----------


def test_an_update_that_cannot_get_the_write_lock_is_a_503(client, job_id, monkeypatch):
    monkeypatch.setattr(db, "busy_timeout", 0.01)
    holder = db.connect()
    holder.execute("BEGIN IMMEDIATE")  # another writer holds the lock
    try:
        response = client.put(f"/api/jobs/{job_id}", json={"status": "applied"})
    finally:
        holder.rollback()
        holder.close()

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "JobTrack is busy saving other changes. Try again in a moment."
    )
    assert response.headers["Retry-After"] == "1"
    # Nothing was half-saved, and the job can be updated once the lock is free.
    assert history(client, job_id) == [(None, "wishlist")]
    assert set_status(client, job_id, "applied")["status"] == "applied"


def test_other_database_errors_are_not_reported_as_busy(client, job_id, monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(crud, "fetch_or_404", broken)

    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        client.put(f"/api/jobs/{job_id}", json={"status": "applied"})


def test_salary_error_from_a_full_request_echoes_only_the_salary(client):
    """The edit form always sends both bounds, along with every other field."""
    job = create_job(client)
    body = {
        "company": "Acme",
        "position": "Engineer",
        "salary_min": 200,
        "salary_max": 100,
        "job_description": "Long posting. " * 1000,
    }

    for response in (
        client.post("/api/jobs", json=body),
        client.put(f"/api/jobs/{job['id']}", json=body),
    ):
        salary_error(response)
        assert response.json()["detail"][0]["input"] == {"salary_min": 200, "salary_max": 100}
        assert "Long posting" not in response.text


def test_salary_range_must_not_be_upside_down(client):
    response = client.post(
        "/api/jobs",
        json={"company": "A", "position": "B", "salary_min": 200000, "salary_max": 1},
    )
    assert response.status_code == 422


def test_updating_one_end_of_the_salary_range_is_checked_against_the_other(client):
    job = client.post(
        "/api/jobs", json={"company": "A", "position": "B", "salary_min": 100000}
    ).json()
    response = client.put(f"/api/jobs/{job['id']}", json={"salary_max": 5})
    assert response.status_code == 422
    assert client.get(f"/api/jobs/{job['id']}").json()["salary_max"] is None
    assert client.put(f"/api/jobs/{job['id']}", json={"salary_max": 120000}).status_code == 200


def test_a_salary_too_large_to_store_is_refused(client):
    response = client.post(
        "/api/jobs", json={"company": "A", "position": "B", "salary_min": 10**23}
    )
    assert response.status_code == 422


def test_an_id_too_large_for_the_database_is_not_found(client):
    huge = 10**20
    assert client.get(f"/api/jobs/{huge}").status_code == 404
    assert client.delete(f"/api/jobs/{huge}").status_code == 404
    assert client.get(f"/api/jobs/{huge}/interviews").status_code == 404
