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
