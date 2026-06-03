"""
Celery tasks for CTM webhook ingestion health monitoring.

Watches every enabled CTMWebhookConfig row. If `last_webhook_at` is older
than CTM_WEBHOOK_STALE_THRESHOLD_HOURS, the CTM dashboard for that account
has stopped firing webhooks at our /crm/ctm-lead-sync/webhook endpoint and
no new CTM prospects are landing in the CRM. Alerts org owners + admins via
in-app notifications with 24h dedup.

Why this exists: in May 2026 Flagler's CTM webhook went silent for 15 days
before anyone noticed (the team checked the Prospects tab, saw it filling
up with Meta leads, and missed that the CTM stream had stopped). The root
cause was a config change in the CTM dashboard, which is outside this
codebase — but a 15-day detection delay is something we can fix here.

This task does NOT touch CTM. It surfaces the silence so an admin knows
to go re-enable the webhook in the CTM dashboard.

A companion task `reset_ctm_webhook_daily_counters` resets the misnamed
`webhooks_received_today` column at UTC midnight so it reflects what its
name implies (today's webhooks), not lifetime count.
"""

import os
from datetime import datetime, timedelta
from typing import List

from loguru import logger
from sqlalchemy import update

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    CTMWebhookConfig,
    Notification,
    OrganizationMember,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# Threshold after which a previously-active webhook is considered silent.
# 24h is intentional: CTM call volume varies day-to-day and weekends can be
# legitimately quiet, but a full 24h gap on an active account is anomalous.
STALE_THRESHOLD_HOURS = int(os.getenv("CTM_WEBHOOK_STALE_THRESHOLD_HOURS", "24"))

# Notification dedup window. Longer than the Meta sync's 6h because CTM
# silence requires manual intervention in the CTM dashboard — re-alerting
# every 6h just spams the admin until they get to it.
NOTIFICATION_DEDUP_HOURS = 24


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_org_admin_user_ids(org_id: str, db) -> List[int]:
    """Return user IDs for org owners and admins (active members only)."""
    rows = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == "active",
        OrganizationMember.role.in_(["owner", "admin"]),
    ).all()
    return [r.user_id for r in rows]


def _has_recent_notification(db, user_id: int, org_id: str, ctm_account_id: str) -> bool:
    """Suppress a duplicate alert if one was already sent in the dedup window.

    We key dedup on (user_id, type, org_id, ctm_account_id) so a user who is
    an admin in multiple orgs still gets one alert per silent account, not a
    single alert that hides the others.
    """
    cutoff = datetime.utcnow() - timedelta(hours=NOTIFICATION_DEDUP_HOURS)
    existing = db.query(Notification.id).filter(
        Notification.user_id == user_id,
        Notification.organization_id == org_id,
        Notification.notification_type == "ctm_webhook_silent",
        Notification.created_at >= cutoff,
        Notification.extra_data["ctm_account_id"].astext == ctm_account_id,
    ).first()
    return existing is not None


# ---------------------------------------------------------------------------
# Main health check
# ---------------------------------------------------------------------------
@celery_app.task(name="app.workers.ctm_webhook_health_tasks.check_ctm_webhook_health")
def check_ctm_webhook_health():
    """Scan every enabled CTMWebhookConfig and alert on silent webhooks.

    Runs hourly. A webhook is silent when:
      - `enabled = True`
      - `last_webhook_at` is more than STALE_THRESHOLD_HOURS old (or is NULL
        despite the config existing — a config with no successful webhooks
        ever is also worth flagging once)
    """
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        threshold = now - timedelta(hours=STALE_THRESHOLD_HOURS)

        configs = db.query(CTMWebhookConfig).filter(
            CTMWebhookConfig.enabled == True,  # noqa: E712
        ).all()

        if not configs:
            logger.info("[CTM-HEALTH] No enabled CTM webhook configs to check")
            return {"status": "ok", "configs_checked": 0, "silent": 0}

        silent_configs = []
        for cfg in configs:
            last_at = cfg.last_webhook_at
            if last_at is None or last_at < threshold:
                silent_configs.append(cfg)

        logger.info(
            f"[CTM-HEALTH] Checked {len(configs)} enabled configs, "
            f"{len(silent_configs)} silent (>{STALE_THRESHOLD_HOURS}h)"
        )

        notified_total = 0
        for cfg in silent_configs:
            notified_total += _notify_for_silent_config(db, cfg, now)

        db.commit()

        return {
            "status": "ok",
            "configs_checked": len(configs),
            "silent": len(silent_configs),
            "admins_notified": notified_total,
            "silent_accounts": [c.ctm_account_id for c in silent_configs],
        }

    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-HEALTH] Health check failed: {e}", exc_info=True)
        raise
    finally:
        db.close()


