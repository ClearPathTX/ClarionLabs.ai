"""
Power Dialer Leads API.

Endpoints for:
- Lead management and status updates
- Duplicate detection
- Statistics and reporting

Lead ingestion is handled by Meta leads sync (app/routes/meta_leads_api.py).
"""

import logging
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import func, case, or_

import uuid

from app.db.session import get_db, SessionLocal
from app.core.security import get_current_active_user
from app.models.sqlalchemy_models import PowerDialerLead, User, FacilityRepAssignmentDB, DialerFacility, OrganizationMember
from app.models.power_dialer_schemas import (
    PowerDialerLeadResponse,
    LeadStatsResponse,
    FacilityLeadCount,
    LeadStatusUpdate,
    DialerLeadStatus,
    PowerDialerLeadUpdate,
    KeepInDialerToggle,
)
from app.config.agent_cadences import get_age_group_for_lead, get_max_attempts_for_age_group, get_daily_target_for_age_group
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
from app.services.org_resolver import resolve_organization_id
from app.models.sqlalchemy_models import LeadMessage
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/power-dialer-leads", tags=["Power Dialer Leads"])


# =============================================================================
# Access Control Helpers
# =============================================================================

def is_admin_user(user: User, db: Optional[Session] = None) -> bool:
    """Check if user has admin privileges (unrestricted lead access).

    Returns True for:
      - Platform staff: user.is_superuser or user.role == 'clearpath_employee'.
      - Org owners / admins: organization_members.role IN ('owner', 'admin')
        for any active org membership, when ``db`` is provided.

    rep_admin and other org-membership roles below admin remain scoped to
    their facility_rep_assignments. See the matching fix in
    app/routes/crm/helpers.py for the original 2026-05-29 bug story.
    """
    if user.is_superuser or user.role == 'clearpath_employee':
        return True
    if db is None:
        return False
    has_admin_membership = (
        db.query(OrganizationMember.id)
        .filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == "active",
            OrganizationMember.role.in_(("owner", "admin")),
        )
        .first()
        is not None
    )
    return has_admin_membership


def get_rep_facility_names(rep_id: int, db: Session) -> List[str]:
    """Get facility names assigned to a rep."""
    assignments = db.query(FacilityRepAssignmentDB.facility_name).filter(
        FacilityRepAssignmentDB.rep_id == rep_id,
        FacilityRepAssignmentDB.is_active == True
    ).all()
    return [a.facility_name for a in assignments]


def _compute_dynamic_max_attempts(lead) -> int:
    """Compute max_attempts dynamically based on lead age, matching dialer service logic."""
    now = datetime.utcnow()
    effective_created = lead.created_time or lead.created_at
    if effective_created is None:
        age_hours = 9999.0
    else:
        # Handle timezone-aware datetimes
        if hasattr(effective_created, 'tzinfo') and effective_created.tzinfo is not None:
            effective_created = effective_created.replace(tzinfo=None)
        age_hours = (now - effective_created).total_seconds() / 3600

    age_group = get_age_group_for_lead(age_hours)
    return get_max_attempts_for_age_group(age_group)


def _compute_daily_target(lead) -> int:
    """Compute per-day call target based on lead age group."""
    now = datetime.utcnow()
    effective_created = lead.created_time or lead.created_at
    if effective_created is None:
        age_hours = 9999.0
    else:
        if hasattr(effective_created, 'tzinfo') and effective_created.tzinfo is not None:
            effective_created = effective_created.replace(tzinfo=None)
        age_hours = (now - effective_created).total_seconds() / 3600
    age_group = get_age_group_for_lead(age_hours)
    return get_daily_target_for_age_group(age_group)


def _compute_attempts_today(lead) -> int:
    """Return attempts_today, auto-reset to 0 if last_attempt_date != today."""
    today = datetime.utcnow().date()
    if lead.last_attempt_date != today:
        return 0
    return lead.attempts_today or 0


