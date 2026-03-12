"""
Tests for Meta leads sync gap detection and auto-backfill.

Verifies that _calculate_days_back() correctly detects sync coverage gaps
and expands the lookback window to prevent data loss after outages.
"""
import time
from unittest.mock import patch, MagicMock

import pytest


# ---------------------------------------------------------------------------
# _calculate_days_back tests
# ---------------------------------------------------------------------------

class TestCalculateDaysBack:
    """Test the gap detection logic in _calculate_days_back."""

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_no_redis_returns_default(self, mock_get_redis):
        """When Redis is unavailable, return the default days_back."""
        mock_get_redis.return_value = None

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        assert _calculate_days_back(default_days=3) == 3

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_no_coverage_history_returns_default(self, mock_get_redis):
        """When there's no coverage_to key in Redis (fresh deployment), return default."""
        mock_redis = MagicMock()
        mock_redis.get.return_value = None
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        assert _calculate_days_back(default_days=3) == 3

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_recent_coverage_returns_default(self, mock_get_redis):
        """When last coverage was recent (within default window), return default."""
        mock_redis = MagicMock()
        # Last coverage 1 hour ago
        mock_redis.get.return_value = str(int(time.time()) - 3600)
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        assert _calculate_days_back(default_days=3) == 3

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_five_day_gap_expands_window(self, mock_get_redis):
        """When there's a 5-day gap, expand to 6 days (gap + 1 overlap)."""
        mock_redis = MagicMock()
        # Last coverage 5 days ago
        mock_redis.get.return_value = str(int(time.time()) - (5 * 86400))
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        result = _calculate_days_back(default_days=3)
        assert result == 6  # 5 days gap + 1 day overlap

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_ten_day_gap_expands_window(self, mock_get_redis):
        """When there's a 10-day gap, expand to 11 days."""
        mock_redis = MagicMock()
        mock_redis.get.return_value = str(int(time.time()) - (10 * 86400))
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        result = _calculate_days_back(default_days=3)
        assert result == 11

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_hundred_day_gap_capped_at_90(self, mock_get_redis):
        """When gap exceeds 90 days, cap at 90 (Meta API limit)."""
        mock_redis = MagicMock()
        # Last coverage 100 days ago
        mock_redis.get.return_value = str(int(time.time()) - (100 * 86400))
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        result = _calculate_days_back(default_days=3)
        assert result == 90

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_exactly_default_window_expands_by_one(self, mock_get_redis):
        """When gap equals default window, expand by 1 for overlap safety."""
        mock_redis = MagicMock()
        # Last coverage exactly 3 days ago — at boundary, gap detection kicks in
        mock_redis.get.return_value = str(int(time.time()) - (3 * 86400))
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        result = _calculate_days_back(default_days=3)
        assert result == 4  # 3 day gap + 1 day overlap

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_redis_exception_returns_default(self, mock_get_redis):
        """When Redis raises an exception, gracefully return default."""
        mock_redis = MagicMock()
        mock_redis.get.side_effect = Exception("Redis connection lost")
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _calculate_days_back
        assert _calculate_days_back(default_days=3) == 3


# ---------------------------------------------------------------------------
# _write_heartbeat coverage tracking tests
# ---------------------------------------------------------------------------

