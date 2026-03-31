"""
Celery task to publish Redis queue depth to CloudWatch.

Runs every 60 seconds via Beat. Reads the pending task count from the
default Celery queue in Redis and publishes it as a custom CloudWatch
metric. This metric drives queue-depth-based auto-scaling for the
clearpath-celery ECS service.

CloudWatch metric:
  Namespace: ClarionLabs/Celery
  MetricName: QueueDepth
  Dimensions: Cluster=clearpath-prod, Queue=celery
"""

import os
from datetime import datetime

import boto3
import redis
from loguru import logger

from app.workers.celery_app import celery_app

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
CLUSTER_NAME = os.getenv("ECS_CLUSTER", "clearpath-prod")
QUEUE_NAME = "celery"  # Default Celery queue
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_redis():
    """Get Redis client with graceful fallback."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _get_cloudwatch():
    """Get CloudWatch client via default credential chain (IAM task role)."""
    try:
        return boto3.client("cloudwatch", region_name=AWS_REGION)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------
@celery_app.task(
    name="app.workers.queue_depth_tasks.publish_queue_depth",
    soft_time_limit=30,
    time_limit=45,
)
def publish_queue_depth():
    """Read Celery queue depth from Redis and publish to CloudWatch."""
    if ENVIRONMENT != "production":
        return

    r = _get_redis()
    if not r:
        logger.warning("queue_depth: Redis unavailable, skipping metric publish")
        return

    try:
        queue_depth = r.llen(QUEUE_NAME)
    except Exception as e:
        logger.warning(f"queue_depth: Failed to read queue length: {e}")
        return

    cw = _get_cloudwatch()
    if not cw:
        logger.warning("queue_depth: CloudWatch client unavailable, skipping")
        return

    try:
        cw.put_metric_data(
            Namespace="ClarionLabs/Celery",
            MetricData=[
                {
                    "MetricName": "QueueDepth",
                    "Value": float(queue_depth),
                    "Unit": "Count",
                    "Dimensions": [
                        {"Name": "Cluster", "Value": CLUSTER_NAME},
                        {"Name": "Queue", "Value": QUEUE_NAME},
                    ],
                }
            ],
        )
        # Write heartbeat to Redis
        try:
            r.set("worker_heartbeat:publish-queue-depth", str(int(datetime.utcnow().timestamp())))
        except Exception:
            pass
        logger.debug(f"queue_depth: Published QueueDepth={queue_depth}")
    except Exception as e:
        logger.warning(f"queue_depth: Failed to publish metric: {e}")
