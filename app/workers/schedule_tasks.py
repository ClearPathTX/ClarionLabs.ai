"""
Schedule module — Celery tasks.

Three concerns live here:

1. ``publish_shift_emails(shift_id)`` — fanout for the publish endpoint.
   Phase 2 sent emails synchronously inside the publish request. Phase 4
   moves it to a Celery task so admins get an instant response while the
   recipient loop happens in a worker. The service layer calls
   ``publish_shift_emails.delay(shift_id)`` after committing.

2. ``send_shift_reminders()`` — daily beat task. Finds claimed/assigned
   slots on shifts starting tomorrow and emails each rep a reminder.

3. ``expand_active_templates()`` — daily beat task. Calls
   ``schedule_service.expand_template`` for every active template across
   every org, rolling a 4-week horizon forward. Idempotent — already-
   materialized dates are skipped, so re-running is safe.

These tasks are tenant-aware but run with an unscoped DB session
(no RLS) because they iterate across orgs. Per-org queries explicitly
filter by ``organization_id`` to enforce isolation at the query level.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

from loguru import logger
from sqlalchemy.orm import joinedload

from app.core.task_manager import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    ScheduleEventLog,
    ScheduleShift,
    ScheduleSlot,
    ScheduleTemplate,
    User,
)
from app.services import schedule_notifications, schedule_service
from app.services.email_service import EmailService


_EXPAND_HORIZON_WEEKS = 4
_REMINDER_LEAD_DAYS = 1


# ---------------------------------------------------------------------------
# publish_shift_emails
# ---------------------------------------------------------------------------

def _retry_kwargs():
    """Common retry policy for all notification tasks — short backoff, never block forever."""
    return {"max_retries": 2, "default_retry_delay": 30}


# ---------------------------------------------------------------------------
# Per-event notification tasks (Phase 6 — moved off the request hot path)
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.slot_claimed_emails",
    max_retries=2,
    default_retry_delay=30,
)
def slot_claimed_emails(self, slot_id: str) -> dict:
    """Send confirmation to claimer + heads-up to admins. Idempotent re-runs are fine."""
    db = SessionLocal()
    try:
        slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).one_or_none()
        if slot is None:
            return {"slot_id": slot_id, "skipped": "not_found"}
        shift = db.query(ScheduleShift).filter(ScheduleShift.id == slot.shift_id).one_or_none()
        if shift is None:
            return {"slot_id": slot_id, "skipped": "shift_not_found"}
        sent = schedule_notifications.notify_slot_claimed(db, slot, shift)
        return {"slot_id": slot_id, "emails_sent": sent}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"slot_claimed_emails failed for slot {slot_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.slot_assigned_email",
    max_retries=2,
    default_retry_delay=30,
)
def slot_assigned_email(self, slot_id: str) -> dict:
    """Email the rep who was just assigned a slot on a published shift."""
    db = SessionLocal()
    try:
        slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).one_or_none()
        if slot is None or slot.assigned_user_id is None:
            return {"slot_id": slot_id, "skipped": "no_assignee"}
        shift = db.query(ScheduleShift).filter(ScheduleShift.id == slot.shift_id).one_or_none()
        if shift is None or shift.status != "published":
            return {"slot_id": slot_id, "skipped": "not_published"}
        ok = schedule_notifications.notify_slot_assigned(db, slot, shift)
        return {"slot_id": slot_id, "sent": bool(ok)}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"slot_assigned_email failed for slot {slot_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.shift_cancelled_emails",
    max_retries=2,
    default_retry_delay=30,
)
def shift_cancelled_emails(self, shift_id: str) -> dict:
    """Notify every rep with a slot on a now-cancelled shift."""
    db = SessionLocal()
    try:
        shift = (
            db.query(ScheduleShift)
            .options(joinedload(ScheduleShift.slots))
            .filter(ScheduleShift.id == shift_id)
            .one_or_none()
        )
        if shift is None:
            return {"shift_id": shift_id, "skipped": "not_found"}
        sent = schedule_notifications.notify_shift_cancelled(db, shift)
        return {"shift_id": shift_id, "emails_sent": sent}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"shift_cancelled_emails failed for shift {shift_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.clock_event_emails",
    max_retries=2,
    default_retry_delay=30,
)
def clock_event_emails(self, slot_id: str, event: str) -> dict:
    """Real-time clock-in/out notification to admins. ``event`` is 'in' | 'out'."""
    if event not in ("in", "out"):
        return {"slot_id": slot_id, "skipped": "bad_event"}
    db = SessionLocal()
    try:
        slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id).one_or_none()
        if slot is None or slot.assigned_user_id is None:
            return {"slot_id": slot_id, "skipped": "no_slot_or_rep"}
        shift = db.query(ScheduleShift).filter(ScheduleShift.id == slot.shift_id).one_or_none()
        if shift is None:
            return {"slot_id": slot_id, "skipped": "shift_not_found"}
        rep = db.query(User).filter(User.id == slot.assigned_user_id).one_or_none()
        if rep is None:
            return {"slot_id": slot_id, "skipped": "rep_not_found"}
        sent = schedule_notifications.notify_clock_event(db, slot, shift, rep, event=event)
        return {"slot_id": slot_id, "event": event, "emails_sent": sent}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"clock_event_emails failed for slot {slot_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.drop_request_submitted_emails",
    max_retries=2,
    default_retry_delay=30,
)
def drop_request_submitted_emails(self, request_id: str) -> dict:
    """Notify admins that a rep submitted a drop request."""
    from app.models.sqlalchemy_models import ScheduleDropRequest
    db = SessionLocal()
    try:
        req = db.query(ScheduleDropRequest).filter(ScheduleDropRequest.id == request_id).one_or_none()
        if req is None:
            return {"request_id": request_id, "skipped": "not_found"}
        slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == req.slot_id).one_or_none()
        shift = db.query(ScheduleShift).filter(ScheduleShift.id == req.shift_id).one_or_none()
        rep = db.query(User).filter(User.id == req.rep_user_id).one_or_none()
        if not (slot and shift and rep):
            return {"request_id": request_id, "skipped": "missing_relation"}
        sent = schedule_notifications.notify_drop_request_submitted(db, req, slot, shift, rep)
        return {"request_id": request_id, "emails_sent": sent}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"drop_request_submitted_emails failed for request {request_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.drop_request_resolved_email",
    max_retries=2,
    default_retry_delay=30,
)
def drop_request_resolved_email(self, request_id: str, approved: bool) -> dict:
    """Email the rep with the resolution of their drop request."""
    from app.models.sqlalchemy_models import ScheduleDropRequest
    db = SessionLocal()
    try:
        req = db.query(ScheduleDropRequest).filter(ScheduleDropRequest.id == request_id).one_or_none()
        if req is None:
            return {"request_id": request_id, "skipped": "not_found"}
        slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == req.slot_id).one_or_none()
        shift = db.query(ScheduleShift).filter(ScheduleShift.id == req.shift_id).one_or_none()
        rep = db.query(User).filter(User.id == req.rep_user_id).one_or_none()
        if not (slot and shift and rep):
            return {"request_id": request_id, "skipped": "missing_relation"}
        ok = schedule_notifications.notify_drop_request_resolved(
            db, req, slot, shift, rep, approved=approved,
        )
        return {"request_id": request_id, "approved": approved, "sent": bool(ok)}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"drop_request_resolved_email failed for request {request_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.weekly_schedule_locked_email",
    max_retries=2,
    default_retry_delay=30,
)
def weekly_schedule_locked_email(
    self, user_id: int, org_id: str, week_start_iso: str, week_end_iso: str,
) -> dict:
    """
    Fires when a rep hits their weekly cap on a claim — sends the "your shifts
    this week" confirmation. The service hands us the user_id + window; we
    re-query the assignments inside the task so the snapshot is current.
    """
    from datetime import datetime as _dt
    db = SessionLocal()
    try:
        week_start = _dt.fromisoformat(week_start_iso).date()
        week_end = _dt.fromisoformat(week_end_iso).date()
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
        user = db.query(User).filter(User.id == user_id).one_or_none()
        if user is None or not user.email:
            return {"user_id": user_id, "skipped": "no_user_or_email"}
        ok = schedule_notifications.notify_weekly_schedule(
            user, week_start, week_end, list(rows),
        )
        return {"user_id": user_id, "shifts_count": len(rows), "sent": bool(ok)}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"weekly_schedule_locked_email failed for user {user_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# publish_shift_emails — Phase 4. Identical pattern.
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.publish_shift_emails",
    max_retries=2,
    default_retry_delay=30,
)
def publish_shift_emails(self, shift_id: str) -> dict:
    """
    Fan out the publish notification for a single shift.

    Looks up the shift + slots fresh from the DB (don't trust state passed
    over the wire — the shift may have been edited or cancelled between
    enqueue and dispatch).
    """
    db = SessionLocal()
    try:
        shift = (
            db.query(ScheduleShift)
            .options(joinedload(ScheduleShift.slots))
            .filter(ScheduleShift.id == shift_id)
            .one_or_none()
        )
        if shift is None:
            logger.warning(f"publish_shift_emails: shift {shift_id} no longer exists")
            return {"shift_id": shift_id, "skipped": "not_found"}
        if shift.status != "published":
            logger.info(
                f"publish_shift_emails: shift {shift_id} status={shift.status}, skipping"
            )
            return {"shift_id": shift_id, "skipped": "not_published"}
        sent = schedule_notifications.notify_shift_published(db, shift)
        return {"shift_id": shift_id, "emails_sent": sent}
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"publish_shift_emails failed for shift {shift_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# send_shift_reminders
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.send_shift_reminders",
)
def send_shift_reminders(self) -> dict:
    """
    Email a reminder to every rep with a claimed/assigned slot starting tomorrow.

    Selection: published shifts on (today + 1d), slot status in
    (claimed, assigned), assigned_user has an email + is active.

    Suppression is checked by EmailService.send_email so we don't repeat
    it here. Re-running on the same day will resend reminders — Phase 4
    deliberately keeps it simple; a "reminder_sent_at" column can be added
    later if double-sends become noisy.
    """
    target_date = date.today() + timedelta(days=_REMINDER_LEAD_DAYS)
    db = SessionLocal()
    email = EmailService()
    try:
        rows = (
            db.query(ScheduleSlot, ScheduleShift, User)
            .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
            .join(User, User.id == ScheduleSlot.assigned_user_id)
            .filter(
                ScheduleShift.status == "published",
                ScheduleShift.shift_date == target_date,
                ScheduleSlot.status.in_(("claimed", "assigned")),
                User.is_active.is_(True),
                User.email.isnot(None),
            )
            .all()
        )

        sent = 0
        for slot, shift, user in rows:
            if not user.email:
                continue
            subject = f"Reminder: {shift.name} tomorrow"
            body = schedule_notifications._html(
                f"<h2 style=\"margin:0 0 8px\">Heads up — you're on tomorrow</h2>"
                f"<p style=\"margin:0\">{shift.name} ({slot.task_name}) on "
                f"{schedule_notifications._shift_window(shift)}.</p>",
                cta_label="View schedule",
            )
            if email.send_email(user.email, subject, body):
                sent += 1

        logger.info(
            f"send_shift_reminders: target_date={target_date} reminders_sent={sent} candidates={len(rows)}"
        )
        return {"target_date": target_date.isoformat(), "reminders_sent": sent, "candidates": len(rows)}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# send_weekly_schedule_digest
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.send_weekly_schedule_digest",
)
def send_weekly_schedule_digest(self) -> dict:
    """
    Email each rep a consolidated list of their shifts for the upcoming week.

    Runs Sunday afternoons so reps wake up Monday knowing what's on their
    plate. Selection: published shifts dated [today+1, today+7] with a
    slot assigned to the rep (claimed or admin-assigned).

    One email per rep with any shifts in the window. Reps with zero shifts
    get nothing — silence is the right signal there.
    """
    week_start = date.today() + timedelta(days=1)
    week_end = week_start + timedelta(days=6)
    db = SessionLocal()
    try:
        rows = (
            db.query(ScheduleSlot, ScheduleShift, User)
            .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
            .join(User, User.id == ScheduleSlot.assigned_user_id)
            .filter(
                ScheduleShift.status == "published",
                ScheduleShift.shift_date >= week_start,
                ScheduleShift.shift_date <= week_end,
                ScheduleSlot.status.in_(("claimed", "assigned")),
                User.is_active.is_(True),
                User.email.isnot(None),
            )
            .order_by(User.id, ScheduleShift.shift_date, ScheduleShift.start_time)
            .all()
        )

        # Group (slot, shift) pairs by user.
        by_user: dict[int, list[tuple[ScheduleSlot, ScheduleShift]]] = {}
        users_by_id: dict[int, User] = {}
        for slot, shift, user in rows:
            by_user.setdefault(user.id, []).append((slot, shift))
            users_by_id[user.id] = user

        sent = 0
        for user_id, pairs in by_user.items():
            user = users_by_id[user_id]
            if schedule_notifications.notify_weekly_schedule(
                user, week_start, week_end, pairs,
            ):
                sent += 1

        logger.info(
            f"send_weekly_schedule_digest: window={week_start}..{week_end} "
            f"reps={len(by_user)} sent={sent}"
        )
        return {
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "reps_with_shifts": len(by_user),
            "digests_sent": sent,
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# expand_active_templates
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.expand_active_templates",
)
def expand_active_templates(self) -> dict:
    """
    Roll the materialization horizon forward by 4 weeks for every active template.

    Idempotent — `schedule_service.expand_template` skips dates already
    present, so each daily run only generates the day's new tail. The
    org_id loop is explicit; we don't trust RLS here because the worker
    runs without a user context.

    Reports a per-org tally of generated/skipped for observability.
    """
    until = date.today() + timedelta(weeks=_EXPAND_HORIZON_WEEKS)
    db = SessionLocal()
    try:
        templates = (
            db.query(ScheduleTemplate)
            .filter(ScheduleTemplate.status == "active")
            .all()
        )

        results: dict[str, dict] = {}
        total_generated = 0
        for template in templates:
            ctx = SimpleNamespace(
                org_id=template.organization_id,
                user=SimpleNamespace(id=template.created_by_user_id),
            )
            try:
                resp = schedule_service.expand_template(db, ctx, template.id, until)
                results.setdefault(template.organization_id, {"generated": 0, "skipped": 0})
                results[template.organization_id]["generated"] += resp.generated_shifts
                results[template.organization_id]["skipped"] += resp.skipped_existing
                total_generated += resp.generated_shifts
            except Exception as exc:  # noqa: BLE001 — one bad template shouldn't block the rest
                logger.warning(
                    "expand_active_templates: template {tid} failed: {err}",
                    tid=template.id,
                    err=exc,
                )

        logger.info(
            f"expand_active_templates: horizon={until} templates={len(templates)} generated={total_generated}"
        )
        return {
            "horizon_end": until.isoformat(),
            "templates_processed": len(templates),
            "total_generated": total_generated,
            "by_org": results,
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# expand_active_rotations (Phase 4 — rotation engine)
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.schedule_tasks.expand_active_rotations",
)
def expand_active_rotations(self) -> dict:
    """
    Roll the rotation materialization horizon forward by 4 weeks for every
    active ScheduleRotation across every org. Mirrors the template
    expansion task — idempotent (existing shifts skipped), per-org loop.

    Runs nightly at 2:15am UTC, 15 minutes after the template expansion
    so they don't contend on the same DB session.
    """
    from app.models.sqlalchemy_models import ScheduleRotation
    from app.services.rotation_materialization import materialize_rotation

    horizon = date.today() + timedelta(weeks=_EXPAND_HORIZON_WEEKS)
    db = SessionLocal()
    try:
        rotations = (
            db.query(ScheduleRotation)
            .filter(ScheduleRotation.status == "active")
            .all()
        )

        results: dict[str, dict] = {}
        total_shifts = 0
        for rotation in rotations:
            ctx = SimpleNamespace(
                org_id=rotation.organization_id,
                user=SimpleNamespace(id=rotation.created_by_user_id),
            )
            try:
                resp = materialize_rotation(
                    db=db,
                    ctx=ctx,
                    rotation_id=rotation.id,
                    horizon_end=horizon,
                    actor_user_id=rotation.created_by_user_id,
                    publish=True,
                )
                results.setdefault(rotation.organization_id, {"shifts": 0, "slots": 0})
                results[rotation.organization_id]["shifts"] += resp.get("shifts_created", 0)
                results[rotation.organization_id]["slots"] += resp.get("slots_created", 0)
                total_shifts += resp.get("shifts_created", 0)
            except Exception as exc:  # noqa: BLE001 — one bad rotation shouldn't block the rest
                logger.warning(
                    "expand_active_rotations: rotation {rid} failed: {err}",
                    rid=rotation.id,
                    err=exc,
                )

        logger.info(
            f"expand_active_rotations: horizon={horizon} "
            f"rotations={len(rotations)} shifts_created={total_shifts}"
        )
        return {
            "horizon_end": horizon.isoformat(),
            "rotations_processed": len(rotations),
            "total_shifts_created": total_shifts,
            "by_org": results,
        }
    finally:
        db.close()
