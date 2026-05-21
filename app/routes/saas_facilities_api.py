"""
SaaS Facilities API (Epic 12 Phase 2b)

Tenant-tier facility CRUD + account assignment + campaign override
endpoints for the Settings -> Facilities admin page.

This module operates on the new `facilities` TABLE (migration 205,
SQLAlchemy model `Facility`) — NOT the legacy JSON-blob
`org.settings["facilities"]` list which `saas_admin_api` still owns
for backwards compatibility.

Surface:
  GET    /saas/facilities/                                   List
  POST   /saas/facilities/                                   Create
  PATCH  /saas/facilities/{facility_id}                      Rename / archive / set default
  DELETE /saas/facilities/{facility_id}                      Soft-archive

  PATCH  /saas/facilities/accounts/{platform}/{account_id}   Reassign ad account
  POST   /saas/facilities/campaign-overrides                 Add campaign-level override
  DELETE /saas/facilities/campaign-overrides/{override_id}   Remove campaign-level override

All endpoints require org admin or owner role.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext, require_access
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    Facility,
    FacilityCampaignOverride,
    OrganizationGoogleAdsAccount,
    OrganizationMetaAdsAccount,
    UserFacilityAssignment,
)
from app.services.audit_service import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    get_client_ip,
    log_audit,
)
from app.services.facility_tier_service import check_can_add_facility

router = APIRouter(prefix="/saas/facilities", tags=["SaaS Facilities"])


# =============================================================================
# Schemas
# =============================================================================

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


def _slugify(name: str) -> str:
    """Lowercase, hyphenate, strip non-alphanumeric. Falls back to 'facility'."""
    s = name.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s or "facility"


class FacilityOut(BaseModel):
    id: str
    organization_id: str
    name: str
    slug: str
    is_active: bool
    is_default: bool
    archived_at: Optional[datetime] = None
    created_at: datetime
    # Aggregated counts for the admin UI table.
    user_count: int = 0
    google_account_count: int = 0
    meta_account_count: int = 0

    model_config = {"from_attributes": True}


class FacilityCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: Optional[str] = Field(default=None, max_length=255)
    is_default: bool = False

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        if not _SLUG_RE.match(v):
            raise ValueError(
                "slug must be lowercase alphanumeric, optionally separated by hyphens"
            )
        return v


class FacilityUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    slug: Optional[str] = Field(default=None, max_length=255)
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not _SLUG_RE.match(v):
            raise ValueError(
                "slug must be lowercase alphanumeric, optionally separated by hyphens"
            )
        return v


class AccountAssignmentBody(BaseModel):
    facility_id: Optional[str] = Field(
        default=None,
        description="Target facility id. Pass null to clear the assignment.",
    )


class CampaignOverrideCreate(BaseModel):
    facility_id: str
    platform: Literal["google", "meta"]
    account_id: str = Field(min_length=1, max_length=64)
    campaign_id: str = Field(min_length=1, max_length=64)
    campaign_name: Optional[str] = Field(default=None, max_length=255)


# =============================================================================
# Helpers
# =============================================================================


def _facility_or_404(db: Session, org_id: str, facility_id: str) -> Facility:
    fac = (
        db.query(Facility)
        .filter(Facility.id == facility_id, Facility.organization_id == org_id)
        .first()
    )
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found")
    return fac


def _serialize_facility(db: Session, fac: Facility) -> FacilityOut:
    """Hydrate aggregate counts that the admin table renders."""
    user_count = (
        db.query(UserFacilityAssignment)
        .filter(UserFacilityAssignment.facility_id == fac.id)
        .count()
    )
    google_count = (
        db.query(OrganizationGoogleAdsAccount)
        .filter(OrganizationGoogleAdsAccount.facility_id == fac.id)
        .count()
    )
    meta_count = (
        db.query(OrganizationMetaAdsAccount)
        .filter(OrganizationMetaAdsAccount.facility_id == fac.id)
        .count()
    )
    return FacilityOut(
        id=fac.id,
        organization_id=fac.organization_id,
        name=fac.name,
        slug=fac.slug,
        is_active=bool(fac.is_active),
        is_default=bool(fac.is_default),
        archived_at=fac.archived_at,
        created_at=fac.created_at,
        user_count=user_count,
        google_account_count=google_count,
        meta_account_count=meta_count,
    )


def _ensure_unique_slug(db: Session, org_id: str, slug: str, exclude_id: Optional[str] = None) -> None:
    q = db.query(Facility).filter(
        Facility.organization_id == org_id, Facility.slug == slug
    )
    if exclude_id is not None:
        q = q.filter(Facility.id != exclude_id)
    if q.first() is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Slug '{slug}' is already in use within this organization",
        )


def _clear_other_defaults(db: Session, org_id: str, keep_id: Optional[str]) -> None:
    """Demote every other default facility in the org.

    The partial unique index `uq_facilities_one_default_per_org` only
    allows one row with `is_default = true` per org, so the demote
    UPDATE must commit before the promote UPDATE. We flush between the
    two statements (commit happens once at the route boundary).
    """
    q = db.query(Facility).filter(
        Facility.organization_id == org_id,
        Facility.is_default == True,  # noqa: E712 — SQLAlchemy expr
    )
    if keep_id is not None:
        q = q.filter(Facility.id != keep_id)
    for other in q.all():
        other.is_default = False
    db.flush()


# =============================================================================
# Facility CRUD
# =============================================================================


@router.get("/", response_model=List[FacilityOut])
async def list_facilities(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> List[FacilityOut]:
    """List every facility in the organization (including archived)."""
    rows = (
        db.query(Facility)
        .filter(Facility.organization_id == ctx.org_id)
        .order_by(Facility.is_default.desc(), Facility.name.asc())
        .all()
    )
    return [_serialize_facility(db, r) for r in rows]


@router.post(
    "/",
    response_model=FacilityOut,
    dependencies=[Depends(require_access("banner_only"))],
)
async def create_facility(
    body: FacilityCreate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> FacilityOut:
    # Epic 12 Phase 6 — enforce per-tier facility cap before any other work.
    # Raises HTTPException(402) with upgrade hints when the org has hit its
    # cap; Enterprise / override=unlimited orgs short-circuit through.
    check_can_add_facility(db, ctx.organization)

    slug = body.slug or _slugify(body.name)
    _ensure_unique_slug(db, ctx.org_id, slug)

    if body.is_default:
        _clear_other_defaults(db, ctx.org_id, keep_id=None)

    # Explicit timestamps + id — the model uses Postgres-only
    # `server_default=text("now()")` / `gen_random_uuid()::text` that do
    # not exist under SQLite (tests) and would silently NULL out the
    # columns on INSERT. Setting them in Python keeps both engines happy.
    now = datetime.utcnow()
    fac = Facility(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        name=body.name.strip(),
        slug=slug,
        is_active=True,
        is_default=body.is_default,
        created_by_user_id=ctx.user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(fac)
    db.flush()

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_CREATE,
        "facility",
        resource_id=fac.id,
        ip_address=get_client_ip(http_request),
        changes={"name": fac.name, "slug": fac.slug, "is_default": fac.is_default},
    )
    db.commit()
    db.refresh(fac)
    logger.info(
        "facility created org_id={} facility_id={} name={!r}",
        ctx.org_id, fac.id, fac.name,
    )
    return _serialize_facility(db, fac)


@router.patch(
    "/{facility_id}",
    response_model=FacilityOut,
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_facility(
    facility_id: str,
    body: FacilityUpdate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> FacilityOut:
    fac = _facility_or_404(db, ctx.org_id, facility_id)
    changes: dict = {}

    if body.name is not None and body.name.strip() != fac.name:
        changes["name"] = {"old": fac.name, "new": body.name.strip()}
        fac.name = body.name.strip()

    if body.slug is not None and body.slug != fac.slug:
        _ensure_unique_slug(db, ctx.org_id, body.slug, exclude_id=fac.id)
        changes["slug"] = {"old": fac.slug, "new": body.slug}
        fac.slug = body.slug

    if body.is_active is not None and body.is_active != fac.is_active:
        # Cannot deactivate the default facility — the org always needs
        # at least one active default to anchor inserts.
        if not body.is_active and fac.is_default:
            raise HTTPException(
                status_code=400,
                detail="Cannot deactivate the default facility. Promote another facility first.",
            )
        changes["is_active"] = {"old": fac.is_active, "new": body.is_active}
        fac.is_active = body.is_active
        # Archive timestamp tracks the transition into the inactive
        # state for the audit trail.
        if not body.is_active:
            fac.archived_at = datetime.utcnow()
        else:
            fac.archived_at = None

    if body.is_default is not None and body.is_default != fac.is_default:
        if body.is_default:
            # Two-statement transaction per the partial unique index.
            _clear_other_defaults(db, ctx.org_id, keep_id=fac.id)
            fac.is_default = True
        else:
            # Demoting requires another default to already exist — the
            # org cannot end up with zero defaults.
            other_default = (
                db.query(Facility)
                .filter(
                    Facility.organization_id == ctx.org_id,
                    Facility.is_default == True,  # noqa: E712
                    Facility.id != fac.id,
                )
                .first()
            )
            if other_default is None:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot un-default this facility — promote another facility to default first.",
                )
            fac.is_default = False
        changes["is_default"] = body.is_default

    fac.updated_at = datetime.utcnow()

    if changes:
        log_audit(
            db,
            ctx.org_id,
            ctx.user.id,
            ACTION_UPDATE,
            "facility",
            resource_id=fac.id,
            ip_address=get_client_ip(http_request),
            changes=changes,
        )
    db.commit()
    db.refresh(fac)
    return _serialize_facility(db, fac)


@router.delete(
    "/{facility_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def archive_facility(
    facility_id: str,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Soft-archive a facility.

    Hard delete is not supported — facility_id is referenced by leads,
    opportunities, ad accounts, call records, and overrides. Archiving
    flips `is_active=false` and stamps `archived_at`; the row stays in
    the table so historical data still resolves.
    """
    fac = _facility_or_404(db, ctx.org_id, facility_id)
    if fac.is_default:
        raise HTTPException(
            status_code=400,
            detail="Cannot archive the default facility. Promote another facility to default first.",
        )
    if not fac.is_active:
        return {"status": "already_archived", "facility_id": fac.id}

    fac.is_active = False
    fac.archived_at = datetime.utcnow()
    fac.updated_at = datetime.utcnow()

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_DELETE,
        "facility",
        resource_id=fac.id,
        ip_address=get_client_ip(http_request),
        changes={"name": fac.name, "archived_at": fac.archived_at.isoformat()},
    )
    db.commit()
    return {"status": "archived", "facility_id": fac.id}


