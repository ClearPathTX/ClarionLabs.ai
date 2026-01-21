"""
Meta (Facebook/Instagram) Lead Ads API Routes.

Provides endpoints for:
1. Webhook verification (GET) - Facebook verifies our webhook URL
2. Webhook receiver (POST) - Real-time lead notifications from Facebook
3. Lead management - CRUD operations for meta_leads table
4. Lead sync - Pull historical leads from Meta API
5. Auto-dialer integration - Convert Meta leads to dialer queue

Setup Requirements:
1. Create a Facebook App at developers.facebook.com
2. Add "Webhooks" product to your app
3. Subscribe to "leadgen" webhook for your Page(s)
4. Configure webhook URL: https://yourdomain.com/api/v1/meta-leads/webhook
5. Set verify token in .env: META_WEBHOOK_VERIFY_TOKEN
"""

import hashlib
import hmac
import os
import httpx
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func, desc, and_, or_
from sqlalchemy.orm import Session

from app.db.session import get_marketing_db, get_app_db
from app.models.sqlalchemy_models import MetaLead, MetaAdsCampaign, MetaAdsAccount
from app.models.auto_dialer_schemas import DialerLead, LeadStatus


router = APIRouter(prefix="/meta-leads", tags=["Meta Lead Ads"])


# =============================================================================
# Configuration
# =============================================================================

META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
META_APP_SECRET = os.getenv("META_APP_SECRET", "")
META_WEBHOOK_VERIFY_TOKEN = os.getenv("META_WEBHOOK_VERIFY_TOKEN", "clearpath_meta_leads_webhook_2024")
META_GRAPH_API_VERSION = "v21.0"
META_GRAPH_API_BASE = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"


# =============================================================================
# Pydantic Models
# =============================================================================

class MetaLeadResponse(BaseModel):
    """Response model for a single Meta lead"""
    id: int
    lead_id: str
    ad_account_id: str
    campaign_id: Optional[str] = None
    campaign_name: Optional[str] = None
    ad_id: Optional[str] = None
    form_id: Optional[str] = None
    full_name: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    platform: Optional[str] = None
    status: str
    vob_verified: bool
    admitted: bool
    dialer_status: Optional[str] = None
    custom_fields: Optional[Dict[str, Any]] = None
    created_time: datetime
    created_at: datetime

    class Config:
        from_attributes = True


