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
from sqlalchemy import func

from app.models.sqlalchemy_models import (
    Facility,
    FacilityCampaignOverride,
    FacilityLeadSourceOverride,
    OrganizationCTMTrackingNumber,
    OrganizationGA4Account,
    OrganizationGoogleAdsAccount,
    OrganizationMember,
    OrganizationMetaAdsAccount,
    OrganizationSalesforceLead,
    User,
    UserFacilityAssignment,
)
from app.services.audit_service import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    get_client_ip,
    log_audit,
)
from app.services.facility_recommendation import compute_recommendations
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


class UserFacilityAssignmentOut(BaseModel):
    id: str
    user_id: int
    facility_id: str
    role: Literal["viewer", "editor", "admin"]
    user_email: Optional[str] = None
    user_full_name: Optional[str] = None
    created_at: datetime
    model_config = {"from_attributes": True}


class UserFacilityAssignmentCreate(BaseModel):
    user_id: int
    role: Literal["viewer", "editor", "admin"]


class UserFacilityAssignmentUpdate(BaseModel):
    role: Literal["viewer", "editor", "admin"]


class LeadSourceOverrideOut(BaseModel):
    id: str
    organization_id: str
    facility_id: str
    source_value: str
    filter_field: Optional[str] = None
    filter_value: Optional[str] = None
    is_active: bool
    created_at: datetime
    model_config = {"from_attributes": True}


class LeadSourceOverrideCreate(BaseModel):
    facility_id: str
    source_value: str = Field(min_length=1, max_length=255)
    filter_field: Optional[str] = Field(default=None, max_length=64)
    filter_value: Optional[str] = Field(default=None, max_length=255)

    @field_validator("filter_value")
    @classmethod
    def _paired_with_field(cls, v, info):
        # Match the DB check constraint: both NULL or both set
        ff = info.data.get("filter_field")
        if (ff is None) != (v is None):
            raise ValueError("filter_field and filter_value must be both set or both null")
        return v


class LeadSourceOverrideUpdate(BaseModel):
    facility_id: Optional[str] = None
    is_active: Optional[bool] = None


# ---- Inventory schemas ----


class GoogleAccountInventory(BaseModel):
    customer_id: str  # stringified BigInteger
    customer_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class MetaAccountInventory(BaseModel):
    account_id: str
    account_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class GA4PropertyInventory(BaseModel):
    property_id: str
    property_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class CTMTrackingNumberInventory(BaseModel):
    ctm_number_id: str         # was ctm_tracking_number_id
    phone_number: str
    formatted_number: Optional[str] = None
    name: Optional[str] = None  # CTM-assigned friendly name (was source_label)
    source_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class SFLeadSourceInventory(BaseModel):
    source_value: str
    lead_count: int  # distinct count of leads with this source
    override_id: Optional[str] = None  # the FacilityLeadSourceOverride row id if mapped
    facility_id: Optional[str] = None  # from override (if mapped)


class InventoryOut(BaseModel):
    google_accounts: List[GoogleAccountInventory]
    meta_accounts: List[MetaAccountInventory]
    ga4_properties: List[GA4PropertyInventory]
    ctm_tracking_numbers: List[CTMTrackingNumberInventory]
    salesforce_lead_sources: List[SFLeadSourceInventory]


# ---- Recommendations schemas ----


class ExistingMatchOut(BaseModel):
    platform: Literal["google", "meta"]
    account_id: str
    account_name: str
    facility_id: str
    facility_name: str
    score: float


class ProposalEvidenceOut(BaseModel):
    platform: Literal["google", "meta"]
    account_id: str
    account_name: str


class NewFacilityProposalOut(BaseModel):
    proposed_name: str
    evidence: List[ProposalEvidenceOut]


