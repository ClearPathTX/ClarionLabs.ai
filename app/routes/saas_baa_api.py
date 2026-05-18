"""
BAA (Business Associate Agreement) API — document, signatories, posture,
sub-processors, click-through acceptance, and the canonical agreement text.

The legacy `/saas/baa/status` + `/saas/baa/accept` endpoints in saas_api.py
remain for the BAAAcceptance click-through flow tied to the onboarding
checklist. The endpoints here power the rebuilt Settings · BAA page
(08 · Compliance) and add the click-through acceptance write-path that
populates `baa_documents` + `baa_signatories` (the canonical record of
"this org is bound to vX as of date Y by person Z").

Routes:
  GET  /saas/baa/document        : current BAA document + presigned download URL
  GET  /saas/baa/signatories     : signers list for the current document
  GET  /saas/baa/posture         : HIPAA posture checklist (DB-backed)
  GET  /saas/baa/sub-processors  : global sub-processor registry
  GET  /saas/baa/template        : current versioned agreement text
  POST /saas/baa/clickthrough    : click-through acceptance — admin-only.
                                   Distinct path from the legacy POST
                                   /saas/baa/accept in saas_api.py (which
                                   only writes BAAAcceptance for the
                                   onboarding-checklist tile) so the two
                                   routes don't collide.
"""
import uuid as uuid_mod
from datetime import datetime, timedelta
from typing import Optional

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.capability_gate import require_capability
from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    BAAAcceptance,
    BAADocument,
    BAAPostureItem,
    BAASignatory,
    SubProcessor,
)
from app.services.audit_service import get_client_ip, log_audit
from app.services.baa_template import (
    compute_checkbox_text_hash,
    get_current_template,
)


router = APIRouter(prefix="/saas/baa", tags=["SaaS BAA"])


# Posture checklist fallback — used when baa_posture_items is empty (fresh DB
# without migration 199 seed, or a dev DB). The DB row is the source of truth;
# this constant is the last-mile safety so the page never renders empty.
POSTURE_FALLBACK = [
    {"label": "Encryption at rest",         "value": "AES-256 (AWS KMS)",                    "icon": "shield"},
    {"label": "Encryption in transit",      "value": "TLS 1.3 · mTLS for internal",          "icon": "shield"},
    {"label": "PHI storage region",         "value": "us-east-1 only · no replication",      "icon": "settings"},
    {"label": "Audit log retention",        "value": "7 years · immutable",                  "icon": "activity"},
    {"label": "Access controls",            "value": "RBAC + SCIM enforced",                 "icon": "user_group"},
    {"label": "Breach notification SLA",    "value": "24h · primary & secondary contacts",   "icon": "alert"},
    {"label": "Sub-processor disclosures",  "value": "6 listed · last reviewed Apr 2026",    "icon": "eye"},
    {"label": "Penetration test",           "value": "Q1 2026 · NCC Group · clean",          "icon": "check"},
]


# =============================================================================
# Pydantic models
# =============================================================================

class BAAPostureItemResponse(BaseModel):
    label: str
    value: str
    icon: str


class BAADocumentResponse(BaseModel):
    version: Optional[str] = None
    issued_at: Optional[datetime] = None
    effective_at: Optional[datetime] = None
    next_review_at: Optional[datetime] = None
    download_url: Optional[str] = None  # presigned S3, valid ~10 minutes
    has_document: bool


class BAASignatoryItem(BaseModel):
    id: str
    signer_name: str
    signer_email: str
    signer_role: Optional[str] = None
    signed_at: datetime
    kind: str  # sign | issue | addendum | review


class SubProcessorItem(BaseModel):
    id: str
    name: str
    purpose: str
    region: Optional[str] = None
    baa_signed: bool
    last_reviewed_at: Optional[datetime] = None


class BAATemplateSectionResponse(BaseModel):
    heading: str
    body_markdown: str


class BAATemplateResponse(BaseModel):
    version: str
    effective_date_label: str
    counsel_review_notice: str
    checkbox_text: str
    sections: list[BAATemplateSectionResponse]


class BAAAcceptRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120,
                       description="Signer's title/role at their organization")
    checkbox_text: str = Field(..., description="Exact warranty text the user attested to")


class BAAAcceptResponse(BaseModel):
    has_document: bool
    version: str
    effective_at: Optional[datetime] = None
    next_review_at: Optional[datetime] = None


# =============================================================================
# S3 presigned URL helper
# =============================================================================

def _baa_bucket() -> str:
    return getattr(settings, "BAA_S3_BUCKET", None) or "clarion-baa-documents"


