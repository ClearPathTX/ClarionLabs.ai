"""
Meta lead-forms settings API (ClearPath admin only).

Drives the internal settings page where admins attach a CallTrackingMetrics
FormReactor URL to each Meta lead form — replacing the legacy Zapier
email-to-CTM automation. Every endpoint is gated by get_current_clearpath_admin.
"""
import os
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_clearpath_admin
from app.db.session import SessionLocal, get_db
from app.models.sqlalchemy_models import (
    CtmFormReactor,
    MetaLeadForm,
    OrganizationMetaPage,
    PowerDialerLead,
    User,
)
from app.services.org_resolver import CLEARPATH_ORG_ID
from app.workers.ctm_forward_tasks import (
    BULK_RESYNC_MAX_DAYS,
    BULK_RESYNC_MAX_LEADS,
    _ctm_response_ok,
    acquire_bulk_resync_lock,
    build_ctm_formreactor_payload,
    bulk_resync_form,
    forward_lead_to_ctm,
    release_bulk_resync_lock,
)
from app.workers.ctm_form_reactors_sync_tasks import sync_ctm_form_reactors
from app.workers.meta_forms_discovery_tasks import (
    META_GRAPH_API_URL,
    discover_meta_lead_forms,
)


def _system_meta_token() -> Optional[str]:
    token = os.getenv("META_ACCESS_TOKEN", "")
    return token or None


router = APIRouter(prefix="/meta-forms", tags=["Meta Forms Settings"])


_CTM_URL_PATTERN = re.compile(
    r"^https://api\.calltrackingmetrics\.com/api/v1/formreactor/"
    r"[A-Za-z0-9_\-]+(?:\.json)?(?:\?[A-Za-z0-9_=&.%~+\-]+)?/?$"
)


# =============================================================================
# Pydantic schemas
# =============================================================================


class LinkedAd(BaseModel):
    ad_id: Optional[str] = None
    ad_name: Optional[str] = None
    campaign_name: Optional[str] = None
    last_seen_at: Optional[str] = None


class MetaFormOut(BaseModel):
    id: str
    organization_id: str
    page_id: Optional[str] = None
    page_name: Optional[str] = None
    form_id: str
    form_name: Optional[str] = None
    ctm_receiver_url: Optional[str] = None
    ctm_form_reactor_id: Optional[str] = None
    forwarding_enabled: bool
    first_seen_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None
    # Meta's actual creation timestamp from Graph API (created_time on the
    # leadgen form). Drives the date sort + grouping in the UI form picker.
    meta_created_time: Optional[datetime] = None
    last_forwarded_at: Optional[datetime] = None
    last_forward_error: Optional[str] = None
    last_forward_status_code: Optional[int] = None
    forward_error_count: int = 0
    linked_ads: List[LinkedAd] = Field(default_factory=list)


class MetaFormUpdate(BaseModel):
    # Sentinel for "no change": treat an explicit None as unlink.
    ctm_receiver_url: Optional[str] = Field(
        default=None,
        description="Custom CTM FormReactor URL override. Pass empty string to clear.",
    )
    ctm_form_reactor_id: Optional[str] = Field(
        default=None,
        description=(
            "FK to ctm_form_reactors. Set to link the form to a reactor (mirrors "
            "the reactor's receiver_url into ctm_receiver_url). Pass empty string "
            "to unlink without changing the URL."
        ),
    )
    forwarding_enabled: Optional[bool] = None


class CtmReactorOut(BaseModel):
    id: str
    ctm_reactor_id: str
    name: Optional[str] = None
    tracking_source: Optional[str] = None
    receiver_url: Optional[str] = None
    is_active: bool
    linked_forms_count: int = 0
    last_synced_at: Optional[datetime] = None
    first_seen_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class CtmReactorUpdate(BaseModel):
    receiver_url: Optional[str] = Field(
        default=None,
        description="CTM FormReactor URL. Pass empty string to clear.",
    )


class RefreshResponse(BaseModel):
    queued: bool
    task_id: Optional[str] = None


class TestResponse(BaseModel):
    ok: bool
    status_code: Optional[int] = None
    request_payload: Dict[str, Any]
    response_body: Optional[str] = None
    error: Optional[str] = None


class AdsResponse(BaseModel):
    form_id: str
    ads: List[Dict[str, Any]]


# =============================================================================
# Helpers
# =============================================================================


def _serialize_form(form: MetaLeadForm, page_name: Optional[str]) -> MetaFormOut:
    return MetaFormOut(
        id=form.id,
        organization_id=form.organization_id,
        page_id=form.page_id,
        page_name=page_name,
        form_id=form.form_id,
        form_name=form.form_name,
        ctm_receiver_url=form.ctm_receiver_url,
        ctm_form_reactor_id=form.ctm_form_reactor_id,
        forwarding_enabled=bool(form.forwarding_enabled),
        first_seen_at=form.first_seen_at,
        last_seen_at=form.last_seen_at,
        meta_created_time=form.meta_created_time,
        last_forwarded_at=form.last_forwarded_at,
        last_forward_error=form.last_forward_error,
        last_forward_status_code=form.last_forward_status_code,
        forward_error_count=form.forward_error_count or 0,
        linked_ads=[LinkedAd(**entry) for entry in (form.linked_ads or [])],
    )