class MetaLeadListResponse(BaseModel):
    """Paginated list of Meta leads"""
    leads: List[MetaLeadResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class UpdateLeadStatusRequest(BaseModel):
    """Request to update lead status"""
    status: Optional[str] = None
    vob_verified: Optional[bool] = None
    admitted: Optional[bool] = None
    notes: Optional[str] = None
    dialer_status: Optional[str] = None


class SyncLeadsRequest(BaseModel):
    """Request to sync leads from Meta API"""
    ad_account_id: Optional[str] = None  # Specific account, or all if None
    form_id: Optional[str] = None  # Specific form, or all if None
    days_back: int = Field(default=7, ge=1, le=90)  # How far back to sync


class SyncLeadsResponse(BaseModel):
    """Response from leads sync"""
    synced: int
    duplicates_skipped: int
    errors: int
    accounts_processed: List[str]


class WebhookTestResponse(BaseModel):
    """Response for webhook test endpoint"""
    status: str
    webhook_url: str
    verify_token_configured: bool
    app_secret_configured: bool
    access_token_configured: bool


class ConvertToDialerRequest(BaseModel):
    """Request to convert Meta leads to dialer queue"""
    lead_ids: Optional[List[int]] = None  # Specific leads, or filter-based if None
    status_filter: Optional[str] = "new"  # Only convert leads with this status
    account_id: Optional[str] = None  # For DialerLead account assignment
    account_name: Optional[str] = None
    max_leads: int = Field(default=100, ge=1, le=1000)


class ConvertToDialerResponse(BaseModel):
    """Response from converting leads to dialer"""
    converted: int
    skipped_no_phone: int
    skipped_already_queued: int
    leads: List[DialerLead]


# =============================================================================
# Webhook Endpoints
# =============================================================================

@router.get("/webhook")
async def verify_webhook(
    request: Request,
):
    """
    Facebook Webhook Verification Endpoint.

    Facebook sends a GET request to verify our webhook URL with these params:
    - hub.mode: Should be "subscribe"
    - hub.verify_token: Token we set when configuring the webhook
    - hub.challenge: Random string Facebook expects us to echo back

    This endpoint must be publicly accessible (no auth).
    """
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    logger.info(f"Webhook verification request: mode={mode}, token={token[:10] if token else 'None'}...")

    if mode == "subscribe" and token == META_WEBHOOK_VERIFY_TOKEN:
        logger.info("Webhook verified successfully")
        return Response(content=challenge, media_type="text/plain")

    logger.warning(f"Webhook verification failed: mode={mode}, token mismatch")
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    db: Session = Depends(get_marketing_db)
):
    """
    Facebook Webhook Receiver for Lead Notifications.

    When a user submits a lead form on Facebook/Instagram, Meta sends
    a POST request here with the lead data.

    Payload structure:
    {
        "object": "page",
        "entry": [{
            "id": "<PAGE_ID>",
            "time": 1234567890,
            "changes": [{
                "field": "leadgen",
                "value": {
                    "leadgen_id": "<LEAD_ID>",
                    "page_id": "<PAGE_ID>",
                    "form_id": "<FORM_ID>",
                    "ad_id": "<AD_ID>",
                    "adgroup_id": "<ADSET_ID>",
                    "created_time": 1234567890
                }
            }]
        }]
    }
    """
    # Verify signature if app secret is configured
    body = await request.body()

    if META_APP_SECRET:
        signature = request.headers.get("X-Hub-Signature-256", "")
        if signature:
            expected_sig = "sha256=" + hmac.new(
                META_APP_SECRET.encode(),
                body,
                hashlib.sha256
            ).hexdigest()

            if not hmac.compare_digest(signature, expected_sig):
                logger.warning("Invalid webhook signature")
                raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        payload = await request.json()
        logger.info(f"Received webhook payload: {payload}")

        if payload.get("object") != "page":
            logger.warning(f"Unexpected webhook object type: {payload.get('object')}")
            return {"status": "ignored", "reason": "not a page event"}

        leads_processed = 0
        errors = []

        for entry in payload.get("entry", []):
            page_id = entry.get("id")

            for change in entry.get("changes", []):
                if change.get("field") != "leadgen":
                    continue

                value = change.get("value", {})
                lead_id = value.get("leadgen_id")

                if not lead_id:
                    continue

                # Check if we already have this lead
                existing = db.query(MetaLead).filter(MetaLead.lead_id == lead_id).first()
                if existing:
                    logger.info(f"Lead {lead_id} already exists, skipping")
                    continue

                try:
                    # Fetch full lead data from Meta API
                    lead_data = await fetch_lead_details(lead_id)

                    if lead_data:
                        # Parse form fields
                        field_data = parse_lead_fields(lead_data.get("field_data", []))

                        # Create lead record
                        new_lead = MetaLead(
                            lead_id=lead_id,
                            ad_account_id=value.get("ad_account_id", ""),
                            campaign_id=lead_data.get("campaign_id"),
                            adset_id=value.get("adgroup_id"),
                            ad_id=value.get("ad_id"),
                            form_id=value.get("form_id"),
                            page_id=page_id,
                            full_name=field_data.get("full_name"),
                            first_name=field_data.get("first_name"),
                            last_name=field_data.get("last_name"),
                            email=field_data.get("email"),
                            phone=normalize_phone(field_data.get("phone_number") or field_data.get("phone")),
                            city=field_data.get("city"),
                            state=field_data.get("state"),
                            zip_code=field_data.get("zip") or field_data.get("zip_code"),
                            country=field_data.get("country"),
                            platform=lead_data.get("platform"),
                            custom_fields={k: v for k, v in field_data.items()
                                         if k not in ["full_name", "first_name", "last_name", "email",
                                                      "phone_number", "phone", "city", "state", "zip",
                                                      "zip_code", "country"]},
                            status="new",
                            created_time=datetime.fromtimestamp(value.get("created_time", 0))
                                        if value.get("created_time") else datetime.utcnow()
                        )

                        db.add(new_lead)
                        db.commit()
                        leads_processed += 1

                        logger.info(f"Stored new lead: {lead_id}, phone: {new_lead.phone}")

                except Exception as e:
                    logger.error(f"Error processing lead {lead_id}: {e}")
                    errors.append({"lead_id": lead_id, "error": str(e)})

        return {
            "status": "ok",
            "leads_processed": leads_processed,
            "errors": errors
        }

    except Exception as e:
        logger.error(f"Error processing webhook: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Lead Management Endpoints
# =============================================================================

@router.get("/leads", response_model=MetaLeadListResponse)
async def get_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status: Optional[str] = Query(None),
    ad_account_id: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    search: Optional[str] = Query(None, description="Search by name, email, or phone"),
    dialer_status: Optional[str] = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_marketing_db)
):
    """Get paginated list of Meta leads with optional filters"""
    try:
        # Build query
        query = db.query(MetaLead)

        # Date filter
        start_date = datetime.utcnow() - timedelta(days=days)
        query = query.filter(MetaLead.created_time >= start_date)

        # Status filters
        if status:
            query = query.filter(MetaLead.status == status)
        if dialer_status:
            query = query.filter(MetaLead.dialer_status == dialer_status)

        # Account/campaign filters
        if ad_account_id:
            query = query.filter(MetaLead.ad_account_id == ad_account_id)
        if campaign_id:
            query = query.filter(MetaLead.campaign_id == campaign_id)

        # Search
        if search:
            search_term = f"%{search}%"
            query = query.filter(
                or_(
                    MetaLead.full_name.ilike(search_term),
                    MetaLead.first_name.ilike(search_term),
                    MetaLead.last_name.ilike(search_term),
                    MetaLead.email.ilike(search_term),
                    MetaLead.phone.ilike(search_term)
                )
            )

        # Get total count
        total = query.count()

        # Paginate
        leads = query.order_by(desc(MetaLead.created_time)).offset(
            (page - 1) * page_size
        ).limit(page_size).all()

        # Get campaign names for response
        campaign_ids = [l.campaign_id for l in leads if l.campaign_id]
        campaign_names = {}
        if campaign_ids:
            campaigns = db.query(MetaAdsCampaign.campaign_id, MetaAdsCampaign.name).filter(
                MetaAdsCampaign.campaign_id.in_(campaign_ids)
            ).all()
            campaign_names = {c.campaign_id: c.name for c in campaigns}

        # Build response
        lead_responses = []
        for lead in leads:
            resp = MetaLeadResponse(
                id=lead.id,
                lead_id=lead.lead_id,
                ad_account_id=lead.ad_account_id,
                campaign_id=lead.campaign_id,
                campaign_name=campaign_names.get(lead.campaign_id),
                ad_id=lead.ad_id,
                form_id=lead.form_id,
                full_name=lead.full_name,
                first_name=lead.first_name,
                last_name=lead.last_name,
                email=lead.email,
                phone=lead.phone,
                city=lead.city,
                state=lead.state,
                zip_code=lead.zip_code,
                platform=lead.platform,
                status=lead.status,
                vob_verified=lead.vob_verified,
                admitted=lead.admitted,
                dialer_status=lead.dialer_status,
                custom_fields=lead.custom_fields,
                created_time=lead.created_time,
                created_at=lead.created_at
            )
            lead_responses.append(resp)

        return MetaLeadListResponse(
            leads=lead_responses,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size
        )

    except Exception as e:
        logger.error(f"Error getting leads: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/leads/{lead_id}", response_model=MetaLeadResponse)
