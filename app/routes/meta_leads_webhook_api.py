"""
Meta Leads Webhook API

Handles:
1. Webhook verification (GET) and leadgen event ingestion (POST) from Meta
2. Lead management endpoints (list, detail, update status, promote to dialer)
3. Connected pages listing and stats

Webhook events are unauthenticated (verified via HMAC signature).
Lead management endpoints require authentication + tenant context.
"""

import hashlib
import hmac
import os
import time
import redis as redis_lib
from datetime import datetime, date
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, desc, and_, case
from sqlalchemy.orm import Session

from loguru import logger

from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context
from app.core.facility_context import FacilityContext, get_facility_context
from app.services.facility_resolver import FacilityResolver, get_facility_resolver
from app.services.facility_derivation import derive_meta_leads_facility
from app.db.session import get_db, get_unscoped_session
from app.models.sqlalchemy_models import (
    OrganizationMetaPage,
    OrganizationMetaLead,
    PowerDialerLead,
)
from app.services.cache_service import get_redis_client
from app.services.rate_limit_service import rate_limit
from app.services.webhook_security import webhook_payload_limit, webhook_ip_allowlist

router = APIRouter(prefix="/meta-leads-webhook", tags=["Meta Leads Webhook"])

META_APP_SECRET = os.getenv("META_APP_SECRET", "")
META_WEBHOOK_VERIFY_TOKEN = os.getenv(
    "META_WEBHOOK_VERIFY_TOKEN",
    getattr(settings, "META_WEBHOOK_VERIFY_TOKEN", "") or "",
)

# Replay prevention constants
META_WEBHOOK_REDIS_PREFIX = "meta_webhook:"
META_WEBHOOK_EVENT_TTL = 3600  # 1 hour


def _meta_ip_key(request: Request) -> str:
    """Extract IP for rate limiting."""
    return f"ip:{request.client.host if request.client else 'unknown'}"


# =============================================================================
# Pydantic Schemas
# =============================================================================

class MetaLeadResponse(BaseModel):
    id: int
    organization_id: str
    meta_lead_id: str
    form_id: Optional[str] = None
    page_id: Optional[str] = None
    ad_id: Optional[str] = None
    ad_name: Optional[str] = None
    adset_id: Optional[str] = None
    adset_name: Optional[str] = None
    campaign_id: Optional[str] = None
    campaign_name: Optional[str] = None
    form_name: Optional[str] = None
    full_name: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone_number: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    country: Optional[str] = None
    form_responses: Optional[dict] = None
    platform: Optional[str] = None
    is_organic: bool = False
    created_time: Optional[datetime] = None
    status: str = "new"
    promoted_to_dialer_at: Optional[datetime] = None
    promoted_lead_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class MetaLeadListResponse(BaseModel):
    leads: List[MetaLeadResponse]
    total: int
    page: int
    per_page: int
    pages: int


class MetaLeadUpdateRequest(BaseModel):
    status: Optional[str] = Field(None, pattern="^(new|contacted|qualified|promoted|archived)$")


class MetaLeadPromoteRequest(BaseModel):
    facility_name: Optional[str] = None
    assign_rep_id: Optional[int] = None


class MetaLeadPromoteResponse(BaseModel):
    meta_lead_id: int
    dialer_lead_id: int
    status: str = "promoted"


class MetaLeadStatsResponse(BaseModel):
    total: int
    by_status: dict
    by_page: List[dict]
    today: int
    this_week: int


class ConnectedPageResponse(BaseModel):
    id: str
    page_id: str
    page_name: Optional[str] = None
    is_active: bool
    is_subscribed: bool
    subscription_error: Optional[str] = None
    connected_at: Optional[datetime] = None
    last_lead_received_at: Optional[datetime] = None
    leads_count: int = 0

    class Config:
        from_attributes = True


# =============================================================================
# Webhook Endpoints (Public — no auth)
# =============================================================================


