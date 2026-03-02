"""
Test Suite: EnhancedDataFetcher — Source Isolation Fix (task 86e03kmbz)

Validates that:
  1. _determine_tables_needed() never returns google_ads_data for
     performance/cost/roas/ctr/clicks/impressions metrics.
  2. google_ads_data IS returned only for 'ad_groups' (drill-down use case).
  3. fetch_comprehensive_data() does NOT call fetch_google_ads_data when
     campaign_performance returns data (no dual-fetch, no conflicting costs).
  4. The fallback still fires correctly when campaign_performance is empty.
  5. _calculate_comprehensive_summary() uses campaign_performance cost
     (cost_micros-exact) and not google_ads_data cost (avg_cpc×clicks-approx).
"""

import pytest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from app.llm.data_fetcher import EnhancedDataFetcher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fetcher() -> EnhancedDataFetcher:
    """Return an EnhancedDataFetcher with a mocked DB session."""
    return EnhancedDataFetcher(db=MagicMock())


_CAMPAIGN_PERF_ROW = {
    "campaign_id": 1,
    "campaign_name": "Forward Recovery | Search",
    "campaign_status": "ENABLED",
    "impressions": 10_000,
    "clicks": 500,
    "cost": 2_500.00,          # exact — from cost_micros / 1_000_000
    "conversions": 25.0,
    "conversion_value": 5_000.0,
    "ctr": 5.0,
    "cpa": 100.0,
    "search_impression_share": 0.62,
    "optimization_score": 0.85,
}

_GOOGLE_ADS_ROW = {
    "campaign_id": 1,
    "campaign_name": "Forward Recovery | Search",
    "impressions": 10_000,
    "clicks": 500,
    "cost": 2_300.00,          # approximate — avg_cpc × clicks (intentionally differs)
    "conversions": 25.0,
    "conversion_value": 5_000.0,
    "ctr": 5.0,
}

_AD_GROUP_ROW = {
    "ad_group_id": 99,
    "ad_group_name": "Search | Rehab Services",
    "campaign_id": 1,
    "campaign_name": "Forward Recovery | Search",
    "impressions": 5_000,
    "clicks": 250,
    "cost": 1_250.00,
    "conversions": 12.0,
    "conversion_value": 2_400.0,
    "ctr": 5.0,
    "cpa": 104.17,
    "roas": 1.92,
}

START = date(2025, 10, 1)
END   = date(2025, 10, 31)


# ===========================================================================
# Section 1 — _determine_tables_needed()
# ===========================================================================

class TestDetermineTablesNeeded:
    """Unit tests for _determine_tables_needed — no DB calls involved."""

    def setup_method(self):
        self.fetcher = _make_fetcher()

    # --- google_ads_data must NOT appear for spend/performance metrics ------

    @pytest.mark.parametrize("metrics", [
        ["performance"],
        ["cost"],
        ["roas"],
        ["ctr"],
        ["impressions"],
        ["clicks"],
        ["performance", "cost"],
        ["roas", "ctr", "impressions"],
    ])
    def test_google_ads_data_excluded_from_spend_metrics(self, metrics):
        tables = self.fetcher._determine_tables_needed(metrics)
        assert "google_ads_data" not in tables, (
            f"google_ads_data must not be fetched for metrics={metrics}; "
            f"got tables={tables}"
        )

    @pytest.mark.parametrize("metrics", [
        ["performance"],
        ["cost"],
        ["roas"],
        ["clicks"],
    ])
    def test_campaign_performance_always_present_for_spend_metrics(self, metrics):
        tables = self.fetcher._determine_tables_needed(metrics)
        assert "campaign_performance" in tables, (
            f"campaign_performance must be in tables for metrics={metrics}; "
            f"got tables={tables}"
        )

    # --- default (no metrics_focus) -----------------------------------------

    def test_default_excludes_google_ads_data(self):
        tables = self.fetcher._determine_tables_needed(None)
        assert "google_ads_data" not in tables, (
            f"google_ads_data must not be in default tables; got {tables}"
        )

    def test_default_includes_core_tables(self):
        tables = self.fetcher._determine_tables_needed(None)
        for expected in ("campaign_performance", "keyword_performance", "call_data", "crm_data"):
            assert expected in tables, (
                f"Expected '{expected}' in default tables; got {tables}"
            )

    # --- google_ads_data ONLY for ad_groups ---------------------------------

    def test_google_ads_data_included_for_ad_groups(self):
        tables = self.fetcher._determine_tables_needed(["ad_groups"])
        assert "google_ads_data" in tables, (
            f"google_ads_data must be fetched for ad_groups drill-down; got {tables}"
        )
        assert "ad_group_performance" in tables

    def test_google_ads_data_not_included_when_ad_groups_absent(self):
        # Even a mixed query without 'ad_groups' should not pull google_ads_data
        tables = self.fetcher._determine_tables_needed(["performance", "keywords", "calls"])
        assert "google_ads_data" not in tables, (
            f"google_ads_data should not appear without 'ad_groups'; got {tables}"
        )

    def test_mixed_query_with_ad_groups_includes_google_ads_data(self):
        # When 'ad_groups' is in the mix, google_ads_data is legitimately needed
        tables = self.fetcher._determine_tables_needed(["performance", "ad_groups"])
        assert "google_ads_data" in tables
        assert "campaign_performance" in tables  # for exact summary costs

    # --- narrow intents skip base tables ------------------------------------

    def test_narrow_search_terms_skips_campaign_performance(self):
        tables = self.fetcher._determine_tables_needed(["search_terms"])
        assert "campaign_performance" not in tables
        assert "google_ads_data" not in tables

    def test_narrow_insurance_skips_both_campaign_sources(self):
        tables = self.fetcher._determine_tables_needed(["insurance"])
        assert "campaign_performance" not in tables
        assert "google_ads_data" not in tables


