"""
Test Suite: AdGroupPerformanceFetcher — New Fields + Migration from google_ads_data

Validates:
  1. fetch_campaign_performance() returns all 7 newly added fields:
       search_top_impression_share, search_absolute_top_impression_share,
       top_impression_percentage, absolute_top_impression_percentage,
       interactions, value_per_conversion, optimization_score
  2. fetch_ad_group_performance() returns all 11 newly added fields:
       ad_group_type, effective_target_roas, optimized_targeting_enabled,
       all_conversions, all_conversions_value, value_per_conversion,
       search_impression_share, search_top_impression_share,
       search_absolute_top_impression_share, search_rank_lost_impression_share,
       ad_network_type
  3. _determine_tables_needed(['ad_groups']) → ad_group_performance only
     (google_ads_data must never appear).
  4. Fallback stores result under 'ad_group_performance' key and flows into summary.
"""

import pytest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from app.llm.data_fetcher import EnhancedDataFetcher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fetcher() -> EnhancedDataFetcher:
    return EnhancedDataFetcher(db=MagicMock())


def _make_mock_campaign_query_row() -> MagicMock:
    """Mock named-tuple row returned by the aggregated CampaignPerformance query."""
    row = MagicMock()
    # Identity
    row.customer_id = 3362544966
    row.campaign_id = 22396777377
    row.campaign_name = "WH | Competitor"
    row.campaign_status = "ENABLED"
    row.campaign_type = "SEARCH"
    row.budget_amount = 1_000_000_000    # $1,000 in micros (label alias in query)
    row.budget_type = "DAILY"
    row.bid_strategy_type = "TARGET_CPA"
    # Aggregated metrics
    row.total_impressions = 50_000
    row.total_clicks = 2_500
    row.total_cost_micros = 20_000_000_000  # $20,000
    row.total_conversions = 6.0
    row.total_conversion_value = 30_000.0
    # Existing impression share
    row.avg_search_impression_share = 0.62
    # --- New fields added in this migration ---
    row.avg_search_top_impression_share = 0.45
    row.avg_search_absolute_top_impression_share = 0.22
    row.avg_top_impression_percentage = 0.78
    row.avg_absolute_top_impression_percentage = 0.55
    row.avg_optimization_score = 0.82
    row.total_interactions = 2_500
    row.avg_value_per_conversion = 5_000.0
    return row


def _make_mock_ad_group_orm_row() -> MagicMock:
    """Mock AdGroupPerformance ORM row returned by .all()."""
    row = MagicMock()
    # Identity
    row.campaign_id = 22396777377
    row.campaign_name = "WH | Competitor"
    row.ad_group_id = 9876543210
    row.ad_group_name = "Competitor | Tarzana"
    row.ad_group_status = "ENABLED"
    # --- New fields added in this migration ---
    row.ad_group_type = "SEARCH_STANDARD"
    row.target_roas = None
    row.effective_target_roas = 3.5
    row.optimized_targeting_enabled = False
    row.all_conversions = 8.0
    row.all_conversions_value = 40_000.0
    row.value_per_conversion = 5_000.0
    row.search_impression_share = 0.45
    row.search_top_impression_share = 0.30
    row.search_absolute_top_impression_share = 0.15
    row.search_rank_lost_impression_share = 0.20
    row.ad_network_type = "SEARCH"
    # Existing fields
    row.date = date(2025, 10, 15)
    row.impressions = 5_000
    row.clicks = 250
    row.cost_micros = 5_000_000_000   # $5,000
    row.conversions = 3.0
    row.conversion_value = 15_000.0
    row.all_conversions_value = 40_000.0
    row.click_through_rate = 0.05
    row.cost_per_conversion = 1_666.67
    row.roas = 3.0
    row.device = "DESKTOP"
    row.day_of_week = "MONDAY"
    return row


def _setup_chained_db_mock(fetcher: EnhancedDataFetcher, rows: list) -> None:
    """Wire fetcher.db.query(...) chain to return `rows` from .all()."""
    chain = MagicMock()
    chain.filter.return_value = chain
    chain.group_by.return_value = chain
    chain.order_by.return_value = chain
    chain.limit.return_value = chain
    chain.all.return_value = rows
    fetcher.db.query.return_value = chain


START = date(2025, 10, 1)
END   = date(2025, 10, 31)


# ===========================================================================
# Section 1 — fetch_campaign_performance: new fields
# ===========================================================================

