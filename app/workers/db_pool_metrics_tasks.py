"""
Celery task to publish DB connection pool metrics to CloudWatch.

Runs every 60 seconds via Beat. Reads pool stats from the SQLAlchemy
engine and publishes exhaustion percentage and checked-out count.

CloudWatch metric:
  Namespace: ClarionLabs/Infrastructure
  MetricName: DBPoolExhaustionPct, DBPoolCheckedOut
  Dimensions: Cluster=clearpath-prod
"""

import os

import boto3
from loguru import logger

from app.workers.celery_app import celery_app

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
CLUSTER_NAME = os.getenv("ECS_CLUSTER", "clearpath-prod")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_cloudwatch():
    try:
        return boto3.client("cloudwatch", region_name=AWS_REGION)
    except Exception:
        return None


def _get_pool_stats():
    """Read pool stats from the SQLAlchemy engine."""
    try:
        from app.db.session import engine
        pool = engine.pool
        checked_out = pool.checkedout()
        size = pool.size()
        overflow = pool.overflow()
        max_total = size + pool._max_overflow  # type: ignore[attr-defined]
        exhaustion_pct = (checked_out / max_total * 100) if max_total > 0 else 0.0
        return checked_out, exhaustion_pct
    except Exception as e:
        logger.warning(f"db_pool_metrics: Failed to read pool stats: {e}")
        return None


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------
@celery_app.task(
    name="app.workers.db_pool_metrics_tasks.publish_db_pool_metrics",
    soft_time_limit=30,
    time_limit=45,
)
def publish_db_pool_metrics():
    """Read DB pool stats and publish to CloudWatch."""
    if ENVIRONMENT != "production":
        return

    result = _get_pool_stats()
    if result is None:
        return

    checked_out, exhaustion_pct = result

    cw = _get_cloudwatch()
    if not cw:
        logger.warning("db_pool_metrics: CloudWatch client unavailable, skipping")
        return

    dimensions = [{"Name": "Cluster", "Value": CLUSTER_NAME}]

    try:
        cw.put_metric_data(
            Namespace="ClarionLabs/Infrastructure",
            MetricData=[
                {
                    "MetricName": "DBPoolExhaustionPct",
                    "Value": exhaustion_pct,
                    "Unit": "Percent",
                    "Dimensions": dimensions,
                },
                {
                    "MetricName": "DBPoolCheckedOut",
                    "Value": float(checked_out),
                    "Unit": "Count",
                    "Dimensions": dimensions,
                },
            ],
        )
        logger.debug(
            f"db_pool_metrics: Published exhaustion={exhaustion_pct:.1f}% "
            f"checked_out={checked_out}"
        )
    except Exception as e:
        logger.warning(f"db_pool_metrics: Failed to publish metrics: {e}")
