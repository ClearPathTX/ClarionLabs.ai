"""KPI threshold overrides CRUD API (Epic 12 — benchmarks).

Lets an org redefine "what good/bad means" for a (platform, metric) — the
full 4-tier band set the analyst, Pulse, and confidence chips consume — with
an optional per-facility override. Surfaced to users as "Benchmarks".

The global behavioral-health defaults live in `app/llm/kpi_baselines.yaml`;
these rows layer on top (facility → org → YAML default) via BaselineResolver.

Surface (all admin-only, under /saas):
  GET    /saas/kpi-thresholds                 Bulk: org + facility overrides + the global defaults
  GET    /saas/kpi-thresholds/defaults        Global YAML bands (editable baseline to ghost in the UI)
  PUT    /saas/kpi-thresholds/org/{platform}/{metric}                     Upsert org override
  DELETE /saas/kpi-thresholds/org/{platform}/{metric}                     Revert to global
  PUT    /saas/kpi-thresholds/facility/{facility_id}/{platform}/{metric}  Upsert facility override
  DELETE /saas/kpi-thresholds/facility/{facility_id}/{platform}/{metric}  Revert to org/global

Overrides are current-only (not versioned like FacilityGoal): a band is a
config preference. log_audit records every change.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.llm.kpi_baselines import (
    _VALID_BANDS,
    _VALID_PLATFORMS,
    list_metrics,
    render_baselines_for_prompt,  # noqa: F401 — kept for parity; not used directly
)
from app.llm import kpi_baselines as _kb
from app.models.sqlalchemy_models import Facility, KpiThresholdOverride
from app.services.audit_service import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    get_client_ip,
    log_audit,
)


router = APIRouter(prefix="/saas/kpi-thresholds", tags=["KPI Thresholds"])


# Tier order used to validate band declaration order (best → worst, the same
# order the YAML uses and `classify()` evaluates).
_TIER_ORDER = ("excellent", "good", "review", "action")
_VALID_DIRECTIONS = ("higher_is_better", "lower_is_better")


# =============================================================================
# Schemas
# =============================================================================


class Band(BaseModel):
    tier: str
    min: Optional[float] = None
    max: Optional[float] = None
    label: Optional[str] = None

    @field_validator("tier")
    @classmethod
    def _tier_valid(cls, v: str) -> str:
        if v not in _VALID_BANDS:
            raise ValueError(f"tier must be one of {', '.join(sorted(_VALID_BANDS))}")
        return v


class ThresholdPayload(BaseModel):
    """An override for one (platform, metric). `bands` mirrors the YAML shape."""

    bands: list[Band] = Field(min_length=2)
    direction: Optional[str] = None
    rationale: Optional[str] = None

    @field_validator("direction")
    @classmethod
    def _direction_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in _VALID_DIRECTIONS:
            raise ValueError(
                f"direction must be one of {', '.join(_VALID_DIRECTIONS)}"
            )
        return v

    @model_validator(mode="after")
    def _bands_coherent(self) -> "ThresholdPayload":
        # Each band must have at least one bound (an open-open band is the
        # whole line and makes the rubric meaningless).
        for b in self.bands:
            if b.min is None and b.max is None:
                raise ValueError(
                    f"band tier={b.tier!r} must set at least one of min/max"
                )
            if b.min is not None and b.max is not None and b.min >= b.max:
                raise ValueError(
                    f"band tier={b.tier!r}: min must be < max"
                )
        # Tiers must be unique.
        tiers = [b.tier for b in self.bands]
        if len(set(tiers)) != len(tiers):
            raise ValueError("each tier may appear at most once")
        return self


class ThresholdOut(BaseModel):
    id: str
    organization_id: str
    facility_id: Optional[str] = None
    platform: str
    metric: str
    bands: list
    direction: Optional[str] = None
    rationale: Optional[str] = None
    is_active: bool

    model_config = {"from_attributes": True}


# =============================================================================
# Helpers
# =============================================================================


def _validate_platform_metric(platform: str, metric: str) -> None:
    if platform not in _VALID_PLATFORMS:
        raise HTTPException(
            status_code=422,
            detail=f"platform must be one of {', '.join(sorted(_VALID_PLATFORMS))}",
        )
    known = set(list_metrics(platform))
    if metric not in known:
        raise HTTPException(
            status_code=422,
            detail=(
                f"metric {metric!r} is not defined for {platform}. "
                f"Known metrics: {', '.join(sorted(known))}"
            ),
        )


def _get_facility_or_404(db: Session, *, facility_id: str, org_id: str) -> Facility:
    facility = (
        db.query(Facility)
        .filter(Facility.id == facility_id, Facility.organization_id == org_id)
        .first()
    )
    if not facility:
        raise HTTPException(status_code=404, detail="facility not found")
    return facility


def _upsert(
    db: Session,
    *,
    org_id: str,
    facility_id: Optional[str],
    platform: str,
    metric: str,
    payload: ThresholdPayload,
    user_id: Optional[int],
) -> tuple[KpiThresholdOverride, bool]:
    """Insert or update the active override for a scope+metric. Returns
    (row, created)."""
    existing = (
        db.query(KpiThresholdOverride)
        .filter(
            KpiThresholdOverride.organization_id == org_id,
            KpiThresholdOverride.facility_id.is_(None)
            if facility_id is None
            else KpiThresholdOverride.facility_id == facility_id,
            KpiThresholdOverride.platform == platform,
            KpiThresholdOverride.metric == metric,
            KpiThresholdOverride.is_active == True,  # noqa: E712
        )
        .first()
    )
    bands = [b.model_dump(exclude_none=True) for b in payload.bands]
    if existing:
        existing.bands = bands
        existing.direction = payload.direction
        existing.rationale = payload.rationale
        existing.updated_at = datetime.utcnow()
        return existing, False

    row = KpiThresholdOverride(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        facility_id=facility_id,
        platform=platform,
        metric=metric,
        bands=bands,
        direction=payload.direction,
        rationale=payload.rationale,
        is_active=True,
        created_by_user_id=user_id,
    )
    db.add(row)
    return row, True


# =============================================================================
# Endpoints
# =============================================================================


@router.get("/defaults")
async def get_defaults(
    ctx: TenantContext = Depends(require_admin_role),
):
    """The global YAML bands per platform/metric. The UI ghosts these as the
    editable baseline so admins set overrides relative to the defaults."""
    raw = _kb._load_raw()
    out: dict = {}
    for platform in sorted(_VALID_PLATFORMS):
        block = raw.get(platform) or {}
        metrics: dict = {}
        for metric, m in block.items():
            if not isinstance(m, dict) or "bands" not in m:
                continue
            metrics[metric] = {
                "unit": m.get("unit"),
                "direction": m.get("direction"),
                "rationale": m.get("rationale"),
                "bands": m.get("bands"),
            }
        if metrics:
            out[platform] = metrics
    return out


@router.get("")
async def list_thresholds(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """All active overrides for the org (org-level + every facility), so the
    settings UI can render the full picture in one call."""
    rows = (
        db.query(KpiThresholdOverride)
        .filter(
            KpiThresholdOverride.organization_id == ctx.org_id,
            KpiThresholdOverride.is_active == True,  # noqa: E712
        )
        .all()
    )
    org_overrides = [ThresholdOut.model_validate(r) for r in rows if r.facility_id is None]
    facility_overrides: dict[str, list] = {}
    for r in rows:
        if r.facility_id is not None:
            facility_overrides.setdefault(r.facility_id, []).append(
                ThresholdOut.model_validate(r)
            )
    return {
        "org": org_overrides,
        "facilities": facility_overrides,
    }


@router.put("/org/{platform}/{metric}", response_model=ThresholdOut)
async def upsert_org_threshold(
    platform: str,
    metric: str,
    payload: ThresholdPayload,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Set the org-wide override for a (platform, metric)."""
    _validate_platform_metric(platform, metric)
    row, created = _upsert(
        db,
        org_id=ctx.org_id,
        facility_id=None,
        platform=platform,
        metric=metric,
        payload=payload,
        user_id=ctx.user.id if ctx.user else None,
    )
    db.commit()
    db.refresh(row)
    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_CREATE if created else ACTION_UPDATE,
        "kpi_threshold", resource_id=str(row.id),
        ip_address=get_client_ip(request),
        changes={"platform": platform, "metric": metric, "scope": "org"},
    )
    db.commit()
    return row


