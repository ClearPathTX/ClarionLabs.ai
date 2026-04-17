"""
Celery tasks for connection health monitoring (Phase 7)

Tasks:
- check_all_connections: Runs every 6 hours. Detects stale (no sync in 48h),
  warning (1-2 failures), and failing (3+ failures) connections across all orgs.
  Creates in-app notifications for org admins when issues are found.

- notify_failing_connections: Runs daily at 9 AM. Sends a summary notification
  to org admins about any connections that remain in a failing/stale state.
"""

import os
from datetime import datetime, timedelta

import redis
from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    Organization,
    OrganizationMember,
    OrganizationMetaAdsAccount,
    OrganizationGoogleAdsAccount,
    OrganizationOAuthConnection,
    DataSyncJob,
    Notification,
)
from sqlalchemy import func


# Thresholds
STALE_HOURS = 48  # No successful sync in this many hours = stale
FAILING_THRESHOLD = 3  # consecutive_failures >= this = failing


def _get_account_health(account, platform_name: str) -> dict:
    """Evaluate health of a single account. Returns a dict with health info."""
    now = datetime.utcnow()

    account_id = account.account_id if hasattr(account, 'account_id') else str(account.customer_id)
    account_name = account.account_name if hasattr(account, 'account_name') else (account.customer_name or account_id)

    if not account.is_active:
        return {
            "account_id": account_id,
            "account_name": account_name,
            "platform": platform_name,
            "status": "inactive",
            "consecutive_failures": account.consecutive_failures or 0,
            "last_sync_at": account.last_sync_at,
        }

    if not account.sync_enabled:
        return {
            "account_id": account_id,
            "account_name": account_name,
            "platform": platform_name,
            "status": "disabled",
            "consecutive_failures": account.consecutive_failures or 0,
            "last_sync_at": account.last_sync_at,
        }

    failures = account.consecutive_failures or 0
    last_sync = account.last_sync_at

    # Failing: 3+ consecutive failures
    if failures >= FAILING_THRESHOLD:
        status = "failing"
    # Stale: no successful sync in 48h (and account is active + enabled)
    elif last_sync and (now - last_sync) > timedelta(hours=STALE_HOURS):
        status = "stale"
    elif last_sync is None and account.sync_enabled:
        status = "stale"  # Never synced but enabled
    # Warning: 1-2 failures
    elif failures > 0:
        status = "warning"
    else:
        status = "healthy"

    return {
        "account_id": account_id,
        "account_name": account_name,
        "platform": platform_name,
        "status": status,
        "consecutive_failures": failures,
        "last_sync_at": last_sync,
        "last_sync_error": account.last_sync_error,
    }


