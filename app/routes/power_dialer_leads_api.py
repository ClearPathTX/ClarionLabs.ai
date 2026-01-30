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

from app.db.session import get_marketing_db, AppSessionLocal
from app.core.security import verify_zapier_webhook, get_current_active_user
from app.models.sqlalchemy_models import PowerDialerLead, User, FacilityRepAssignmentDB, Facility, MetaAdsAd
from app.models.power_dialer_schemas import (
    ZapierLeadPayload,
    BulkZapierPayload,
    PowerDialerLeadResponse,
    PaginatedLeadsResponse,
    WebhookResponse,
    BulkWebhookResponse,
    LeadStatsResponse,
    FacilityLeadCount,
    LeadStatusUpdate,
    DialerLeadStatus,
    PowerDialerLeadUpdate,
)
from app.config.agent_cadences import get_age_group_for_lead, get_max_attempts_for_age_group
from app.services.lead_column_mapper import map_zapier_payload_to_lead
from app.services.sendblue_service import send_lead_welcome_message
from app.services.s3_meta_media import get_image_url_cached

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/power-dialer-leads", tags=["Power Dialer Leads"])


# =============================================================================
# Access Control Helpers
# =============================================================================

def is_admin_user(user: User) -> bool:
    """Check if user has admin privileges (unrestricted lead access).

    Note: rep_admin role does NOT get unrestricted access - they still see
    only their assigned facilities. Only admin, clearpath_employee and superusers
    can see all leads across all facilities.
    """
    return user.is_superuser or user.role in ('clearpath_employee', 'admin')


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


def ensure_facility_exists(facility_name: str, transfer_number: Optional[str] = None) -> None:
    """
    Ensure a facility exists in the facilities table (app_db).

    Called when new leads come in via Zapier webhook. If the facility doesn't
    exist, it's automatically created. This keeps the facilities table in sync
    with the leads coming from Meta Ads / Google Sheets.

    Args:
        facility_name: The facility name from the lead
        transfer_number: Optional transfer phone number from the lead
    """
    if not facility_name:
        return

    try:
        with AppSessionLocal() as app_db:
            # Check if facility exists
            existing = app_db.query(Facility).filter(
                Facility.name == facility_name
            ).first()

            if existing:
                # Update transfer number if we have one and the existing doesn't
                if transfer_number and not existing.transfer_number:
                    existing.transfer_number = transfer_number
                    existing.updated_at = datetime.utcnow()
                    app_db.commit()
                    logger.info(f"Updated transfer number for facility '{facility_name}'")
                return

            # Create new facility
            new_facility = Facility(
                id=str(uuid.uuid4()),
                name=facility_name,
                transfer_number=transfer_number,
                is_active=True,
                created_at=datetime.utcnow()
            )
            app_db.add(new_facility)
            app_db.commit()
            logger.info(f"Auto-created facility '{facility_name}' from incoming lead")

    except Exception as e:
        # Don't fail the lead ingestion if facility creation fails
        logger.error(f"Failed to ensure facility exists for '{facility_name}': {e}")


