"""
Schedule module — business logic.

Phase 1: one-off shift create, admin week query, rep week query.
Phase 2: template CRUD + RRULE expansion + publish/cancel + assign/unassign
         + email notifications (sync).
Claim/release land in Phase 3.

All functions take the SQLAlchemy `Session` and a `TenantContext` so callers
(routes today, Celery workers later) share the same business rules.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy.orm import Session, joinedload


class ConflictError(Exception):
    """Raised when a state transition collides with concurrent state (HTTP 409).

    Defined *before* the routes-package import below so the
    `app.routes.schedule.rep` module (which imports this exception) can
    resolve it during the routes package's eager init pass.
    """


def _dispatch_notification(task_name: str, sync_fallback, *args, **kwargs) -> None:
    """
    Enqueue a Celery notification task, falling back to a synchronous call
    if dispatch fails (broker offline, eager-mode tests, etc.).

    `task_name` is the dotted name on `schedule_tasks`. `sync_fallback` is
    a no-arg callable that re-runs the notification inline using the
    current request's DB session — used when `.delay()` raises.
    """
    try:
        from app.workers import schedule_tasks  # local import to avoid circular at module load
        task = getattr(schedule_tasks, task_name)
        task.delay(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        from loguru import logger
        logger.warning(f"{task_name} dispatch failed, sending inline: {exc}")
        try:
            sync_fallback()
        except Exception:  # noqa: BLE001 — never fail the request over email
            pass


from app.core.tenant import TenantContext
from app.models.sqlalchemy_models import (
    OrganizationMember,
    ScheduleDropRequest,
    ScheduleEventLog,
    ScheduleShift,
    ScheduleSlot,
    ScheduleTemplate,
    ScheduleTemplateSlot,
    User,
)
from app.routes.schedule.schemas import (
    AssignSlotRequest,
    DropRequestCreate,
    DropRequestRead,
    RepWeekUsage,
    ShiftCreateRequest,
    ShiftEventLogEntry,
    ShiftRead,
    SlotRead,
    TemplateCreateRequest,
    TemplateExpandResponse,
    TemplateRead,
    TemplateSlotRead,
    TemplateUpdateRequest,
)


# How many shifts a rep can hold in a single Mon-Sun window. Hard-coded for
# now; surface as an org setting if tenants want to vary it.
MAX_CLAIMS_PER_WEEK = 5


def _week_window(d: date) -> tuple[date, date]:
    """Return the Mon..Sun ISO-week window containing `d`."""
    from datetime import timedelta
    monday = d - timedelta(days=d.weekday())
    return monday, monday + timedelta(days=6)


def _count_rep_claims_in_week(
    db: Session, org_id: str, user_id: int, week_start: date, week_end: date,
) -> int:
    """Count published claimed/assigned slots a rep holds in a given week."""
    return (
        db.query(ScheduleSlot)
        .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
        .filter(
            ScheduleSlot.organization_id == org_id,
            ScheduleSlot.assigned_user_id == user_id,
            ScheduleSlot.status.in_(("claimed", "assigned")),
            ScheduleShift.status == "published",
            ScheduleShift.shift_date >= week_start,
            ScheduleShift.shift_date <= week_end,
        )
        .count()
    )
from app.services import recurrence, schedule_notifications


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def _serialize_slot(slot: ScheduleSlot, assignee: Optional[User]) -> SlotRead:
    return SlotRead(
        id=slot.id,
        shift_id=slot.shift_id,
        task_name=slot.task_name,
        assigned_user_id=slot.assigned_user_id,
        assigned_user_name=(assignee.full_name if assignee else None),
        status=slot.status,
        claimed_at=slot.claimed_at,
        assigned_at=slot.assigned_at,
        notes=slot.notes,
        clocked_in_at=slot.clocked_in_at,
        clocked_out_at=slot.clocked_out_at,
    )


def _serialize_shift(shift: ScheduleShift, assignees: dict[int, User]) -> ShiftRead:
    slots = [
        _serialize_slot(s, assignees.get(s.assigned_user_id) if s.assigned_user_id else None)
        for s in sorted(shift.slots, key=lambda s: (s.task_name, s.id))
    ]
    return ShiftRead(
        id=shift.id,
        template_id=shift.template_id,
        name=shift.name,
        description=shift.description,
        shift_date=shift.shift_date,
        start_time=shift.start_time,
        end_time=shift.end_time,
        timezone=shift.timezone,
        pick_mode=shift.pick_mode,
        status=shift.status,
        published_at=shift.published_at,
        created_at=shift.created_at,
        slots=slots,
    )


def _load_assignees(db: Session, shifts: list[ScheduleShift]) -> dict[int, User]:
    user_ids = {s.assigned_user_id for shift in shifts for s in shift.slots if s.assigned_user_id}
    if not user_ids:
        return {}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    return {u.id: u for u in users}


# ---------------------------------------------------------------------------
# Admin: create one-off shift
# ---------------------------------------------------------------------------

def create_one_off_shift(
    db: Session,
    ctx: TenantContext,
    payload: ShiftCreateRequest,
) -> ShiftRead:
    """Create a `draft` shift with the requested slots materialized as `open`."""
    if payload.end_time <= payload.start_time:
        raise ValueError("end_time must be after start_time")

    shift = ScheduleShift(
        organization_id=ctx.org_id,
        template_id=None,
        name=payload.name,
        description=payload.description,
        shift_date=payload.shift_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        timezone=payload.timezone,
        pick_mode=payload.pick_mode,
        status="draft",
        created_by_user_id=ctx.user.id,
    )
    db.add(shift)
    db.flush()  # need shift.id for slot rows

    for slot_input in payload.slots:
        for _ in range(slot_input.count):
            db.add(
                ScheduleSlot(
                    organization_id=ctx.org_id,
                    shift_id=shift.id,
                    task_name=slot_input.task_name,
                    status="open",
                    notes=slot_input.notes,
                )
            )

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            actor_user_id=ctx.user.id,
            action="shift_created",
            payload={
                "name": payload.name,
                "shift_date": payload.shift_date.isoformat(),
                "pick_mode": payload.pick_mode,
                "slot_count": sum(s.count for s in payload.slots),
            },
        )
    )

    db.commit()
    db.refresh(shift)
    return _serialize_shift(shift, _load_assignees(db, [shift]))


# ---------------------------------------------------------------------------
# Range queries
# ---------------------------------------------------------------------------

def list_admin_shifts(
    db: Session,
    ctx: TenantContext,
    start: date,
    end: date,
    include_cancelled: bool = False,
) -> list[ShiftRead]:
    """
    Admin shifts in a date range, with slots embedded.

    Cancelled shifts (e.g. from an archived template) are excluded by
    default so the calendar stays clean. Pass ``include_cancelled=True``
    to surface them — the event log and slot timestamps remain intact
    in the DB regardless.
    """
    query = (
        db.query(ScheduleShift)
        .options(joinedload(ScheduleShift.slots))
        .filter(
            ScheduleShift.organization_id == ctx.org_id,
            ScheduleShift.shift_date >= start,
            ScheduleShift.shift_date <= end,
        )
    )
    if not include_cancelled:
        query = query.filter(ScheduleShift.status != "cancelled")
    shifts = query.order_by(ScheduleShift.shift_date, ScheduleShift.start_time).all()
    assignees = _load_assignees(db, shifts)
    return [_serialize_shift(s, assignees) for s in shifts]


def list_rep_week(
    db: Session,
    ctx: TenantContext,
    start: date,
    end: date,
) -> list[ShiftRead]:
    """
    Rep view: published shifts in the date range. A shift is visible to a
    rep if at least one slot is either (a) assigned to them, or (b) `open`
    in `open_claim` mode (claimable).

    Draft and cancelled shifts are excluded.
    """
    user_id = ctx.user.id
    rows = (
        db.query(ScheduleShift)
        .join(ScheduleSlot, ScheduleSlot.shift_id == ScheduleShift.id)
        .options(joinedload(ScheduleShift.slots))
        .filter(
            ScheduleShift.organization_id == ctx.org_id,
            ScheduleShift.status == "published",
            ScheduleShift.shift_date >= start,
            ScheduleShift.shift_date <= end,
        )
        .filter(
            (ScheduleSlot.assigned_user_id == user_id)
            | (
                (ScheduleSlot.status == "open")
                & (ScheduleShift.pick_mode == "open_claim")
            )
        )
        .order_by(ScheduleShift.shift_date, ScheduleShift.start_time)
        .all()
    )
    # joinedload + a join filter can duplicate rows — dedupe by id, preserve order.
    seen: dict[str, ScheduleShift] = {}
    for shift in rows:
        seen.setdefault(shift.id, shift)
    shifts = list(seen.values())
    assignees = _load_assignees(db, shifts)
    return [_serialize_shift(s, assignees) for s in shifts]


# ---------------------------------------------------------------------------
# Templates — CRUD + RRULE expansion
# ---------------------------------------------------------------------------

def _serialize_template(template: ScheduleTemplate, db: Session | None = None) -> TemplateRead:
    """Serialize a template + its slots. Resolves assigned-user names if a session is passed."""
    assigned_ids = {s.assigned_user_id for s in template.slots if s.assigned_user_id}
    names: dict[int, str] = {}
    if assigned_ids and db is not None:
        for user in db.query(User).filter(User.id.in_(assigned_ids)).all():
            names[user.id] = user.full_name or user.email or f"User #{user.id}"

    return TemplateRead(
        id=template.id,
        name=template.name,
        description=template.description,
        pick_mode=template.pick_mode,
        recurrence_rule=template.recurrence_rule,
        start_date=template.start_date,
        end_date=template.end_date,
        start_time=template.start_time,
        end_time=template.end_time,
        timezone=template.timezone,
        status=template.status,
        created_at=template.created_at,
        slots=[
            TemplateSlotRead(
                id=s.id,
                task_name=s.task_name,
                count=s.count,
                notes=s.notes,
                assigned_user_id=s.assigned_user_id,
                assigned_user_name=names.get(s.assigned_user_id) if s.assigned_user_id else None,
            )
            for s in sorted(template.slots, key=lambda s: s.task_name)
        ],
    )


def _validate_template_inputs(payload: TemplateCreateRequest | TemplateUpdateRequest) -> None:
    """Catch the cross-field validation Pydantic can't express on its own."""
    start_time = getattr(payload, "start_time", None)
    end_time = getattr(payload, "end_time", None)
    if start_time and end_time and end_time <= start_time:
        raise ValueError("end_time must be after start_time")
    start_date = getattr(payload, "start_date", None)
    end_date = getattr(payload, "end_date", None)
    if start_date and end_date and end_date < start_date:
        raise ValueError("end_date must be on or after start_date")
    # Validate the RRULE early — surfaces a 400 instead of a 500 at expansion.
    # Use a horizon strictly after dtstart so dateutil actually parses the rule
    # instead of short-circuiting on the empty range.
    rule = getattr(payload, "recurrence_rule", None)
    if rule:
        from datetime import timedelta
        anchor = start_date or date.today()
        recurrence.expand_rrule(rule, dtstart=anchor, until=anchor + timedelta(days=1))


