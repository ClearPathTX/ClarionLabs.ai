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
from collections import defaultdict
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
    CallLevelData,
    CtmSourceFacilityMapping,
    Facility,
    FacilityCampaignOverride,
    FacilityLeadSourceOverride,
    FacilityRecommendationDismissal,
    GoogleAdsCampaign,
    MetaAdsCampaign,
    OrganizationCTMTrackingNumber,
    OrganizationGA4Account,
    OrganizationGoogleAdsAccount,
    OrganizationMember,
    OrganizationMetaAdsAccount,
    OrganizationMetaLead,
    OrganizationMetaPage,
    OrganizationSalesforceLead,
    OrganizationSalesforceOpportunity,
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


class CTMSourceMappingBody(BaseModel):
    """Set or clear a `(org, tracking_source) → facility` mapping."""
    facility_id: Optional[str] = None  # NULL clears the mapping


# ---- Inventory schemas ----


class GoogleAccountInventory(BaseModel):
    customer_id: str  # stringified BigInteger
    customer_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool
    # Distinct facility_ids reached via per-campaign overrides on this account.
    # Empty when no campaigns are split.
    derived_facility_ids: List[str] = []
    # 'none'    — every campaign inherits facility_id
    # 'partial' — some campaigns have overrides
    # 'full'    — every campaign with a row has an override (no inheritance happens)
    split_status: Literal["none", "partial", "full"] = "none"


class MetaAccountInventory(BaseModel):
    account_id: str
    account_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool
    derived_facility_ids: List[str] = []
    split_status: Literal["none", "partial", "full"] = "none"


class GA4PropertyInventory(BaseModel):
    property_id: str
    property_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class CTMTrackingNumberInventory(BaseModel):
    """One row per distinct `tracking_source` in call_level_data.

    The CTM section now keys on tracking source labels (what an operator
    typed in CTM) rather than synced tracking-number rows. The phone number
    on each row is the most-recently-seen number for that source — useful
    context but not the row's identity.
    """
    tracking_source: str
    sample_phone: Optional[str] = None  # most-recent tracking_number for this source
    call_count: int = 0
    last_call_at: Optional[datetime] = None
    # Mapping store
    mapping_id: Optional[str] = None
    facility_id: Optional[str] = None


class SFLeadSourceInventory(BaseModel):
    source_value: str
    # Combined volume across Salesforce leads + opportunities. Mapping
    # this row routes BOTH objects' attribution to the chosen facility.
    lead_count: int
    opportunity_count: int = 0
    # Origin flags so the UI can render an "opps-only" badge when needed
    # (e.g. "Purchased List" is opps-only on the internal org).
    in_leads: bool = False
    in_opportunities: bool = False
    override_id: Optional[str] = None  # the FacilityLeadSourceOverride row id if mapped
    facility_id: Optional[str] = None  # from override (if mapped)


class MetaPageInventory(BaseModel):
    page_id: str
    page_name: Optional[str] = None
    facility_id: Optional[str] = None
    is_active: bool


class InventoryOut(BaseModel):
    google_accounts: List[GoogleAccountInventory]
    meta_accounts: List[MetaAccountInventory]
    meta_pages: List[MetaPageInventory]
    ga4_properties: List[GA4PropertyInventory]
    ctm_tracking_numbers: List[CTMTrackingNumberInventory]
    salesforce_lead_sources: List[SFLeadSourceInventory]


# ---- Recommendations schemas ----


class ExistingMatchOut(BaseModel):
    # 'meta_page' replaced the deprecated 'meta' (ad-account) signal for
    # new recommendations; 'meta' is still accepted for legacy entries.
    platform: Literal["google", "meta", "meta_page"]
    account_id: str
    account_name: str
    facility_id: str
    facility_name: str
    score: float


class ProposalEvidenceOut(BaseModel):
    platform: Literal["google", "meta", "meta_page"]
    account_id: str
    account_name: str


class NewFacilityProposalOut(BaseModel):
    proposed_name: str
    evidence: List[ProposalEvidenceOut]


class RecommendationsOut(BaseModel):
    existing_matches: List[ExistingMatchOut]
    new_facility_proposals: List[NewFacilityProposalOut]


class DismissExistingMatchBody(BaseModel):
    platform: Literal["google", "meta", "meta_page"]
    account_id: str = Field(min_length=1, max_length=64)
    facility_id: str = Field(min_length=1, max_length=36)