def _check_org_connections(org_id: str, db) -> dict:
    """Check all connections for a single org. Returns health summary."""
    meta_accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
    ).all()

    google_accounts = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
    ).all()

    results = []
    for acct in meta_accounts:
        results.append(_get_account_health(acct, "meta_ads"))
    for acct in google_accounts:
        results.append(_get_account_health(acct, "google_ads"))

    # CTM + Salesforce connections — check health via CPTS sync job status
    # (CPTS owns credentials and creates DataSyncJob records for both services)
    oauth_connections = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service.in_(["ctm", "salesforce"]),
        OrganizationOAuthConnection.is_connected == True,
    ).all()

    for conn in oauth_connections:
        platform = conn.service  # "ctm" or "salesforce"
        conn_label = conn.label or conn.account_name or platform.upper()
        now = datetime.utcnow()
        try:
            # Look for recent completed sync jobs from CPTS for this org
            recent_sync = db.query(DataSyncJob).filter(
                DataSyncJob.organization_id == org_id,
                DataSyncJob.platform == platform,
                DataSyncJob.status == "completed",
                DataSyncJob.completed_at >= now - timedelta(hours=STALE_HOURS),
            ).order_by(DataSyncJob.completed_at.desc()).first()

            if recent_sync:
                is_healthy = True
                conn.is_healthy = True
                conn.error_message = None
            else:
                # Check if there are recent failed syncs
                recent_failed = db.query(DataSyncJob).filter(
                    DataSyncJob.organization_id == org_id,
                    DataSyncJob.platform == platform,
                    DataSyncJob.status == "failed",
                    DataSyncJob.created_at >= now - timedelta(hours=STALE_HOURS),
                ).order_by(DataSyncJob.created_at.desc()).first()

                if recent_failed:
                    is_healthy = False
                    conn.is_healthy = False
                    conn.error_message = f"{platform.upper()} sync failing: {recent_failed.error_message or 'unknown error'}"
                else:
                    # No recent syncs at all — stale
                    is_healthy = False
                    conn.is_healthy = False
                    conn.error_message = f"No {platform.upper()} sync completed in the last 48 hours"
        except Exception as e:
            is_healthy = False
            conn.is_healthy = False
            conn.error_message = f"Health check failed: {str(e)[:200]}"
        conn.last_health_check = now
        results.append({
            "account_id": conn.account_id or conn.id,
            "account_name": conn_label,
            "platform": platform,
            "status": "healthy" if is_healthy else "failing",
            "consecutive_failures": 0 if is_healthy else 1,
            "last_sync_at": conn.last_health_check,
        })

    # Categorize
    failing = [r for r in results if r["status"] == "failing"]
    stale = [r for r in results if r["status"] == "stale"]
    warning = [r for r in results if r["status"] == "warning"]
    healthy = [r for r in results if r["status"] == "healthy"]

    return {
        "total": len(results),
        "failing": failing,
        "stale": stale,
        "warning": warning,
        "healthy": healthy,
        "failing_count": len(failing),
        "stale_count": len(stale),
        "warning_count": len(warning),
        "healthy_count": len(healthy),
    }


def _create_notification(db, org_id: str, user_id: int, title: str, message: str,
                         severity: str = "warning", extra_data: dict = None):
    """Create an in-app notification for a user."""
    notification = Notification(
        organization_id=org_id,
        user_id=user_id,
        title=title,
        message=message,
        notification_type="sync_health",
        severity=severity,
        extra_data=extra_data or {},
    )
    db.add(notification)


def _get_org_admin_user_ids(org_id: str, db) -> list:
    """Get user IDs for org owners and admins."""
    members = db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == 'active',
        OrganizationMember.role.in_(['owner', 'admin']),
    ).all()
    return [m.user_id for m in members]


def _has_recent_notification(db, user_id: int, notification_type: str, hours: int = 24) -> bool:
    """Check if user already received a notification of this type recently."""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    existing = db.query(Notification.id).filter(
        Notification.user_id == user_id,
        Notification.notification_type == notification_type,
        Notification.created_at >= cutoff,
    ).first()
    return existing is not None


