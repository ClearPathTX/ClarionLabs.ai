"""
Schedule rotation engine — admin endpoints.

Routes for managing constraint profiles, rep attributes, and the rotation
entity itself (CRUD + validate + auto-fill + activate/materialize).
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.capability_gate import require_capability
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.routes.schedule.rotation_schemas import (
    ActivateRotationRequest,
    ActivateRotationResponse,
    AutoFillRequest,
    AutoFillResponse,
    ConstraintProfileCreate,
    ConstraintProfileRead,
    ConstraintProfileUpdate,
    RepAttributeRead,
    RepAttributeUpdate,
    RotationCreate,
    RotationDetail,
    RotationRead,
    RotationSlotsReplaceRequest,
    RotationUpdate,
    ValidationResponse,
)
from app.services import rotation_service
from app.services.rotation_materialization import activate_rotation


router = APIRouter()


# ---------------------------------------------------------------------------
# Constraint profiles
# ---------------------------------------------------------------------------


@router.get("/constraint-profiles", response_model=list[ConstraintProfileRead])
def list_constraint_profiles(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    """List all constraint profiles for the org (default first)."""
    rotation_service.get_or_create_default_profile(db, ctx)
    return rotation_service.list_constraint_profiles(db, ctx)


@router.post("/constraint-profiles", response_model=ConstraintProfileRead, status_code=201)
def create_constraint_profile(
    payload: ConstraintProfileCreate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    return rotation_service.create_constraint_profile(db, ctx, payload)


@router.get("/constraint-profiles/{profile_id}", response_model=ConstraintProfileRead)
def get_constraint_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    return rotation_service.get_constraint_profile(db, ctx, profile_id)


@router.patch("/constraint-profiles/{profile_id}", response_model=ConstraintProfileRead)
def update_constraint_profile(
    profile_id: str,
    payload: ConstraintProfileUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    return rotation_service.update_constraint_profile(db, ctx, profile_id, payload)


# ---------------------------------------------------------------------------
# Rep attributes
# ---------------------------------------------------------------------------


@router.get("/rep-attributes", response_model=list[RepAttributeRead])
def list_rep_attributes(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    """All active org members with their scheduling attributes (defaults if unset)."""
    return rotation_service.list_rep_attributes(db, ctx)


@router.patch("/rep-attributes/{user_id}", response_model=RepAttributeRead)
def update_rep_attribute(
    user_id: int,
    payload: RepAttributeUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    row = rotation_service.upsert_rep_attribute(db, ctx, user_id, payload)
    # Build response with user name/email for the UI.
    from app.models.sqlalchemy_models import User
    user = db.query(User).filter(User.id == user_id).one_or_none()
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "user_id": row.user_id,
        "user_name": user.full_name if user else None,
        "user_email": user.email if user else None,
        "tier": row.tier,
        "is_director": row.is_director,
        "preferred_shift": row.preferred_shift,
        "eligible_shifts": row.eligible_shifts or ["M", "E"],
        "rotation_group": row.rotation_group,
        "notes": row.notes,
    }


# ---------------------------------------------------------------------------
# Rotations — CRUD
# ---------------------------------------------------------------------------


@router.get("/rotations", response_model=list[RotationRead])
def list_rotations(
    status: Optional[str] = Query(None, description="Filter by draft|active|archived"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    return rotation_service.list_rotations(db, ctx, status=status)


@router.post("/rotations", response_model=RotationDetail, status_code=201)
def create_rotation(
    payload: RotationCreate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    row = rotation_service.create_rotation(db, ctx, ctx.user.id, payload)
    return _rotation_to_detail(row)


@router.get("/rotations/{rotation_id}", response_model=RotationDetail)
def get_rotation(
    rotation_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    row = rotation_service.get_rotation(db, ctx, rotation_id)
    return _rotation_to_detail(row)


@router.patch("/rotations/{rotation_id}", response_model=RotationDetail)
def update_rotation(
    rotation_id: str,
    payload: RotationUpdate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    row = rotation_service.update_rotation(db, ctx, rotation_id, payload)
    # re-fetch with slots
    row = rotation_service.get_rotation(db, ctx, rotation_id)
    return _rotation_to_detail(row)


@router.put("/rotations/{rotation_id}/slots", response_model=RotationDetail)
def replace_rotation_slots(
    rotation_id: str,
    payload: RotationSlotsReplaceRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    row = rotation_service.replace_rotation_slots(
        db, ctx, rotation_id, payload.slots,
        expected_updated_at=payload.expected_updated_at,
    )
    row = rotation_service.get_rotation(db, ctx, rotation_id)
    return _rotation_to_detail(row)


@router.post("/rotations/{rotation_id}/archive", response_model=RotationRead)
def archive_rotation(
    rotation_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    return rotation_service.archive_rotation(db, ctx, rotation_id)


# ---------------------------------------------------------------------------
# Rotation — validate / auto-fill / activate
# ---------------------------------------------------------------------------


@router.post("/rotations/{rotation_id}/validate", response_model=ValidationResponse)
def validate_rotation_endpoint(
    rotation_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    """Run the constraint engine on the current rotation state."""
    report = rotation_service.validate_rotation_db(db, ctx, rotation_id)
    return rotation_service.report_to_response_dict(report)


@router.post("/rotations/{rotation_id}/auto-fill", response_model=AutoFillResponse)
def auto_fill_rotation(
    rotation_id: str,
    payload: AutoFillRequest = AutoFillRequest(),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    """
    Propose values for unassigned slots based on anchor placements + rep
    attributes + constraint profile. Returns proposed slots + a dry-run
    validation report. Does NOT persist — admin reviews and PUTs the slot
    grid to commit.
    """
    from app.services.rotation_autofill import auto_fill_rotation as _autofill
    result = _autofill(db, ctx, rotation_id, only_unassigned=payload.only_unassigned)
    return result


@router.post("/rotations/{rotation_id}/activate", response_model=ActivateRotationResponse)
def activate_rotation_endpoint(
    rotation_id: str,
    payload: ActivateRotationRequest = ActivateRotationRequest(),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
):
    """
    Move rotation -> active and materialize `horizon_weeks` of shifts.
    Subsequent expansion is handled by the nightly beat task.
    """
    try:
        result = activate_rotation(
            db=db,
            ctx=ctx,
            rotation_id=rotation_id,
            horizon_weeks=payload.horizon_weeks,
            actor_user_id=ctx.user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _rotation_to_detail(row) -> dict:
    """Serialize ScheduleRotation -> RotationDetail-shaped dict."""
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "name": row.name,
        "description": row.description,
        "status": row.status,
        "period_weeks": row.period_weeks,
        "effective_start": row.effective_start,
        "end_date": row.end_date,
        "constraint_profile_id": row.constraint_profile_id,
        "constraint_overrides": row.constraint_overrides or {},
        "morning_start": row.morning_start,
        "morning_end": row.morning_end,
        "evening_start": row.evening_start,
        "evening_end": row.evening_end,
        "timezone": row.timezone,
        "pick_mode": row.pick_mode,
        "activated_at": row.activated_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "slots": [
            {
                "id": s.id,
                "week_index": s.week_index,
                "weekday": s.weekday,
                "user_id": s.user_id,
                "shift_type": s.shift_type,
            }
            for s in (row.slots or [])
        ],
    }
