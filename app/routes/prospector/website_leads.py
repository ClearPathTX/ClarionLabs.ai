"""
Website Leads Dashboard Endpoints

Provides endpoints for managing website contact and assessment submissions,
including statistics, listing, detailed views, and importing leads to My Leads.
"""

from datetime import datetime, timedelta
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, Prospect, WebsiteContact, WebsiteAssessment
from app.core.tenant import TenantContext, get_tenant_context, apply_org_filter
from .schemas import (
    WebsiteContactResponse,
    WebsiteAssessmentResponse,
    WebsiteLeadsStats,
    ImportWebsiteLeadRequest,
    ImportWebsiteLeadResponse,
    CreateCustomLeadRequest,
    CreateCustomLeadResponse,
)

router = APIRouter()


@router.get(
    "/website-leads/stats",
    response_model=WebsiteLeadsStats,
    tags=["Lead Prospector - Website Leads"],
)
async def get_website_leads_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get statistics for website leads including contacts and assessments."""
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())

    # Contact statistics
    base_contacts = db.query(WebsiteContact).filter(
        WebsiteContact.organization_id == ctx.org_id
    )
    total_contacts = base_contacts.count()
    contacts_today = base_contacts.filter(WebsiteContact.created_at >= today_start).count()
    contacts_this_week = base_contacts.filter(WebsiteContact.created_at >= week_start).count()

    # Assessment statistics
    base_assessments = db.query(WebsiteAssessment).filter(
        WebsiteAssessment.organization_id == ctx.org_id
    )
    total_assessments = base_assessments.count()
    assessments_today = base_assessments.filter(WebsiteAssessment.created_at >= today_start).count()
    assessments_this_week = base_assessments.filter(WebsiteAssessment.created_at >= week_start).count()

    # Service type breakdown
    rows = (
        db.query(WebsiteAssessment.service_type, func.count(WebsiteAssessment.id))
        .filter(WebsiteAssessment.organization_id == ctx.org_id)
        .group_by(WebsiteAssessment.service_type)
        .all()
    )
    service_type_breakdown = {row[0]: row[1] for row in rows}

    return WebsiteLeadsStats(
        total_contacts=total_contacts,
        contacts_today=contacts_today,
        contacts_this_week=contacts_this_week,
        total_assessments=total_assessments,
        assessments_today=assessments_today,
        assessments_this_week=assessments_this_week,
        service_type_breakdown=service_type_breakdown,
    )


@router.get(
    "/website-leads/contacts",
    response_model=list[WebsiteContactResponse],
    tags=["Lead Prospector - Website Leads"],
)
async def list_website_contacts(
    search: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List website contact form submissions."""
    query = db.query(WebsiteContact).filter(
        WebsiteContact.organization_id == ctx.org_id
    )

    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                WebsiteContact.name.ilike(term),
                WebsiteContact.email.ilike(term),
                WebsiteContact.phone.ilike(term),
            )
        )

    contacts = query.order_by(WebsiteContact.created_at.desc()).offset(skip).limit(limit).all()

    return [
        WebsiteContactResponse(
            id=c.id,
            name=c.name,
            email=c.email,
            phone=c.phone,
            message=c.message,
            created_at=c.created_at,
        )
        for c in contacts
    ]


@router.get(
    "/website-leads/assessments",
    response_model=list[WebsiteAssessmentResponse],
    tags=["Lead Prospector - Website Leads"],
)
async def list_website_assessments(
    search: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """List website assessment form submissions."""
    query = db.query(WebsiteAssessment).filter(
        WebsiteAssessment.organization_id == ctx.org_id
    )

    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                WebsiteAssessment.contact_name.ilike(term),
                WebsiteAssessment.contact_email.ilike(term),
                WebsiteAssessment.contact_phone.ilike(term),
                WebsiteAssessment.contact_company.ilike(term),
            )
        )

    assessments = query.order_by(WebsiteAssessment.created_at.desc()).offset(skip).limit(limit).all()

    return [
        WebsiteAssessmentResponse(
            id=a.id,
            service_type=a.service_type,
            answers=a.answers or {},
            contact_name=a.contact_name,
            contact_email=a.contact_email,
            contact_phone=a.contact_phone,
            contact_company=a.contact_company,
            notes=a.notes,
            created_at=a.created_at,
        )
        for a in assessments
    ]


