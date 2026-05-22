"""
Rotation engine — service layer.

CRUD + helpers that bridge ORM rows and the pure constraint engine in
schedule_constraints.py. Materialization (rotation -> ScheduleShift /
ScheduleSlot) lives in rotation_materialization.py.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.core.tenant import TenantContext
from app.models.sqlalchemy_models import (
    OrganizationMember,
    ScheduleConstraintProfile,
    ScheduleRepAttribute,
    ScheduleRotation,
    ScheduleRotationSlot,
    User,
)
from app.routes.schedule.rotation_schemas import (
    ConstraintProfileCreate,
    ConstraintProfileUpdate,
    RepAttributeUpdate,
    RotationCreate,
    RotationSlotInput,
    RotationUpdate,
)
from app.services.schedule_constraints import (
    ConstraintProfileInfo,
    RepInfo,
    RotationSlotInfo,
    ValidationReport,
    default_admissions_profile,
    merge_profile_overrides,
    validate_rotation,
)


# ---------------------------------------------------------------------------
# Constraint profile CRUD
# ---------------------------------------------------------------------------


def list_constraint_profiles(db: Session, ctx: TenantContext) -> list[ScheduleConstraintProfile]:
    return (
        db.query(ScheduleConstraintProfile)
        .filter(ScheduleConstraintProfile.organization_id == ctx.org_id)
        .order_by(ScheduleConstraintProfile.is_default.desc(), ScheduleConstraintProfile.name)
        .all()
    )


def get_constraint_profile(
    db: Session, ctx: TenantContext, profile_id: str
) -> ScheduleConstraintProfile:
    row = (
        db.query(ScheduleConstraintProfile)
        .filter(
            ScheduleConstraintProfile.organization_id == ctx.org_id,
            ScheduleConstraintProfile.id == profile_id,
        )
        .one_or_none()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Constraint profile not found")
    return row


def create_constraint_profile(
    db: Session, ctx: TenantContext, data: ConstraintProfileCreate
) -> ScheduleConstraintProfile:
    if data.is_default:
        _unset_org_default(db, ctx.org_id)
    row = ScheduleConstraintProfile(
        organization_id=ctx.org_id,
        **data.model_dump(),
    )
    db.add(row)
    db.flush()
    db.commit()
    db.refresh(row)
    return row


def update_constraint_profile(
    db: Session, ctx: TenantContext, profile_id: str, data: ConstraintProfileUpdate
) -> ScheduleConstraintProfile:
    row = get_constraint_profile(db, ctx, profile_id)
    update_dict = data.model_dump(exclude_unset=True)
    if update_dict.get("is_default") is True:
        _unset_org_default(db, ctx.org_id, exclude_id=profile_id)
    for k, v in update_dict.items():
        setattr(row, k, v)
    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return row


def _unset_org_default(db: Session, org_id: str, exclude_id: Optional[str] = None) -> None:
    q = db.query(ScheduleConstraintProfile).filter(
        ScheduleConstraintProfile.organization_id == org_id,
        ScheduleConstraintProfile.is_default.is_(True),
    )
    if exclude_id:
        q = q.filter(ScheduleConstraintProfile.id != exclude_id)
    for row in q.all():
        row.is_default = False


def get_or_create_default_profile(
    db: Session, ctx: TenantContext
) -> ScheduleConstraintProfile:
    """
    Returns the org's default profile. If none exists, creates one seeded
    from the canonical Clear Path admissions defaults.
    """
    existing = (
        db.query(ScheduleConstraintProfile)
        .filter(
            ScheduleConstraintProfile.organization_id == ctx.org_id,
            ScheduleConstraintProfile.is_default.is_(True),
        )
        .one_or_none()
    )
    if existing:
        return existing
    defaults = default_admissions_profile()
    row = ScheduleConstraintProfile(
        organization_id=ctx.org_id,
        name="Admissions default",
        is_default=True,
        target_headcount=defaults.target_headcount,
        priority_tiers=defaults.priority_tiers,
        require_2_consecutive_off=defaults.require_2_consecutive_off,
        forbid_e_to_m_turnaround=defaults.forbid_e_to_m_turnaround,
        require_director_daily=defaults.require_director_daily,
        forbid_directors_off_same_day=defaults.forbid_directors_off_same_day,
        max_shifts_per_week=defaults.max_shifts_per_week,
        shift_hours=defaults.shift_hours,
        tier1_anchor_days=defaults.tier1_anchor_days,
        pair_new_hires_with_tier1=defaults.pair_new_hires_with_tier1,
        allowed_off_patterns=defaults.allowed_off_patterns,
    )
    db.add(row)
    db.flush()
    db.commit()
    db.refresh(row)
    return row


def profile_to_info(row: ScheduleConstraintProfile) -> ConstraintProfileInfo:
    return ConstraintProfileInfo(
        target_headcount=row.target_headcount or {},
        priority_tiers=row.priority_tiers or {},
        require_2_consecutive_off=row.require_2_consecutive_off,
        forbid_e_to_m_turnaround=row.forbid_e_to_m_turnaround,
        require_director_daily=row.require_director_daily,
        forbid_directors_off_same_day=row.forbid_directors_off_same_day,
        max_shifts_per_week=row.max_shifts_per_week,
        shift_hours=row.shift_hours,
        tier1_anchor_days=row.tier1_anchor_days or [],
        pair_new_hires_with_tier1=row.pair_new_hires_with_tier1,
        allowed_off_patterns=row.allowed_off_patterns or [],
    )


# ---------------------------------------------------------------------------
# Rep attributes CRUD
# ---------------------------------------------------------------------------


def list_rep_attributes(db: Session, ctx: TenantContext) -> list[dict]:
    """
    Returns one row per active org member, with their attributes (if any)
    merged in. Reps who don't have an attribute row yet appear with defaults.
    """
    members = (
        db.query(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.status == "active",
        )
        .all()
    )
    attrs_by_user = {
        a.user_id: a
        for a in db.query(ScheduleRepAttribute)
        .filter(ScheduleRepAttribute.organization_id == ctx.org_id)
        .all()
    }
    out = []
    for member, user in members:
        attr = attrs_by_user.get(user.id)
        if attr:
            out.append({
                "id": attr.id,
                "organization_id": attr.organization_id,
                "user_id": user.id,
                "user_name": user.full_name,
                "user_email": user.email,
                "tier": attr.tier,
                "is_director": attr.is_director,
                "preferred_shift": attr.preferred_shift,
                "eligible_shifts": attr.eligible_shifts or ["M", "E"],
                "rotation_group": attr.rotation_group,
                "notes": attr.notes,
            })
        else:
            out.append({
                "id": "",
                "organization_id": ctx.org_id,
                "user_id": user.id,
                "user_name": user.full_name,
                "user_email": user.email,
                "tier": "regular",
                "is_director": False,
                "preferred_shift": "either",
                "eligible_shifts": ["M", "E"],
                "rotation_group": "auto",
                "notes": None,
            })
    return out


def upsert_rep_attribute(
    db: Session, ctx: TenantContext, user_id: int, data: RepAttributeUpdate
) -> ScheduleRepAttribute:
    # Verify user is an active member of the org first.
    is_member = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.user_id == user_id,
            OrganizationMember.status == "active",
        )
        .one_or_none()
    )
    if not is_member:
        raise HTTPException(status_code=404, detail="User is not an active org member")

    row = (
        db.query(ScheduleRepAttribute)
        .filter(
            ScheduleRepAttribute.organization_id == ctx.org_id,
            ScheduleRepAttribute.user_id == user_id,
        )
        .one_or_none()
    )
    update_dict = data.model_dump(exclude_unset=True)
    if not row:
        row = ScheduleRepAttribute(
            organization_id=ctx.org_id,
            user_id=user_id,
            **update_dict,
        )
        db.add(row)
    else:
        for k, v in update_dict.items():
            setattr(row, k, v)
        row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return row


def load_rep_infos(db: Session, ctx: TenantContext, user_ids: list[int]) -> list[RepInfo]:
    """
    Load RepInfo (validator-shaped) for the given user_ids in this org.
    Reps without a ScheduleRepAttribute row get default attributes.
    """
    if not user_ids:
        return []
    users = (
        db.query(User)
        .filter(User.id.in_(user_ids))
        .all()
    )
    attrs = (
        db.query(ScheduleRepAttribute)
        .filter(
            ScheduleRepAttribute.organization_id == ctx.org_id,
            ScheduleRepAttribute.user_id.in_(user_ids),
        )
        .all()
    )
    attr_by_id = {a.user_id: a for a in attrs}
    out = []
    for u in users:
        a = attr_by_id.get(u.id)
        if a:
            out.append(RepInfo(
                user_id=u.id,
                name=u.full_name or u.email or f"User {u.id}",
                tier=a.tier,
                is_director=a.is_director,
                preferred_shift=a.preferred_shift,
                eligible_shifts=tuple(a.eligible_shifts or ["M", "E"]),
                rotation_group=a.rotation_group,
            ))
        else:
            out.append(RepInfo(
                user_id=u.id,
                name=u.full_name or u.email or f"User {u.id}",
            ))
    return out


# ---------------------------------------------------------------------------
# Rotation CRUD
# ---------------------------------------------------------------------------


def list_rotations(
    db: Session, ctx: TenantContext, status: Optional[str] = None
) -> list[ScheduleRotation]:
    q = db.query(ScheduleRotation).filter(
        ScheduleRotation.organization_id == ctx.org_id
    )
    if status:
        q = q.filter(ScheduleRotation.status == status)
    return q.order_by(ScheduleRotation.created_at.desc()).all()


def get_rotation(db: Session, ctx: TenantContext, rotation_id: str) -> ScheduleRotation:
    row = (
        db.query(ScheduleRotation)
        .options(joinedload(ScheduleRotation.slots))
        .filter(
            ScheduleRotation.organization_id == ctx.org_id,
            ScheduleRotation.id == rotation_id,
        )
        .one_or_none()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Rotation not found")
    return row


def create_rotation(
    db: Session, ctx: TenantContext, actor_user_id: int, data: RotationCreate
) -> ScheduleRotation:
    # Validate constraint_profile_id belongs to this org if provided.
    if data.constraint_profile_id:
        get_constraint_profile(db, ctx, data.constraint_profile_id)
    row = ScheduleRotation(
        organization_id=ctx.org_id,
        created_by_user_id=actor_user_id,
        **data.model_dump(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_rotation(
    db: Session, ctx: TenantContext, rotation_id: str, data: RotationUpdate
) -> ScheduleRotation:
    row = get_rotation(db, ctx, rotation_id)
    if row.status == "archived":
        raise HTTPException(status_code=409, detail="Cannot edit an archived rotation")
    update_dict = data.model_dump(exclude_unset=True)
    if "constraint_profile_id" in update_dict and update_dict["constraint_profile_id"]:
        get_constraint_profile(db, ctx, update_dict["constraint_profile_id"])
    for k, v in update_dict.items():
        setattr(row, k, v)
    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return row


def replace_rotation_slots(
    db: Session, ctx: TenantContext, rotation_id: str,
    slots: list[RotationSlotInput],
    expected_updated_at: Optional[datetime] = None,
) -> ScheduleRotation:
    """Atomic full replace of the slot grid. Drops all existing, inserts new.

    Optimistic-lock check: if `expected_updated_at` is provided and doesn't
    match the rotation row's current `updated_at`, raise 409. Frontend
    passes the timestamp from its last load so concurrent admins don't
    silently overwrite each other.
    """
    rotation = get_rotation(db, ctx, rotation_id)
    if rotation.status == "archived":
        raise HTTPException(status_code=409, detail="Cannot edit archived rotation")
    if expected_updated_at is not None and rotation.updated_at != expected_updated_at:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "stale_rotation",
                "message": "Rotation was modified by another editor",
                "current_updated_at": rotation.updated_at.isoformat(),
            },
        )
    # Validate week_index respects period_weeks.
    for s in slots:
        if s.week_index >= rotation.period_weeks:
            raise HTTPException(
                status_code=400,
                detail=f"week_index {s.week_index} exceeds period_weeks {rotation.period_weeks}",
            )
    db.query(ScheduleRotationSlot).filter(
        ScheduleRotationSlot.rotation_id == rotation_id
    ).delete(synchronize_session=False)
    for s in slots:
        db.add(ScheduleRotationSlot(
            rotation_id=rotation_id,
            week_index=s.week_index,
            weekday=s.weekday,
            user_id=s.user_id,
            shift_type=s.shift_type,
        ))
    rotation.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(rotation)
    return rotation


def archive_rotation(
    db: Session, ctx: TenantContext, rotation_id: str
) -> ScheduleRotation:
    row = get_rotation(db, ctx, rotation_id)
    row.status = "archived"
    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------------------------
# Validation entrypoint (DB -> validator)
# ---------------------------------------------------------------------------


def _slots_to_info(slots: list[ScheduleRotationSlot]) -> list[RotationSlotInfo]:
    out = []
    for s in slots:
        if s.user_id is None:
            continue  # unassigned placeholders not validated
        out.append(RotationSlotInfo(
            week_index=s.week_index,
            weekday=s.weekday,
            user_id=s.user_id,
            shift_type=s.shift_type,
        ))
    return out


def validate_rotation_db(
    db: Session, ctx: TenantContext, rotation_id: str
) -> ValidationReport:
    """
    Pull rotation + reps + profile from the DB, hand to the pure validator.
    """
    rotation = get_rotation(db, ctx, rotation_id)
    # Profile: either rotation's explicit profile, or org default. Merge overrides.
    if rotation.constraint_profile_id:
        profile_row = get_constraint_profile(db, ctx, rotation.constraint_profile_id)
    else:
        profile_row = get_or_create_default_profile(db, ctx)
    base_profile = profile_to_info(profile_row)
    profile = merge_profile_overrides(base_profile, rotation.constraint_overrides or {})

    # Reps: the set of user_ids appearing in slots.
    user_ids = sorted({s.user_id for s in rotation.slots if s.user_id is not None})
    reps = load_rep_infos(db, ctx, user_ids)

    slots = _slots_to_info(rotation.slots)
    return validate_rotation(reps, slots, rotation.period_weeks, profile)


def report_to_response_dict(report: ValidationReport) -> dict:
    """Shape ValidationReport into the API response dict."""
    return {
        "is_valid": report.is_valid,
        "errors": [_violation_to_dict(v) for v in report.errors],
        "warnings": [_violation_to_dict(v) for v in report.warnings],
        "coverage": {
            str(week): {
                str(day): cov for day, cov in days.items()
            }
            for week, days in report.coverage.items()
        },
        "rep_summaries": {
            str(uid): {
                str(week): summ for week, summ in weeks.items()
            }
            for uid, weeks in report.rep_summaries.items()
        },
    }


def _violation_to_dict(v) -> dict:
    return {
        "rule": v.rule,
        "severity": v.severity,
        "message": v.message,
        "rep_id": v.rep_id,
        "week_index": v.week_index,
        "weekday": v.weekday,
    }
