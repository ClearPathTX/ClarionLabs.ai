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

import httpx
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_clearpath_admin
from app.db.session import SessionLocal, get_db
from app.models.sqlalchemy_models import (
    MetaLeadForm,
    OrganizationMetaPage,
    PowerDialerLead,
    User,
)
from app.services.org_resolver import CLEARPATH_ORG_ID
from app.workers.ctm_forward_tasks import build_ctm_formreactor_payload
from app.workers.meta_forms_discovery_tasks import (
    META_GRAPH_API_URL,
    discover_meta_lead_forms,
)


def _system_meta_token() -> Optional[str]:
    token = os.getenv("META_ACCESS_TOKEN", "")
    return token or None


router = APIRouter(prefix="/meta-forms", tags=["Meta Forms Settings"])


_CTM_URL_PATTERN = re.compile(
    r"^https://api\.calltrackingmetrics\.com/api/v1/formreactor/[A-Za-z0-9_-]+(?:\.json)?/?$"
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
    forwarding_enabled: bool
    first_seen_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None
    last_forwarded_at: Optional[datetime] = None
    last_forward_error: Optional[str] = None
    last_forward_status_code: Optional[int] = None
    forward_error_count: int = 0
    linked_ads: List[LinkedAd] = Field(default_factory=list)


class MetaFormUpdate(BaseModel):
    ctm_receiver_url: Optional[str] = Field(
        default=None,
        description="CTM FormReactor URL. Pass empty string to clear.",
    )
    forwarding_enabled: Optional[bool] = None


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

    if payload.ctm_receiver_url is not None:
        url = (payload.ctm_receiver_url or "").strip()
        if url == "":
            form.ctm_receiver_url = None
            form.forwarding_enabled = False
        else:
            form.ctm_receiver_url = _validate_ctm_url(url)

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
    """Live Meta Graph lookup of ads currently attached to this form."""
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

    token = _page_token_for_form(db, form)
    if not token:
        raise HTTPException(
            status_code=400,
            detail="No Meta page token available for this form",
        )

    url = f"{META_GRAPH_API_URL}/{form_id}"
    params = {
        "fields": "ads{id,name,adset{id,name},campaign{id,name}}",
        "access_token": token,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Meta API error: {e}")

    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Meta API {response.status_code}: {response.text[:300]}",
        )

    data = response.json()
    ads_raw = (data.get("ads") or {}).get("data") or []

    ads: List[Dict[str, Any]] = []
    for ad in ads_raw:
        adset = ad.get("adset") or {}
        campaign = ad.get("campaign") or {}
        ads.append(
            {
                "ad_id": ad.get("id"),
                "ad_name": ad.get("name"),
                "adset_id": adset.get("id"),
                "adset_name": adset.get("name"),
                "campaign_id": campaign.get("id"),
                "campaign_name": campaign.get("name"),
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

    payload = build_ctm_formreactor_payload(recent_lead)

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                form.ctm_receiver_url,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
    except httpx.HTTPError as e:
        return TestResponse(
            ok=False,
            status_code=None,
            request_payload=payload,
            response_body=None,
            error=str(e),
        )

    ok = 200 <= response.status_code < 300
    return TestResponse(
        ok=ok,
        status_code=response.status_code,
        request_payload=payload,
        response_body=response.text[:2000],
        error=None if ok else f"HTTP {response.status_code}",
    )
