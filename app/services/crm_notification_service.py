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
    # VOB Dashboard
    "vob_complete",
    "vob_denied",
    "vob_assigned",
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
}


def get_user_crm_pref(db: Session, user_id: int, event_type: str) -> dict:
    """Get a user's notification preference for a CRM event type."""
    pref = db.query(CRMNotificationPref).filter(
        CRMNotificationPref.user_id == user_id,
        CRMNotificationPref.event_type == event_type,
    ).first()

    if pref:
        return {"in_app": pref.in_app_enabled, "email": pref.email_enabled}

    return DEFAULT_PREFS.get(event_type, {"in_app": True, "email": False})


def notify_crm_event(
    db: Session,
    org_id: str,
    event_type: str,
    target_user_id: int,
    title: str,
    message: str,
    extra_data: Optional[dict] = None,
):
    """
    Send a CRM notification to a user, respecting their preferences.

    Creates an in-app Notification row and optionally queues an email.
    """
    if not target_user_id:
        return

    prefs = get_user_crm_pref(db, target_user_id, event_type)

    if prefs["in_app"]:
        notification = Notification(
            organization_id=org_id,
            user_id=target_user_id,
            title=title,
            message=message,
            notification_type=f"crm_{event_type}",
            severity="info",
            extra_data=extra_data or {},
        )
        db.add(notification)
        db.flush()
        logger.debug(f"CRM notification created: {event_type} for user {target_user_id}")

    if prefs["email"]:
        try:
            user = db.query(User).filter(User.id == target_user_id).first()
            if user and user.email:
                from app.services.email_service import email_service
                email_service.send_email(
                    to_email=user.email,
                    subject=f"CRM: {title}",
                    body_html=f"<p>{message}</p>",
                    body_text=message,
                )
                logger.debug(f"CRM email sent to {user.email} for {event_type}")
        except Exception as e:
            logger.error(f"Failed to send CRM email notification: {e}")
