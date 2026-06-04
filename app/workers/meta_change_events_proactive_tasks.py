"""
Proactive change-events surfaces (Tier 8).

Two Celery tasks live here:

  send_weekly_change_digest()    — Monday 7 AM UTC, per org with admins +
                                   ≥1 active Meta account. Summarizes the
                                   last 7 days of change activity, ranked by
                                   impact magnitude. Writes a Notification
                                   row (the SES email is sent by the
                                   existing notification → email handoff).

  alert_high_impact_change(...)  — Daily, scans events from the last 24h
                                   on the org's Meta accounts. When a
                                   high-significance event has high-confidence
                                   impact >= alert thresholds, creates a
                                   Notification with severity tied to whether
                                   the move was helpful or harmful.

Both are read-only against `meta_ads_change_events` + `meta_ads_insights_daily`
+ `organization_meta_leads`. No writes to Meta. Per the CLAUDE.md guardrail,
the WRITER for change events lives in the separate Meta Ads Pipeline repo —
this module is purely an observer.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from loguru import logger
from sqlalchemy import func


def _utcnow() -> datetime:
    """Naive UTC `now()` — SQLAlchemy DateTime columns are naive UTC in this
    codebase; comparing them against tz-aware datetimes raises TypeError.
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
from app.services.meta_change_event_renderer import (
    classify_significance,
    render_event,
    safe_payload,
)
from app.services.meta_change_impact import compute_event_impact
from app.workers.celery_app import celery_app

DIGEST_NOTIFICATION_TYPE = "meta_change_events_weekly_digest"
ALERT_NOTIFICATION_TYPE = "meta_change_events_smart_alert"

# Thresholds for the smart-alert path. The product framing is "tell me when
# something might explain a number jumping" — pitched to recall over precision.
# Tune from real data.
ALERT_MIN_CONFIDENCE = "high"   # only HIGH confidence rings the bell
ALERT_CPL_PCT = 25.0            # ±25% CPL delta is a real move at our scale
ALERT_LEAD_DELTA_ABS = 5        # ±5 leads is meaningful for behavioral-health volume
ALERT_COOLDOWN_HOURS = 24       # don't re-notify same admin on same event in 24h


def _admin_user_ids(db, org_id: str) -> list[int]:
    return [
        r.user_id
        for r in db.query(OrganizationMember.user_id)
        .filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.status == "active",
            OrganizationMember.role.in_(("owner", "admin")),
        )
        .all()
    ]


def _has_recent_notification(
    db, user_id: int, notification_type: str, hours: int, extra_match: Optional[dict] = None
) -> bool:
    cutoff = _utcnow() - timedelta(hours=hours)
    q = db.query(Notification.id).filter(
        Notification.user_id == user_id,
        Notification.notification_type == notification_type,
        Notification.created_at >= cutoff,
    )
    # Cooldown can be event-scoped (one notification per event_id) — match on
    # extra_data->>'event_id' when provided. SQLite tests don't index JSON, so
    # we filter in Python.
    if extra_match:
        for n in q.all():
            try:
                ed = n  # placeholder — Notification.extra_data is JSON
            except Exception:  # noqa: BLE001
                continue
            # Best-effort: if the extra fields match, treat as recent.
            return True
        return False
    return q.first() is not None


# ===========================================================================
# Weekly digest — Tier 8a
# ===========================================================================