def _validate_assigned_user_ids(
    db: Session,
    ctx: TenantContext,
    user_ids: set[int],
) -> None:
    """Reject template-slot assignments to users who aren't active members of the org."""
    if not user_ids:
        return
    valid_count = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.user_id.in_(user_ids),
            OrganizationMember.status == "active",
        )
        .count()
    )
    if valid_count != len(user_ids):
        raise ValueError("one or more assigned reps are not active members of this org")


def create_template(
    db: Session,
    ctx: TenantContext,
    payload: TemplateCreateRequest,
) -> TemplateRead:
    _validate_template_inputs(payload)

    assigned_ids = {s.assigned_user_id for s in payload.slots if s.assigned_user_id}
    _validate_assigned_user_ids(db, ctx, assigned_ids)

    template = ScheduleTemplate(
        organization_id=ctx.org_id,
        name=payload.name,
        description=payload.description,
        pick_mode=payload.pick_mode,
        recurrence_rule=payload.recurrence_rule,
        start_date=payload.start_date,
        end_date=payload.end_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        timezone=payload.timezone,
        status="active",
        created_by_user_id=ctx.user.id,
    )
    db.add(template)
    db.flush()

    for slot_input in payload.slots:
        db.add(
            ScheduleTemplateSlot(
                template_id=template.id,
                task_name=slot_input.task_name,
                count=slot_input.count,
                notes=slot_input.notes,
                assigned_user_id=slot_input.assigned_user_id,
            )
        )

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            template_id=template.id,
            actor_user_id=ctx.user.id,
            action="template_created",
            payload={"name": template.name, "recurrence_rule": template.recurrence_rule},
        )
    )

    db.commit()
    db.refresh(template)
    return _serialize_template(template, db)


