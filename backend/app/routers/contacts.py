"""Contact endpoints: the people involved in a job's hiring process."""

from fastapi import APIRouter

from .. import crud
from ..database import DbConn
from ..models import Contact, ContactCreate, ContactUpdate

router = APIRouter(prefix="/api", tags=["contacts"])

TABLE = "contacts"
LABEL = "Contact"


@router.get("/jobs/{job_id}/contacts", response_model=list[Contact])
def get_job_contacts(job_id: int, conn: DbConn):
    """Get the contacts of one job"""
    crud.fetch_or_404(conn, "jobs", job_id, "Job")
    rows = conn.execute("SELECT * FROM contacts WHERE job_id = ? ORDER BY name, id", (job_id,))
    return [dict(row) for row in rows]


@router.post("/jobs/{job_id}/contacts", response_model=Contact, status_code=201)
def create_contact(job_id: int, contact: ContactCreate, conn: DbConn):
    """Add a contact to a job"""
    crud.fetch_or_404(conn, "jobs", job_id, "Job")
    with conn:
        contact_id = crud.insert(conn, TABLE, {"job_id": job_id, **contact.model_dump()})
    return crud.fetch_or_404(conn, TABLE, contact_id, LABEL)


@router.put("/contacts/{contact_id}", response_model=Contact)
def update_contact(contact_id: int, contact_update: ContactUpdate, conn: DbConn):
    """Update a contact"""
    crud.fetch_or_404(conn, TABLE, contact_id, LABEL)
    with conn:
        crud.update(conn, TABLE, contact_id, contact_update.model_dump(exclude_unset=True))
    return crud.fetch_or_404(conn, TABLE, contact_id, LABEL)


@router.delete("/contacts/{contact_id}", status_code=204)
def delete_contact(contact_id: int, conn: DbConn):
    """Delete a contact"""
    with conn:
        crud.delete_or_404(conn, TABLE, contact_id, LABEL)
