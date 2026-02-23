"""
ML Learning Quality Evaluation — Task 6.1

Weekly Celery task that measures whether learned patterns are improving
recommendation quality over time. Computes acceptance rate, impact score,
and success rate from the existing recommendation_feedback table, compares
week-over-week, and creates a degradation alert if quality drops for
2 consecutive evaluation periods.

No new tables required — metrics are computed on-the-fly and cached in Redis.
Degradation alerts use the existing notifications table.
"""

import json
from datetime import datetime, timedelta
from loguru import logger
from sqlalchemy import text

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
# Minimum recommendations needed in a period to consider it evaluable.
# Prevents false positives from low-volume weeks.
MIN_SAMPLE_SIZE = 5

# If acceptance rate AND avg impact score both drop by this fraction
# for 2 consecutive evaluations, fire a degradation alert.
DEGRADATION_THRESHOLD = 0.10  # 10% relative decline

# Redis key prefix for storing evaluation history
REDIS_KEY_PREFIX = "ml_quality:"


# ---------------------------------------------------------------------------
# Main Celery Task
# ---------------------------------------------------------------------------
@celery_app.task(
    name="app.workers.learning_quality_tasks.evaluate_learning_quality",
    bind=True,
    max_retries=2,
    soft_time_limit=300,
    time_limit=360,
)
def evaluate_learning_quality(self):
    """
    Weekly evaluation of ML learning quality.

    1. Compute metrics for the current week and previous week
    2. Compare week-over-week
    3. Store results in Redis for the API endpoint
    4. If quality is declining for 2+ consecutive weeks, create a notification
    """
    db = get_unscoped_session()
    try:
        logger.info("Starting ML learning quality evaluation")

        now = datetime.utcnow()
        current_week_end = now
        current_week_start = now - timedelta(days=7)
        previous_week_end = current_week_start
        previous_week_start = previous_week_end - timedelta(days=7)

        # Compute metrics for both periods
        current = _compute_period_metrics(db, current_week_start, current_week_end)
        previous = _compute_period_metrics(db, previous_week_start, previous_week_end)

        # Compute week-over-week changes
        comparison = _compare_periods(current, previous)

        # Build the full evaluation result
        evaluation = {
            "evaluated_at": now.isoformat(),
            "current_period": {
                "start": current_week_start.isoformat(),
                "end": current_week_end.isoformat(),
                **current,
            },
            "previous_period": {
                "start": previous_week_start.isoformat(),
                "end": previous_week_end.isoformat(),
                **previous,
            },
            "comparison": comparison,
        }

        # Store in Redis first (degradation check reads history, needs current pushed)
        _store_in_redis(evaluation)

        # Check for degradation and alert if needed
        degradation_detected = _check_degradation_and_alert(db, evaluation)
        evaluation["degradation_detected"] = degradation_detected

        # Re-store with degradation flag included
        if degradation_detected:
            _store_in_redis(evaluation)

        logger.info(
            f"ML quality evaluation complete: "
            f"acceptance_rate={current['acceptance_rate']:.1%}, "
            f"avg_impact={current['avg_impact_score']:.3f}, "
            f"success_rate={current['success_rate']:.1%}, "
            f"degradation={'YES' if degradation_detected else 'no'}"
        )

        return evaluation

    except Exception as e:
        logger.error(f"ML learning quality evaluation failed: {e}")
        raise self.retry(exc=e, countdown=300)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Metrics Computation