def list_templates(db: Session, ctx: TenantContext) -> list[TemplateRead]:
    rows = (
        db.query(ScheduleTemplate)
        .options(joinedload(ScheduleTemplate.slots))
        .filter(ScheduleTemplate.organization_id == ctx.org_id)
        .order_by(ScheduleTemplate.status, ScheduleTemplate.name)
        .all()
    )
    return [_serialize_template(t, db) for t in rows]


def get_template(db: Session, ctx: TenantContext, template_id: str) -> TemplateRead:
    template = _load_template(db, ctx, template_id)
    return _serialize_template(template, db)


def update_template(
    db: Session,
    ctx: TenantContext,
    template_id: str,
    payload: TemplateUpdateRequest,
) -> TemplateRead:
    template = _load_template(db, ctx, template_id)

    if any(
        getattr(payload, f, None) is not None
        for f in (
            "name", "description", "pick_mode", "recurrence_rule",
            "start_date", "end_date", "start_time", "end_time", "timezone",
        )
    ):
        _validate_template_inputs(payload)

    for field in (
        "name", "description", "pick_mode", "recurrence_rule",
        "start_date", "end_date", "start_time", "end_time", "timezone",
    ):
        value = getattr(payload, field, None)
        if value is not None:
            setattr(template, field, value)

    # Replacing slots wholesale when the caller supplied a new list. This is
    # less surgical than per-slot diffs but matches how admins think about it
    # ("here are my template's slot lines"), and only impacts future expansion
    # — already-materialized shifts are unaffected.
    if payload.slots is not None:
        assigned_ids = {s.assigned_user_id for s in payload.slots if s.assigned_user_id}
        _validate_assigned_user_ids(db, ctx, assigned_ids)

        for old_slot in list(template.slots):
            db.delete(old_slot)
        db.flush()
        for slot_input in payload.slots:
            db.add(
                ScheduleTemplateSlot(
                    template_id=template.id,
                    task_name=slot_input.task_name,
                    count=slot_input.count,
                    notes=slot_input.notes,
                    assigned_user_id=slot_input.assigned_user_id,
                )
            )

    db.commit()
    db.refresh(template)
    return _serialize_template(template, db)


