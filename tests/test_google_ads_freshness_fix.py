"""
Tests for ClickUp task 86e03jwx5:
  "🔴 CRITICAL: Google Ads data is 30–134 days stale for 5 of 8 accounts"

Two fixes are verified here:

FIX 1 — Freshness gate in insight methods:
  - generate_campaign_insight() checks freshness BEFORE calling Claude
  - generate_keyword_insight() checks freshness BEFORE calling Claude
  - Hard block (data_age_hours >= 720 / 30 days): returns without calling Claude,
    data_blocked=True in data_summary
  - Soft warning (freshness_warning present, data < 30 days old): warning injected
    into system_prompt, Claude IS called
  - Fresh data (< 24h): Claude called with clean prompt — no warning section
  - data_freshness dict always present in data_summary regardless of path
  - generate_keyword_insight scopes freshness to campaign_id when provided

FIX 2 — Google Ads sync worker (sync_google_ads_data Celery task):
  - Task is registered in celery beat schedule under 'google-ads-sync-daily'
  - Aborts early with status='misconfigured' when MCC credentials are missing
  - Returns status='no_accounts' when no active, sync-enabled accounts exist
  - Per-account error isolation: one failing account continues to the next
  - account.last_sync_status set to 'success' / 'error' on each account
  - account.consecutive_failures incremented on failure
  - _write_heartbeat called with final status and row counts
  - _sync_campaign_performance() computes ROAS in Python (not a GAQL field):
    ROAS = conversions_value / (cost_micros / 1_000_000)
  - _sync_campaign_performance() upserts correctly:
    - inserts new row when no existing row found
    - updates existing row attributes (no DB.add)
  - DB is rolled back when the GAQL stream raises an exception
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-freshness-fix-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.llm.google_insights import GoogleInsightsMixin
from app.llm.context_builder import ContextBuilderMixin


# ---------------------------------------------------------------------------
# Minimal harness — wraps GoogleInsightsMixin without InsightsGenerator.__init__
# ---------------------------------------------------------------------------

class _InsightTester(GoogleInsightsMixin, ContextBuilderMixin):
    """
    Thin wrapper that exposes GoogleInsightsMixin methods.
    Only sets self.db and self.claude_service; everything else is mocked per-test.
    """
    def __init__(self, claude_service=None):
        self.db = MagicMock()
        self.claude_service = claude_service or MagicMock()


# ---------------------------------------------------------------------------
# Freshness fixture factories
# ---------------------------------------------------------------------------

def _fresh_freshness(hours_ago: float = 2.0) -> dict:
    """Freshness dict for data younger than 24 hours (status='fresh')."""
    return {
        "latest_data_date": "2026-02-27",
        "last_synced_at": "2026-02-27T01:00:00+00:00",
        "data_age_hours": hours_ago,
        "freshness_status": "fresh",
        "freshness_warning": None,
    }


def _stale_freshness(hours_ago: float = 48.0) -> dict:
    """Freshness dict for data 24–720 hours old (status='stale')."""
    days_old = round(hours_ago / 24)
    return {
        "latest_data_date": "2026-02-25",
        "last_synced_at": "2026-02-25T01:00:00+00:00",
        "data_age_hours": hours_ago,
        "freshness_status": "stale",
        "freshness_warning": f"Data is {days_old} days old",
    }


def _blocked_freshness(hours_ago: float = 800.0) -> dict:
    """Freshness dict for data >= 720 hours old (hard-block threshold)."""
    days_old = round(hours_ago / 24)
    return {
        "latest_data_date": "2025-12-15",
        "last_synced_at": "2025-12-15T01:00:00+00:00",
        "data_age_hours": hours_ago,
        "freshness_status": "very_stale",
        "freshness_warning": f"Data is {days_old} days old",
    }


# Sample data returned by the mocked fetch methods
_SAMPLE_CAMPAIGNS = [
    {
        "campaign_id": 1,
        "campaign_name": "Forward Recovery",
        "impressions": 10_000,
        "clicks": 500,
        "conversions": 10.0,
        "cost": 5_234.21,
        "roas": 10.0,
    }
]

_SAMPLE_KEYWORDS = [
    {
        "keyword_id": 101,
        "keyword_text": "addiction treatment near me",
        "campaign_id": 1,
        "cost": 1_234.00,
        "impressions": 5_000,
        "clicks": 200,
        "conversions": 5.0,
    }
]


# ===========================================================================
# FIX 1A — generate_campaign_insight freshness gate
# ===========================================================================

class TestCampaignInsightFreshness:
    """
    Verify that generate_campaign_insight() checks freshness BEFORE Claude
    and correctly handles fresh / stale / very-stale data.
    """

    @pytest.mark.asyncio
    async def test_fresh_data_calls_claude_without_warning(self):
        """
        Fresh data (< 24h): Claude is called, no DATA FRESHNESS WARNING
        section in the system_prompt.
        """
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="Great insight")
        tester._fetch_campaign_data = AsyncMock(return_value=_SAMPLE_CAMPAIGNS)
        tester._get_google_data_freshness = MagicMock(return_value=_fresh_freshness())

        result = await tester.generate_campaign_insight("What's working?")

        tester.claude_service.generate_insight.assert_called_once()
        system_prompt = tester.claude_service.generate_insight.call_args.kwargs.get(
            "system_prompt", ""
        )
        assert "DATA FRESHNESS WARNING" not in system_prompt
        assert result.get("data_summary", {}).get("data_blocked") is not True

    @pytest.mark.asyncio
    async def test_stale_data_injects_warning_and_calls_claude(self):
        """
        Stale data (24–720h): warning section injected into system_prompt,
        Claude is still called (data is usable, just needs a caveat).
        """
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="Stale insight")
        tester._fetch_campaign_data = AsyncMock(return_value=_SAMPLE_CAMPAIGNS)
        tester._get_google_data_freshness = MagicMock(return_value=_stale_freshness(48))

        result = await tester.generate_campaign_insight("What's working?")

        tester.claude_service.generate_insight.assert_called_once()
        system_prompt = tester.claude_service.generate_insight.call_args.kwargs.get(
            "system_prompt", ""
        )
        assert "DATA FRESHNESS WARNING" in system_prompt
        assert "2 days old" in system_prompt
        assert result.get("data_summary", {}).get("data_blocked") is not True

    @pytest.mark.asyncio
    async def test_hard_block_30_days_stale_no_claude(self):
        """
        Data >= 720h (30 days) old: Claude MUST NOT be called.
        Response must include data_blocked=True.
        """
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock()
        tester._fetch_campaign_data = AsyncMock(return_value=_SAMPLE_CAMPAIGNS)
        tester._get_google_data_freshness = MagicMock(return_value=_blocked_freshness(800))

        result = await tester.generate_campaign_insight("What's working?")

        tester.claude_service.generate_insight.assert_not_called()
        assert result["data_summary"]["data_blocked"] is True
        assert "Data Too Stale" in result["response"] or "33 days" in result["response"]

    @pytest.mark.asyncio
    async def test_hard_block_exact_720h_boundary(self):
        """At exactly 720h the hard block triggers (boundary test)."""
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock()
        tester._fetch_campaign_data = AsyncMock(return_value=[])
        tester._get_google_data_freshness = MagicMock(return_value=_blocked_freshness(720))

        result = await tester.generate_campaign_insight("Any insights?")

        tester.claude_service.generate_insight.assert_not_called()
        assert result["data_summary"]["data_blocked"] is True

    @pytest.mark.asyncio
    async def test_data_freshness_in_summary_when_fresh(self):
        """data_freshness is always in data_summary — fresh path."""
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="ok")
        tester._fetch_campaign_data = AsyncMock(return_value=_SAMPLE_CAMPAIGNS)
        freshness = _fresh_freshness()
        tester._get_google_data_freshness = MagicMock(return_value=freshness)

        result = await tester.generate_campaign_insight("Any insights?")

        assert "data_freshness" in result["data_summary"]
        assert result["data_summary"]["data_freshness"]["freshness_status"] == "fresh"

    @pytest.mark.asyncio
    async def test_data_freshness_in_summary_when_blocked(self):
        """data_freshness is present in data_summary even on hard block."""
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock()
        tester._fetch_campaign_data = AsyncMock(return_value=[])
        freshness = _blocked_freshness(800)
        tester._get_google_data_freshness = MagicMock(return_value=freshness)

        result = await tester.generate_campaign_insight("Any insights?")

        assert result["data_summary"]["data_freshness"] == freshness

    @pytest.mark.asyncio
    async def test_freshness_checked_with_correct_campaign_ids(self):
        """_get_google_data_freshness is called with the same campaign_ids passed in."""
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="ok")
        tester._fetch_campaign_data = AsyncMock(return_value=_SAMPLE_CAMPAIGNS)
        tester._get_google_data_freshness = MagicMock(return_value=_fresh_freshness())

        await tester.generate_campaign_insight("Insights?", campaign_ids=[10, 20])

        tester._get_google_data_freshness.assert_called_once_with(campaign_ids=[10, 20])


# ===========================================================================
# FIX 1B — generate_keyword_insight freshness gate
# ===========================================================================

class TestKeywordInsightFreshness:
    """
    Verify that generate_keyword_insight() checks freshness BEFORE Claude
    and handles the same three paths as campaign insight.
    """

    @pytest.mark.asyncio
    async def test_fresh_data_calls_claude_no_warning(self):
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="Keyword insight")
        tester._fetch_keyword_data = AsyncMock(return_value=_SAMPLE_KEYWORDS)
        tester._get_google_data_freshness = MagicMock(return_value=_fresh_freshness())

        result = await tester.generate_keyword_insight("Which keywords work?")

        tester.claude_service.generate_insight.assert_called_once()
        system_prompt = tester.claude_service.generate_insight.call_args.kwargs.get(
            "system_prompt", ""
        )
        assert "DATA FRESHNESS WARNING" not in system_prompt
        assert result.get("data_summary", {}).get("data_blocked") is not True

    @pytest.mark.asyncio
    async def test_stale_data_warning_injected_claude_called(self):
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="Keyword insight")
        tester._fetch_keyword_data = AsyncMock(return_value=_SAMPLE_KEYWORDS)
        tester._get_google_data_freshness = MagicMock(return_value=_stale_freshness(72))

        result = await tester.generate_keyword_insight("Which keywords work?")

        tester.claude_service.generate_insight.assert_called_once()
        system_prompt = tester.claude_service.generate_insight.call_args.kwargs.get(
            "system_prompt", ""
        )
        assert "DATA FRESHNESS WARNING" in system_prompt
        assert result.get("data_summary", {}).get("data_blocked") is not True

    @pytest.mark.asyncio
    async def test_very_stale_hard_block_no_claude(self):
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock()
        tester._fetch_keyword_data = AsyncMock(return_value=_SAMPLE_KEYWORDS)
        tester._get_google_data_freshness = MagicMock(return_value=_blocked_freshness(750))

        result = await tester.generate_keyword_insight("Which keywords work?")

        tester.claude_service.generate_insight.assert_not_called()
        assert result["data_summary"]["data_blocked"] is True
        assert "Data Too Stale" in result["response"]

    @pytest.mark.asyncio
    async def test_freshness_scoped_to_campaign_id_when_provided(self):
        """
        When campaign_id is passed, freshness is scoped to [campaign_id]
        so we don't accidentally pull another campaign's fresh data.
        """
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="ok")
        tester._fetch_keyword_data = AsyncMock(return_value=_SAMPLE_KEYWORDS)
        tester._get_google_data_freshness = MagicMock(return_value=_fresh_freshness())

        await tester.generate_keyword_insight("Which keywords?", campaign_id=42)

        tester._get_google_data_freshness.assert_called_once_with(campaign_ids=[42])

    @pytest.mark.asyncio
    async def test_freshness_unscoped_when_no_campaign_id(self):
        """When campaign_id is None, freshness checks all campaigns (campaign_ids=None)."""
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="ok")
        tester._fetch_keyword_data = AsyncMock(return_value=_SAMPLE_KEYWORDS)
        tester._get_google_data_freshness = MagicMock(return_value=_fresh_freshness())

        await tester.generate_keyword_insight("Which keywords?", campaign_id=None)

        tester._get_google_data_freshness.assert_called_once_with(campaign_ids=None)

    @pytest.mark.asyncio
    async def test_data_freshness_in_summary(self):
        """data_freshness is present in data_summary on the happy path."""
        tester = _InsightTester()
        tester.claude_service.generate_insight = AsyncMock(return_value="ok")
        tester._fetch_keyword_data = AsyncMock(return_value=_SAMPLE_KEYWORDS)
        freshness = _fresh_freshness()
        tester._get_google_data_freshness = MagicMock(return_value=freshness)

        result = await tester.generate_keyword_insight("Which keywords?")

        assert "data_freshness" in result["data_summary"]
        assert result["data_summary"]["data_freshness"] == freshness


# ===========================================================================
# FIX 2 — sync_google_ads_data Celery task registration and behavior
# ===========================================================================

class TestSyncGoogleAdsDataTask:
    """
    Tests for the new sync_google_ads_data Celery task.
    The GA client, DB session, and sync sub-functions are mocked so we
    test task-level orchestration logic only.
    """

    def _make_account(
        self,
        customer_id: str = "1234567890",
        org_id: str = "org-uuid-1",
        consecutive_failures: int = 0,
    ) -> MagicMock:
        account = MagicMock()
        account.customer_id = customer_id
        account.organization_id = org_id
        account.refresh_token = None
        account.consecutive_failures = consecutive_failures
        account.last_sync_at = None
        account.last_sync_status = None
        account.last_sync_error = None
        return account

    def _make_db_mock(self, accounts: list) -> MagicMock:
        """
        Mock that handles:
          db.query(OrganizationGoogleAdsAccount).filter(...).all() → accounts
        """
        db = MagicMock()
        filter_mock = db.query.return_value.filter.return_value
        filter_mock.filter.return_value = filter_mock
        filter_mock.all.return_value = accounts
        return db

    def test_task_registered_in_celery_beat(self):
        """sync_google_ads_data must be in the beat schedule or it never runs."""
        from app.workers.celery_app import celery_app

        beat_schedule = celery_app.conf.beat_schedule
        assert "google-ads-sync-daily" in beat_schedule, (
            "'google-ads-sync-daily' not found in celery beat_schedule. "
            "The task will never run automatically."
        )
        config = beat_schedule["google-ads-sync-daily"]
        assert config["task"] == "app.workers.google_ads_sync_tasks.sync_google_ads_data"
        assert config["kwargs"]["days_back"] == 30

    def test_task_in_celery_include_list(self):
        """The module must be in celery app include so the task is discovered."""
        from app.workers.celery_app import celery_app

        assert "app.workers.google_ads_sync_tasks" in celery_app.conf.include

    @patch("app.workers.google_ads_sync_tasks._DEVELOPER_TOKEN", None)
    @patch("app.workers.google_ads_sync_tasks._write_heartbeat")
    def test_missing_credentials_returns_misconfigured(self, mock_heartbeat):
        """When MCC developer token is missing, task exits with status='misconfigured'."""
        from app.workers.google_ads_sync_tasks import sync_google_ads_data

        result = sync_google_ads_data(days_back=30)

        assert result["status"] == "misconfigured"
        assert result["accounts_synced"] == 0
        mock_heartbeat.assert_called_with("misconfigured")

    @patch("app.workers.google_ads_sync_tasks._DEVELOPER_TOKEN", "dev-token")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_ID", "client-id")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_SECRET", "client-secret")
    @patch("app.workers.google_ads_sync_tasks._REFRESH_TOKEN", "refresh-token")
    @patch("app.workers.google_ads_sync_tasks.SessionLocal")
    @patch("app.workers.google_ads_sync_tasks._write_heartbeat")
    def test_no_active_accounts_returns_no_accounts(
        self, mock_heartbeat, mock_session_local
    ):
        """When no active + sync-enabled accounts exist, returns status='no_accounts'."""
        from app.workers.google_ads_sync_tasks import sync_google_ads_data

        mock_db = self._make_db_mock([])
        mock_session_local.return_value = mock_db

        result = sync_google_ads_data(days_back=30)

        assert result["status"] == "no_accounts"
        assert result["accounts_synced"] == 0
        mock_heartbeat.assert_called_with("no_accounts")

    @patch("app.workers.google_ads_sync_tasks._DEVELOPER_TOKEN", "dev-token")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_ID", "client-id")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_SECRET", "client-secret")
    @patch("app.workers.google_ads_sync_tasks._REFRESH_TOKEN", "refresh-token")
    @patch("app.workers.google_ads_sync_tasks._build_ads_client")
    @patch("app.workers.google_ads_sync_tasks._sync_campaign_performance")
    @patch("app.workers.google_ads_sync_tasks._sync_keyword_performance")
    @patch("app.workers.google_ads_sync_tasks.SessionLocal")
    @patch("app.workers.google_ads_sync_tasks._write_heartbeat")
    def test_successful_sync_updates_account_and_heartbeat(
        self,
        mock_heartbeat,
        mock_session_local,
        mock_kw_sync,
        mock_camp_sync,
        mock_build_client,
    ):
        """
        Successful sync:
        - account.last_sync_status = 'success'
        - account.consecutive_failures = 0
        - heartbeat written with correct counts
        - returns status='success'
        """
        from app.workers.google_ads_sync_tasks import sync_google_ads_data

        account = self._make_account()
        mock_db = self._make_db_mock([account])
        mock_session_local.return_value = mock_db
        mock_build_client.return_value = MagicMock()
        mock_camp_sync.return_value = 10
        mock_kw_sync.return_value = 5

        result = sync_google_ads_data(days_back=30)

        assert result["status"] == "success"
        assert result["accounts_synced"] == 1
        assert result["total_rows_written"] == 15  # 10 campaign + 5 keyword
        assert account.last_sync_status == "success"
        assert account.consecutive_failures == 0
        mock_heartbeat.assert_called_with("success", accounts_synced=1, rows_written=15)

    @patch("app.workers.google_ads_sync_tasks._DEVELOPER_TOKEN", "dev-token")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_ID", "client-id")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_SECRET", "client-secret")
    @patch("app.workers.google_ads_sync_tasks._REFRESH_TOKEN", "refresh-token")
    @patch("app.workers.google_ads_sync_tasks._build_ads_client")
    @patch("app.workers.google_ads_sync_tasks._sync_campaign_performance")
    @patch("app.workers.google_ads_sync_tasks._sync_keyword_performance")
    @patch("app.workers.google_ads_sync_tasks.SessionLocal")
    @patch("app.workers.google_ads_sync_tasks._write_heartbeat")
    def test_per_account_error_isolation(
        self,
        mock_heartbeat,
        mock_session_local,
        mock_kw_sync,
        mock_camp_sync,
        mock_build_client,
    ):
        """
        When one account fails, the task continues to the next.
        Result: status='partial', accounts_synced=1, errors has the failed account.
        """
        from app.workers.google_ads_sync_tasks import sync_google_ads_data

        account_fail = self._make_account(customer_id="222")
        account_ok = self._make_account(customer_id="111")
        mock_db = self._make_db_mock([account_fail, account_ok])
        mock_session_local.return_value = mock_db
        mock_build_client.return_value = MagicMock()

        # First account (account_fail) raises; second (account_ok) succeeds
        mock_camp_sync.side_effect = [Exception("API rate limit"), 5]
        mock_kw_sync.return_value = 3

        result = sync_google_ads_data(days_back=30)

        assert result["status"] == "partial"
        assert result["accounts_synced"] == 1
        assert len(result["errors"]) == 1
        assert result["errors"][0]["customer_id"] == "222"
        assert account_fail.last_sync_status == "error"
        assert account_ok.last_sync_status == "success"

    @patch("app.workers.google_ads_sync_tasks._DEVELOPER_TOKEN", "dev-token")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_ID", "client-id")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_SECRET", "client-secret")
    @patch("app.workers.google_ads_sync_tasks._REFRESH_TOKEN", "refresh-token")
    @patch("app.workers.google_ads_sync_tasks._build_ads_client")
    @patch("app.workers.google_ads_sync_tasks._sync_campaign_performance")
    @patch("app.workers.google_ads_sync_tasks._sync_keyword_performance")
    @patch("app.workers.google_ads_sync_tasks.SessionLocal")
    @patch("app.workers.google_ads_sync_tasks._write_heartbeat")
    def test_failure_increments_consecutive_failures(
        self,
        mock_heartbeat,
        mock_session_local,
        mock_kw_sync,
        mock_camp_sync,
        mock_build_client,
    ):
        """
        consecutive_failures is incremented by 1 on each failure so alerting
        can fire after N consecutive misses.
        """
        from app.workers.google_ads_sync_tasks import sync_google_ads_data

        account = self._make_account(consecutive_failures=2)
        mock_db = self._make_db_mock([account])
        mock_session_local.return_value = mock_db
        mock_build_client.return_value = MagicMock()
        mock_camp_sync.side_effect = Exception("API error")

        sync_google_ads_data(days_back=30)

        assert account.consecutive_failures == 3  # 2 prior + 1 new

    @patch("app.workers.google_ads_sync_tasks._DEVELOPER_TOKEN", "dev-token")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_ID", "client-id")
    @patch("app.workers.google_ads_sync_tasks._CLIENT_SECRET", "client-secret")
    @patch("app.workers.google_ads_sync_tasks._REFRESH_TOKEN", "refresh-token")
    @patch("app.workers.google_ads_sync_tasks._build_ads_client")
    @patch("app.workers.google_ads_sync_tasks._sync_campaign_performance")
    @patch("app.workers.google_ads_sync_tasks._sync_keyword_performance")
    @patch("app.workers.google_ads_sync_tasks.SessionLocal")
    @patch("app.workers.google_ads_sync_tasks._write_heartbeat")
    def test_all_accounts_fail_returns_error_status(
        self,
        mock_heartbeat,
        mock_session_local,
        mock_kw_sync,
        mock_camp_sync,
        mock_build_client,
    ):
        """When every account fails, status='error' (not 'partial')."""
        from app.workers.google_ads_sync_tasks import sync_google_ads_data

        account = self._make_account()
        mock_db = self._make_db_mock([account])
        mock_session_local.return_value = mock_db
        mock_build_client.return_value = MagicMock()
        mock_camp_sync.side_effect = Exception("All broken")

        result = sync_google_ads_data(days_back=30)

        assert result["status"] == "error"
        assert result["accounts_synced"] == 0
        assert len(result["errors"]) == 1


# ===========================================================================
# FIX 2B — _sync_campaign_performance: ROAS computation and upsert logic
# ===========================================================================

class TestSyncCampaignPerformanceRoas:
    """
    ROAS is NOT a native GAQL field. The sync worker must compute it as:
      ROAS = conversions_value / (cost_micros / 1_000_000)
    and set ROAS=None when cost_micros is zero (no-spend guard).
    """

    def _make_gaql_row(
        self,
        campaign_id: int = 1,
        cost_micros: int = 5_000_000_000,   # $5,000
        conversions_value: float = 25_000.0, # → ROAS 5.0
        conversions: float = 20.0,
        clicks: int = 500,
        impressions: int = 10_000,
        seg_date: str = "2026-02-01",
    ) -> MagicMock:
        row = MagicMock()
        row.campaign.id = campaign_id
        row.campaign.name = "Forward Recovery"
        row.campaign.status = "ENABLED"
        row.campaign.advertising_channel_type = "SEARCH"
        row.campaign.optimization_score = 0.85
        row.campaign.bidding_strategy_type = "TARGET_CPA"
        row.campaign_budget.amount_micros = 10_000_000_000
        row.campaign_budget.name = "Budget"
        row.campaign_budget.type = "STANDARD"
        row.metrics.cost_micros = cost_micros
        row.metrics.conversions_value = conversions_value
        row.metrics.conversions = conversions
        row.metrics.clicks = clicks
        row.metrics.impressions = impressions
        row.metrics.interactions = clicks
        row.metrics.interaction_rate = 0.05
        row.metrics.average_cpm = 5.0
        row.metrics.average_cpc = 10.0
        row.metrics.average_cost = 10.0
        row.metrics.average_cpv = None
        row.metrics.conversions_from_interactions_rate = 0.04
        row.metrics.cost_per_conversion = 250.0
        row.metrics.value_per_conversion = 1_250.0
        row.metrics.engagement_rate = None
        row.metrics.engagements = 0
        row.metrics.search_impression_share = 0.7
        row.metrics.search_top_impression_share = 0.5
        row.metrics.search_absolute_top_impression_share = 0.3
        row.metrics.top_impression_percentage = 0.5
        row.metrics.absolute_top_impression_percentage = 0.3
        row.metrics.click_through_rate = 0.05
        row.segments.date = seg_date
        return row

    def _make_ga_client(self, rows: list) -> MagicMock:
        """Build a mock GA client whose search_stream yields a single batch."""
        batch = MagicMock()
        batch.results = rows
        service = MagicMock()
        service.search_stream.return_value = iter([batch])
        client = MagicMock()
        client.get_service.return_value = service
        return client

    def _make_db_no_existing(self) -> MagicMock:
        """DB mock that returns None for .first() — simulating an insert."""
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        return db

    def _make_db_with_existing(self, existing: MagicMock) -> MagicMock:
        """DB mock that returns an existing row for .first() — simulating an update."""
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = existing
        return db

    def test_roas_computed_correctly(self):
        """$25,000 value / $5,000 spend = ROAS 5.0"""
        from app.workers.google_ads_sync_tasks import _sync_campaign_performance

        row = self._make_gaql_row(cost_micros=5_000_000_000, conversions_value=25_000.0)
        ga_client = self._make_ga_client([row])
        db = self._make_db_no_existing()

        _sync_campaign_performance(db, ga_client, "123", "org-1", "2026-02-01", "2026-02-27")

        added = db.add.call_args[0][0]
        assert added.roas == pytest.approx(5.0, rel=1e-4)

    def test_roas_none_when_zero_spend(self):
        """ROAS must be None when cost_micros=0 to avoid division by zero."""
        from app.workers.google_ads_sync_tasks import _sync_campaign_performance

        row = self._make_gaql_row(cost_micros=0, conversions_value=1_000.0)
        ga_client = self._make_ga_client([row])
        db = self._make_db_no_existing()

        _sync_campaign_performance(db, ga_client, "123", "org-1", "2026-02-01", "2026-02-27")

        added = db.add.call_args[0][0]
        assert added.roas is None

    def test_upsert_inserts_new_row(self):
        """
        When .first() returns None (no existing row), db.add() is called once
        and rows_written == 1.
        """
        from app.workers.google_ads_sync_tasks import _sync_campaign_performance

        row = self._make_gaql_row()
        ga_client = self._make_ga_client([row])
        db = self._make_db_no_existing()

        rows_written = _sync_campaign_performance(
            db, ga_client, "123", "org-1", "2026-02-01", "2026-02-27"
        )

        assert rows_written == 1
        db.add.assert_called_once()
        db.commit.assert_called_once()

    def test_upsert_updates_existing_row_no_insert(self):
        """
        When .first() returns an existing row, setattr is used to update it
        in-place — db.add() must NOT be called.
        """
        from app.workers.google_ads_sync_tasks import _sync_campaign_performance

        row = self._make_gaql_row(cost_micros=5_000_000_000, conversions_value=25_000.0)
        ga_client = self._make_ga_client([row])
        existing = MagicMock()
        db = self._make_db_with_existing(existing)

        rows_written = _sync_campaign_performance(
            db, ga_client, "123", "org-1", "2026-02-01", "2026-02-27"
        )

        assert rows_written == 1
        db.add.assert_not_called()
        db.commit.assert_called_once()
        # ROAS must be set on the existing row via setattr
        assert existing.roas == pytest.approx(5.0, rel=1e-4)

    def test_db_rollback_on_stream_error(self):
        """
        If the GAQL stream raises an exception, db.rollback() must be called
        and the exception re-raised so the caller (sync_google_ads_data) can
        mark the account as failed.
        """
        from app.workers.google_ads_sync_tasks import _sync_campaign_performance

        service = MagicMock()
        service.search_stream.side_effect = Exception("GAQL stream error")
        ga_client = MagicMock()
        ga_client.get_service.return_value = service
        db = MagicMock()

        with pytest.raises(Exception, match="GAQL stream error"):
            _sync_campaign_performance(
                db, ga_client, "123", "org-1", "2026-02-01", "2026-02-27"
            )

        db.rollback.assert_called_once()
        db.commit.assert_not_called()

    def test_rows_written_count_matches_gaql_results(self):
        """rows_written is incremented for each row yielded by the GAQL stream."""
        from app.workers.google_ads_sync_tasks import _sync_campaign_performance

        rows = [
            self._make_gaql_row(campaign_id=1, seg_date="2026-02-01"),
            self._make_gaql_row(campaign_id=2, seg_date="2026-02-01"),
            self._make_gaql_row(campaign_id=3, seg_date="2026-02-01"),
        ]
        ga_client = self._make_ga_client(rows)
        db = self._make_db_no_existing()

        rows_written = _sync_campaign_performance(
            db, ga_client, "123", "org-1", "2026-02-01", "2026-02-27"
        )

        assert rows_written == 3
        assert db.add.call_count == 3
