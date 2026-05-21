"""Cross-facility variance alerting (Epic 12 Phase 5.4).

Daily Celery task that detects facilities running ≥2σ outside their
peer-facility distribution for any tracked metric, and emits a
notification to org admins + users with access to the outlier facility.

Distinct from `anomaly_detection_tasks.detect_anomalies`:
  - That task is TIME-SERIES (this facility vs its own trailing 14-day
    baseline).
  - This task is CROSS-SECTIONAL (this facility vs peer facilities in
    the same org, same week).

Both write to the same notifications table with
`notification_type='anomaly_detected'`. We tag this task's rows with
`extra_data.subtype='facility_variance'` so the read paths can
distinguish if needed, but Pulse / brief integration is automatic via
the shared type.

Dedupe: at most one notification per (org, facility, metric, iso_week)
per 7 days. Uses extra_data.dedupe_key matched via JSONB containment.
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta, timezone
from typing import Any

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_unscoped_session
from app.workers.celery_app import celery_app


# 2σ threshold. Match the alert preview in benchmark_service.
_OUTLIER_ZSCORE = 2.0
# Skip orgs with fewer than this many facilities — z-score over N<3
# is meaningless.
_MIN_FACILITIES_FOR_VARIANCE = 3
# Look back 7 days when computing per-facility metric values.
_WINDOW_DAYS = 7
# Dedupe window — don't re-fire for the same (org, facility, metric)
# within this many hours.
_DEDUPE_HOURS = 7 * 24

# Metrics evaluated for variance. Mirrors SUPPORTED_METRICS in
# benchmark_service but excludes purely-volumetric ones we don't want
# to alarm on (spend variance just reflects facility size).
_TRACKED_METRICS = ("cpl", "admit_rate", "conversion_rate", "leads")

# CPL: high value = bad (z > 0 fires). Others: low value = bad (z < 0).
_LOWER_IS_BETTER = {"cpl": True}


def _iso_week_str(d: date) -> str:
    year, week, _ = d.isocalendar()
    return f"{year}-W{week:02d}"


def _list_eligible_orgs(db: Session) -> list[str]:
    """Active orgs with ≥3 active facilities — the only ones where
    cross-facility variance makes sense.
    """
    rows = db.execute(
        text(
            """
            SELECT organization_id
            FROM facilities
            WHERE is_active = true
            GROUP BY organization_id
            HAVING COUNT(*) >= :min_facilities
            """
        ),
        {"min_facilities": _MIN_FACILITIES_FOR_VARIANCE},
    ).fetchall()
    return [r[0] for r in rows]


def _recent_variance_notification_exists(
    db: Session, *, org_id: str, facility_id: str, metric: str, iso_week: str
) -> bool:
    """Check the notifications table for a recent crm/anomaly row matching
    our dedupe key. Uses JSONB equality on `extra_data->>'dedupe_key'`.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=_DEDUPE_HOURS)
    key = f"facility_variance:{org_id}:{facility_id}:{metric}:{iso_week}"
    try:
        row = db.execute(
            text(
                """
                SELECT 1 FROM notifications
                WHERE organization_id = :org
                  AND notification_type = 'anomaly_detected'
                  AND extra_data->>'dedupe_key' = :key
                  AND created_at >= :cutoff
                LIMIT 1
                """
            ),
            {"org": org_id, "key": key, "cutoff": cutoff},
        ).fetchone()
        return row is not None
    except Exception as e:
        logger.warning(f"[FAC-VARIANCE] dedupe lookup failed: {e}")
        return False


def _recipient_user_ids(
    db: Session, *, org_id: str, facility_id: str
) -> list[int]:
    """Org admins/owners + users with access to this specific facility."""
    rows = db.execute(
        text(
            """
            SELECT DISTINCT u.id
            FROM users u
            JOIN organization_members om
              ON om.user_id = u.id
             AND om.organization_id = :org
             AND om.status = 'active'
            WHERE u.is_active = true
              AND (
                om.role IN ('admin', 'owner')
                OR EXISTS (
                  SELECT 1 FROM user_facility_assignments ufa
                  WHERE ufa.user_id = u.id
                    AND ufa.facility_id = :fac
                )
              )
            """
        ),
        {"org": org_id, "fac": facility_id},
    ).fetchall()
    return [r[0] for r in rows]


