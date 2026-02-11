"""
Power Dialer Leads API.

Endpoints for:
- Zapier webhook ingestion from Google Sheets (Meta Ads leads)
- Lead management and status updates
- Duplicate detection
- Statistics and reporting
"""

import logging
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends, Query, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import func, case, or_

import uuid

from app.db.session import get_db, SessionLocal
from app.core.security import verify_zapier_webhook, get_current_active_user
from app.models.sqlalchemy_models import PowerDialerLead, User, FacilityRepAssignmentDB, Facility
from app.models.power_dialer_schemas import (
    ZapierLeadPayload,
    BulkZapierPayload,
    PowerDialerLeadResponse,
    WebhookResponse,
    BulkWebhookResponse,
    LeadStatsResponse,
    FacilityLeadCount,
    LeadStatusUpdate,
    DialerLeadStatus,
    PowerDialerLeadUpdate,
    KeepInDialerToggle,
)
from app.config.agent_cadences import get_age_group_for_lead, get_max_attempts_for_age_group
from app.services.lead_column_mapper import map_zapier_payload_to_lead
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
from app.services.org_resolver import resolve_organization_id
from app.models.sqlalchemy_models import LeadMessage
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/power-dialer-leads", tags=["Power Dialer Leads"])


# =============================================================================
# Access Control Helpers
# =============================================================================

