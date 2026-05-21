"""
Schedule module — transactional email notifications.

Phase 2 sends synchronously inside the originating request so admins
get an immediate confirmation that the email queue accepted the
message. Phase 4 will move the publish fan-out to a Celery task so a
single request doesn't sit waiting for 50 SMTP round-trips.

All HTML bodies are built inline using the same conventions as the
rest of the codebase (no separate template files). Suppression checks
happen inside ``EmailService.send_email``.
"""
from __future__ import annotations

from datetime import date, time
from typing import Iterable

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    OrganizationMember,
    ScheduleShift,
    ScheduleSlot,
    User,
)
from app.services.email_service import EmailService


_email = EmailService()


# ---------------------------------------------------------------------------
# Recipient lookup helpers
# ---------------------------------------------------------------------------

def _active_org_users(db: Session, organization_id: str) -> list[User]:
    """Active members of the org with non-empty emails."""
    rows = (
        db.query(User)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .filter(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.status == "active",
            User.is_active.is_(True),
            User.email.isnot(None),
        )
        .all()
    )
    return [u for u in rows if u.email]


def _active_org_admins(db: Session, organization_id: str) -> list[User]:
    """Admin/owner/manager members for admin-targeted notifications."""
    rows = (
        db.query(User)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .filter(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.status == "active",
            OrganizationMember.role.in_(("owner", "admin", "manager")),
            User.is_active.is_(True),
        )
        .all()
    )
    return [u for u in rows if u.email]


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _fmt_time(t: time) -> str:
    h = t.hour
    suffix = "PM" if h >= 12 else "AM"
    h12 = ((h + 11) % 12) + 1
    return f"{h12}:{t.minute:02d} {suffix}"


def _fmt_date(d: date) -> str:
    return d.strftime("%A, %B %-d")


def _shift_window(shift: ScheduleShift) -> str:
    return (
        f"{_fmt_date(shift.shift_date)} · "
        f"{_fmt_time(shift.start_time)}–{_fmt_time(shift.end_time)}"
    )


def _html(body: str, cta_label: str | None = None) -> str:
    """Wrap a body fragment in a minimal Clarion-styled email shell."""
    cta_html = ""
    if cta_label:
        cta_html = (
            f'<p style="margin-top:24px"><a href="https://www.clarionlabs.ai/schedule" '
            f'style="background:#1d4ed8;color:#fff;padding:10px 18px;'
            f'border-radius:8px;text-decoration:none;font-weight:600">'
            f"{cta_label}</a></p>"
        )
    return (
        '<div style="font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;'
        'color:#0f172a;max-width:560px;margin:0 auto;padding:24px">'
        f"{body}{cta_html}"
        '<p style="margin-top:32px;font-size:12px;color:#64748b">— ClarionLabs Schedule</p>'
        "</div>"
    )


# ---------------------------------------------------------------------------
# Notification triggers
# ---------------------------------------------------------------------------

def notify_shift_published(db: Session, shift: ScheduleShift) -> int:
    """
    Notify the right audience that a shift was just published.

    - ``open_claim`` mode → all active org members who can see the schedule
      (we don't filter by capability here; the email is informational and the
      backend gate still applies if they try to claim something they can't)
    - ``assigned`` mode → only the users who have a slot pre-assigned to them

    Returns the number of recipient emails attempted.
    """
    if shift.pick_mode == "assigned":
        # Send to each assignee on a slot, deduplicated.
        assignee_ids = {s.assigned_user_id for s in shift.slots if s.assigned_user_id}
        if not assignee_ids:
            return 0
        recipients = db.query(User).filter(User.id.in_(assignee_ids)).all()
        subject = f"You've been scheduled: {shift.name}"
        body = _html(
            f"<h2 style=\"margin:0 0 8px\">You're scheduled</h2>"
            f"<p style=\"margin:0\">You've been assigned to <strong>{shift.name}</strong> on "
            f"{_shift_window(shift)}.</p>",
            cta_label="View schedule",
        )
    else:
        recipients = _active_org_users(db, shift.organization_id)
        if not recipients:
            return 0
        slot_count = sum(1 for s in shift.slots if s.status == "open")
        subject = f"New shifts available — {_fmt_date(shift.shift_date)}"
        body = _html(
            f"<h2 style=\"margin:0 0 8px\">New shift open for claims</h2>"
            f"<p style=\"margin:0\"><strong>{shift.name}</strong> · {_shift_window(shift)}</p>"
            f"<p style=\"margin:8px 0 0\">{slot_count} open slot{'s' if slot_count != 1 else ''}. "
            f"First-come, first-served.</p>",
            cta_label="Claim a slot",
        )

    return _send_to(recipients, subject, body)


def notify_slot_assigned(db: Session, slot: ScheduleSlot, shift: ScheduleShift) -> bool:
    """Email the rep who was just assigned a slot. Returns True on success."""
    if not slot.assigned_user_id:
        return False
    user = db.query(User).filter(User.id == slot.assigned_user_id).first()
    if not user or not user.email:
        return False
    subject = f"You've been scheduled: {shift.name}"
    body = _html(
        f"<h2 style=\"margin:0 0 8px\">You're scheduled</h2>"
        f"<p style=\"margin:0\">An admin added you to <strong>{shift.name}</strong> "
        f"({slot.task_name}) on {_shift_window(shift)}.</p>",
        cta_label="View schedule",
    )
    return _email.send_email(user.email, subject, body)