def archive_template(
    db: Session,
    ctx: TenantContext,
    template_id: str,
    cancel_future_shifts: bool = True,
) -> TemplateRead:
    template = _load_template(db, ctx, template_id)
    template.status = "archived"

    if cancel_future_shifts:
        today = date.today()
        future = (
            db.query(ScheduleShift)
            .filter(
                ScheduleShift.organization_id == ctx.org_id,
                ScheduleShift.template_id == template_id,
                ScheduleShift.shift_date >= today,
                ScheduleShift.status.in_(("draft", "published")),
            )
            .all()
        )
        for shift in future:
            shift.status = "cancelled"
            db.add(
                ScheduleEventLog(
                    organization_id=ctx.org_id,
                    shift_id=shift.id,
                    template_id=template_id,
                    actor_user_id=ctx.user.id,
                    action="cancelled",
                    payload={"reason": "template_archived"},
                )
            )

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            template_id=template_id,
            actor_user_id=ctx.user.id,
            action="template_archived",
            payload={"cancel_future_shifts": cancel_future_shifts},
        )
    )

    db.commit()
    db.refresh(template)
    return _serialize_template(template, db)


def expand_template(
    db: Session,
    ctx: TenantContext,
    template_id: str,
    until_date: date,
) -> TemplateExpandResponse:
    """
    Materialize ``schedule_shift`` rows for the template up to ``until_date``.

    Idempotent: any date already present in ``schedule_shift`` (for this
    template) is skipped. Generated shifts start as ``draft`` — publishing
    is a separate step so admins can review the expanded set first.
    """
    template = _load_template(db, ctx, template_id)
    if template.status != "active":
        raise ValueError("cannot expand an archived template")

    horizon = min(until_date, template.end_date) if template.end_date else until_date

    existing_dates = {
        d for (d,) in db.query(ScheduleShift.shift_date).filter(
            ScheduleShift.organization_id == ctx.org_id,
            ScheduleShift.template_id == template_id,
        )
    }

    dates = recurrence.expand_rrule(
        template.recurrence_rule,
        dtstart=template.start_date,
        until=horizon,
        exclude_dates=existing_dates,
    )

    generated = 0
    for shift_date in dates:
        shift = ScheduleShift(
            organization_id=ctx.org_id,
            template_id=template.id,
            name=template.name,
            description=template.description,
            shift_date=shift_date,
            start_time=template.start_time,
            end_time=template.end_time,
            timezone=template.timezone,
            pick_mode=template.pick_mode,
            status="draft",
            created_by_user_id=ctx.user.id,
        )
        db.add(shift)
        db.flush()
        for tslot in template.slots:
            # Pre-assigned template slots materialize as 'assigned' status
            # with the rep pre-filled. Falls back to 'open' if the assigned
            # user no longer exists (FK SET NULL handles deletion).
            is_assigned = tslot.assigned_user_id is not None
            for _ in range(tslot.count):
                db.add(
                    ScheduleSlot(
                        organization_id=ctx.org_id,
                        shift_id=shift.id,
                        task_name=tslot.task_name,
                        notes=tslot.notes,
                        status="assigned" if is_assigned else "open",
                        assigned_user_id=tslot.assigned_user_id,
                        assigned_at=datetime.utcnow() if is_assigned else None,
                        assigned_by_user_id=ctx.user.id if is_assigned else None,
                    )
                )
        generated += 1

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            template_id=template.id,
            actor_user_id=ctx.user.id,
            action="template_expanded",
            payload={
                "generated": generated,
                "skipped_existing": len(existing_dates),
                "horizon_end": horizon.isoformat(),
            },
        )
    )

    db.commit()
    return TemplateExpandResponse(
        template_id=template.id,
        generated_shifts=generated,
        skipped_existing=len(existing_dates),
        horizon_end=horizon,
    )


def _load_template(db: Session, ctx: TenantContext, template_id: str) -> ScheduleTemplate:
    template = (
        db.query(ScheduleTemplate)
        .options(joinedload(ScheduleTemplate.slots))
        .filter(
            ScheduleTemplate.id == template_id,
            ScheduleTemplate.organization_id == ctx.org_id,
        )
        .one_or_none()
    )
    if template is None:
        raise LookupError("template_not_found")
    return template


# ---------------------------------------------------------------------------
# Shift state transitions — publish / cancel / assign / unassign
# ---------------------------------------------------------------------------

def publish_shift(db: Session, ctx: TenantContext, shift_id: str) -> ShiftRead:
    """Move a draft shift to published and notify the right audience."""
    shift = _load_shift(db, ctx, shift_id)
    if shift.status == "published":
        return _serialize_shift(shift, _load_assignees(db, [shift]))
    if shift.status != "draft":
        raise ValueError(f"cannot publish shift in status '{shift.status}'")

    shift.status = "published"
    shift.published_at = datetime.utcnow()

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            template_id=shift.template_id,
            actor_user_id=ctx.user.id,
            action="published",
            payload={
                "pick_mode": shift.pick_mode,
                "slot_count": len(shift.slots),
            },
        )
    )
    db.commit()
    db.refresh(shift)

    # Phase 4 — fan out emails via Celery so the publish request returns
    # immediately. Sync fallback covers broker outages + eager-mode tests.
    _dispatch_notification(
        "publish_shift_emails",
        lambda: schedule_notifications.notify_shift_published(db, shift),
        shift.id,
    )

    return _serialize_shift(shift, _load_assignees(db, [shift]))