def is_admin_user(user: User) -> bool:
    """Check if user has admin privileges (unrestricted lead access).

    Note: rep_admin role does NOT get unrestricted access - they still see
    only their assigned facilities. Only clearpath_employee and superusers
    can see all leads across all facilities.
    """
    return user.is_superuser or user.role == 'clearpath_employee'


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
            existing = app_db.query(Facility).filter(
                Facility.name == facility_name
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
            new_facility = Facility(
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
# Background Tasks
# =============================================================================

async def _send_welcome_message_background(
    lead_id: int,
    phone_number: str,
    full_name: str = None,
    facility_name: str = None,
    organization_id: str = None,
):
    """
    Background task to send welcome message via Mac Mini fleet.
    Uses a new DB session since background tasks run after response is sent.
    """
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        # Get current hour to determine business hours message
        # Using local system time (Pacific/Eastern)
        now = datetime.now()
        hour = now.hour
        in_business_hours = 10 <= hour < 18  # 10 AM - 6 PM local time

        # Build welcome message based on business hours
        if in_business_hours:
            message = f"Hi {full_name}, welcome to {facility_name}! You should be receiving a call shortly."
        else:
            message = f"Hi {full_name}, welcome to {facility_name}! You should be receiving a call once our offices open."

        # Send message via Mac Mini fleet
        fleet_manager = get_mac_mini_fleet_manager()
        result = await fleet_manager.send_message(
            to_phone=phone_number,
            content=message,
        )

        if result:
            # Record message in app database
            db_message = LeadMessage(
                lead_id=lead_id,
                organization_id=organization_id,
                direction='outbound',
                content=message,
                message_provider='mac_mini',
                mac_mini_device_id=result.get('device_id'),
                mac_mini_phone_number=result.get('from_phone'),
                status='sent',
                sent_at=datetime.utcnow(),
            )
            db.add(db_message)
            db.commit()

            # Update lead's welcome message tracking
            lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
            if lead:
                lead.welcome_message_sent_at = datetime.utcnow()
                lead.welcome_message_id = result.get('message_id')
                lead.welcome_message_status = 'sent'
                db.commit()

            logger.info(f"Sent welcome message to lead {lead_id} ({full_name}) at {facility_name}")
        else:
            logger.error(f"Failed to send welcome message to lead {lead_id}")

    except Exception as e:
        logger.error(f"Background task failed to send welcome message for lead {lead_id}: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()


# =============================================================================
# Zapier Webhook Endpoints
# =============================================================================

@router.post("/webhook", response_model=WebhookResponse)
async def ingest_lead_webhook(
    payload: ZapierLeadPayload,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _auth: str = Depends(verify_zapier_webhook)
):
    """
    Zapier webhook endpoint for ingesting leads from Google Sheets.

    Configure Zapier to:
    1. Monitor Google Sheet for new rows (trigger: "New Spreadsheet Row")
    2. Include 'sheet_name' field with the tab name
    3. Send POST to this endpoint with X-Webhook-Secret header

    Handles:
    - Meta Ads prefix stripping (l:, ag:, as:, c:, f:, p:)
    - Phone number normalization to E.164 format
    - State normalization to 2-letter codes
    - Duplicate detection by meta_lead_id + form_id
    """
    try:
        # Convert payload to dict and map columns
        payload_dict = payload.model_dump(exclude_none=True)

        logger.info("=" * 80)
        logger.info("RECEIVED ZAPIER WEBHOOK")
        logger.info(f"Sheet name: {payload.sheet_name}")
        logger.info(f"Payload keys: {list(payload_dict.keys())}")
        logger.info(f"Full payload: {payload_dict}")
        logger.info("=" * 80)

        mapped_data = map_zapier_payload_to_lead(payload_dict)

        # Validate phone number exists
        if not mapped_data.get('phone_number'):
            logger.warning(f"No valid phone number in payload from sheet: {payload.sheet_name}")
            return WebhookResponse(
                success=False,
                message="No valid phone number found in payload",
                is_duplicate=False
            )

        # Resolve organization from facility name
        facility = mapped_data.get('facility_name')
        org_id = resolve_organization_id(db, facility)

        # Check for duplicates by meta_lead_id + form_id (exact same lead)
        meta_lead_id = mapped_data.get('meta_lead_id')
        form_id = mapped_data.get('form_id')

        if meta_lead_id and form_id:
            existing_lead = db.query(PowerDialerLead).filter(
                PowerDialerLead.meta_lead_id == meta_lead_id,
                PowerDialerLead.form_id == form_id,
                PowerDialerLead.organization_id == org_id
            ).first()

            if existing_lead:
                logger.info(f"Duplicate lead detected: meta_lead_id={meta_lead_id}, form_id={form_id}")
                return WebhookResponse(
                    success=True,
                    message="Duplicate lead - same meta_lead_id and form_id already exists",
                    lead_id=existing_lead.id,
                    is_duplicate=True,
                    duplicate_of=existing_lead.id
                )

        # Also check for duplicate phone + facility (different lead, same person)
        phone_normalized = mapped_data['phone_number']

        existing_by_phone = db.query(PowerDialerLead).filter(
            PowerDialerLead.phone_number == phone_normalized,
            PowerDialerLead.facility_name == facility,
            PowerDialerLead.is_duplicate == False,
            PowerDialerLead.organization_id == org_id
        ).first()

        # Create new lead
        new_lead = PowerDialerLead(
            organization_id=org_id,
            meta_lead_id=mapped_data.get('meta_lead_id'),
            form_id=mapped_data.get('form_id'),
            ad_id=mapped_data.get('ad_id'),
            adset_id=mapped_data.get('adset_id'),
            campaign_id=mapped_data.get('campaign_id'),
            ad_name=mapped_data.get('ad_name'),
            adset_name=mapped_data.get('adset_name'),
            campaign_name=mapped_data.get('campaign_name'),
            form_name=mapped_data.get('form_name'),
            full_name=mapped_data.get('full_name'),
            phone_number=mapped_data['phone_number'],
            phone_raw=mapped_data.get('phone_raw'),
            state=mapped_data.get('state'),
            created_time=mapped_data.get('created_time'),
            platform=mapped_data.get('platform'),
            is_organic=mapped_data.get('is_organic', False),
            sheet_name=mapped_data['sheet_name'],
            facility_name=mapped_data.get('facility_name'),
            facility_transfer_number=mapped_data.get('facility_transfer_number'),
            meta_lead_status=mapped_data.get('meta_lead_status'),
            dialer_status='new',
            max_attempts=5,
            form_responses=mapped_data.get('form_responses'),  # Custom form questions
            is_duplicate=existing_by_phone is not None,
            duplicate_of_id=existing_by_phone.id if existing_by_phone else None,
        )

        db.add(new_lead)
        db.commit()
        db.refresh(new_lead)

        # Send welcome message via Mac Mini fleet (only for new, non-duplicate leads)
        if not existing_by_phone:  # Only send for non-duplicate leads
            background_tasks.add_task(
                _send_welcome_message_background,
                lead_id=new_lead.id,
                phone_number=new_lead.phone_number,
                full_name=new_lead.full_name,
                facility_name=new_lead.facility_name,
                organization_id=org_id,
            )

        # Ensure facility exists in the facilities table (for the Facilities tab)
        ensure_facility_exists(facility, mapped_data.get('facility_transfer_number'), organization_id=org_id)

        if existing_by_phone:
            logger.info(f"Created duplicate lead {new_lead.id} (same phone as {existing_by_phone.id}) for {facility}")
            return WebhookResponse(
                success=True,
                message="Lead created but marked as duplicate (same phone number exists for this facility)",
                lead_id=new_lead.id,
                is_duplicate=True,
                duplicate_of=existing_by_phone.id
            )

        logger.info(f"Created PowerDialerLead {new_lead.id} for {facility}: {phone_normalized}")

        return WebhookResponse(
            success=True,
            message="Lead created successfully",
            lead_id=new_lead.id,
            is_duplicate=False
        )

    except Exception as e:
        logger.error(f"Error ingesting lead: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to ingest lead: {str(e)}")


@router.post("/webhook/bulk", response_model=BulkWebhookResponse)
async def ingest_leads_bulk(
    payload: BulkZapierPayload,
    db: Session = Depends(get_db),
    _auth: str = Depends(verify_zapier_webhook)
):
    """
    Bulk webhook endpoint for batch lead ingestion.

    Use when importing multiple leads at once or for manual imports.
    """
    created = 0
    duplicates = 0
    errors = []
    facilities_to_sync = {}  # Track unique facilities: {name: transfer_number}

    for idx, lead_payload in enumerate(payload.leads):
        try:
            payload_dict = lead_payload.model_dump(exclude_none=True)
            mapped_data = map_zapier_payload_to_lead(payload_dict)

            if not mapped_data.get('phone_number'):
                errors.append(f"Row {idx}: No valid phone number")
                continue

            # Resolve organization from facility name
            facility = mapped_data.get('facility_name')
            org_id = resolve_organization_id(db, facility)

            # Check for exact duplicate (same meta_lead_id + form_id)
            meta_lead_id = mapped_data.get('meta_lead_id')
            form_id = mapped_data.get('form_id')

            if meta_lead_id and form_id:
                existing = db.query(PowerDialerLead).filter(
                    PowerDialerLead.meta_lead_id == meta_lead_id,
                    PowerDialerLead.form_id == form_id,
                    PowerDialerLead.organization_id == org_id
                ).first()

                if existing:
                    duplicates += 1
                    continue

            # Check for phone duplicate
            phone_normalized = mapped_data['phone_number']

            existing_by_phone = db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_number == phone_normalized,
                PowerDialerLead.facility_name == facility,
                PowerDialerLead.is_duplicate == False,
                PowerDialerLead.organization_id == org_id
            ).first()

            new_lead = PowerDialerLead(
                organization_id=org_id,
                meta_lead_id=mapped_data.get('meta_lead_id'),
                form_id=mapped_data.get('form_id'),
                ad_id=mapped_data.get('ad_id'),
                adset_id=mapped_data.get('adset_id'),
                campaign_id=mapped_data.get('campaign_id'),
                ad_name=mapped_data.get('ad_name'),
                adset_name=mapped_data.get('adset_name'),
                campaign_name=mapped_data.get('campaign_name'),
                form_name=mapped_data.get('form_name'),
                full_name=mapped_data.get('full_name'),
                phone_number=mapped_data['phone_number'],
                phone_raw=mapped_data.get('phone_raw'),
                state=mapped_data.get('state'),
                created_time=mapped_data.get('created_time'),
                platform=mapped_data.get('platform'),
                is_organic=mapped_data.get('is_organic', False),
                sheet_name=mapped_data['sheet_name'],
                facility_name=mapped_data.get('facility_name'),
                facility_transfer_number=mapped_data.get('facility_transfer_number'),
                meta_lead_status=mapped_data.get('meta_lead_status'),
                dialer_status='new',
                max_attempts=5,
                form_responses=mapped_data.get('form_responses'),  # Custom form questions
                is_duplicate=existing_by_phone is not None,
                duplicate_of_id=existing_by_phone.id if existing_by_phone else None,
            )

            db.add(new_lead)
            created += 1

            # Track facility for syncing after commit
            if facility and facility not in facilities_to_sync:
                facilities_to_sync[facility] = mapped_data.get('facility_transfer_number')

        except Exception as e:
            errors.append(f"Row {idx}: {str(e)}")

    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

    # Ensure all facilities exist in the facilities table
    for fac_name, transfer_number in facilities_to_sync.items():
        fac_org_id = resolve_organization_id(db, fac_name)
        ensure_facility_exists(fac_name, transfer_number, organization_id=fac_org_id)

    return BulkWebhookResponse(
        success=len(errors) == 0,
        total_received=len(payload.leads),
        leads_created=created,
        duplicates_skipped=duplicates,
        errors=errors[:10]  # Limit error messages
    )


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

    if not include_duplicates:
        query = query.filter(PowerDialerLead.is_duplicate == False)

    # Apply facility-based access control for non-admin users
    if not is_admin_user(current_user):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if not assigned_facilities:
            logger.warning(f"Rep {current_user.id} ({current_user.email}) has no facility assignments")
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

    # Filter by age group if specified
    if age_group and age_group != 'all':
        config = AGE_GROUP_CONFIGS.get(age_group)
        if config:
            now = datetime.utcnow()
            min_age_hours = config["age_min_hours"]
            max_age_hours = config["age_max_hours"]

            # Filter for leads within the age group's time range
            if max_age_hours != float('inf'):
                min_created = now - timedelta(hours=max_age_hours)
                query = query.filter(effective_created >= min_created)

            max_created = now - timedelta(hours=min_age_hours)
            query = query.filter(effective_created < max_created)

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
            PowerDialerLead.attempts.is_(None),
            # Keep claimed/contacted/not_interested leads visible (they're already out of rotation)
            PowerDialerLead.dialer_status.in_(['claimed', 'contacted', 'not_interested', 'invalid', 'duplicate'])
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
        results.append(response)
    return results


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
    if not is_admin_user(current_user):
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
    if not is_admin_user(current_user):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if lead.facility_name not in assigned_facilities:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to leads from this facility"
            )

    response = PowerDialerLeadResponse.model_validate(lead)
    response.max_attempts = _compute_dynamic_max_attempts(lead)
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
    if not is_admin_user(current_user):
        assigned_facilities = get_rep_facility_names(current_user.id, db)
        if lead.facility_name not in assigned_facilities:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to leads from this facility"
            )

    # Update only provided fields
    update_dict = update_data.model_dump(exclude_unset=True)
    for field, value in update_dict.items():
        if hasattr(lead, field):
            setattr(lead, field, value)

    lead.updated_at = datetime.utcnow()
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
    if not is_admin_user(current_user):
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

    # Normalize phone to both E.164 and 10-digit formats for matching
    phones_to_check = []
    normalized = normalize_phone_to_e164(phone_number)
    if normalized:
        phones_to_check.append(normalized)
        ten_digit = normalized.replace('+1', '')
        phones_to_check.append(ten_digit)
    else:
        # Try as-is if normalization fails
        phones_to_check.append(phone_number)

    # Find all matching leads
    matching_leads = db.query(PowerDialerLead).filter(
        PowerDialerLead.phone_number.in_(phones_to_check),
        PowerDialerLead.organization_id == ctx.org_id
    ).all()

    if not matching_leads:
        raise HTTPException(status_code=404, detail=f"No leads found with phone number {phone_number}")

    # Check facility-based access control for non-admin users
    if not is_admin_user(current_user):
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
    if not is_admin_user(current_user):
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
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """Delete a lead by ID."""
    lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id, PowerDialerLead.organization_id == ctx.org_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    db.delete(lead)
    db.commit()

    return {"success": True, "message": f"Lead {lead_id} deleted"}