def _notify_for_silent_config(db, cfg: CTMWebhookConfig, now: datetime) -> int:
    """Create dedup'd notifications for one silent config. Returns admins notified."""
    last_at = cfg.last_webhook_at
    if last_at is None:
        hours_silent = None
        gap_label = "no webhooks received yet"
        severity = "warning"
    else:
        hours_silent = (now - last_at).total_seconds() / 3600
        if hours_silent < 48:
            gap_label = f"{int(hours_silent)} hours"
            severity = "warning"
        else:
            days_silent = int(hours_silent / 24)
            gap_label = f"{days_silent} days"
            severity = "critical"

    admin_ids = _get_org_admin_user_ids(cfg.organization_id, db)
    if not admin_ids:
        logger.warning(
            f"[CTM-HEALTH] org={cfg.organization_id} ctm_account_id={cfg.ctm_account_id} "
            f"silent {gap_label} but has no active owners/admins to notify"
        )
        return 0

    notified = 0
    for uid in admin_ids:
        if _has_recent_notification(db, uid, cfg.organization_id, cfg.ctm_account_id):
            continue

        notification = Notification(
            organization_id=cfg.organization_id,
            user_id=uid,
            title="CTM Webhook Silent",
            message=(
                f"No CTM webhooks received from account {cfg.ctm_account_id} "
                f"for {gap_label}"
                + (
                    f" (last: {last_at.strftime('%b %d %H:%M UTC')})"
                    if last_at else ""
                )
                + ". New CTM call prospects are not being created. "
                  "Verify the webhook URL is enabled in the CTM dashboard "
                  "for this account."
            ),
            notification_type="ctm_webhook_silent",
            severity=severity,
            extra_data={
                "ctm_account_id": cfg.ctm_account_id,
                "last_webhook_at": last_at.isoformat() if last_at else None,
                "hours_silent": round(hours_silent, 1) if hours_silent is not None else None,
            },
        )
        db.add(notification)
        notified += 1

    logger.warning(
        f"[CTM-HEALTH] org={cfg.organization_id} ctm_account_id={cfg.ctm_account_id} "
        f"silent {gap_label} — notified {notified} admins (severity={severity})"
    )
    return notified


# ---------------------------------------------------------------------------
# Daily counter reset
# ---------------------------------------------------------------------------
@celery_app.task(name="app.workers.ctm_webhook_health_tasks.reset_ctm_webhook_daily_counters")
def reset_ctm_webhook_daily_counters():
    """Reset `webhooks_received_today` to 0 across all configs at UTC midnight.

    The column is incremented on every successful webhook in
    `verify_ctm_webhook_hmac` but was never reset, so it had become a
    cumulative lifetime counter — misleading any UI that surfaces it as
    "today". This task makes the name match reality.
    """
    db = SessionLocal()
    try:
        result = db.execute(
            update(CTMWebhookConfig).values(webhooks_received_today=0)
        )
        db.commit()
        logger.info(f"[CTM-HEALTH] Reset webhooks_received_today on {result.rowcount} configs")
        return {"status": "ok", "rows_reset": result.rowcount}
    except Exception as e:
        db.rollback()
        logger.error(f"[CTM-HEALTH] Daily counter reset failed: {e}", exc_info=True)
        raise
    finally:
        db.close()
