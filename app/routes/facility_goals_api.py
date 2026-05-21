"""Facility goals CRUD API (Epic 12 Phase 5.5).

Per-facility per-metric target tracking. Goals are versioned: every
update closes the previous active row (effective_to=today, is_active=
False) and inserts a new one so the history table reads cleanly.

Surface (all admin-only):
  GET    /saas/facilities/{facility_id}/goals          History for one facility
  POST   /saas/facilities/{facility_id}/goals          Create (auto-closes prior active)
  PATCH  /saas/facilities/{facility_id}/goals/{id}     Update target/period (new row)
  DELETE /saas/facilities/{facility_id}/goals/{id}     Soft-delete (is_active=False)
  GET    /saas/facilities/goals/current                Bulk current goals for the org
"""
from __future__ import annotations

from datetime import date as _date, datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.models.sqlalchemy_models import Facility, FacilityGoal
from app.services.audit_service import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    get_client_ip,
    log_audit,
)


router = APIRouter(prefix="/saas/facilities", tags=["Facility Goals"])


# =============================================================================
# Schemas
# =============================================================================


# Stable metric ids — mirror SUPPORTED_METRICS in benchmark_service but
# also allow a few targets that aren't ranked (spend_cap as a budget
# ceiling). The benchmark dashboard renders only the intersection.
SUPPORTED_GOAL_METRICS = (
    "cpl",
    "spend_cap",
    "leads_target",
    "admit_rate",
    "conversion_rate",
)


class FacilityGoalOut(BaseModel):
    id: str
    organization_id: str
    facility_id: str
    metric: str
    target_value: Decimal
    period: str
    effective_from: _date
    effective_to: Optional[_date] = None
    is_active: bool
    created_at: datetime
    created_by_user_id: Optional[int] = None

    model_config = {"from_attributes": True}


class FacilityGoalCreate(BaseModel):
    metric: str = Field(min_length=1, max_length=64)
    target_value: Decimal
    period: str
    effective_from: Optional[_date] = None  # defaults to today

    @field_validator("metric")
    @classmethod
    def _metric_known(cls, v: str) -> str:
        if v not in SUPPORTED_GOAL_METRICS:
            raise ValueError(
                f"metric must be one of {', '.join(SUPPORTED_GOAL_METRICS)}"
            )
        return v

    @field_validator("period")
    @classmethod
    def _period_valid(cls, v: str) -> str:
        if v not in ("weekly", "monthly", "quarterly"):
            raise ValueError("period must be weekly, monthly, or quarterly")
        return v


class FacilityGoalUpdate(BaseModel):
    target_value: Optional[Decimal] = None
    period: Optional[str] = None

    @field_validator("period")
    @classmethod
    def _period_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in ("weekly", "monthly", "quarterly"):
            raise ValueError("period must be weekly, monthly, or quarterly")
        return v


# =============================================================================
# Helpers
# =============================================================================


def _get_facility_or_404(
    db: Session, *, facility_id: str, org_id: str
) -> Facility:
    facility = (
        db.query(Facility)
        .filter(
            Facility.id == facility_id,
            Facility.organization_id == org_id,
        )
        .first()
    )
    if not facility:
        raise HTTPException(status_code=404, detail="facility not found")
    return facility


def _close_active_goal(
    db: Session, *, facility_id: str, metric: str
) -> None:
    """Mark any existing active goal for (facility, metric) as ended today."""
    active = (
        db.query(FacilityGoal)
        .filter(
            FacilityGoal.facility_id == facility_id,
            FacilityGoal.metric == metric,
            FacilityGoal.is_active == True,  # noqa: E712
        )
        .all()
    )
    today = _date.today()
    for row in active:
        row.is_active = False
        if row.effective_to is None:
            row.effective_to = today


# =============================================================================
# Endpoints
# =============================================================================


