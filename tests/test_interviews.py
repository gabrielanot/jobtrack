"""Interview endpoint tests."""


def add_interview(client, job_id, **overrides):
    payload = {"interview_date": "2026-03-10T14:00:00", "interview_type": "technical"}
    return client.post(f"/api/jobs/{job_id}/interviews", json={**payload, **overrides})


def test_create_interview_uses_defaults(client, job_id):
    response = client.post(
        f"/api/jobs/{job_id}/interviews", json={"interview_date": "2026-03-10T14:00"}
    )
    assert response.status_code == 201

    interview = response.json()
    assert interview["job_id"] == job_id
    assert interview["interview_date"] == "2026-03-10T14:00:00"
    assert interview["interview_type"] == "other"
    assert interview["outcome"] == "pending"
    assert interview["created_at"].endswith("Z")


def test_job_interviews_are_listed_chronologically(client, job_id):
    add_interview(client, job_id, interview_date="2026-03-20T09:00:00", interview_type="final")
    add_interview(client, job_id, interview_date="2026-03-05T09:00:00")

    interviews = client.get(f"/api/jobs/{job_id}/interviews").json()
    assert [i["interview_type"] for i in interviews] == ["technical", "final"]


def test_update_interview_records_outcome(client, job_id):
    interview_id = add_interview(client, job_id).json()["id"]

    response = client.put(f"/api/interviews/{interview_id}", json={"outcome": "passed"})
    assert response.status_code == 200

    interview = response.json()
    assert interview["outcome"] == "passed"
    assert interview["interview_type"] == "technical"  # untouched


def test_interview_rejects_invalid_values(client, job_id):
    assert add_interview(client, job_id, interview_type="coffee").status_code == 422
    assert add_interview(client, job_id, outcome="maybe").status_code == 422
    # A timezone would make the stored wall-clock time ambiguous.
    assert add_interview(client, job_id, interview_date="2026-03-10T14:00:00Z").status_code == 422

    interview_id = add_interview(client, job_id).json()["id"]
    response = client.put(f"/api/interviews/{interview_id}", json={"outcome": None})
    assert response.status_code == 422


def test_interviews_across_jobs_can_be_limited_to_upcoming(client, job_id):
    other_job = client.post("/api/jobs", json={"company": "Globex", "position": "PM"}).json()
    add_interview(client, job_id, interview_date="2026-03-01T10:00:00")
    add_interview(client, other_job["id"], interview_date="2026-03-15T10:00:00")

    everything = client.get("/api/interviews").json()
    assert [i["company"] for i in everything] == ["Acme", "Globex"]

    upcoming = client.get("/api/interviews", params={"scheduled_from": "2026-03-10T00:00:00"})
    assert [(i["company"], i["position"]) for i in upcoming.json()] == [("Globex", "PM")]


def test_delete_interview(client, job_id):
    interview_id = add_interview(client, job_id).json()["id"]

    assert client.delete(f"/api/interviews/{interview_id}").status_code == 204
    assert client.delete(f"/api/interviews/{interview_id}").status_code == 404
    assert client.get(f"/api/jobs/{job_id}/interviews").json() == []


def test_interviews_require_an_existing_job(client):
    assert client.get("/api/jobs/999/interviews").status_code == 404
    assert add_interview(client, 999).status_code == 404
    assert client.put("/api/interviews/999", json={"outcome": "passed"}).status_code == 404


def test_deleting_a_job_removes_its_interviews(client, job_id):
    add_interview(client, job_id)

    client.delete(f"/api/jobs/{job_id}")

    assert client.get("/api/interviews").json() == []