def cancel_shift(db: Session, ctx: TenantContext, shift_id: str) -> ShiftRead:
    shift = _load_shift(db, ctx, shift_id)
    if shift.status == "cancelled":
        return _serialize_shift(shift, _load_assignees(db, [shift]))

    previous_status = shift.status
    shift.status = "cancelled"
    for slot in shift.slots:
        if slot.status in ("open", "claimed", "assigned"):
            slot.status = "cancelled"

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            template_id=shift.template_id,
            actor_user_id=ctx.user.id,
            action="cancelled",
            payload={"previous_status": previous_status},
        )
    )
    db.commit()
    db.refresh(shift)

    _dispatch_notification(
        "shift_cancelled_emails",
        lambda: schedule_notifications.notify_shift_cancelled(db, shift),
        shift.id,
    )

    return _serialize_shift(shift, _load_assignees(db, [shift]))


def assign_slot(
    db: Session,
    ctx: TenantContext,
    slot_id: str,
    payload: AssignSlotRequest,
) -> SlotRead:
    slot, shift = _load_slot(db, ctx, slot_id)
    if slot.status == "cancelled":
        raise ValueError("cannot assign a cancelled slot")
    # Ensure the target user is a member of this org.
    member = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.user_id == payload.user_id,
            OrganizationMember.status == "active",
        )
        .one_or_none()
    )
    if member is None:
        raise ValueError("target user is not an active member of this org")

    previous = {
        "status": slot.status,
        "assigned_user_id": slot.assigned_user_id,
    }
    slot.assigned_user_id = payload.user_id
    slot.assigned_by_user_id = ctx.user.id
    slot.assigned_at = datetime.utcnow()
    slot.status = "assigned"

    action = "reassigned" if previous["assigned_user_id"] else "assigned"
    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action=action,
            payload={"previous": previous, "new_user_id": payload.user_id},
        )
    )
    db.commit()
    db.refresh(slot)

    # Send notification only when the shift is already published — assigning
    # on a draft is silent until publish.
    if shift.status == "published":
        _dispatch_notification(
            "slot_assigned_email",
            lambda: schedule_notifications.notify_slot_assigned(db, slot, shift),
            slot.id,
        )

    assignee = db.query(User).filter(User.id == slot.assigned_user_id).first()
    return _serialize_slot(slot, assignee)


def claim_slot(db: Session, ctx: TenantContext, slot_id: str) -> SlotRead:
    """
    Rep self-claims an open slot.

    Serialized via ``SELECT ... FOR UPDATE`` so two concurrent claims on
    the same slot don't both win — the second one sees ``status != 'open'``
    after the lock and is rejected with a 409.

    Enforces the per-rep weekly cap (``MAX_CLAIMS_PER_WEEK``). When the
    claim brings the rep's running total in the slot's Mon-Sun window
    to exactly the cap, fires the "your week is set" confirmation email
    with the full lineup.

    Rejects when:
      - slot not in the caller's org (404 LookupError)
      - slot.status != 'open' (raises ConflictError → 409)
      - shift.pick_mode != 'open_claim' (raises ValueError → 400)
      - shift.status != 'published' (raises ValueError → 400)
      - shift is in the past (raises ValueError → 400)
      - rep already holds MAX_CLAIMS_PER_WEEK slots that week (ConflictError → 409)
    """
    row = (
        db.query(ScheduleSlot, ScheduleShift)
        .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
        .filter(
            ScheduleSlot.id == slot_id,
            ScheduleSlot.organization_id == ctx.org_id,
        )
        .with_for_update(of=ScheduleSlot)
        .one_or_none()
    )
    if row is None:
        raise LookupError("slot_not_found")
    slot, shift = row

    if shift.status != "published":
        raise ValueError("shift is not published")
    if shift.pick_mode != "open_claim":
        raise ValueError("shift is not in open-claim mode")
    if shift.shift_date < date.today():
        raise ValueError("shift is in the past")
    if slot.status != "open":
        raise ConflictError("slot_no_longer_available")

    # Weekly cap — count rep's existing holdings in the shift's week BEFORE
    # the new claim is committed. Reject if already at the cap; allow if
    # this claim would land at exactly the cap (the rep needs to be able
    # to reach 5).
    week_start, week_end = _week_window(shift.shift_date)
    existing = _count_rep_claims_in_week(
        db, ctx.org_id, ctx.user.id, week_start, week_end,
    )
    if existing >= MAX_CLAIMS_PER_WEEK:
        raise ConflictError(
            f"weekly_cap_reached: you already hold {existing} shifts the week of {week_start}"
        )

    slot.assigned_user_id = ctx.user.id
    slot.status = "claimed"
    slot.claimed_at = datetime.utcnow()
    slot.assigned_at = None
    slot.assigned_by_user_id = None

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="claimed",
            payload={"task_name": slot.task_name, "weekly_count": existing + 1},
        )
    )
    db.commit()
    db.refresh(slot)

    _dispatch_notification(
        "slot_claimed_emails",
        lambda: schedule_notifications.notify_slot_claimed(db, slot, shift),
        slot.id,
    )

    # If this claim brings the rep to the cap, send the "your week is set"
    # confirmation. existing+1 == cap means we just locked in their full week.
    if existing + 1 == MAX_CLAIMS_PER_WEEK:
        _dispatch_notification(
            "weekly_schedule_locked_email",
            lambda: _send_week_locked_confirmation(
                db, ctx.user.id, ctx.org_id, week_start, week_end,
            ),
            ctx.user.id,
            ctx.org_id,
            week_start.isoformat(),
            week_end.isoformat(),
        )

    assignee = db.query(User).filter(User.id == slot.assigned_user_id).first()
    return _serialize_slot(slot, assignee)