class RecommendationsOut(BaseModel):
    existing_matches: List[ExistingMatchOut]
    new_facility_proposals: List[NewFacilityProposalOut]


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

    Returns the SQLAlchemy row (Google, Meta, GA4, or CTM). Raises 404 if
    not found or platform is unrecognized. Accepted platforms: 'google',
    'meta', 'ga4', 'ctm'.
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
    elif platform == "ga4":
        row = (
            db.query(OrganizationGA4Account)
            .filter(
                OrganizationGA4Account.organization_id == org_id,
                OrganizationGA4Account.property_id == account_id,
            )
            .first()
        )
    elif platform == "ctm":
        row = (
            db.query(OrganizationCTMTrackingNumber)
            .filter(
                OrganizationCTMTrackingNumber.organization_id == org_id,
                OrganizationCTMTrackingNumber.ctm_number_id == account_id,
            )
            .first()
        )
    else:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported platform '{platform}' "
                "(expected 'google', 'meta', 'ga4', or 'ctm')"
            ),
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


# =============================================================================
# Section: User-Facility Assignments
# =============================================================================


def _ufa_to_out(row: UserFacilityAssignment, user: Optional[User]) -> UserFacilityAssignmentOut:
    """Hydrate a UFA row + joined User into the response schema."""
    return UserFacilityAssignmentOut(
        id=row.id,
        user_id=row.user_id,
        facility_id=row.facility_id,
        role=row.role,
        user_email=user.email if user is not None else None,
        user_full_name=user.full_name if user is not None else None,
        created_at=row.created_at,
    )


