"""
Celery task failure tracking via Redis counters + CloudWatch metrics.

On each task failure, increments a Redis counter keyed by hour.
A Beat task publishes the current hour's failure count to CloudWatch
every 60 seconds.

CloudWatch metric:
  Namespace: ClarionLabs/Celery
  MetricName: TaskFailures
  Dimensions: Cluster=clearpath-prod
"""

import os
from datetime import datetime, timezone

import boto3
import redis
from celery.signals import task_failure
from loguru import logger

from app.workers.celery_app import celery_app

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
CLUSTER_NAME = os.getenv("ECS_CLUSTER", "clearpath-prod")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
COUNTER_TTL = 7200  # 2 hours


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_redis_client = None


def _get_redis():
    """Return a lazy-initialized Redis client (avoids new connection per failure)."""
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = redis.from_url(REDIS_URL, decode_responses=True)
        except Exception:
            return None
    try:
        _redis_client.ping()
        return _redis_client
    except Exception:
        # Connection lost — reset and retry next time
        _redis_client = None
        return None


def _get_cloudwatch():
    try:
        return boto3.client("cloudwatch", region_name=AWS_REGION)
    except Exception:
        return None


def _current_hour_key():
    now = datetime.now(timezone.utc)
    return f"celery:task_failures:{now.strftime('%Y%m%d_%H')}"


# ---------------------------------------------------------------------------
# Signal handler — registers at import time
# ---------------------------------------------------------------------------
@task_failure.connect
def _on_task_failure(sender=None, task_id=None, exception=None, **kwargs):
    """Increment Redis failure counter on each Celery task failure."""
    try:
        r = _get_redis()
        if r:
            key = _current_hour_key()
            r.incr(key)
            r.expire(key, COUNTER_TTL)
    except Exception:
        pass  # Best-effort — don't break task error handling


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------
@celery_app.task(
    name="app.workers.task_failure_tasks.publish_task_failure_metrics",
    soft_time_limit=30,
    time_limit=45,
)
def publish_task_failure_metrics():
    """Read current hour's failure count from Redis, publish to CloudWatch."""
    if ENVIRONMENT != "production":
        return

    r = _get_redis()
    if not r:
        logger.warning("task_failures: Redis unavailable, skipping metric publish")
        return

    try:
        key = _current_hour_key()
        failures = int(r.get(key) or 0)
    except Exception as e:
        logger.warning(f"task_failures: Failed to read failure count: {e}")
        return

    cw = _get_cloudwatch()
    if not cw:
        logger.warning("task_failures: CloudWatch client unavailable, skipping")
        return

    try:
        cw.put_metric_data(
            Namespace="ClarionLabs/Celery",
            MetricData=[
                {
                    "MetricName": "TaskFailures",
                    "Value": float(failures),
                    "Unit": "Count",
                    "Dimensions": [
                        {"Name": "Cluster", "Value": CLUSTER_NAME},
                    ],
                }
            ],
        )
        logger.debug(f"task_failures: Published TaskFailures={failures}")
    except Exception as e:
        logger.warning(f"task_failures: Failed to publish metric: {e}")