@router.get("/webhook")
async def verify_leadgen_webhook(request: Request):
    """Meta leadgen webhook verification (GET).

    Meta sends hub.mode=subscribe, hub.verify_token, and hub.challenge.
    We return the challenge if the token matches.
    """
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == META_WEBHOOK_VERIFY_TOKEN:
        logger.info("Meta leadgen webhook verified successfully")
        return Response(content=challenge, media_type="text/plain")

    logger.warning(f"Meta leadgen webhook verification failed: mode={mode}")
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_leadgen_webhook(
    request: Request,
    _rate_limit: None = Depends(rate_limit(100, 60, key_func=_meta_ip_key)),
    _size: None = Depends(webhook_payload_limit(1_048_576)),
    _ip: None = Depends(webhook_ip_allowlist("META_WEBHOOK_IP_ALLOWLIST")),
):
    """Receive leadgen webhook events from Meta.

    Payload structure for leadgen:
    {
        "object": "page",
        "entry": [{
            "id": "<PAGE_ID>",
            "time": 1234567890,
            "changes": [{
                "field": "leadgen",
                "value": {
                    "leadgen_id": "123456",
                    "page_id": "789",
                    "form_id": "456",
                    "created_time": 1234567890
                }
            }]
        }]
    }

    Dispatches a Celery task per lead for async processing.
    Returns 200 immediately (Meta requires response within 20 seconds).
    """
    source_ip = request.client.host if request.client else "unknown"

    # Verify webhook signature
    body = await request.body()
    if META_APP_SECRET:
        signature = request.headers.get("X-Hub-Signature-256")
        if not signature:
            logger.warning(f"Meta leadgen webhook: missing signature header, source_ip={source_ip}")
            raise HTTPException(status_code=403, detail="Missing signature")
        expected = "sha256=" + hmac.new(
            META_APP_SECRET.encode(), body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            logger.warning(f"Meta leadgen webhook: invalid signature, source_ip={source_ip}")
            raise HTTPException(status_code=403, detail="Invalid signature")

    payload = await request.json()

    if payload.get("object") != "page":
        return {"status": "ignored"}

    # --- Timestamp validation (replay prevention) ---
    tolerance = settings.WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS
    now = time.time()
    for entry in payload.get("entry", []):
        entry_time = entry.get("time")
        if entry_time:
            age_seconds = now - entry_time
            if age_seconds > tolerance:
                logger.warning(
                    f"Meta webhook replay rejected: entry.time={entry_time}, "
                    f"age={age_seconds:.0f}s, tolerance={tolerance}s, "
                    f"source_ip={source_ip}"
                )
                raise HTTPException(status_code=403, detail="Request too old")
            if age_seconds < -60:
                logger.warning(
                    f"Meta webhook timestamp in future: entry.time={entry_time}, "
                    f"age={age_seconds:.0f}s, source_ip={source_ip}"
                )
                raise HTTPException(status_code=403, detail="Invalid timestamp")

    # Use unscoped session for cross-org page lookup
    redis_client = get_redis_client()
    db = get_unscoped_session()
    dispatched = 0
    try:
        for entry in payload.get("entry", []):
            page_id_from_entry = str(entry.get("id", ""))

            for change in entry.get("changes", []):
                if change.get("field") != "leadgen":
                    continue

                value = change.get("value", {})
                leadgen_id = value.get("leadgen_id")
                page_id = str(value.get("page_id", page_id_from_entry))
                form_id = value.get("form_id")

                if not leadgen_id:
                    logger.warning("Meta leadgen webhook: missing leadgen_id")
                    continue

                # --- Redis idempotency check ---
                redis_key = f"{META_WEBHOOK_REDIS_PREFIX}{leadgen_id}"
                if redis_client:
                    try:
                        if redis_client.exists(redis_key):
                            logger.info(
                                f"Duplicate meta webhook (Redis): leadgen_id={leadgen_id}, "
                                f"source_ip={source_ip}"
                            )
                            continue
                    except Exception as e:
                        logger.warning(f"Redis idempotency check failed for {leadgen_id}: {e}")

                # Find every org with a live subscription claim on this page.
                # The same Facebook Page can be connected by multiple orgs in
                # our system (e.g. a SaaS customer's own org plus an internal
                # org that runs their ads on their behalf). Each subscribed
                # org should receive its own copy of the lead, so we fan the
                # single webhook event out to one Celery task per org.
                #
                # is_subscribed=True is the source of truth for "this org owns
                # an active webhook subscription contract" — legacy/stale rows
                # (old polling-era connections, half-disconnected rows) won't
                # match.
                page_records = (
                    db.query(OrganizationMetaPage)
                    .filter(
                        OrganizationMetaPage.page_id == page_id,
                        OrganizationMetaPage.is_active.is_(True),
                        OrganizationMetaPage.is_subscribed.is_(True),
                    )
                    .all()
                )

                if not page_records:
                    logger.warning(f"Meta leadgen webhook: no active page for page_id={page_id}")
                    continue

                from app.workers.meta_leads_webhook_tasks import fetch_and_store_meta_lead
                for page_record in page_records:
                    fetch_and_store_meta_lead.delay(
                        leadgen_id=leadgen_id,
                        page_id=page_id,
                        form_id=form_id,
                        organization_id=page_record.organization_id,
                        page_record_id=page_record.id,
                    )
                    dispatched += 1
                    logger.info(
                        f"Dispatched meta lead fetch: leadgen_id={leadgen_id}, "
                        f"org={page_record.organization_id}, page={page_id}"
                    )

                # Mark as processed in Redis
                if redis_client:
                    try:
                        redis_client.setex(redis_key, META_WEBHOOK_EVENT_TTL, "1")
                    except Exception as e:
                        logger.warning(f"Failed to set Redis idempotency key for {leadgen_id}: {e}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error processing leadgen webhook: {e}")
    finally:
        db.close()

    return {"status": "ok", "dispatched": dispatched}


# =============================================================================
# Lead Management Endpoints (Authenticated)
# =============================================================================


@router.get("/leads/", response_model=MetaLeadListResponse)
async def list_meta_leads(
    status: Optional[str] = Query(None, description="Filter by status (comma-separated)"),
    page_id: Optional[str] = Query(None, description="Filter by source page_id"),
    campaign_id: Optional[str] = Query(None, description="Filter by Meta campaign_id"),
    search: Optional[str] = Query(None, description="Search by name"),
    sort: str = Query("created_time", description="Sort field"),
    order: str = Query("desc", description="Sort order: asc or desc"),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """List meta leads for the current organization."""
    query = db.query(OrganizationMetaLead).filter(
        OrganizationMetaLead.organization_id == tenant.org_id
    )
    # Epic 12 — scope leads to the current facility's campaigns (the Leads tab
    # was showing the same org-wide leads for every facility).
    query = derive_meta_leads_facility(query, fctx.facility_id, resolver)

    # Filter by status
    if status:
        statuses = [s.strip() for s in status.split(",")]
        query = query.filter(OrganizationMetaLead.status.in_(statuses))

    # Filter by page
    if page_id:
        query = query.filter(OrganizationMetaLead.page_id == page_id)

    # Filter by Meta campaign — used by source-attribution drilldown
    if campaign_id:
        query = query.filter(OrganizationMetaLead.campaign_id == campaign_id)

    # Search by name (searches decrypted full_name — may be slow on large datasets)
    if search:
        query = query.filter(
            OrganizationMetaLead.full_name.ilike(f"%{search}%")
        )

    # Count total
    total = query.count()

    # Sort
    sort_col = getattr(OrganizationMetaLead, sort, OrganizationMetaLead.created_time)
    if order == "asc":
        query = query.order_by(sort_col.asc())
    else:
        query = query.order_by(sort_col.desc())

    # Paginate
    offset = (page - 1) * per_page
    leads = query.offset(offset).limit(per_page).all()

    total_pages = (total + per_page - 1) // per_page

    return MetaLeadListResponse(
        leads=[MetaLeadResponse.model_validate(lead) for lead in leads],
        total=total,
        page=page,
        per_page=per_page,
        pages=total_pages,
    )


@router.get("/leads/{lead_id}", response_model=MetaLeadResponse)
async def get_meta_lead(
    lead_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Get a single meta lead by ID."""
    lead = (
        db.query(OrganizationMetaLead)
        .filter(
            OrganizationMetaLead.id == lead_id,
            OrganizationMetaLead.organization_id == tenant.org_id,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return MetaLeadResponse.model_validate(lead)


@router.patch("/leads/{lead_id}", response_model=MetaLeadResponse)
async def update_meta_lead(
    lead_id: int,
    update: MetaLeadUpdateRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Update a meta lead's status."""
    lead = (
        db.query(OrganizationMetaLead)
        .filter(
            OrganizationMetaLead.id == lead_id,
            OrganizationMetaLead.organization_id == tenant.org_id,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if update.status:
        lead.status = update.status
        lead.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(lead)
    return MetaLeadResponse.model_validate(lead)


@router.post("/leads/{lead_id}/promote", response_model=MetaLeadPromoteResponse)
async def promote_meta_lead_to_dialer(
    lead_id: int,
    request: MetaLeadPromoteRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Promote a meta lead to the power dialer.

    Copies lead data into PowerDialerLead and marks the meta lead as promoted.
    """
    lead = (
        db.query(OrganizationMetaLead)
        .filter(
            OrganizationMetaLead.id == lead_id,
            OrganizationMetaLead.organization_id == tenant.org_id,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if lead.promoted_lead_id:
        raise HTTPException(status_code=409, detail="Lead already promoted to dialer")

    # Create PowerDialerLead from meta lead data
    # sheet_name is NOT NULL on PowerDialerLead — use facility_name or form_name as fallback
    sheet_name = request.facility_name or lead.form_name or "Meta Leads"
    dialer_lead = PowerDialerLead(
        organization_id=lead.organization_id,
        meta_lead_id=lead.meta_lead_id,
        form_id=lead.form_id,
        ad_id=lead.ad_id,
        ad_name=lead.ad_name,
        adset_id=lead.adset_id,
        campaign_id=lead.campaign_id,
        campaign_name=lead.campaign_name,
        form_name=lead.form_name,
        full_name=lead.full_name,
        phone_number=lead.phone_number,
        phone_raw=lead.phone_raw,
        phone_number_hash=lead.phone_number_hash,
        platform=lead.platform,
        is_organic=lead.is_organic,
        created_time=lead.created_time,
        state=lead.state,
        form_responses=lead.form_responses,
        sheet_name=sheet_name,
        dialer_status="new",
        meta_lead_status="CREATED",
        facility_name=request.facility_name,
        assigned_rep_id=request.assign_rep_id,
    )
    db.add(dialer_lead)
    db.flush()

    # Update meta lead
    lead.status = "promoted"
    lead.promoted_to_dialer_at = datetime.utcnow()
    lead.promoted_lead_id = dialer_lead.id
    lead.updated_at = datetime.utcnow()

    db.commit()

    return MetaLeadPromoteResponse(
        meta_lead_id=lead.id,
        dialer_lead_id=dialer_lead.id,
        status="promoted",
    )


@router.get("/leads/stats/", response_model=MetaLeadStatsResponse)
async def get_meta_lead_stats(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    fctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Get summary stats for meta leads."""
    org_id = tenant.org_id
    # Epic 12 — scope all stat sub-queries to the current facility's campaigns.
    base_q = derive_meta_leads_facility(
        db.query(OrganizationMetaLead).filter(OrganizationMetaLead.organization_id == org_id),
        fctx.facility_id,
        resolver,
    )

    total = base_q.count()

    # By status
    status_counts = (
        derive_meta_leads_facility(
            db.query(
                OrganizationMetaLead.status,
                func.count(OrganizationMetaLead.id),
            ).filter(OrganizationMetaLead.organization_id == org_id),
            fctx.facility_id,
            resolver,
        )
        .group_by(OrganizationMetaLead.status)
        .all()
    )
    by_status = {s: c for s, c in status_counts}

    # By page
    page_counts = (
        derive_meta_leads_facility(
            db.query(
                OrganizationMetaLead.page_id,
                func.count(OrganizationMetaLead.id),
            ).filter(OrganizationMetaLead.organization_id == org_id),
            fctx.facility_id,
            resolver,
        )
        .group_by(OrganizationMetaLead.page_id)
        .all()
    )
    by_page = [{"page_id": p, "count": c} for p, c in page_counts]

    # Today (based on Meta's created_time, not DB insert time)
    today_start = datetime.combine(date.today(), datetime.min.time())
    today_count = base_q.filter(OrganizationMetaLead.created_time >= today_start).count()

    # This week (Mon-Sun)
    from datetime import timedelta
    week_start = today_start - timedelta(days=today_start.weekday())
    week_count = base_q.filter(OrganizationMetaLead.created_time >= week_start).count()

    return MetaLeadStatsResponse(
        total=total,
        by_status=by_status,
        by_page=by_page,
        today=today_count,
        this_week=week_count,
    )


# =============================================================================
# Connected Pages Endpoints (Authenticated)
# =============================================================================


@router.get("/pages/", response_model=List[ConnectedPageResponse])
async def list_connected_pages(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """List connected Facebook Pages for the current org."""
    pages = (
        db.query(OrganizationMetaPage)
        .filter(OrganizationMetaPage.organization_id == tenant.org_id)
        .order_by(OrganizationMetaPage.connected_at.desc())
        .all()
    )
    return [ConnectedPageResponse.model_validate(p) for p in pages]


@router.delete("/pages/{page_id}")
async def disconnect_page(
    page_id: str,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Disconnect a Facebook Page — deactivates it and unsubscribes from webhooks."""
    page_record = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == tenant.org_id,
            OrganizationMetaPage.page_id == page_id,
        )
        .first()
    )
    if not page_record:
        raise HTTPException(status_code=404, detail="Page not found")

    # Try to unsubscribe from webhooks
    if page_record.is_subscribed:
        try:
            page_token = page_record.get_page_access_token()
            import httpx
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.delete(
                    f"https://graph.facebook.com/v21.0/{page_id}/subscribed_apps",
                    params={"access_token": page_token},
                )
        except Exception as e:
            logger.warning(f"Failed to unsubscribe page {page_id} from webhooks: {e}")

    page_record.is_active = False
    page_record.is_subscribed = False
    db.commit()

    logger.info(f"Page {page_id} disconnected for org {tenant.org_id}")
    return {"status": "disconnected", "page_id": page_id}


# =============================================================================
# Backfill Endpoint (Authenticated)
# =============================================================================


class BackfillRequest(BaseModel):
    since_date: Optional[str] = Field(None, description="ISO date string (e.g. 2025-01-01). If omitted, fetches all available leads.")
    until_date: Optional[str] = Field(None, description="ISO date string (e.g. 2026-03-20). Defaults to now.")


class BackfillResponse(BaseModel):
    task_id: str
    page_id: str
    page_name: Optional[str] = None
    since_date: Optional[str] = None
    until_date: Optional[str] = None
    status: str = "started"


@router.post("/pages/{page_id}/backfill", response_model=BackfillResponse)
async def backfill_page_leads(
    page_id: str,
    request: BackfillRequest = BackfillRequest(),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Trigger a historical backfill of leads from a connected page.

    Fetches all lead forms on the page and retrieves leads with optional
    date range filtering. Deduplication ensures existing leads are skipped.
    """
    # Validate page belongs to org
    page_record = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == tenant.org_id,
            OrganizationMetaPage.page_id == page_id,
            OrganizationMetaPage.is_active.is_(True),
        )
        .first()
    )
    if not page_record:
        raise HTTPException(status_code=404, detail="Page not found or not active")

    # Parse date range to unix timestamps
    since_timestamp = None
    until_timestamp = None

    if request.since_date:
        try:
            since_dt = datetime.fromisoformat(request.since_date)
            since_timestamp = int(since_dt.timestamp())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid since_date format. Use ISO format: YYYY-MM-DD")

    if request.until_date:
        try:
            until_dt = datetime.fromisoformat(request.until_date)
            until_timestamp = int(until_dt.timestamp())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid until_date format. Use ISO format: YYYY-MM-DD")

    # Prevent duplicate backfills via Redis
    redis_key = f"meta_backfill:{page_record.id}"
    try:
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        r = redis_lib.from_url(redis_url, decode_responses=True)
        if r.get(redis_key):
            raise HTTPException(
                status_code=409,
                detail="A backfill is already in progress for this page. Please wait for it to complete."
            )
        r.setex(redis_key, 1800, "running")  # 30 min TTL
    except redis_lib.ConnectionError:
        pass  # If Redis is down, allow the backfill anyway

    # Dispatch backfill task
    from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page
    task = backfill_meta_leads_for_page.delay(
        page_record_id=page_record.id,
        organization_id=tenant.org_id,
        since_timestamp=since_timestamp,
        until_timestamp=until_timestamp,
    )

    logger.info(
        f"Backfill triggered for page {page_id} (org={tenant.org_id}), "
        f"task_id={task.id}, since={request.since_date}, until={request.until_date}"
    )

    return BackfillResponse(
        task_id=task.id,
        page_id=page_id,
        page_name=page_record.page_name,
        since_date=request.since_date,
        until_date=request.until_date,
        status="started",
    )


# =============================================================================
# Webhook Diagnostic Endpoint
# =============================================================================


@router.get("/diagnose/{page_id}")
async def diagnose_webhook(
    page_id: str,
    resubscribe: bool = Query(False, description="Re-subscribe page to leadgen webhook if token is valid"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """
    Full diagnostic for Meta leadgen webhook delivery.

    Checks:
    1. Page record and stored token status
    2. Token validity via /debug_token (type, expiry, scopes)
    3. App-level webhook subscription (object, fields, active, callback_url)
    4. Page-level subscribed_apps status
    5. Optionally re-subscribes the page with the stored page token

    Usage:
        GET /meta-leads-webhook/diagnose/{page_id}
        GET /meta-leads-webhook/diagnose/{page_id}?resubscribe=true
    """
    import httpx
    from app.models.sqlalchemy_models import OrganizationOAuthConnection

    diagnostics = {
        "page_id": page_id,
        "checks": {},
        "errors": [],
        "recommendations": [],
    }

    # --- Check 1: Page record exists and has a token ---
    page_record = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == tenant.org_id,
            OrganizationMetaPage.page_id == page_id,
        )
        .first()
    )

    if not page_record:
        raise HTTPException(status_code=404, detail="Page not found for this organization")

    diagnostics["checks"]["page_record"] = {
        "page_name": page_record.page_name,
        "is_active": page_record.is_active,
        "is_subscribed": page_record.is_subscribed,
        "subscription_error": page_record.subscription_error,
        "connected_at": str(page_record.connected_at) if page_record.connected_at else None,
        "last_lead_received_at": str(page_record.last_lead_received_at) if page_record.last_lead_received_at else None,
        "leads_count": page_record.leads_count,
    }

    # Decrypt page token
    page_token = None
    try:
        page_token = page_record.get_page_access_token()
        diagnostics["checks"]["page_token"] = {
            "exists": bool(page_token),
            "length": len(page_token) if page_token else 0,
            "preview": f"{page_token[:20]}...{page_token[-10:]}" if page_token and len(page_token) > 30 else "TOO_SHORT",
        }
    except Exception as e:
        diagnostics["checks"]["page_token"] = {"exists": False, "error": str(e)}
        diagnostics["errors"].append(f"Cannot decrypt page token: {e}")

    if not page_token:
        diagnostics["errors"].append("No page token available — cannot proceed with API checks")
        diagnostics["recommendations"].append("Re-connect the page via OAuth to get a fresh page token")
        return diagnostics

    app_id = settings.META_APP_ID
    app_secret = settings.META_APP_SECRET

    if not app_id or not app_secret:
        diagnostics["errors"].append("META_APP_ID or META_APP_SECRET not configured")
        return diagnostics

    app_token = f"{app_id}|{app_secret}"

    async with httpx.AsyncClient(timeout=30.0) as client:

        # --- Check 2: Debug the page token ---
        try:
            resp = await client.get(
                "https://graph.facebook.com/v21.0/debug_token",
                params={"input_token": page_token, "access_token": app_token},
            )
            debug_data = resp.json().get("data", {})
            diagnostics["checks"]["token_debug"] = {
                "type": debug_data.get("type"),
                "app_id": debug_data.get("app_id"),
                "is_valid": debug_data.get("is_valid"),
                "expires_at": debug_data.get("expires_at"),
                "never_expires": debug_data.get("expires_at") == 0,
                "scopes": debug_data.get("scopes", []),
                "granular_scopes": debug_data.get("granular_scopes", []),
                "profile_id": debug_data.get("profile_id"),
                "error": debug_data.get("error"),
            }

            if not debug_data.get("is_valid"):
                diagnostics["errors"].append("Page token is INVALID — subscription will not work")
                diagnostics["recommendations"].append("Re-connect the page via OAuth to get a fresh token, then re-subscribe")

            if debug_data.get("type") != "PAGE":
                diagnostics["errors"].append(f"Token type is '{debug_data.get('type')}', expected 'PAGE'")
                diagnostics["recommendations"].append("The stored token is not a page token — re-connect the page via OAuth")

            if debug_data.get("expires_at") and debug_data.get("expires_at") != 0:
                from datetime import timezone
                expiry = datetime.fromtimestamp(debug_data["expires_at"], tz=timezone.utc)
                if expiry < datetime.now(tz=timezone.utc):
                    diagnostics["errors"].append(f"Page token EXPIRED at {expiry.isoformat()}")
                    diagnostics["recommendations"].append("Token has expired — re-connect via OAuth")
                else:
                    diagnostics["checks"]["token_debug"]["expires_at_human"] = expiry.isoformat()
                    diagnostics["recommendations"].append(
                        f"Token is SHORT-LIVED (expires {expiry.isoformat()}). "
                        "Subscriptions made with short-lived tokens may silently stop working. "
                        "Ensure the user token used during OAuth was long-lived."
                    )

            scopes = debug_data.get("scopes", [])
            if "pages_manage_metadata" not in scopes:
                diagnostics["errors"].append("Token missing 'pages_manage_metadata' scope — required for webhook subscriptions")
            if "leads_retrieval" not in scopes:
                diagnostics["errors"].append("Token missing 'leads_retrieval' scope — required for leadgen webhooks")

        except Exception as e:
            diagnostics["checks"]["token_debug"] = {"error": str(e)}
            diagnostics["errors"].append(f"debug_token call failed: {e}")

        # --- Check 3: App-level webhook subscription ---
        try:
            resp = await client.get(
                f"https://graph.facebook.com/v21.0/{app_id}/subscriptions",
                params={"access_token": app_token},
            )
            subs = resp.json().get("data", [])
            page_sub = next((s for s in subs if s.get("object") == "page"), None)

            if page_sub:
                diagnostics["checks"]["app_subscription"] = {
                    "object": page_sub.get("object"),
                    "callback_url": page_sub.get("callback_url"),
                    "fields": [f.get("name") for f in page_sub.get("fields", [])],
                    "active": page_sub.get("active"),
                }

                if not page_sub.get("active"):
                    diagnostics["errors"].append("App-level webhook subscription is INACTIVE — Meta has disabled delivery")
                    diagnostics["recommendations"].append("Re-verify the webhook from the Meta Developer Dashboard")

                fields = [f.get("name") for f in page_sub.get("fields", [])]
                if "leadgen" not in fields:
                    diagnostics["errors"].append("'leadgen' field NOT in app-level subscription fields")
                    diagnostics["recommendations"].append("Add 'leadgen' to the webhook subscription fields in Meta Developer Dashboard")

                callback = page_sub.get("callback_url", "")
                if "api.clarionlabs.ai" not in callback:
                    diagnostics["errors"].append(f"Callback URL points to '{callback}' — should be api.clarionlabs.ai")
            else:
                diagnostics["checks"]["app_subscription"] = {"found": False, "all_subscriptions": subs}
                diagnostics["errors"].append("No 'page' object subscription found at app level")
                diagnostics["recommendations"].append("Set up the webhook subscription in Meta Developer Dashboard for object=page, field=leadgen")

        except Exception as e:
            diagnostics["checks"]["app_subscription"] = {"error": str(e)}
            diagnostics["errors"].append(f"App subscription check failed: {e}")

        # --- Check 4: Page-level subscribed_apps ---
        try:
            resp = await client.get(
                f"https://graph.facebook.com/v21.0/{page_id}/subscribed_apps",
                params={"access_token": page_token},
            )
            page_subs = resp.json()
            diagnostics["checks"]["page_subscription"] = page_subs

            sub_data = page_subs.get("data", [])
            if not sub_data:
                diagnostics["errors"].append("Page has NO subscribed apps — webhook events will not be delivered")
                diagnostics["recommendations"].append("Re-subscribe the page (use ?resubscribe=true)")
            else:
                our_app = next((s for s in sub_data if s.get("id") == app_id), None)
                if not our_app:
                    diagnostics["errors"].append(f"Our app ({app_id}) not in page's subscribed_apps list")
                    diagnostics["recommendations"].append("Re-subscribe the page (use ?resubscribe=true)")
                else:
                    fields = our_app.get("subscribed_fields", [])
                    if "leadgen" not in fields:
                        diagnostics["errors"].append("Our app is subscribed but 'leadgen' not in subscribed_fields")
                        diagnostics["recommendations"].append("Re-subscribe with leadgen field (use ?resubscribe=true)")

        except Exception as e:
            diagnostics["checks"]["page_subscription"] = {"error": str(e)}
            diagnostics["errors"].append(f"Page subscription check failed: {e}")

        # --- Check 5: Verify user token and OAuth connection health ---
        connection = (
            db.query(OrganizationOAuthConnection)
            .filter(
                OrganizationOAuthConnection.id == page_record.oauth_connection_id,
            )
            .first()
        )
        if connection:
            diagnostics["checks"]["oauth_connection"] = {
                "service": connection.service,
                "is_connected": connection.is_connected,
                "is_healthy": connection.is_healthy,
                "error_message": connection.error_message,
                "token_expires_at": str(connection.token_expires_at) if connection.token_expires_at else None,
                "last_refresh_at": str(connection.last_refresh_at) if connection.last_refresh_at else None,
            }
        else:
            diagnostics["checks"]["oauth_connection"] = {"found": False}
            diagnostics["errors"].append("OAuth connection record not found — page is orphaned")

        # --- Optional: Re-subscribe ---
        if resubscribe:
            try:
                resp = await client.post(
                    f"https://graph.facebook.com/v21.0/{page_id}/subscribed_apps",
                    params={
                        "access_token": page_token,
                        "subscribed_fields": "leadgen",
                    },
                )
                resub_result = resp.json()
                diagnostics["resubscribe"] = {
                    "status_code": resp.status_code,
                    "response": resub_result,
                }

                if resp.status_code == 200 and resub_result.get("success"):
                    page_record.is_subscribed = True
                    page_record.subscription_error = None
                    db.commit()
                    diagnostics["resubscribe"]["result"] = "SUCCESS — page re-subscribed to leadgen webhook"
                    logger.info(f"Diagnostic re-subscribed page {page_id} for org {tenant.org_id}")
                else:
                    error_msg = resub_result.get("error", {}).get("message", "Unknown error")
                    page_record.subscription_error = error_msg
                    db.commit()
                    diagnostics["resubscribe"]["result"] = f"FAILED: {error_msg}"
                    diagnostics["errors"].append(f"Re-subscription failed: {error_msg}")

            except Exception as e:
                diagnostics["resubscribe"] = {"error": str(e)}
                diagnostics["errors"].append(f"Re-subscribe call failed: {e}")

    # --- Summary ---
    if not diagnostics["errors"]:
        diagnostics["summary"] = (
            "All checks passed. Token is valid, subscriptions are active. "
            "If webhooks still aren't arriving, the issue is likely Standard Access "
            "on leads_retrieval (cannot be checked via API — verify in Meta Developer Dashboard "
            "under App Review → Permissions and Features)."
        )
    else:
        diagnostics["summary"] = f"{len(diagnostics['errors'])} issue(s) found. See errors and recommendations."

    diagnostics["manual_check_required"] = (
        "Check leads_retrieval permission level in Meta Developer Dashboard → "
        "App Review → Permissions and Features. Standard Access may allow polling but block webhook delivery. "
        "Submit for Advanced Access if currently Standard."
    )

    return diagnostics