def ensure_facility_exists(facility_name: str, transfer_number: Optional[str] = None, organization_id: Optional[str] = None) -> None:
    """
    Ensure a facility exists in the facilities table (app_db).

    Called when new leads come in via Zapier webhook. If the facility doesn't
    exist, it's automatically created. This keeps the facilities table in sync
    with the leads coming from Meta Ads / Google Sheets.

    Args:
        facility_name: The facility name from the lead
        transfer_number: Optional transfer phone number from the lead
        organization_id: Organization ID to set on the facility
    """
    if not facility_name:
        return

    try:
        with SessionLocal() as app_db:
            # Check if facility exists
            existing = app_db.query(DialerFacility).filter(
                DialerFacility.name == facility_name
            ).first()

            if existing:
                updated = False
                # Update transfer number if we have one and the existing doesn't
                if transfer_number and not existing.transfer_number:
                    existing.transfer_number = transfer_number
                    updated = True
                # Backfill organization_id if missing
                if organization_id and not existing.organization_id:
                    existing.organization_id = organization_id
                    updated = True
                if updated:
                    existing.updated_at = datetime.utcnow()
                    app_db.commit()
                    logger.info(f"Updated facility '{facility_name}'")
                return

            # Create new facility
            new_facility = DialerFacility(
                id=str(uuid.uuid4()),
                name=facility_name,
                organization_id=organization_id,
                transfer_number=transfer_number,
                is_active=True,
                created_at=datetime.utcnow()
            )
            app_db.add(new_facility)
            app_db.commit()
            logger.info(f"Auto-created facility '{facility_name}' for org {organization_id}")

    except Exception as e:
        # Don't fail the lead ingestion if facility creation fails
        logger.error(f"Failed to ensure facility exists for '{facility_name}': {e}")


# =============================================================================
# Lead Management Endpoints (Authenticated)
# =============================================================================