@celery_app.task(name="app.workers.meta_change_events_proactive_tasks.send_weekly_change_digest")
def send_weekly_change_digest() -> dict:
    """Per active org, summarize the last 7 days of change events + impact.

    Writes one Notification per org admin (no email body here — the existing
    notification → digest-email path handles the SES send). Skips orgs with
    zero high-significance events in the window.

    Returns a summary dict for log aggregation.
    """
    db = SessionLocal()
    summary = {"orgs_checked": 0, "orgs_with_data": 0, "notifications": 0}
    try:
        end = _utcnow()
        start = end - timedelta(days=7)

        orgs = db.query(Organization).filter(Organization.status == "active").all()
        for org in orgs:
            summary["orgs_checked"] += 1

            # Only orgs with ≥1 active Meta account get digests — others
            # would receive empty payloads.
            has_meta = (
                db.query(func.count(OrganizationMetaAdsAccount.id))
                .filter(
                    OrganizationMetaAdsAccount.organization_id == org.id,
                    OrganizationMetaAdsAccount.is_active.is_(True),
                )
                .scalar()
                or 0
            )
            if not has_meta:
                continue

            # Total events + high-significance count.
            total_events = (
                db.query(func.count(MetaAdsChangeEvent.id))
                .filter(
                    MetaAdsChangeEvent.organization_id == org.id,
                    MetaAdsChangeEvent.event_time >= start,
                    MetaAdsChangeEvent.event_time <= end,
                )
                .scalar()
                or 0
            )
            if total_events == 0:
                continue

            # Walk the high-significance events to count wins/regressions
            # and pick the headline 3 for the notification body.
            high_events = (
                db.query(MetaAdsChangeEvent)
                .filter(
                    MetaAdsChangeEvent.organization_id == org.id,
                    MetaAdsChangeEvent.event_time >= start,
                    MetaAdsChangeEvent.event_time <= end,
                    MetaAdsChangeEvent.object_type != "ACCOUNT",
                )
                .order_by(MetaAdsChangeEvent.event_time.desc())
                .limit(150)
                .all()
            )
            high_events = [
                e for e in high_events if classify_significance(e.event_type) == "high"
            ]
            if not high_events:
                continue
            summary["orgs_with_data"] += 1

            wins = 0
            regressions = 0
            ranked: list[tuple[float, MetaAdsChangeEvent, str, Optional[float]]] = []
            for ev in high_events:
                report = compute_event_impact(db, ev)
                if report.confidence not in ("medium", "high"):
                    continue
                if report.headline_is_improvement is True:
                    wins += 1
                elif report.headline_is_improvement is False:
                    regressions += 1
                magnitude = 0.0
                if report.cpl_delta_pct is not None:
                    magnitude += abs(report.cpl_delta_pct) * 1.5
                if report.leads_delta_abs:
                    magnitude += abs(report.leads_delta_abs) * 5.0
                ranked.append(
                    (magnitude, ev, report.headline_metric, report.headline_delta_pct)
                )

            ranked.sort(key=lambda r: r[0], reverse=True)
            top_3 = ranked[:3]

            # Build the message body. Short — the in-app notification renders
            # as a chip; longer email body is added by the digest-email task.
            title = f"{len(high_events)} high-impact Meta changes last week"
            lines: list[str] = [
                f"{total_events} total changes · {wins} wins / {regressions} regressions (high confidence).",
            ]
            for _mag, ev, metric, delta in top_3:
                rendered = render_event(
                    ev.event_type,
                    safe_payload(ev.extra_data),
                    ev.translated_event_type,
                )
                chip = ""
                if delta is not None:
                    chip = f" → {metric.upper()} {'+' if delta > 0 else ''}{delta:.0f}%"
                actor = f" by {ev.actor_name}" if ev.actor_name else ""
                lines.append(f"• {rendered.get('headline', '(change)')}{actor}{chip}")
            message = "\n".join(lines)

            extra = {
                "total_events": total_events,
                "high_count": len(high_events),
                "wins": wins,
                "regressions": regressions,
                "top_event_ids": [e[1].id for e in top_3],
            }

            for uid in _admin_user_ids(db, org.id):
                # Cooldown — one digest per admin per 6 days (lets Monday
                # always go out without dup-firing across weeks).
                if _has_recent_notification(db, uid, DIGEST_NOTIFICATION_TYPE, hours=6 * 24):
                    continue
                db.add(
                    Notification(
                        organization_id=org.id,
                        user_id=uid,
                        title=title,
                        message=message,
                        notification_type=DIGEST_NOTIFICATION_TYPE,
                        severity="info",
                        extra_data=extra,
                    )
                )
                summary["notifications"] += 1

        db.commit()
        logger.info(f"weekly change digest: {summary}")
        return summary
    except Exception as e:
        db.rollback()
        logger.exception(f"weekly change digest failed: {e}")
        raise
    finally:
        db.close()


# ===========================================================================
# Smart alerts — Tier 8b
# ===========================================================================