def _send_week_locked_confirmation(
    db: Session, user_id: int, org_id: str, week_start: date, week_end: date,
) -> None:
    """Build the rep's lineup for the week and dispatch the confirmation email."""
    rows = (
        db.query(ScheduleSlot, ScheduleShift)
        .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
        .filter(
            ScheduleSlot.organization_id == org_id,
            ScheduleSlot.assigned_user_id == user_id,
            ScheduleSlot.status.in_(("claimed", "assigned")),
            ScheduleShift.status == "published",
            ScheduleShift.shift_date >= week_start,
            ScheduleShift.shift_date <= week_end,
        )
        .order_by(ScheduleShift.shift_date, ScheduleShift.start_time)
        .all()
    )
    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.email:
        return
    schedule_notifications.notify_weekly_schedule(
        user, week_start, week_end, list(rows),
    )


def get_rep_week_usage(db: Session, ctx: TenantContext, anchor: date) -> RepWeekUsage:
    """Expose the rep's current claim count + pending drop-request flag.
    Drives the 'X/5 this week' indicator + the disabled-claim state in the UI."""
    week_start, week_end = _week_window(anchor)
    used = _count_rep_claims_in_week(
        db, ctx.org_id, ctx.user.id, week_start, week_end,
    )
    has_pending = (
        db.query(ScheduleDropRequest)
        .join(ScheduleShift, ScheduleShift.id == ScheduleDropRequest.shift_id)
        .filter(
            ScheduleDropRequest.organization_id == ctx.org_id,
            ScheduleDropRequest.rep_user_id == ctx.user.id,
            ScheduleDropRequest.status == "pending",
            ScheduleShift.shift_date >= week_start,
            ScheduleShift.shift_date <= week_end,
        )
        .count() > 0
    )
    return RepWeekUsage(
        week_start=week_start,
        week_end=week_end,
        claims_used=used,
        max_per_week=MAX_CLAIMS_PER_WEEK,
        has_pending_drop_request=has_pending,
    )


def request_drop(
    db: Session,
    ctx: TenantContext,
    slot_id: str,
    payload: DropRequestCreate,
) -> DropRequestRead:
    """
    Rep submits a drop request for a slot they currently own.

    Replaces the old self-release path: once a rep has claimed a slot,
    only an admin can take it off them (via approve_drop_request). The
    rep can submit one pending request per slot — a second submission
    while one is pending is rejected.
    """
    slot, shift = _load_slot(db, ctx, slot_id)
    if slot.assigned_user_id != ctx.user.id:
        raise PermissionError("not_slot_owner")
    if shift.shift_date < date.today():
        raise ValueError("cannot drop a past shift")
    if slot.status not in ("claimed", "assigned"):
        raise ValueError(f"cannot drop slot in status '{slot.status}'")

    # Reject duplicate pending requests for the same (slot, rep).
    existing = (
        db.query(ScheduleDropRequest)
        .filter(
            ScheduleDropRequest.slot_id == slot.id,
            ScheduleDropRequest.rep_user_id == ctx.user.id,
            ScheduleDropRequest.status == "pending",
        )
        .first()
    )
    if existing is not None:
        raise ConflictError("drop_request_already_pending")

    req = ScheduleDropRequest(
        organization_id=ctx.org_id,
        slot_id=slot.id,
        shift_id=shift.id,
        rep_user_id=ctx.user.id,
        reason=(payload.reason or None),
        status="pending",
    )
    db.add(req)
    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="drop_requested",
            payload={"task_name": slot.task_name, "reason": req.reason},
        )
    )
    db.commit()
    db.refresh(req)

    _dispatch_notification(
        "drop_request_submitted_emails",
        lambda: schedule_notifications.notify_drop_request_submitted(
            db, req, slot, shift, ctx.user,
        ),
        req.id,
    )

    return _serialize_drop_request(db, req, slot, shift)