@celery_app.task(name='app.workers.connection_health_tasks.check_all_connections')
def check_all_connections():
    """
    Periodic health check (every 6 hours).

    For each active org:
    1. Check all connected ad accounts for stale/warning/failing states
    2. Log the results
    3. Create notifications for org admins if new issues are detected
    """
    db = SessionLocal()
    try:
        orgs = db.query(Organization).filter(
            Organization.subscription_status == 'active'
        ).all()

        total_checked = 0
        total_issues = 0

        for org in orgs:
            health = _check_org_connections(org.id, db)

            if health["total"] == 0:
                continue

            total_checked += health["total"]
            issues = health["failing_count"] + health["stale_count"]
            total_issues += issues

            if issues == 0:
                continue

            # Build notification for org admins
            admin_ids = _get_org_admin_user_ids(org.id, db)
            if not admin_ids:
                continue

            # Build issue summary
            parts = []
            if health["failing_count"] > 0:
                failing_names = [f["account_name"] for f in health["failing"]]
                parts.append(f"{health['failing_count']} failing ({', '.join(failing_names[:3])})")
            if health["stale_count"] > 0:
                stale_names = [s["account_name"] for s in health["stale"]]
                parts.append(f"{health['stale_count']} stale ({', '.join(stale_names[:3])})")

            issue_summary = "; ".join(parts)
            severity = "critical" if health["failing_count"] > 0 else "warning"

            for uid in admin_ids:
                # Don't spam: skip if already notified in last 6 hours
                if _has_recent_notification(db, uid, "sync_health", hours=6):
                    continue

                _create_notification(
                    db, org.id, uid,
                    title="Sync Connection Health Alert",
                    message=f"{issue_summary}. Check the Sync Dashboard for details.",
                    severity=severity,
                    extra_data={
                        "failing_count": health["failing_count"],
                        "stale_count": health["stale_count"],
                        "warning_count": health["warning_count"],
                        "check_type": "periodic",
                    }
                )

        db.commit()
        # Write heartbeat to Redis
        try:
            r = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
            r.set("worker_heartbeat:check-connection-health", str(int(datetime.utcnow().timestamp())))
        except Exception:
            pass

        logger.info(
            f"Connection health check complete: {total_checked} accounts checked, "
            f"{total_issues} issues found across {len(orgs)} orgs"
        )
        return {
            "accounts_checked": total_checked,
            "issues_found": total_issues,
            "orgs_checked": len(orgs),
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Connection health check failed: {e}")
        raise
    finally:
        db.close()


@celery_app.task(name='app.workers.connection_health_tasks.notify_failing_connections')
def notify_failing_connections():
    """
    Daily summary (9 AM). Sends a consolidated notification to org admins
    about any connections that are still failing or stale.
    """
    db = SessionLocal()
    try:
        orgs = db.query(Organization).filter(
            Organization.subscription_status == 'active'
        ).all()

        notified_count = 0

        for org in orgs:
            health = _check_org_connections(org.id, db)

            if health["failing_count"] == 0 and health["stale_count"] == 0:
                continue

            admin_ids = _get_org_admin_user_ids(org.id, db)
            if not admin_ids:
                continue

            # Build detailed daily summary
            lines = []
            if health["failing"]:
                lines.append(f"Failing ({health['failing_count']}):")
                for f in health["failing"]:
                    error_snippet = ""
                    if f.get("last_sync_error"):
                        error_snippet = f" - {f['last_sync_error'][:60]}"
                    lines.append(f"  {f['account_name']} ({f['platform']}): {f['consecutive_failures']} failures{error_snippet}")

            if health["stale"]:
                lines.append(f"Stale ({health['stale_count']}):")
                for s in health["stale"]:
                    if s.get("last_sync_at"):
                        hours_ago = int((datetime.utcnow() - s["last_sync_at"]).total_seconds() / 3600)
                        lines.append(f"  {s['account_name']} ({s['platform']}): last sync {hours_ago}h ago")
                    else:
                        lines.append(f"  {s['account_name']} ({s['platform']}): never synced")

            message = "\n".join(lines)
            severity = "critical" if health["failing_count"] > 0 else "warning"

            for uid in admin_ids:
                # Daily notifications: check 23h window to avoid duplicates
                if _has_recent_notification(db, uid, "sync_health_daily", hours=23):
                    continue

                notification = Notification(
                    organization_id=org.id,
                    user_id=uid,
                    title="Daily Sync Health Summary",
                    message=message,
                    notification_type="sync_health_daily",
                    severity=severity,
                    extra_data={
                        "failing_count": health["failing_count"],
                        "stale_count": health["stale_count"],
                        "warning_count": health["warning_count"],
                        "check_type": "daily_summary",
                        "accounts": {
                            "failing": [f["account_name"] for f in health["failing"]],
                            "stale": [s["account_name"] for s in health["stale"]],
                        }
                    }
                )
                db.add(notification)
                notified_count += 1

        db.commit()

        # Write heartbeat to Redis
        try:
            r = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
            r.set("worker_heartbeat:notify-failing-connections", str(int(datetime.utcnow().timestamp())))
        except Exception:
            pass

        logger.info(f"Daily sync health notifications sent: {notified_count} notifications")
        return {"notifications_sent": notified_count}

    except Exception as e:
        db.rollback()
        logger.error(f"Daily sync health notification failed: {e}")
        raise
    finally:
        db.close()
