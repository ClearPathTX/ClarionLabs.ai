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

AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
CLUSTER_NAME = os.getenv("ECS_CLUSTER", "clearpath-prod")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
SERVICE_NAME = os.getenv("SERVICE_NAME", "unknown")


def _get_cloudwatch():
    try:
        return boto3.client("cloudwatch", region_name=AWS_REGION)
    except Exception:
        return None


def _get_pool_stats():
    try:
        from app.db.session import engine
        pool = engine.pool
        checked_out = pool.checkedout()
        size = pool.size()
        max_total = size + pool._max_overflow  # type: ignore[attr-defined]
        exhaustion_pct = (checked_out / max_total * 100) if max_total > 0 else 0.0
        return checked_out, exhaustion_pct, max_total
    except Exception as e:
        logger.warning(f"db_pool_metrics: Failed to read pool stats: {e}")
        return None


@celery_app.task(
    name="app.workers.db_pool_metrics_tasks.publish_db_pool_metrics",
    soft_time_limit=30,
    time_limit=45,
)
def publish_db_pool_metrics():
    if ENVIRONMENT != "production":
        return

    result = _get_pool_stats()
    if result is None:
        return

    checked_out, exhaustion_pct, max_total = result

    cw = _get_cloudwatch()
    if not cw:
        logger.warning("db_pool_metrics: CloudWatch client unavailable, skipping")
        return

    cluster_dim = [{"Name": "Cluster", "Value": CLUSTER_NAME}]
    service_dim = [
        {"Name": "Cluster", "Value": CLUSTER_NAME},
        {"Name": "ServiceName", "Value": SERVICE_NAME},
    ]

    metric_data = []
    for dim in (cluster_dim, service_dim):
        metric_data.extend([
            {
                "MetricName": "DBPoolExhaustionPct",
                "Value": exhaustion_pct,
                "Unit": "Percent",
                "Dimensions": dim,
            },
            {
                "MetricName": "DBPoolCheckedOut",
                "Value": float(checked_out),
                "Unit": "Count",
                "Dimensions": dim,
            },
            {
                "MetricName": "DBPoolMaxTotal",
                "Value": float(max_total),
                "Unit": "Count",
                "Dimensions": dim,
            },
        ])

    try:
        cw.put_metric_data(Namespace="ClarionLabs/Infrastructure", MetricData=metric_data)
        logger.debug(
            f"db_pool_metrics: service={SERVICE_NAME} exhaustion={exhaustion_pct:.1f}% "
            f"checked_out={checked_out}/{max_total}"
        )
    except Exception as e:
        logger.warning(f"db_pool_metrics: Failed to publish metrics: {e}")