class TestCampaignPerformanceNewFields:
    """Verifies fetch_campaign_performance returns all 7 newly added fields."""

    def setup_method(self):
        self.fetcher = _make_fetcher()
        _setup_chained_db_mock(self.fetcher, [_make_mock_campaign_query_row()])

    @pytest.mark.asyncio
    async def test_new_impression_share_fields_present(self):
        rows = await self.fetcher.fetch_campaign_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        assert len(rows) == 1
        row = rows[0]
        assert "search_top_impression_share" in row
        assert "search_absolute_top_impression_share" in row
        assert "top_impression_percentage" in row
        assert "absolute_top_impression_percentage" in row

    @pytest.mark.asyncio
    async def test_new_engagement_fields_present(self):
        rows = await self.fetcher.fetch_campaign_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        assert "interactions" in row
        assert "value_per_conversion" in row
        assert "optimization_score" in row

    @pytest.mark.asyncio
    async def test_new_field_values_correct(self):
        rows = await self.fetcher.fetch_campaign_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        assert row["search_top_impression_share"] == 0.45
        assert row["search_absolute_top_impression_share"] == 0.22
        assert row["top_impression_percentage"] == 0.78
        assert row["absolute_top_impression_percentage"] == 0.55
        assert row["optimization_score"] == 0.82
        assert row["interactions"] == 2_500
        assert row["value_per_conversion"] == 5_000.0

    @pytest.mark.asyncio
    async def test_existing_fields_still_present(self):
        """Sanity check: existing fields weren't broken by adding new ones."""
        rows = await self.fetcher.fetch_campaign_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        for field in (
            "campaign_id", "campaign_name", "impressions", "clicks",
            "cost", "conversions", "ctr", "cpa", "search_impression_share",
        ):
            assert field in row, f"Existing field '{field}' missing from result"

    @pytest.mark.asyncio
    async def test_cost_computed_from_cost_micros(self):
        """cost must be total_cost_micros / 1_000_000 (exact, not avg_cpc×clicks)."""
        rows = await self.fetcher.fetch_campaign_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        # total_cost_micros = 20_000_000_000 → $20,000.00
        assert row["cost"] == 20_000.00


# ===========================================================================
# Section 2 — fetch_ad_group_performance: new fields
# ===========================================================================

class TestAdGroupPerformanceNewFields:
    """Verifies fetch_ad_group_performance returns all 11 newly added fields."""

    def setup_method(self):
        self.fetcher = _make_fetcher()
        _setup_chained_db_mock(self.fetcher, [_make_mock_ad_group_orm_row()])

    @pytest.mark.asyncio
    async def test_new_targeting_fields_present(self):
        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        assert len(rows) == 1
        row = rows[0]
        assert "ad_group_type" in row
        assert "effective_target_roas" in row
        assert "optimized_targeting_enabled" in row

    @pytest.mark.asyncio
    async def test_new_conversion_fields_present(self):
        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        assert "all_conversions" in row
        assert "all_conversions_value" in row
        assert "value_per_conversion" in row

    @pytest.mark.asyncio
    async def test_new_impression_share_fields_present(self):
        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        assert "search_impression_share" in row
        assert "search_top_impression_share" in row
        assert "search_absolute_top_impression_share" in row
        assert "search_rank_lost_impression_share" in row
        assert "ad_network_type" in row

    @pytest.mark.asyncio
    async def test_new_field_values_correct(self):
        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        assert row["ad_group_type"] == "SEARCH_STANDARD"
        assert row["effective_target_roas"] == 3.5
        assert row["optimized_targeting_enabled"] is False
        assert row["all_conversions"] == 8.0
        assert row["all_conversions_value"] == 40_000.0
        assert row["value_per_conversion"] == 5_000.0
        assert row["search_impression_share"] == 0.45
        assert row["search_top_impression_share"] == 0.30
        assert row["search_absolute_top_impression_share"] == 0.15
        assert row["search_rank_lost_impression_share"] == 0.20
        assert row["ad_network_type"] == "SEARCH"

    @pytest.mark.asyncio
    async def test_existing_fields_still_present(self):
        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        for field in (
            "campaign_id", "campaign_name", "ad_group_id", "ad_group_name",
            "ad_group_status", "impressions", "clicks", "cost",
            "conversions", "ctr", "roas",
        ):
            assert field in row, f"Existing field '{field}' missing from result"

    @pytest.mark.asyncio
    async def test_cost_computed_from_cost_micros(self):
        """cost must come from cost_micros (exact), not avg_cpc×clicks."""
        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        # cost_micros = 5_000_000_000 → $5,000.00
        assert row["cost"] == 5_000.00

    @pytest.mark.asyncio
    async def test_null_optional_fields_handled_gracefully(self):
        """Fields with None values must not raise — return None or 0 as appropriate."""
        row_mock = _make_mock_ad_group_orm_row()
        row_mock.target_roas = None
        row_mock.effective_target_roas = None
        row_mock.conversions = None
        row_mock.all_conversions = None
        row_mock.value_per_conversion = None
        row_mock.cost_per_conversion = None
        _setup_chained_db_mock(self.fetcher, [row_mock])

        rows = await self.fetcher.fetch_ad_group_performance(
            campaign_ids=None, start_date=START, end_date=END
        )
        row = rows[0]
        assert row["target_roas"] is None
        assert row["effective_target_roas"] is None
        assert row["conversions"] == 0
        assert row["all_conversions"] == 0
        assert row["value_per_conversion"] == 0
        assert row["cpa"] is None