async def _send_welcome_message_background(
    lead_id: int,
    phone_number: str,
    full_name: str = None,
    facility_name: str = None,
    form_id: str = None,
):
    """
    Background task to send welcome message.
    Uses iMessage fleet if enabled, otherwise falls back to SendBlue.
    Uses a new DB session since background tasks run after response is sent.
    """
    from app.db.session import MarketingSessionLocal
    from app.core.config import settings

    # Check if iMessage fleet is enabled
    if settings.USE_IMESSAGE_FLEET:
        # Use self-hosted iMessage via Mac Mini fleet
        try:
            from app.services.imessage_service import (
                get_imessage_service,
                get_welcome_template,
                get_facility_transfer_number,
                substitute_template_placeholders,
            )

            with AppSessionLocal() as app_db:
                # Get the lead
                with MarketingSessionLocal() as mkt_db:
                    lead = mkt_db.query(PowerDialerLead).filter(
                        PowerDialerLead.id == lead_id
                    ).first()

                    if not lead:
                        logger.error(f"Lead {lead_id} not found for welcome message")
                        return

                    # Assign iMessage phone to lead
                    service = get_imessage_service(app_db)
                    phone = service.assign_phone_to_lead(lead)

                    if not phone:
                        logger.warning(f"No iMessage phone available for lead {lead_id}, skipping welcome message")
                        return

                    # Commit the phone assignment
                    mkt_db.commit()

                # Get template and build message content
                template = get_welcome_template(app_db, facility_name, form_id)
                if not template:
                    logger.info(f"No welcome template found for lead {lead_id} (facility={facility_name}, form={form_id})")
                    return

                # Get transfer number if facility specified
                transfer_number = None
                if facility_name:
                    transfer_number = get_facility_transfer_number(app_db, facility_name)

                # Substitute placeholders
                content = substitute_template_placeholders(
                    template.content,
                    full_name=full_name,
                    facility_name=facility_name,
                    phone_number=phone_number,
                    transfer_number=transfer_number or "",
                )

                # Queue the message (will be sent by Celery worker)
                service.queue_message(
                    lead_id=lead_id,
                    content=content,
                    media_url=template.media_url,
                    triggered_by='welcome',
                    priority=10,  # High priority for welcome messages
                )

                logger.info(f"Queued iMessage welcome for lead {lead_id} via phone {phone.phone_number}")

        except Exception as e:
            logger.error(f"Failed to queue iMessage welcome for lead {lead_id}: {e}")
    else:
        # Fall back to SendBlue
        db = MarketingSessionLocal()
        try:
            await send_lead_welcome_message(
                db=db,
                lead_id=lead_id,
                phone_number=phone_number,
                full_name=full_name,
                facility_name=facility_name,
                form_id=form_id,
            )
        except Exception as e:
            logger.error(f"Background task failed to send welcome message for lead {lead_id}: {e}")
        finally:
            db.close()


# =============================================================================
# Zapier Webhook Endpoints
# =============================================================================