def notify_weekly_schedule(
    user: User,
    week_start: date,
    week_end: date,
    slots: list[tuple[ScheduleSlot, ScheduleShift]],
) -> bool:
    """
    Send a single rep their consolidated schedule for the upcoming week.

    ``slots`` is a pre-fetched list of (slot, shift) pairs assigned to this
    rep, ordered by shift_date + start_time. The Celery task does the
    grouping so this helper stays pure.

    Returns True if an email was sent (suppression list / no email →
    short-circuits to False).
    """
    if not user.email or not slots:
        return False

    rows_html = []
    for slot, shift in slots:
        rows_html.append(
            "<tr>"
            f"<td style=\"padding:6px 12px 6px 0;color:#475569;white-space:nowrap\">"
            f"{_fmt_date(shift.shift_date)}</td>"
            f"<td style=\"padding:6px 12px 6px 0;color:#475569;white-space:nowrap\">"
            f"{_fmt_time(shift.start_time)}–{_fmt_time(shift.end_time)}</td>"
            f"<td style=\"padding:6px 0;color:#0f172a\"><strong>{shift.name}</strong> "
            f"<span style=\"color:#64748b\">· {slot.task_name}</span></td>"
            "</tr>"
        )

    body = _html(
        f"<h2 style=\"margin:0 0 8px\">Your shifts this week</h2>"
        f"<p style=\"margin:0 0 16px;color:#64748b\">"
        f"{week_start.strftime('%b %-d')} – {week_end.strftime('%b %-d, %Y')} · "
        f"{len(slots)} shift{'s' if len(slots) != 1 else ''} scheduled.</p>"
        '<table style="border-collapse:collapse;width:100%;font-size:14px">'
        f"{''.join(rows_html)}"
        "</table>",
        cta_label="View full schedule",
    )
    subject = f"Your shifts this week ({week_start.strftime('%b %-d')} – {week_end.strftime('%b %-d')})"
    return _email.send_email(user.email, subject, body)


def notify_slot_claimed(db: Session, slot: ScheduleSlot, shift: ScheduleShift) -> int:
    """Confirmation email to the claimer + heads-up to org admins."""
    sent = 0
    if slot.assigned_user_id:
        user = db.query(User).filter(User.id == slot.assigned_user_id).first()
        if user and user.email:
            subject = f"Confirmed: {shift.name}"
            body = _html(
                "<h2 style=\"margin:0 0 8px\">You claimed a slot</h2>"
                f"<p style=\"margin:0\">You're on <strong>{shift.name}</strong> "
                f"({slot.task_name}) on {_shift_window(shift)}.</p>",
                cta_label="View schedule",
            )
            if _email.send_email(user.email, subject, body):
                sent += 1

    admins = _active_org_admins(db, shift.organization_id)
    if admins:
        claimer_name = "A rep"
        if slot.assigned_user_id:
            row = db.query(User.full_name, User.email).filter(User.id == slot.assigned_user_id).first()
            if row:
                claimer_name = row[0] or row[1] or claimer_name
        subject = f"{claimer_name} claimed a slot on {shift.name}"
        body = _html(
            "<h2 style=\"margin:0 0 8px\">Slot claimed</h2>"
            f"<p style=\"margin:0\">{claimer_name} just claimed <strong>{slot.task_name}</strong> "
            f"on {shift.name} ({_shift_window(shift)}).</p>",
        )
        sent += _send_to(admins, subject, body)
    return sent


def notify_clock_event(
    db: Session,
    slot: ScheduleSlot,
    shift: ScheduleShift,
    rep: User,
    event: str,  # 'in' | 'out'
) -> int:
    """
    Alert org admins each time a rep clocks in or out.

    Lightweight informational email — admins use the time-tracking
    surface for the canonical record. The email is the real-time
    pulse signal so admins notice if someone fails to show.
    """
    admins = _active_org_admins(db, shift.organization_id)
    if not admins:
        return 0
    name = rep.full_name or rep.email or "A rep"

    if event == "in":
        subject = f"{name} clocked in — {shift.name}"
        action_line = (
            f"<strong>{name}</strong> just clocked in for "
            f"<strong>{slot.task_name}</strong> on {shift.name} "
            f"({_shift_window(shift)})."
        )
        ts = slot.clocked_in_at
    else:
        duration_min: Optional[int] = None  # type: ignore[name-defined]
        if slot.clocked_in_at and slot.clocked_out_at:
            duration_min = int(
                (slot.clocked_out_at - slot.clocked_in_at).total_seconds() / 60
            )
        subject = f"{name} clocked out — {shift.name}"
        dur_html = (
            f" ({duration_min}m on shift)"
            if duration_min is not None
            else ""
        )
        action_line = (
            f"<strong>{name}</strong> clocked out of "
            f"<strong>{slot.task_name}</strong> on {shift.name}{dur_html}."
        )
        ts = slot.clocked_out_at

    ts_line = (
        f"<p style=\"margin:8px 0 0;color:#64748b;font-size:12px\">"
        f"Server time: {ts.strftime('%Y-%m-%d %H:%M:%S UTC') if ts else '—'}"
        "</p>"
    )
    body = _html(
        f"<h2 style=\"margin:0 0 8px\">Clock {event}</h2>"
        f"<p style=\"margin:0\">{action_line}</p>{ts_line}",
    )
    return _send_to(admins, subject, body)