async def get_lead(
    lead_id: int,
    db: Session = Depends(get_marketing_db)
):
    """Get a single Meta lead by database ID"""
    lead = db.query(MetaLead).filter(MetaLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Get campaign name
    campaign_name = None
    if lead.campaign_id:
        campaign = db.query(MetaAdsCampaign).filter(
            MetaAdsCampaign.campaign_id == lead.campaign_id
        ).first()
        if campaign:
            campaign_name = campaign.name

    return MetaLeadResponse(
        id=lead.id,
        lead_id=lead.lead_id,
        ad_account_id=lead.ad_account_id,
        campaign_id=lead.campaign_id,
        campaign_name=campaign_name,
        ad_id=lead.ad_id,
        form_id=lead.form_id,
        full_name=lead.full_name,
        first_name=lead.first_name,
        last_name=lead.last_name,
        email=lead.email,
        phone=lead.phone,
        city=lead.city,
        state=lead.state,
        zip_code=lead.zip_code,
        platform=lead.platform,
        status=lead.status,
        vob_verified=lead.vob_verified,
        admitted=lead.admitted,
        dialer_status=lead.dialer_status,
        custom_fields=lead.custom_fields,
        created_time=lead.created_time,
        created_at=lead.created_at
    )


@router.patch("/leads/{lead_id}", response_model=MetaLeadResponse)
async def update_lead(
    lead_id: int,
    update: UpdateLeadStatusRequest,
    db: Session = Depends(get_marketing_db)
):
    """Update a Meta lead's status"""
    lead = db.query(MetaLead).filter(MetaLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if update.status is not None:
        lead.status = update.status
    if update.vob_verified is not None:
        lead.vob_verified = update.vob_verified
    if update.admitted is not None:
        lead.admitted = update.admitted
    if update.notes is not None:
        lead.notes = update.notes
    if update.dialer_status is not None:
        lead.dialer_status = update.dialer_status

    lead.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(lead)

    return await get_lead(lead_id, db)


# =============================================================================
# Lead Sync Endpoints (Pull from Meta API)
# =============================================================================

@router.post("/sync", response_model=SyncLeadsResponse)
async def sync_leads(
    request: SyncLeadsRequest,
    db: Session = Depends(get_marketing_db)
):
    """
    Sync leads from Meta Lead Ads API.

    Pulls leads from the specified ad account(s) and form(s).
    This is a backup/catch-up mechanism - webhooks provide real-time delivery.
    """
    if not META_ACCESS_TOKEN:
        raise HTTPException(status_code=500, detail="META_ACCESS_TOKEN not configured")

    try:
        synced = 0
        duplicates = 0
        errors = 0
        accounts_processed = []

        # Get accounts to sync
        if request.ad_account_id:
            account_ids = [request.ad_account_id]
        else:
            # Get all accounts from database
            accounts = db.query(MetaAdsAccount.account_id).all()
            account_ids = [a.account_id for a in accounts]

        for account_id in account_ids:
            try:
                # Get lead forms for this account
                forms = await fetch_lead_forms(account_id)

                for form in forms:
                    form_id = form.get("id")

                    if request.form_id and form_id != request.form_id:
                        continue

                    # Fetch leads from this form
                    leads = await fetch_form_leads(form_id, request.days_back)

                    for lead_data in leads:
                        lead_id = lead_data.get("id")

                        # Check for duplicate
                        existing = db.query(MetaLead).filter(MetaLead.lead_id == lead_id).first()
                        if existing:
                            duplicates += 1
                            continue

                        try:
                            # Parse form fields
                            field_data = parse_lead_fields(lead_data.get("field_data", []))

                            # Create lead
                            new_lead = MetaLead(
                                lead_id=lead_id,
                                ad_account_id=account_id.replace("act_", ""),
                                campaign_id=lead_data.get("campaign_id"),
                                ad_id=lead_data.get("ad_id"),
                                form_id=form_id,
                                full_name=field_data.get("full_name"),
                                first_name=field_data.get("first_name"),
                                last_name=field_data.get("last_name"),
                                email=field_data.get("email"),
                                phone=normalize_phone(field_data.get("phone_number") or field_data.get("phone")),
                                city=field_data.get("city"),
                                state=field_data.get("state"),
                                zip_code=field_data.get("zip") or field_data.get("zip_code"),
                                country=field_data.get("country"),
                                platform=lead_data.get("platform"),
                                custom_fields={k: v for k, v in field_data.items()
                                             if k not in ["full_name", "first_name", "last_name", "email",
                                                          "phone_number", "phone", "city", "state", "zip",
                                                          "zip_code", "country"]},
                                status="new",
                                created_time=datetime.fromisoformat(
                                    lead_data.get("created_time", "").replace("Z", "+00:00")
                                ) if lead_data.get("created_time") else datetime.utcnow()
                            )

                            db.add(new_lead)
                            synced += 1

                        except Exception as e:
                            logger.error(f"Error creating lead {lead_id}: {e}")
                            errors += 1

                accounts_processed.append(account_id)

            except Exception as e:
                logger.error(f"Error syncing account {account_id}: {e}")
                errors += 1

        db.commit()

        return SyncLeadsResponse(
            synced=synced,
            duplicates_skipped=duplicates,
            errors=errors,
            accounts_processed=accounts_processed
        )

    except Exception as e:
        logger.error(f"Error syncing leads: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Auto-Dialer Integration
# =============================================================================

@router.post("/convert-to-dialer", response_model=ConvertToDialerResponse)
async def convert_to_dialer(
    request: ConvertToDialerRequest,
    db: Session = Depends(get_marketing_db)
):
    """
    Convert Meta leads to DialerLead format for the auto-dialer queue.

    This creates DialerLead objects that can be added to the auto-dialer
    service's queue for outbound calling.
    """
    try:
        # Build query
        query = db.query(MetaLead)

        if request.lead_ids:
            query = query.filter(MetaLead.id.in_(request.lead_ids))
        else:
            if request.status_filter:
                query = query.filter(MetaLead.status == request.status_filter)
            # Exclude leads already queued for dialer
            query = query.filter(
                or_(
                    MetaLead.dialer_status.is_(None),
                    MetaLead.dialer_status == ""
                )
            )

        leads = query.order_by(MetaLead.created_time.desc()).limit(request.max_leads).all()

        converted = []
        skipped_no_phone = 0
        skipped_already_queued = 0

        for lead in leads:
            # Skip if no phone
            if not lead.phone:
                skipped_no_phone += 1
                continue

            # Skip if already queued
            if lead.dialer_status in ["queued", "called"]:
                skipped_already_queued += 1
                continue

            # Create DialerLead
            dialer_lead = DialerLead(
                id=f"meta_{lead.id}",
                phone_number=lead.phone,
                name=lead.full_name or f"{lead.first_name or ''} {lead.last_name or ''}".strip() or None,
                area_code=lead.phone[:3] if lead.phone and len(lead.phone) >= 10 else None,
                state=lead.state,
                source="meta_lead_ads",
                account_id=request.account_id or lead.ad_account_id,
                account_name=request.account_name,
                custom_data={
                    "meta_lead_id": lead.id,
                    "lead_id": lead.lead_id,
                    "email": lead.email,
                    "campaign_id": lead.campaign_id,
                    "ad_id": lead.ad_id,
                    "form_id": lead.form_id,
                    "platform": lead.platform,
                    "custom_fields": lead.custom_fields
                },
                status=LeadStatus.PENDING
            )

            converted.append(dialer_lead)

            # Update lead status
            lead.dialer_status = "queued"
            lead.updated_at = datetime.utcnow()

        db.commit()

        return ConvertToDialerResponse(
            converted=len(converted),
            skipped_no_phone=skipped_no_phone,
            skipped_already_queued=skipped_already_queued,
            leads=converted
        )

    except Exception as e:
        logger.error(f"Error converting leads: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Stats & Diagnostics
# =============================================================================

@router.get("/stats")
async def get_lead_stats(
    days: int = Query(30, ge=1, le=365),
    ad_account_id: Optional[str] = Query(None),
    db: Session = Depends(get_marketing_db)
):
    """Get lead statistics"""
    try:
        start_date = datetime.utcnow() - timedelta(days=days)

        query = db.query(MetaLead).filter(MetaLead.created_time >= start_date)
        if ad_account_id:
            query = query.filter(MetaLead.ad_account_id == ad_account_id)

        total = query.count()

        # Status breakdown
        status_counts = db.query(
            MetaLead.status,
            func.count(MetaLead.id)
        ).filter(
            MetaLead.created_time >= start_date
        )
        if ad_account_id:
            status_counts = status_counts.filter(MetaLead.ad_account_id == ad_account_id)
        status_counts = dict(status_counts.group_by(MetaLead.status).all())

        # By account
        by_account = db.query(
            MetaLead.ad_account_id,
            func.count(MetaLead.id)
        ).filter(
            MetaLead.created_time >= start_date
        ).group_by(MetaLead.ad_account_id).all()

        # By day
        daily = db.query(
            func.date(MetaLead.created_time).label('date'),
            func.count(MetaLead.id).label('count')
        ).filter(
            MetaLead.created_time >= start_date
        )
        if ad_account_id:
            daily = daily.filter(MetaLead.ad_account_id == ad_account_id)
        daily = daily.group_by(func.date(MetaLead.created_time)).order_by('date').all()

        return {
            "total_leads": total,
            "date_range": {"start": start_date.isoformat(), "days": days},
            "by_status": status_counts,
            "by_account": {a: c for a, c in by_account},
            "daily_trend": [{"date": str(d.date), "count": d.count} for d in daily],
            "vob_verified": query.filter(MetaLead.vob_verified == True).count(),
            "admitted": query.filter(MetaLead.admitted == True).count()
        }

    except Exception as e:
        logger.error(f"Error getting stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/webhook-status", response_model=WebhookTestResponse)
async def check_webhook_status(request: Request):
    """Check webhook configuration status"""
    base_url = str(request.base_url).rstrip("/")

    return WebhookTestResponse(
        status="configured" if META_WEBHOOK_VERIFY_TOKEN else "not_configured",
        webhook_url=f"{base_url}/api/v1/meta-leads/webhook",
        verify_token_configured=bool(META_WEBHOOK_VERIFY_TOKEN),
        app_secret_configured=bool(META_APP_SECRET),
        access_token_configured=bool(META_ACCESS_TOKEN)
    )


@router.get("/forms")
async def get_lead_forms(
    ad_account_id: Optional[str] = Query(None),
    db: Session = Depends(get_marketing_db)
):
    """Get lead forms from Meta API"""
    if not META_ACCESS_TOKEN:
        raise HTTPException(status_code=500, detail="META_ACCESS_TOKEN not configured")

    try:
        all_forms = []

        if ad_account_id:
            account_ids = [ad_account_id]
        else:
            accounts = db.query(MetaAdsAccount.account_id).all()
            account_ids = [a.account_id for a in accounts]

        for account_id in account_ids:
            forms = await fetch_lead_forms(account_id)
            for form in forms:
                form["account_id"] = account_id
            all_forms.extend(forms)

        return {"forms": all_forms, "total": len(all_forms)}

    except Exception as e:
        logger.error(f"Error getting forms: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Helper Functions
# =============================================================================

async def fetch_lead_details(lead_id: str) -> Optional[Dict[str, Any]]:
    """Fetch full lead details from Meta Graph API"""
    if not META_ACCESS_TOKEN:
        logger.warning("META_ACCESS_TOKEN not configured, cannot fetch lead details")
        return None

    try:
        url = f"{META_GRAPH_API_BASE}/{lead_id}"
        params = {
            "access_token": META_ACCESS_TOKEN,
            "fields": "id,created_time,ad_id,ad_name,adset_id,adset_name,campaign_id,campaign_name,form_id,is_organic,platform,field_data"
        }

        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params)

            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"Failed to fetch lead {lead_id}: {response.status_code} - {response.text}")
                return None

    except Exception as e:
        logger.error(f"Error fetching lead {lead_id}: {e}")
        return None


async def fetch_lead_forms(ad_account_id: str) -> List[Dict[str, Any]]:
    """Fetch lead forms for an ad account"""
    try:
        # Ensure account ID has act_ prefix
        if not ad_account_id.startswith("act_"):
            ad_account_id = f"act_{ad_account_id}"

        url = f"{META_GRAPH_API_BASE}/{ad_account_id}/leadgen_forms"
        params = {
            "access_token": META_ACCESS_TOKEN,
            "fields": "id,name,status,leads_count,created_time"
        }

        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params)

            if response.status_code == 200:
                data = response.json()
                return data.get("data", [])
            else:
                logger.error(f"Failed to fetch forms for {ad_account_id}: {response.status_code}")
                return []

    except Exception as e:
        logger.error(f"Error fetching forms for {ad_account_id}: {e}")
        return []


async def fetch_form_leads(form_id: str, days_back: int = 7) -> List[Dict[str, Any]]:
    """Fetch leads from a specific form"""
    try:
        url = f"{META_GRAPH_API_BASE}/{form_id}/leads"
        params = {
            "access_token": META_ACCESS_TOKEN,
            "fields": "id,created_time,ad_id,ad_name,campaign_id,campaign_name,platform,field_data"
        }

        # Filter by date
        since = datetime.utcnow() - timedelta(days=days_back)
        params["filtering"] = f'[{{"field":"time_created","operator":"GREATER_THAN","value":"{int(since.timestamp())}"}}]'

        all_leads = []

        async with httpx.AsyncClient() as client:
            while url:
                response = await client.get(url, params=params)

                if response.status_code == 200:
                    data = response.json()
                    all_leads.extend(data.get("data", []))

                    # Handle pagination
                    paging = data.get("paging", {})
                    url = paging.get("next")
                    params = {}  # Next URL includes params
                else:
                    logger.error(f"Failed to fetch leads from form {form_id}: {response.status_code}")
                    break

        return all_leads

    except Exception as e:
        logger.error(f"Error fetching leads from form {form_id}: {e}")
        return []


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
    """Normalize phone number to digits only, with country code handling"""
    if not phone:
        return None

    # Remove all non-digit characters
    digits = ''.join(c for c in phone if c.isdigit())

    # Handle US numbers
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]  # Remove leading 1

    # Validate length
    if len(digits) < 10:
        return None

    return digits