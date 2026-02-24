"""
Celery tasks for Meta webhook health monitoring & auto-recovery.

Tasks:
- check_webhook_health: Runs every 2 hours. Checks if the webhook is still
  receiving events via Redis heartbeat. If silent for > SILENT_THRESHOLD_HOURS,
  attempts auto-recovery (verify/re-subscribe via Meta Graph API) and alerts
  org admins via in-app notifications.
"""

import os
from datetime import datetime, timedelta
from typing import Optional

import httpx
import redis
from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    Organization,
    OrganizationMember,
    Notification,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SILENT_THRESHOLD_HOURS = int(os.getenv("WEBHOOK_SILENT_THRESHOLD_HOURS", "6"))
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
META_APP_ID = os.getenv("META_APP_ID", "")
META_APP_SECRET = os.getenv("META_APP_SECRET", "")
META_WEBHOOK_VERIFY_TOKEN = os.getenv("META_WEBHOOK_VERIFY_TOKEN", "")
META_GRAPH_API_VERSION = "v21.0"
META_GRAPH_API_BASE = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}"
META_WEBHOOK_CALLBACK_URL = os.getenv(
    "META_WEBHOOK_CALLBACK_URL",
    "https://api.clarionlabs.ai/api/v1/meta-leads/webhook",
)