def _validate_ctm_url(url: str) -> str:
    url = url.strip()
    if not _CTM_URL_PATTERN.match(url):
        raise HTTPException(
            status_code=400,
            detail=(
                "ctm_receiver_url must be a CTM FormReactor URL "
                "(https://api.calltrackingmetrics.com/api/v1/formreactor/...)"
            ),
        )
    return url


def _page_token_for_form(db: Session, form: MetaLeadForm) -> Optional[str]:
    if form.page_id_ref:
        page = db.query(OrganizationMetaPage).filter(OrganizationMetaPage.id == form.page_id_ref).first()
        if page:
            tok = page.get_page_access_token()
            if tok:
                return tok
    if form.page_id:
        page = (
            db.query(OrganizationMetaPage)
            .filter(
                OrganizationMetaPage.organization_id == form.organization_id,
                OrganizationMetaPage.page_id == form.page_id,
            )
            .first()
        )
        if page:
            tok = page.get_page_access_token()
            if tok:
                return tok
    # Fallback to system user token (ClearPath org uses META_ACCESS_TOKEN directly).
    if form.organization_id == CLEARPATH_ORG_ID:
        return _system_meta_token()
    return None


# =============================================================================
# Endpoints
# =============================================================================


@router.get("/", response_model=List[MetaFormOut])
async def list_meta_forms(
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """List every Meta lead form known for the ClearPath org."""
    org_id = CLEARPATH_ORG_ID
    forms = (
        db.query(MetaLeadForm)
        .filter(MetaLeadForm.organization_id == org_id)
        .order_by(MetaLeadForm.last_seen_at.desc())
        .all()
    )

    page_names: Dict[str, str] = {}
    if forms:
        page_ids = [f.page_id for f in forms if f.page_id]
        if page_ids:
            pages = (
                db.query(OrganizationMetaPage)
                .filter(
                    OrganizationMetaPage.organization_id == org_id,
                    OrganizationMetaPage.page_id.in_(set(page_ids)),
                )
                .all()
            )
            page_names = {p.page_id: (p.page_name or "") for p in pages}

    return [_serialize_form(f, page_names.get(f.page_id or "", None)) for f in forms]


@router.patch("/{form_id}", response_model=MetaFormOut)
async def update_meta_form(
    form_id: str,
    payload: MetaFormUpdate,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """Update the CTM URL and/or forwarding toggle for a single form."""
    form = (
        db.query(MetaLeadForm)
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.form_id == form_id,
        )
        .first()
    )
    if not form:
        raise HTTPException(status_code=404, detail="Meta form not found")

    # Pydantic v2: fields_set tells us what the client actually sent,
    # so we can treat "not provided" differently from "explicit null/empty".
    fields_set = payload.model_fields_set

    # 1) Reactor linking — done first so a subsequent explicit ctm_receiver_url
    # override (rare) still wins.
    if "ctm_form_reactor_id" in fields_set:
        reactor_id_value = (payload.ctm_form_reactor_id or "").strip()
        if reactor_id_value == "":
            # unlink without changing the URL
            form.ctm_form_reactor_id = None
        else:
            reactor = (
                db.query(CtmFormReactor)
                .filter(
                    CtmFormReactor.organization_id == CLEARPATH_ORG_ID,
                    CtmFormReactor.id == reactor_id_value,
                )
                .first()
            )
            if not reactor:
                raise HTTPException(status_code=404, detail="CTM FormReactor not found")
            if not reactor.receiver_url:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Selected FormReactor has no receiver_url yet. "
                        "Paste its URL on the FormReactors panel first."
                    ),
                )
            form.ctm_form_reactor_id = reactor.id
            form.ctm_receiver_url = reactor.receiver_url

    # 2) Manual URL override — clears the reactor FK (admin is going off-picker).
    if "ctm_receiver_url" in fields_set:
        url = (payload.ctm_receiver_url or "").strip()
        if url == "":
            form.ctm_receiver_url = None
            form.ctm_form_reactor_id = None
            form.forwarding_enabled = False
        else:
            validated = _validate_ctm_url(url)
            form.ctm_receiver_url = validated
            form.ctm_form_reactor_id = None

    if payload.forwarding_enabled is not None:
        if payload.forwarding_enabled and not form.ctm_receiver_url:
            raise HTTPException(
                status_code=400,
                detail="Cannot enable forwarding without a ctm_receiver_url",
            )
        form.forwarding_enabled = payload.forwarding_enabled

    form.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(form)

    page_name = None
    if form.page_id:
        page = (
            db.query(OrganizationMetaPage)
            .filter(
                OrganizationMetaPage.organization_id == CLEARPATH_ORG_ID,
                OrganizationMetaPage.page_id == form.page_id,
            )
            .first()
        )
        if page:
            page_name = page.page_name

    logger.info(
        f"[meta-forms] user={current_user.id} updated form={form_id} "
        f"forwarding_enabled={form.forwarding_enabled} url_set={bool(form.ctm_receiver_url)}"
    )
    return _serialize_form(form, page_name)