class DismissNewProposalBody(BaseModel):
    proposed_name: str = Field(min_length=1, max_length=255)
    # When provided, only dismisses the proposal for this one account in the
    # cluster. When NULL, dismisses the entire proposed_name across all
    # evidence — useful for "we never want a 'Brand Search' facility."
    platform: Optional[Literal["google", "meta", "meta_page"]] = None
    account_id: Optional[str] = Field(default=None, max_length=64)

    @field_validator("account_id")
    @classmethod
    def _account_pair(cls, v, info):
        # If platform is supplied account_id must be too, and vice versa.
        platform = info.data.get("platform")
        if (platform is None) != (v is None or v == ""):
            raise ValueError(
                "platform and account_id must be provided together or both omitted"
            )
        return v or None


class AcceptProposalEvidenceBody(BaseModel):
    platform: Literal["google", "meta", "meta_page"]
    account_id: str = Field(min_length=1, max_length=64)


class AcceptNewProposalBody(BaseModel):
    """Create a facility from a proposal and stamp the evidence accounts."""
    proposed_name: str = Field(min_length=1, max_length=255)
    evidence: List[AcceptProposalEvidenceBody] = Field(min_length=1)


class AcceptNewProposalResult(BaseModel):
    facility: FacilityOut
    assigned: List[AcceptProposalEvidenceBody]
    skipped: List[dict]  # {platform, account_id, reason}
    # Count of OrganizationMetaAdsAccount rows that were ALSO stamped to the
    # new facility because they were linked (via leads) to a meta_page in
    # `assigned`. Operator didn't have to map them explicitly.
    derived_meta_account_assignments: int = 0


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
        .order_by(Facility.name.asc())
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
        changes={"name": fac.name, "slug": fac.slug},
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
        changes["is_active"] = {"old": fac.is_active, "new": body.is_active}
        fac.is_active = body.is_active
        # Archive timestamp tracks the transition into the inactive
        # state for the audit trail.
        if not body.is_active:
            fac.archived_at = datetime.utcnow()
        else:
            fac.archived_at = None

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
    reassign_to: Optional[str] = None,
):
    """Soft-archive a facility, optionally re-homing its dependent rows.

    Hard delete is not supported — facility_id is referenced by leads,
    opportunities, ad accounts, call records, and overrides. Archiving
    flips `is_active=false` and stamps `archived_at`; the row stays in
    the table so historical data still resolves.

    Query params:
      - `reassign_to`: target facility id. When omitted, dependent rows
        get `facility_id = NULL` (= org-attributed) and resurface in the
        recommendation candidate pool so the operator can re-bucket later.
    """
    fac = _facility_or_404(db, ctx.org_id, facility_id)
    if not fac.is_active:
        return {"status": "already_archived", "facility_id": fac.id}

    # Resolve the reassignment target — same-org, active, not the
    # facility being archived.
    target_id: Optional[str] = None
    if reassign_to:
        target = _facility_or_404(db, ctx.org_id, reassign_to)
        if target.id == fac.id:
            raise HTTPException(
                status_code=400,
                detail="reassign_to cannot be the facility being archived.",
            )
        if not target.is_active:
            raise HTTPException(
                status_code=400,
                detail="reassign_to must be an active facility.",
            )
        target_id = target.id

    moved_counts: dict[str, int] = {}
    # Always re-attribute dependents. When target_id is None they become
    # org-attributed (facility_id IS NULL); when set, they move to the
    # target facility. Tables with NOT NULL facility_id (overrides,
    # ctm-source mappings, user assignments) must be DELETEd when there's
    # no target.
    nullable_tables = [
        (OrganizationGoogleAdsAccount, "google_accounts"),
        (OrganizationMetaAdsAccount, "meta_accounts"),
        (OrganizationMetaPage, "meta_pages"),
        (OrganizationGA4Account, "ga4_properties"),
        (OrganizationCTMTrackingNumber, "ctm_tracking_numbers"),
    ]
    for model, label in nullable_tables:
        moved_counts[label] = (
            db.query(model)
            .filter(
                model.organization_id == ctx.org_id,
                model.facility_id == fac.id,
            )
            .update({"facility_id": target_id}, synchronize_session=False)
        )

    if target_id is not None:
        moved_counts["campaign_overrides"] = (
            db.query(FacilityCampaignOverride)
            .filter(
                FacilityCampaignOverride.organization_id == ctx.org_id,
                FacilityCampaignOverride.facility_id == fac.id,
            )
            .update({"facility_id": target_id}, synchronize_session=False)
        )
        moved_counts["lead_source_overrides"] = (
            db.query(FacilityLeadSourceOverride)
            .filter(
                FacilityLeadSourceOverride.organization_id == ctx.org_id,
                FacilityLeadSourceOverride.facility_id == fac.id,
            )
            .update({"facility_id": target_id}, synchronize_session=False)
        )
        moved_counts["ctm_source_mappings"] = (
            db.query(CtmSourceFacilityMapping)
            .filter(
                CtmSourceFacilityMapping.organization_id == ctx.org_id,
                CtmSourceFacilityMapping.facility_id == fac.id,
            )
            .update({"facility_id": target_id}, synchronize_session=False)
        )
    else:
        # NOT NULL facility_id — delete instead of null.
        moved_counts["campaign_overrides_removed"] = (
            db.query(FacilityCampaignOverride)
            .filter(
                FacilityCampaignOverride.organization_id == ctx.org_id,
                FacilityCampaignOverride.facility_id == fac.id,
            )
            .delete(synchronize_session=False)
        )
        moved_counts["lead_source_overrides_removed"] = (
            db.query(FacilityLeadSourceOverride)
            .filter(
                FacilityLeadSourceOverride.organization_id == ctx.org_id,
                FacilityLeadSourceOverride.facility_id == fac.id,
            )
            .delete(synchronize_session=False)
        )
        moved_counts["ctm_source_mappings_removed"] = (
            db.query(CtmSourceFacilityMapping)
            .filter(
                CtmSourceFacilityMapping.organization_id == ctx.org_id,
                CtmSourceFacilityMapping.facility_id == fac.id,
            )
            .delete(synchronize_session=False)
        )

    # User-facility assignments: always delete on archive. The archived
    # facility no longer needs per-user roles, and moving them to the
    # new facility could over-grant access.
    moved_counts["user_assignments_removed"] = (
        db.query(UserFacilityAssignment)
        .filter(UserFacilityAssignment.facility_id == fac.id)
        .delete(synchronize_session=False)
    )

    fac.is_active = False
    fac.archived_at = datetime.utcnow()
    fac.updated_at = datetime.utcnow()

    audit_changes: dict = {
        "name": fac.name,
        "archived_at": fac.archived_at.isoformat(),
        "reassigned_to": target_id,  # None = org-attributed (unmapped)
        "moved_counts": moved_counts,
    }

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_DELETE,
        "facility",
        resource_id=fac.id,
        ip_address=get_client_ip(http_request),
        changes=audit_changes,
    )
    db.commit()
    return {
        "status": "archived",
        "facility_id": fac.id,
        "reassigned_to": target_id,
        "moved_counts": moved_counts,
    }


