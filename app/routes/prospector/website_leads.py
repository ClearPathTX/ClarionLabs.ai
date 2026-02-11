"""
Website Leads Dashboard Endpoints

This module provides endpoints for managing website contact and assessment submissions,
including statistics, listing, detailed views, and importing leads to the prospector system.
"""

from datetime import datetime, timedelta
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, and_
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, Prospect, WebsiteContact, WebsiteAssessment
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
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
    summary="Get website leads statistics",
)
async def get_website_leads_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get statistics for website leads including contacts and assessments.

    Returns counts for:
    - Total contacts and assessments
    - Today's submissions
    - This week's submissions
    - Imported vs pending leads
    """
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())

    # Contact statistics
    contacts_q = db.query(func.count(WebsiteContact.id))
    contacts_q = apply_org_filter(contacts_q, WebsiteContact, ctx.org_id)
    total_contacts = contacts_q.scalar() or 0
    contacts_today_q = db.query(func.count(WebsiteContact.id)).filter(
        WebsiteContact.created_at >= today_start
    )
    contacts_today_q = apply_org_filter(contacts_today_q, WebsiteContact, ctx.org_id)
    contacts_today = contacts_today_q.scalar() or 0
    contacts_week_q = db.query(func.count(WebsiteContact.id)).filter(
        WebsiteContact.created_at >= week_start
    )
    contacts_week_q = apply_org_filter(contacts_week_q, WebsiteContact, ctx.org_id)
    contacts_this_week = contacts_week_q.scalar() or 0

    # Assessment statistics
    assessments_q = db.query(func.count(WebsiteAssessment.id))
    assessments_q = apply_org_filter(assessments_q, WebsiteAssessment, ctx.org_id)
    total_assessments = assessments_q.scalar() or 0
    assessments_today_q = db.query(func.count(WebsiteAssessment.id)).filter(
        WebsiteAssessment.created_at >= today_start
    )
    assessments_today_q = apply_org_filter(assessments_today_q, WebsiteAssessment, ctx.org_id)
    assessments_today = assessments_today_q.scalar() or 0
    assessments_week_q = db.query(func.count(WebsiteAssessment.id)).filter(
        WebsiteAssessment.created_at >= week_start
    )
    assessments_week_q = apply_org_filter(assessments_week_q, WebsiteAssessment, ctx.org_id)
    assessments_this_week = assessments_week_q.scalar() or 0

    # Imported contacts (those that have been converted to prospects)
    imported_contact_ids = db.query(Prospect.website_contact_id).filter(
        Prospect.website_contact_id.isnot(None)
    ).subquery()
    imported_contacts = db.query(func.count(WebsiteContact.id)).filter(
        WebsiteContact.id.in_(imported_contact_ids)
    ).scalar() or 0

    # Imported assessments (those that have been converted to prospects)
    imported_assessment_ids = db.query(Prospect.website_assessment_id).filter(
        Prospect.website_assessment_id.isnot(None)
    ).subquery()
    imported_assessments = db.query(func.count(WebsiteAssessment.id)).filter(
        WebsiteAssessment.id.in_(imported_assessment_ids)
    ).scalar() or 0

    pending_contacts = total_contacts - imported_contacts
    pending_assessments = total_assessments - imported_assessments

    return WebsiteLeadsStats(
        total_contacts=total_contacts,
        contacts_today=contacts_today,
        contacts_this_week=contacts_this_week,
        imported_contacts=imported_contacts,
        pending_contacts=pending_contacts,
        total_assessments=total_assessments,
        assessments_today=assessments_today,
        assessments_this_week=assessments_this_week,
        imported_assessments=imported_assessments,
        pending_assessments=pending_assessments,
    )


@router.get(
    "/website-leads/contacts",
    response_model=list[WebsiteContactResponse],
    tags=["Lead Prospector - Website Leads"],
    summary="List website contact submissions",
)
async def list_website_contacts(
    search: Optional[str] = Query(None, description="Search by name, email, phone, or company"),
    imported: Optional[bool] = Query(None, description="Filter by import status"),
    skip: int = Query(0, ge=0, description="Number of records to skip"),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of records to return"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    List all website contact form submissions with optional filtering.

    Supports:
    - Text search across name, email, phone, and company fields
    - Filter by import status (imported to My Leads or pending)
    - Pagination with skip and limit parameters
    """
    query = db.query(WebsiteContact)
    query = apply_org_filter(query, WebsiteContact, ctx.org_id)

    # Apply search filter
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            or_(
                WebsiteContact.first_name.ilike(search_term),
                WebsiteContact.last_name.ilike(search_term),
                WebsiteContact.email.ilike(search_term),
                WebsiteContact.phone.ilike(search_term),
                WebsiteContact.company.ilike(search_term),
            )
        )

    # Apply import status filter
    if imported is not None:
        imported_ids = db.query(Prospect.website_contact_id).filter(
            Prospect.website_contact_id.isnot(None)
        ).subquery()

        if imported:
            query = query.filter(WebsiteContact.id.in_(imported_ids))
        else:
            query = query.filter(~WebsiteContact.id.in_(imported_ids))

    # Order by most recent first
    query = query.order_by(WebsiteContact.created_at.desc())

    # Apply pagination
    contacts = query.offset(skip).limit(limit).all()

    # Check import status for each contact
    imported_contact_ids = set(
        db.query(Prospect.website_contact_id)
        .filter(Prospect.website_contact_id.isnot(None))
        .all()
    )
    imported_contact_ids = {cid[0] for cid in imported_contact_ids}

    results = []
    for contact in contacts:
        results.append(
            WebsiteContactResponse(
                id=contact.id,
                first_name=contact.first_name,
                last_name=contact.last_name,
                email=contact.email,
                phone=contact.phone,
                company=contact.company,
                message=contact.message,
                source=contact.source,
                created_at=contact.created_at,
                is_imported=contact.id in imported_contact_ids,
            )
        )

    return results


