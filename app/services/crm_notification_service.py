"""
CRM Notification Service — dispatches in-app and email notifications for CRM events.

Uses the existing Notification model and email_service infrastructure.
"""

from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.crm_models import CRMNotificationPref
from app.models.sqlalchemy_models import Notification, User


CRM_EVENT_TYPES = [
    "lead_assigned",
    "status_changed",
    "task_due",
    "task_overdue",
    "no_activity",
    "lead_created",
    "note_added",
    # VOB Dashboard — legacy (kept for existing pref rows)
    "vob_complete",
    "vob_denied",
    "vob_assigned",
    # VOB Dashboard — 6-stage workflow
    "vob_sent",
    "vob_in_progress",
    "vob_pending_approval",
    "vob_approved",
    "vob_expired",
    # Messaging / Chatter
    "mention",
    # Admin Alerts / Admit Process
    "admit_pending",
    # Clinical Pre-Screen
    "clinical_review",
    "clinical_cleared",
    # Workflow actions (catch-all for workflow engine notifications)
    "workflow_action",
    # Follow — notifies followers when a lead they follow is changed
    "lead_followed_update",
    # Internal Messenger — new message in a lead chat room
    "messenger_message",
    # Pitch notes — closer submitted a pitch note
    "pitch_note_complete",
    # Refer out — lead referred to an external facility
    "refer_out",
    # Admit alert — in-app bell when a lead is marked admitted
    "admit_alert",
]

# Default preferences when no explicit pref row exists
DEFAULT_PREFS = {
    "lead_assigned": {"in_app": True, "email": False},
    "status_changed": {"in_app": True, "email": False},
    "task_due": {"in_app": True, "email": False},
    "task_overdue": {"in_app": True, "email": True},
    "no_activity": {"in_app": True, "email": False},
    "lead_created": {"in_app": False, "email": False},
    "note_added": {"in_app": False, "email": False},
    "vob_complete": {"in_app": True, "email": True},
    "vob_denied": {"in_app": True, "email": True},
    "vob_assigned": {"in_app": True, "email": True},
    "mention": {"in_app": True, "email": True},
    "admit_pending": {"in_app": True, "email": True},
    "clinical_review": {"in_app": True, "email": True},
    "clinical_cleared": {"in_app": True, "email": True},
    "workflow_action": {"in_app": True, "email": False},
    "lead_followed_update": {"in_app": True, "email": False},
    "messenger_message": {"in_app": True, "email": True},
    # 6-stage VOB
    "vob_sent": {"in_app": True, "email": True},
    "vob_in_progress": {"in_app": True, "email": True},
    "vob_pending_approval": {"in_app": True, "email": True},
    "vob_approved": {"in_app": True, "email": True},
    # Pitch / Refer
    "pitch_note_complete": {"in_app": True, "email": True},
    "refer_out": {"in_app": True, "email": True},
    # Admit alert — bell only; welcome letter + admin alert emails sent via templates
    "admit_alert": {"in_app": True, "email": False},
    # VOB expired — managers-only terminal state
    "vob_expired": {"in_app": True, "email": True},
}


def get_user_crm_pref(db: Session, user_id: int, event_type: str) -> dict:
    """Get a user's notification preference for a CRM event type.

    Lookup order (R7):
      1. User row in crm_notification_prefs            — explicit opt-in/out
      2. Row in crm_notification_pref_defaults         — DB-editable default
      3. DEFAULT_PREFS dict below                      — Python last-resort
         (kept so a stale or rolled-back migration can never break runtime)
    """
    pref = db.query(CRMNotificationPref).filter(
        CRMNotificationPref.user_id == user_id,
        CRMNotificationPref.event_type == event_type,
    ).first()

    if pref:
        return {"in_app": pref.in_app_enabled, "email": pref.email_enabled}

    # DB defaults table — added so operators can tune defaults without a deploy.
    # Lazy import avoids a hard dependency for unit tests that haven't seeded
    # the table.
    try:
        from app.models.sqlalchemy_models import CRMNotificationPrefDefault
        row = db.query(CRMNotificationPrefDefault).filter(
            CRMNotificationPrefDefault.event_type == event_type,
        ).first()
        if row:
            return {"in_app": row.in_app_enabled, "email": row.email_enabled}
    except Exception as e:  # pragma: no cover - missing table on rollback
        logger.debug(f"crm_notification_pref_defaults lookup failed for {event_type}: {e}")

    return DEFAULT_PREFS.get(event_type, {"in_app": True, "email": False})


