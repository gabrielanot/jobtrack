"""Job lifecycle tests."""

from datetime import UTC, datetime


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