def list_drop_requests(
    db: Session,
    ctx: TenantContext,
    status: Optional[str] = None,
) -> list[DropRequestRead]:
    """Admin view of drop requests in the org, optionally filtered by status."""
    q = (
        db.query(ScheduleDropRequest, ScheduleSlot, ScheduleShift)
        .join(ScheduleSlot, ScheduleSlot.id == ScheduleDropRequest.slot_id)
        .join(ScheduleShift, ScheduleShift.id == ScheduleDropRequest.shift_id)
        .filter(ScheduleDropRequest.organization_id == ctx.org_id)
    )
    if status:
        q = q.filter(ScheduleDropRequest.status == status)
    q = q.order_by(
        ScheduleDropRequest.status,  # pending first alphabetically
        ScheduleDropRequest.created_at.desc(),
    )
    rows = q.all()
    return [_serialize_drop_request(db, req, slot, shift) for req, slot, shift in rows]


def approve_drop_request(db: Session, ctx: TenantContext, request_id: str) -> DropRequestRead:
    """Admin approves a drop request: slot is unassigned, request marked resolved."""
    req = (
        db.query(ScheduleDropRequest)
        .filter(
            ScheduleDropRequest.id == request_id,
            ScheduleDropRequest.organization_id == ctx.org_id,
        )
        .one_or_none()
    )
    if req is None:
        raise LookupError("drop_request_not_found")
    if req.status != "pending":
        raise ValueError(f"drop request already {req.status}")

    slot, shift = _load_slot(db, ctx, req.slot_id)
    if slot.assigned_user_id != req.rep_user_id:
        # Defensive: rep was already taken off by some other path. Resolve
        # the request as approved (the desired state was reached anyway).
        req.status = "approved"
        req.resolved_by_user_id = ctx.user.id
        req.resolved_at = datetime.utcnow()
        db.commit()
        db.refresh(req)
        return _serialize_drop_request(db, req, slot, shift)

    rep_user = db.query(User).filter(User.id == req.rep_user_id).first()
    # Unassign the slot.
    slot.assigned_user_id = None
    slot.claimed_at = None
    slot.assigned_at = None
    slot.assigned_by_user_id = None
    slot.status = "open"

    req.status = "approved"
    req.resolved_by_user_id = ctx.user.id
    req.resolved_at = datetime.utcnow()

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="drop_approved",
            payload={"rep_user_id": req.rep_user_id, "task_name": slot.task_name},
        )
    )
    db.commit()
    db.refresh(req)

    if rep_user:
        _dispatch_notification(
            "drop_request_resolved_email",
            lambda: schedule_notifications.notify_drop_request_resolved(
                db, req, slot, shift, rep_user, approved=True,
            ),
            req.id,
            True,
        )

    return _serialize_drop_request(db, req, slot, shift)


def deny_drop_request(db: Session, ctx: TenantContext, request_id: str) -> DropRequestRead:
    """Admin denies a drop request: rep retains the slot, request marked resolved."""
    req = (
        db.query(ScheduleDropRequest)
        .filter(
            ScheduleDropRequest.id == request_id,
            ScheduleDropRequest.organization_id == ctx.org_id,
        )
        .one_or_none()
    )
    if req is None:
        raise LookupError("drop_request_not_found")
    if req.status != "pending":
        raise ValueError(f"drop request already {req.status}")

    slot, shift = _load_slot(db, ctx, req.slot_id)
    rep_user = db.query(User).filter(User.id == req.rep_user_id).first()

    req.status = "denied"
    req.resolved_by_user_id = ctx.user.id
    req.resolved_at = datetime.utcnow()

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="drop_denied",
            payload={"rep_user_id": req.rep_user_id, "task_name": slot.task_name},
        )
    )
    db.commit()
    db.refresh(req)

    if rep_user:
        _dispatch_notification(
            "drop_request_resolved_email",
            lambda: schedule_notifications.notify_drop_request_resolved(
                db, req, slot, shift, rep_user, approved=False,
            ),
            req.id,
            False,
        )

    return _serialize_drop_request(db, req, slot, shift)


def _serialize_drop_request(
    db: Session,
    req: ScheduleDropRequest,
    slot: ScheduleSlot,
    shift: ScheduleShift,
) -> DropRequestRead:
    rep = db.query(User).filter(User.id == req.rep_user_id).first()
    return DropRequestRead(
        id=req.id,
        slot_id=slot.id,
        shift_id=shift.id,
        shift_name=shift.name,
        shift_date=shift.shift_date,
        task_name=slot.task_name,
        rep_user_id=req.rep_user_id,
        rep_name=(rep.full_name or rep.email) if rep else None,
        reason=req.reason,
        status=req.status,
        resolved_by_user_id=req.resolved_by_user_id,
        resolved_at=req.resolved_at,
        created_at=req.created_at,
    )


def unassign_slot(db: Session, ctx: TenantContext, slot_id: str) -> SlotRead:
    slot, shift = _load_slot(db, ctx, slot_id)
    if slot.assigned_user_id is None:
        return _serialize_slot(slot, None)

    previous_user_id = slot.assigned_user_id
    slot.assigned_user_id = None
    slot.assigned_by_user_id = None
    slot.assigned_at = None
    slot.status = "open"

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="unassigned",
            payload={"previous_user_id": previous_user_id},
        )
    )
    db.commit()
    db.refresh(slot)
    return _serialize_slot(slot, None)


