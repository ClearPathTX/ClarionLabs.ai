"""
Meta (Facebook/Instagram) Lead Ads API.

Provides endpoints for syncing leads from Meta Lead Ads via polling.

Flow: Celery Beat (every 3 min) → POST /sync-all → Meta Graph API → power_dialer_leads → Auto-Dialer

Lead delivery is handled entirely by the polling sync task (meta_leads_sync_tasks.py).
The Meta app webhook was never verified/activated — polling is the sole ingestion path.
"""

import os
import re
import httpx
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, BackgroundTasks
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func, desc, and_, or_
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.session import get_db, SessionLocal
from app.models.sqlalchemy_models import PowerDialerLead, MetaAdsCampaign, DialerFacility
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter, apply_facility_filter
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.org_resolver import resolve_organization_id
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE
from app.services.cache_service import cache_get, cache_set


router = APIRouter(prefix="/meta-leads", tags=["Meta Lead Ads Webhook"])


# =============================================================================
# Configuration
# =============================================================================

META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
META_GRAPH_API_VERSION = "v21.0"
META_GRAPH_API_BASE = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"

# Redis cache for page/form discovery (avoids re-discovering every sync cycle)
_CACHE_KEY_PAGES_FORMS = "meta_sync:pages_forms_cache"
_CACHE_TTL_SECONDS = 1800  # 30 minutes

# Form IDs to ignore during sync (leads from these forms are never saved)
_BLOCKED_FORM_IDS: set[str] = {
    "824036880225290",      # "Home team A-copy" on Flagler Health & Wellness page
    "26604675215866121",    # "Home team A-copy-copy" on Flagler Health & Wellness page
    # FHW CALL CENTER forms — these leads must never enter the power dialer
    # (Flagler call-center forms; handled outside the dialer). Blocked at the
    # sync + backfill chokepoints so no PowerDialerLead is ever created.
    "1708414197274869",     # "4.22.26 | 11QCL | PQ | W/MP | FHW CALL CENTER"
    "1780203946665096",     # "4.22.26 | 11QCL | PQ | No MP | FHW CALL CENTER"
}


class MetaRateLimitError(Exception):
    """Raised when Meta Graph API rate limit is hit (error code 4)."""
    pass


# =============================================================================
# Facility Name Normalization
# =============================================================================
# Maps form name keywords to canonical facility names.
# This ensures all variations (e.g., "Wellness Haven Recovery", "wellness haven")
# map to a single canonical name for consistent reporting and transfer routing.

FACILITY_NAME_NORMALIZATION = {
    # Wellness Haven variations
    "wellness haven": "Wellness Haven",
    "wellness-": "Wellness Haven",

    # Spark To Recovery variations
    "spark": "Spark To Recovery",

    # New Beginnings variations
    "new beginnings": "New Beginnings",

    # Flagler variations
    "flagler": "Flagler Health",

    # Forward Recovery variations - longer match first!
    "forward recovery la": "Forward Recovery LA",
    "forward recovery los angeles": "Forward Recovery LA",
    "forward recovery": "Forward Recovery",

    # Quest variations
    "quest behavioral": "Quest Behavioral Health",
    "qbh": "Quest Behavioral Health",
    "quest 2": "Quest 2 Recovery",
    "quest2": "Quest 2 Recovery",
    "q2r": "Quest 2 Recovery",

    # Quadrant-branded facilities
    "fort worth wellness": "Quadrant - Fort Worth Wellness",
    "forth worth wellness": "Quadrant - Fort Worth Wellness",  # common typo in form names
    "fort worth": "Quadrant - Fort Worth Wellness",
    "seaside wellness": "Quadrant - Seaside Wellness",
    "laguna view": "Quadrant - Laguna View",
    "wellness recovery": "Quadrant - Wellness Recovery Center",

    # Others (single canonical name)
    "bright mission": "Bright Mission",
    "cliffside": "Cliffside",
    "crossroads": "Crossroads",
    "garden springs": "Cliffside",  # Garden Springs = Cliffside
    "golden road": "Golden Road Recovery",
    "maple moon": "Maple Moon",
    "peak path": "Peak Path Health",
    "peak of possibility": "Peak Path Health",
    "stone river": "Stone River",
    "willow ridge": "Willow Ridge Recovery",
}

# Page ID to canonical facility mapping
PAGE_FACILITY_MAP = {
    "932705379919326": "New Beginnings",
    "873002495896531": "Willow Ridge Recovery",
    "862333710300947": "Flagler Health",
    "763724586834822": "Forward Recovery LA",
    "780044985194966": "Peak Path Health",
    "754565661066580": "Crossroads",
    "555200297678937": "Wellness Haven",
    "476046102268813": "New Beginnings",
    "441858022355018": "Cliffside",
    "450239244830624": "Stone River",
    "345648565309794": "Maple Moon",
    "102789292775972": "Bright Mission",
    "105901802325067": "Quest Behavioral Health",
    "110072224455805": "Spark To Recovery",
    "304108763852140": "Golden Road Recovery",
    "1714446985239159": "Quest 2 Recovery",
    "847177095137081": "Quadrant - Seaside Wellness",
}


# =============================================================================
# Insurance Auto-Queue Logic
# =============================================================================

# Keys in form_responses that indicate insurance provider info
_INSURANCE_KEY_WORDS = {'insurance', 'provider', 'carrier'}
# Insurance values that automatically qualify a lead for the dialer queue
_AUTO_QUEUE_INSURANCES = {'oscar'}


def has_auto_queue_insurance(form_responses: Optional[dict]) -> bool:
    """Check if form_responses contain an insurance provider that should auto-queue the lead."""
    if not form_responses or not isinstance(form_responses, dict):
        return False
    for key, value in form_responses.items():
        key_lower = key.lower()
        if any(k in key_lower for k in _INSURANCE_KEY_WORDS):
            if isinstance(value, str) and any(ins in value.lower() for ins in _AUTO_QUEUE_INSURANCES):
                return True
    return False


# =============================================================================
# Pydantic Models
# =============================================================================

class SyncLeadsRequest(BaseModel):
    """Request to sync leads from Meta API"""
    form_id: Optional[str] = None  # Specific form, or all if None
    facility_name: str = Field(..., description="Facility name to assign to synced leads")
    days_back: int = Field(default=7, ge=1, le=90)


class SyncLeadsResponse(BaseModel):
    """Response from leads sync"""
    synced: int
    duplicates_skipped: int
    errors: int
    forms_processed: List[str]