# ---------------------------------------------------------------------------
def _compute_period_metrics(db, start_date: datetime, end_date: datetime) -> dict:
    """
    Compute quality metrics for a given period from recommendation_feedback.

    Returns:
        {
            "total_recommendations": int,
            "implemented_count": int,
            "rejected_count": int,
            "measured_count": int,
            "successful_count": int,
            "acceptance_rate": float,       # implemented / (implemented + rejected)
            "avg_impact_score": float,      # avg of impact_score where measured
            "success_rate": float,          # successful / measured
            "avg_confidence": float,        # avg of confidence_score
            "by_type": { ... },             # breakdown by recommendation_type
            "evaluable": bool,              # True if enough samples
        }
    """
    # Overall counts
    row = db.execute(text("""
        SELECT
            COUNT(*) AS total,
            COUNT(CASE WHEN feedback_status IN ('implemented', 'measuring') THEN 1 END) AS implemented,
            COUNT(CASE WHEN feedback_status = 'rejected' THEN 1 END) AS rejected,
            COUNT(CASE WHEN measurement_date IS NOT NULL THEN 1 END) AS measured,
            COUNT(CASE WHEN success = true THEN 1 END) AS successful,
            COALESCE(AVG(CASE WHEN measurement_date IS NOT NULL THEN impact_score END), 0) AS avg_impact,
            COALESCE(AVG(confidence_score), 0) AS avg_confidence
        FROM recommendation_feedback
        WHERE created_at >= :start_date AND created_at < :end_date
    """), {"start_date": start_date, "end_date": end_date}).fetchone()

    total = int(row[0] or 0)
    implemented = int(row[1] or 0)
    rejected = int(row[2] or 0)
    measured = int(row[3] or 0)
    successful = int(row[4] or 0)
    avg_impact = float(row[5] or 0)
    avg_confidence = float(row[6] or 0)

    decided = implemented + rejected
    acceptance_rate = (implemented / decided) if decided > 0 else 0.0
    success_rate = (successful / measured) if measured > 0 else 0.0

    # Breakdown by recommendation_type
    type_rows = db.execute(text("""
        SELECT
            recommendation_type,
            COUNT(*) AS total,
            COUNT(CASE WHEN feedback_status IN ('implemented', 'measuring') THEN 1 END) AS implemented,
            COUNT(CASE WHEN feedback_status = 'rejected' THEN 1 END) AS rejected,
            COUNT(CASE WHEN measurement_date IS NOT NULL THEN 1 END) AS measured,
            COUNT(CASE WHEN success = true THEN 1 END) AS successful,
            COALESCE(AVG(CASE WHEN measurement_date IS NOT NULL THEN impact_score END), 0) AS avg_impact
        FROM recommendation_feedback
        WHERE created_at >= :start_date AND created_at < :end_date
        GROUP BY recommendation_type
        ORDER BY COUNT(*) DESC
    """), {"start_date": start_date, "end_date": end_date}).fetchall()

    by_type = {}
    for tr in type_rows:
        t_decided = int(tr[2] or 0) + int(tr[3] or 0)
        t_measured = int(tr[4] or 0)
        by_type[tr[0]] = {
            "total": int(tr[1] or 0),
            "implemented": int(tr[2] or 0),
            "rejected": int(tr[3] or 0),
            "measured": t_measured,
            "successful": int(tr[5] or 0),
            "acceptance_rate": (int(tr[2] or 0) / t_decided) if t_decided > 0 else 0.0,
            "success_rate": (int(tr[5] or 0) / t_measured) if t_measured > 0 else 0.0,
            "avg_impact_score": float(tr[6] or 0),
        }

    return {
        "total_recommendations": total,
        "implemented_count": implemented,
        "rejected_count": rejected,
        "measured_count": measured,
        "successful_count": successful,
        "acceptance_rate": acceptance_rate,
        "avg_impact_score": avg_impact,
        "success_rate": success_rate,
        "avg_confidence": avg_confidence,
        "by_type": by_type,
        "evaluable": decided >= MIN_SAMPLE_SIZE,
    }


def _compare_periods(current: dict, previous: dict) -> dict:
    """Compute week-over-week changes."""
    def _pct_change(cur, prev):
        if prev == 0:
            return 0.0
        return (cur - prev) / abs(prev)

    return {
        "acceptance_rate_change": _pct_change(
            current["acceptance_rate"], previous["acceptance_rate"]
        ),
        "avg_impact_score_change": _pct_change(
            current["avg_impact_score"], previous["avg_impact_score"]
        ),
        "success_rate_change": _pct_change(
            current["success_rate"], previous["success_rate"]
        ),
        "total_recommendations_change": _pct_change(
            current["total_recommendations"], previous["total_recommendations"]
        ),
    }


# ---------------------------------------------------------------------------
# Redis Storage
# ---------------------------------------------------------------------------
def _store_in_redis(evaluation: dict):
    """Cache evaluation results in Redis for the API endpoint."""
    try:
        from app.core.config import settings
        import redis

        r = redis.from_url(settings.REDIS_URL)

        # Store current evaluation
        r.setex(
            f"{REDIS_KEY_PREFIX}latest",
            timedelta(days=14),  # Keep for 2 weeks
            json.dumps(evaluation, default=str),
        )

        # Append to history (keep last 12 evaluations = ~3 months)
        r.lpush(f"{REDIS_KEY_PREFIX}history", json.dumps(evaluation, default=str))
        r.ltrim(f"{REDIS_KEY_PREFIX}history", 0, 11)
        r.expire(f"{REDIS_KEY_PREFIX}history", int(timedelta(days=90).total_seconds()))

        logger.info("ML quality metrics stored in Redis")
    except Exception as e:
        # Redis failure is non-fatal — metrics are still logged and returned
        logger.warning(f"Failed to store ML quality metrics in Redis: {e}")