def _emit_variance_notification(
    db: Session,
    *,
    org_id: str,
    facility_id: str,
    facility_name: str,
    metric: str,
    z_score: float,
    peer_mean: float,
    facility_value: float,
    iso_week: str,
) -> int:
    """Write one Notification row per recipient. Returns count of rows
    actually inserted. notify_managers does the same fan-out for the
    rest of the codebase but we inline it here to also target users
    with UserFacilityAssignment (not just admins) — see plan.
    """
    from app.models.sqlalchemy_models import Notification

    direction = "above" if z_score > 0 else "below"
    bad_above = metric == "cpl"
    is_bad = (z_score > 0) if bad_above else (z_score < 0)
    severity = "warning" if is_bad else "info"

    delta = abs(facility_value - peer_mean) if peer_mean is not None else None
    delta_text = (
        f"{abs(round(z_score, 1))}σ"
        if delta is None
        else f"{abs(round(z_score, 1))}σ ({round(delta, 2)} {direction} peer mean)"
    )
    title = (
        f"{facility_name}'s {metric} is {direction} peers ({delta_text})"
    )
    message = (
        f"This week ({iso_week}), {facility_name}'s {metric} sits "
        f"{delta_text} compared with your other facilities. "
        + ("Worth investigating." if is_bad else "Worth celebrating.")
    )
    dedupe_key = f"facility_variance:{org_id}:{facility_id}:{metric}:{iso_week}"

    recipients = _recipient_user_ids(db, org_id=org_id, facility_id=facility_id)
    if not recipients:
        return 0

    extra = {
        "subtype": "facility_variance",
        "facility_id": facility_id,
        "facility_name": facility_name,
        "metric": metric,
        "z_score": round(z_score, 3),
        "direction": direction,
        "peer_mean": round(peer_mean, 4) if peer_mean is not None else None,
        "facility_value": round(facility_value, 4),
        "iso_week": iso_week,
        "dedupe_key": dedupe_key,
    }

    inserted = 0
    for user_id in recipients:
        try:
            row = Notification(
                organization_id=org_id,
                user_id=user_id,
                title=title[:255],
                message=message,
                notification_type="anomaly_detected",
                severity=severity,
                extra_data=extra,
            )
            db.add(row)
            inserted += 1
        except Exception as e:
            logger.warning(
                f"[FAC-VARIANCE] failed to write notification for user "
                f"{user_id}: {e}"
            )
    return inserted


def _detect_for_org(db: Session, org_id: str) -> dict[str, int]:
    """Run cross-facility variance detection for one org. Returns a
    small per-metric counter for run-summary aggregation.
    """
    from app.services.benchmark_service import compute_facility_benchmark

    today = date.today()
    iso_week = _iso_week_str(today)
    start = today - timedelta(days=_WINDOW_DAYS)
    end = today

    try:
        payload = compute_facility_benchmark(
            db,
            org_id=org_id,
            start_date=start,
            end_date=end,
            metrics=list(_TRACKED_METRICS),
        )
    except Exception as e:
        logger.warning(f"[FAC-VARIANCE] benchmark failed for org={org_id}: {e}")
        return {"orgs_seen": 1}

    facilities = payload.get("facilities", [])
    if len(facilities) < _MIN_FACILITIES_FOR_VARIANCE:
        return {"orgs_seen": 1, "skipped_low_count": 1}

    summary = {"orgs_seen": 1, "candidates": 0, "fired": 0, "deduped": 0}

    for metric in _TRACKED_METRICS:
        # Peer-z: exclude self when computing mean/stdev so a single
        # extreme outlier can't inflate the population variance and
        # hide itself. Mirrors the benchmark_service alert pass.
        for fac in facilities:
            value = fac["metrics"].get(metric, {}).get("value")
            if value is None:
                continue
            peers = [
                other["metrics"].get(metric, {}).get("value")
                for other in facilities
                if other["id"] != fac["id"]
                and other["metrics"].get(metric, {}).get("value") is not None
            ]
            if len(peers) < _MIN_FACILITIES_FOR_VARIANCE - 1:
                continue
            try:
                peer_mean = statistics.mean(peers)
                peer_stdev = statistics.stdev(peers)
            except statistics.StatisticsError:
                continue
            if peer_stdev <= 0:
                continue
            z = (value - peer_mean) / peer_stdev
            if abs(z) < _OUTLIER_ZSCORE:
                continue
            summary["candidates"] += 1

            if _recent_variance_notification_exists(
                db,
                org_id=org_id,
                facility_id=fac["id"],
                metric=metric,
                iso_week=iso_week,
            ):
                summary["deduped"] += 1
                continue

            inserted = _emit_variance_notification(
                db,
                org_id=org_id,
                facility_id=fac["id"],
                facility_name=fac["name"],
                metric=metric,
                z_score=z,
                peer_mean=peer_mean,
                facility_value=value,
                iso_week=iso_week,
            )
            if inserted:
                summary["fired"] += 1
                db.commit()

    return summary


@celery_app.task(
    name="app.workers.facility_variance_tasks.detect_facility_variance",
    bind=True,
    max_retries=2,
    soft_time_limit=600,
)
def detect_facility_variance(self) -> dict[str, Any]:
    """Top-level daily task. Iterates eligible orgs and runs cross-
    facility variance detection per metric.

    Scheduled at 03:20 UTC (between detect-anomalies-daily at 03:15
    and generate-module-briefs at 03:30) so its results are folded
    into the daily brief's anomaly section automatically.
    """
    started = datetime.now(timezone.utc)
    db = get_unscoped_session()
    summary: dict[str, Any] = {
        "orgs_seen": 0,
        "candidates": 0,
        "fired": 0,
        "deduped": 0,
        "skipped_low_count": 0,
    }
    try:
        org_ids = _list_eligible_orgs(db)
        for org_id in org_ids:
            try:
                per_org = _detect_for_org(db, org_id)
            except Exception as e:  # pragma: no cover
                logger.exception(
                    f"[FAC-VARIANCE] failed for org={org_id}: {e}"
                )
                continue
            for k, v in per_org.items():
                summary[k] = summary.get(k, 0) + v
    finally:
        db.close()

    duration = (datetime.now(timezone.utc) - started).total_seconds()
    logger.info(
        f"[FAC-VARIANCE] detect_facility_variance done in {duration:.1f}s: "
        f"{summary}"
    )
    return summary
