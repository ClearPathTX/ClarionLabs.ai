"""
BAA (Business Associate Agreement) API — document, signatories, posture,
sub-processors.

The legacy `/saas/baa/status` + `/saas/baa/accept` endpoints in saas_api.py
remain for the BAAAcceptance click-through flow. The endpoints here power
the rebuilt Settings · BAA page (08 · Compliance).

Routes:
  GET  /saas/baa/document        : current BAA document + presigned download URL
  GET  /saas/baa/signatories     : signers list for the current document
  GET  /saas/baa/posture         : HIPAA posture checklist (constants for now)
  GET  /saas/baa/sub-processors  : global sub-processor registry
"""
from datetime import datetime
from typing import Optional

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    BAADocument,
    BAASignatory,
    SubProcessor,
)


router = APIRouter(prefix="/saas/baa", tags=["SaaS BAA"])


# Posture checklist — hardcoded for now. Source of truth lives in legal/
# compliance docs; surfaced here so the UI doesn't ship empty. When the
# checklist needs versioning or audit, promote to a DB table.
POSTURE_CHECKLIST = [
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
# Pydantic response models
# =============================================================================

class BAAPostureItem(BaseModel):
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


# =============================================================================
# S3 presigned URL helper — own bucket so we don't conflict with meta media
# =============================================================================

def _baa_bucket() -> str:
    """Bucket env var, falling back to a sensible default. Bucket is global."""
    return getattr(settings, 'BAA_S3_BUCKET', None) or 'clarion-baa-documents'


def _presign_baa_download(s3_key: str) -> Optional[str]:
    """Presign a GET for a BAA document. Returns None if the object is missing."""
    bucket = _baa_bucket()
    try:
        client = boto3.client(
            's3',
            region_name=getattr(settings, 'AWS_REGION', 'us-east-2'),
            config=Config(signature_version='s3v4'),
        )
        client.head_object(Bucket=bucket, Key=s3_key)
        return client.generate_presigned_url(
            'get_object',
            Params={'Bucket': bucket, 'Key': s3_key},
            ExpiresIn=600,  # 10 minutes
        )
    except ClientError as e:
        code = e.response.get('Error', {}).get('Code', '')
        if code != '404':
            logger.warning(f"BAA presign failed for {s3_key}: {e}")
        return None
    except Exception as e:
        logger.warning(f"BAA presign unexpected error for {s3_key}: {e}")
        return None


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/document", response_model=BAADocumentResponse)
async def get_current_baa_document(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Return the current BAA document for this org, with a 10-minute
    presigned download URL when the S3 object exists.
    """
    doc = db.query(BAADocument).filter(
        BAADocument.organization_id == ctx.org_id,
        BAADocument.is_current == True,  # noqa: E712
    ).order_by(BAADocument.issued_at.desc()).first()

    if not doc:
        return BAADocumentResponse(has_document=False)

    download_url = _presign_baa_download(doc.s3_key)
    return BAADocumentResponse(
        version=doc.version,
        issued_at=doc.issued_at,
        effective_at=doc.effective_at,
        next_review_at=doc.next_review_at,
        download_url=download_url,
        has_document=True,
    )


@router.get("/signatories", response_model=list[BAASignatoryItem])
async def get_baa_signatories(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Signers / issue / addendum / review timeline for the current BAA document."""
    current = db.query(BAADocument.id).filter(
        BAADocument.organization_id == ctx.org_id,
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


@router.get("/posture", response_model=list[BAAPostureItem])
async def get_baa_posture(
    ctx: TenantContext = Depends(get_tenant_context),
):
    """HIPAA posture checklist. Hardcoded for now; values are workspace-agnostic."""
    _ = ctx  # tenant required so this isn't anonymous
    return [BAAPostureItem(**row) for row in POSTURE_CHECKLIST]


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
