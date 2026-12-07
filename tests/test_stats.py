"""Analytics endpoint tests."""


def add_job(client, *statuses):
    """Create a job and walk it through the given statuses."""
    job = client.post("/api/jobs", json={"company": "Acme", "position": "Engineer"}).json()
    for status in statuses:
        client.put(f"/api/jobs/{job['id']}", json={"status": status})
    return job


def funnel(client):
    return {step["stage"]: step for step in client.get("/api/stats").json()["funnel"]}


def test_stats_counts_jobs_by_current_status(client):
    add_job(client)
    add_job(client, "applied")
    add_job(client, "applied", "rejected")

    stats = client.get("/api/stats").json()
    assert stats["total_jobs"] == 3
    assert stats["by_status"] == {"wishlist": 1, "applied": 1, "rejected": 1}


def test_funnel_is_empty_without_applications(client):
    add_job(client)

    steps = client.get("/api/stats").json()["funnel"]
    assert [step["stage"] for step in steps] == [
        "applied",
        "screening",
        "interviewing",
        "offer",
        "accepted",
    ]
    assert all(step["count"] == 0 and step["conversion"] is None for step in steps)


def test_funnel_counts_every_step_a_job_ever_reached(client):
    add_job(client)  # never applied
    add_job(client, "applied")
    add_job(client, "applied", "screening", "rejected")  # still counts as screened
    add_job(client, "applied", "interviewing")  # skipped screening, still passed it
    add_job(client, "applied", "screening", "interviewing", "offer", "declined")

    steps = funnel(client)
    assert {stage: step["count"] for stage, step in steps.items()} == {
        "applied": 4,
        "screening": 3,
        "interviewing": 2,
        "offer": 1,
        "accepted": 0,
    }
    assert steps["applied"]["conversion"] is None
    assert steps["screening"]["conversion"] == 0.75
    assert steps["interviewing"]["conversion"] == 0.667
    assert steps["accepted"]["conversion"] == 0.0
    assert steps["screening"]["label"] == "Screening"


def test_funnel_forgets_deleted_jobs(client):
    job = add_job(client, "applied")
    client.delete(f"/api/jobs/{job['id']}")

    assert funnel(client)["applied"]["count"] == 0
