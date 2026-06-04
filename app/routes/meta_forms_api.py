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
from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.encryption import encrypt_token
from app.core.security import get_current_clearpath_admin
from app.db.session import SessionLocal, get_db
from app.models.sqlalchemy_models import (
    CtmFormReactor,
    MetaLeadForm,
    OrganizationCtmAccount,
    OrganizationMetaPage,
    PowerDialerLead,
    User,
)
from app.services.ctm_service import (
    CtmCredentials,
    discover_ctm_accounts,
    list_ctm_tracking_sources,
    resolve_ctm_credentials,
    search_calls_by_phone,
    validate_and_list_reactors,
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
from app.workers.ctm_form_reactors_sync_tasks import (
    _normalize_reactor,
    _upsert_reactor,
    sync_ctm_form_reactors,
)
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
    # Tracking Source link (CTM's separate "source" object). Required for
    # accurate "is this lead in CTM" matching — see backfill endpoint.
    ctm_tracking_source_id: Optional[str] = None
    ctm_tracking_source_sid: Optional[str] = None
    tracking_source_linked_at: Optional[datetime] = None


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


# ----- CTM account schemas (multi-account support) ---------------------------


class OrgCtmAccountOut(BaseModel):
    id: str  # integer PK serialized as string for a stable API contract
    ctm_account_id: str
    name: Optional[str] = None  # maps to the table's account_name
    is_default: bool
    is_active: bool
    has_custom_credentials: bool  # never expose the keys themselves
    selected_ctm_reactor_ids: Optional[List[str]] = None
    last_sync_at: Optional[datetime] = None
    reactor_count: int = 0


class CtmAccountReactor(BaseModel):
    """A reactor returned by the validate step (not yet persisted)."""
    ctm_reactor_id: str
    name: Optional[str] = None
    tracking_source: Optional[str] = None
    receiver_url: Optional[str] = None


class CtmAccountValidateRequest(BaseModel):
    access_key: str
    secret_key: str


class DiscoveredCtmAccount(BaseModel):
    ctm_account_id: str
    name: Optional[str] = None


class CtmAccountValidateResponse(BaseModel):
    valid: bool
    # The account id(s) the keys can access, derived from CTM. Usually one.
    ctm_account_id: Optional[str] = None
    accounts: List[DiscoveredCtmAccount] = Field(default_factory=list)
    reactors: List[CtmAccountReactor] = Field(default_factory=list)


class CtmAccountCreateRequest(BaseModel):
    name: Optional[str] = None
    access_key: str
    secret_key: str
    # Optional: only needed to disambiguate when the keys access >1 account.
    ctm_account_id: Optional[str] = None
    selected_ctm_reactor_ids: List[str] = Field(default_factory=list)


class CtmAccountReactorsUpdate(BaseModel):
    selected_ctm_reactor_ids: List[str]


class CtmAccountDeleteResponse(BaseModel):
    deleted: bool
    affected_forms: int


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


def _get_default_ctm_account(db: Session) -> Optional[OrganizationCtmAccount]:
    return (
        db.query(OrganizationCtmAccount)
        .filter(
            OrganizationCtmAccount.organization_id == CLEARPATH_ORG_ID,
            OrganizationCtmAccount.is_default.is_(True),
        )
        .first()
    )


def _coerce_account_id(ctm_account_id: Optional[str]) -> Optional[int]:
    """The account PK is an integer; the API passes it as a string. Coerce, or
    404 on a non-numeric value."""
    if ctm_account_id is None or ctm_account_id == "":
        return None
    try:
        return int(ctm_account_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="CTM account not found")


def _resolve_account_filter(
    db: Session, ctm_account_id: Optional[str]
) -> Optional[OrganizationCtmAccount]:
    """
    Resolve the CTM account a list endpoint should scope to.

    Given an explicit id, return that account (404 if not found). Otherwise
    return the org's default account. Returns None only if no default row exists
    yet (pre-migration / fresh env) — callers treat None as "default account,
    unscoped" to preserve legacy behavior.
    """
    int_id = _coerce_account_id(ctm_account_id)
    if int_id is not None:
        row = (
            db.query(OrganizationCtmAccount)
            .filter(
                OrganizationCtmAccount.organization_id == CLEARPATH_ORG_ID,
                OrganizationCtmAccount.id == int_id,
            )
            .first()
        )
        if not row:
            raise HTTPException(status_code=404, detail="CTM account not found")
        return row
    return _get_default_ctm_account(db)


def _account_reactor_count(db: Session, account_id: int) -> int:
    from sqlalchemy import func
    return int(
        db.query(func.count(CtmFormReactor.id))
        .filter(CtmFormReactor.organization_ctm_account_id == account_id)
        .scalar()
        or 0
    )


def _serialize_account(db: Session, account: OrganizationCtmAccount) -> OrgCtmAccountOut:
    return OrgCtmAccountOut(
        id=str(account.id),
        ctm_account_id=account.ctm_account_id,
        name=account.account_name,
        is_default=bool(account.is_default),
        is_active=bool(account.is_active),
        has_custom_credentials=bool(account.encrypted_access_key),
        selected_ctm_reactor_ids=account.selected_ctm_reactor_ids,
        last_sync_at=account.last_sync_at,
        reactor_count=_account_reactor_count(db, account.id),
    )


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
    ctm_account_id: Optional[str] = Query(default=None),
    all_accounts: bool = Query(default=False, alias="all"),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    List Meta lead forms for the ClearPath org.

    Scoped to a CTM account: forms inherit their account through the linked
    reactor. The default-account view also includes unlinked forms (forms with
    no reactor yet belong to no account). When ctm_account_id is omitted, the
    default account is used.

    Pass ``all=true`` to return EVERY form for the org regardless of CTM
    account. Meta forms are org-wide — they aren't owned by a CTM account; the
    account scoping above is only a per-account *view*. The "Add forms to
    reactor" picker needs the full pool so any form can be assigned to a reactor
    on a newly-connected (non-default) account, so it passes all=true.
    """
    org_id = CLEARPATH_ORG_ID
    account = None if all_accounts else _resolve_account_filter(db, ctm_account_id)

    query = db.query(MetaLeadForm).filter(MetaLeadForm.organization_id == org_id)
    if account is not None:
        # reactor ids belonging to this account. Querying a single column
        # yields 1-tuples of the id VALUE — unpack the value directly (do NOT
        # treat it as an ORM object with a .id attribute).
        account_reactor_ids = [
            rid
            for (rid,) in db.query(CtmFormReactor.id)
            .filter(CtmFormReactor.organization_ctm_account_id == account.id)
            .all()
        ]
        if account.is_default:
            # default view: forms linked to a default-account reactor OR unlinked
            cond = MetaLeadForm.ctm_form_reactor_id.is_(None)
            if account_reactor_ids:
                cond = cond | MetaLeadForm.ctm_form_reactor_id.in_(account_reactor_ids)
            query = query.filter(cond)
        else:
            if not account_reactor_ids:
                return []
            query = query.filter(MetaLeadForm.ctm_form_reactor_id.in_(account_reactor_ids))

    forms = query.order_by(MetaLeadForm.last_seen_at.desc()).all()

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
        ctm_tracking_source_id=reactor.ctm_tracking_source_id,
        ctm_tracking_source_sid=reactor.ctm_tracking_source_sid,
        tracking_source_linked_at=reactor.tracking_source_linked_at,
    )


@router.get("/ctm-reactors", response_model=List[CtmReactorOut])
async def list_ctm_reactors(
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """List cached CTM FormReactors for one CTM account (default if omitted)."""
    account = _resolve_account_filter(db, ctm_account_id)
    reactor_q = db.query(CtmFormReactor).filter(
        CtmFormReactor.organization_id == CLEARPATH_ORG_ID
    )
    if account is not None:
        reactor_q = reactor_q.filter(
            CtmFormReactor.organization_ctm_account_id == account.id
        )
    reactors = reactor_q.order_by(
        CtmFormReactor.is_active.desc(), CtmFormReactor.name
    ).all()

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
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
):
    """
    Enqueue a CTM FormReactor sync. With ctm_account_id, syncs just that
    account; otherwise syncs every active CTM account for the org.
    """
    async_result = sync_ctm_form_reactors.delay(
        organization_id=CLEARPATH_ORG_ID,
        ctm_account_id=ctm_account_id,
    )
    return RefreshResponse(queued=True, task_id=getattr(async_result, "id", None))


# =============================================================================
# CTM account connections (multi-account support)
# =============================================================================


def _transient_credentials(ctm_account_id: str, access_key: str, secret_key: str) -> CtmCredentials:
    """Build CtmCredentials from raw keys (connect/validate flow, not persisted)."""
    import base64 as _b64

    token = _b64.b64encode(f"{access_key}:{secret_key}".encode()).decode()
    return CtmCredentials(account_id=ctm_account_id, auth_token=token)


@router.get("/ctm-accounts", response_model=List[OrgCtmAccountOut])
async def list_ctm_accounts(
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """List connected CTM accounts for the org (default pinned first)."""
    accounts = (
        db.query(OrganizationCtmAccount)
        .filter(OrganizationCtmAccount.organization_id == CLEARPATH_ORG_ID)
        .order_by(OrganizationCtmAccount.is_default.desc(), OrganizationCtmAccount.account_name)
        .all()
    )
    return [_serialize_account(db, a) for a in accounts]


@router.post("/ctm-accounts/validate", response_model=CtmAccountValidateResponse)
async def validate_ctm_account(
    payload: CtmAccountValidateRequest,
    current_user: User = Depends(get_current_clearpath_admin),
):
    """
    Validate CTM keys and return the account's form reactors so the user can
    pick which to sync. The account id is DERIVED from the keys (via CTM's
    /accounts.json) — the user never types it. Persists nothing. 400 if the
    keys are invalid.

    If the keys can access more than one CTM account, returns the list under
    `accounts` with no reactors so the caller can disambiguate.
    """
    ok, accounts = await discover_ctm_accounts(payload.access_key, payload.secret_key)
    if not ok or not accounts:
        raise HTTPException(
            status_code=400,
            detail="Could not connect to CTM with those keys. Check the access key and secret key.",
        )

    discovered = [
        DiscoveredCtmAccount(ctm_account_id=a["id"], name=a.get("name")) for a in accounts
    ]

    # If the keys span multiple accounts, let the caller pick one first.
    if len(accounts) > 1:
        return CtmAccountValidateResponse(valid=True, accounts=discovered, reactors=[])

    account_id = accounts[0]["id"]
    creds = _transient_credentials(account_id, payload.access_key, payload.secret_key)
    valid, raw_reactors = await validate_and_list_reactors(creds)
    if not valid:
        raise HTTPException(
            status_code=400,
            detail="Keys validated but the account's form reactors could not be loaded.",
        )

    reactors: List[CtmAccountReactor] = []
    for raw in raw_reactors:
        normalized = _normalize_reactor(raw)
        if not normalized:
            continue
        reactors.append(
            CtmAccountReactor(
                ctm_reactor_id=normalized["ctm_reactor_id"],
                name=normalized.get("name"),
                tracking_source=normalized.get("tracking_source"),
                receiver_url=normalized.get("receiver_url"),
            )
        )
    return CtmAccountValidateResponse(
        valid=True,
        ctm_account_id=account_id,
        accounts=discovered,
        reactors=reactors,
    )


@router.post("/ctm-accounts", response_model=OrgCtmAccountOut)
async def create_ctm_account(
    payload: CtmAccountCreateRequest,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Connect a new CTM account: derive the account id from the keys (or use the
    one the caller chose when the keys span multiple accounts), re-validate,
    store the keys encrypted, persist the selected reactor subset, and create
    rows for the selected reactors under the new account.
    """
    # Derive the account id from the keys. The user doesn't type it.
    ok, accounts = await discover_ctm_accounts(payload.access_key, payload.secret_key)
    if not ok or not accounts:
        raise HTTPException(status_code=400, detail="Invalid CTM credentials")

    account_ids = {a["id"] for a in accounts}
    if payload.ctm_account_id:
        # Caller disambiguated a multi-account key set.
        if payload.ctm_account_id not in account_ids:
            raise HTTPException(status_code=400, detail="Those keys cannot access that CTM account")
        ctm_account_id = payload.ctm_account_id
    elif len(accounts) == 1:
        ctm_account_id = accounts[0]["id"]
    else:
        raise HTTPException(
            status_code=400,
            detail="These keys access multiple CTM accounts — specify which one to connect.",
        )

    discovered_name = next((a.get("name") for a in accounts if a["id"] == ctm_account_id), None)

    # Reject duplicate account id for the org.
    existing = (
        db.query(OrganizationCtmAccount)
        .filter(
            OrganizationCtmAccount.organization_id == CLEARPATH_ORG_ID,
            OrganizationCtmAccount.ctm_account_id == ctm_account_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="That CTM account is already connected")

    creds = _transient_credentials(
        ctm_account_id, payload.access_key, payload.secret_key
    )
    valid, raw_reactors = await validate_and_list_reactors(creds)
    if not valid:
        raise HTTPException(status_code=400, detail="Invalid CTM credentials")

    now = datetime.utcnow()
    account = OrganizationCtmAccount(
        organization_id=CLEARPATH_ORG_ID,
        ctm_account_id=ctm_account_id,
        account_name=payload.name or discovered_name or f"CTM {ctm_account_id}",
        encrypted_access_key=encrypt_token(payload.access_key),
        encrypted_secret_key=encrypt_token(payload.secret_key),
        selected_ctm_reactor_ids=list(payload.selected_ctm_reactor_ids),
        is_default=False,
        # sync_enabled=False so CPTS's CTM dispatchers do NOT pull call data for
        # this account — it exists here only for Meta→CTM lead forwarding.
        # status='active' keeps it active for OUR feature (see is_active).
        sync_enabled=False,
        status="active",
    )
    db.add(account)
    db.flush()  # assign account.id for the reactor rows

    # Create rows for the selected reactors using the freshly fetched data.
    selected = set(payload.selected_ctm_reactor_ids)
    for raw in raw_reactors:
        normalized = _normalize_reactor(raw)
        if not normalized or normalized["ctm_reactor_id"] not in selected:
            continue
        _upsert_reactor(
            db, CLEARPATH_ORG_ID, account.id, normalized, create_if_missing=True
        )

    account.last_sync_at = now
    db.commit()
    db.refresh(account)

    logger.info(
        f"[meta-forms] user={current_user.id} connected ctm_account={account.id} "
        f"ctm_account_id={account.ctm_account_id} reactors={len(selected)}"
    )
    return _serialize_account(db, account)


@router.patch("/ctm-accounts/{account_id}/reactors", response_model=OrgCtmAccountOut)
async def update_ctm_account_reactors(
    account_id: str,
    payload: CtmAccountReactorsUpdate,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Change which reactors are synced for a connected account. Re-fetches live
    reactors so newly-selected ones get a row; deselected reactors are
    deactivated (rows kept so linked forms don't lose their FK).
    """
    account = (
        db.query(OrganizationCtmAccount)
        .filter(
            OrganizationCtmAccount.organization_id == CLEARPATH_ORG_ID,
            OrganizationCtmAccount.id == _coerce_account_id(account_id),
        )
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="CTM account not found")
    if account.is_default:
        raise HTTPException(
            status_code=400,
            detail="The default account syncs all reactors and cannot have a selection.",
        )

    selected = set(payload.selected_ctm_reactor_ids)
    creds = resolve_ctm_credentials(account)
    if not creds:
        raise HTTPException(status_code=400, detail="Account credentials are unavailable")

    valid, raw_reactors = await validate_and_list_reactors(creds)
    if not valid:
        raise HTTPException(status_code=400, detail="Could not reach CTM for this account")

    # Create/refresh rows for newly selected reactors.
    for raw in raw_reactors:
        normalized = _normalize_reactor(raw)
        if not normalized or normalized["ctm_reactor_id"] not in selected:
            continue
        _upsert_reactor(
            db, CLEARPATH_ORG_ID, account.id, normalized, create_if_missing=True
        )

    # Deactivate rows for reactors no longer selected.
    now = datetime.utcnow()
    existing_rows = (
        db.query(CtmFormReactor)
        .filter(CtmFormReactor.organization_ctm_account_id == account.id)
        .all()
    )
    for row in existing_rows:
        active = row.ctm_reactor_id in selected
        if row.is_active != active:
            row.is_active = active
            row.updated_at = now

    account.selected_ctm_reactor_ids = list(selected)
    account.last_sync_at = now
    db.commit()
    db.refresh(account)
    return _serialize_account(db, account)


@router.delete("/ctm-accounts/{account_id}", response_model=CtmAccountDeleteResponse)
async def delete_ctm_account(
    account_id: str,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Disconnect a CTM account. Refuses the default account. The account's reactor
    rows CASCADE-delete; Meta forms linked to those reactors have their
    ctm_form_reactor_id set to NULL (existing FK ondelete) and forwarding
    disabled so they don't keep posting to a stale URL.
    """
    account = (
        db.query(OrganizationCtmAccount)
        .filter(
            OrganizationCtmAccount.organization_id == CLEARPATH_ORG_ID,
            OrganizationCtmAccount.id == _coerce_account_id(account_id),
        )
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="CTM account not found")
    if account.is_default:
        raise HTTPException(status_code=400, detail="The default CTM account cannot be disconnected")

    # Forms linked to this account's reactors — disable forwarding before the
    # FK gets nulled, so a stale receiver_url doesn't keep being used.
    # Single-column query yields 1-tuples of the id value.
    reactor_ids = [
        rid
        for (rid,) in db.query(CtmFormReactor.id)
        .filter(CtmFormReactor.organization_ctm_account_id == account.id)
        .all()
    ]
    affected = 0
    if reactor_ids:
        linked_forms = (
            db.query(MetaLeadForm)
            .filter(
                MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
                MetaLeadForm.ctm_form_reactor_id.in_(reactor_ids),
            )
            .all()
        )
        now = datetime.utcnow()
        for form in linked_forms:
            form.ctm_form_reactor_id = None
            form.ctm_receiver_url = None
            form.forwarding_enabled = False
            form.updated_at = now
            affected += 1

    db.delete(account)  # CASCADE removes its ctm_form_reactors rows
    db.commit()

    logger.info(
        f"[meta-forms] user={current_user.id} disconnected ctm_account={account_id} "
        f"affected_forms={affected}"
    )
    return CtmAccountDeleteResponse(deleted=True, affected_forms=affected)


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
    ctm_form_reactor_id: Optional[str] = None
    success_24h: int
    failed_24h: int
    skipped_24h: int = 0
    queued: int
    last_forwarded_at: Optional[datetime] = None
    latest_error: Optional[str] = None
    health: str  # healthy|degraded|failing|idle|inactive


class ReactorHealth(BaseModel):
    # `id=None` is the synthetic "Unlinked" bucket for forms with no reactor.
    id: Optional[str] = None
    ctm_reactor_id: Optional[str] = None
    name: str
    tracking_source: Optional[str] = None
    receiver_url: Optional[str] = None
    forms: List[FormHealth]
    success_24h: int
    failed_24h: int
    skipped_24h: int
    queued: int
    health: str  # rolled up worst-of across forms
    is_unlinked: bool = False  # true for the synthetic bucket


class MonitoringOverview(BaseModel):
    reactors: List[ReactorHealth]
    forms: List[FormHealth]  # kept for back-compat; flat list across all reactors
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
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    CTM forwarding health snapshot grouped by FormReactor, scoped to one CTM
    account (default if omitted). Reactors are filtered to the account; forms
    are those linked to those reactors, plus unlinked forms in the default view.
    """
    from sqlalchemy import func as sa_func

    account = _resolve_account_filter(db, ctm_account_id)

    reactor_q = db.query(CtmFormReactor).filter(
        CtmFormReactor.organization_id == CLEARPATH_ORG_ID
    )
    if account is not None:
        reactor_q = reactor_q.filter(
            CtmFormReactor.organization_ctm_account_id == account.id
        )
    reactors = reactor_q.all()
    reactor_by_id: Dict[str, CtmFormReactor] = {r.id: r for r in reactors}

    forms_q = db.query(MetaLeadForm).filter(
        MetaLeadForm.organization_id == CLEARPATH_ORG_ID
    )
    if account is not None:
        account_reactor_ids = list(reactor_by_id.keys())
        if account.is_default:
            cond = MetaLeadForm.ctm_form_reactor_id.is_(None)
            if account_reactor_ids:
                cond = cond | MetaLeadForm.ctm_form_reactor_id.in_(account_reactor_ids)
            forms_q = forms_q.filter(cond)
        elif account_reactor_ids:
            forms_q = forms_q.filter(
                MetaLeadForm.ctm_form_reactor_id.in_(account_reactor_ids)
            )
        else:
            forms_q = forms_q.filter(sa_func.coalesce(MetaLeadForm.id, "") == "__none__")
    forms = forms_q.all()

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

    # Per-form 24h counts grouped by status. Counts include 'skipped' so we can
    # surface the Golden-Road-style failure mode (forwarding ON, all leads
    # skipped because URL was only just wired up).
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
        bucket = counts_24h.setdefault(
            fid, {"success": 0, "failed": 0, "skipped": 0, "queued": 0}
        )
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

    def _classify(f: MetaLeadForm, success: int, failed: int, skipped: int) -> str:
        # "inactive": truly off — forwarding toggle off, no URL, or no reactor.
        if not f.forwarding_enabled or not f.ctm_receiver_url:
            return "inactive"
        # "failing": real attempts all blew up.
        if failed > 0 and success == 0:
            return "failing"
        # "degraded": some failures alongside successes, OR all-skipped despite
        # being enabled (silent-drop case).
        if failed > 0 or (skipped > 0 and success == 0):
            return "degraded"
        # "healthy": at least one successful forward in 24h.
        if success > 0:
            return "healthy"
        # "idle": correctly configured but no activity in the window.
        return "idle"

    health_order = {"failing": 0, "degraded": 1, "healthy": 2, "idle": 3, "inactive": 4}

    out_forms: List[FormHealth] = []
    forms_by_reactor: Dict[Optional[str], List[FormHealth]] = {}
    totals = {
        "success_24h": 0,
        "failed_24h": 0,
        "skipped_24h": 0,
        "forms_failing": 0,
        "reactors_failing": 0,
    }

    for f in forms:
        bucket = counts_24h.get(
            f.form_id, {"success": 0, "failed": 0, "skipped": 0, "queued": 0}
        )
        success_24h = bucket["success"]
        failed_24h = bucket["failed"]
        skipped_24h = bucket["skipped"]
        queued = queued_by_form.get(f.form_id, 0)
        health = _classify(f, success_24h, failed_24h, skipped_24h)

        if health == "failing":
            totals["forms_failing"] += 1
        totals["success_24h"] += success_24h
        totals["failed_24h"] += failed_24h
        totals["skipped_24h"] += skipped_24h

        form_health = FormHealth(
            form_id=f.form_id,
            form_name=f.form_name,
            page_id=f.page_id,
            page_name=page_names.get(f.page_id or "", None),
            forwarding_enabled=bool(f.forwarding_enabled),
            ctm_receiver_url_set=bool(f.ctm_receiver_url),
            ctm_form_reactor_id=f.ctm_form_reactor_id,
            success_24h=success_24h,
            failed_24h=failed_24h,
            skipped_24h=skipped_24h,
            queued=queued,
            last_forwarded_at=f.last_forwarded_at,
            latest_error=f.last_forward_error,
            health=health,
        )
        out_forms.append(form_health)
        forms_by_reactor.setdefault(f.ctm_form_reactor_id, []).append(form_health)

    out_reactors: List[ReactorHealth] = []
    for reactor in reactors:
        reactor_forms = forms_by_reactor.get(reactor.id, [])
        if not reactor_forms:
            # Skip empty reactors — nothing to report.
            continue
        success_sum = sum(rf.success_24h for rf in reactor_forms)
        failed_sum = sum(rf.failed_24h for rf in reactor_forms)
        skipped_sum = sum(rf.skipped_24h for rf in reactor_forms)
        queued_sum = sum(rf.queued for rf in reactor_forms)
        # Worst-form-wins rollup.
        worst = min(
            (health_order.get(rf.health, 99) for rf in reactor_forms),
            default=health_order["idle"],
        )
        reactor_health = next(k for k, v in health_order.items() if v == worst)
        if reactor_health == "failing":
            totals["reactors_failing"] += 1

        reactor_forms.sort(
            key=lambda rf: (health_order.get(rf.health, 99), -(rf.success_24h + rf.failed_24h))
        )
        out_reactors.append(
            ReactorHealth(
                id=reactor.id,
                ctm_reactor_id=reactor.ctm_reactor_id,
                name=reactor.name or reactor.ctm_reactor_id,
                tracking_source=reactor.tracking_source,
                receiver_url=reactor.receiver_url,
                forms=reactor_forms,
                success_24h=success_sum,
                failed_24h=failed_sum,
                skipped_24h=skipped_sum,
                queued=queued_sum,
                health=reactor_health,
                is_unlinked=False,
            )
        )

    # Synthetic "Unlinked" bucket — forms with no reactor still need visibility
    # so newly-discovered Meta forms don't disappear from the monitoring view.
    unlinked_forms = forms_by_reactor.get(None, [])
    if unlinked_forms:
        success_sum = sum(rf.success_24h for rf in unlinked_forms)
        failed_sum = sum(rf.failed_24h for rf in unlinked_forms)
        skipped_sum = sum(rf.skipped_24h for rf in unlinked_forms)
        queued_sum = sum(rf.queued for rf in unlinked_forms)
        worst = min(
            (health_order.get(rf.health, 99) for rf in unlinked_forms),
            default=health_order["inactive"],
        )
        reactor_health = next(k for k, v in health_order.items() if v == worst)
        unlinked_forms.sort(
            key=lambda rf: (health_order.get(rf.health, 99), -(rf.success_24h + rf.failed_24h))
        )
        out_reactors.append(
            ReactorHealth(
                id=None,
                ctm_reactor_id=None,
                name="Unlinked forms",
                tracking_source=None,
                receiver_url=None,
                forms=unlinked_forms,
                success_24h=success_sum,
                failed_24h=failed_sum,
                skipped_24h=skipped_sum,
                queued=queued_sum,
                health=reactor_health,
                is_unlinked=True,
            )
        )

    # Sort: real reactors by health, unlinked pinned at the bottom.
    out_reactors.sort(
        key=lambda r: (
            1 if r.is_unlinked else 0,
            health_order.get(r.health, 99),
            -(r.success_24h + r.failed_24h),
        )
    )
    out_forms.sort(
        key=lambda f: (health_order.get(f.health, 99), -(f.success_24h + f.failed_24h))
    )

    return MonitoringOverview(reactors=out_reactors, forms=out_forms, totals=totals)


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


class LeadCtmPresence(BaseModel):
    lead_id: int
    in_ctm: bool
    activity_count: int = 0
    last_activity_at: Optional[datetime] = None


class CheckCtmPresenceRequest(BaseModel):
    lead_ids: List[int] = Field(..., min_length=1, max_length=100)


class CheckCtmPresenceResponse(BaseModel):
    results: List[LeadCtmPresence]


_CTM_PRESENCE_CACHE_TTL_SEC = 300  # 5 minutes


def _ctm_presence_cache_key(phone_normalized: str, source_id: Optional[str]) -> str:
    # v2 key bumps the schema after we added source-scoped matching. Old v1
    # entries simply expire on their own TTL — no migration needed.
    sid = source_id or "NONE"
    return f"ctm:presence:v2:{phone_normalized}:{sid}"


def _activity_source_id(activity: Dict[str, Any]) -> Optional[str]:
    """Extract CTM activity's source_id (FormReactor numeric ID) as a string
    for stable comparison with CtmFormReactor.ctm_reactor_id."""
    raw = activity.get("source_id")
    if raw is None:
        return None
    try:
        return str(int(raw))
    except (TypeError, ValueError):
        return str(raw).strip() or None


def _activity_timestamp(activity: Dict[str, Any]) -> Optional[datetime]:
    """Best-effort extract of an activity's timestamp across CTM tier variants.

    CTM's calls/search returns `unix_time` (epoch seconds) which is machine
    readable; `called_at` is a localized human string like
    "2026-05-19 10:33 AM -04:00". Prefer unix_time.
    """
    unix_time = activity.get("unix_time")
    if isinstance(unix_time, (int, float)) and unix_time > 0:
        try:
            return datetime.utcfromtimestamp(int(unix_time))
        except Exception:
            pass
    indexed_at = activity.get("indexed_at")
    if isinstance(indexed_at, (int, float)) and indexed_at > 0:
        try:
            return datetime.utcfromtimestamp(int(indexed_at))
        except Exception:
            pass
    for key in ("@timestamp", "created_at", "start_time"):
        raw = activity.get(key)
        if not raw:
            continue
        if isinstance(raw, datetime):
            return raw
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except Exception:
            continue
    return None


@router.post("/leads/check-ctm-presence", response_model=CheckCtmPresenceResponse)
async def check_ctm_presence(
    payload: CheckCtmPresenceRequest,
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    For each lead, ask CTM whether the lead's phone exists in CTM **scoped to
    the form's expected FormReactor**. A lead could exist in CTM via a
    different reactor (re-submission, manual entry, another integration);
    those don't count for our purposes — we want to know if the lead landed in
    CTM where it was supposed to.

    Match key: CTM activity `source_id` == `CtmFormReactor.ctm_reactor_id`
    of the reactor linked to the lead's MetaLeadForm. If the form has no
    linked reactor, the lead is reported as "not in CTM" (strict mode), since
    we have no expected destination to compare against.

    Cached in Redis by (phone, source_id) for 5 minutes to bound CTM spend.
    """
    account = _resolve_account_filter(db, ctm_account_id)
    ctm_creds = resolve_ctm_credentials(account)

    leads = (
        db.query(PowerDialerLead)
        .filter(
            PowerDialerLead.id.in_(payload.lead_ids),
            PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
        )
        .all()
    )

    # Resolve every lead's form -> reactor's ctm_tracking_source_id in one shot.
    # CTM activities are tagged with source_id == CtmFormReactor.ctm_tracking_source_id
    # (the *Tracking Source* numeric filter_id), NOT the FormReactor id. If a
    # reactor hasn't been linked to a source yet, presence reports false.
    form_ids = {l.form_id for l in leads if l.form_id}
    expected_source_by_form: Dict[str, Optional[str]] = {}
    if form_ids:
        rows = (
            db.query(MetaLeadForm.form_id, CtmFormReactor.ctm_tracking_source_id)
            .outerjoin(
                CtmFormReactor,
                CtmFormReactor.id == MetaLeadForm.ctm_form_reactor_id,
            )
            .filter(
                MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
                MetaLeadForm.form_id.in_(form_ids),
            )
            .all()
        )
        for fid, src in rows:
            expected_source_by_form[fid] = (
                str(src).strip() if src is not None and str(src).strip() else None
            )

    # Group leads by (phone, expected_source_id) so we fetch each unique pair
    # once and reuse the result across all leads that share it.
    Pair = "tuple[str, Optional[str]]"
    lead_pair: Dict[int, Optional[tuple]] = {}
    pair_to_leads: Dict[tuple, List[int]] = {}
    for lead in leads:
        normalized = _normalize_phone_for_ctm(lead.phone_number)
        expected_source = expected_source_by_form.get(lead.form_id) if lead.form_id else None
        if not normalized or not expected_source:
            # Either no phone or no expected reactor → strict-mode "not in CTM."
            lead_pair[lead.id] = None
            continue
        pair = (normalized, expected_source)
        lead_pair[lead.id] = pair
        pair_to_leads.setdefault(pair, []).append(lead.id)

    redis_client = None
    try:
        from app.services.dialer_redis_store import get_dialer_store
        redis_client = get_dialer_store().client
    except Exception:
        redis_client = None

    presence_by_pair: Dict[tuple, Dict[str, Any]] = {}
    pairs_to_fetch: List[tuple] = []

    if redis_client is not None:
        for pair in pair_to_leads:
            phone, source_id = pair
            try:
                cached = redis_client.get(_ctm_presence_cache_key(phone, source_id))
            except Exception:
                cached = None
            if cached:
                try:
                    import json
                    presence_by_pair[pair] = json.loads(cached)
                    continue
                except Exception:
                    pass
            pairs_to_fetch.append(pair)
    else:
        pairs_to_fetch = list(pair_to_leads.keys())

    # Live CTM lookups. CTM's calls/search is by phone only, so we fetch once
    # per unique phone in the to-fetch set and filter the response client-side
    # by source_id for each (phone, source_id) pair sharing that phone.
    phones_to_fetch = list({p for (p, _s) in pairs_to_fetch})
    activities_by_phone: Dict[str, List[Dict[str, Any]]] = {}
    for phone in phones_to_fetch:
        activities_by_phone[phone] = await search_calls_by_phone(phone, ctm_creds)

    for pair in pairs_to_fetch:
        phone, expected_source_id = pair
        matched = [
            a for a in activities_by_phone.get(phone, [])
            if _activity_source_id(a) == expected_source_id
        ]
        last_at: Optional[datetime] = None
        for activity in matched:
            ts = _activity_timestamp(activity)
            if ts is not None and (last_at is None or ts > last_at):
                last_at = ts
        entry = {
            "count": len(matched),
            "last_at": last_at.isoformat() if last_at else None,
        }
        presence_by_pair[pair] = entry
        if redis_client is not None:
            try:
                import json
                redis_client.setex(
                    _ctm_presence_cache_key(phone, expected_source_id),
                    _CTM_PRESENCE_CACHE_TTL_SEC,
                    json.dumps(entry),
                )
            except Exception:
                pass

    results: List[LeadCtmPresence] = []
    for lead_id in payload.lead_ids:
        pair = lead_pair.get(lead_id)
        if pair is None:
            results.append(LeadCtmPresence(lead_id=lead_id, in_ctm=False))
            continue
        entry = presence_by_pair.get(pair) or {"count": 0, "last_at": None}
        last_at = entry.get("last_at")
        results.append(
            LeadCtmPresence(
                lead_id=lead_id,
                in_ctm=entry["count"] > 0,
                activity_count=int(entry["count"]),
                last_activity_at=(
                    datetime.fromisoformat(last_at) if last_at else None
                ),
            )
        )

    logger.info(
        f"[meta-forms] check_ctm_presence user={current_user.id} "
        f"leads={len(payload.lead_ids)} unique_pairs={len(pair_to_leads)} "
        f"unique_phones={len(phones_to_fetch) + (len(pair_to_leads) - len(pairs_to_fetch))} "
        f"cache_hits={len(pair_to_leads) - len(pairs_to_fetch)}"
    )
    return CheckCtmPresenceResponse(results=results)


class CtmTrackingSourceOut(BaseModel):
    sid: str  # CTM's "id" — the TSOF SID
    filter_id: str  # numeric, as string for safety
    name: str


@router.get(
    "/ctm-reactors/tracking-sources",
    response_model=List[CtmTrackingSourceOut],
)
async def list_tracking_sources(
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """Return all CTM tracking sources for the picker (scoped to one account)."""
    account = _resolve_account_filter(db, ctm_account_id)
    creds = resolve_ctm_credentials(account)
    sources = await list_ctm_tracking_sources(creds)
    out: List[CtmTrackingSourceOut] = []
    for s in sources:
        sid = s.get("id")
        filter_id = s.get("filter_id")
        name = s.get("name")
        if not sid or filter_id is None or not name:
            continue
        out.append(
            CtmTrackingSourceOut(
                sid=str(sid),
                filter_id=str(int(filter_id)) if isinstance(filter_id, (int, float)) else str(filter_id),
                name=str(name),
            )
        )
    out.sort(key=lambda s: s.name.lower())
    return out


class TrackingSourceLinkRow(BaseModel):
    reactor_id: str
    reactor_name: Optional[str] = None
    ctm_reactor_id: Optional[str] = None
    matched_source_id: Optional[str] = None
    matched_source_sid: Optional[str] = None
    matched_source_name: Optional[str] = None
    match_method: str  # exact_name|normalized_name|already_linked|unmatched


class BackfillTrackingSourcesResponse(BaseModel):
    linked: int
    already_linked: int
    unmatched: int
    rows: List[TrackingSourceLinkRow]


def _normalize_source_name(name: str) -> str:
    """Loose normalization for fuzzy CTM source <-> reactor matching."""
    return "".join(ch for ch in name.lower() if ch.isalnum())


@router.post(
    "/ctm-reactors/backfill-tracking-sources",
    response_model=BackfillTrackingSourcesResponse,
)
async def backfill_tracking_sources(
    overwrite: bool = False,
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    Match each CtmFormReactor to its CTM Tracking Source so we know which
    activity `source_id` belongs to which reactor.

    Strategy: pull `/api/v1/accounts/{id}/sources.json`, then for each reactor
    pick the source whose `name` exactly matches the reactor's `name`. Fall
    back to a normalized (alnum-only, lowercased) match. Anything still
    unmatched is reported in the response so an admin can hand-link via the
    PATCH endpoint below.

    `overwrite=true` re-links already-linked reactors. Default false: existing
    links are preserved so a one-off CTM-side rename doesn't blow away a
    correct manual link.

    Scoped to one CTM account (default if omitted).
    """
    account = _resolve_account_filter(db, ctm_account_id)
    creds = resolve_ctm_credentials(account)
    sources = await list_ctm_tracking_sources(creds)

    # Build name -> source lookup. Prefer exact-name match; keep a normalized
    # index as fallback.
    by_exact: Dict[str, Dict[str, Any]] = {}
    by_normalized: Dict[str, Dict[str, Any]] = {}
    for s in sources:
        name = s.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        by_exact.setdefault(name.strip(), s)
        by_normalized.setdefault(_normalize_source_name(name), s)

    reactor_q = db.query(CtmFormReactor).filter(
        CtmFormReactor.organization_id == CLEARPATH_ORG_ID
    )
    if account is not None:
        reactor_q = reactor_q.filter(
            CtmFormReactor.organization_ctm_account_id == account.id
        )
    reactors = reactor_q.all()

    rows: List[TrackingSourceLinkRow] = []
    linked = 0
    already_linked = 0
    unmatched = 0
    now = datetime.utcnow()

    for reactor in reactors:
        if reactor.ctm_tracking_source_id and not overwrite:
            already_linked += 1
            rows.append(
                TrackingSourceLinkRow(
                    reactor_id=reactor.id,
                    reactor_name=reactor.name,
                    ctm_reactor_id=reactor.ctm_reactor_id,
                    matched_source_id=reactor.ctm_tracking_source_id,
                    matched_source_sid=reactor.ctm_tracking_source_sid,
                    matched_source_name=None,
                    match_method="already_linked",
                )
            )
            continue

        name = (reactor.name or "").strip()
        match: Optional[Dict[str, Any]] = None
        method = "unmatched"
        if name:
            match = by_exact.get(name)
            if match:
                method = "exact_name"
            else:
                match = by_normalized.get(_normalize_source_name(name))
                if match:
                    method = "normalized_name"

        if not match:
            unmatched += 1
            rows.append(
                TrackingSourceLinkRow(
                    reactor_id=reactor.id,
                    reactor_name=reactor.name,
                    ctm_reactor_id=reactor.ctm_reactor_id,
                    match_method="unmatched",
                )
            )
            continue

        filter_id = match.get("filter_id")
        source_sid = match.get("id")
        reactor.ctm_tracking_source_id = (
            str(int(filter_id)) if isinstance(filter_id, (int, float)) else str(filter_id) if filter_id else None
        )
        reactor.ctm_tracking_source_sid = str(source_sid) if source_sid else None
        reactor.tracking_source_linked_at = now
        linked += 1
        rows.append(
            TrackingSourceLinkRow(
                reactor_id=reactor.id,
                reactor_name=reactor.name,
                ctm_reactor_id=reactor.ctm_reactor_id,
                matched_source_id=reactor.ctm_tracking_source_id,
                matched_source_sid=reactor.ctm_tracking_source_sid,
                matched_source_name=str(match.get("name") or ""),
                match_method=method,
            )
        )

    db.commit()
    logger.info(
        f"[meta-forms] backfill_tracking_sources user={current_user.id} "
        f"linked={linked} already_linked={already_linked} unmatched={unmatched}"
    )
    return BackfillTrackingSourcesResponse(
        linked=linked,
        already_linked=already_linked,
        unmatched=unmatched,
        rows=rows,
    )


class AutoDiscoverRow(BaseModel):
    reactor_id: str
    reactor_name: Optional[str] = None
    method: str  # discovered|already_linked|no_successful_lead|no_activity_in_ctm|conflict|error
    suggested_source_id: Optional[str] = None
    suggested_source_sid: Optional[str] = None
    suggested_source_name: Optional[str] = None
    leads_sampled: int = 0
    note: Optional[str] = None
    applied: bool = False


class AutoDiscoverResponse(BaseModel):
    discovered: int   # number of reactors we successfully figured out
    applied: int      # number of reactors we wrote to (apply=True)
    already_linked: int
    unresolved: int   # could not infer
    rows: List[AutoDiscoverRow]


@router.post(
    "/ctm-reactors/auto-discover-tracking-sources",
    response_model=AutoDiscoverResponse,
)
async def auto_discover_tracking_sources(
    apply: bool = True,
    overwrite: bool = False,
    max_leads_per_reactor: int = 5,
    ctm_account_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """
    For each unlinked reactor, find a successfully-forwarded lead through one
    of its linked forms, look that lead's phone up in CTM, and take the
    activity's `source_id` as the reactor's CTM Tracking Source link.

    `apply=true` writes the link; `apply=false` returns suggestions only.
    `overwrite=true` re-links reactors that already have a link.
    `max_leads_per_reactor` samples up to N leads to detect inconsistency
    (same reactor → multiple source_ids = conflict, we won't guess).

    Designed to be idempotent: re-runnable, only touches reactors that need it.

    Scoped to one CTM account (default if omitted) — CTM lookups use that
    account's credentials.
    """
    account = _resolve_account_filter(db, ctm_account_id)
    ctm_creds = resolve_ctm_credentials(account)

    reactor_q = db.query(CtmFormReactor).filter(
        CtmFormReactor.organization_id == CLEARPATH_ORG_ID
    )
    if account is not None:
        reactor_q = reactor_q.filter(
            CtmFormReactor.organization_ctm_account_id == account.id
        )
    reactors = reactor_q.all()

    # Pre-index forms by reactor_id so we can locate sample leads cheaply.
    forms_by_reactor: Dict[str, List[str]] = {}
    form_rows = (
        db.query(MetaLeadForm.form_id, MetaLeadForm.ctm_form_reactor_id)
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.ctm_form_reactor_id.isnot(None),
        )
        .all()
    )
    for form_id, reactor_id in form_rows:
        if not reactor_id:
            continue
        forms_by_reactor.setdefault(reactor_id, []).append(form_id)

    discovered = 0
    applied_count = 0
    already_linked = 0
    unresolved = 0
    rows: List[AutoDiscoverRow] = []
    now = datetime.utcnow()

    for reactor in reactors:
        if reactor.ctm_tracking_source_id and not overwrite:
            already_linked += 1
            rows.append(
                AutoDiscoverRow(
                    reactor_id=reactor.id,
                    reactor_name=reactor.name,
                    method="already_linked",
                    suggested_source_id=reactor.ctm_tracking_source_id,
                    suggested_source_sid=reactor.ctm_tracking_source_sid,
                )
            )
            continue

        form_ids = forms_by_reactor.get(reactor.id, [])
        if not form_ids:
            unresolved += 1
            rows.append(
                AutoDiscoverRow(
                    reactor_id=reactor.id,
                    reactor_name=reactor.name,
                    method="no_successful_lead",
                    note="No Meta forms are linked to this reactor",
                )
            )
            continue

        # Sample up to N successfully-forwarded leads from these forms.
        sample_leads = (
            db.query(PowerDialerLead)
            .filter(
                PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
                PowerDialerLead.form_id.in_(form_ids),
                PowerDialerLead.ctm_forward_status == 'success',
                PowerDialerLead.phone_number.isnot(None),
            )
            .order_by(PowerDialerLead.id.desc())
            .limit(max_leads_per_reactor)
            .all()
        )
        if not sample_leads:
            unresolved += 1
            rows.append(
                AutoDiscoverRow(
                    reactor_id=reactor.id,
                    reactor_name=reactor.name,
                    method="no_successful_lead",
                    note=f"No leads with ctm_forward_status='success' on this reactor ({len(form_ids)} form(s) linked)",
                )
            )
            continue

        # For each sample, look up phone in CTM and collect candidate source_ids.
        source_id_counts: Dict[str, Dict[str, Any]] = {}
        sampled = 0
        for lead in sample_leads:
            phone = _normalize_phone_for_ctm(lead.phone_number)
            if not phone:
                continue
            try:
                activities = await search_calls_by_phone(phone, ctm_creds)
            except Exception as e:
                logger.warning(f"[auto-discover] CTM lookup failed for lead={lead.id}: {e}")
                continue
            sampled += 1
            for activity in activities:
                sid = _activity_source_id(activity)
                if not sid:
                    continue
                # Skip CTM's catch-all "FormReactor Default" — that label is the
                # fallback for activities that didn't pin to a real source, so
                # it'd produce a useless link.
                src_name = activity.get("source") or ""
                if isinstance(src_name, str) and src_name.strip().lower() == "formreactor default":
                    continue
                entry = source_id_counts.setdefault(
                    sid,
                    {"count": 0, "source_sid": activity.get("source_sid"), "source_name": src_name},
                )
                entry["count"] += 1

        if not source_id_counts:
            unresolved += 1
            rows.append(
                AutoDiscoverRow(
                    reactor_id=reactor.id,
                    reactor_name=reactor.name,
                    method="no_activity_in_ctm",
                    leads_sampled=sampled,
                    note="Sampled leads have no matching activities in CTM",
                )
            )
            continue

        # Best candidate = highest count. If the top two are within 1 of each
        # other we'd usually call it ambiguous, but for this domain the most
        # common scenario is one strong winner — accept it and let the admin
        # override via the manual PATCH endpoint if it's wrong.
        ranked = sorted(source_id_counts.items(), key=lambda kv: kv[1]["count"], reverse=True)
        best_sid, best_meta = ranked[0]
        is_conflict = (
            len(ranked) > 1
            and ranked[1][1]["count"] > 0
            and ranked[0][1]["count"] == ranked[1][1]["count"]
        )

        row = AutoDiscoverRow(
            reactor_id=reactor.id,
            reactor_name=reactor.name,
            method="conflict" if is_conflict else "discovered",
            suggested_source_id=best_sid,
            suggested_source_sid=best_meta.get("source_sid"),
            suggested_source_name=best_meta.get("source_name"),
            leads_sampled=sampled,
            note=(
                f"Top: {best_sid} ({best_meta['count']}x); next: {ranked[1][0]} ({ranked[1][1]['count']}x)"
                if is_conflict
                else None
            ),
            applied=False,
        )

        if is_conflict:
            unresolved += 1
            rows.append(row)
            continue

        discovered += 1
        if apply:
            reactor.ctm_tracking_source_id = best_sid
            reactor.ctm_tracking_source_sid = (
                str(best_meta["source_sid"]) if best_meta.get("source_sid") else None
            )
            reactor.tracking_source_linked_at = now
            applied_count += 1
            row.applied = True
        rows.append(row)

    if apply:
        db.commit()

    logger.info(
        f"[meta-forms] auto_discover_tracking_sources user={current_user.id} "
        f"apply={apply} discovered={discovered} applied={applied_count} "
        f"already_linked={already_linked} unresolved={unresolved}"
    )
    return AutoDiscoverResponse(
        discovered=discovered,
        applied=applied_count,
        already_linked=already_linked,
        unresolved=unresolved,
        rows=rows,
    )


class ManualTrackingSourceLinkRequest(BaseModel):
    # `null` to clear the link.
    ctm_tracking_source_id: Optional[str] = None
    ctm_tracking_source_sid: Optional[str] = None


@router.patch(
    "/ctm-reactors/{reactor_id}/tracking-source",
    response_model=CtmReactorOut,
)
async def link_reactor_tracking_source(
    reactor_id: str,
    payload: ManualTrackingSourceLinkRequest,
    current_user: User = Depends(get_current_clearpath_admin),
    db: Session = Depends(get_db),
):
    """Manual link for reactors that the auto-backfill couldn't resolve."""
    reactor = (
        db.query(CtmFormReactor)
        .filter(
            CtmFormReactor.organization_id == CLEARPATH_ORG_ID,
            CtmFormReactor.id == reactor_id,
        )
        .first()
    )
    if not reactor:
        raise HTTPException(status_code=404, detail="Reactor not found")

    tid = (payload.ctm_tracking_source_id or "").strip() or None
    sid = (payload.ctm_tracking_source_sid or "").strip() or None
    reactor.ctm_tracking_source_id = tid
    reactor.ctm_tracking_source_sid = sid
    reactor.tracking_source_linked_at = datetime.utcnow() if tid else None
    db.commit()
    db.refresh(reactor)

    linked_count = (
        db.query(MetaLeadForm)
        .filter(
            MetaLeadForm.organization_id == CLEARPATH_ORG_ID,
            MetaLeadForm.ctm_form_reactor_id == reactor.id,
        )
        .count()
    )
    return _serialize_reactor(reactor, linked_count)


def _normalize_phone_for_ctm(raw: Optional[str]) -> Optional[str]:
    """E.164-ish normalization to match ctm_service._normalize_phone behavior."""
    if not raw:
        return None
    digits = "".join(c for c in raw if c.isdigit())
    if not digits:
        return None
    if len(digits) == 10:
        digits = "1" + digits
    return digits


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
