"""
Celery task: publish per-table staleness metrics to CloudWatch.

Epic 11 ops-hardening, Item 1. The whole audit happened because tasks
were failing silently for weeks. This task is the "next time a Celery
task goes silently dead, we'll know within hours instead of weeks" net.

For each watched table, query MAX(write_timestamp) and publish the age
(now - max) in seconds as a custom CloudWatch metric. CloudWatch alarms
threshold these so any table that stops getting written triggers an
alert without needing per-task heartbeat plumbing.

Why age-in-seconds instead of a heartbeat:
  - Heartbeats need every task to publish on success — easy to miss
    when adding new tasks, and the metric depends on the task running
    in the first place.
  - MAX(timestamp) on a small index scan is cheap and tells you the
    same thing: "did the table get written recently?"

CloudWatch metrics:
  Namespace:  ClarionLabs/DataFreshness
  MetricName: StalenessAgeSeconds
  Dimensions: Environment={production|staging}, Table=<name>

The probe itself runs every 30 minutes from beat. Alarm thresholds
should be roughly 2× the source task's interval (e.g., a weekly task
gets a ~10-day alarm threshold, allowing one missed run before paging).
"""

import os
from datetime import datetime, timezone

import boto3
from loguru import logger
from sqlalchemy import text

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session

AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
NAMESPACE = "ClarionLabs/DataFreshness"


# ---------------------------------------------------------------------------
# Probe registry
#
# Each entry: (metric_table_name, sql_query). The SQL must return one row,
# one column — the freshness timestamp (TIMESTAMP or TIMESTAMPTZ). NULL is
# allowed and represented as "the table is empty / never written"; we
# publish a sentinel large value so a NULL-bug doesn't look like fresh data.
#
# The table_name is the CloudWatch dimension value — keep it stable so
# alarm bindings don't break.
# ---------------------------------------------------------------------------

_PROBES = [
    (
        "synth_report_takeaways",
        "SELECT MAX(generated_at) FROM synth_report_takeaways",
    ),
    (
        "crm_enhancement_embeddings",
        # Track embedding freshness, not the row itself — call_note_embedding
        # is a column on crm_enhancement that gets back-filled by a daily
        # task. embedding_generated_at is the per-row stamp for that.
        "SELECT MAX(embedding_generated_at) FROM crm_enhancement "
        "WHERE call_note_embedding IS NOT NULL",
    ),
    (
        "search_term_keyword_recommendations",
        "SELECT MAX(created_at) FROM search_term_keyword_recommendations",
    ),
    (
        "ml_model_versions_call_lead_fatigue",
        # Weekly retraining health: the slowest of {call, lead, fatigue}
        # is what we alarm on. If any of the three goes stale, the MAX
        # across them stays older than the threshold.
        "SELECT MAX(created_at) FROM ml_model_versions "
        "WHERE model_type IN ('call_prediction', 'lead_prediction', 'fatigue')",
    ),
    (
        "notifications_anomaly_detected",
        "SELECT MAX(created_at) FROM notifications "
        "WHERE notification_type = 'anomaly_detected'",
    ),
    (
        "rep_daily_stats",
        # Daily aggregator: a stat_date older than yesterday means the
        # aggregator skipped a run. Treat stat_date as the freshness
        # timestamp (cast to a real timestamp at end-of-day so the
        # alarm threshold can be in seconds).
        "SELECT MAX(stat_date)::timestamp + interval '1 day' "
        "FROM rep_daily_stats",
    ),
]


# A NULL freshness query result means the table has zero rows. Treat that
# as "stale forever" with a 30-day sentinel so it's loudly stale but won't
# overflow CloudWatch's metric value range.
_EMPTY_TABLE_AGE_SECONDS = 30 * 24 * 60 * 60


def _get_cloudwatch():
    """CloudWatch client via the default credential chain (IAM task role
    in ECS, env vars locally). Returns None on any failure — observability
    must never break the worker."""
    try:
        return boto3.client("cloudwatch", region_name=AWS_REGION)
    except Exception:
        return None


def _compute_age_seconds(freshness_value) -> float:
    """Convert a freshness timestamp (or None) to an age in seconds."""
    if freshness_value is None:
        return float(_EMPTY_TABLE_AGE_SECONDS)
    if not isinstance(freshness_value, datetime):
        # Defensive: SQLAlchemy returns datetime, but a custom cast in the
        # SQL above (rep_daily_stats) could return a different type.
        return float(_EMPTY_TABLE_AGE_SECONDS)
    # Normalize to UTC-aware so the subtraction works regardless of the
    # column's tz-aware-ness.
    now = datetime.now(timezone.utc)
    if freshness_value.tzinfo is None:
        freshness_value = freshness_value.replace(tzinfo=timezone.utc)
    delta = now - freshness_value
    return max(0.0, delta.total_seconds())


@celery_app.task(
    name="app.workers.staleness_probe_tasks.publish_staleness_metrics",
    soft_time_limit=60,
    time_limit=90,
)
def publish_staleness_metrics():
    """Run all probes and publish StalenessAgeSeconds per table.

    No-op outside production: the only consumer is CloudWatch in prod.
    Staging could opt in by setting ENVIRONMENT=staging if we want
    pre-prod alarms.
    """
    if ENVIRONMENT not in ("production", "staging"):
        logger.debug(
            f"staleness_probe: skipping ({ENVIRONMENT=}, only runs in "
            f"production/staging)"
        )
        return {"status": "skipped", "environment": ENVIRONMENT}

    cw = _get_cloudwatch()
    if cw is None:
        logger.warning("staleness_probe: CloudWatch client unavailable")
        return {"status": "no_cloudwatch"}

    db = get_unscoped_session()
    metric_data = []
    results = {}
    try:
        for table_name, sql in _PROBES:
            try:
                row = db.execute(text(sql)).fetchone()
                freshness = row[0] if row else None
                age_seconds = _compute_age_seconds(freshness)
                results[table_name] = age_seconds
                metric_data.append(
                    {
                        "MetricName": "StalenessAgeSeconds",
                        "Value": age_seconds,
                        "Unit": "Seconds",
                        "Dimensions": [
                            {"Name": "Environment", "Value": ENVIRONMENT},
                            {"Name": "Table", "Value": table_name},
                        ],
                    }
                )
            except Exception as probe_err:
                # One bad probe shouldn't blackhole the others. Log + skip.
                logger.warning(
                    f"staleness_probe: query failed for {table_name}: {probe_err}"
                )
                results[table_name] = "error"
    finally:
        db.close()

    if not metric_data:
        return {"status": "no_metrics", "results": results}

    try:
        # CloudWatch accepts up to 1000 metrics per call; we have 6.
        cw.put_metric_data(Namespace=NAMESPACE, MetricData=metric_data)
        logger.debug(
            f"staleness_probe: published {len(metric_data)} metrics: {results}"
        )
    except Exception as e:
        logger.warning(f"staleness_probe: put_metric_data failed: {e}")
        return {"status": "publish_failed", "error": str(e), "results": results}

    return {"status": "success", "results": results}
