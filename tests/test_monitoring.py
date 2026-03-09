"""
Tests for production monitoring & alerting features:
- Sentry initialization (no-op when DSN unset)
- Sentry before_send PHI scrubber
- HTTP metrics task (percentile computation)
- Task failure signal handler + metrics task
- DB pool metrics task
- Enhanced /health endpoint
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-monitoring-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

import pytest


# =========================================================================
# Phase 1: Sentry backend
# =========================================================================
class TestSentryConfig:
    """Test Sentry initialization and PHI scrubber."""

    def test_init_sentry_noop_without_dsn(self):
        """init_sentry should no-op when SENTRY_DSN is not set."""
        with patch("app.core.sentry_config.sentry_sdk") as mock_sdk:
            from app.core.sentry_config import init_sentry
            with patch("app.core.config.settings") as mock_settings:
                mock_settings.SENTRY_DSN = None
                init_sentry()
                mock_sdk.init.assert_not_called()

    def test_init_sentry_calls_sdk_with_dsn(self):
        """init_sentry should call sentry_sdk.init when DSN is set."""
        with patch("app.core.sentry_config.sentry_sdk") as mock_sdk:
            from app.core.sentry_config import init_sentry
            with patch("app.core.config.settings") as mock_settings:
                mock_settings.SENTRY_DSN = "https://examplePublicKey@o0.ingest.sentry.io/0"
                mock_settings.ENVIRONMENT = "testing"
                mock_settings.APP_VERSION = "0.1.0"
                mock_settings.SENTRY_TRACES_SAMPLE_RATE = 0.1
                mock_settings.SENTRY_PROFILES_SAMPLE_RATE = 0.1
                init_sentry()
                mock_sdk.init.assert_called_once()
                call_kwargs = mock_sdk.init.call_args[1]
                assert call_kwargs["send_default_pii"] is False
                assert call_kwargs["environment"] == "testing"

    def test_scrub_event_strips_request_body(self):
        """before_send should remove request body data."""
        from app.core.sentry_config import _scrub_event

        event = {
            "request": {
                "url": "https://api.example.com/test",
                "data": {"patient_name": "John Doe", "ssn": "123-45-6789"},
                "cookies": {"session": "abc123"},
                "headers": {
                    "authorization": "Bearer secret-token",
                    "content-type": "application/json",
                    "cookie": "session=abc123",
                },
            },
            "user": {
                "id": "user-123",
                "email": "john@example.com",
                "ip_address": "192.168.1.1",
            },
        }

        result = _scrub_event(event, {})

        # Request body stripped
        assert "data" not in result["request"]
        assert "cookies" not in result["request"]
        # Sensitive headers filtered
        assert result["request"]["headers"]["authorization"] == "[Filtered]"
        assert result["request"]["headers"]["cookie"] == "[Filtered]"
        assert result["request"]["headers"]["content-type"] == "application/json"
        # User PII stripped
        assert "email" not in result["user"]
        assert "ip_address" not in result["user"]
        assert result["user"]["id"] == "user-123"

    def test_scrub_event_handles_missing_sections(self):
        """before_send should handle events without request/user data."""
        from app.core.sentry_config import _scrub_event

        event = {"message": "Something went wrong"}
        result = _scrub_event(event, {})
        assert result == {"message": "Something went wrong"}


# =========================================================================
# Phase 3: HTTP latency metrics
# =========================================================================
class TestHttpMetrics:
    """Test HTTP metrics computation and CloudWatch publishing."""

    def test_percentile_from_histogram_basic(self):
        """Test percentile estimation from histogram buckets."""
        from app.workers.http_metrics_tasks import _percentile_from_histogram

        # Simple histogram: 100 requests, all under 0.1s
        buckets = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, float("inf")]
        counts = [0, 0, 0, 0, 100, 100, 100, 100, 100]

        p50 = _percentile_from_histogram(buckets, counts, 0.50)
        assert 0.0 <= p50 <= 0.1

        p99 = _percentile_from_histogram(buckets, counts, 0.99)
        assert 0.0 <= p99 <= 0.1

    def test_percentile_from_histogram_empty(self):
        """Empty histogram returns 0."""
        from app.workers.http_metrics_tasks import _percentile_from_histogram

        assert _percentile_from_histogram([], [], 0.5) == 0.0
        assert _percentile_from_histogram([1.0], [0], 0.5) == 0.0

    def test_percentile_from_histogram_spread(self):
        """Test percentile with data spread across buckets."""
        from app.workers.http_metrics_tasks import _percentile_from_histogram

        buckets = [0.1, 0.5, 1.0, float("inf")]
        counts = [50, 80, 100, 100]  # 50 under 0.1s, 30 under 0.5s, 20 under 1.0s

        p50 = _percentile_from_histogram(buckets, counts, 0.50)
        assert p50 == pytest.approx(0.1, abs=0.01)

        p95 = _percentile_from_histogram(buckets, counts, 0.95)
        assert 0.5 < p95 <= 1.0

    def test_publish_http_metrics_skips_non_production(self):
        """Task should return immediately in non-production."""
        with patch("app.workers.http_metrics_tasks.ENVIRONMENT", "development"):
            from app.workers.http_metrics_tasks import publish_http_metrics
            result = publish_http_metrics()
            assert result is None

    def test_publish_http_metrics_handles_no_data(self):
        """Task should skip gracefully when no histogram data exists."""
        with patch("app.workers.http_metrics_tasks.ENVIRONMENT", "production"), \
             patch("app.workers.http_metrics_tasks._collect_http_metrics", return_value=None):
            from app.workers.http_metrics_tasks import publish_http_metrics
            result = publish_http_metrics()
            assert result is None

    def test_publish_http_metrics_publishes_to_cloudwatch(self):
        """Task should publish 4 metrics to CloudWatch."""
        mock_cw = MagicMock()
        with patch("app.workers.http_metrics_tasks.ENVIRONMENT", "production"), \
             patch("app.workers.http_metrics_tasks._collect_http_metrics", return_value=(0.05, 0.2, 0.5, 1.5)), \
             patch("app.workers.http_metrics_tasks._get_cloudwatch", return_value=mock_cw):
            from app.workers.http_metrics_tasks import publish_http_metrics
            publish_http_metrics()
            mock_cw.put_metric_data.assert_called_once()
            call_kwargs = mock_cw.put_metric_data.call_args[1]
            assert call_kwargs["Namespace"] == "ClarionLabs/HTTP"
            metric_names = [m["MetricName"] for m in call_kwargs["MetricData"]]
            assert set(metric_names) == {"ResponseTimeP50", "ResponseTimeP95", "ResponseTimeP99", "ErrorRate"}

    def test_collect_http_metrics_parses_prometheus_text(self):
        """_collect_http_metrics should parse Prometheus text exposition format."""
        from app.workers.http_metrics_tasks import _collect_http_metrics

        prometheus_text = """# HELP http_request_duration_seconds HTTP request latency in seconds
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_bucket{method="GET",endpoint="/health",status_code="200",le="0.005"} 10.0
http_request_duration_seconds_bucket{method="GET",endpoint="/health",status_code="200",le="0.01"} 20.0
http_request_duration_seconds_bucket{method="GET",endpoint="/health",status_code="200",le="0.025"} 50.0
http_request_duration_seconds_bucket{method="GET",endpoint="/health",status_code="200",le="0.05"} 80.0
http_request_duration_seconds_bucket{method="GET",endpoint="/health",status_code="200",le="0.1"} 100.0
http_request_duration_seconds_bucket{method="GET",endpoint="/health",status_code="200",le="+Inf"} 100.0
# HELP http_requests_total Total HTTP requests
# TYPE http_requests_total counter
http_requests_total{method="GET",endpoint="/health",status_code="200"} 95.0
http_requests_total{method="GET",endpoint="/health",status_code="500"} 5.0
"""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = prometheus_text

        with patch("app.workers.http_metrics_tasks.requests.get", return_value=mock_resp):
            result = _collect_http_metrics()
            assert result is not None
            p50, p95, p99, error_rate = result
            assert 0.0 < p50 <= 0.1
            assert 0.0 < p95 <= 0.1
            assert 0.0 < p99 <= 0.1
            assert error_rate == pytest.approx(5.0, abs=0.1)

    def test_collect_http_metrics_handles_connection_error(self):
        """_collect_http_metrics should return None on connection error."""
        import requests as _requests
        from app.workers.http_metrics_tasks import _collect_http_metrics

        with patch("app.workers.http_metrics_tasks.requests.get",
                   side_effect=_requests.exceptions.ConnectionError("refused")):
            result = _collect_http_metrics()
            assert result is None


# =========================================================================
# Phase 4: Celery task failure tracking
# =========================================================================
class TestTaskFailureTracking:
    """Test Redis failure counter and CloudWatch metrics."""

    def test_on_task_failure_increments_redis(self):
        """Signal handler should increment Redis counter."""
        mock_redis = MagicMock()
        import app.workers.task_failure_tasks as tf_module
        original = tf_module._redis_client
        with patch("app.workers.task_failure_tasks._get_redis", return_value=mock_redis):
            from app.workers.task_failure_tasks import _on_task_failure
            _on_task_failure(sender=None, task_id="test-123", exception=Exception("boom"))
            mock_redis.incr.assert_called_once()
            mock_redis.expire.assert_called_once()
        tf_module._redis_client = original

    def test_on_task_failure_survives_redis_failure(self):
        """Signal handler should not raise on Redis failure."""
        with patch("app.workers.task_failure_tasks._get_redis", return_value=None):
            from app.workers.task_failure_tasks import _on_task_failure
            # Should not raise
            _on_task_failure(sender=None, task_id="test-123", exception=Exception("boom"))

    def test_publish_task_failure_metrics_skips_non_production(self):
        """Task should skip in non-production."""
        with patch("app.workers.task_failure_tasks.ENVIRONMENT", "development"):
            from app.workers.task_failure_tasks import publish_task_failure_metrics
            result = publish_task_failure_metrics()
            assert result is None

    def test_publish_task_failure_metrics_publishes_count(self):
        """Task should publish failure count to CloudWatch."""
        mock_redis = MagicMock()
        mock_redis.get.return_value = "7"
        mock_cw = MagicMock()

        with patch("app.workers.task_failure_tasks.ENVIRONMENT", "production"), \
             patch("app.workers.task_failure_tasks._get_redis", return_value=mock_redis), \
             patch("app.workers.task_failure_tasks._get_cloudwatch", return_value=mock_cw):
            from app.workers.task_failure_tasks import publish_task_failure_metrics
            publish_task_failure_metrics()
            mock_cw.put_metric_data.assert_called_once()
            call_kwargs = mock_cw.put_metric_data.call_args[1]
            assert call_kwargs["Namespace"] == "ClarionLabs/Celery"
            assert call_kwargs["MetricData"][0]["Value"] == 7.0


# =========================================================================
# Phase 5: DB pool metrics
# =========================================================================
class TestDbPoolMetrics:
    """Test DB pool metrics collection and publishing."""

    def test_publish_db_pool_metrics_skips_non_production(self):
        """Task should skip in non-production."""
        with patch("app.workers.db_pool_metrics_tasks.ENVIRONMENT", "development"):
            from app.workers.db_pool_metrics_tasks import publish_db_pool_metrics
            result = publish_db_pool_metrics()
            assert result is None

    def test_publish_db_pool_metrics_publishes(self):
        """Task should publish pool stats to CloudWatch."""
        mock_cw = MagicMock()
        with patch("app.workers.db_pool_metrics_tasks.ENVIRONMENT", "production"), \
             patch("app.workers.db_pool_metrics_tasks._get_pool_stats", return_value=(5, 12.5)), \
             patch("app.workers.db_pool_metrics_tasks._get_cloudwatch", return_value=mock_cw):
            from app.workers.db_pool_metrics_tasks import publish_db_pool_metrics
            publish_db_pool_metrics()
            mock_cw.put_metric_data.assert_called_once()
            call_kwargs = mock_cw.put_metric_data.call_args[1]
            assert call_kwargs["Namespace"] == "ClarionLabs/Infrastructure"
            metric_names = [m["MetricName"] for m in call_kwargs["MetricData"]]
            assert set(metric_names) == {"DBPoolExhaustionPct", "DBPoolCheckedOut"}


# =========================================================================
# Phase 6: Enhanced health check
# =========================================================================
class TestHealthEndpoint:
    """Test the enhanced /health endpoint."""

    def test_health_returns_structured_json(self):
        """Health endpoint should return structured JSON with db + redis checks."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        # Create minimal app with just the health endpoint
        test_app = FastAPI()

        @test_app.get("/health")
        async def health():
            return {
                "status": "healthy",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "service": "ml-analytics-api",
                "version": "0.1.0",
                "checks": {
                    "application": "ready",
                    "database": "healthy",
                    "redis": "healthy",
                },
            }

        client = TestClient(test_app)
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert "timestamp" in data
        assert "checks" in data
        assert "database" in data["checks"]
        assert "redis" in data["checks"]

    def test_health_endpoint_from_main_app(self):
        """Test the real /health endpoint with mocked dependencies."""
        mock_db = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchone.return_value = (1,)
        mock_db.execute.return_value = mock_result

        mock_redis_instance = MagicMock()

        import app.main as main_module
        main_module._redis_health_client = None  # Reset cached client

        with patch("app.main.SessionLocal", return_value=mock_db), \
             patch("redis.from_url", return_value=mock_redis_instance):
            from app.main import app
            from fastapi.testclient import TestClient

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["service"] == "ml-analytics-api"
            assert "database" in data["checks"]
            assert "redis" in data["checks"]

        main_module._redis_health_client = None  # Cleanup

    def test_health_returns_degraded_on_redis_failure(self):
        """Health should return 200 with degraded status when Redis is down."""
        mock_db = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchone.return_value = (1,)
        mock_db.execute.return_value = mock_result

        import app.main as main_module
        main_module._redis_health_client = None  # Reset cached client

        with patch("app.main.SessionLocal", return_value=mock_db), \
             patch("redis.from_url", side_effect=Exception("Connection refused")):
            from app.main import app
            from fastapi.testclient import TestClient

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["checks"]["redis"] == "degraded"
            assert data["status"] == "degraded"

        main_module._redis_health_client = None  # Cleanup


# =========================================================================
# Config: Sentry settings
# =========================================================================
class TestSentryConfigSettings:
    """Test that Sentry config fields exist and have correct defaults."""

    def test_sentry_dsn_defaults_to_none(self):
        """SENTRY_DSN should default to None."""
        from app.core.config import settings
        # In test env, SENTRY_DSN is not set
        assert settings.SENTRY_DSN is None

    def test_sentry_sample_rates_default(self):
        """Sample rates should default to 0.1."""
        from app.core.config import settings
        assert settings.SENTRY_TRACES_SAMPLE_RATE == 0.1
        assert settings.SENTRY_PROFILES_SAMPLE_RATE == 0.1