def notify_crm_event(
    db: Session,
    org_id: str,
    event_type: str,
    target_user_id: int,
    title: str,
    message: str,
    extra_data: Optional[dict] = None,
    facility_id: Optional[str] = None,
    *,
    force_email: bool = False,
):
    """
    Send a CRM notification to a user, respecting their preferences.

    Creates an in-app Notification row and optionally queues an email.

    Epic 12 Phase 3.10 — when `facility_id` is provided (or already
    present in `extra_data`), the Notification's `extra_data` is
    augmented with it so the notification list can filter by the
    user's currently selected facility. Pass None for org-level events
    (billing, system) — those should remain visible across all
    facility selections.

    force_email overrides the user's email pref. Used for manager-targeted
    system events (VOB status changes, lead stage changes) where the recipient
    is included by virtue of their role, not their personal opt-in.
    """
    if not target_user_id:
        return

    prefs = get_user_crm_pref(db, target_user_id, event_type)
    email_enabled = prefs["email"] or force_email

    # Phase 3.10 — fold facility_id into extra_data so the notification
    # list filter can find it without a schema change.
    payload = dict(extra_data or {})
    if facility_id is not None and "facility_id" not in payload:
        payload["facility_id"] = facility_id

    if prefs["in_app"]:
        # Why: db.flush() inside the outer caller's transaction can blow up the
        # WHOLE transaction if this INSERT errors (FK violation on a stale
        # user_id, RLS rejection, etc.). The caller's try/except then catches
        # the exception — but SQLAlchemy leaves the Session in a pending-rollback
        # state and the next db.commit() in the route handler raises
        # PendingRollbackError, returning a 500 OUTSIDE the FastAPI exception
        # handler chain — which means the response misses CORS headers and the
        # browser shows "Failed to fetch". Run the INSERT inside a SAVEPOINT so
        # a failure here only rolls back the notification, not the caller's tx.
        # How to apply: any in-band side-effect that calls db.add/flush from
        # within a caller's transaction should use begin_nested() like this.
        # Epic 12: extra_data=payload carries the facility_id fold-in above.
        try:
            with db.begin_nested():
                notification = Notification(
                    organization_id=org_id,
                    user_id=target_user_id,
                    title=title,
                    message=message,
                    notification_type=f"crm_{event_type}",
                    severity="info",
                    extra_data=payload,
                )
                db.add(notification)
            logger.debug(f"CRM notification created: {event_type} for user {target_user_id}")
        except Exception as e:
            logger.warning(
                f"In-app notification insert failed for user {target_user_id} "
                f"(event={event_type}, org={org_id}): {type(e).__name__}: {e}"
            )

    if email_enabled:
        try:
            user = db.query(User).filter(User.id == target_user_id).first()
            if user and user.email:
                from app.services.email_service import email_service
                from app.services.crm_event_templates import render_crm_event_email

                link = _build_event_deep_link(event_type, extra_data or {}, user, db=db)
                subject, body_html, body_text = render_crm_event_email(
                    db,
                    org_id,
                    event_type,
                    title=title,
                    message=message,
                    link=link,
                    user_first_name=getattr(user, "first_name", None),
                )
                email_service.send_email(
                    to_email=user.email,
                    subject=subject,
                    body_html=body_html,
                    body_text=body_text,
                    template_name=f"event_{event_type}",
                    organization_id=org_id,
                    user_id=target_user_id,
                )
                logger.debug(f"CRM email sent to {user.email} for {event_type}")
        except Exception as e:
            logger.error(f"Failed to send CRM email notification: {e}")


def _is_biller_recipient(db: Optional[Session], user_id: Optional[int]) -> bool:
    """True if the user has an active biller-role membership in any org.

    Billers can only reach the biller portal — they get redirected away from
    /saas/crm/* paths — so notifications must point them at /saas/biller/...
    instead. We do the lookup defensively (best-effort) so a missing db or
    transient query failure falls back to the non-biller link.
    """
    if not db or not user_id:
        return False
    try:
        from app.models.sqlalchemy_models import OrganizationMember
        return db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user_id,
            OrganizationMember.role == 'biller',
            OrganizationMember.status == 'active',
        ).first() is not None
    except Exception:
        return False