@router.post("/refresh", response_model=RefreshResponse)
async def refresh_meta_forms(
    current_user: User = Depends(get_current_clearpath_admin),
):
    """Enqueue the discovery task on-demand. Returns the Celery task ID."""
    async_result = discover_meta_lead_forms.delay(organization_id=CLEARPATH_ORG_ID)
    return RefreshResponse(queued=True, task_id=getattr(async_result, "id", None))


@router.get("/{form_id}/ads", response_model=AdsResponse)
async def get_form_ads(
    form_id: str,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Return the list of ads observed for this form.

    Meta's LeadgenForm node doesn't expose an `ads` edge, so there's no
    cheap live lookup. Instead we surface `linked_ads` — the rolling list
    of ads accumulated from inbound leads as they arrive — ordered by
    most recently seen.
    """
    form = (
        db.query(MetaLeadForm)
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.form_id == form_id,
        )
        .first()
    )
    if not form:
        raise HTTPException(status_code=404, detail="Meta form not found")

    ads: List[Dict[str, Any]] = []
    for entry in form.linked_ads or []:
        ads.append(
            {
                "ad_id": entry.get("ad_id"),
                "ad_name": entry.get("ad_name"),
                "adset_id": None,
                "adset_name": None,
                "campaign_id": None,
                "campaign_name": entry.get("campaign_name"),
            }
        )

    return AdsResponse(form_id=form_id, ads=ads)


@router.post("/{form_id}/test", response_model=TestResponse)
async def test_meta_form_forwarding(
    form_id: str,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Build a payload from the most recent lead on this form and POST it to the
    configured CTM URL. Intended for operator smoke-testing after wiring up a
    new form — returns the outbound payload + CTM response.
    """
    form = (
        db.query(MetaLeadForm)
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.form_id == form_id,
        )
        .first()
    )
    if not form:
        raise HTTPException(status_code=404, detail="Meta form not found")
    if not form.ctm_receiver_url:
        raise HTTPException(status_code=400, detail="No ctm_receiver_url configured")

    recent_lead = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            PowerDialerLead.form_id == form_id,
        )
        .order_by(PowerDialerLead.created_at.desc())
        .first()
    )
    if not recent_lead:
        raise HTTPException(
            status_code=400,
            detail="No leads on this form yet — cannot build a test payload",
        )

    payload_fields = build_ctm_formreactor_payload(recent_lead)
    # Convert tuples → dict for display in the UI response. Keys like
    # "custom_fields[foo]" stay intact so operators can see the exact wire shape.
    payload_display: Dict[str, Any] = {k: v for k, v in payload_fields}
    body = urlencode(payload_fields)

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                form.ctm_receiver_url,
                content=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
    except httpx.HTTPError as e:
        return TestResponse(
            ok=False,
            status_code=None,
            request_payload=payload_display,
            response_body=None,
            error=str(e),
        )

    ok, error_msg = _ctm_response_ok(response.status_code, response.text or "")
    return TestResponse(
        ok=ok,
        status_code=response.status_code,
        request_payload=payload_display,
        response_body=response.text[:2000],
        error=None if ok else (error_msg or f"HTTP {response.status_code}"),
    )


# =============================================================================
# CTM FormReactor endpoints
# =============================================================================


def _serialize_reactor(reactor: CtmFormReactor, linked_count: int) -> CtmReactorOut:
    return CtmReactorOut(
        id=reactor.id,
        ctm_reactor_id=reactor.ctm_reactor_id,
        name=reactor.name,
        tracking_source=reactor.tracking_source,
        receiver_url=reactor.receiver_url,
        is_active=bool(reactor.is_active),
        linked_forms_count=linked_count,
        last_synced_at=reactor.last_synced_at,
        first_seen_at=reactor.first_seen_at,
        created_at=reactor.created_at,
    )


@router.get("/ctm-reactors", response_model=List[CtmReactorOut])
async def list_ctm_reactors(
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """List every cached CTM FormReactor for the ClearPath org."""
    reactors = (
        db.query(CtmFormReactor)
        .filter(CtmFormReactor.organization_id == CLEARPATH_ORG_ID)
        .order_by(CtmFormReactor.is_active.desc(), CtmFormReactor.name)
        .all()
    )

    # One query for all linked form counts, grouped by reactor id
    from sqlalchemy import func
    counts = dict(
        db.query(MetaLeadForm.ctm_form_reactor_id, func.count(MetaLeadForm.id))
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.ctm_form_reactor_id.isnot(None),
        )
        .group_by(MetaLeadForm.ctm_form_reactor_id)
        .all()
    )

    return [_serialize_reactor(r, int(counts.get(r.id, 0))) for r in reactors]


