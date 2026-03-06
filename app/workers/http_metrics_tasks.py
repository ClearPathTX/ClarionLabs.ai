"""
Celery task to publish HTTP latency percentiles and error rate to CloudWatch.

Runs every 60 seconds via Beat. Reads Prometheus histogram/counter data
from the in-process prometheus_client registry and computes p50, p95, p99
latency plus 5xx error rate.

CloudWatch metric:
  Namespace: ClarionLabs/HTTP
  MetricName: ResponseTimeP50, ResponseTimeP95, ResponseTimeP99, ErrorRate
  Dimensions: Cluster=clearpath-prod
"""

import os

import boto3
from loguru import logger
from prometheus_client import REGISTRY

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
    """Get CloudWatch client via default credential chain (IAM task role)."""
    try:
        return boto3.client("cloudwatch", region_name=AWS_REGION)
    except Exception:
        return None


def _percentile_from_histogram(buckets, counts, target):
    """
    Estimate a percentile from histogram bucket boundaries and cumulative counts.

    buckets: list of upper-bound floats (ascending), last is +Inf
    counts: list of cumulative counts per bucket
    target: percentile as fraction (e.g. 0.95)
    """
    if not counts or counts[-1] == 0:
        return 0.0

    total = counts[-1]
    threshold = total * target

    for i, count in enumerate(counts):
        if count >= threshold:
            # Linear interpolation within bucket
            prev_count = counts[i - 1] if i > 0 else 0
            prev_bound = buckets[i - 1] if i > 0 else 0
            upper_bound = buckets[i]
            if upper_bound == float("inf"):
                # Can't interpolate into +Inf; use previous bound
                return prev_bound
            bucket_width = upper_bound - prev_bound
            bucket_count = count - prev_count
            if bucket_count == 0:
                return upper_bound
            fraction = (threshold - prev_count) / bucket_count
            return prev_bound + fraction * bucket_width

    return 0.0


def _collect_http_metrics():
    """
    Read Prometheus histogram and counter data from the registry.

    Returns (p50, p95, p99, error_rate_pct) or None on failure.
    """
    try:
        # Collect all metrics from registry
        duration_buckets = []  # (upper_bound, cumulative_count)
        total_requests = 0.0
        error_requests = 0.0

        for metric in REGISTRY.collect():
            if metric.name == "http_request_duration_seconds":
                for sample in metric.samples:
                    if sample.name == "http_request_duration_seconds_bucket":
                        le = float(sample.labels.get("le", "inf"))
                        duration_buckets.append((le, sample.value))

            elif metric.name == "http_requests_total":
                for sample in metric.samples:
                    if sample.name == "http_requests_total_total" or sample.name == "http_requests_total":
                        value = sample.value
                        total_requests += value
                        status = sample.labels.get("status_code", "")
                        if status.startswith("5"):
                            error_requests += value

        if not duration_buckets:
            return None

        # Aggregate across all label combinations: group by bucket boundary
        bucket_map = {}
        for le, count in duration_buckets:
            bucket_map[le] = bucket_map.get(le, 0) + count

        sorted_bounds = sorted(bucket_map.keys())
        sorted_counts = [bucket_map[b] for b in sorted_bounds]

        p50 = _percentile_from_histogram(sorted_bounds, sorted_counts, 0.50)
        p95 = _percentile_from_histogram(sorted_bounds, sorted_counts, 0.95)
        p99 = _percentile_from_histogram(sorted_bounds, sorted_counts, 0.99)

        error_rate = (error_requests / total_requests * 100) if total_requests > 0 else 0.0

        return p50, p95, p99, error_rate

    except Exception as e:
        logger.warning(f"http_metrics: Failed to collect Prometheus data: {e}")
        return None


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------
@celery_app.task(
    name="app.workers.http_metrics_tasks.publish_http_metrics",
    soft_time_limit=30,
    time_limit=45,
)
def publish_http_metrics():
    """Compute HTTP latency percentiles and error rate, publish to CloudWatch."""
    if ENVIRONMENT != "production":
        return

    result = _collect_http_metrics()
    if result is None:
        logger.debug("http_metrics: No histogram data available yet, skipping")
        return

    p50, p95, p99, error_rate = result

    cw = _get_cloudwatch()
    if not cw:
        logger.warning("http_metrics: CloudWatch client unavailable, skipping")
        return

    dimensions = [{"Name": "Cluster", "Value": CLUSTER_NAME}]

    try:
        cw.put_metric_data(
            Namespace="ClarionLabs/HTTP",
            MetricData=[
                {
                    "MetricName": "ResponseTimeP50",
                    "Value": p50,
                    "Unit": "Seconds",
                    "Dimensions": dimensions,
                },
                {
                    "MetricName": "ResponseTimeP95",
                    "Value": p95,
                    "Unit": "Seconds",
                    "Dimensions": dimensions,
                },
                {
                    "MetricName": "ResponseTimeP99",
                    "Value": p99,
                    "Unit": "Seconds",
                    "Dimensions": dimensions,
                },
                {
                    "MetricName": "ErrorRate",
                    "Value": error_rate,
                    "Unit": "Percent",
                    "Dimensions": dimensions,
                },
            ],
        )
        logger.debug(
            f"http_metrics: Published p50={p50:.4f}s p95={p95:.4f}s "
            f"p99={p99:.4f}s error_rate={error_rate:.2f}%"
        )
    except Exception as e:
        logger.warning(f"http_metrics: Failed to publish metrics: {e}")
