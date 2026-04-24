"""
Meta lead-forms settings API (ClearPath admin only).

Drives the internal settings page where admins attach a CallTrackingMetrics
FormReactor URL to each Meta lead form — replacing the legacy Zapier
email-to-CTM automation. Every endpoint is gated by get_current_clearpath_admin.
"""
import os
import re
from datetime import datetime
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
from app.workers.ctm_forward_tasks import build_ctm_formreactor_payload, _ctm_response_ok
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