@router.delete("/org/{platform}/{metric}", status_code=204)
async def delete_org_threshold(
    platform: str,
    metric: str,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Remove the org override — the metric reverts to the global default."""
    row = (
        db.query(KpiThresholdOverride)
        .filter(
            KpiThresholdOverride.organization_id == ctx.org_id,
            KpiThresholdOverride.facility_id.is_(None),
            KpiThresholdOverride.platform == platform,
            KpiThresholdOverride.metric == metric,
            KpiThresholdOverride.is_active == True,  # noqa: E712
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="override not found")
    rid = str(row.id)
    db.delete(row)
    db.commit()
    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_DELETE, "kpi_threshold", resource_id=rid,
        ip_address=get_client_ip(request),
        changes={"platform": platform, "metric": metric, "scope": "org"},
    )
    db.commit()
    return None


@router.put(
    "/facility/{facility_id}/{platform}/{metric}", response_model=ThresholdOut
)
async def upsert_facility_threshold(
    facility_id: str,
    platform: str,
    metric: str,
    payload: ThresholdPayload,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Set a facility-specific override for a (platform, metric)."""
    _validate_platform_metric(platform, metric)
    _get_facility_or_404(db, facility_id=facility_id, org_id=ctx.org_id)
    row, created = _upsert(
        db,
        org_id=ctx.org_id,
        facility_id=facility_id,
        platform=platform,
        metric=metric,
        payload=payload,
        user_id=ctx.user.id if ctx.user else None,
    )
    db.commit()
    db.refresh(row)
    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_CREATE if created else ACTION_UPDATE,
        "kpi_threshold", resource_id=str(row.id),
        ip_address=get_client_ip(request),
        changes={"platform": platform, "metric": metric, "scope": "facility"},
        facility_id=facility_id,
    )
    db.commit()
    return row


@router.delete(
    "/facility/{facility_id}/{platform}/{metric}", status_code=204
)
async def delete_facility_threshold(
    facility_id: str,
    platform: str,
    metric: str,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Remove a facility override — the facility reverts to the org/global value."""
    row = (
        db.query(KpiThresholdOverride)
        .filter(
            KpiThresholdOverride.organization_id == ctx.org_id,
            KpiThresholdOverride.facility_id == facility_id,
            KpiThresholdOverride.platform == platform,
            KpiThresholdOverride.metric == metric,
            KpiThresholdOverride.is_active == True,  # noqa: E712
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="override not found")
    rid = str(row.id)
    db.delete(row)
    db.commit()
    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_DELETE, "kpi_threshold", resource_id=rid,
        ip_address=get_client_ip(request),
        changes={"platform": platform, "metric": metric, "scope": "facility"},
        facility_id=facility_id,
    )
    db.commit()
    return None
