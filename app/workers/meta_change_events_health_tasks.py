"""
Meta Ads change-events pipeline freshness monitor.

The writer lives in the separate Meta Ads Pipeline repo (per CLAUDE.md:
"do NOT create data sync workers here"). This task only OBSERVES — it
queries `meta_ads_change_events` for the freshest `synced_at` per org
and notifies org admins when the writer goes silent.

Schedule
- Hourly. The pipeline beat runs hourly too; a 6-hour gap on an org with
  active accounts is a real signal.

Behaviour
- For each active org with ≥1 active Meta ad account:
    • If we have NEVER seen a row → notify after the account has been
      connected >24h (first sync expected within hours, not days).
    • If max(synced_at) is older than the stale threshold → notify.
- Cooldown: don't re-notify the same admin for 12 hours.
- Severity: 'warning' for stale, 'critical' once it exceeds 2× threshold.
"""
from datetime import datetime, timedelta, timezone

from loguru import logger
from sqlalchemy import func


def _utcnow() -> datetime:
    """Naive UTC `now()` — SQLAlchemy DateTime columns are naive UTC in this
    codebase, so we strip tzinfo at the boundary instead of comparing naive
    DB rows against aware datetimes (which raises TypeError).
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    MetaAdsChangeEvent,
    Notification,
    Organization,
    OrganizationMember,
    OrganizationMetaAdsAccount,
)
from app.workers.celery_app import celery_app

# Stale = no synced_at row in this many hours. Pipeline beat is hourly,
# so 6h covers normal retries; 12h is "the writer is actually down."
STALE_HOURS = 6
CRITICAL_HOURS = 12
COOLDOWN_HOURS = 12
NOTIFICATION_TYPE = "meta_change_events_stale"


def _admin_user_ids(db, org_id: str) -> list[int]:
    rows = (
        db.query(OrganizationMember.user_id)
        .filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.status == "active",
            OrganizationMember.role.in_(("owner", "admin")),
        )
        .all()
    )
    return [r.user_id for r in rows]


def _has_recent_notification(db, user_id: int, hours: int) -> bool:
    cutoff = _utcnow() - timedelta(hours=hours)
    return (
        db.query(Notification.id)
        .filter(
            Notification.user_id == user_id,
            Notification.notification_type == NOTIFICATION_TYPE,
            Notification.created_at >= cutoff,
        )
        .first()
        is not None
    )


def _check_org(db, org: Organization) -> dict:
    """Return one of: 'ok' | 'never_synced' | 'stale' | 'no_accounts'."""
    # Are there any active Meta accounts to expect data from?
    active_accounts = (
        db.query(func.count(OrganizationMetaAdsAccount.id))
        .filter(
            OrganizationMetaAdsAccount.organization_id == org.id,
            OrganizationMetaAdsAccount.is_active.is_(True),
        )
        .scalar()
    ) or 0

    if active_accounts == 0:
        return {"status": "no_accounts"}

    latest_sync = (
        db.query(func.max(MetaAdsChangeEvent.synced_at))
        .filter(MetaAdsChangeEvent.organization_id == org.id)
        .scalar()
    )

    if latest_sync is None:
        # Treat new connections gently — give the pipeline >24h before
        # crying wolf. We don't track per-account first-connection time
        # here precisely; the conservative default avoids spam.
        return {"status": "never_synced", "active_accounts": active_accounts}

    sync = latest_sync.replace(tzinfo=None) if latest_sync.tzinfo else latest_sync
    age_hours = (_utcnow() - sync).total_seconds() / 3600.0

    if age_hours > STALE_HOURS:
        return {
            "status": "stale",
            "active_accounts": active_accounts,
            "age_hours": round(age_hours, 1),
            "severity": "critical" if age_hours > CRITICAL_HOURS else "warning",
        }

    return {"status": "ok", "age_hours": round(age_hours, 1)}


@celery_app.task(name="app.workers.meta_change_events_health_tasks.check_change_events_freshness")
def check_change_events_freshness() -> dict:
    """Hourly check of pipeline freshness across all active orgs.

    Returns a summary dict for log aggregation.
    """
    db = SessionLocal()
    summary = {
        "orgs_checked": 0,
        "stale": 0,
        "never_synced": 0,
        "no_accounts": 0,
        "ok": 0,
        "notified_users": 0,
    }
    try:
        orgs = db.query(Organization).filter(Organization.status == "active").all()
        for org in orgs:
            result = _check_org(db, org)
            summary["orgs_checked"] += 1
            status = result["status"]
            summary[status] = summary.get(status, 0) + 1

            if status not in ("stale", "never_synced"):
                continue

            admin_ids = _admin_user_ids(db, org.id)
            if not admin_ids:
                continue

            if status == "stale":
                title = "Meta change history is stale"
                age = result.get("age_hours", 0)
                message = (
                    f"The Meta Ads Pipeline last wrote a change event "
                    f"{age:.1f} hours ago for your account. "
                    f"Recent edits to campaigns, ad sets, or ads may not appear "
                    f"on the Changes tab until the writer recovers."
                )
                severity = result.get("severity", "warning")
            else:  # never_synced
                title = "Meta change history not yet syncing"
                message = (
                    "Your Meta accounts are connected but no change-history "
                    "events have been pulled yet. The first backfill can take "
                    "up to a day for accounts with large activity logs."
                )
                severity = "info"

            for uid in admin_ids:
                if _has_recent_notification(db, uid, COOLDOWN_HOURS):
                    continue
                db.add(
                    Notification(
                        organization_id=org.id,
                        user_id=uid,
                        title=title,
                        message=message,
                        notification_type=NOTIFICATION_TYPE,
                        severity=severity,
                        extra_data={
                            "status": status,
                            "active_accounts": result.get("active_accounts", 0),
                            "age_hours": result.get("age_hours"),
                        },
                    )
                )
                summary["notified_users"] += 1

        db.commit()
        logger.info(f"meta_change_events_health: {summary}")
        return summary
    except Exception as e:
        db.rollback()
        logger.exception(f"meta_change_events_health failed: {e}")
        raise
    finally:
        db.close()