class SyncLeadsAcceptedResponse(BaseModel):
    """Response from async leads sync (202 Accepted)"""
    task_id: str
    status: str = "accepted"
    message: str = "Sync task has been queued"


class BulkSyncRequest(BaseModel):
    """Request to sync all leads from all accessible forms"""
    days_back: int = Field(default=30, ge=1, le=90, description="How many days back to fetch leads")
    page_ids: Optional[List[str]] = Field(None, description="Specific page IDs to sync (default: all accessible)")
    dry_run: bool = Field(default=False, description="If true, just report what would be synced without inserting")


class FormSyncResult(BaseModel):
    """Result of syncing a single form"""
    form_id: str
    form_name: str
    page_id: str
    page_name: str
    facility_name: str
    leads_found: int
    synced: int
    duplicates_skipped: int
    errors: int


class BulkSyncResponse(BaseModel):
    """Response from bulk sync operation"""
    total_pages: int
    total_forms: int
    total_leads_found: int
    total_synced: int
    total_duplicates_skipped: int
    total_errors: int
    dry_run: bool
    forms: List[FormSyncResult]


class LeadFormInfo(BaseModel):
    """Info about a Meta lead form"""
    id: str
    name: str
    status: Optional[str] = None
    leads_count: Optional[int] = None
    page_id: Optional[str] = None
    page_name: Optional[str] = None


class LeadFormsResponse(BaseModel):
    """Response listing available lead forms"""
    forms: List[LeadFormInfo]
    total: int