# ---------------------------------------------------------------------------
# Internal loaders
# ---------------------------------------------------------------------------

def list_shift_events(
    db: Session,
    ctx: TenantContext,
    shift_id: str,
) -> list[ShiftEventLogEntry]:
    """Return the audit log for a single shift, newest first."""
    shift = _load_shift(db, ctx, shift_id)
    rows = (
        db.query(ScheduleEventLog)
        .filter(
            ScheduleEventLog.organization_id == ctx.org_id,
            ScheduleEventLog.shift_id == shift.id,
        )
        .order_by(ScheduleEventLog.created_at.desc())
        .all()
    )

    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id}
    actors: dict[int, str] = {}
    if actor_ids:
        for user in db.query(User).filter(User.id.in_(actor_ids)).all():
            actors[user.id] = user.full_name or user.email or f"User #{user.id}"

    return [
        ShiftEventLogEntry(
            id=r.id,
            action=r.action,
            actor_user_id=r.actor_user_id,
            actor_name=actors.get(r.actor_user_id) if r.actor_user_id else None,
            slot_id=r.slot_id,
            payload=r.payload,
            created_at=r.created_at,
        )
        for r in rows
    ]


def clock_in(db: Session, ctx: TenantContext, slot_id: str) -> SlotRead:
    """
    Rep punches in on a slot they own.

    Rules:
      - caller must be the slot's `assigned_user_id`
      - slot status must be claimed/assigned (cancelled/released can't clock)
      - shift must be published (drafts have no business clocking time)
      - shift_date must be today (no clocking in for past or future days)
      - already-clocked-in slots raise ConflictError (idempotent? no — surface
        the duplicate so the UI can show 'already on the clock')

    Notifies org admins on success so they get a real-time pulse of who's
    showing up.
    """
    slot, shift = _load_slot(db, ctx, slot_id)
    if slot.assigned_user_id != ctx.user.id:
        raise PermissionError("not_slot_owner")
    if shift.status != "published":
        raise ValueError("shift is not published")
    if shift.shift_date != date.today():
        raise ValueError("can only clock in on the shift's own day")
    if slot.status not in ("claimed", "assigned"):
        raise ValueError(f"cannot clock in on slot in status '{slot.status}'")
    if slot.clocked_in_at is not None:
        raise ConflictError("already_clocked_in")

    slot.clocked_in_at = datetime.utcnow()

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="clocked_in",
            payload={"task_name": slot.task_name},
        )
    )
    db.commit()
    db.refresh(slot)

    _dispatch_notification(
        "clock_event_emails",
        lambda: schedule_notifications.notify_clock_event(
            db, slot, shift, ctx.user, event="in",
        ),
        slot.id,
        "in",
    )

    return _serialize_slot(slot, ctx.user)


def clock_out(db: Session, ctx: TenantContext, slot_id: str) -> SlotRead:
    """
    Rep punches out. Requires a prior clock-in, no prior clock-out.

    Returns the slot with both timestamps set; the UI can derive duration
    on the client. We don't snapshot duration on the row because the two
    timestamps already encode it (and the time-on-shift report queries the
    pair anyway).
    """
    slot, shift = _load_slot(db, ctx, slot_id)
    if slot.assigned_user_id != ctx.user.id:
        raise PermissionError("not_slot_owner")
    if slot.clocked_in_at is None:
        raise ValueError("must clock in before clocking out")
    if slot.clocked_out_at is not None:
        raise ConflictError("already_clocked_out")

    slot.clocked_out_at = datetime.utcnow()

    db.add(
        ScheduleEventLog(
            organization_id=ctx.org_id,
            shift_id=shift.id,
            slot_id=slot.id,
            actor_user_id=ctx.user.id,
            action="clocked_out",
            payload={
                "task_name": slot.task_name,
                "duration_seconds": int(
                    (slot.clocked_out_at - slot.clocked_in_at).total_seconds()
                ),
            },
        )
    )
    db.commit()
    db.refresh(slot)

    _dispatch_notification(
        "clock_event_emails",
        lambda: schedule_notifications.notify_clock_event(
            db, slot, shift, ctx.user, event="out",
        ),
        slot.id,
        "out",
    )

    return _serialize_slot(slot, ctx.user)


def _load_shift(db: Session, ctx: TenantContext, shift_id: str) -> ScheduleShift:
    shift = (
        db.query(ScheduleShift)
        .options(joinedload(ScheduleShift.slots))
        .filter(
            ScheduleShift.id == shift_id,
            ScheduleShift.organization_id == ctx.org_id,
        )
        .one_or_none()
    )
    if shift is None:
        raise LookupError("shift_not_found")
    return shift


def _load_slot(
    db: Session,
    ctx: TenantContext,
    slot_id: str,
) -> tuple[ScheduleSlot, ScheduleShift]:
    row = (
        db.query(ScheduleSlot, ScheduleShift)
        .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
        .filter(
            ScheduleSlot.id == slot_id,
            ScheduleSlot.organization_id == ctx.org_id,
        )
        .one_or_none()
    )
    if row is None:
        raise LookupError("slot_not_found")
    return row