@router.get("/", response_model=List[PowerDialerLeadResponse])
async def list_leads(
    status: Optional[str] = Query(None, description="Filter by dialer_status"),
    facility: Optional[str] = Query(None, description="Filter by facility name"),
    sheet_name: Optional[str] = Query(None, description="Filter by sheet name"),
    age_group: Optional[str] = Query(None, description="Filter by age group: new, recent, older, stale"),
    include_duplicates: bool = Query(False, description="Include duplicate leads"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get paginated list of power dialer leads (requires authentication)."""
    from datetime import datetime, timedelta
    from app.config.agent_cadences import AGE_GROUP_CONFIGS

    query = db.query(PowerDialerLead).filter(PowerDialerLead.organization_id == ctx.org_id)

    # Only return callable leads (in the dialer queue with actionable statuses)
    query = query.filter(PowerDialerLead.keep_in_dialer == True)
    query = query.filter(PowerDialerLead.dialer_status.in_(['new', 'retry', 'scheduled']))

    if not include_duplicates:
        query = query.filter(PowerDialerLead.is_duplicate == False)

    # Apply facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if not assigned_facilities:
            logger.warning(f"Rep user_id={current_user.id} has no facility assignments")
            return []
        query = query.filter(PowerDialerLead.facility_name.in_(assigned_facilities))
        logger.debug(f"Rep {current_user.id} filtered to facilities: {assigned_facilities}")

    if status:
        query = query.filter(PowerDialerLead.dialer_status == status)
    if facility:
        query = query.filter(PowerDialerLead.facility_name.ilike(f"%{facility}%"))
    if sheet_name:
        query = query.filter(PowerDialerLead.sheet_name == sheet_name)

    # Use created_time (Meta Ads submission) with fallback to created_at for ordering/filtering
    effective_created = func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)

    # Filter by age group(s) — supports comma-separated multi-select (e.g., "recent,stale")
    from sqlalchemy import and_  # needed for multi-group OR filter
    if age_group and age_group != 'all':
        age_groups = [ag.strip() for ag in age_group.split(",") if ag.strip()]
        age_range_filters = []
        now = datetime.utcnow()
        for ag in age_groups:
            config = AGE_GROUP_CONFIGS.get(ag)
            if not config:
                continue
            min_age_hours = config["age_min_hours"]
            max_age_hours = config["age_max_hours"]

            conditions = []
            if max_age_hours != float('inf'):
                min_created = now - timedelta(hours=max_age_hours)
                conditions.append(effective_created >= min_created)
            max_created = now - timedelta(hours=min_age_hours)
            conditions.append(effective_created < max_created)
            age_range_filters.append(and_(*conditions))

        if age_range_filters:
            query = query.filter(or_(*age_range_filters))

    # Filter out exhausted leads (attempts >= dynamic max for their age group)
    # This prevents the UI queue from showing leads that the dialer will never call
    now_for_age = datetime.utcnow()
    lead_age_hours = func.extract('epoch', now_for_age - effective_created) / 3600
    dynamic_max_attempts = case(
        (lead_age_hours < 24, 5),       # New: 5 cumulative
        (lead_age_hours < 72, 8),       # Recent: 8 cumulative
        (lead_age_hours < 168, 11),     # Older: 11 cumulative
        else_=13                        # Stale: 13 cumulative
    )
    query = query.filter(
        or_(
            PowerDialerLead.attempts < dynamic_max_attempts,
            PowerDialerLead.attempts.is_(None)
        )
    )

    # Order by created_time (actual lead submission time), not created_at (DB insert time)
    # This fixes the issue where backfilled leads with recent created_at push out newer leads
    leads = query.order_by(effective_created.desc()).offset(offset).limit(limit).all()

    # Override max_attempts with dynamic value based on lead age
    results = []
    for lead in leads:
        response = PowerDialerLeadResponse.model_validate(lead)
        response.max_attempts = _compute_dynamic_max_attempts(lead)
        response.daily_target = _compute_daily_target(lead)
        response.attempts_today = _compute_attempts_today(lead)
        results.append(response)
    return results


@router.get("/search")
async def search_leads(
    q: str = Query(..., min_length=3, description="Search term (min 3 chars)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Search all leads in the database (no facility access restrictions).

    Searches across phone_number, full_name, and facility_name.
    Available to ALL authenticated reps within the organization.
    """
    base_filter = [
        PowerDialerLead.organization_id == ctx.org_id,
        PowerDialerLead.is_duplicate == False,
    ]

    from app.core.pii_encryption import compute_pii_hash

    search_term = q.strip()
    digits_only = ''.join(filter(str.isdigit, search_term))

    search_conditions = []

    # Phone number search: exact match via hash
    if len(digits_only) >= 7:
        phone_hash = compute_pii_hash(digits_only, "phone")
        if phone_hash:
            search_conditions.append(
                PowerDialerLead.phone_number_hash == phone_hash
            )

    # Facility name search: ILIKE substring (not PII, not encrypted)
    search_conditions.append(
        PowerDialerLead.facility_name.ilike(f"%{search_term}%")
    )

    # First try hash + facility search
    query = db.query(PowerDialerLead).filter(
        *base_filter,
        or_(*search_conditions)
    )

    total = query.count()

    # If no results from hash/facility, fall back to app-level name filter
    if total == 0:
        base_query = db.query(PowerDialerLead).filter(*base_filter)
        all_leads = base_query.limit(500).all()
        search_lower = search_term.lower()
        matched = [
            l for l in all_leads
            if l.full_name and search_lower in l.full_name.lower()
        ]
        total = len(matched)
        leads = matched[offset:offset + limit]
    else:
        effective_created = func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)
        leads = query.order_by(effective_created.desc()).offset(offset).limit(limit).all()

    results = []
    for lead in leads:
        response = PowerDialerLeadResponse.model_validate(lead)
        response.max_attempts = _compute_dynamic_max_attempts(lead)
        response.daily_target = _compute_daily_target(lead)
        response.attempts_today = _compute_attempts_today(lead)
        results.append(response)

    return {
        "leads": [r.model_dump(mode='json') for r in results],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/stats", response_model=LeadStatsResponse)
async def get_lead_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get statistics about power dialer leads."""
    # Create base filter list
    base_filter = [PowerDialerLead.is_duplicate == False, PowerDialerLead.organization_id == ctx.org_id]

    # Apply facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if not assigned_facilities:
            return LeadStatsResponse(by_status={}, by_facility={}, today=0, total=0)
        base_filter.append(PowerDialerLead.facility_name.in_(assigned_facilities))

    # Total counts by status
    status_counts = db.query(
        PowerDialerLead.dialer_status,
        func.count(PowerDialerLead.id)
    ).filter(
        *base_filter
    ).group_by(PowerDialerLead.dialer_status).all()

    # Counts by facility
    facility_counts = db.query(
        PowerDialerLead.facility_name,
        func.count(PowerDialerLead.id)
    ).filter(
        *base_filter
    ).group_by(PowerDialerLead.facility_name).all()

    # Today's leads
    today_count = db.query(func.count(PowerDialerLead.id)).filter(
        *base_filter,
        func.date(PowerDialerLead.created_at) == func.current_date()
    ).scalar() or 0

    return LeadStatsResponse(
        by_status={status: count for status, count in status_counts},
        by_facility={facility or "Unknown": count for facility, count in facility_counts},
        today=today_count,
        total=sum(count for _, count in status_counts)
    )


@router.get("/{lead_id}", response_model=PowerDialerLeadResponse)
async def get_lead(
    lead_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get a single lead by ID."""
    lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id, PowerDialerLead.organization_id == ctx.org_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Check facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if lead.facility_name not in assigned_facilities:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to leads from this facility"
            )

    response = PowerDialerLeadResponse.model_validate(lead)
    response.max_attempts = _compute_dynamic_max_attempts(lead)
    response.daily_target = _compute_daily_target(lead)
    response.attempts_today = _compute_attempts_today(lead)
    return response


@router.patch("/{lead_id}/status")
async def update_lead_status(
    lead_id: int,
    status_update: LeadStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Update lead dialer status."""
    lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id, PowerDialerLead.organization_id == ctx.org_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    lead.dialer_status = status_update.status.value
    lead.updated_at = datetime.utcnow()
    db.commit()

    return {"success": True, "lead_id": lead_id, "status": status_update.status.value}


@router.patch("/{lead_id}", response_model=PowerDialerLeadResponse)
async def update_lead(
    lead_id: int,
    update_data: PowerDialerLeadUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Update a lead with CRM enhancement fields.

    Only fields provided in the request body will be updated.
    All fields are optional.
    """
    lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id, PowerDialerLead.organization_id == ctx.org_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Check facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if lead.facility_name not in assigned_facilities:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to leads from this facility"
            )

    # Update only provided fields
    update_dict = update_data.model_dump(exclude_unset=True)
    original = {k: getattr(lead, k, None) for k in update_dict}
    for field, value in update_dict.items():
        if hasattr(lead, field):
            setattr(lead, field, value)

    lead.updated_at = datetime.utcnow()
    log_audit(db, ctx.org_id, current_user.id, ACTION_UPDATE, "PowerDialerLead",
              resource_id=str(lead_id), ip_address=get_client_ip(request),
              changes=compute_changes(original, update_dict))
    db.commit()
    db.refresh(lead)

    return PowerDialerLeadResponse.model_validate(lead)


@router.patch("/{lead_id}/keep-in-dialer")
async def toggle_keep_in_dialer(
    lead_id: int,
    toggle_data: KeepInDialerToggle,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Toggle whether a lead should be kept in the dialer queue.

    This allows reps to manually control whether leads are callable in the dialer,
    independent of Salesforce status changes. Useful when a rep is manually working
    a lead and doesn't want the dialer calling them.

    The keep_in_dialer field is checked by the auto-dialer service when selecting
    leads to call. Setting it to False removes the lead from the queue without
    changing their actual status.
    """
    lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id, PowerDialerLead.organization_id == ctx.org_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Check facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if lead.facility_name not in assigned_facilities:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to leads from this facility"
            )

    # Update the keep_in_dialer flag
    lead.keep_in_dialer = toggle_data.keep_in_dialer
    lead.updated_at = datetime.utcnow()
    db.commit()

    logger.info(
        f"Rep {current_user.id} toggled keep_in_dialer={toggle_data.keep_in_dialer} "
        f"for lead {lead_id} ({lead.phone_number})"
    )

    return {
        "success": True,
        "lead_id": lead_id,
        "keep_in_dialer": toggle_data.keep_in_dialer,
        "message": f"Lead {'added to' if toggle_data.keep_in_dialer else 'removed from'} dialer queue"
    }


@router.patch("/by-phone/{phone_number}/keep-in-dialer")
async def toggle_keep_in_dialer_by_phone(
    phone_number: str,
    toggle_data: KeepInDialerToggle,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Toggle keep_in_dialer by phone number (for Salesforce Flow integration).

    This endpoint is designed for Salesforce Flows to call when the Keep_in_Dialer__c
    checkbox changes. It looks up leads by phone number and updates all matching leads.

    Accepts phone in any format (E.164 or 10-digit).
    """
    from app.routes.salesforce_webhook_api import normalize_phone_to_e164

    from app.core.pii_encryption import compute_pii_hash

    # Normalize phone and compute hash for matching
    normalized = normalize_phone_to_e164(phone_number)
    phone_for_hash = normalized if normalized else phone_number
    phone_hash = compute_pii_hash(phone_for_hash, "phone")

    # Find all matching leads via hash
    matching_leads = db.query(PowerDialerLead).filter(
        PowerDialerLead.phone_number_hash == phone_hash,
        PowerDialerLead.organization_id == ctx.org_id
    ).all()

    if not matching_leads:
        raise HTTPException(status_code=404, detail=f"No leads found with phone number {phone_number}")

    # Check facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        # Filter to only leads in assigned facilities
        matching_leads = [
            lead for lead in matching_leads
            if lead.facility_name in assigned_facilities
        ]
        if not matching_leads:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to leads with this phone number"
            )

    # Update all matching leads
    updated_count = 0
    for lead in matching_leads:
        lead.keep_in_dialer = toggle_data.keep_in_dialer
        lead.updated_at = datetime.utcnow()
        updated_count += 1

    db.commit()

    logger.info(
        f"Salesforce Flow toggled keep_in_dialer={toggle_data.keep_in_dialer} "
        f"for {updated_count} lead(s) with phone {phone_number}"
    )

    return {
        "success": True,
        "updated_count": updated_count,
        "keep_in_dialer": toggle_data.keep_in_dialer,
        "message": f"{updated_count} lead(s) {'added to' if toggle_data.keep_in_dialer else 'removed from'} dialer queue"
    }


@router.get("/facilities/list", response_model=List[FacilityLeadCount])
async def list_facilities(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Get list of all facilities/sheet names with lead counts."""
    # Create base filter list
    base_filter = [PowerDialerLead.is_duplicate == False, PowerDialerLead.organization_id == ctx.org_id]

    # Apply facility-based access control for non-admin users
    if not is_admin_user(current_user, db):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if not assigned_facilities:
            return []
        base_filter.append(PowerDialerLead.facility_name.in_(assigned_facilities))

    results = db.query(
        PowerDialerLead.facility_name,
        PowerDialerLead.sheet_name,
        func.count(PowerDialerLead.id).label('lead_count'),
        func.count(PowerDialerLead.id).filter(PowerDialerLead.dialer_status == 'new').label('new_count')
    ).filter(
        *base_filter
    ).group_by(
        PowerDialerLead.facility_name,
        PowerDialerLead.sheet_name
    ).all()

    return [
        FacilityLeadCount(
            facility_name=r.facility_name,
            sheet_name=r.sheet_name,
            total_leads=r.lead_count,
            new_leads=r.new_count or 0
        )
        for r in results
    ]


@router.delete("/{lead_id}")
async def delete_lead(
    lead_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a lead by ID."""
    lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id, PowerDialerLead.organization_id == ctx.org_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    db.delete(lead)
    log_audit(db, ctx.org_id, current_user.id, ACTION_DELETE, "PowerDialerLead",
              resource_id=str(lead_id), ip_address=get_client_ip(request))
    db.commit()

    return {"success": True, "message": f"Lead {lead_id} deleted"}