# ===========================================================================
# Section 3 — _determine_tables_needed: ad_groups → ad_group_performance only
# ===========================================================================

class TestDetermineTablesNeededAdGroups:
    """
    Verifies ad_groups metric maps to ad_group_performance only.
    google_ads_data must never appear in any table list.
    """

    def setup_method(self):
        self.fetcher = _make_fetcher()

    def test_ad_groups_returns_ad_group_performance(self):
        tables = self.fetcher._determine_tables_needed(["ad_groups"])
        assert "ad_group_performance" in tables

    def test_ad_groups_never_returns_google_ads_data(self):
        tables = self.fetcher._determine_tables_needed(["ad_groups"])
        assert "google_ads_data" not in tables

    def test_mixed_ad_groups_and_performance(self):
        tables = self.fetcher._determine_tables_needed(["performance", "ad_groups"])
        assert "ad_group_performance" in tables
        assert "campaign_performance" in tables
        assert "google_ads_data" not in tables

    def test_no_metrics_focus_excludes_google_ads_data_and_ad_group_performance(self):
        """Default fetch does not pre-load ad_group_performance (on-demand only)."""
        tables = self.fetcher._determine_tables_needed(None)
        assert "google_ads_data" not in tables
        assert "ad_group_performance" not in tables

    def test_google_ads_data_absent_for_all_known_metrics(self):
        """Exhaustive check: google_ads_data must not appear for any known metric."""
        all_metrics = [
            "performance", "cost", "budget", "roas", "clicks", "impressions",
            "impression_share", "ctr", "quality", "keywords", "search_terms",
            "negative_keywords", "keyword_recommendations", "ad_groups",
            "ad_copy", "ads", "calls", "leads", "admissions", "changes",
            "admit", "admits", "admission", "admission_rate", "cost_per_admit",
            "cpa", "funnel", "roi", "attribution", "insurance", "coverage",
            "eligibility", "deductible", "vob", "verification", "geographic",
            "conversions",
        ]
        for metric in all_metrics:
            tables = self.fetcher._determine_tables_needed([metric])
            assert "google_ads_data" not in tables, (
                f"google_ads_data must never appear; found for metric='{metric}'"
            )


# ===========================================================================
# Section 4 — Fallback: campaign_performance empty → ad_group_performance
# ===========================================================================

class TestFallbackToAdGroupPerformance:
    """Verifies fetch_comprehensive_data falls back to ad_group_performance."""

    def setup_method(self):
        self.fetcher = _make_fetcher()

    @pytest.mark.asyncio
    async def test_fallback_stores_result_under_ad_group_performance_key(self):
        ad_group_data = [{"ad_group_id": 99, "cost": 500.0, "conversions": 2.0}]
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[])),
            patch.object(self.fetcher, "fetch_ad_group_performance",
                         new=AsyncMock(return_value=ad_group_data)) as mock_ag,
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch.object(self.fetcher, "fetch_crm_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            result = await self.fetcher.fetch_comprehensive_data(
                campaign_ids=[22396777377],
                start_date=START,
                end_date=END,
                metrics_focus=["performance"],
            )

        mock_ag.assert_called_once()
        assert "ad_group_performance" in result
        assert result["ad_group_performance"] == ad_group_data
        assert "google_ads_data" not in result

    @pytest.mark.asyncio
    async def test_fallback_result_flows_into_summary(self):
        """Summary must use ad_group_performance data when campaign_performance is empty."""
        ad_group_data = [
            {
                "ad_group_id": 99,
                "cost": 800.0,
                "conversions": 4.0,
                "impressions": 10_000,
                "clicks": 400,
                "conversion_value": 3_200.0,
            }
        ]
        with (
            patch.object(self.fetcher, "fetch_campaign_performance",
                         new=AsyncMock(return_value=[])),
            patch.object(self.fetcher, "fetch_ad_group_performance",
                         new=AsyncMock(return_value=ad_group_data)),
            patch.object(self.fetcher, "fetch_call_data",
                         new=AsyncMock(return_value={})),
            patch.object(self.fetcher, "fetch_crm_data",
                         new=AsyncMock(return_value={})),
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
        ):
            result = await self.fetcher.fetch_comprehensive_data(
                campaign_ids=[22396777377],
                start_date=START,
                end_date=END,
                metrics_focus=["performance"],
            )

        summary = result.get("summary", {})
        assert summary.get("total_cost") == 800.0
        assert summary.get("total_conversions") == 4.0
        assert summary.get("total_impressions") == 10_000
        assert summary.get("total_clicks") == 400