@router.get(
    "/website-leads/contacts/{contact_id}",
    response_model=WebsiteContactResponse,
    tags=["Lead Prospector - Website Leads"],
)
async def get_website_contact(
    contact_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get a specific website contact submission."""
    contact = db.query(WebsiteContact).filter(
        WebsiteContact.id == contact_id,
        WebsiteContact.organization_id == ctx.org_id,
    ).first()

    if not contact:
        raise HTTPException(status_code=404, detail="Website contact not found")

    return WebsiteContactResponse(
        id=contact.id,
        name=contact.name,
        email=contact.email,
        phone=contact.phone,
        message=contact.message,
        created_at=contact.created_at,
    )


@router.get(
    "/website-leads/assessments/{assessment_id}",
    response_model=WebsiteAssessmentResponse,
    tags=["Lead Prospector - Website Leads"],
)
async def get_website_assessment(
    assessment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Get a specific website assessment submission."""
    assessment = db.query(WebsiteAssessment).filter(
        WebsiteAssessment.id == assessment_id,
        WebsiteAssessment.organization_id == ctx.org_id,
    ).first()

    if not assessment:
        raise HTTPException(status_code=404, detail="Website assessment not found")

    return WebsiteAssessmentResponse(
        id=assessment.id,
        service_type=assessment.service_type,
        answers=assessment.answers or {},
        contact_name=assessment.contact_name,
        contact_email=assessment.contact_email,
        contact_phone=assessment.contact_phone,
        contact_company=assessment.contact_company,
        notes=assessment.notes,
        created_at=assessment.created_at,
    )


@router.post(
    "/website-leads/import",
    response_model=ImportWebsiteLeadResponse,
    tags=["Lead Prospector - Website Leads"],
)
async def import_website_lead(
    request: ImportWebsiteLeadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Import a website contact or assessment as a prospect in My Leads."""
    if request.contact_id:
        contact = db.query(WebsiteContact).filter(
            WebsiteContact.id == request.contact_id,
            WebsiteContact.organization_id == ctx.org_id,
        ).first()
        if not contact:
            raise HTTPException(status_code=404, detail="Website contact not found")

        prospect = Prospect(
            place_id=f"website_contact_{uuid.uuid4().hex[:12]}",
            name=contact.name,
            phone=contact.phone,
            notes=contact.message,
            lead_status="new",
            is_saved=True,
            saved_at=datetime.utcnow(),
            organization_id=ctx.org_id,
            user_id=current_user.id,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

    elif request.assessment_id:
        assessment = db.query(WebsiteAssessment).filter(
            WebsiteAssessment.id == request.assessment_id,
            WebsiteAssessment.organization_id == ctx.org_id,
        ).first()
        if not assessment:
            raise HTTPException(status_code=404, detail="Website assessment not found")

        notes_parts = [f"Service: {assessment.service_type}"]
        if assessment.notes:
            notes_parts.append(assessment.notes)
        for key, val in (assessment.answers or {}).items():
            notes_parts.append(f"{key}: {val}")

        prospect = Prospect(
            place_id=f"website_assessment_{uuid.uuid4().hex[:12]}",
            name=assessment.contact_name,
            phone=assessment.contact_phone,
            notes="\n".join(notes_parts),
            lead_status="new",
            is_saved=True,
            saved_at=datetime.utcnow(),
            organization_id=ctx.org_id,
            user_id=current_user.id,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

    else:
        raise HTTPException(
            status_code=400,
            detail="Provide either contact_id or assessment_id"
        )

    db.add(prospect)
    db.commit()
    db.refresh(prospect)

    return ImportWebsiteLeadResponse(
        success=True,
        message="Successfully imported as a new lead",
        prospect_id=prospect.id,
    )


@router.post(
    "/leads/create",
    response_model=CreateCustomLeadResponse,
    tags=["Lead Prospector - Website Leads"],
)
async def create_custom_lead(
    request: CreateCustomLeadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Create a new lead manually."""
    prospect = Prospect(
        place_id=f"custom_lead_{uuid.uuid4().hex[:12]}",
        name=request.name,
        phone=request.phone,
        website=request.website,
        has_website=bool(request.website),
        notes=request.notes,
        lead_status=request.lead_status or "new",
        is_saved=True,
        saved_at=datetime.utcnow(),
        organization_id=ctx.org_id,
        user_id=current_user.id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    db.add(prospect)
    db.commit()
    db.refresh(prospect)

    return CreateCustomLeadResponse(
        success=True,
        message="Lead created successfully",
        prospect_id=prospect.id,
    )
