"""
Public Website Intake Endpoints

Accepts contact and assessment form submissions from external facility websites
(e.g. clearpathmarketing.io) without requiring authentication.

The submitting website must include an `org_slug` field so submissions are
routed to the correct tenant's Website Leads dashboard.

These endpoints are CSRF-exempt and require no Authorization header — they are
the public-facing intake for inbound leads.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import Organization, WebsiteAssessment, WebsiteContact

router = APIRouter(prefix="/website-intake", tags=["Website Intake (Public)"])


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class ContactFormSubmission(BaseModel):
    org_slug: str
    name: str
    email: EmailStr
    phone: Optional[str] = None
    message: Optional[str] = None


class AssessmentFormSubmission(BaseModel):
    org_slug: str
    service_type: str
    contact_name: str
    contact_email: EmailStr
    contact_phone: Optional[str] = None
    contact_company: Optional[str] = None
    notes: Optional[str] = None
    answers: Optional[dict] = None  # Structured Q&A responses


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_org(slug: str, db: Session) -> Organization:
    """Look up organization by slug; raise 404 if not found."""
    # Use superuser session — RLS is not active for public intake
    org = db.query(Organization).filter(Organization.slug == slug).first()
    if not org:
        raise HTTPException(status_code=404, detail=f"Organization '{slug}' not found")
    return org


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/contact")
async def submit_contact_form(
    payload: ContactFormSubmission,
    db: Session = Depends(get_db),
):
    """
    Accept a contact form submission from an external facility website.

    Writes the submission to the `contacts` table so it appears in the
    Website Leads → Contacts tab of the Lead Prospector dashboard.
    """
    org = _resolve_org(payload.org_slug, db)

    contact = WebsiteContact(
        organization_id=org.id,
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        message=payload.message,
        created_at=datetime.utcnow(),
    )

    db.add(contact)
    db.commit()
    db.refresh(contact)

    logger.info(
        f"Website contact form submitted | org={org.slug} id={contact.id} name={payload.name}"
    )

    return {"success": True, "message": "Thank you! We'll be in touch shortly.", "id": contact.id}


@router.post("/assessment")
async def submit_assessment_form(
    payload: AssessmentFormSubmission,
    db: Session = Depends(get_db),
):
    """
    Accept an assessment/intake form submission from an external facility website.

    Writes the submission to the `assessments` table so it appears in the
    Website Leads → Assessments tab of the Lead Prospector dashboard.
    """
    org = _resolve_org(payload.org_slug, db)

    assessment = WebsiteAssessment(
        organization_id=org.id,
        service_type=payload.service_type,
        contact_name=payload.contact_name,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        contact_company=payload.contact_company,
        notes=payload.notes,
        answers=payload.answers or {},
        created_at=datetime.utcnow(),
    )

    db.add(assessment)
    db.commit()
    db.refresh(assessment)

    logger.info(
        f"Website assessment form submitted | org={org.slug} id={assessment.id} "
        f"service={payload.service_type} name={payload.contact_name}"
    )

    return {
        "success": True,
        "message": "Thank you! We'll review your information and contact you soon.",
        "id": assessment.id,
    }