# ---------------------------------------------------------------------------
# Redis helpers
# ---------------------------------------------------------------------------
def _get_redis():
    """Get Redis client with graceful fallback."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _get_last_event_ts(r) -> Optional[datetime]:
    """Read last webhook event timestamp from Redis."""
    val = r.get("webhook:meta:last_event_at")
    if val:
        return datetime.utcfromtimestamp(int(val))
    return None


# ---------------------------------------------------------------------------
# Notification helpers (same pattern as connection_health_tasks.py)
# ---------------------------------------------------------------------------
def _get_org_admin_user_ids(org_id: str, db) -> list:
    """Get user IDs for org owners and admins."""
    members = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == "active",
        OrganizationMember.role.in_(["owner", "admin"]),
    ).all()
    return [m.user_id for m in members]


def _has_recent_notification(db, user_id: int, notification_type: str, hours: int = 6) -> bool:
    """Check if user already received this notification type recently."""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    existing = db.query(Notification.id).filter(
        Notification.user_id == user_id,
        Notification.notification_type == notification_type,
        Notification.created_at >= cutoff,
    ).first()
    return existing is not None


# ---------------------------------------------------------------------------
# Meta Graph API helpers
# ---------------------------------------------------------------------------
def _verify_app_subscription() -> dict:
    """
    Verify the app's webhook subscription via GET /{app_id}/subscriptions.
    Returns {"subscribed": bool, "error": str | None}.
    """
    if not META_APP_ID or not META_APP_SECRET:
        return {"subscribed": False, "error": "META_APP_ID or META_APP_SECRET not configured"}

    try:
        url = f"{META_GRAPH_API_BASE}/{META_APP_ID}/subscriptions"
        params = {"access_token": f"{META_APP_ID}|{META_APP_SECRET}"}
        resp = httpx.get(url, params=params, timeout=15.0)

        if resp.status_code != 200:
            return {"subscribed": False, "error": f"HTTP {resp.status_code}: {resp.text[:200]}"}

        data = resp.json()
        for sub in data.get("data", []):
            if sub.get("object") == "page":
                fields = [f.get("name") for f in sub.get("fields", [])]
                if "leadgen" in fields and sub.get("active"):
                    return {"subscribed": True, "error": None}

        return {"subscribed": False, "error": "No active leadgen subscription found"}

    except Exception as e:
        return {"subscribed": False, "error": str(e)}


def _resubscribe_app() -> dict:
    """
    Re-subscribe the app to page leadgen webhooks.
    POST /{app_id}/subscriptions with object=page, fields=leadgen.
    """
    if not META_APP_ID or not META_APP_SECRET:
        return {"success": False, "error": "META_APP_ID or META_APP_SECRET not configured"}

    if not META_WEBHOOK_VERIFY_TOKEN:
        return {"success": False, "error": "META_WEBHOOK_VERIFY_TOKEN not configured"}

    try:
        url = f"{META_GRAPH_API_BASE}/{META_APP_ID}/subscriptions"
        resp = httpx.post(url, data={
            "access_token": f"{META_APP_ID}|{META_APP_SECRET}",
            "object": "page",
            "fields": "leadgen",
            "callback_url": META_WEBHOOK_CALLBACK_URL,
            "verify_token": META_WEBHOOK_VERIFY_TOKEN,
        }, timeout=15.0)

        if resp.status_code == 200 and resp.json().get("success"):
            return {"success": True, "error": None}
        return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:200]}"}

    except Exception as e:
        return {"success": False, "error": str(e)}


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------
@celery_app.task(name="app.workers.webhook_health_tasks.check_webhook_health")
def check_webhook_health():
    """
    Periodic webhook health check (every 2 hours).

    1. Read last_event_at from Redis
    2. If older than SILENT_THRESHOLD_HOURS, attempt auto-recovery
    3. Alert org admins via in-app notification
    """
    r = _get_redis()
    if not r:
        logger.warning("Redis unavailable, skipping webhook health check")
        return {"status": "skipped", "reason": "redis_unavailable"}

    last_event = _get_last_event_ts(r)
    now = datetime.utcnow()

    # No events recorded yet — could be a fresh deployment
    if last_event is None:
        sub_check = _verify_app_subscription()
        logger.info(f"Webhook health: no events recorded yet. Subscription active: {sub_check.get('subscribed')}")
        return {"status": "no_data", "subscription": sub_check}

    silent_hours = (now - last_event).total_seconds() / 3600
    logger.info(f"Webhook health: last event {silent_hours:.1f}h ago ({last_event.isoformat()})")

    if silent_hours < SILENT_THRESHOLD_HOURS:
        return {
            "status": "healthy",
            "last_event_at": last_event.isoformat(),
            "silent_hours": round(silent_hours, 1),
        }

    # ------------------------------------------------------------------
    # SILENT — attempt auto-recovery
    # ------------------------------------------------------------------
    logger.warning(
        f"Meta webhook silent for {silent_hours:.1f}h "
        f"(threshold: {SILENT_THRESHOLD_HOURS}h). Attempting recovery."
    )

    recovery_result = {"verify": None, "resubscribe": None}

    # Step 1: verify subscription
    sub_check = _verify_app_subscription()
    recovery_result["verify"] = sub_check

    # Step 2: re-subscribe if not active
    if not sub_check.get("subscribed"):
        resub = _resubscribe_app()
        recovery_result["resubscribe"] = resub
        if resub.get("success"):
            logger.info("Auto-recovery: app re-subscribed successfully")
        else:
            logger.error(f"Auto-recovery failed: {resub.get('error')}")
    else:
        logger.info("Auto-recovery: app subscription is active — issue may be upstream or page-level")

    # Step 3: alert org admins
    _notify_admins(silent_hours, last_event, recovery_result)

    return {
        "status": "silent",
        "last_event_at": last_event.isoformat(),
        "silent_hours": round(silent_hours, 1),
        "recovery": recovery_result,
    }


def _notify_admins(silent_hours: float, last_event: datetime, recovery_result: dict):
    """Create in-app notifications for org admins about webhook silence."""
    db = SessionLocal()
    try:
        orgs = db.query(Organization).filter(
            Organization.subscription_status == "active"
        ).all()

        recovered = (recovery_result.get("resubscribe") or {}).get("success", False)
        sub_active = (recovery_result.get("verify") or {}).get("subscribed", False)
        severity = "warning" if (recovered or sub_active) else "critical"

        if recovered:
            action_msg = "Auto-recovery re-subscribed the webhook successfully."
        elif sub_active:
            action_msg = "Subscription is active — the issue may be upstream at Meta."
        else:
            action_msg = "Auto-recovery could not re-subscribe. Manual intervention may be needed."

        notified = 0
        for org in orgs:
            admin_ids = _get_org_admin_user_ids(org.id, db)
            for uid in admin_ids:
                if _has_recent_notification(db, uid, "webhook_health", hours=6):
                    continue

                notification = Notification(
                    organization_id=org.id,
                    user_id=uid,
                    title="Meta Lead Webhook Alert",
                    message=(
                        f"No webhook events received in {int(silent_hours)} hours "
                        f"(last event: {last_event.strftime('%b %d %H:%M UTC')}). "
                        f"{action_msg}"
                    ),
                    notification_type="webhook_health",
                    severity=severity,
                    extra_data={
                        "silent_hours": round(silent_hours, 1),
                        "last_event_at": last_event.isoformat(),
                        "recovery_result": {
                            "subscription_active": sub_active,
                            "resubscribed": recovered,
                        },
                    },
                )
                db.add(notification)
                notified += 1

        db.commit()
        logger.info(f"Webhook health: notified {notified} admins across {len(orgs)} orgs")

    except Exception as e:
        db.rollback()
        logger.error(f"Webhook health notification failed: {e}")
        raise
    finally:
        db.close()