# =============================================================================
# Account assignment
# =============================================================================


def _resolve_account_row(
    db: Session, org_id: str, platform: str, account_id: str
):
    """Look up the ad account row for `(org, platform, account_id)`.

    Returns the SQLAlchemy row (Google, Meta, GA4, or CTM). Raises 404 if
    not found or platform is unrecognized. Accepted platforms: 'google',
    'meta', 'meta_page', 'ga4', 'ctm'.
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
    elif platform == "meta_page":
        row = (
            db.query(OrganizationMetaPage)
            .filter(
                OrganizationMetaPage.organization_id == org_id,
                OrganizationMetaPage.page_id == account_id,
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
                "(expected 'google', 'meta', 'meta_page', 'ga4', or 'ctm')"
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


class AccountCampaignRow(BaseModel):
    """One row in the new account-campaign splitter UI."""
    campaign_id: str
    campaign_name: Optional[str] = None
    status: Optional[str] = None              # raw platform status (e.g. ACTIVE, PAUSED)
    # Override fields (NULL when this campaign has no override row yet).
    override_id: Optional[str] = None
    facility_id: Optional[str] = None


class AccountCampaignsOut(BaseModel):
    platform: Literal["google", "meta"]
    account_id: str
    account_facility_id: Optional[str] = None  # the default facility for the account itself
    campaigns: List[AccountCampaignRow]


@router.get(
    "/accounts/{platform}/{account_id}/campaigns",
    response_model=AccountCampaignsOut,
)
async def list_account_campaigns(
    platform: str,
    account_id: str,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> AccountCampaignsOut:
    """List every campaign on a shared ad account with its current
    facility override (if any).

    Feeds the new "Split account by campaign" panel — replaces the prior
    blind-typed campaign_id form with a discoverable list of the account's
    real campaigns.
    """
    if platform not in ("google", "meta"):
        raise HTTPException(
            status_code=400,
            detail="platform must be 'google' or 'meta' (only ad-account platforms support campaign-level splits).",
        )

    # Verify the account exists in this org + fetch its default facility.
    account_row = _resolve_account_row(db, ctx.org_id, platform, account_id)
    account_facility_id = getattr(account_row, "facility_id", None)

    # Pull campaigns from the platform table.
    if platform == "meta":
        rows = (
            db.query(
                MetaAdsCampaign.campaign_id,
                MetaAdsCampaign.name,
                func.coalesce(MetaAdsCampaign.effective_status, MetaAdsCampaign.status),
            )
            .filter(
                MetaAdsCampaign.organization_id == ctx.org_id,
                MetaAdsCampaign.account_id == account_id,
            )
            .order_by(MetaAdsCampaign.name.asc())
            .all()
        )
        campaigns = [
            (str(r[0]), r[1], r[2]) for r in rows
        ]
    else:
        # Google customer_id is BigInteger; route param is a string.
        try:
            customer_id_int = int(account_id)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Google account_id must be an integer customer_id",
            )
        rows = (
            db.query(
                GoogleAdsCampaign.campaign_id,
                GoogleAdsCampaign.campaign_name,
                func.coalesce(GoogleAdsCampaign.serving_status, GoogleAdsCampaign.campaign_status),
            )
            .filter(
                GoogleAdsCampaign.organization_id == ctx.org_id,
                GoogleAdsCampaign.customer_id == customer_id_int,
            )
            .order_by(GoogleAdsCampaign.campaign_name.asc())
            .all()
        )
        campaigns = [
            (str(r[0]), r[1], r[2]) for r in rows
        ]

    # Lookup any existing overrides for this (platform, account_id) so the
    # UI can render the current facility on each row.
    override_rows = (
        db.query(FacilityCampaignOverride)
        .filter(
            FacilityCampaignOverride.organization_id == ctx.org_id,
            FacilityCampaignOverride.platform == platform,
            FacilityCampaignOverride.account_id == account_id,
        )
        .all()
    )
    overrides_by_campaign: dict[str, FacilityCampaignOverride] = {
        o.campaign_id: o for o in override_rows
    }

    out_rows: List[AccountCampaignRow] = []
    for campaign_id, name, status in campaigns:
        ov = overrides_by_campaign.get(campaign_id)
        out_rows.append(
            AccountCampaignRow(
                campaign_id=campaign_id,
                campaign_name=name,
                status=status,
                override_id=ov.id if ov else None,
                facility_id=ov.facility_id if ov else None,
            )
        )

    # Surface overrides that exist for campaigns NOT in the platform table
    # (e.g. campaigns that were deleted upstream). Keeps them deletable.
    listed_ids = {c.campaign_id for c in out_rows}
    for ov in override_rows:
        if ov.campaign_id not in listed_ids:
            out_rows.append(
                AccountCampaignRow(
                    campaign_id=ov.campaign_id,
                    campaign_name=ov.campaign_name,
                    status="UNKNOWN",
                    override_id=ov.id,
                    facility_id=ov.facility_id,
                )
            )

    return AccountCampaignsOut(
        platform=platform,  # type: ignore[arg-type]
        account_id=account_id,
        account_facility_id=account_facility_id,
        campaigns=out_rows,
    )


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
# CTM source → facility mappings (Epic 12 Phase 8a follow-up)
# =============================================================================


@router.put(
    "/ctm-sources/{tracking_source:path}/facility",
    dependencies=[Depends(require_access("banner_only"))],
)
async def set_ctm_source_mapping(
    tracking_source: str,
    body: CTMSourceMappingBody,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Set or clear a `(org, tracking_source) → facility` mapping.

    URL-encoded tracking_source supports spaces and punctuation in CTM
    source labels ("Google Ads - Click to Call", "Maple Moon Website").
    Pass `facility_id=null` in the body to clear the mapping.
    """
    if not tracking_source.strip():
        raise HTTPException(status_code=400, detail="tracking_source is required.")

    existing = (
        db.query(CtmSourceFacilityMapping)
        .filter(
            CtmSourceFacilityMapping.organization_id == ctx.org_id,
            CtmSourceFacilityMapping.tracking_source == tracking_source,
        )
        .first()
    )

    if body.facility_id is None:
        # Clear mapping
        if existing is None:
            return {"status": "no_mapping", "tracking_source": tracking_source}
        log_audit(
            db,
            ctx.org_id,
            ctx.user.id,
            ACTION_DELETE,
            "ctm_source_facility_mapping",
            resource_id=existing.id,
            ip_address=get_client_ip(http_request),
            changes={"tracking_source": tracking_source},
        )
        db.delete(existing)
        db.commit()
        return {"status": "cleared", "tracking_source": tracking_source}

    # Validate the target facility belongs to this org.
    _facility_or_404(db, ctx.org_id, body.facility_id)

    now = datetime.utcnow()
    if existing is None:
        mapping = CtmSourceFacilityMapping(
            id=str(uuid.uuid4()),
            organization_id=ctx.org_id,
            tracking_source=tracking_source,
            facility_id=body.facility_id,
            created_by_user_id=ctx.user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(mapping)
        action = ACTION_CREATE
    else:
        existing.facility_id = body.facility_id
        existing.updated_at = now
        mapping = existing
        action = ACTION_UPDATE

    db.flush()
    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        action,
        "ctm_source_facility_mapping",
        resource_id=mapping.id,
        ip_address=get_client_ip(http_request),
        changes={
            "tracking_source": tracking_source,
            "facility_id": body.facility_id,
        },
    )
    db.commit()
    db.refresh(mapping)
    return {
        "status": "set",
        "id": mapping.id,
        "tracking_source": mapping.tracking_source,
        "facility_id": mapping.facility_id,
    }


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
    # Per-account split metadata used to drive the "Split (N facilities)"
    # badge in the workbench. Three small aggregates over this org.
    override_rows = (
        db.query(
            FacilityCampaignOverride.platform,
            FacilityCampaignOverride.account_id,
            FacilityCampaignOverride.facility_id,
            FacilityCampaignOverride.campaign_id,
        )
        .filter(FacilityCampaignOverride.organization_id == ctx.org_id)
        .all()
    )
    # platform → account_id → set[facility_id]
    derived_by_account: dict[str, dict[str, set[str]]] = {
        "google": defaultdict(set),
        "meta": defaultdict(set),
    }
    # platform → account_id → set[campaign_id]
    overridden_by_account: dict[str, dict[str, set[str]]] = {
        "google": defaultdict(set),
        "meta": defaultdict(set),
    }
    for plat, acct_id, fac_id, camp_id in override_rows:
        if plat in derived_by_account:
            derived_by_account[plat][acct_id].add(fac_id)
            overridden_by_account[plat][acct_id].add(camp_id)

    # Total campaigns per Google customer.
    google_campaign_totals: dict[str, int] = {
        str(cust_id): int(total)
        for cust_id, total in (
            db.query(
                GoogleAdsCampaign.customer_id,
                func.count(GoogleAdsCampaign.campaign_id),
            )
            .filter(GoogleAdsCampaign.organization_id == ctx.org_id)
            .group_by(GoogleAdsCampaign.customer_id)
            .all()
        )
    }
    # Total campaigns per Meta account.
    meta_campaign_totals: dict[str, int] = {
        acct: int(total)
        for acct, total in (
            db.query(
                MetaAdsCampaign.account_id,
                func.count(MetaAdsCampaign.campaign_id),
            )
            .filter(MetaAdsCampaign.organization_id == ctx.org_id)
            .group_by(MetaAdsCampaign.account_id)
            .all()
        )
    }

    def _split_status(
        platform: str, account_id: str, total_campaigns: int
    ) -> tuple[List[str], str]:
        derived = sorted(derived_by_account[platform].get(account_id, set()))
        overridden = len(overridden_by_account[platform].get(account_id, set()))
        if overridden == 0:
            return derived, "none"
        if total_campaigns > 0 and overridden >= total_campaigns:
            return derived, "full"
        return derived, "partial"

    google_rows = (
        db.query(OrganizationGoogleAdsAccount)
        .filter(OrganizationGoogleAdsAccount.organization_id == ctx.org_id)
        .order_by(OrganizationGoogleAdsAccount.customer_name.asc())
        .all()
    )
    google_accounts: List[GoogleAccountInventory] = []
    for r in google_rows:
        cid = str(r.customer_id)
        total = google_campaign_totals.get(cid, 0)
        derived, status = _split_status("google", cid, total)
        google_accounts.append(
            GoogleAccountInventory(
                customer_id=cid,
                customer_name=r.customer_name,
                facility_id=r.facility_id,
                is_active=bool(r.is_active),
                derived_facility_ids=derived,
                split_status=status,  # type: ignore[arg-type]
            )
        )

    meta_rows = (
        db.query(OrganizationMetaAdsAccount)
        .filter(OrganizationMetaAdsAccount.organization_id == ctx.org_id)
        .order_by(OrganizationMetaAdsAccount.account_name.asc())
        .all()
    )
    meta_accounts: List[MetaAccountInventory] = []
    for r in meta_rows:
        total = meta_campaign_totals.get(r.account_id, 0)
        derived, status = _split_status("meta", r.account_id, total)
        meta_accounts.append(
            MetaAccountInventory(
                account_id=r.account_id,
                account_name=r.account_name,
                facility_id=r.facility_id,
                is_active=bool(r.is_active),
                derived_facility_ids=derived,
                split_status=status,  # type: ignore[arg-type]
            )
        )

    meta_page_rows = (
        db.query(OrganizationMetaPage)
        .filter(OrganizationMetaPage.organization_id == ctx.org_id)
        .order_by(OrganizationMetaPage.page_name.asc())
        .all()
    )
    meta_pages = [
        MetaPageInventory(
            page_id=r.page_id,
            page_name=r.page_name,
            facility_id=r.facility_id,
            is_active=bool(r.is_active),
        )
        for r in meta_page_rows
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

    # CTM section is now sourced from call_level_data: every distinct
    # tracking_source the org has received calls on is surfaced as a row,
    # with the mapping store keyed by (org, tracking_source). The
    # representative phone number per source is the most recent one
    # observed — included as context, not as the row's identity.
    #
    # Sub-query pattern: one aggregate row per tracking_source plus a
    # DISTINCT ON to grab the most-recent tracking_number per source.
    cld_aggregates = (
        db.query(
            CallLevelData.tracking_source.label("tracking_source"),
            func.count(CallLevelData.call_id).label("call_count"),
            func.max(CallLevelData.call_datetime).label("last_call_at"),
        )
        .filter(
            CallLevelData.organization_id == ctx.org_id,
            CallLevelData.tracking_source.isnot(None),
            CallLevelData.tracking_source != "",
        )
        .group_by(CallLevelData.tracking_source)
        .order_by(func.count(CallLevelData.call_id).desc())
        .all()
    )

    # Most-recent tracking_number per tracking_source — DISTINCT ON keeps
    # one row per source ordered by call_datetime desc.
    sample_phone_rows = (
        db.query(
            CallLevelData.tracking_source,
            CallLevelData.tracking_number,
        )
        .filter(
            CallLevelData.organization_id == ctx.org_id,
            CallLevelData.tracking_source.isnot(None),
            CallLevelData.tracking_source != "",
            CallLevelData.tracking_number.isnot(None),
            CallLevelData.tracking_number != "",
        )
        .distinct(CallLevelData.tracking_source)
        .order_by(
            CallLevelData.tracking_source,
            CallLevelData.call_datetime.desc(),
        )
        .all()
    )
    sample_phone_by_source: dict[str, str] = {
        ts: tn for ts, tn in sample_phone_rows if ts
    }

    ctm_mappings = (
        db.query(CtmSourceFacilityMapping)
        .filter(CtmSourceFacilityMapping.organization_id == ctx.org_id)
        .all()
    )
    mapping_by_source: dict[str, CtmSourceFacilityMapping] = {
        m.tracking_source: m for m in ctm_mappings
    }

    ctm_tracking_numbers: List[CTMTrackingNumberInventory] = []
    seen_sources: set[str] = set()
    for ts, call_count, last_call_at in cld_aggregates:
        if not ts:
            continue
        m = mapping_by_source.get(ts)
        ctm_tracking_numbers.append(
            CTMTrackingNumberInventory(
                tracking_source=ts,
                sample_phone=sample_phone_by_source.get(ts),
                call_count=int(call_count or 0),
                last_call_at=last_call_at,
                mapping_id=m.id if m else None,
                facility_id=m.facility_id if m else None,
            )
        )
        seen_sources.add(ts)

    # Mappings whose tracking_source has no calls yet still need to be
    # surfaced so the operator can manage them.
    for ts, m in mapping_by_source.items():
        if ts in seen_sources:
            continue
        ctm_tracking_numbers.append(
            CTMTrackingNumberInventory(
                tracking_source=ts,
                sample_phone=None,
                call_count=0,
                last_call_at=None,
                mapping_id=m.id,
                facility_id=m.facility_id,
            )
        )

    # SF sources — combined from organization_salesforce_leads AND
    # organization_salesforce_opportunities. Mapping a source routes BOTH
    # objects' attribution; the UI surfaces opp-only rows with a badge so
    # the operator knows the data origin.
    lead_count_rows = (
        db.query(
            OrganizationSalesforceLead.lead_source,
            func.count(OrganizationSalesforceLead.id),
        )
        .filter(
            OrganizationSalesforceLead.organization_id == ctx.org_id,
            OrganizationSalesforceLead.lead_source.isnot(None),
            OrganizationSalesforceLead.lead_source != "",
        )
        .group_by(OrganizationSalesforceLead.lead_source)
        .all()
    )
    opp_count_rows = (
        db.query(
            OrganizationSalesforceOpportunity.lead_source,
            func.count(OrganizationSalesforceOpportunity.id),
        )
        .filter(
            OrganizationSalesforceOpportunity.organization_id == ctx.org_id,
            OrganizationSalesforceOpportunity.lead_source.isnot(None),
            OrganizationSalesforceOpportunity.lead_source != "",
        )
        .group_by(OrganizationSalesforceOpportunity.lead_source)
        .all()
    )

    # Build a unified source map keyed by source_value.
    combined: dict[str, dict] = {}
    for source_value, n in lead_count_rows:
        if not source_value:
            continue
        combined.setdefault(source_value, {"leads": 0, "opps": 0})
        combined[source_value]["leads"] = int(n or 0)
    for source_value, n in opp_count_rows:
        if not source_value:
            continue
        combined.setdefault(source_value, {"leads": 0, "opps": 0})
        combined[source_value]["opps"] = int(n or 0)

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

    # Sort by combined volume (leads + opps) desc, cap at 200 for noisy orgs.
    sorted_sources = sorted(
        combined.items(),
        key=lambda kv: -(kv[1]["leads"] + kv[1]["opps"]),
    )[:200]

    salesforce_lead_sources: List[SFLeadSourceInventory] = []
    for source_value, counts in sorted_sources:
        override = override_by_source.get(source_value)
        salesforce_lead_sources.append(
            SFLeadSourceInventory(
                source_value=source_value,
                lead_count=counts["leads"],
                opportunity_count=counts["opps"],
                in_leads=counts["leads"] > 0,
                in_opportunities=counts["opps"] > 0,
                override_id=override.id if override is not None else None,
                facility_id=override.facility_id if override is not None else None,
            )
        )

    return InventoryOut(
        google_accounts=google_accounts,
        meta_accounts=meta_accounts,
        meta_pages=meta_pages,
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


@router.post(
    "/recommendations/dismiss/existing-match",
    dependencies=[Depends(require_access("banner_only"))],
)
async def dismiss_existing_match(
    body: DismissExistingMatchBody,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Reject a "this account looks like <facility>" suggestion.

    Idempotent — the unique index on (org, kind, platform, account_id,
    facility_id, …) silently absorbs duplicate rejects.
    """
    # Validate the facility exists in this org.
    _facility_or_404(db, ctx.org_id, body.facility_id)

    existing = (
        db.query(FacilityRecommendationDismissal)
        .filter(
            FacilityRecommendationDismissal.organization_id == ctx.org_id,
            FacilityRecommendationDismissal.kind == "existing_match",
            FacilityRecommendationDismissal.platform == body.platform,
            FacilityRecommendationDismissal.account_id == body.account_id,
            FacilityRecommendationDismissal.facility_id == body.facility_id,
        )
        .first()
    )
    if existing is None:
        db.add(
            FacilityRecommendationDismissal(
                id=str(uuid.uuid4()),
                organization_id=ctx.org_id,
                kind="existing_match",
                platform=body.platform,
                account_id=body.account_id,
                facility_id=body.facility_id,
                dismissed_by_user_id=ctx.user.id,
                dismissed_at=datetime.utcnow(),
            )
        )
        log_audit(
            db,
            ctx.org_id,
            ctx.user.id,
            ACTION_CREATE,
            "facility_recommendation_dismissal",
            resource_id=f"{body.platform}:{body.account_id}",
            ip_address=get_client_ip(http_request),
            changes={
                "kind": "existing_match",
                "facility_id": body.facility_id,
            },
        )
        db.commit()
    return {"dismissed": True}


@router.post(
    "/recommendations/dismiss/new-proposal",
    dependencies=[Depends(require_access("banner_only"))],
)
async def dismiss_new_proposal(
    body: DismissNewProposalBody,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Reject a "create a new facility named X" suggestion.

    Scoped variant: pass platform + account_id to drop a single account
    from the cluster's evidence without killing the proposal.
    Global variant: omit both to dismiss the proposed_name entirely.
    """
    q = db.query(FacilityRecommendationDismissal).filter(
        FacilityRecommendationDismissal.organization_id == ctx.org_id,
        FacilityRecommendationDismissal.kind == "new_proposal",
        FacilityRecommendationDismissal.proposed_name == body.proposed_name,
    )
    if body.account_id is None:
        q = q.filter(
            FacilityRecommendationDismissal.platform.is_(None),
            FacilityRecommendationDismissal.account_id.is_(None),
        )
    else:
        q = q.filter(
            FacilityRecommendationDismissal.platform == body.platform,
            FacilityRecommendationDismissal.account_id == body.account_id,
        )

    if q.first() is None:
        db.add(
            FacilityRecommendationDismissal(
                id=str(uuid.uuid4()),
                organization_id=ctx.org_id,
                kind="new_proposal",
                platform=body.platform,
                account_id=body.account_id,
                proposed_name=body.proposed_name,
                dismissed_by_user_id=ctx.user.id,
                dismissed_at=datetime.utcnow(),
            )
        )
        log_audit(
            db,
            ctx.org_id,
            ctx.user.id,
            ACTION_CREATE,
            "facility_recommendation_dismissal",
            resource_id=body.proposed_name,
            ip_address=get_client_ip(http_request),
            changes={
                "kind": "new_proposal",
                "platform": body.platform,
                "account_id": body.account_id,
            },
        )
        db.commit()
    return {"dismissed": True}


@router.post(
    "/recommendations/accept",
    response_model=AcceptNewProposalResult,
    dependencies=[Depends(require_access("banner_only"))],
)
async def accept_new_proposal(
    body: AcceptNewProposalBody,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
) -> AcceptNewProposalResult:
    """Create a facility from a recommendation and stamp the evidence accounts.

    Phase-6 tier cap applies (raises 402 on overage). Each evidence
    account is reassigned only if it still belongs to the org and is
    currently unmapped or sitting on the default facility — accounts
    already pinned to a specific facility are skipped so we never silently
    overwrite a manual assignment.
    """
    name = body.proposed_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="proposed_name required")

    # Tier cap check (re-uses Phase 6's existing 402 path).
    check_can_add_facility(db, ctx.organization)

    slug = _slugify(name)
    _ensure_unique_slug(db, ctx.org_id, slug)

    now = datetime.utcnow()
    fac = Facility(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
        name=name,
        slug=slug,
        is_active=True,
        created_by_user_id=ctx.user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(fac)
    db.flush()

    assigned: list[AcceptProposalEvidenceBody] = []
    skipped: list[dict] = []
    # Track meta_page IDs we stamped so we can derive their ad accounts after
    # the main loop. Keyed by Facebook page_id.
    stamped_page_ids: list[str] = []

    for ev in body.evidence:
        try:
            row = _resolve_account_row(db, ctx.org_id, ev.platform, ev.account_id)
        except HTTPException:
            skipped.append({
                "platform": ev.platform,
                "account_id": ev.account_id,
                "reason": "not_found",
            })
            continue

        # Only stamp rows that are currently org-attributed (facility_id
        # IS NULL). Rows already pointing at a real facility are an
        # operator-set assignment — don't silently overwrite.
        cur = getattr(row, "facility_id", None)
        if cur is not None:
            skipped.append({
                "platform": ev.platform,
                "account_id": ev.account_id,
                "reason": "already_assigned",
            })
            continue

        row.facility_id = fac.id
        assigned.append(ev)
        if ev.platform == "meta_page":
            stamped_page_ids.append(ev.account_id)

    # Derived stamping: for every meta_page we just attached to this
    # facility, find the Meta ad accounts whose leads flowed through that
    # page (via organization_meta_leads.page_id → ad_id → account on the
    # ad row) and stamp them too. Skip accounts already pinned to a
    # non-default facility — operator-set assignments take priority.
    derived_meta_account_assignments = 0
    if stamped_page_ids:
        # organization_meta_leads doesn't directly carry account_id, but
        # OrganizationMetaAdsAccount rows can be linked to ads via campaign
        # → ad set → ad. For a low-risk first cut we derive via
        # MetaAdsAd.account_id keyed on the ad_ids that appeared in leads
        # originating from these page_ids. Falls back gracefully when the
        # join is empty (no Meta ad accounts get stamped — the operator
        # can still assign them manually from the Meta Ads section).
        from app.models.sqlalchemy_models import MetaAdsAd

        # Step 1: ad_ids seen in leads for these pages
        ad_ids = {
            row[0]
            for row in db.query(OrganizationMetaLead.ad_id)
            .filter(
                OrganizationMetaLead.organization_id == ctx.org_id,
                OrganizationMetaLead.page_id.in_(stamped_page_ids),
                OrganizationMetaLead.ad_id.isnot(None),
            )
            .distinct()
            .all()
            if row[0]
        }

        derived_account_ids: set[str] = set()
        if ad_ids:
            # Step 2: account_id for each of those ad_ids
            for row in (
                db.query(MetaAdsAd.account_id)
                .filter(MetaAdsAd.ad_id.in_(list(ad_ids)))
                .distinct()
                .all()
            ):
                if row[0]:
                    derived_account_ids.add(row[0])

        if derived_account_ids:
            ad_accounts = (
                db.query(OrganizationMetaAdsAccount)
                .filter(
                    OrganizationMetaAdsAccount.organization_id == ctx.org_id,
                    OrganizationMetaAdsAccount.account_id.in_(list(derived_account_ids)),
                )
                .all()
            )
            for acct in ad_accounts:
                # Only stamp accounts that are currently org-attributed.
                if acct.facility_id is not None:
                    continue
                acct.facility_id = fac.id
                derived_meta_account_assignments += 1

    log_audit(
        db,
        ctx.org_id,
        ctx.user.id,
        ACTION_CREATE,
        "facility",
        resource_id=fac.id,
        ip_address=get_client_ip(http_request),
        changes={
            "name": fac.name,
            "slug": fac.slug,
            "via": "recommendation_accept",
            "assigned_count": len(assigned),
            "skipped_count": len(skipped),
            "derived_meta_account_assignments": derived_meta_account_assignments,
        },
    )
    db.commit()
    db.refresh(fac)
    logger.info(
        "facility accepted-from-recommendation org_id={} facility_id={} name={!r} "
        "assigned={} skipped={} derived_meta_accounts={}",
        ctx.org_id, fac.id, fac.name, len(assigned), len(skipped),
        derived_meta_account_assignments,
    )
    return AcceptNewProposalResult(
        facility=_serialize_facility(db, fac),
        assigned=assigned,
        skipped=skipped,
        derived_meta_account_assignments=derived_meta_account_assignments,
    )