class TestWriteHeartbeatCoverage:
    """Test that _write_heartbeat correctly writes coverage window keys."""

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_success_writes_coverage_keys(self, mock_get_redis):
        """On success, coverage_from and coverage_to should be set."""
        mock_redis = MagicMock()
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _write_heartbeat

        before = int(time.time())
        _write_heartbeat("success", synced=5, days_back=3)
        after = int(time.time())

        # Check that coverage keys were set
        set_calls = {call.args[0]: call.args[1] for call in mock_redis.set.call_args_list}

        assert "meta_sync:coverage_from" in set_calls
        assert "meta_sync:coverage_to" in set_calls
        assert "meta_sync:last_run_at" in set_calls
        assert set_calls["meta_sync:last_run_synced"] == "5"
        assert set_calls["meta_sync:last_run_status"] == "success"

        # coverage_to should be approximately now
        coverage_to = int(set_calls["meta_sync:coverage_to"])
        assert before <= coverage_to <= after

        # coverage_from should be ~3 days before coverage_to
        coverage_from = int(set_calls["meta_sync:coverage_from"])
        expected_from = coverage_to - (3 * 86400)
        assert coverage_from == expected_from

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_error_does_not_write_coverage_keys(self, mock_get_redis):
        """On error, coverage keys should NOT be updated."""
        mock_redis = MagicMock()
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _write_heartbeat
        _write_heartbeat("error", synced=0)

        set_calls = {call.args[0] for call in mock_redis.set.call_args_list}
        assert "meta_sync:coverage_from" not in set_calls
        assert "meta_sync:coverage_to" not in set_calls

    @patch("app.workers.meta_leads_sync_tasks._get_redis")
    def test_backfill_writes_expanded_coverage(self, mock_get_redis):
        """When days_back is expanded (backfill), coverage_from reflects the larger window."""
        mock_redis = MagicMock()
        mock_get_redis.return_value = mock_redis

        from app.workers.meta_leads_sync_tasks import _write_heartbeat
        _write_heartbeat("success", synced=50, days_back=30)

        set_calls = {call.args[0]: call.args[1] for call in mock_redis.set.call_args_list}
        coverage_to = int(set_calls["meta_sync:coverage_to"])
        coverage_from = int(set_calls["meta_sync:coverage_from"])

        # coverage_from should be ~30 days before coverage_to
        expected_from = coverage_to - (30 * 86400)
        assert coverage_from == expected_from


# ---------------------------------------------------------------------------
# sync_meta_leads integration with gap detection
# ---------------------------------------------------------------------------

class TestSyncMetaLeadsGapDetection:
    """Test that sync_meta_leads uses _calculate_days_back."""

    @patch("app.workers.meta_leads_sync_tasks.requests.post")
    @patch("app.workers.meta_leads_sync_tasks._write_heartbeat")
    @patch("app.workers.meta_leads_sync_tasks._calculate_days_back")
    def test_uses_expanded_days_on_gap(self, mock_calc, mock_heartbeat, mock_post):
        """When a gap is detected, sync should use the expanded window."""
        mock_calc.return_value = 15  # Simulating a gap requiring 15-day lookback
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"total_synced": 10, "total_duplicates_skipped": 5, "total_errors": 0}
        )

        from app.workers.meta_leads_sync_tasks import sync_meta_leads
        # Call the underlying function (not as celery task)
        result = sync_meta_leads(days_back=3)

        # Verify it called the API with expanded days_back
        call_json = mock_post.call_args.kwargs.get("json") or mock_post.call_args[1].get("json")
        assert call_json["days_back"] == 15

        # Verify heartbeat was called with expanded days
        mock_heartbeat.assert_called_with("success", 10, 15)

    @patch("app.workers.meta_leads_sync_tasks.requests.post")
    @patch("app.workers.meta_leads_sync_tasks._write_heartbeat")
    @patch("app.workers.meta_leads_sync_tasks._calculate_days_back")
    def test_uses_longer_timeout_on_backfill(self, mock_calc, mock_heartbeat, mock_post):
        """Backfill runs should use a longer HTTP timeout."""
        mock_calc.return_value = 30  # Backfill scenario
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"total_synced": 0, "total_duplicates_skipped": 0, "total_errors": 0}
        )

        from app.workers.meta_leads_sync_tasks import sync_meta_leads
        sync_meta_leads(days_back=3)

        # Verify timeout was 600 (backfill) not 300 (normal)
        assert mock_post.call_args.kwargs.get("timeout") == 600

    @patch("app.workers.meta_leads_sync_tasks.requests.post")
    @patch("app.workers.meta_leads_sync_tasks._write_heartbeat")
    @patch("app.workers.meta_leads_sync_tasks._calculate_days_back")
    def test_normal_run_uses_default_timeout(self, mock_calc, mock_heartbeat, mock_post):
        """Normal runs (no gap) should use the standard timeout."""
        mock_calc.return_value = 3  # No gap
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"total_synced": 0, "total_duplicates_skipped": 0, "total_errors": 0}
        )

        from app.workers.meta_leads_sync_tasks import sync_meta_leads
        sync_meta_leads(days_back=3)

        assert mock_post.call_args.kwargs.get("timeout") == 300