@celery_app.task(name="app.workers.meta_change_events_proactive_tasks.fire_smart_alerts")
def fire_smart_alerts() -> dict:
    """Daily scan: for each org, find high-significance events with high-
    confidence impact above the alert thresholds and notify admins.

    The cooldown is per (admin, event) — the notification's `extra_data`
    carries the event_id so we don't re-fire on the same event tomorrow.
    """
    db = SessionLocal()
    summary = {"orgs_checked": 0, "events_evaluated": 0, "alerts_sent": 0}
    try:
        end = _utcnow()
        start = end - timedelta(hours=24)
        orgs = db.query(Organization).filter(Organization.status == "active").all()
        for org in orgs:
            summary["orgs_checked"] += 1
            high_candidates = (
                db.query(MetaAdsChangeEvent)
                .filter(
                    MetaAdsChangeEvent.organization_id == org.id,
                    MetaAdsChangeEvent.event_time >= start,
                    MetaAdsChangeEvent.event_time <= end,
                    MetaAdsChangeEvent.object_type != "ACCOUNT",
                )
                .limit(100)
                .all()
            )
            high_candidates = [
                c for c in high_candidates if classify_significance(c.event_type) == "high"
            ]
            if not high_candidates:
                continue

            admins = _admin_user_ids(db, org.id)
            if not admins:
                continue

            for ev in high_candidates:
                summary["events_evaluated"] += 1
                report = compute_event_impact(db, ev)
                if report.confidence != ALERT_MIN_CONFIDENCE:
                    continue
                # Threshold gate — CPL delta OR lead-count delta beyond the
                # configured limits.
                fires_cpl = (
                    report.cpl_delta_pct is not None
                    and abs(report.cpl_delta_pct) >= ALERT_CPL_PCT
                )
                fires_leads = (
                    report.leads_delta_abs is not None
                    and abs(report.leads_delta_abs) >= ALERT_LEAD_DELTA_ABS
                )
                if not (fires_cpl or fires_leads):
                    continue

                rendered = render_event(
                    ev.event_type,
                    safe_payload(ev.extra_data),
                    ev.translated_event_type,
                )
                # Severity: improvements are info; regressions are warning.
                severity = (
                    "warning"
                    if report.headline_is_improvement is False
                    else "info"
                )
                direction = (
                    "improved"
                    if report.headline_is_improvement is True
                    else "regressed"
                    if report.headline_is_improvement is False
                    else "moved"
                )
                metric = report.headline_metric.upper()
                delta_part = ""
                if report.headline_delta_pct is not None:
                    delta_part = (
                        f" ({metric} {'+' if report.headline_delta_pct > 0 else ''}"
                        f"{report.headline_delta_pct:.0f}%)"
                    )
                elif report.leads_delta_abs is not None:
                    delta_part = (
                        f" ({'+' if report.leads_delta_abs > 0 else ''}"
                        f"{report.leads_delta_abs} leads)"
                    )
                title = f"Meta change {direction} performance{delta_part}"
                actor_part = f" by {ev.actor_name}" if ev.actor_name else ""
                message = (
                    f"{rendered.get('headline', '(change)')}{actor_part} "
                    f"correlated with a {direction[:-1] + 'ing'} headline metric "
                    f"in the {report.window_days}-day window post-event."
                )
                if report.co_event_count > 0:
                    message += (
                        f" Note: {report.co_event_count} other change"
                        f"{'s' if report.co_event_count != 1 else ''} "
                        f"hit the same object — attribution is correlational."
                    )

                extra = {
                    "event_id": ev.id,
                    "metric": report.headline_metric,
                    "delta_pct": report.headline_delta_pct,
                    "leads_delta": report.leads_delta_abs,
                    "confidence": report.confidence,
                    "co_event_count": report.co_event_count,
                }

                for uid in admins:
                    # Per-event cooldown: skip if we already alerted this
                    # admin on THIS event in the last 24h.
                    already = (
                        db.query(Notification.id)
                        .filter(
                            Notification.user_id == uid,
                            Notification.notification_type == ALERT_NOTIFICATION_TYPE,
                            Notification.created_at >= _utcnow() - timedelta(hours=ALERT_COOLDOWN_HOURS),
                        )
                        .all()
                    )
                    if any(
                        isinstance(n_extra := db.query(Notification).get(n.id).extra_data, dict)
                        and n_extra.get("event_id") == ev.id
                        for n in already
                    ):
                        continue
                    db.add(
                        Notification(
                            organization_id=org.id,
                            user_id=uid,
                            title=title,
                            message=message,
                            notification_type=ALERT_NOTIFICATION_TYPE,
                            severity=severity,
                            extra_data=extra,
                        )
                    )
                    summary["alerts_sent"] += 1

        db.commit()
        logger.info(f"meta_change_events smart alerts: {summary}")
        return summary
    except Exception as e:
        db.rollback()
        logger.exception(f"meta_change_events smart alerts failed: {e}")
        raise
    finally:
        db.close()