@router.get(
    "/{facility_id}/goals",
    response_model=list[FacilityGoalOut],
)
async def list_facility_goals(
    facility_id: str,
    active_only: bool = False,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """List goal history for a single facility. Newest first."""
    _get_facility_or_404(db, facility_id=facility_id, org_id=ctx.org_id)

    q = (
        db.query(FacilityGoal)
        .filter(FacilityGoal.facility_id == facility_id)
        .order_by(FacilityGoal.created_at.desc())
    )
    if active_only:
        q = q.filter(FacilityGoal.is_active == True)  # noqa: E712
    return q.all()


@router.post(
    "/{facility_id}/goals",
    response_model=FacilityGoalOut,
    status_code=201,
)
async def create_facility_goal(
    facility_id: str,
    body: FacilityGoalCreate,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Create a goal. Auto-closes any prior active goal for the same metric."""
    _get_facility_or_404(db, facility_id=facility_id, org_id=ctx.org_id)
    _close_active_goal(db, facility_id=facility_id, metric=body.metric)

    effective_from = body.effective_from or _date.today()
    goal = FacilityGoal(
        organization_id=ctx.org_id,
        facility_id=facility_id,
        metric=body.metric,
        target_value=body.target_value,
        period=body.period,
        effective_from=effective_from,
        is_active=True,
        created_by_user_id=ctx.user.id if ctx.user else None,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)

    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_CREATE, "facility_goal", resource_id=str(goal.id),
        ip_address=get_client_ip(request),
        changes={"metric": body.metric, "target_value": str(body.target_value), "period": body.period},
        facility_id=facility_id,
    )
    db.commit()
    return goal


@router.patch(
    "/{facility_id}/goals/{goal_id}",
    response_model=FacilityGoalOut,
)
async def update_facility_goal(
    facility_id: str,
    goal_id: str,
    body: FacilityGoalUpdate,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Update a goal's target_value or period.

    Instead of mutating the row, this closes the existing active row
    and creates a new one so history is preserved. Returns the new row.
    """
    _get_facility_or_404(db, facility_id=facility_id, org_id=ctx.org_id)
    existing = (
        db.query(FacilityGoal)
        .filter(
            FacilityGoal.id == goal_id,
            FacilityGoal.facility_id == facility_id,
            FacilityGoal.organization_id == ctx.org_id,
        )
        .first()
    )
    if not existing:
        raise HTTPException(status_code=404, detail="goal not found")
    if not existing.is_active:
        raise HTTPException(
            status_code=400,
            detail="goal is not active — create a new one instead",
        )

    new_target = body.target_value if body.target_value is not None else existing.target_value
    new_period = body.period if body.period is not None else existing.period

    _close_active_goal(db, facility_id=facility_id, metric=existing.metric)
    new_goal = FacilityGoal(
        organization_id=ctx.org_id,
        facility_id=facility_id,
        metric=existing.metric,
        target_value=new_target,
        period=new_period,
        effective_from=_date.today(),
        is_active=True,
        created_by_user_id=ctx.user.id if ctx.user else None,
    )
    db.add(new_goal)
    db.commit()
    db.refresh(new_goal)

    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_UPDATE, "facility_goal", resource_id=str(new_goal.id),
        ip_address=get_client_ip(request),
        changes={
            "metric": existing.metric,
            "old_target": str(existing.target_value),
            "new_target": str(new_target),
            "old_period": existing.period,
            "new_period": new_period,
        },
        facility_id=facility_id,
    )
    db.commit()
    return new_goal


@router.delete("/{facility_id}/goals/{goal_id}", status_code=204)
async def delete_facility_goal(
    facility_id: str,
    goal_id: str,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Soft delete: set is_active=False and effective_to=today."""
    _get_facility_or_404(db, facility_id=facility_id, org_id=ctx.org_id)
    goal = (
        db.query(FacilityGoal)
        .filter(
            FacilityGoal.id == goal_id,
            FacilityGoal.facility_id == facility_id,
            FacilityGoal.organization_id == ctx.org_id,
        )
        .first()
    )
    if not goal:
        raise HTTPException(status_code=404, detail="goal not found")
    goal.is_active = False
    if goal.effective_to is None:
        goal.effective_to = _date.today()
    db.commit()

    log_audit(
        db, ctx.org_id, ctx.user.id if ctx.user else None,
        ACTION_DELETE, "facility_goal", resource_id=str(goal.id),
        ip_address=get_client_ip(request),
        changes={"metric": goal.metric, "target_value": str(goal.target_value)},
        facility_id=facility_id,
    )
    db.commit()


@router.get("/goals/current")
async def get_current_goals(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Bulk read: all active goals for the org.

    Response shape:
        {
          "<facility_id>": {
            "<metric>": {"target_value": ..., "period": ..., "effective_from": ...},
            ...
          },
          ...
        }
    Consumed by Benchmark dashboard (5.2) and the compare_facilities
    analyst tool (5.3) so they can overlay targets.
    """
    rows = (
        db.query(FacilityGoal)
        .filter(
            FacilityGoal.organization_id == ctx.org_id,
            FacilityGoal.is_active == True,  # noqa: E712
        )
        .all()
    )
    out: dict[str, dict[str, dict]] = {}
    for row in rows:
        fac_block = out.setdefault(row.facility_id, {})
        fac_block[row.metric] = {
            "goal_id": row.id,
            "target_value": float(row.target_value),
            "period": row.period,
            "effective_from": row.effective_from.isoformat(),
        }
    return out
