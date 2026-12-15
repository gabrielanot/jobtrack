"""Job lifecycle tests."""

from datetime import UTC, datetime

from backend.app.database import db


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