@router.get(
    "/{facility_id}/users",
    response_model=List[UserFacilityAssignmentOut],
)
async def list_facility_users(
    facility_id: str,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> List[UserFacilityAssignmentOut]:
    """List every user-facility assignment for `facility_id`."""
    _facility_or_404(db, ctx.org_id, facility_id)
    rows = (
        db.query(UserFacilityAssignment, User)
        .outerjoin(User, User.id == UserFacilityAssignment.user_id)
        .filter(UserFacilityAssignment.facility_id == facility_id)
        .order_by(UserFacilityAssignment.created_at.asc())
        .all()
    )
    return [_ufa_to_out(ufa, user) for (ufa, user) in rows]


@router.post(
    "/{facility_id}/users",
    response_model=UserFacilityAssignmentOut,
    status_code=201,
    dependencies=[Depends(require_access("banner_only"))],
)
async def create_facility_user_assignment(
    facility_id: str,
    body: UserFacilityAssignmentCreate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> UserFacilityAssignmentOut:
    """Grant a user role-scoped access to `facility_id`.

    The target user must already be an active member of the organization
    (via `organization_members`). Duplicate (user, facility) pairs return
    409 to keep error messaging cleaner than the underlying unique
    constraint violation.
    """
    _facility_or_404(db, ctx.org_id, facility_id)

    # Validate target user belongs to the org.
    member = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.user_id == body.user_id,
            OrganizationMember.status == "active",
        )
        .first()
    )
    if member is None:
        raise HTTPException(
            status_code=404,
            detail="Target user is not an active member of this organization",
        )

    # Duplicate guard — the table has a unique constraint on (user_id,
    # facility_id) but we want a clean 409 instead of a 500/IntegrityError.
    existing = (
        db.query(UserFacilityAssignment)
        .filter(
            UserFacilityAssignment.user_id == body.user_id,
            UserFacilityAssignment.facility_id == facility_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="User is already assigned to this facility — patch the existing assignment instead.",
        )

    now = datetime.utcnow()
    ufa = UserFacilityAssignment(
        id=str(uuid.uuid4()),
        user_id=body.user_id,
        facility_id=facility_id,
        role=body.role,
        assigned_by_user_id=ctx.user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(ufa)
    db.flush()

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_CREATE,
        "user_facility_assignment",
        resource_id=ufa.id,
        ip_address=get_client_ip(http_request),
        changes={
            "user_id": body.user_id,
            "facility_id": facility_id,
            "role": body.role,
        },
    )
    db.commit()
    db.refresh(ufa)

    user = db.query(User).filter(User.id == ufa.user_id).first()
    return _ufa_to_out(ufa, user)


@router.patch(
    "/{facility_id}/users/{assignment_id}",
    response_model=UserFacilityAssignmentOut,
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_facility_user_assignment(
    facility_id: str,
    assignment_id: str,
    body: UserFacilityAssignmentUpdate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> UserFacilityAssignmentOut:
    """Update the role on an existing user-facility assignment."""
    _facility_or_404(db, ctx.org_id, facility_id)

    ufa = (
        db.query(UserFacilityAssignment)
        .filter(
            UserFacilityAssignment.id == assignment_id,
            UserFacilityAssignment.facility_id == facility_id,
        )
        .first()
    )
    if ufa is None:
        raise HTTPException(status_code=404, detail="Assignment not found")

    changes: dict = {}
    if body.role != ufa.role:
        changes["role"] = {"old": ufa.role, "new": body.role}
        ufa.role = body.role

    ufa.updated_at = datetime.utcnow()

    if changes:
        log_audit(
            db,
            ctx.org_id,
            ctx.user.id,
            ACTION_UPDATE,
            "user_facility_assignment",
            resource_id=ufa.id,
            ip_address=get_client_ip(http_request),
            changes=changes,
        )
    db.commit()
    db.refresh(ufa)

    user = db.query(User).filter(User.id == ufa.user_id).first()
    return _ufa_to_out(ufa, user)


@router.delete(
    "/{facility_id}/users/{assignment_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def delete_facility_user_assignment(
    facility_id: str,
    assignment_id: str,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Hard-delete a user-facility assignment.

    The table is a pure join — `ondelete='CASCADE'` from both the user
    and facility FKs makes soft-delete unnecessary.
    """
    _facility_or_404(db, ctx.org_id, facility_id)

    ufa = (
        db.query(UserFacilityAssignment)
        .filter(
            UserFacilityAssignment.id == assignment_id,
            UserFacilityAssignment.facility_id == facility_id,
        )
        .first()
    )
    if ufa is None:
        raise HTTPException(status_code=404, detail="Assignment not found")

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_DELETE,
        "user_facility_assignment",
        resource_id=ufa.id,
        ip_address=get_client_ip(http_request),
        changes={
            "user_id": ufa.user_id,
            "facility_id": ufa.facility_id,
            "role": ufa.role,
        },
    )
    db.delete(ufa)
    db.commit()
    return {"status": "deleted", "id": assignment_id}


# =============================================================================
# Section: Salesforce Lead Source Overrides
# =============================================================================


@router.get(
    "/lead-source-overrides",
    response_model=List[LeadSourceOverrideOut],
)
async def list_lead_source_overrides(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> List[LeadSourceOverrideOut]:
    """List every Salesforce lead-source → facility mapping for the org."""
    rows = (
        db.query(FacilityLeadSourceOverride)
        .filter(FacilityLeadSourceOverride.organization_id == ctx.org_id)
        .order_by(
            FacilityLeadSourceOverride.source_value.asc(),
            FacilityLeadSourceOverride.created_at.desc(),
        )
        .all()
    )
    return [LeadSourceOverrideOut.model_validate(r) for r in rows]


@router.post(
    "/lead-source-overrides",
    response_model=LeadSourceOverrideOut,
    status_code=201,
    dependencies=[Depends(require_access("banner_only"))],
)
async def create_lead_source_override(
    body: LeadSourceOverrideCreate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> LeadSourceOverrideOut:
    """Map an SF `lead_source` value (optionally filtered) to a facility."""
    _facility_or_404(db, ctx.org_id, body.facility_id)

    # Reject duplicates at the route — there is no DB-level unique constraint
    # on (org, source_value, filter_field, filter_value) but conceptually only
    # one row should map a given source+filter pair to a facility.
    dup_q = db.query(FacilityLeadSourceOverride).filter(
        FacilityLeadSourceOverride.organization_id == ctx.org_id,
        FacilityLeadSourceOverride.source_value == body.source_value,
    )
    if body.filter_field is None:
        dup_q = dup_q.filter(FacilityLeadSourceOverride.filter_field.is_(None))
    else:
        dup_q = dup_q.filter(
            FacilityLeadSourceOverride.filter_field == body.filter_field
        )
    if body.filter_value is None:
        dup_q = dup_q.filter(FacilityLeadSourceOverride.filter_value.is_(None))
    else:
        dup_q = dup_q.filter(
            FacilityLeadSourceOverride.filter_value == body.filter_value
        )
    existing = dup_q.first()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="An override for this source already exists",
        )

    now = datetime.utcnow()
    override = FacilityLeadSourceOverride(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        facility_id=body.facility_id,
        source_value=body.source_value,
        filter_field=body.filter_field,
        filter_value=body.filter_value,
        is_active=True,
        created_by_user_id=ctx.user.id,
        created_at=now,
    )
    db.add(override)
    db.flush()

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_CREATE,
        "facility_lead_source_override",
        resource_id=override.id,
        ip_address=get_client_ip(http_request),
        changes={
            "facility_id": body.facility_id,
            "source_value": body.source_value,
            "filter_field": body.filter_field,
            "filter_value": body.filter_value,
        },
    )
    db.commit()
    db.refresh(override)
    return LeadSourceOverrideOut.model_validate(override)


@router.patch(
    "/lead-source-overrides/{override_id}",
    response_model=LeadSourceOverrideOut,
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_lead_source_override(
    override_id: str,
    body: LeadSourceOverrideUpdate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> LeadSourceOverrideOut:
    """Update facility assignment or active flag on an override."""
    override = (
        db.query(FacilityLeadSourceOverride)
        .filter(
            FacilityLeadSourceOverride.id == override_id,
            FacilityLeadSourceOverride.organization_id == ctx.org_id,
        )
        .first()
    )
    if override is None:
        raise HTTPException(status_code=404, detail="Override not found")

    changes: dict = {}
    if body.facility_id is not None and body.facility_id != override.facility_id:
        _facility_or_404(db, ctx.org_id, body.facility_id)
        changes["facility_id"] = {"old": override.facility_id, "new": body.facility_id}
        override.facility_id = body.facility_id

    if body.is_active is not None and body.is_active != override.is_active:
        changes["is_active"] = {"old": override.is_active, "new": body.is_active}
        override.is_active = body.is_active

    if changes:
        log_audit(
            db,
            ctx.org_id,
            ctx.user.id,
            ACTION_UPDATE,
            "facility_lead_source_override",
            resource_id=override.id,
            ip_address=get_client_ip(http_request),
            changes=changes,
        )
    db.commit()
    db.refresh(override)
    return LeadSourceOverrideOut.model_validate(override)


@router.delete(
    "/lead-source-overrides/{override_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def delete_lead_source_override(
    override_id: str,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Hard-delete an SF lead-source → facility mapping."""
    override = (
        db.query(FacilityLeadSourceOverride)
        .filter(
            FacilityLeadSourceOverride.id == override_id,
            FacilityLeadSourceOverride.organization_id == ctx.org_id,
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
        "facility_lead_source_override",
        resource_id=override.id,
        ip_address=get_client_ip(http_request),
        changes={
            "facility_id": override.facility_id,
            "source_value": override.source_value,
        },
    )
    db.delete(override)
    db.commit()
    return {"status": "deleted", "id": override_id}


# =============================================================================
# Section: Inventory
# =============================================================================


@router.get("/inventory", response_model=InventoryOut)
async def get_inventory(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> InventoryOut:
    """Return everything the Settings → Facilities page needs to map.

    Five separate queries — one per attribution source — joined client-side
    in the UI. The SF lead-source query is capped at 200 distinct values to
    keep the response bounded for noisy orgs.
    """
    google_rows = (
        db.query(OrganizationGoogleAdsAccount)
        .filter(OrganizationGoogleAdsAccount.organization_id == ctx.org_id)
        .order_by(OrganizationGoogleAdsAccount.customer_name.asc())
        .all()
    )
    google_accounts = [
        GoogleAccountInventory(
            customer_id=str(r.customer_id),
            customer_name=r.customer_name,
            facility_id=r.facility_id,
            is_active=bool(r.is_active),
        )
        for r in google_rows
    ]

    meta_rows = (
        db.query(OrganizationMetaAdsAccount)
        .filter(OrganizationMetaAdsAccount.organization_id == ctx.org_id)
        .order_by(OrganizationMetaAdsAccount.account_name.asc())
        .all()
    )
    meta_accounts = [
        MetaAccountInventory(
            account_id=r.account_id,
            account_name=r.account_name,
            facility_id=r.facility_id,
            is_active=bool(r.is_active),
        )
        for r in meta_rows
    ]

    ga4_rows = (
        db.query(OrganizationGA4Account)
        .filter(OrganizationGA4Account.organization_id == ctx.org_id)
        .order_by(OrganizationGA4Account.property_name.asc())
        .all()
    )
    ga4_properties = [
        GA4PropertyInventory(
            property_id=r.property_id,
            property_name=r.property_name,
            facility_id=r.facility_id,
            is_active=bool(r.is_active),
        )
        for r in ga4_rows
    ]

    ctm_rows = (
        db.query(OrganizationCTMTrackingNumber)
        .filter(
            OrganizationCTMTrackingNumber.organization_id == ctx.org_id,
            OrganizationCTMTrackingNumber.is_active == True,  # noqa: E712
        )
        .order_by(OrganizationCTMTrackingNumber.name.asc())
        .all()
    )
    ctm_tracking_numbers = [
        CTMTrackingNumberInventory(
            ctm_number_id=r.ctm_number_id,
            phone_number=r.phone_number,
            formatted_number=r.formatted_number,
            name=r.name,
            source_name=r.source_name,
            facility_id=r.facility_id,
            is_active=bool(r.is_active),
        )
        for r in ctm_rows
    ]

    # SF lead sources — group-by lead_source with a 200-row cap so a noisy
    # org with thousands of distinct sources doesn't kill the request. Then
    # second-pass lookup against FacilityLeadSourceOverride to attach the
    # override + facility (if mapped).
    source_count_rows = (
        db.query(
            OrganizationSalesforceLead.lead_source,
            func.count(OrganizationSalesforceLead.id),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == ctx.org_id,
            OrganizationSalesforceLead.lead_source.isnot(None),
        )
        .group_by(OrganizationSalesforceLead.lead_source)
        .order_by(func.count(OrganizationSalesforceLead.id).desc())
        .limit(200)
        .all()
    )

    override_rows = (
        db.query(FacilityLeadSourceOverride)
        .filter(FacilityLeadSourceOverride.organization_id == ctx.org_id)
        .all()
    )
    # Index by source_value — multiple overrides may exist for the same
    # source if they differ by filter_field/filter_value, but the inventory
    # endpoint surfaces "is this source mapped at all?" so we take the first.
    override_by_source: dict[str, FacilityLeadSourceOverride] = {}
    for o in override_rows:
        override_by_source.setdefault(o.source_value, o)

    salesforce_lead_sources: List[SFLeadSourceInventory] = []
    for source_value, lead_count in source_count_rows:
        override = override_by_source.get(source_value)
        salesforce_lead_sources.append(
            SFLeadSourceInventory(
                source_value=source_value,
                lead_count=int(lead_count or 0),
                override_id=override.id if override is not None else None,
                facility_id=override.facility_id if override is not None else None,
            )
        )

    return InventoryOut(
        google_accounts=google_accounts,
        meta_accounts=meta_accounts,
        ga4_properties=ga4_properties,
        ctm_tracking_numbers=ctm_tracking_numbers,
        salesforce_lead_sources=salesforce_lead_sources,
    )


# =============================================================================
# Section: Recommendations
# =============================================================================


@router.get("/recommendations", response_model=RecommendationsOut)
async def get_recommendations(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> RecommendationsOut:
    """Suggest facility mappings for unmapped Google + Meta ad accounts.

    Two outputs:
      - `existing_matches`: each unmapped account's best fuzzy match to an
        existing facility (when score >= 0.85).
      - `new_facility_proposals`: clusters of unmapped accounts with a
        shared normalized stem and no existing-facility match — the
        operator should probably create a facility for each cluster.
    """
    payload = compute_recommendations(db, ctx.org_id)
    return RecommendationsOut.model_validate(payload)