# ===========================================================================
# Section 2 — fetch_comprehensive_data() dual-fetch prevention
# ===========================================================================

class TestFetchComprehensiveDataNoDualFetch:
    """
    Verifies fetch_comprehensive_data() never calls fetch_google_ads_data
    when campaign_performance returns data (the core bug fix).
    """

    def setup_method(self):
        self.fetcher = _make_fetcher()

    @pytest.mark.asyncio
    async def test_no_google_ads_fetch_when_campaign_performance_has_data(self):
        """
        Core regression test for task 86e03kmbz.
        When campaign_performance returns data, fetch_google_ads_data must
        NOT be called — eliminating the conflicting cost figures.
        """
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[_CAMPAIGN_PERF_ROW])),
            patch.object(self.fetcher, "fetch_google_ads_data",
                         new=AsyncMock(return_value=[_GOOGLE_ADS_ROW])) as mock_gads,
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch.object(self.fetcher, "fetch_crm_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            result = await self.fetcher.fetch_comprehensive_data(
                start_date=START,
                end_date=END,
                metrics_focus=["performance"],
            )

        mock_gads.assert_not_called()
        assert "campaign_performance" in result
        assert result["campaign_performance"] == [_CAMPAIGN_PERF_ROW]
        # google_ads_data must not be present — no contradictory cost figures
        assert "google_ads_data" not in result

    @pytest.mark.asyncio
    async def test_no_google_ads_fetch_for_cost_query(self):
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[_CAMPAIGN_PERF_ROW])),
            patch.object(self.fetcher, "fetch_google_ads_data",
                         new=AsyncMock(return_value=[_GOOGLE_ADS_ROW])) as mock_gads,
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            await self.fetcher.fetch_comprehensive_data(
                start_date=START, end_date=END, metrics_focus=["cost"]
            )

        mock_gads.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_google_ads_fetch_for_roas_query(self):
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[_CAMPAIGN_PERF_ROW])),
            patch.object(self.fetcher, "fetch_google_ads_data",
                         new=AsyncMock(return_value=[_GOOGLE_ADS_ROW])) as mock_gads,
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            await self.fetcher.fetch_comprehensive_data(
                start_date=START, end_date=END, metrics_focus=["roas"]
            )

        mock_gads.assert_not_called()

    @pytest.mark.asyncio
    async def test_google_ads_fetch_used_for_ad_groups(self):
        """Ad-groups is the one legitimate use of google_ads_data."""
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[_CAMPAIGN_PERF_ROW])),
            patch.object(self.fetcher, "fetch_google_ads_data",
                         new=AsyncMock(return_value=[_AD_GROUP_ROW])) as mock_gads,
            patch.object(self.fetcher, "fetch_ad_group_performance",
                         new=AsyncMock(return_value=[])),
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            result = await self.fetcher.fetch_comprehensive_data(
                start_date=START, end_date=END, metrics_focus=["ad_groups"]
            )

        mock_gads.assert_called_once()
        assert "google_ads_data" in result
        assert result["google_ads_data"] == [_AD_GROUP_ROW]


# ===========================================================================
# Section 3 — Fallback still fires when campaign_performance is empty
# ===========================================================================

