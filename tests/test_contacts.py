"""Contact endpoint tests."""


def add_contact(client, job_id, **overrides):
    payload = {"name": "Sam Lee", "role": "Recruiter", "email": "sam@example.com"}
    return client.post(f"/api/jobs/{job_id}/contacts", json={**payload, **overrides})


def test_create_and_list_contacts(client, job_id):
    response = add_contact(client, job_id)
    assert response.status_code == 201
    assert response.json()["job_id"] == job_id

    add_contact(client, job_id, name="Alex Kim", role="Hiring manager")

    contacts = client.get(f"/api/jobs/{job_id}/contacts").json()
    assert [c["name"] for c in contacts] == ["Alex Kim", "Sam Lee"]


def test_update_contact_changes_only_sent_fields(client, job_id):
    contact_id = add_contact(client, job_id).json()["id"]

    response = client.put(f"/api/contacts/{contact_id}", json={"phone": "555-0100", "role": None})
    assert response.status_code == 200

    contact = response.json()
    assert contact["phone"] == "555-0100"
    assert contact["role"] is None
    assert contact["email"] == "sam@example.com"


def test_contact_name_is_required(client, job_id):
    assert add_contact(client, job_id, name="").status_code == 422

    contact_id = add_contact(client, job_id).json()["id"]
    assert client.put(f"/api/contacts/{contact_id}", json={"name": None}).status_code == 422


def test_delete_contact(client, job_id):
    contact_id = add_contact(client, job_id).json()["id"]

    assert client.delete(f"/api/contacts/{contact_id}").status_code == 204
    assert client.delete(f"/api/contacts/{contact_id}").status_code == 404


def test_contacts_require_an_existing_job(client):
    assert client.get("/api/jobs/999/contacts").status_code == 404
    assert add_contact(client, 999).status_code == 404


def test_deleting_a_job_removes_its_contacts(client, job_id):
    contact_id = add_contact(client, job_id).json()["id"]

    client.delete(f"/api/jobs/{job_id}")

    assert client.put(f"/api/contacts/{contact_id}", json={"role": "x"}).status_code == 404