# Optional dependency hint for the type stub at the top of this helper.
from typing import Optional  # noqa: E402 — kept near use for editor jumps


def notify_drop_request_submitted(
    db: Session,
    req,  # ScheduleDropRequest — typed loose to avoid circular import
    slot: ScheduleSlot,
    shift: ScheduleShift,
    rep: User,
) -> int:
    """Alert org admins that a rep wants out of a claimed slot."""
    admins = _active_org_admins(db, shift.organization_id)
    if not admins:
        return 0
    name = rep.full_name or rep.email or "A rep"
    reason_html = (
        f"<p style=\"margin:8px 0 0;color:#475569;font-style:italic\">{req.reason}</p>"
        if req.reason
        else ""
    )
    subject = f"Drop request from {name} — {shift.name}"
    body = _html(
        "<h2 style=\"margin:0 0 8px\">Drop request awaiting review</h2>"
        f"<p style=\"margin:0\"><strong>{name}</strong> wants out of "
        f"<strong>{slot.task_name}</strong> on {shift.name} "
        f"({_shift_window(shift)}).</p>"
        f"{reason_html}",
        cta_label="Review request",
    )
    return _send_to(admins, subject, body)


def notify_drop_request_resolved(
    db: Session,
    req,  # ScheduleDropRequest
    slot: ScheduleSlot,
    shift: ScheduleShift,
    rep: User,
    approved: bool,
) -> bool:
    """Email the rep with the resolution (approved=dropped, denied=still on shift)."""
    if not rep.email:
        return False
    if approved:
        subject = f"You're off: {shift.name}"
        body = _html(
            "<h2 style=\"margin:0 0 8px\">Drop approved</h2>"
            f"<p style=\"margin:0\">An admin approved your drop request for "
            f"<strong>{slot.task_name}</strong> on {shift.name} "
            f"({_shift_window(shift)}). You're no longer on the shift.</p>",
        )
    else:
        subject = f"Drop request denied — {shift.name}"
        body = _html(
            "<h2 style=\"margin:0 0 8px\">Drop request denied</h2>"
            f"<p style=\"margin:0\">An admin denied your drop request for "
            f"<strong>{slot.task_name}</strong> on {shift.name} "
            f"({_shift_window(shift)}). You're still expected to cover this shift.</p>"
            "<p style=\"margin:8px 0 0;color:#64748b\">"
            "Talk to your admin if there's a conflict — they can override the schedule manually."
            "</p>",
            cta_label="View schedule",
        )
    return _email.send_email(rep.email, subject, body)


def notify_slot_released(db: Session, slot: ScheduleSlot, shift: ScheduleShift, releaser: User) -> int:
    """Notify admins that a rep released a previously claimed slot."""
    admins = _active_org_admins(db, shift.organization_id)
    if not admins:
        return 0
    name = releaser.full_name or releaser.email or "A rep"
    subject = f"{name} released a slot on {shift.name}"
    body = _html(
        "<h2 style=\"margin:0 0 8px\">Slot released</h2>"
        f"<p style=\"margin:0\">{name} released <strong>{slot.task_name}</strong> "
        f"on {shift.name} ({_shift_window(shift)}). The slot is open for claim again.</p>",
    )
    return _send_to(admins, subject, body)


def notify_shift_cancelled(db: Session, shift: ScheduleShift) -> int:
    """Email everyone who had a slot on a now-cancelled shift."""
    assignee_ids = {s.assigned_user_id for s in shift.slots if s.assigned_user_id}
    if not assignee_ids:
        return 0
    recipients = db.query(User).filter(User.id.in_(assignee_ids)).all()
    subject = f"Shift cancelled: {shift.name}"
    body = _html(
        f"<h2 style=\"margin:0 0 8px\">Shift cancelled</h2>"
        f"<p style=\"margin:0\">Your shift <strong>{shift.name}</strong> on "
        f"{_shift_window(shift)} has been cancelled by an admin.</p>"
        '<p style="margin:8px 0 0">No action required.</p>',
    )
    return _send_to(recipients, subject, body)


# ---------------------------------------------------------------------------
# Internal
# ---------------------------------------------------------------------------

def _send_to(recipients: Iterable[User], subject: str, body_html: str) -> int:
    attempted = 0
    for user in recipients:
        if not user.email:
            continue
        try:
            _email.send_email(user.email, subject, body_html)
            attempted += 1
        except Exception as exc:  # noqa: BLE001 — never let email block the request
            logger.warning(
                "schedule_notifications: send failed for {email}: {err}",
                email=user.email,
                err=exc,
            )
    return attempted