class TestFetchComprehensiveDataFallback:
    """
    Verifies the existing fallback path still works correctly:
    when campaign_performance returns empty for a specific campaign_id filter,
    google_ads_data is fetched as a fallback (not as a dual-source).
    """

    def setup_method(self):
        self.fetcher = _make_fetcher()

    @pytest.mark.asyncio
    async def test_fallback_fires_when_campaign_performance_empty(self):
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[])),        # empty — triggers fallback
            patch.object(self.fetcher, "fetch_google_ads_data",
                         new=AsyncMock(return_value=[_GOOGLE_ADS_ROW])) as mock_gads,
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch.object(self.fetcher, "fetch_crm_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            result = await self.fetcher.fetch_comprehensive_data(
                campaign_ids=[999],   # specific filter — triggers fallback guard
                start_date=START,
                end_date=END,
                metrics_focus=["performance"],
            )

        # Fallback must have been called exactly once
        mock_gads.assert_called_once()
        assert "google_ads_data" in result
        assert result["google_ads_data"] == [_GOOGLE_ADS_ROW]

    @pytest.mark.asyncio
    async def test_fallback_not_triggered_without_campaign_ids_filter(self):
        """
        Fallback guard requires campaign_ids to be set.
        Without it, empty campaign_performance is valid (no campaigns matched).
        """
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[])),
            patch.object(self.fetcher, "fetch_google_ads_data",
                         new=AsyncMock(return_value=[_GOOGLE_ADS_ROW])) as mock_gads,
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch.object(self.fetcher, "fetch_crm_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            await self.fetcher.fetch_comprehensive_data(
                campaign_ids=None,    # no filter — fallback guard skipped
                start_date=START,
                end_date=END,
                metrics_focus=["performance"],
            )

        mock_gads.assert_not_called()


# ===========================================================================
# Section 4 — _calculate_comprehensive_summary() cost source correctness
# ===========================================================================

class TestCalculateComprehensiveSummaryCostSource:
    """
    Verifies the summary always takes cost from campaign_performance (exact)
    and never silently uses google_ads_data (approximate) when both are present.
    """

    def setup_method(self):
        self.fetcher = _make_fetcher()

    def test_summary_uses_campaign_performance_cost_when_both_present(self):
        """
        The core inconsistency: if both keys exist, summary must use
        campaign_performance (cost_micros-exact = $2,500) not
        google_ads_data (avg_cpc×clicks-approx = $2,300).
        """
        data = {
            "campaign_performance": [_CAMPAIGN_PERF_ROW],   # cost = 2500.00 (exact)
            "google_ads_data":      [_GOOGLE_ADS_ROW],       # cost = 2300.00 (approx)
        }
        summary = self.fetcher._calculate_comprehensive_summary(data)

        assert summary["total_cost"] == 2_500.00, (
            f"Summary must use campaign_performance cost ($2,500), "
            f"got ${summary['total_cost']}"
        )

    def test_summary_falls_back_to_google_ads_data_when_campaign_perf_empty(self):
        """Fallback path: empty campaign_performance → use google_ads_data."""
        data = {
            "campaign_performance": [],
            "google_ads_data":      [_GOOGLE_ADS_ROW],   # cost = 2300.00
        }
        summary = self.fetcher._calculate_comprehensive_summary(data)

        assert summary["total_cost"] == 2_300.00, (
            f"Fallback must use google_ads_data cost ($2,300), "
            f"got ${summary['total_cost']}"
        )

    def test_summary_correct_with_only_campaign_performance(self):
        """Normal post-fix path: only campaign_performance, no google_ads_data."""
        data = {"campaign_performance": [_CAMPAIGN_PERF_ROW]}
        summary = self.fetcher._calculate_comprehensive_summary(data)

        assert summary["total_cost"] == 2_500.00
        assert summary["total_impressions"] == 10_000
        assert summary["total_clicks"] == 500
        assert summary["total_conversions"] == 25.0
        assert summary["overall_ctr"] == 5.0
        assert summary["overall_roas"] == 2.0    # 5000 / 2500
        assert summary["overall_cpa"] == 100.0   # 2500 / 25

    def test_summary_no_data_returns_empty_dict(self):
        summary = self.fetcher._calculate_comprehensive_summary({})
        assert summary == {}

    def test_summary_with_multiple_campaigns_aggregates_correctly(self):
        campaigns = [
            {**_CAMPAIGN_PERF_ROW, "campaign_id": 1, "cost": 1_000.0,
             "impressions": 5_000, "clicks": 200, "conversions": 10.0,
             "conversion_value": 2_000.0},
            {**_CAMPAIGN_PERF_ROW, "campaign_id": 2, "cost": 1_500.0,
             "impressions": 5_000, "clicks": 300, "conversions": 15.0,
             "conversion_value": 3_000.0},
        ]
        summary = self.fetcher._calculate_comprehensive_summary(
            {"campaign_performance": campaigns}
        )

        assert summary["total_cost"] == 2_500.0
        assert summary["total_impressions"] == 10_000
        assert summary["total_clicks"] == 500
        assert summary["total_conversions"] == 25.0
        assert summary["total_conversion_value"] == 5_000.0
        assert summary["overall_ctr"] == 5.0
        assert summary["overall_roas"] == 2.0
        assert summary["overall_cpa"] == 100.0