# =============================================================================
# Account assignment
# =============================================================================


def _resolve_account_row(
    db: Session, org_id: str, platform: str, account_id: str
):
    """Look up the ad account row for `(org, platform, account_id)`.

    Returns the SQLAlchemy row (Google or Meta). Raises 404 if not found
    or platform is unrecognized.
    """
    if platform == "google":
        # The Google customer_id is a BigInteger but the URL passes it
        # as a string. Strict atoi to avoid SQL injection / type churn.
        try:
            customer_id_int = int(account_id)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Google account_id must be an integer customer_id",
            )
        row = (
            db.query(OrganizationGoogleAdsAccount)
            .filter(
                OrganizationGoogleAdsAccount.organization_id == org_id,
                OrganizationGoogleAdsAccount.customer_id == customer_id_int,
            )
            .first()
        )
    elif platform == "meta":
        row = (
            db.query(OrganizationMetaAdsAccount)
            .filter(
                OrganizationMetaAdsAccount.organization_id == org_id,
                OrganizationMetaAdsAccount.account_id == account_id,
            )
            .first()
        )
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported platform '{platform}' (expected 'google' or 'meta')",
        )

    if row is None:
        raise HTTPException(status_code=404, detail="Ad account not found")
    return row


@router.patch(
    "/accounts/{platform}/{account_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def reassign_account_to_facility(
    platform: str,
    account_id: str,
    body: AccountAssignmentBody,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Move an ad account from one facility to another (or clear it).

    The default account-level resolution is what `FacilityResolver`
    reads first; campaign-level overrides (below) take precedence for
    shared accounts.
    """
    row = _resolve_account_row(db, ctx.org_id, platform, account_id)

    # Validate target facility belongs to the org.
    if body.facility_id is not None:
        _facility_or_404(db, ctx.org_id, body.facility_id)

    old_facility_id = row.facility_id
    row.facility_id = body.facility_id

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_UPDATE,
        f"{platform}_ad_account_facility",
        resource_id=str(account_id),
        ip_address=get_client_ip(http_request),
        changes={
            "facility_id": {"old": old_facility_id, "new": body.facility_id},
        },
    )
    db.commit()
    return {
        "platform": platform,
        "account_id": account_id,
        "facility_id": body.facility_id,
    }


# =============================================================================
# Campaign-level overrides
# =============================================================================


@router.post(
    "/campaign-overrides",
    dependencies=[Depends(require_access("banner_only"))],
)
async def create_campaign_override(
    body: CampaignOverrideCreate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Pin one campaign on a shared ad account to a specific facility.

    Use when a single Meta/Google account runs campaigns for multiple
    facilities, partitioned at the campaign level. The
    `FacilityResolver` reads these rows when computing the
    `(default_accounts, override_campaigns)` tuple Phase 3 read paths
    use to scope queries.
    """
    _facility_or_404(db, ctx.org_id, body.facility_id)

    # Reject duplicates instead of relying on the DB unique constraint
    # to surface a 500.
    existing = (
        db.query(FacilityCampaignOverride)
        .filter(
            FacilityCampaignOverride.platform == body.platform,
            FacilityCampaignOverride.account_id == body.account_id,
            FacilityCampaignOverride.campaign_id == body.campaign_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="An override already exists for this campaign — delete the existing override first.",
        )

    override = FacilityCampaignOverride(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        facility_id=body.facility_id,
        platform=body.platform,
        account_id=body.account_id,
        campaign_id=body.campaign_id,
        campaign_name=body.campaign_name,
        is_active=True,
        created_by_user_id=ctx.user.id,
        created_at=datetime.utcnow(),
    )
    db.add(override)
    db.flush()

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_CREATE,
        "facility_campaign_override",
        resource_id=override.id,
        ip_address=get_client_ip(http_request),
        changes={
            "facility_id": body.facility_id,
            "platform": body.platform,
            "account_id": body.account_id,
            "campaign_id": body.campaign_id,
        },
    )
    db.commit()
    db.refresh(override)
    return {
        "id": override.id,
        "facility_id": override.facility_id,
        "platform": override.platform,
        "account_id": override.account_id,
        "campaign_id": override.campaign_id,
        "campaign_name": override.campaign_name,
    }


@router.delete(
    "/campaign-overrides/{override_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def delete_campaign_override(
    override_id: str,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    override = (
        db.query(FacilityCampaignOverride)
        .filter(
            FacilityCampaignOverride.id == override_id,
            FacilityCampaignOverride.organization_id == ctx.org_id,
        )
        .first()
    )
    if override is None:
        raise HTTPException(status_code=404, detail="Override not found")

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_DELETE,
        "facility_campaign_override",
        resource_id=override.id,
        ip_address=get_client_ip(http_request),
        changes={
            "facility_id": override.facility_id,
            "campaign_id": override.campaign_id,
        },
    )
    db.delete(override)
    db.commit()
    return {"status": "deleted", "id": override_id}