@router.patch("/ctm-reactors/{reactor_id}", response_model=CtmReactorOut)
async def update_ctm_reactor(
    reactor_id: str,
    payload: CtmReactorUpdate,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Update a reactor's receiver_url. Cascades the new URL to every Meta form
    linked via ctm_form_reactor_id in the same transaction.
    """
    reactor = (
        db.query(CtmFormReactor)
        .filter(
            CtmFormReactor.organization_id == CLEARPATH_ORG_ID,
            CtmFormReactor.id == reactor_id,
        )
        .first()
    )
    if not reactor:
        raise HTTPException(status_code=404, detail="CTM FormReactor not found")

    cascade_count = 0
    fields_set = payload.model_fields_set
    if "receiver_url" in fields_set:
        url = (payload.receiver_url or "").strip()
        if url == "":
            reactor.receiver_url = None
        else:
            reactor.receiver_url = _validate_ctm_url(url)

        # Cascade to linked Meta forms
        linked_forms = (
            db.query(MetaLeadForm)
            .filter(
                MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
                MetaLeadForm.ctm_form_reactor_id == reactor.id,
            )
            .all()
        )
        now = datetime.utcnow()
        for form in linked_forms:
            if form.ctm_receiver_url != reactor.receiver_url:
                form.ctm_receiver_url = reactor.receiver_url
                form.updated_at = now
                # If clearing the URL, also disable forwarding on linked forms
                if not reactor.receiver_url:
                    form.forwarding_enabled = False
                cascade_count += 1

    reactor.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(reactor)

    # Recompute linked count for the response
    from sqlalchemy import func
    linked_count = int(
        db.query(func.count(MetaLeadForm.id))
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.ctm_form_reactor_id == reactor.id,
        )
        .scalar()
        or 0
    )

    logger.info(
        f"[meta-forms] user={current_user.id} updated ctm_reactor={reactor_id} "
        f"url_set={bool(reactor.receiver_url)} cascade_updates={cascade_count}"
    )
    return _serialize_reactor(reactor, linked_count)


@router.post("/ctm-reactors/refresh", response_model=RefreshResponse)
async def refresh_ctm_reactors(
    current_user: User = Depends(get_current_clearpath_admin),
):
    """Enqueue a CTM FormReactor sync for the ClearPath org."""
    async_result = sync_ctm_form_reactors.delay(organization_id=CLEARPATH_ORG_ID)
    return RefreshResponse(queued=True, task_id=getattr(async_result, "id", None))


# =============================================================================
# Monitoring + manual sync (per-lead CTM forwarding state)
# =============================================================================


class FormLeadOut(BaseModel):
    lead_id: int
    name: Optional[str] = None
    phone: Optional[str] = None
    state: Optional[str] = None
    created_at: Optional[datetime] = None
    ctm_forward_status: Optional[str] = None  # success|failed|queued|skipped|None
    ctm_forwarded_at: Optional[datetime] = None
    ctm_last_attempt_at: Optional[datetime] = None
    ctm_attempt_count: int = 0
    ctm_last_error: Optional[str] = None
    ctm_last_status_code: Optional[int] = None


class FormLeadsPage(BaseModel):
    items: List[FormLeadOut]
    total: int
    limit: int
    offset: int
    page_stats: Dict[str, int]


class FormSyncStats(BaseModel):
    form_id: str
    forwarding_enabled: bool
    ctm_receiver_url_set: bool
    total_leads: int
    success_count: int
    failed_count: int
    queued_count: int
    unknown_count: int
    last_24h: Dict[str, int]
    last_7d: Dict[str, int]
    oldest_unsynced_at: Optional[datetime] = None
    newest_failure_at: Optional[datetime] = None
    latest_error: Optional[str] = None


class ManualSyncRequest(BaseModel):
    start: datetime
    end: datetime
    only_failed: bool = True
    force: bool = False
    override_disabled: bool = False


class ManualSyncResponse(BaseModel):
    queued: bool
    task_id: Optional[str] = None
    estimated_leads: int
    message: Optional[str] = None


class FormHealth(BaseModel):
    form_id: str
    form_name: Optional[str] = None
    page_id: Optional[str] = None
    page_name: Optional[str] = None
    forwarding_enabled: bool
    ctm_receiver_url_set: bool
    success_24h: int
    failed_24h: int
    queued: int
    last_forwarded_at: Optional[datetime] = None
    latest_error: Optional[str] = None
    health: str  # healthy|degraded|failing|inactive


class MonitoringOverview(BaseModel):
    forms: List[FormHealth]
    totals: Dict[str, int]


class SingleResyncRequest(BaseModel):
    force: bool = False


class BulkResyncRequest(BaseModel):
    lead_ids: List[int] = Field(..., min_length=1, max_length=200)
    force: bool = False


class BulkResyncResponse(BaseModel):
    queued: int
    skipped_already_synced: int
    missing: int
    task_ids: List[str] = Field(default_factory=list)


class LeadDetailResponse(BaseModel):
    lead_id: int
    form_id: Optional[str] = None
    form_name: Optional[str] = None
    page_id: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    state: Optional[str] = None
    facility_name: Optional[str] = None
    campaign_id: Optional[str] = None
    campaign_name: Optional[str] = None
    ad_id: Optional[str] = None
    ad_name: Optional[str] = None
    created_at: Optional[datetime] = None
    form_responses: Dict[str, Any] = Field(default_factory=dict)
    ctm_forward_status: Optional[str] = None
    ctm_forwarded_at: Optional[datetime] = None
    ctm_last_attempt_at: Optional[datetime] = None
    ctm_attempt_count: int = 0
    ctm_last_error: Optional[str] = None
    ctm_last_status_code: Optional[int] = None
    ctm_receiver_url: Optional[str] = None  # masked (last 12 chars)
    forwarding_enabled: bool = False
    payload_pairs: List[List[str]] = Field(default_factory=list)
    payload_body: str = ""


def _serialize_lead(lead: PowerDialerLead) -> FormLeadOut:
    # full_name and phone_number are EncryptedString — accessing attribute decrypts.
    return FormLeadOut(
        lead_id=lead.id,
        name=lead.full_name or lead.contact_name,
        phone=lead.phone_number,
        state=lead.state,
        created_at=lead.created_at,
        ctm_forward_status=lead.ctm_forward_status,
        ctm_forwarded_at=lead.ctm_forwarded_at,
        ctm_last_attempt_at=lead.ctm_last_attempt_at,
        ctm_attempt_count=lead.ctm_attempt_count or 0,
        ctm_last_error=lead.ctm_last_error,
        ctm_last_status_code=lead.ctm_last_status_code,
    )


def _bucket_status(s: Optional[str]) -> str:
    if s is None:
        return 'unknown'
    if s in ('success', 'failed', 'queued', 'skipped'):
        return s
    return 'unknown'


def _ensure_form_or_404(db: Session, form_id: str) -> MetaLeadForm:
    form = (
        db.query(MetaLeadForm)
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.form_id == form_id,
        )
        .first()
    )
    if not form:
        raise HTTPException(status_code=404, detail="Meta form not found")
    return form


@router.get("/{form_id}/leads", response_model=FormLeadsPage)
async def list_form_leads(
    form_id: str,
    status: str = "all",
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    limit: int = 50,
    offset: int = 0,
    q: Optional[str] = None,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Paginated lead list for a form, with per-lead CTM forwarding status.
    `status` ∈ {all, success, failed, queued, skipped, unknown}. `unknown` =
    pre-feature leads where ctm_forward_status is NULL.

    `q`: optional search. If it contains 7+ digits we hash and exact-match on
    `phone_number_hash` (full-corpus phone search). Non-digit queries are
    returned unfiltered server-side — the UI does name search client-side on
    the loaded page since `full_name` is encrypted at rest.
    """
    _ensure_form_or_404(db, form_id)

    if limit < 1 or limit > 200:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 200")
    if offset < 0:
        raise HTTPException(status_code=400, detail="offset must be >= 0")

    base = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            PowerDialerLead.form_id == form_id,
        )
    )
    if start is not None:
        base = base.filter(PowerDialerLead.created_at >= start)
    if end is not None:
        base = base.filter(PowerDialerLead.created_at <= end)

    # Phone-hash search: when q has at least 7 digits, normalize to 10 digits
    # (US format) and HMAC the same way meta_leads_webhook_tasks does at write
    # time, then exact-match on phone_number_hash.
    if q:
        digits = ''.join(c for c in q if c.isdigit())
        if len(digits) >= 7:
            from app.core.pii_encryption import compute_pii_hash
            # Match write-side normalization: strip US country code, take last 10
            normalized = digits
            if len(normalized) == 11 and normalized.startswith('1'):
                normalized = normalized[1:]
            normalized = normalized[-10:] if len(normalized) >= 10 else normalized
            phone_hash = compute_pii_hash(normalized, "phone")
            if phone_hash:
                base = base.filter(PowerDialerLead.phone_number_hash == phone_hash)

    status = (status or "all").lower()
    valid_statuses = {"all", "success", "failed", "queued", "skipped", "unknown"}
    if status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of {sorted(valid_statuses)}",
        )

    filtered = base
    if status == "unknown":
        filtered = filtered.filter(PowerDialerLead.ctm_forward_status.is_(None))
    elif status != "all":
        filtered = filtered.filter(PowerDialerLead.ctm_forward_status == status)

    total = filtered.count()
    items = (
        filtered.order_by(PowerDialerLead.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    # Page-wide totals (unfiltered by status, so the UI can show "X of Y" tabs).
    from sqlalchemy import func as sa_func, case
    page_counts_q = base.with_entities(
        PowerDialerLead.ctm_forward_status,
        sa_func.count(PowerDialerLead.id),
    ).group_by(PowerDialerLead.ctm_forward_status).all()
    page_stats: Dict[str, int] = {"success": 0, "failed": 0, "queued": 0, "skipped": 0, "unknown": 0}
    for raw_status, count in page_counts_q:
        page_stats[_bucket_status(raw_status)] = page_stats.get(_bucket_status(raw_status), 0) + int(count)

    return FormLeadsPage(
        items=[_serialize_lead(l) for l in items],
        total=total,
        limit=limit,
        offset=offset,
        page_stats=page_stats,
    )


@router.get("/{form_id}/sync-stats", response_model=FormSyncStats)
async def get_form_sync_stats(
    form_id: str,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """Aggregate CTM forwarding stats for a single form."""
    form = _ensure_form_or_404(db, form_id)
    from sqlalchemy import func as sa_func

    base = db.query(PowerDialerLead).filter(
        PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
        PowerDialerLead.form_id == form_id,
    )

    counts_q = (
        base.with_entities(PowerDialerLead.ctm_forward_status, sa_func.count(PowerDialerLead.id))
        .group_by(PowerDialerLead.ctm_forward_status)
        .all()
    )
    stats: Dict[str, int] = {"success": 0, "failed": 0, "queued": 0, "skipped": 0, "unknown": 0}
    for raw_status, count in counts_q:
        stats[_bucket_status(raw_status)] += int(count)

    now = datetime.utcnow()
    cutoff_24h = now - timedelta(hours=24)
    cutoff_7d = now - timedelta(days=7)

    def _window_counts(cutoff: datetime) -> Dict[str, int]:
        rows = (
            base.with_entities(PowerDialerLead.ctm_forward_status, sa_func.count(PowerDialerLead.id))
            .filter(PowerDialerLead.ctm_last_attempt_at >= cutoff)
            .group_by(PowerDialerLead.ctm_forward_status)
            .all()
        )
        out = {"success": 0, "failed": 0}
        for raw_status, count in rows:
            if raw_status == 'success':
                out["success"] += int(count)
            elif raw_status == 'failed':
                out["failed"] += int(count)
        return out

    oldest_unsynced = (
        base.filter(
            (PowerDialerLead.ctm_forward_status.is_(None))
            | (PowerDialerLead.ctm_forward_status == 'failed')
        )
        .order_by(PowerDialerLead.created_at.asc())
        .first()
    )
    newest_failure = (
        base.filter(PowerDialerLead.ctm_forward_status == 'failed')
        .order_by(PowerDialerLead.ctm_last_attempt_at.desc().nullslast())
        .first()
    )

    total = sum(stats.values())
    return FormSyncStats(
        form_id=form_id,
        forwarding_enabled=bool(form.forwarding_enabled),
        ctm_receiver_url_set=bool(form.ctm_receiver_url),
        total_leads=total,
        success_count=stats["success"],
        failed_count=stats["failed"],
        queued_count=stats["queued"],
        unknown_count=stats["unknown"],
        last_24h=_window_counts(cutoff_24h),
        last_7d=_window_counts(cutoff_7d),
        oldest_unsynced_at=oldest_unsynced.created_at if oldest_unsynced else None,
        newest_failure_at=newest_failure.ctm_last_attempt_at if newest_failure else None,
        latest_error=form.last_forward_error,
    )


@router.post("/{form_id}/manual-sync", response_model=ManualSyncResponse)
async def manual_sync_form(
    form_id: str,
    payload: ManualSyncRequest,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Manually re-fire CTM forwarding for leads received in [start, end].
    Defaults to only_failed=True so already-synced leads are skipped.
    """
    form = _ensure_form_or_404(db, form_id)

    if payload.end <= payload.start:
        raise HTTPException(status_code=400, detail="end must be after start")
    span = payload.end - payload.start
    if span > timedelta(days=BULK_RESYNC_MAX_DAYS):
        raise HTTPException(
            status_code=400,
            detail=f"Date range exceeds {BULK_RESYNC_MAX_DAYS} days. Narrow the window.",
        )

    if not form.ctm_receiver_url:
        raise HTTPException(status_code=400, detail="No ctm_receiver_url configured for this form")

    if not form.forwarding_enabled and not payload.override_disabled:
        raise HTTPException(
            status_code=409,
            detail=(
                "Forwarding is disabled for this form. Toggle it on, or set "
                "override_disabled=true to send anyway."
            ),
        )

    # Build the same predicate set the bulk task will dispatch on, so the
    # pre-count, the synchronous mark, and the task itself all see the same
    # leads. Without `force`, success leads will be skipped — exclude them
    # from the count too so the operator sees a truthful estimate.
    predicates = [
        PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
        PowerDialerLead.form_id == form_id,
        PowerDialerLead.created_at >= payload.start,
        PowerDialerLead.created_at <= payload.end,
    ]
    if payload.only_failed:
        predicates.append(
            (PowerDialerLead.ctm_forward_status.is_(None))
            | (PowerDialerLead.ctm_forward_status.in_(['failed', 'queued', 'skipped']))
        )
    elif not payload.force:
        # Don't count or mark already-synced leads — the task would skip them.
        predicates.append(
            (PowerDialerLead.ctm_forward_status.is_(None))
            | (PowerDialerLead.ctm_forward_status != 'success')
        )

    estimated = db.query(PowerDialerLead).filter(*predicates).count()
    if estimated > BULK_RESYNC_MAX_LEADS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Range matches {estimated} leads which exceeds the {BULK_RESYNC_MAX_LEADS} "
                "cap. Narrow the date range or split into multiple syncs."
            ),
        )

    if not acquire_bulk_resync_lock(form_id):
        raise HTTPException(
            status_code=409,
            detail="A manual sync is already in flight for this form. Wait for it to finish.",
        )

    try:
        # Synchronous "queued" mark so the UI flips immediately on the next
        # poll — without this, leads stay at their old status until Celery
        # dequeues bulk_resync_form, which can be seconds to minutes.
        now = datetime.utcnow()
        db.query(PowerDialerLead).filter(*predicates).update(
            {
                PowerDialerLead.ctm_forward_status: 'queued',
                PowerDialerLead.ctm_last_attempt_at: now,
            },
            synchronize_session=False,
        )
        db.commit()

        async_result = bulk_resync_form.delay(
            form_id=form_id,
            organization_id=CLEARPATH_ORG_ID,
            start_iso=payload.start.isoformat(),
            end_iso=payload.end.isoformat(),
            only_failed=payload.only_failed,
            force=payload.force,
            override_disabled=payload.override_disabled,
            requested_by_user_id=current_user.id,
        )
    except Exception:
        release_bulk_resync_lock(form_id)
        raise

    logger.info(
        f"[meta-forms] user={current_user.id} manual-sync form={form_id} "
        f"range=[{payload.start}, {payload.end}] only_failed={payload.only_failed} "
        f"force={payload.force} override_disabled={payload.override_disabled} "
        f"estimated={estimated}"
    )
    return ManualSyncResponse(
        queued=True,
        task_id=getattr(async_result, "id", None),
        estimated_leads=estimated,
        message=f"Queued {estimated} lead(s) for re-forwarding",
    )


@router.get("/monitoring/overview", response_model=MonitoringOverview)
async def get_monitoring_overview(
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """System-wide CTM forwarding health snapshot, one card per form."""
    from sqlalchemy import func as sa_func

    forms = (
        db.query(MetaLeadForm)
        .filter(MetaLeadForm.organization_id == CLEARPATH_ORG_ID)
        .all()
    )

    page_names: Dict[str, str] = {}
    if forms:
        page_ids = [f.page_id for f in forms if f.page_id]
        if page_ids:
            pages = (
                db.query(OrganizationMetaPage)
                .filter(
                    OrganizationMetaPage.organization_id == CLEARPATH_ORG_ID,
                    OrganizationMetaPage.page_id.in_(set(page_ids)),
                )
                .all()
            )
            page_names = {p.page_id: (p.page_name or "") for p in pages}

    cutoff_24h = datetime.utcnow() - timedelta(hours=24)

    # Single query: per-form 24h counts grouped by status. Cheaper than N+1.
    rows_24h = (
        db.query(
            PowerDialerLead.form_id,
            PowerDialerLead.ctm_forward_status,
            sa_func.count(PowerDialerLead.id),
        )
        .filter(
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            PowerDialerLead.ctm_last_attempt_at >= cutoff_24h,
        )
        .group_by(PowerDialerLead.form_id, PowerDialerLead.ctm_forward_status)
        .all()
    )
    counts_24h: Dict[str, Dict[str, int]] = {}
    for fid, raw_status, count in rows_24h:
        if not fid:
            continue
        bucket = counts_24h.setdefault(fid, {"success": 0, "failed": 0, "queued": 0})
        s = _bucket_status(raw_status)
        if s in bucket:
            bucket[s] += int(count)

    # Per-form pending count (queued, all-time — pending shouldn't accumulate)
    pending_rows = (
        db.query(PowerDialerLead.form_id, sa_func.count(PowerDialerLead.id))
        .filter(
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            PowerDialerLead.ctm_forward_status == 'queued',
        )
        .group_by(PowerDialerLead.form_id)
        .all()
    )
    queued_by_form: Dict[str, int] = {fid: int(c) for fid, c in pending_rows if fid}

    out_forms: List[FormHealth] = []
    totals = {"success_24h": 0, "failed_24h": 0, "forms_failing": 0}
    for f in forms:
        bucket = counts_24h.get(f.form_id, {"success": 0, "failed": 0, "queued": 0})
        success_24h = bucket["success"]
        failed_24h = bucket["failed"]
        queued = queued_by_form.get(f.form_id, 0)

        if not f.forwarding_enabled or not f.ctm_receiver_url:
            health = "inactive"
        elif success_24h == 0 and failed_24h == 0:
            health = "inactive"
        elif failed_24h > 0 and success_24h == 0:
            health = "failing"
        elif failed_24h > 0:
            health = "degraded"
        else:
            health = "healthy"

        if health == "failing":
            totals["forms_failing"] += 1
        totals["success_24h"] += success_24h
        totals["failed_24h"] += failed_24h

        out_forms.append(
            FormHealth(
                form_id=f.form_id,
                form_name=f.form_name,
                page_id=f.page_id,
                page_name=page_names.get(f.page_id or "", None),
                forwarding_enabled=bool(f.forwarding_enabled),
                ctm_receiver_url_set=bool(f.ctm_receiver_url),
                success_24h=success_24h,
                failed_24h=failed_24h,
                queued=queued,
                last_forwarded_at=f.last_forwarded_at,
                latest_error=f.last_forward_error,
                health=health,
            )
        )

    # Sort: failing first (most urgent), then degraded, then by last activity desc.
    health_order = {"failing": 0, "degraded": 1, "healthy": 2, "inactive": 3}
    out_forms.sort(key=lambda f: (health_order.get(f.health, 4), -(f.success_24h + f.failed_24h)))

    return MonitoringOverview(forms=out_forms, totals=totals)


@router.post("/leads/{lead_id}/resync")
async def resync_single_lead(
    lead_id: int,
    payload: SingleResyncRequest,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """One-shot retry for a single lead. Used by the per-row 'Retry' button."""
    lead = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.id == lead_id,
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if not lead.form_id:
        raise HTTPException(status_code=400, detail="Lead has no form_id")

    # Mark queued so the UI sees instant feedback before Celery picks it up.
    lead.ctm_forward_status = 'queued'
    lead.ctm_last_attempt_at = datetime.utcnow()
    db.commit()

    async_result = forward_lead_to_ctm.apply_async(
        kwargs={"lead_id": lead.id, "force": bool(payload.force)},
    )
    logger.info(
        f"[meta-forms] user={current_user.id} single-resync lead={lead_id} "
        f"force={payload.force}"
    )
    return {"task_id": getattr(async_result, "id", None), "status": "queued"}


@router.post("/leads/bulk-resync", response_model=BulkResyncResponse)
async def bulk_resync_leads(
    payload: BulkResyncRequest,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Retry forwarding for an explicit list of lead ids (selected via checkboxes
    in the UI). Skips already-synced unless `force=True`. Capped at 200 leads
    per call so the UI selection model stays bounded; for larger replays use
    the per-form `/manual-sync` endpoint with a date range.
    """
    leads = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
            PowerDialerLead.id.in_(payload.lead_ids),
        )
        .all()
    )
    found_ids = {l.id for l in leads}
    missing = len(set(payload.lead_ids)) - len(found_ids)

    queued = 0
    skipped = 0
    task_ids: List[str] = []
    now = datetime.utcnow()

    for i, lead in enumerate(leads):
        if not lead.form_id:
            skipped += 1
            continue
        if not payload.force and lead.ctm_forward_status == 'success':
            skipped += 1
            continue
        lead.ctm_forward_status = 'queued'
        lead.ctm_last_attempt_at = now
        async_result = forward_lead_to_ctm.apply_async(
            kwargs={"lead_id": lead.id, "force": bool(payload.force)},
            countdown=i * 0.05,  # 50ms stagger — float; int() would burst 20 at once
        )
        tid = getattr(async_result, "id", None)
        if tid:
            task_ids.append(tid)
        queued += 1

    db.commit()

    logger.info(
        f"[meta-forms] user={current_user.id} bulk-resync leads={len(payload.lead_ids)} "
        f"queued={queued} skipped_already_synced={skipped} missing={missing} "
        f"force={payload.force}"
    )
    return BulkResyncResponse(
        queued=queued,
        skipped_already_synced=skipped,
        missing=missing,
        task_ids=task_ids,
    )


def _mask_url(url: Optional[str]) -> Optional[str]:
    """Show only the tail of a CTM receiver URL — the API key in the query
    string is sensitive even for admins, no need to render the full thing."""
    if not url:
        return url
    return f"…{url[-32:]}" if len(url) > 32 else url


@router.get("/leads/{lead_id}/detail", response_model=LeadDetailResponse)
async def get_lead_detail(
    lead_id: int,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Full lead detail + the exact form-encoded body that would be POSTed to CTM
    on a forward. Powers the inspect-and-debug drawer in the UI. Read-only —
    does NOT actually send anything.
    """
    lead = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.id == lead_id,
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
        )
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    form: Optional[MetaLeadForm] = None
    if lead.form_id:
        form = (
            db.query(MetaLeadForm)
            .filter(
                MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
                MetaLeadForm.form_id == lead.form_id,
            )
            .first()
        )

    payload_pairs = build_ctm_formreactor_payload(lead)
    payload_body = urlencode(payload_pairs)
    # Surface email even when buried in the form_responses dict — the payload
    # builder pops it before we serialize, so we look it up separately for display.
    responses = dict(lead.form_responses or {})
    email_value = None
    for key in ("email", "email_address", "work_email", "e_mail"):
        if responses.get(key):
            email_value = str(responses.get(key))
            break

    return LeadDetailResponse(
        lead_id=lead.id,
        form_id=lead.form_id,
        form_name=lead.form_name or (form.form_name if form else None),
        page_id=lead.form_id and form and form.page_id or None,
        name=lead.full_name or lead.contact_name,
        phone=lead.phone_number,
        email=email_value,
        state=lead.state,
        facility_name=lead.facility_name,
        campaign_id=lead.campaign_id,
        campaign_name=lead.campaign_name,
        ad_id=lead.ad_id,
        ad_name=lead.ad_name,
        created_at=lead.created_at,
        form_responses=responses,
        ctm_forward_status=lead.ctm_forward_status,
        ctm_forwarded_at=lead.ctm_forwarded_at,
        ctm_last_attempt_at=lead.ctm_last_attempt_at,
        ctm_attempt_count=lead.ctm_attempt_count or 0,
        ctm_last_error=lead.ctm_last_error,
        ctm_last_status_code=lead.ctm_last_status_code,
        ctm_receiver_url=_mask_url(form.ctm_receiver_url if form else None),
        forwarding_enabled=bool(form.forwarding_enabled) if form else False,
        payload_pairs=[[k, v] for k, v in payload_pairs],
        payload_body=payload_body,
    )