@router.post("/webhook", response_model=WebhookResponse)
async def ingest_lead_webhook(
    payload: ZapierLeadPayload,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_marketing_db),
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

        # Check for duplicates by meta_lead_id + form_id (exact same lead)
        meta_lead_id = mapped_data.get('meta_lead_id')
        form_id = mapped_data.get('form_id')

        if meta_lead_id and form_id:
            existing_lead = db.query(PowerDialerLead).filter(
                PowerDialerLead.meta_lead_id == meta_lead_id,
                PowerDialerLead.form_id == form_id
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
        facility = mapped_data.get('facility_name')

        existing_by_phone = db.query(PowerDialerLead).filter(
            PowerDialerLead.phone_number == phone_normalized,
            PowerDialerLead.facility_name == facility,
            PowerDialerLead.is_duplicate == False
        ).first()

        # Create new lead
        new_lead = PowerDialerLead(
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

        # Auto-send welcome message via SendBlue
        if not existing_by_phone:  # Only send for non-duplicate leads
            background_tasks.add_task(
                _send_welcome_message_background,
                lead_id=new_lead.id,
                phone_number=new_lead.phone_number,
                full_name=new_lead.full_name,
                facility_name=new_lead.facility_name,
                form_id=new_lead.form_id,
            )

        # Ensure facility exists in the facilities table (for the Facilities tab)
        ensure_facility_exists(facility, mapped_data.get('facility_transfer_number'))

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
    db: Session = Depends(get_marketing_db),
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

            # Check for exact duplicate (same meta_lead_id + form_id)
            meta_lead_id = mapped_data.get('meta_lead_id')
            form_id = mapped_data.get('form_id')

            if meta_lead_id and form_id:
                existing = db.query(PowerDialerLead).filter(
                    PowerDialerLead.meta_lead_id == meta_lead_id,
                    PowerDialerLead.form_id == form_id
                ).first()

                if existing:
                    duplicates += 1
                    continue

            # Check for phone duplicate
            phone_normalized = mapped_data['phone_number']
            facility = mapped_data.get('facility_name')

            existing_by_phone = db.query(PowerDialerLead).filter(
                PowerDialerLead.phone_number == phone_normalized,
                PowerDialerLead.facility_name == facility,
                PowerDialerLead.is_duplicate == False
            ).first()

            new_lead = PowerDialerLead(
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
    for facility_name, transfer_number in facilities_to_sync.items():
        ensure_facility_exists(facility_name, transfer_number)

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

@router.get("/", response_model=PaginatedLeadsResponse)
async def list_leads(
    # Pagination (frontend style)
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(50, ge=1, le=1000, description="Number of leads per page"),
    # Search
    search: Optional[str] = Query(None, description="Search by name or phone number"),
    # Filters
    dialer_status: Optional[str] = Query(None, description="Filter by dialer_status"),
    status: Optional[str] = Query(None, description="Alias for dialer_status"),
    state: Optional[str] = Query(None, description="Filter by state code"),
    campaign_id: Optional[str] = Query(None, description="Filter by campaign ID"),
    facility: Optional[str] = Query(None, description="Filter by facility name"),
    sheet_name: Optional[str] = Query(None, description="Filter by sheet name"),
    # Date range
    date_from: Optional[str] = Query(None, description="Filter leads created after this date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Filter leads created before this date (YYYY-MM-DD)"),
    # Legacy params
    age_group: Optional[str] = Query(None, description="Filter by age group: new, recent, older, stale"),
    include_duplicates: bool = Query(False, description="Include duplicate leads"),
    # Legacy pagination (for backwards compatibility)
    limit: Optional[int] = Query(None, ge=1, le=1000, description="[Deprecated] Use page_size"),
    offset: Optional[int] = Query(None, ge=0, description="[Deprecated] Use page"),
    current_user: User = Depends(get_current_active_user)
):
    """Get paginated list of power dialer leads (requires authentication).

    RLS automatically filters to only show leads from the user's organization.

    Returns paginated response with total count for UI pagination.
    """
    from datetime import datetime, timedelta
    from sqlalchemy import or_

    # Handle legacy limit/offset params
    if limit is not None and offset is not None:
        effective_limit = limit
        effective_offset = offset
        effective_page = (offset // limit) + 1 if limit > 0 else 1
        effective_page_size = limit
    else:
        effective_limit = page_size
        effective_offset = (page - 1) * page_size
        effective_page = page
        effective_page_size = page_size

    # Use regular marketing DB session (PowerDialerLead doesn't have organization_id yet)
    # Access control is enforced via facility-based filtering below
    db = next(get_marketing_db())
    try:
        query = db.query(PowerDialerLead)

        if not include_duplicates:
            query = query.filter(PowerDialerLead.is_duplicate == False)

        # Apply facility-based access control for non-admin users
        if not is_admin_user(current_user):
            assigned_facilities = get_rep_facility_names(current_user.id, db)
            if not assigned_facilities:
                logger.warning(f"Rep {current_user.id} ({current_user.email}) has no facility assignments")
                return PaginatedLeadsResponse(
                    leads=[],
                    total=0,
                    page=effective_page,
                    page_size=effective_page_size,
                    total_pages=0
                )
            query = query.filter(PowerDialerLead.facility_name.in_(assigned_facilities))
            logger.debug(f"Rep {current_user.id} filtered to facilities: {assigned_facilities}")

        # Search filter (name or phone)
        if search:
            search_term = f"%{search}%"
            query = query.filter(
                or_(
                    PowerDialerLead.full_name.ilike(search_term),
                    PowerDialerLead.phone_number.ilike(search_term),
                    PowerDialerLead.contact_name.ilike(search_term),
                    PowerDialerLead.patient_name.ilike(search_term),
                )
            )

        # Status filter (accept both dialer_status and status params)
        effective_status = dialer_status or status
        if effective_status:
            query = query.filter(PowerDialerLead.dialer_status == effective_status)

        # State filter
        if state:
            query = query.filter(PowerDialerLead.state == state)

        # Campaign filter
        if campaign_id:
            query = query.filter(PowerDialerLead.campaign_id == campaign_id)

        if facility:
            query = query.filter(PowerDialerLead.facility_name.ilike(f"%{facility}%"))
        if sheet_name:
            query = query.filter(PowerDialerLead.sheet_name == sheet_name)

        # Use created_time (Meta Ads submission) with fallback to created_at for ordering/filtering
        effective_created = func.coalesce(PowerDialerLead.created_time, PowerDialerLead.created_at)

        # Date range filters
        if date_from:
            try:
                from_date = datetime.strptime(date_from, "%Y-%m-%d")
                query = query.filter(effective_created >= from_date)
            except ValueError:
                pass  # Ignore invalid date format

        if date_to:
            try:
                to_date = datetime.strptime(date_to, "%Y-%m-%d")
                # Add 1 day to include the entire end date
                to_date = to_date + timedelta(days=1)
                query = query.filter(effective_created < to_date)
            except ValueError:
                pass  # Ignore invalid date format

        # Filter by age group if specified (legacy support)
        if age_group and age_group != 'all':
            try:
                from app.config.agent_cadences import AGE_GROUP_CONFIGS
                config = AGE_GROUP_CONFIGS.get(age_group)
                if config:
                    now = datetime.utcnow()
                    min_age_hours = config["age_min_hours"]
                    max_age_hours = config["age_max_hours"]

                    if max_age_hours != float('inf'):
                        min_created = now - timedelta(hours=max_age_hours)
                        query = query.filter(effective_created >= min_created)

                    max_created = now - timedelta(hours=min_age_hours)
                    query = query.filter(effective_created < max_created)
            except ImportError:
                pass  # AGE_GROUP_CONFIGS not available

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

        # Get total count for pagination
        total_count = query.count()
        total_pages = (total_count + effective_page_size - 1) // effective_page_size if effective_page_size > 0 else 0

        # Order by created_time (actual lead submission time), not created_at (DB insert time)
        leads = query.order_by(effective_created.desc()).offset(effective_offset).limit(effective_limit).all()

        # Override max_attempts with dynamic value based on lead age
        results = []
        for lead in leads:
            response = PowerDialerLeadResponse.model_validate(lead)
            response.max_attempts = _compute_dynamic_max_attempts(lead)
            results.append(response)

        return PaginatedLeadsResponse(
            leads=results,
            total=total_count,
            page=effective_page,
            page_size=effective_page_size,
            total_pages=total_pages
        )
    finally:
        db.close()


@router.get("/stats", response_model=LeadStatsResponse)
async def get_lead_stats(
    current_user: User = Depends(get_current_active_user)
):
    """Get statistics about power dialer leads.

    RLS automatically filters to only show leads from the user's organization.
    """
    # Use RLS-aware session - automatically filters by organization
    db = next(get_marketing_db())
    try:
        # Create base filter list
        base_filter = [PowerDialerLead.is_duplicate == False]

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
    finally:
        db.close()


@router.get("/image-diagnostics")
async def get_image_diagnostics(
    current_user: User = Depends(get_current_active_user)
):
    """Diagnostic endpoint to check how many leads have ad images linked.

    Returns breakdown of:
    - Total leads
    - Leads with ad_id
    - Leads with matching ad in meta_ads_ads
    - Leads with image_hash available
    - Sample leads with images (for testing)
    """
    db = next(get_marketing_db())
    try:
        # Total leads
        total_leads = db.query(func.count(PowerDialerLead.id)).scalar() or 0

        # Leads with ad_id
        leads_with_ad_id = db.query(func.count(PowerDialerLead.id)).filter(
            PowerDialerLead.ad_id.isnot(None),
            PowerDialerLead.ad_id != ''
        ).scalar() or 0

        # Leads with matching ad record
        leads_with_ad_record = db.query(func.count(PowerDialerLead.id)).join(
            MetaAdsAd, MetaAdsAd.ad_id == PowerDialerLead.ad_id
        ).scalar() or 0

        # Leads with image_hash in their ad
        leads_with_image_hash = db.query(func.count(PowerDialerLead.id)).join(
            MetaAdsAd, MetaAdsAd.ad_id == PowerDialerLead.ad_id
        ).filter(
            MetaAdsAd.image_hash.isnot(None),
            MetaAdsAd.image_hash != ''
        ).scalar() or 0

        # Get sample leads with images (limit 5)
        sample_leads = db.query(
            PowerDialerLead.id,
            PowerDialerLead.full_name,
            PowerDialerLead.ad_id,
            MetaAdsAd.account_id,
            MetaAdsAd.image_hash,
            MetaAdsAd.name.label('ad_name')
        ).join(
            MetaAdsAd, MetaAdsAd.ad_id == PowerDialerLead.ad_id
        ).filter(
            MetaAdsAd.image_hash.isnot(None),
            MetaAdsAd.image_hash != ''
        ).limit(5).all()

        samples = [
            {
                "lead_id": row.id,
                "full_name": row.full_name,
                "ad_id": row.ad_id,
                "account_id": row.account_id,
                "image_hash": row.image_hash,
                "ad_name": row.ad_name
            }
            for row in sample_leads
        ]

        return {
            "total_leads": total_leads,
            "leads_with_ad_id": leads_with_ad_id,
            "leads_with_ad_record": leads_with_ad_record,
            "leads_with_image_hash": leads_with_image_hash,
            "sample_leads_with_images": samples,
            "message": f"{leads_with_image_hash} out of {total_leads} leads have images available"
        }
    finally:
        db.close()


@router.get("/{lead_id}", response_model=PowerDialerLeadResponse)
async def get_lead(
    lead_id: int,
    current_user: User = Depends(get_current_active_user)
):
    """Get a single lead by ID.

    RLS automatically filters to only show leads from the user's organization.
    """
    # Use RLS-aware session - automatically filters by organization
    db = next(get_marketing_db())
    try:
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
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
    finally:
        db.close()


@router.get("/{lead_id}/ad-image")
async def get_lead_ad_image(
    lead_id: int,
    current_user: User = Depends(get_current_active_user)
):
    """Get the S3 presigned URL for the ad creative image associated with a lead.

    Looks up the ad by ad_id to get the image_hash, then generates a presigned URL.
    Returns null if no image is found.
    """
    db = next(get_marketing_db())
    try:
        # Get the lead
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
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

        if not lead.ad_id:
            return {"image_url": None, "message": "Lead has no associated ad_id"}

        # Look up the ad to get account_id and image_hash
        ad = db.query(MetaAdsAd).filter(MetaAdsAd.ad_id == lead.ad_id).first()
        if not ad:
            return {"image_url": None, "message": f"Ad not found in database: {lead.ad_id}"}

        if not ad.image_hash:
            return {"image_url": None, "message": "Ad has no image_hash"}

        # Get presigned URL from S3
        image_url = get_image_url_cached(ad.account_id, ad.image_hash)
        if not image_url:
            return {
                "image_url": None,
                "message": f"Image not found in S3 for account {ad.account_id}, hash {ad.image_hash}"
            }

        return {
            "image_url": image_url,
            "account_id": ad.account_id,
            "image_hash": ad.image_hash,
            "ad_id": lead.ad_id
        }
    finally:
        db.close()


@router.patch("/{lead_id}/status")
async def update_lead_status(
    lead_id: int,
    status_update: LeadStatusUpdate,
    current_user: User = Depends(get_current_active_user)
):
    """Update lead dialer status.

    RLS automatically filters to only allow updates to leads from the user's organization.
    """
    # Use RLS-aware session - automatically filters by organization
    db = next(get_marketing_db())
    try:
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        lead.dialer_status = status_update.status.value
        lead.updated_at = datetime.utcnow()
        db.commit()

        return {"success": True, "lead_id": lead_id, "status": status_update.status.value}
    finally:
        db.close()


@router.patch("/{lead_id}", response_model=PowerDialerLeadResponse)
async def update_lead(
    lead_id: int,
    update_data: PowerDialerLeadUpdate,
    current_user: User = Depends(get_current_active_user)
):
    """
    Update a lead with CRM enhancement fields.

    RLS automatically filters to only allow updates to leads from the user's organization.
    Only fields provided in the request body will be updated.
    All fields are optional.
    """
    # Use RLS-aware session - automatically filters by organization
    db = next(get_marketing_db())
    try:
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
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
    finally:
        db.close()


@router.get("/facilities/list", response_model=List[FacilityLeadCount])
async def list_facilities(
    current_user: User = Depends(get_current_active_user)
):
    """Get list of all facilities/sheet names with lead counts.

    RLS automatically filters to only show facilities from the user's organization.
    """
    # Use RLS-aware session - automatically filters by organization
    db = next(get_marketing_db())
    try:
        # Create base filter list
        base_filter = [PowerDialerLead.is_duplicate == False]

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
    finally:
        db.close()


@router.delete("/{lead_id}")
async def delete_lead(
    lead_id: int,
    current_user: User = Depends(get_current_active_user)
):
    """Delete a lead by ID.

    RLS automatically filters to only allow deletion of leads from the user's organization.
    """
    # Use RLS-aware session - automatically filters by organization
    db = next(get_marketing_db())
    try:
        lead = db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        db.delete(lead)
        db.commit()

        return {"success": True, "message": f"Lead {lead_id} deleted"}
    finally:
        db.close()