@router.get(
    "/website-leads/assessments",
    response_model=list[WebsiteAssessmentResponse],
    tags=["Lead Prospector - Website Leads"],
    summary="List website assessment submissions",
)
async def list_website_assessments(
    search: Optional[str] = Query(None, description="Search by name, email, phone, or company"),
    imported: Optional[bool] = Query(None, description="Filter by import status"),
    skip: int = Query(0, ge=0, description="Number of records to skip"),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of records to return"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    List all website assessment form submissions with optional filtering.

    Supports:
    - Text search across name, email, phone, and company fields
    - Filter by import status (imported to My Leads or pending)
    - Pagination with skip and limit parameters
    """
    query = db.query(WebsiteAssessment)
    query = apply_org_filter(query, WebsiteAssessment, ctx.org_id)

    # Apply search filter
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            or_(
                WebsiteAssessment.first_name.ilike(search_term),
                WebsiteAssessment.last_name.ilike(search_term),
                WebsiteAssessment.email.ilike(search_term),
                WebsiteAssessment.phone.ilike(search_term),
                WebsiteAssessment.company_name.ilike(search_term),
            )
        )

    # Apply import status filter
    if imported is not None:
        imported_ids = db.query(Prospect.website_assessment_id).filter(
            Prospect.website_assessment_id.isnot(None)
        ).subquery()

        if imported:
            query = query.filter(WebsiteAssessment.id.in_(imported_ids))
        else:
            query = query.filter(~WebsiteAssessment.id.in_(imported_ids))

    # Order by most recent first
    query = query.order_by(WebsiteAssessment.created_at.desc())

    # Apply pagination
    assessments = query.offset(skip).limit(limit).all()

    # Check import status for each assessment
    imported_assessment_ids = set(
        db.query(Prospect.website_assessment_id)
        .filter(Prospect.website_assessment_id.isnot(None))
        .all()
    )
    imported_assessment_ids = {aid[0] for aid in imported_assessment_ids}

    results = []
    for assessment in assessments:
        results.append(
            WebsiteAssessmentResponse(
                id=assessment.id,
                first_name=assessment.first_name,
                last_name=assessment.last_name,
                email=assessment.email,
                phone=assessment.phone,
                company_name=assessment.company_name,
                industry=assessment.industry,
                employee_count=assessment.employee_count,
                annual_revenue=assessment.annual_revenue,
                current_challenges=assessment.current_challenges,
                goals=assessment.goals,
                timeline=assessment.timeline,
                budget=assessment.budget,
                source=assessment.source,
                created_at=assessment.created_at,
                is_imported=assessment.id in imported_assessment_ids,
            )
        )

    return results


@router.get(
    "/website-leads/contacts/{contact_id}",
    response_model=WebsiteContactResponse,
    tags=["Lead Prospector - Website Leads"],
    summary="Get specific website contact",
)
async def get_website_contact(
    contact_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get detailed information about a specific website contact submission.

    Args:
        contact_id: The unique identifier of the contact submission

    Returns:
        WebsiteContactResponse with full contact details and import status

    Raises:
        HTTPException 404: If contact is not found
    """
    contact_q = db.query(WebsiteContact).filter(WebsiteContact.id == contact_id)
    contact_q = apply_org_filter(contact_q, WebsiteContact, ctx.org_id)
    contact = contact_q.first()

    if not contact:
        raise HTTPException(status_code=404, detail="Website contact not found")

    # Check if imported
    is_imported = db.query(Prospect).filter(
        Prospect.website_contact_id == contact_id
    ).first() is not None

    return WebsiteContactResponse(
        id=contact.id,
        first_name=contact.first_name,
        last_name=contact.last_name,
        email=contact.email,
        phone=contact.phone,
        company=contact.company,
        message=contact.message,
        source=contact.source,
        created_at=contact.created_at,
        is_imported=is_imported,
    )


@router.get(
    "/website-leads/assessments/{assessment_id}",
    response_model=WebsiteAssessmentResponse,
    tags=["Lead Prospector - Website Leads"],
    summary="Get specific website assessment",
)
async def get_website_assessment(
    assessment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get detailed information about a specific website assessment submission.

    Args:
        assessment_id: The unique identifier of the assessment submission

    Returns:
        WebsiteAssessmentResponse with full assessment details and import status

    Raises:
        HTTPException 404: If assessment is not found
    """
    assessment_q = db.query(WebsiteAssessment).filter(
        WebsiteAssessment.id == assessment_id
    )
    assessment_q = apply_org_filter(assessment_q, WebsiteAssessment, ctx.org_id)
    assessment = assessment_q.first()

    if not assessment:
        raise HTTPException(status_code=404, detail="Website assessment not found")

    # Check if imported
    is_imported = db.query(Prospect).filter(
        Prospect.website_assessment_id == assessment_id
    ).first() is not None

    return WebsiteAssessmentResponse(
        id=assessment.id,
        first_name=assessment.first_name,
        last_name=assessment.last_name,
        email=assessment.email,
        phone=assessment.phone,
        company_name=assessment.company_name,
        industry=assessment.industry,
        employee_count=assessment.employee_count,
        annual_revenue=assessment.annual_revenue,
        current_challenges=assessment.current_challenges,
        goals=assessment.goals,
        timeline=assessment.timeline,
        budget=assessment.budget,
        source=assessment.source,
        created_at=assessment.created_at,
        is_imported=is_imported,
    )


@router.post(
    "/website-leads/import",
    response_model=ImportWebsiteLeadResponse,
    tags=["Lead Prospector - Website Leads"],
    summary="Import website lead to My Leads",
)
async def import_website_lead(
    request: ImportWebsiteLeadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Import a website contact or assessment submission as a prospect in My Leads.

    This creates a new Prospect record from the website submission data,
    linking it back to the original contact or assessment record.

    Args:
        request: ImportWebsiteLeadRequest containing source_type and source_id

    Returns:
        ImportWebsiteLeadResponse with the created prospect details

    Raises:
        HTTPException 404: If source record is not found
        HTTPException 400: If lead has already been imported
    """
    if request.source_type == "contact":
        # Fetch the contact
        contact = db.query(WebsiteContact).filter(
            WebsiteContact.id == request.source_id
        ).first()

        if not contact:
            raise HTTPException(status_code=404, detail="Website contact not found")

        # Check if already imported
        existing = db.query(Prospect).filter(
            Prospect.website_contact_id == request.source_id
        ).first()

        if existing:
            raise HTTPException(
                status_code=400,
                detail="This contact has already been imported as a lead"
            )

        # Create prospect from contact
        prospect = Prospect(
            place_id=f"website_contact_{uuid.uuid4().hex[:12]}",
            name=contact.company or f"{contact.first_name} {contact.last_name}",
            first_name=contact.first_name,
            last_name=contact.last_name,
            email=contact.email,
            phone=contact.phone,
            source="website_contact",
            status="new",
            notes=contact.message,
            user_id=current_user.id,
            organization_id=ctx.org_id,
            website_contact_id=contact.id,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

    elif request.source_type == "assessment":
        # Fetch the assessment
        assessment = db.query(WebsiteAssessment).filter(
            WebsiteAssessment.id == request.source_id
        ).first()

        if not assessment:
            raise HTTPException(status_code=404, detail="Website assessment not found")

        # Check if already imported
        existing = db.query(Prospect).filter(
            Prospect.website_assessment_id == request.source_id
        ).first()

        if existing:
            raise HTTPException(
                status_code=400,
                detail="This assessment has already been imported as a lead"
            )

        # Build notes from assessment data
        notes_parts = []
        if assessment.industry:
            notes_parts.append(f"Industry: {assessment.industry}")
        if assessment.employee_count:
            notes_parts.append(f"Employees: {assessment.employee_count}")
        if assessment.annual_revenue:
            notes_parts.append(f"Revenue: {assessment.annual_revenue}")
        if assessment.current_challenges:
            notes_parts.append(f"Challenges: {assessment.current_challenges}")
        if assessment.goals:
            notes_parts.append(f"Goals: {assessment.goals}")
        if assessment.timeline:
            notes_parts.append(f"Timeline: {assessment.timeline}")
        if assessment.budget:
            notes_parts.append(f"Budget: {assessment.budget}")

        notes = "\n".join(notes_parts) if notes_parts else None

        # Create prospect from assessment
        prospect = Prospect(
            place_id=f"website_assessment_{uuid.uuid4().hex[:12]}",
            name=assessment.company_name or f"{assessment.first_name} {assessment.last_name}",
            first_name=assessment.first_name,
            last_name=assessment.last_name,
            email=assessment.email,
            phone=assessment.phone,
            source="website_assessment",
            status="new",
            notes=notes,
            user_id=current_user.id,
            organization_id=ctx.org_id,
            website_assessment_id=assessment.id,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid source_type. Must be 'contact' or 'assessment'"
        )

    db.add(prospect)
    db.commit()
    db.refresh(prospect)

    return ImportWebsiteLeadResponse(
        success=True,
        message=f"Successfully imported {request.source_type} as a new lead",
        prospect_id=prospect.id,
        prospect_name=prospect.name,
    )


@router.post(
    "/leads/create",
    response_model=CreateCustomLeadResponse,
    tags=["Lead Prospector - Website Leads"],
    summary="Create custom lead manually",
)
async def create_custom_lead(
    request: CreateCustomLeadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Create a new lead manually with custom information.

    This allows users to add leads that weren't captured through the website
    forms or other automated sources.

    Args:
        request: CreateCustomLeadRequest with lead details

    Returns:
        CreateCustomLeadResponse with the created prospect details
    """
    # Generate a unique place_id for custom leads
    place_id = f"custom_lead_{uuid.uuid4().hex[:12]}"

    # Build the prospect name
    if request.company_name:
        name = request.company_name
    elif request.first_name or request.last_name:
        name = f"{request.first_name or ''} {request.last_name or ''}".strip()
    else:
        name = "Unknown Lead"

    # Create the prospect
    prospect = Prospect(
        place_id=place_id,
        name=name,
        first_name=request.first_name,
        last_name=request.last_name,
        email=request.email,
        phone=request.phone,
        address=request.address,
        city=request.city,
        state=request.state,
        zip_code=request.zip_code,
        source="manual_entry",
        status="new",
        notes=request.notes,
        user_id=current_user.id,
        organization_id=ctx.org_id,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    db.add(prospect)
    db.commit()
    db.refresh(prospect)

    return CreateCustomLeadResponse(
        success=True,
        message="Successfully created new lead",
        prospect_id=prospect.id,
        prospect_name=prospect.name,
        place_id=place_id,
    )