@router.get("/forms", response_model=LeadFormsResponse)
async def get_lead_forms(
    page_id: Optional[str] = Query(None, description="Facebook Page ID to get forms from"),
    db: Session = Depends(get_db)
):
    """
    Get available lead forms from Meta API.

    Lead forms are associated with Facebook Pages, not ad accounts.
    You need the Page ID to fetch forms.
    """
    if not META_ACCESS_TOKEN:
        raise HTTPException(status_code=500, detail="META_ACCESS_TOKEN not configured")

    try:
        all_forms = []

        if page_id:
            page_ids = [page_id]
        else:
            # Try to get pages from known forms in database
            # Or return empty if no page_id provided
            logger.warning("No page_id provided for forms lookup")
            return LeadFormsResponse(forms=[], total=0)

        for pid in page_ids:
            forms = await fetch_page_lead_forms(pid)
            all_forms.extend(forms)

        form_infos = [
            LeadFormInfo(
                id=f.get("id", ""),
                name=f.get("name", ""),
                status=f.get("status"),
                leads_count=f.get("leads_count"),
                page_id=f.get("page_id"),
                page_name=f.get("page_name")
            )
            for f in all_forms
        ]

        return LeadFormsResponse(forms=form_infos, total=len(form_infos))

    except Exception as e:
        logger.error(f"Error getting forms: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Manual Sync Endpoint (Backup for missed webhooks)
# =============================================================================

@router.post("/sync", response_model=SyncLeadsAcceptedResponse, status_code=202)
async def sync_leads_from_form(
    request: SyncLeadsRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Queue a Celery task to sync leads from a Meta lead form.

    Returns 202 Accepted immediately with a task_id.
    Use GET /meta-leads/sync-status/{task_id} to poll for results.

    Requires form_id and facility_name to properly route the leads.
    """
    if not os.getenv("META_ACCESS_TOKEN"):
        raise HTTPException(status_code=500, detail="META_ACCESS_TOKEN not configured")

    if not request.form_id:
        raise HTTPException(status_code=400, detail="form_id is required for manual sync")

    # Platform admins have ctx.org_id=None — use internal org for lead sync
    from app.services.org_resolver import CLEARPATH_ORG_ID
    sync_org_id = ctx.org_id or CLEARPATH_ORG_ID

    from app.workers.meta_leads_sync_tasks import sync_single_form_task
    task = sync_single_form_task.delay(
        form_id=request.form_id,
        facility_name=request.facility_name,
        days_back=request.days_back,
        org_id=sync_org_id,
    )

    log_audit(db, sync_org_id, ctx.user.id, ACTION_CREATE, "meta_leads_sync",
              resource_id=request.form_id, ip_address=get_client_ip(http_request),
              changes={"task_id": task.id, "days_back": request.days_back})
    db.commit()

    # Ensure facility exists in background
    background_tasks.add_task(ensure_facility_exists, request.facility_name, sync_org_id)

    return SyncLeadsAcceptedResponse(task_id=task.id)


@router.get("/sync-status/{task_id}")
async def get_sync_status(
    task_id: str,
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Poll for the result of a sync task dispatched by POST /meta-leads/sync.

    Returns:
    - pending: Task is queued or running
    - success: Task completed with result data
    - failure: Task failed with error message
    """
    from celery.result import AsyncResult
    result = AsyncResult(task_id)

    if result.state == "PENDING":
        return {"task_id": task_id, "status": "pending"}
    elif result.state == "SUCCESS":
        return {"task_id": task_id, "status": "success", "result": result.result}
    elif result.state == "FAILURE":
        return {"task_id": task_id, "status": "failure", "error": str(result.result)}
    else:
        return {"task_id": task_id, "status": result.state.lower()}


@router.post("/sync-all", response_model=BulkSyncResponse)
async def bulk_sync_all_leads(
    request: BulkSyncRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Bulk sync leads from ALL accessible forms across all pages.

    This endpoint:
    1. Discovers all Facebook Pages accessible with the token
    2. Gets all lead forms from each page
    3. Fetches leads from each form (with date filtering)
    4. Inserts new leads with duplicate detection

    Use this for initial backfill or to catch up on missed leads.

    The dry_run option lets you preview what would be synced without inserting.
    """
    if not META_ACCESS_TOKEN:
        raise HTTPException(status_code=500, detail="META_ACCESS_TOKEN not configured")

    # Platform admins have ctx.org_id=None (cross-tenant access). For lead sync,
    # always use the internal ClearPath org since the dialer is internal-only.
    from app.services.org_resolver import CLEARPATH_ORG_ID
    sync_org_id = ctx.org_id or CLEARPATH_ORG_ID

    logger.info(f"Starting bulk sync: days_back={request.days_back}, dry_run={request.dry_run}, org={sync_org_id}")

    # Track results
    form_results: List[FormSyncResult] = []
    total_synced = 0
    total_duplicates = 0
    total_errors = 0
    total_leads_found = 0
    facilities_to_create = set()

    try:
        # Step 1+2: Get pages and forms (cached — refreshes every 30 min)
        try:
            cached_pages = await get_cached_pages_and_forms()
        except MetaRateLimitError as e:
            raise HTTPException(
                status_code=429,
                detail=f"Meta API rate limit reached: {e}. Will retry on next cycle."
            )

        if not cached_pages:
            raise HTTPException(status_code=400, detail="No accessible Facebook Pages found. Check your access token permissions.")

        # Filter to specific pages if requested
        if request.page_ids:
            cached_pages = [p for p in cached_pages if p.get("page_id") in request.page_ids]
            if not cached_pages:
                raise HTTPException(status_code=400, detail=f"None of the specified page_ids are accessible")

        # Flatten forms from cached pages
        all_forms = []
        pages = cached_pages
        for page_data in cached_pages:
            for form in page_data.get("forms", []):
                all_forms.append(form)

        logger.info(f"Processing {len(pages)} pages, {len(all_forms)} forms (from cache or fresh discovery)")

        # Step 3: Process each form
        for form in all_forms:
            form_id = form.get("id")
            form_name = form.get("name", "Unknown Form")
            page_id = form.get("page_id", "")
            page_name = form.get("page_name", "Unknown Page")
            page_token = form.get("page_token")

            # Skip blocked forms entirely (no leads fetched or saved)
            if form_id in _BLOCKED_FORM_IDS:
                logger.info(f"Skipping blocked form '{form_name}' ({form_id})")
                continue

            # Determine facility from form/page/page_name
            facility_name = determine_facility_from_form(form_name, page_id, page_name)

            # Look up transfer number from Facility table
            transfer_number = get_facility_transfer_number(facility_name)

            # Fetch leads from this form
            leads = await fetch_form_leads(form_id, request.days_back, page_token)

            form_synced = 0
            form_duplicates = 0
            form_errors = 0
            leads_found = len(leads)
            total_leads_found += leads_found
            newly_created_lead_ids = []

            logger.info(f"Processing form '{form_name}' ({form_id}): {leads_found} leads")

            for lead_data in leads:
                lead_id = lead_data.get("id")

                # Check for duplicate (scoped to org)
                existing = db.query(PowerDialerLead).filter(
                    PowerDialerLead.meta_lead_id == lead_id,
                    PowerDialerLead.organization_id == sync_org_id
                ).first()

                if existing:
                    form_duplicates += 1
                    continue

                if request.dry_run:
                    # In dry run, just count what would be synced
                    form_synced += 1
                    continue

                try:
                    # Parse form fields
                    field_data = parse_lead_fields(lead_data.get("field_data", []))

                    # Normalize phone
                    raw_phone = field_data.get("phone_number") or field_data.get("phone")
                    phone = normalize_phone(raw_phone)
                    if not phone:
                        logger.warning(
                            f"[Sync] Skipping lead {lead_id} from form '{form_name}' - "
                            f"invalid/missing phone: '{raw_phone}'"
                        )
                        form_errors += 1
                        continue

                    # Build full name
                    full_name = field_data.get("full_name") or ""
                    if not full_name:
                        first = field_data.get("first_name", "")
                        last = field_data.get("last_name", "")
                        full_name = f"{first} {last}".strip()

                    # Build form_responses from non-standard fields
                    standard_fields = {"full_name", "first_name", "last_name", "email",
                                      "phone_number", "phone", "city", "state", "zip",
                                      "zip_code", "country", "street_address"}
                    form_responses = {k: v for k, v in field_data.items() if k not in standard_fields}
                    lead_form_responses = form_responses if form_responses else None

                    # Create lead
                    from app.core.pii_encryption import compute_pii_hash
                    raw_phone = field_data.get("phone_number") or field_data.get("phone")
                    new_lead = PowerDialerLead(
                        organization_id=sync_org_id,
                        meta_lead_id=lead_id,
                        form_id=form_id,
                        ad_id=lead_data.get("ad_id"),
                        campaign_id=lead_data.get("campaign_id"),
                        ad_name=lead_data.get("ad_name"),
                        campaign_name=lead_data.get("campaign_name"),
                        form_name=form_name,
                        full_name=full_name or None,
                        phone_number=phone,
                        phone_raw=raw_phone,
                        state=normalize_state(field_data.get("state")),
                        created_time=parse_iso_datetime(lead_data.get("created_time")),
                        platform=lead_data.get("platform", "fb"),
                        is_organic=lead_data.get("is_organic", False),
                        sheet_name=f"meta_bulk_sync_{facility_name[:30]}",
                        facility_name=facility_name,
                        facility_transfer_number=transfer_number,
                        meta_lead_status="CREATED",
                        dialer_status="new",
                        max_attempts=5,
                        form_responses=lead_form_responses,
                        is_duplicate=False,
                        keep_in_dialer=True,
                        phone_number_hash=compute_pii_hash(phone, "phone"),
                        phone_raw_hash=compute_pii_hash(raw_phone, "phone") if raw_phone else None,
                    )

                    # Use savepoint so a duplicate doesn't roll back the entire batch
                    try:
                        nested = db.begin_nested()
                        db.add(new_lead)
                        db.flush()
                    except IntegrityError:
                        nested.rollback()
                        logger.debug(f"Duplicate lead {lead_id} caught by DB constraint, skipping")
                        form_duplicates += 1
                        continue

                    form_synced += 1
                    facilities_to_create.add(facility_name)
                    newly_created_lead_ids.append(new_lead)

                except Exception as e:
                    logger.error(f"Error creating lead {lead_id}: {e}")
                    form_errors += 1

            # Commit after each form to avoid huge transactions
            if not request.dry_run and form_synced > 0:
                try:
                    db.commit()
                except Exception as commit_err:
                    db.rollback()
                    logger.error(f"Commit failed for form '{form_name}': {commit_err}")
                    form_errors += form_synced
                    form_synced = 0
                    newly_created_lead_ids = []

                # Sync newly created leads to Salesforce and queue welcome messages (non-blocking)
                from app.workers.mac_mini_polling_tasks import send_welcome_message
                from app.workers.ctm_forward_tasks import forward_lead_to_ctm
                observed_ads: dict[str, dict] = {}
                for new_lead in newly_created_lead_ids:
                    try:
                        db.refresh(new_lead)
                        background_tasks.add_task(
                            _sync_lead_to_salesforce_background,
                            lead_id=new_lead.id,
                        )
                        # Queue welcome message for new lead
                        send_welcome_message.delay(
                            lead_id=new_lead.id,
                            organization_id=sync_org_id,
                        )
                        # Forward new lead to the configured CTM FormReactor.
                        # The task itself no-ops if forwarding is disabled or no URL set.
                        try:
                            forward_lead_to_ctm.delay(lead_id=new_lead.id)
                        except Exception as enq_err:
                            logger.warning(
                                f"CTM forward enqueue failed for lead {new_lead.id}: {enq_err}"
                            )
                        # Track observed ad per form for linked_ads bookkeeping
                        ad_key = new_lead.ad_id or ""
                        if ad_key and ad_key not in observed_ads:
                            observed_ads[ad_key] = {
                                "ad_id": new_lead.ad_id,
                                "ad_name": new_lead.ad_name,
                                "campaign_name": new_lead.campaign_name,
                            }
                    except Exception as e:
                        logger.warning(f"Failed to queue welcome message for lead {new_lead.id}: {e}")

                # Update MetaLeadForm.linked_ads with ads observed this cycle (non-fatal).
                if observed_ads:
                    try:
                        from app.models.sqlalchemy_models import MetaLeadForm
                        form_row = db.query(MetaLeadForm).filter(
                            MetaLeadForm.organization_id == sync_org_id,
                            MetaLeadForm.form_id == form_id,
                        ).first()
                        if form_row:
                            now_iso = datetime.utcnow().isoformat()
                            existing_entries = list(form_row.linked_ads or [])
                            by_ad_id = {e.get("ad_id"): e for e in existing_entries if e.get("ad_id")}
                            for ad_id_key, info in observed_ads.items():
                                by_ad_id[ad_id_key] = {
                                    "ad_id": info.get("ad_id"),
                                    "ad_name": info.get("ad_name"),
                                    "campaign_name": info.get("campaign_name"),
                                    "last_seen_at": now_iso,
                                }
                            merged = list(by_ad_id.values())
                            merged.sort(key=lambda e: e.get("last_seen_at") or "", reverse=True)
                            form_row.linked_ads = merged[:50]
                            db.commit()
                    except Exception as linked_err:
                        logger.warning(f"linked_ads update failed for form {form_id}: {linked_err}")
                        try:
                            db.rollback()
                        except Exception:
                            pass

            # Record form result
            form_results.append(FormSyncResult(
                form_id=form_id,
                form_name=form_name,
                page_id=page_id,
                page_name=page_name,
                facility_name=facility_name,
                leads_found=leads_found,
                synced=form_synced,
                duplicates_skipped=form_duplicates,
                errors=form_errors
            ))

            total_synced += form_synced
            total_duplicates += form_duplicates
            total_errors += form_errors

        # Ensure facilities exist (background task)
        if not request.dry_run:
            for facility_name in facilities_to_create:
                background_tasks.add_task(ensure_facility_exists, facility_name, sync_org_id)

        # Retry SF sync for leads that weren't found on previous attempts (within 24h window)
        # This handles the race condition where we receive a lead before SF has processed it
        if not request.dry_run:
            try:
                from datetime import timedelta
                retry_window = datetime.utcnow() - timedelta(hours=24)

                # Find leads that:
                # - Have meta_lead_id (from Meta)
                # - Don't have salesforce_lead_id yet (not matched)
                # - Have salesforce_sync_attempted_at set (we tried before)
                # - salesforce_sync_attempted_at is within last 24 hours (still in retry window)
                # - Are not duplicates
                unmatched_leads = db.query(PowerDialerLead).filter(
                    PowerDialerLead.organization_id == sync_org_id,
                    PowerDialerLead.meta_lead_id.isnot(None),
                    PowerDialerLead.salesforce_lead_id.is_(None),
                    PowerDialerLead.salesforce_sync_attempted_at.isnot(None),
                    PowerDialerLead.salesforce_sync_attempted_at > retry_window,
                    PowerDialerLead.is_duplicate == False
                ).limit(50).all()  # Limit to 50 per cycle to avoid overwhelming SF API

                if unmatched_leads:
                    logger.info(f"SF-RETRY: Found {len(unmatched_leads)} leads to retry SF sync")
                    for lead in unmatched_leads:
                        background_tasks.add_task(
                            _sync_lead_to_salesforce_background,
                            lead_id=lead.id,
                        )
            except Exception as e:
                logger.warning(f"SF-RETRY: Error querying unmatched leads: {e}")

        logger.info(f"Bulk sync complete: synced={total_synced}, duplicates={total_duplicates}, errors={total_errors}")

        if not request.dry_run and total_synced > 0:
            log_audit(db, sync_org_id, ctx.user.id, ACTION_CREATE, "meta_leads_bulk_sync",
                      ip_address=get_client_ip(http_request),
                      changes={"total_synced": total_synced, "total_duplicates": total_duplicates,
                               "total_errors": total_errors, "forms_processed": len(form_results)})
            db.commit()

        return BulkSyncResponse(
            total_pages=len(pages),
            total_forms=len(all_forms),
            total_leads_found=total_leads_found,
            total_synced=total_synced,
            total_duplicates_skipped=total_duplicates,
            total_errors=total_errors,
            dry_run=request.dry_run,
            forms=form_results
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk sync: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Backfill Endpoint (manual recovery for extended outages)
# =============================================================================

class BackfillRequest(BaseModel):
    """Request to backfill leads after an extended sync outage"""
    days_back: int = Field(default=30, ge=1, le=90, description="How many days back to recover (max 90, Meta API limit)")
    page_ids: Optional[List[str]] = Field(None, description="Specific page IDs to backfill (default: all)")


class BackfillResponse(BaseModel):
    """Response from backfill operation"""
    total_synced: int
    total_duplicates_skipped: int
    total_errors: int
    total_leads_found: int
    days_back: int
    coverage_gap_days: Optional[float] = None
    forms_processed: int


@router.post("/backfill", response_model=BackfillResponse)
async def backfill_leads(
    request: BackfillRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Manually backfill leads after an extended sync outage.

    Use this when the periodic sync has been down and you need to recover
    leads older than the normal 3-day window (up to 90 days, Meta's limit).

    Deduplication ensures already-synced leads are safely skipped.
    """
    import redis as redis_lib

    # Check coverage gap from Redis
    coverage_gap_days = None
    try:
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        r = redis_lib.from_url(redis_url, decode_responses=True)
        coverage_to = r.get("meta_sync:coverage_to")
        if coverage_to:
            import time
            gap_seconds = time.time() - int(coverage_to)
            coverage_gap_days = round(gap_seconds / 86400, 1)
    except Exception:
        pass

    logger.info(
        f"Manual backfill requested: days_back={request.days_back}, "
        f"coverage_gap={coverage_gap_days}d, user={ctx.user.id}"
    )

    # Delegate to the existing bulk sync endpoint logic
    bulk_request = BulkSyncRequest(
        days_back=request.days_back,
        page_ids=request.page_ids,
        dry_run=False,
    )
    result = await bulk_sync_all_leads(bulk_request, http_request, background_tasks, db, ctx)

    # Log as backfill in audit trail
    from app.services.org_resolver import CLEARPATH_ORG_ID
    sync_org_id = ctx.org_id or CLEARPATH_ORG_ID
    log_audit(
        db, sync_org_id, ctx.user.id, ACTION_UPDATE, "meta_leads_backfill",
        ip_address=get_client_ip(http_request),
        changes={
            "days_back": request.days_back,
            "coverage_gap_days": coverage_gap_days,
            "total_synced": result.total_synced,
            "total_duplicates": result.total_duplicates_skipped,
        }
    )
    db.commit()

    return BackfillResponse(
        total_synced=result.total_synced,
        total_duplicates_skipped=result.total_duplicates_skipped,
        total_errors=result.total_errors,
        total_leads_found=result.total_leads_found,
        days_back=request.days_back,
        coverage_gap_days=coverage_gap_days,
        forms_processed=len(result.forms),
    )


# =============================================================================
# Stats Endpoint
# =============================================================================

@router.get("/stats")
async def get_meta_leads_stats(
    days: int = Query(30, ge=1, le=365),
    facility_name: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
):
    """Get statistics for Meta leads synced via polling.

    Epic 12 Phase 3.9 — scoped to the current facility via
    PowerDialerLead.facility_id when a facility is selected; org admins
    in all-facilities mode see the org-wide aggregate.
    """
    try:
        from app.services.timezone_service import today_in_org_tz, parse_org_date_range_to_utc
        end_local = today_in_org_tz(ctx.organization)
        start_local = end_local - timedelta(days=days)
        start_date, _ = parse_org_date_range_to_utc(start_local, end_local, ctx.organization)

        # Base query for webhook leads (identified by sheet_name starting with meta_)
        base_query = db.query(PowerDialerLead).filter(
            PowerDialerLead.organization_id == ctx.org_id,
            PowerDialerLead.created_at >= start_date,
            PowerDialerLead.sheet_name.like("meta_%")
        )
        base_query = apply_facility_filter(base_query, PowerDialerLead, fctx.facility_id)

        if facility_name:
            base_query = base_query.filter(PowerDialerLead.facility_name == facility_name)

        total = base_query.count()

        # By facility
        by_facility_q = db.query(
            PowerDialerLead.facility_name,
            func.count(PowerDialerLead.id)
        ).filter(
            PowerDialerLead.organization_id == ctx.org_id,
            PowerDialerLead.created_at >= start_date,
            PowerDialerLead.sheet_name.like("meta_%")
        )
        by_facility_q = apply_facility_filter(by_facility_q, PowerDialerLead, fctx.facility_id)
        by_facility = by_facility_q.group_by(PowerDialerLead.facility_name).all()

        # By status
        by_status = db.query(
            PowerDialerLead.dialer_status,
            func.count(PowerDialerLead.id)
        ).filter(
            PowerDialerLead.organization_id == ctx.org_id,
            PowerDialerLead.created_at >= start_date,
            PowerDialerLead.sheet_name.like("meta_%")
        )
        by_status = apply_facility_filter(by_status, PowerDialerLead, fctx.facility_id)
        if facility_name:
            by_status = by_status.filter(PowerDialerLead.facility_name == facility_name)
        by_status = dict(by_status.group_by(PowerDialerLead.dialer_status).all())

        # Daily trend
        daily = db.query(
            func.date(PowerDialerLead.created_at).label('date'),
            func.count(PowerDialerLead.id).label('count')
        ).filter(
            PowerDialerLead.organization_id == ctx.org_id,
            PowerDialerLead.created_at >= start_date,
            PowerDialerLead.sheet_name.like("meta_%")
        )
        daily = apply_facility_filter(daily, PowerDialerLead, fctx.facility_id)
        if facility_name:
            daily = daily.filter(PowerDialerLead.facility_name == facility_name)
        daily = daily.group_by(func.date(PowerDialerLead.created_at)).order_by('date').all()

        return {
            "source": "meta_sync",
            "total_leads": total,
            "date_range": {"start": start_date.isoformat(), "days": days},
            "by_facility": {f or "Unknown": c for f, c in by_facility},
            "by_status": by_status,
            "daily_trend": [{"date": str(d.date), "count": d.count} for d in daily]
        }

    except Exception as e:
        logger.error(f"Error getting stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Helper Functions
# =============================================================================

async def fetch_lead_details(lead_id: str) -> Optional[Dict[str, Any]]:
    """Fetch full lead details from Meta Graph API"""
    if not META_ACCESS_TOKEN:
        logger.warning("META_ACCESS_TOKEN not configured")
        return None

    try:
        url = f"{META_GRAPH_API_BASE}/{lead_id}"
        params = {
            "access_token": META_ACCESS_TOKEN,
            "fields": "id,created_time,ad_id,ad_name,adset_id,adset_name,campaign_id,campaign_name,form_id,form_name,is_organic,platform,field_data"
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url, params=params)

            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"Failed to fetch lead {lead_id}: {response.status_code} - {response.text}")
                return None

    except Exception as e:
        logger.error(f"Error fetching lead {lead_id}: {e}")
        return None


async def fetch_accessible_pages() -> List[Dict[str, Any]]:
    """
    Fetch all Facebook Pages accessible with the current access token.

    Returns list of pages with id, name, and access_token for each.
    """
    if not META_ACCESS_TOKEN:
        logger.warning("META_ACCESS_TOKEN not configured")
        return []

    try:
        url = f"{META_GRAPH_API_BASE}/me/accounts"
        params = {
            "access_token": META_ACCESS_TOKEN,
            "fields": "id,name,access_token",
            "limit": 100  # Get up to 100 pages
        }

        all_pages = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            while url:
                # Only pass params on first request; pagination URLs have params embedded
                if params:
                    response = await client.get(url, params=params)
                else:
                    response = await client.get(url)

                if response.status_code == 200:
                    data = response.json()
                    all_pages.extend(data.get("data", []))

                    # Handle pagination - use the next URL directly
                    paging = data.get("paging", {})
                    url = paging.get("next")
                    params = None  # Don't pass params for pagination requests
                else:
                    # Detect Meta rate limit (error code 4)
                    try:
                        error_data = response.json().get("error", {})
                        if error_data.get("code") == 4:
                            logger.warning(f"Meta API rate limit hit while fetching pages: {error_data.get('message')}")
                            raise MetaRateLimitError(error_data.get("message", "Application request limit reached"))
                    except MetaRateLimitError:
                        raise
                    except Exception:
                        pass
                    logger.error(f"Failed to fetch pages: {response.status_code} - {response.text}")
                    break

        logger.info(f"Found {len(all_pages)} accessible Facebook Pages")
        return all_pages

    except MetaRateLimitError:
        raise
    except Exception as e:
        logger.error(f"Error fetching pages: {e}")
        return []


async def fetch_page_lead_forms(page_id: str, page_token: Optional[str] = None, page_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Fetch lead forms for a Facebook Page.

    Args:
        page_id: The Facebook Page ID
        page_token: Page-specific access token (required for leadgen_forms endpoint)
        page_name: Page name for logging/reference
    """
    # Use page token if provided, otherwise fall back to system token
    access_token = page_token or META_ACCESS_TOKEN

    try:
        url = f"{META_GRAPH_API_BASE}/{page_id}/leadgen_forms"
        params = {
            "access_token": access_token,
            "fields": "id,name,status,leads_count"
        }

        all_forms = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            while url:
                # Only pass params on first request; pagination URLs have params embedded
                if params:
                    response = await client.get(url, params=params)
                else:
                    response = await client.get(url)

                if response.status_code == 200:
                    data = response.json()
                    forms = data.get("data", [])
                    # Add page info to each form
                    for form in forms:
                        form["page_id"] = page_id
                        form["page_name"] = page_name or f"Page {page_id}"
                        form["page_token"] = access_token  # Store for lead fetching
                    all_forms.extend(forms)

                    # Handle pagination - use the next URL directly
                    paging = data.get("paging", {})
                    url = paging.get("next")
                    params = None  # Don't pass params for pagination requests
                else:
                    logger.error(f"Failed to fetch forms for page {page_id}: {response.status_code} - {response.text}")
                    break

        return all_forms

    except Exception as e:
        logger.error(f"Error fetching forms for page {page_id}: {e}")
        return []


async def fetch_form_leads(form_id: str, days_back: int = 7, page_token: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Fetch leads from a specific form.

    Args:
        form_id: The lead form ID
        days_back: How many days back to fetch
        page_token: Page-specific access token (recommended for better access)
    """
    access_token = page_token or META_ACCESS_TOKEN

    try:
        url = f"{META_GRAPH_API_BASE}/{form_id}/leads"
        params = {
            "access_token": access_token,
            "fields": "id,created_time,ad_id,ad_name,campaign_id,campaign_name,form_name,platform,is_organic,field_data"
        }

        # Filter by date
        since = datetime.utcnow() - timedelta(days=days_back)
        params["filtering"] = f'[{{"field":"time_created","operator":"GREATER_THAN","value":"{int(since.timestamp())}"}}]'

        all_leads = []

        async with httpx.AsyncClient(timeout=60.0) as client:
            while url:
                # Only pass params on first request; pagination URLs have params embedded
                if params:
                    response = await client.get(url, params=params)
                else:
                    response = await client.get(url)

                if response.status_code == 200:
                    data = response.json()
                    all_leads.extend(data.get("data", []))

                    # Handle pagination - use the next URL directly (it includes access_token)
                    paging = data.get("paging", {})
                    url = paging.get("next")
                    params = None  # Don't pass params for pagination requests
                else:
                    logger.error(f"Failed to fetch leads from form {form_id}: {response.status_code} - {response.text}")
                    break

        return all_leads

    except Exception as e:
        logger.error(f"Error fetching leads from form {form_id}: {e}")
        return []


async def get_cached_pages_and_forms() -> List[Dict[str, Any]]:
    """
    Get pages and their forms, using Redis cache to avoid re-discovering every cycle.

    Returns list of dicts: [{page_id, page_name, page_token, forms: [{id, name, page_id, page_name, page_token}]}]

    Cache is stored for 30 minutes. On cache miss or expiry, calls Meta API to
    discover pages and forms, then caches the result.

    Raises:
        MetaRateLimitError: If Meta API rate limit is hit during discovery.
    """
    # Try cache first
    cached = cache_get(_CACHE_KEY_PAGES_FORMS)
    if cached:
        total_forms = sum(len(p.get("forms", [])) for p in cached)
        logger.info(f"Using cached page/form discovery: {len(cached)} pages, {total_forms} forms")
        return cached

    # Cache miss — fetch from Meta API
    logger.info("Page/form cache miss — discovering pages and forms from Meta API")
    pages = await fetch_accessible_pages()  # May raise MetaRateLimitError

    if not pages:
        return []

    result = []
    for page in pages:
        page_id = page.get("id")
        page_name = page.get("name", f"Page {page_id}")
        page_token = page.get("access_token")

        forms = await fetch_page_lead_forms(page_id, page_token, page_name)

        result.append({
            "page_id": page_id,
            "page_name": page_name,
            "page_token": page_token,
            "forms": forms,
        })

    total_forms = sum(len(p.get("forms", [])) for p in result)
    logger.info(f"Caching page/form discovery: {len(result)} pages, {total_forms} forms (TTL={_CACHE_TTL_SECONDS}s)")
    cache_set(_CACHE_KEY_PAGES_FORMS, result, ttl_seconds=_CACHE_TTL_SECONDS)

    return result


def parse_lead_fields(field_data: List[Dict[str, str]]) -> Dict[str, str]:
    """Parse field_data array into a dictionary"""
    result = {}
    for field in field_data:
        name = field.get("name", "").lower().replace(" ", "_")
        values = field.get("values", [])
        if values:
            result[name] = values[0] if len(values) == 1 else values
    return result


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    """Normalize phone number to 10 digits (US format)"""
    if not phone:
        return None

    # Remove all non-digit characters
    digits = ''.join(c for c in phone if c.isdigit())

    # Handle US numbers with country code
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    # Validate length
    if len(digits) < 10:
        return None

    # Return 10-digit number
    return digits[:10] if len(digits) > 10 else digits


def normalize_state(state: Optional[str]) -> Optional[str]:
    """Normalize state to 2-letter code if possible"""
    if not state:
        return None

    state = state.strip().upper()

    # If already 2 letters, return as-is
    if len(state) == 2:
        return state

    # State name to code mapping
    state_map = {
        "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
        "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
        "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID",
        "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS",
        "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME", "MARYLAND": "MD",
        "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN", "MISSISSIPPI": "MS",
        "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
        "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
        "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK",
        "OREGON": "OR", "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC",
        "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX", "UTAH": "UT",
        "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA", "WEST VIRGINIA": "WV",
        "WISCONSIN": "WI", "WYOMING": "WY", "DISTRICT OF COLUMBIA": "DC"
    }

    return state_map.get(state, state[:2] if len(state) >= 2 else None)


def parse_iso_datetime(dt_str: Optional[str]) -> Optional[datetime]:
    """Parse ISO datetime string and convert to US/Pacific time.

    Meta returns created_time in UTC. We store it in Pacific so that
    day-level reporting matches the Meta Ads dashboard (which uses the
    ad-account timezone, typically US/Pacific for our clients).

    Uses zoneinfo for proper PST/PDT handling (UTC-8 in winter, UTC-7 in summer).
    """
    PACIFIC = ZoneInfo("America/Los_Angeles")

    if not dt_str:
        return datetime.now(PACIFIC)

    try:
        # Handle various ISO formats
        dt_str = dt_str.replace("Z", "+00:00")
        dt_utc = datetime.fromisoformat(dt_str)
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        # Convert to Pacific time
        return dt_utc.astimezone(PACIFIC)
    except Exception:
        return datetime.now(PACIFIC)


def determine_facility_from_form(form_name: str, page_id: str, page_name: Optional[str] = None) -> str:
    """
    Determine canonical facility name from form name, page ID, or page name.

    Uses FACILITY_NAME_NORMALIZATION (defined at module level) to ensure
    all variations map to a single canonical name for consistent reporting
    and transfer number routing.

    Priority:
    1. Match form name against FACILITY_NAME_NORMALIZATION keywords
    2. Match page ID against PAGE_FACILITY_MAP
    3. Match page name against FACILITY_NAME_NORMALIZATION keywords
    4. Default: derive clean facility name from page name (preferred) or page ID
    """
    # Sort by key length descending so longer matches take precedence
    # e.g., "forward recovery la" matches before "forward recovery"
    sorted_keywords = sorted(FACILITY_NAME_NORMALIZATION.keys(), key=len, reverse=True)

    # First try to match form name keywords
    form_name_lower = (form_name or "").lower()
    for keyword in sorted_keywords:
        if keyword in form_name_lower:
            return FACILITY_NAME_NORMALIZATION[keyword]

    # Fall back to page ID mapping
    if page_id and page_id in PAGE_FACILITY_MAP:
        return PAGE_FACILITY_MAP[page_id]

    # Try matching page name against normalization keywords
    page_name_lower = (page_name or "").lower()
    if page_name_lower:
        for keyword in sorted_keywords:
            if keyword in page_name_lower:
                return FACILITY_NAME_NORMALIZATION[keyword]

    # Default: derive clean name from page name (more stable than form name)
    if page_name:
        # Remove common suffixes like "of Palm Beach", "Inc", "Center", etc.
        clean = page_name.strip()
        for suffix in [" Inc", " Inc.", " LLC", " Center", " Treatment", " Detox and Recovery",
                       " Detox & Recovery", " Health & Wellness", " Behavioral Health"]:
            if clean.endswith(suffix):
                clean = clean[:-len(suffix)].strip()
        # Remove location qualifiers like "of <City>"
        clean = re.sub(r'\s+of\s+\w[\w\s]*$', '', clean).strip()
        if clean:
            return clean[:100]

    return f"Meta Page {page_id[:20]}" if page_id else "Unknown Facility"


def get_facility_transfer_number(facility_name: str) -> Optional[str]:
    """
    Look up transfer number from facilities table.

    This allows the auto-dialer to route calls to the correct facility
    without needing per-lead transfer numbers from Zapier.

    Args:
        facility_name: The canonical facility name

    Returns:
        Transfer number string if found, None otherwise
    """
    if not facility_name:
        return None

    try:
        with SessionLocal() as mkt_db:
            facility = mkt_db.query(DialerFacility).filter(
                DialerFacility.name == facility_name,
                DialerFacility.is_active == True
            ).first()

            if facility and facility.transfer_number:
                return facility.transfer_number
    except Exception as e:
        logger.warning(f"Could not look up transfer number for {facility_name}: {e}")

    return None


async def _sync_lead_to_salesforce_background(lead_id: int) -> None:
    """
    Background task to sync a lead's Insurance__c + Meta_Lead_ID__c to Salesforce
    and cache the Salesforce Lead ID back to our database.

    Uses Meta_Lead_ID__c to find the SF lead, falls back to phone matching.
    Creates its own database session. All errors are logged but never propagated.
    """
    from app.services.salesforce_service import (
        is_salesforce_configured,
        get_salesforce_access_token,
        sync_insurance_to_salesforce,
        SalesforceAPIError,
    )
    from app.db.session import SessionLocal

    if not is_salesforce_configured():
        return

    marketing_db = None
    try:
        marketing_db = SessionLocal()
        lead = marketing_db.query(PowerDialerLead).filter_by(id=lead_id).first()
        if not lead or not lead.meta_lead_id:
            return

        access_token, instance_url = await get_salesforce_access_token()
        await sync_insurance_to_salesforce(lead, access_token, instance_url, marketing_db)

    except SalesforceAPIError as e:
        logger.warning(f"[SF Sync] Salesforce error for lead {lead_id}: {e}")
    except Exception as e:
        logger.error(f"[SF Sync] Unexpected error for lead {lead_id}: {e}")
    finally:
        if marketing_db:
            try:
                marketing_db.close()
            except Exception:
                pass


def ensure_facility_exists(facility_name: str, organization_id: str = None) -> None:
    """
    Ensure a facility exists in the facilities table.

    Called after creating leads to keep facilities table in sync.
    """
    if not facility_name:
        return

    try:
        import uuid
        with SessionLocal() as mkt_db:
            existing = mkt_db.query(DialerFacility).filter(
                DialerFacility.name == facility_name
            ).first()

            if existing:
                return

            new_facility = DialerFacility(
                id=str(uuid.uuid4()),
                name=facility_name,
                organization_id=organization_id,
                is_active=True,
                created_at=datetime.utcnow()
            )
            mkt_db.add(new_facility)
            mkt_db.commit()
            logger.info(f"Auto-created facility '{facility_name}' (org={organization_id}) from Meta webhook lead")

    except Exception as e:
        logger.error(f"Failed to ensure facility exists for '{facility_name}': {e}")


# =============================================================================
# Salesforce Backfill Endpoint
# =============================================================================

class SalesforceBackfillRequest(BaseModel):
    """Request to backfill Salesforce with Meta Lead ID and insurance data."""
    facility_names: Optional[List[str]] = Field(
        None, description="Filter to specific facilities (default: all)"
    )
    dry_run: bool = Field(
        default=True, description="If true, report what would be updated without making changes"
    )
    batch_size: int = Field(
        default=50, ge=1, le=200, description="Number of leads to process per batch"
    )


class SalesforceBackfillResponse(BaseModel):
    """Response from Salesforce backfill operation."""
    total_leads_scanned: int
    matched_in_salesforce: int
    updated_in_salesforce: int
    not_found_in_salesforce: int
    already_has_meta_id: int
    skipped_no_insurance: int
    errors: int
    dry_run: bool
    details: List[Dict[str, Any]] = Field(default_factory=list)


@router.post("/backfill-salesforce", response_model=SalesforceBackfillResponse)
async def backfill_salesforce_leads(
    request: SalesforceBackfillRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    One-time backfill: push Meta_Lead_ID__c and Insurance__c to Salesforce
    for all existing PowerDialerLead records that have a meta_lead_id.

    Matching: phone number + most recent Salesforce Lead (via find_or_query_salesforce_lead_id).
    After matching, stores salesforce_lead_id on the PowerDialerLead for future lookups.

    Use dry_run=true (default) to preview matches without updating Salesforce.
    """
    import asyncio
    from app.services.salesforce_service import (
        is_salesforce_configured,
        get_salesforce_access_token,
        find_or_query_salesforce_lead_id,
        find_salesforce_lead_by_meta_id,
        update_salesforce_lead_fields,
        extract_insurance_provider,
        SalesforceAPIError,
    )

    if not is_salesforce_configured():
        raise HTTPException(status_code=503, detail="Salesforce JWT not configured")

    try:
        access_token, instance_url = await get_salesforce_access_token()
    except SalesforceAPIError as e:
        raise HTTPException(status_code=503, detail=f"Salesforce auth failed: {e}")

    # Query leads with meta_lead_id
    query = db.query(PowerDialerLead).filter(
        PowerDialerLead.organization_id == ctx.org_id,
        PowerDialerLead.meta_lead_id.isnot(None),
        PowerDialerLead.is_duplicate == False,
    )
    if request.facility_names:
        query = query.filter(PowerDialerLead.facility_name.in_(request.facility_names))

    leads = query.all()

    results = {
        "total_leads_scanned": len(leads),
        "matched_in_salesforce": 0,
        "updated_in_salesforce": 0,
        "not_found_in_salesforce": 0,
        "already_has_meta_id": 0,
        "skipped_no_insurance": 0,
        "errors": 0,
        "dry_run": request.dry_run,
        "details": [],
    }

    for i in range(0, len(leads), request.batch_size):
        batch = leads[i : i + request.batch_size]

        for lead in batch:
            try:
                insurance = extract_insurance_provider(lead.form_responses)
                sf_lead_id = None

                # 1. Try exact match by Meta_Lead_ID__c (already backfilled)
                sf_lead_id = await find_salesforce_lead_by_meta_id(
                    lead.meta_lead_id, access_token, instance_url
                )
                if sf_lead_id:
                    results["already_has_meta_id"] += 1

                # 2. Fall back to phone + most recent
                if not sf_lead_id:
                    sf_lead_id = await find_or_query_salesforce_lead_id(
                        lead, access_token, instance_url
                    )
                    if sf_lead_id and not lead.salesforce_lead_id:
                        lead.salesforce_lead_id = sf_lead_id
                        lead.salesforce_instance_url = instance_url
                        lead.salesforce_link_source = "api"
                        db.commit()

                if not sf_lead_id:
                    results["not_found_in_salesforce"] += 1
                    results["details"].append({
                        "lead_id": lead.id,
                        "meta_lead_id": lead.meta_lead_id,
                        "phone": lead.phone_number,
                        "facility": lead.facility_name,
                        "status": "not_found_in_sf",
                    })
                    continue

                results["matched_in_salesforce"] += 1

                # Build update payload (always store cleaned ID without 'l:' prefix)
                from app.services.salesforce_service import clean_meta_lead_id
                update_fields = {"Meta_Lead_ID__c": clean_meta_lead_id(lead.meta_lead_id)}
                if insurance:
                    update_fields["Insurance__c"] = insurance
                else:
                    results["skipped_no_insurance"] += 1

                if not request.dry_run:
                    success = await update_salesforce_lead_fields(
                        sf_lead_id, update_fields, access_token, instance_url
                    )
                    if success:
                        results["updated_in_salesforce"] += 1
                    else:
                        results["errors"] += 1
                        results["details"].append({
                            "lead_id": lead.id,
                            "sf_lead_id": sf_lead_id,
                            "status": "update_failed",
                        })
                        continue
                else:
                    results["updated_in_salesforce"] += 1

                results["details"].append({
                    "lead_id": lead.id,
                    "meta_lead_id": lead.meta_lead_id,
                    "sf_lead_id": sf_lead_id,
                    "insurance": insurance,
                    "status": "updated" if not request.dry_run else "would_update",
                })

            except Exception as e:
                logger.error(f"[SF Backfill] Error for lead {lead.id}: {e}")
                results["errors"] += 1
                results["details"].append({
                    "lead_id": lead.id,
                    "status": "error",
                    "error": str(e),
                })

        # Rate limiting: pause between batches
        if i + request.batch_size < len(leads):
            await asyncio.sleep(1.0)

    logger.info(
        f"[SF Backfill] Complete: scanned={results['total_leads_scanned']}, "
        f"matched={results['matched_in_salesforce']}, updated={results['updated_in_salesforce']}, "
        f"not_found={results['not_found_in_salesforce']}, errors={results['errors']}"
    )

    if not request.dry_run:
        log_audit(db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "salesforce_backfill",
                  ip_address=get_client_ip(http_request),
                  changes={"scanned": results['total_leads_scanned'],
                           "matched": results['matched_in_salesforce'],
                           "updated": results['updated_in_salesforce']})
        db.commit()

    return SalesforceBackfillResponse(**results)