# ---------------------------------------------------------------------------
# Degradation Detection & Alerting
# ---------------------------------------------------------------------------
def _check_degradation_and_alert(db, evaluation: dict) -> bool:
    """
    Check if quality has degraded for 2 consecutive evaluations.

    Reads the previous evaluation from Redis history. If both the current
    and previous evaluations show declining acceptance_rate AND avg_impact_score,
    fire a degradation alert via the existing notifications table.

    Returns True if degradation was detected.
    """
    current = evaluation["current_period"]
    comparison = evaluation["comparison"]

    # Not enough data to evaluate
    if not current["evaluable"]:
        logger.info("Not enough samples for degradation detection, skipping")
        return False

    # Check if current period shows decline
    current_declining = (
        comparison["acceptance_rate_change"] < -DEGRADATION_THRESHOLD
        and comparison["avg_impact_score_change"] < -DEGRADATION_THRESHOLD
    )

    if not current_declining:
        return False

    # Check if previous evaluation also showed decline (2 consecutive)
    try:
        from app.core.config import settings
        import redis

        r = redis.from_url(settings.REDIS_URL)
        history_raw = r.lrange(f"{REDIS_KEY_PREFIX}history", 0, 1)

        if len(history_raw) < 2:
            # Not enough history — this is the first or second evaluation
            logger.info("First decline detected, monitoring (need 2 consecutive for alert)")
            return False

        prev_evaluation = json.loads(history_raw[1])
        prev_comparison = prev_evaluation.get("comparison", {})

        prev_declining = (
            prev_comparison.get("acceptance_rate_change", 0) < -DEGRADATION_THRESHOLD
            and prev_comparison.get("avg_impact_score_change", 0) < -DEGRADATION_THRESHOLD
        )

        if not prev_declining:
            logger.info("First decline detected, monitoring (previous week was stable)")
            return False

    except Exception as e:
        logger.warning(f"Could not check history for degradation: {e}")
        return False

    # 2 consecutive weeks of decline — fire alert
    logger.warning("ML learning quality degradation detected for 2 consecutive weeks!")
    _create_degradation_alert(db, evaluation)
    return True


def _create_degradation_alert(db, evaluation: dict):
    """Create a notification for all org admins about ML quality degradation."""
    current = evaluation["current_period"]
    comparison = evaluation["comparison"]

    title = "ML Learning Quality Degradation Detected"
    message = (
        f"Recommendation quality has declined for 2 consecutive weeks.\n\n"
        f"Current week metrics:\n"
        f"- Acceptance rate: {current['acceptance_rate']:.1%} "
        f"({comparison['acceptance_rate_change']:+.1%} vs last week)\n"
        f"- Avg impact score: {current['avg_impact_score']:.3f} "
        f"({comparison['avg_impact_score_change']:+.1%} vs last week)\n"
        f"- Success rate: {current['success_rate']:.1%}\n"
        f"- Sample size: {current['total_recommendations']} recommendations\n\n"
        f"This may indicate that learned patterns are no longer effective. "
        f"Consider reviewing recent ml_change_learnings entries or resetting "
        f"low-confidence patterns."
    )

    extra_data = {
        "acceptance_rate": current["acceptance_rate"],
        "avg_impact_score": current["avg_impact_score"],
        "success_rate": current["success_rate"],
        "acceptance_rate_change": comparison["acceptance_rate_change"],
        "impact_score_change": comparison["avg_impact_score_change"],
        "evaluated_at": evaluation["evaluated_at"],
    }

    try:
        # Get all admin/owner users across all orgs
        admin_rows = db.execute(text("""
            SELECT DISTINCT om.user_id, om.organization_id
            FROM organization_members om
            WHERE om.role IN ('owner', 'admin')
        """)).fetchall()

        if not admin_rows:
            logger.warning("No admins found for degradation alert")
            return

        for user_id, org_id in admin_rows:
            db.execute(text("""
                INSERT INTO notifications
                    (organization_id, user_id, title, message,
                     notification_type, severity, extra_data, created_at)
                VALUES
                    (:org_id, :user_id, :title, :message,
                     'ml_quality_degradation', 'critical', :extra_data, :created_at)
            """), {
                "org_id": org_id,
                "user_id": user_id,
                "title": title,
                "message": message,
                "extra_data": json.dumps(extra_data),
                "created_at": datetime.utcnow(),
            })

        db.commit()
        logger.info(f"Degradation alerts created for {len(admin_rows)} admins")

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to create degradation alerts: {e}")