def _build_event_deep_link(
    event_type: str,
    extra_data: dict,
    recipient: Optional[User] = None,
    db: Optional[Session] = None,
) -> Optional[str]:
    """Build a deep-link URL for an emailed CRM notification.

    Routing by audience:
    - Billers (OrganizationMember.role='biller') get /saas/biller/queue links
      because every other /saas/crm path snaps them back to the portal.
    - Other SaaS users (User.user_type == 'saas') get /saas/crm/... paths.
    - Internal users get /crm/... paths.

    Pulls base URL from settings.FRONTEND_URL.
    """
    from app.core.config import settings
    base = (settings.FRONTEND_URL or "https://www.clarionlabs.ai").rstrip("/")

    is_biller = _is_biller_recipient(db, recipient.id if recipient else None)
    is_saas = bool(recipient and recipient.user_type == "saas")
    crm_root = "/saas/crm" if is_saas else "/crm"
    lead_id = extra_data.get("lead_id")
    vob_id = extra_data.get("vob_id")

    # ── Biller routing — they can't reach prospect/lead pages at all ────
    if is_biller:
        # All biller events route into the queue; vob_id is preserved as a
        # query param so the drawer can auto-open once Phase 3.5 wires URL
        # state. /messages handles @mentions and messenger events.
        if event_type in ("mention", "messenger_message"):
            return f"{base}/saas/messages"
        if vob_id:
            return f"{base}/saas/biller/queue?vob={vob_id}"
        return f"{base}/saas/biller/queue"

    if event_type == "mention":
        room_id = extra_data.get("room_id")
        if room_id and lead_id:
            return f"{base}{crm_root}/prospects/{lead_id}?room={room_id}"
        if lead_id:
            return f"{base}{crm_root}/prospects/{lead_id}"
        return None
    if event_type == "messenger_message":
        room_id = extra_data.get("room_id")
        if lead_id:
            qs = f"?room={room_id}" if room_id else ""
            return f"{base}{crm_root}/prospects/{lead_id}{qs}"
        return None
    if event_type in ("vob_sent", "vob_in_progress", "vob_pending_approval",
                      "vob_approved", "vob_complete", "vob_denied", "vob_assigned"):
        if vob_id:
            return f"{base}{crm_root}/vob-dashboard?vob={vob_id}"
        return f"{base}{crm_root}/vob-dashboard"
    if lead_id:
        return f"{base}{crm_root}/prospects/{lead_id}"
    return None


def notify_managers(
    db: Session,
    org_id: str,
    event_type: str,
    title: str,
    message: str,
    extra_data: Optional[dict] = None,
    facility_id: Optional[str] = None,
    *,
    force_email: bool = False,
):
    """
    Send a CRM notification to all admin/owner users in the organization.

    Used for events that require manager attention (VOB in-progress,
    pitch notes, refer-outs, etc.). When `facility_id` is provided it is
    propagated into each notification's `extra_data` so the facility
    filter on the notification list can scope correctly (Epic 12 Phase
    3.10).

    force_email=True overrides individual prefs so admins always receive an
    email for system events they're recipients of solely because of their
    role (e.g. VOB status changes, lead stage changes).
    """
    from app.models.sqlalchemy_models import OrganizationMember

    try:
        members = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.status == "active",
                OrganizationMember.role.in_(["admin", "owner"]),
            )
            .all()
        )

        for member in members:
            notify_crm_event(
                db, org_id, event_type, member.user_id,
                title=title, message=message, extra_data=extra_data,
                facility_id=facility_id,
                force_email=force_email,
            )

        logger.debug(f"notify_managers: {event_type} sent to {len(members)} managers in org {org_id}")
    except Exception as e:
        logger.warning(f"notify_managers failed for {event_type}: {e}")


def notify_billers(
    db: Session,
    org_id: str,
    event_type: str,
    title: str,
    message: str,
    extra_data: Optional[dict] = None,
    facility_id: Optional[str] = None,
    *,
    force_email: bool = False,
):
    """
    Send a CRM notification to all biller-role users in the organization.

    Falls back to admins/owners when the org has no biller users — otherwise
    a "Send to Biller Queue" action would silently drop on the floor for orgs
    that handle VOBs in-house. `facility_id` is propagated through (Epic 12
    Phase 3.10) so billers can filter notifications by facility.

    force_email propagates to both the biller recipients and the manager
    fallback so role-driven events (e.g. VOB status changes) reliably email
    regardless of individual prefs.
    """
    from app.models.sqlalchemy_models import OrganizationMember

    try:
        billers = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.status == "active",
                OrganizationMember.role == "biller",
            )
            .all()
        )

        if not billers:
            # No external biller — managers handle VOBs themselves.
            notify_managers(
                db, org_id, event_type, title, message, extra_data,
                facility_id=facility_id,
                force_email=force_email,
            )
            return

        for member in billers:
            notify_crm_event(
                db, org_id, event_type, member.user_id,
                title=title, message=message, extra_data=extra_data,
                facility_id=facility_id,
                force_email=force_email,
            )

        logger.debug(f"notify_billers: {event_type} sent to {len(billers)} billers in org {org_id}")
    except Exception as e:
        logger.warning(f"notify_billers failed for {event_type}: {e}")