def _presign_baa_download(s3_key: Optional[str]) -> Optional[str]:
    """Presign a GET for a BAA document. Returns None if no key, no object,
    or any S3 error — the page degrades gracefully (download button disabled).
    """
    if not s3_key:
        return None
    bucket = _baa_bucket()
    try:
        client = boto3.client(
            "s3",
            region_name=getattr(settings, "AWS_REGION", "us-east-2"),
            config=Config(signature_version="s3v4"),
        )
        client.head_object(Bucket=bucket, Key=s3_key)
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": s3_key},
            ExpiresIn=600,
        )
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code != "404":
            logger.warning(f"BAA presign failed for {s3_key}: {e}")
        return None
    except Exception as e:
        logger.warning(f"BAA presign unexpected error for {s3_key}: {e}")
        return None


def _resolve_org_id(ctx: TenantContext) -> str:
    """TenantContext exposes both `org_id` and `organization` — prefer the
    flat attribute and fall back to the relationship for safety."""
    return ctx.org_id if getattr(ctx, "org_id", None) else ctx.organization.id


# =============================================================================
# Read endpoints
# =============================================================================

@router.get("/document", response_model=BAADocumentResponse)
async def get_current_baa_document(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Current BAA document + 10-minute presigned download URL (when an S3
    object exists; click-through docs have no PDF and will skip the URL)."""
    org_id = _resolve_org_id(ctx)
    doc = db.query(BAADocument).filter(
        BAADocument.organization_id == org_id,
        BAADocument.is_current == True,  # noqa: E712
    ).order_by(BAADocument.issued_at.desc()).first()

    if not doc:
        return BAADocumentResponse(has_document=False)

    return BAADocumentResponse(
        version=doc.version,
        issued_at=doc.issued_at,
        effective_at=doc.effective_at,
        next_review_at=doc.next_review_at,
        download_url=_presign_baa_download(doc.s3_key),
        has_document=True,
    )


@router.get("/signatories", response_model=list[BAASignatoryItem])
async def get_baa_signatories(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Signers / issue / addendum / review timeline for the current BAA document."""
    org_id = _resolve_org_id(ctx)
    current = db.query(BAADocument.id).filter(
        BAADocument.organization_id == org_id,
        BAADocument.is_current == True,  # noqa: E712
    ).order_by(BAADocument.issued_at.desc()).first()

    if not current:
        return []

    rows = db.query(BAASignatory).filter(
        BAASignatory.baa_document_id == current[0],
    ).order_by(BAASignatory.signed_at.desc()).all()

    return [
        BAASignatoryItem(
            id=r.id,
            signer_name=r.signer_name,
            signer_email=r.signer_email,
            signer_role=r.signer_role,
            signed_at=r.signed_at,
            kind=r.kind,
        )
        for r in rows
    ]


@router.get("/posture", response_model=list[BAAPostureItemResponse])
async def get_baa_posture(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """HIPAA posture checklist. Reads from baa_posture_items; falls back to
    the in-file constant if the table is empty (fresh DB / migration not run).
    """
    _ = ctx  # tenant required so this isn't anonymous
    rows = db.query(BAAPostureItem).filter(
        BAAPostureItem.is_active == True,  # noqa: E712
    ).order_by(BAAPostureItem.display_order.asc(), BAAPostureItem.label.asc()).all()

    if rows:
        return [
            BAAPostureItemResponse(label=r.label, value=r.value, icon=r.icon)
            for r in rows
        ]

    return [BAAPostureItemResponse(**row) for row in POSTURE_FALLBACK]


@router.get("/sub-processors", response_model=list[SubProcessorItem])
async def get_baa_sub_processors(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Global sub-processor registry. Same list for every org."""
    _ = ctx
    rows = db.query(SubProcessor).filter(
        SubProcessor.is_active == True,  # noqa: E712
    ).order_by(SubProcessor.display_order.asc(), SubProcessor.name.asc()).all()
    return [
        SubProcessorItem(
            id=r.id,
            name=r.name,
            purpose=r.purpose,
            region=r.region,
            baa_signed=r.baa_signed,
            last_reviewed_at=r.last_reviewed_at,
        )
        for r in rows
    ]


@router.get("/template", response_model=BAATemplateResponse)
async def get_baa_template(
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Current versioned BAA template — the legal text the click-through
    binds the organization to. Any authenticated member can read it."""
    _ = ctx
    tmpl = get_current_template()
    return BAATemplateResponse(
        version=tmpl["version"],
        effective_date_label=tmpl["effective_date_label"],
        counsel_review_notice=tmpl["counsel_review_notice"],
        checkbox_text=tmpl["checkbox_text"],
        sections=[
            BAATemplateSectionResponse(
                heading=s["heading"],
                body_markdown=s["body_markdown"],
            )
            for s in tmpl["sections"]
        ],
    )


# =============================================================================
# Click-through acceptance
# =============================================================================

@router.post("/clickthrough", response_model=BAAAcceptResponse)
async def accept_baa_clickthrough(
    body: BAAAcceptRequest,
    request: Request,
    ctx: TenantContext = Depends(require_capability("settings.baa.sign")),
    db: Session = Depends(get_db),
):
    """
    Click-through BAA acceptance — admin-only.

    Creates (or appends a signatory to) the org's current BAADocument and
    dual-writes a legacy BAAAcceptance row so the onboarding-checklist tile
    in saas_api.py stays consistent. Idempotent on re-click for the same
    version; on version bump, flips the prior row's is_current=false and
    inserts a fresh BAADocument.
    """
    tmpl = get_current_template()
    version = tmpl["version"]

    # Frontend tamper guard — the checkbox text we record must match what
    # the user actually saw. Any drift means the page is out of date or
    # the request was forged.
    if body.checkbox_text != tmpl["checkbox_text"]:
        raise HTTPException(
            status_code=400,
            detail="Acceptance text does not match the current agreement.",
        )

    org_id = _resolve_org_id(ctx)
    user = ctx.user
    signer_email = user.email
    signer_name = (
        (getattr(user, "full_name", None) or "").strip()
        or " ".join(filter(None, [
            getattr(user, "first_name", None),
            getattr(user, "last_name", None),
        ])).strip()
        or signer_email
    )
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    now = datetime.utcnow()

    # Lock the current row (if any) to neutralize concurrent admin clicks.
    # SQLite's locking is implicit at the connection level, so with_for_update
    # is a no-op there — fine for tests.
    current_q = db.query(BAADocument).filter(
        BAADocument.organization_id == org_id,
        BAADocument.is_current == True,  # noqa: E712
    )
    try:
        current = current_q.with_for_update().order_by(BAADocument.issued_at.desc()).first()
    except Exception:
        current = current_q.order_by(BAADocument.issued_at.desc()).first()

    if current and current.version == version:
        # Idempotent re-click. Append a signatory only if this user hasn't
        # already signed this exact document — protects against double-submit
        # / browser-back race.
        existing_sig = db.query(BAASignatory).filter(
            BAASignatory.baa_document_id == current.id,
            BAASignatory.signer_email == signer_email,
        ).first()
        doc = current
        sig = existing_sig
    else:
        # Version bump or first acceptance.
        if current and current.version != version:
            current.is_current = False
            current.updated_at = now

        doc = BAADocument(
            id=str(uuid_mod.uuid4()),
            organization_id=org_id,
            version=version,
            s3_key=None,  # click-through has no PDF
            issued_at=now,
            effective_at=now,
            next_review_at=now + timedelta(days=365),
            is_current=True,
            uploaded_by_user_id=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(doc)
        db.flush()  # need doc.id for the signatory FK
        sig = None

    if sig is None:
        sig = BAASignatory(
            id=str(uuid_mod.uuid4()),
            baa_document_id=doc.id,
            signer_name=signer_name,
            signer_email=signer_email,
            signer_role=body.title.strip(),
            signed_at=now,
            ip_address=client_ip,
            kind="sign",
        )
        db.add(sig)

    # Dual-write legacy BAAAcceptance row so the onboarding-checklist tile
    # at saas_api.py:5199 stays lit. Idempotent — checks for an existing
    # (org, version) row before inserting.
    legacy = db.query(BAAAcceptance).filter(
        BAAAcceptance.organization_id == org_id,
        BAAAcceptance.baa_version == version,
    ).first()
    if not legacy:
        legacy = BAAAcceptance(
            id=str(uuid_mod.uuid4()),
            organization_id=org_id,
            accepted_by_user_id=user.id,
            baa_version=version,
            accepted_at=now,
            ip_address=client_ip,
            user_agent=user_agent[:500] if user_agent else None,
        )
        db.add(legacy)

    # Audit log — captures the evidentiary minimum + a hash of the checkbox
    # text so future disputes over "what wording did the user agree to"
    # resolve to a deterministic fingerprint.
    log_audit(
        db,
        org_id,
        user.id,
        action="baa_accept",
        resource_type="baa_document",
        resource_id=doc.id,
        ip_address=client_ip,
        changes={
            "version": version,
            "signer_name": signer_name,
            "signer_email": signer_email,
            "title": body.title.strip(),
            "user_agent": user_agent,
            "checkbox_text_hash": compute_checkbox_text_hash(body.checkbox_text),
            "kind": "sign",
        },
    )

    db.commit()
    db.refresh(doc)

    logger.info(
        f"BAA v{version} accepted (click-through) by user {user.id} "
        f"for org {org_id} doc={doc.id}"
    )

    return BAAAcceptResponse(
        has_document=True,
        version=doc.version,
        effective_at=doc.effective_at,
        next_review_at=doc.next_review_at,
    )
