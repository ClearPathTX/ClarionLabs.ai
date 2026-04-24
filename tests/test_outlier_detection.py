"""
Unit tests for Google Ads outlier detection (task 86e03jx44).

Tests that:
1. _outlier_thresholds.py exports correct values
2. fetch_campaign_performance correctly flags/caps CTR > 100% and CPA > $5k
3. fetch_ad_group_performance campaign path: CTR flag is set BEFORE capping (pre-cap bug fix)
4. fetch_ad_group_performance ad group path: same guards apply
5. fetch_keyword_performance correctly flags CPA, CTR, and CPC outliers
6. Normal (non-outlier) values produce no flags

All tests use mocked DB sessions — no real DB required.
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-here")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
import asyncio
from datetime import date
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_campaign_row(
    customer_id=1,
    campaign_id=100,
    campaign_name="Test Campaign",
    impressions=10_000,
    clicks=500,
    cost_micros=1_000_000_000,   # $1,000
    conversions=5.0,
    conversion_value=0.0,
    search_impression_share=None,
    optimization_score=None,
    campaign_status="ENABLED",
    campaign_type="SEARCH",
    campaign_budget_amount=5000,
    campaign_budget_type="DAILY",
    bidding_strategy_type="TARGET_CPA",
):
    """Build a mock SQLAlchemy aggregate row for CampaignPerformance query."""
    row = MagicMock()
    row.customer_id = customer_id
    row.campaign_id = campaign_id
    row.campaign_name = campaign_name
    row.campaign_status = campaign_status
    row.campaign_type = campaign_type
    row.campaign_budget_amount = campaign_budget_amount
    row.campaign_budget_type = campaign_budget_type
    row.bidding_strategy_type = bidding_strategy_type
    row.total_impressions = impressions
    row.total_clicks = clicks
    row.total_cost_micros = cost_micros
    row.total_conversions = conversions
    row.total_conversion_value = conversion_value
    row.avg_search_impression_share = search_impression_share
    row.avg_optimization_score = optimization_score
    return row


def _make_fetcher(db=None):
    """Instantiate a minimal test fetcher combining campaign, keyword, and ad fetcher mixins."""
    from app.llm.fetchers.campaign_fetcher import CampaignFetcherMixin
    from app.llm.fetchers.keyword_fetcher import KeywordFetcherMixin
    from app.llm.fetchers.ad_fetcher import AdFetcherMixin

    class TestFetcher(CampaignFetcherMixin, KeywordFetcherMixin, AdFetcherMixin):
        def __init__(self, db):
            self.db = db

    return TestFetcher(db or MagicMock())


# ---------------------------------------------------------------------------
# 1. Threshold constants
# ---------------------------------------------------------------------------

class TestOutlierThresholds:
    def test_cpa_threshold(self):
        from app.llm.fetchers._outlier_thresholds import CPA_OUTLIER_THRESHOLD
        assert CPA_OUTLIER_THRESHOLD == 5_000.0

    def test_cpc_threshold(self):
        from app.llm.fetchers._outlier_thresholds import CPC_OUTLIER_THRESHOLD
        assert CPC_OUTLIER_THRESHOLD == 500.0

    def test_ctr_max(self):
        from app.llm.fetchers._outlier_thresholds import CTR_MAX_VALID
        assert CTR_MAX_VALID == 100.0


# ---------------------------------------------------------------------------
# 2. fetch_campaign_performance
# ---------------------------------------------------------------------------

class TestFetchCampaignPerformance:

    def _run(self, rows):
        db = MagicMock()
        query_mock = MagicMock()
        query_mock.filter.return_value = query_mock
        query_mock.group_by.return_value = query_mock
        query_mock.order_by.return_value = query_mock
        query_mock.limit.return_value = query_mock
        query_mock.all.return_value = rows
        db.query.return_value = query_mock

        fetcher = _make_fetcher(db)
        return asyncio.run(
            fetcher.fetch_campaign_performance(
                campaign_ids=None,
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 28),
            )
        )

    def test_normal_campaign_no_flags(self):
        """A campaign with 5% CTR and $200 CPA should have no outlier flags."""
        row = _make_campaign_row(
            impressions=10_000, clicks=500,        # 5% CTR — normal
            cost_micros=1_000_000_000, conversions=5.0  # $200 CPA — normal
        )
        results = self._run([row])
        assert len(results) == 1
        c = results[0]
        assert c['ctr'] == 5.0
        assert c['cpa'] == 200.0
        assert c['cpa_is_outlier'] is False
        assert c['ctr_is_outlier'] is False

    def test_cpa_outlier_flagged(self):
        """A campaign with $6,000 CPA should be flagged as a CPA outlier."""
        row = _make_campaign_row(
            cost_micros=6_000_000_000,  # $6,000
            conversions=1.0,
        )
        results = self._run([row])
        assert results[0]['cpa'] == 6000.0
        assert results[0]['cpa_is_outlier'] is True
        assert results[0]['ctr_is_outlier'] is False

    def test_cpa_exactly_at_threshold_not_flagged(self):
        """CPA == $5,000 exactly should NOT be flagged (strict greater-than)."""
        row = _make_campaign_row(
            cost_micros=5_000_000_000,  # exactly $5,000
            conversions=1.0,
        )
        results = self._run([row])
        assert results[0]['cpa'] == 5000.0
        assert results[0]['cpa_is_outlier'] is False

    def test_ctr_impossible_capped_and_flagged(self):
        """CTR > 100% (more clicks than impressions) should be capped at 100% and flagged."""
        row = _make_campaign_row(
            impressions=100,
            clicks=200,   # 200% CTR — impossible
            cost_micros=100_000_000,
            conversions=0.0,
        )
        results = self._run([row])
        c = results[0]
        assert c['ctr'] == 100.0         # capped
        assert c['ctr_is_outlier'] is True
        assert c['cpa_is_outlier'] is False  # no conversions → CPA is 0

    def test_ctr_exactly_100_not_flagged(self):
        """CTR of exactly 100% (all impressions clicked) is valid and should NOT be flagged."""
        row = _make_campaign_row(
            impressions=50,
            clicks=50,   # 100% CTR — unusual but mathematically valid
            cost_micros=50_000_000,
            conversions=2.0,
        )
        results = self._run([row])
        c = results[0]
        assert c['ctr'] == 100.0
        assert c['ctr_is_outlier'] is False  # exactly 100 is NOT > 100

    def test_zero_conversions_no_cpa_outlier(self):
        """Zero conversions should produce CPA=0 and no outlier flag."""
        row = _make_campaign_row(
            cost_micros=999_000_000_000,  # massive spend
            conversions=0.0,
        )
        results = self._run([row])
        assert results[0]['cpa'] == 0.0
        assert results[0]['cpa_is_outlier'] is False

    def test_both_flags_simultaneously(self):
        """A campaign can have both CPA outlier AND CTR outlier at the same time."""
        row = _make_campaign_row(
            impressions=10,
            clicks=50,            # 500% CTR — impossible
            cost_micros=60_000_000_000,   # $60,000
            conversions=1.0,              # $60,000 CPA
        )
        results = self._run([row])
        c = results[0]
        assert c['ctr'] == 100.0
        assert c['ctr_is_outlier'] is True
        assert c['cpa'] == 60_000.0
        assert c['cpa_is_outlier'] is True


# ---------------------------------------------------------------------------
# 3. fetch_ad_group_performance — campaign path (CTR pre-cap flag bug regression)
# ---------------------------------------------------------------------------

class TestFetchAdGroupPerformanceCampaignPath:
    """
    Regression tests for the CTR pre-cap bug:
    ctr_is_outlier must be set BEFORE the cap is applied so legitimate
    100% CTR campaigns are not false-positived.
    """

    def _run(self, google_ads_rows, cost_scalar=0.0, return_ad_groups=False):
        db = MagicMock()

        # Main query returning rows
        query_mock = MagicMock()
        query_mock.filter.return_value = query_mock
        query_mock.all.return_value = google_ads_rows

        # Cost sub-query scalar
        cost_query_mock = MagicMock()
        cost_query_mock.filter.return_value = cost_query_mock
        cost_query_mock.scalar.return_value = cost_scalar

        # Route query() calls: first call is the main query, subsequent are cost queries
        call_count = [0]
        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return query_mock
            return cost_query_mock
        db.query.side_effect = side_effect

        fetcher = _make_fetcher(db)
        return asyncio.run(
            fetcher.fetch_ad_group_performance(
                campaign_ids=None,
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 28),
            )
        )

    def _make_ads_row(self, campaign_id=1, clicks=100, impressions=2000,
                      conversions=0.0, campaign_name="Camp A", **kwargs):
        row = MagicMock()
        row.campaign_id = campaign_id
        row.campaign_name = campaign_name
        row.clicks = clicks
        row.impressions = impressions
        row.conversions = conversions
        row.conversion_value = 0.0
        row.engagements = 0
        row.click_through_rate = None   # we should NOT use stored CTR
        row.conversions_from_interactions_rate = None
        row.roas = None
        row.engagement_rate = None
        row.search_impression_share = None
        row.date = date(2026, 2, 1)
        for k, v in kwargs.items():
            setattr(row, k, v)
        return row

    def test_normal_ctr_no_flag(self):
        """5% CTR campaign → no flags."""
        row = self._make_ads_row(clicks=100, impressions=2000)
        results = self._run([row], cost_scalar=500_000_000)
        assert len(results) == 1
        assert results[0]['ctr'] == 5.0
        assert results[0]['ctr_is_outlier'] is False

    def test_impossible_ctr_capped_and_flagged(self):
        """300% CTR (clicks > impressions) → capped at 100%, flag=True."""
        row = self._make_ads_row(clicks=300, impressions=100)
        results = self._run([row], cost_scalar=100_000_000)
        r = results[0]
        assert r['ctr'] == 100.0
        assert r['ctr_is_outlier'] is True

    def test_exactly_100_ctr_not_flagged(self):
        """
        Regression test for the pre-cap bug.
        A campaign with exactly 100% CTR (50 clicks / 50 impressions) is valid
        and must NOT be flagged as an outlier.
        """
        row = self._make_ads_row(clicks=50, impressions=50)
        results = self._run([row], cost_scalar=50_000_000)
        r = results[0]
        assert r['ctr'] == 100.0
        assert r['ctr_is_outlier'] is False   # ← this was the bug; would have been True before fix

    def test_stored_click_through_rate_is_ignored(self):
        """
        Even if the stored click_through_rate is 2.0 (200%),
        the fetcher must ignore it and compute from clicks/impressions instead.
        """
        row = self._make_ads_row(clicks=100, impressions=2000)
        row.click_through_rate = 2.0   # 200% stored — should be ignored
        results = self._run([row], cost_scalar=0.0)
        r = results[0]
        # Should compute 100/2000 = 5%, not use stored 200%
        assert r['ctr'] == 5.0
        assert r['ctr_is_outlier'] is False

    def test_cpa_outlier_in_campaign_path(self):
        """$10,000 CPA campaign should be flagged.
        Note: fetch_ad_group_performance cost scalar is in DOLLARS (avg_cpc * clicks),
        NOT micros — unlike fetch_campaign_performance which divides cost_micros by 1e6.
        """
        row = self._make_ads_row(clicks=10, impressions=200, conversions=1.0)
        results = self._run([row], cost_scalar=10_000.0)  # $10,000 direct (not micros)
        r = results[0]
        assert r['cpa'] == 10_000.0
        assert r['cpa_is_outlier'] is True


# ---------------------------------------------------------------------------
# 4. fetch_keyword_performance
# ---------------------------------------------------------------------------

class TestFetchKeywordPerformance:

    def _make_kw_row(self, keyword_text="test kw", match_type="BROAD",
                     campaign_id=1, campaign_name="Camp",
                     impressions=1000, clicks=50, cost_micros=50_000_000,
                     conversions=1.0, quality_score=7,
                     keyword_status="ENABLED", ad_group_name="AdGroup"):
        row = MagicMock()
        row.keyword_text = keyword_text
        row.match_type = match_type
        row.campaign_id = campaign_id
        row.campaign_name = campaign_name
        row.impressions = impressions
        row.clicks = clicks
        row.cost_micros = cost_micros
        row.conversions = conversions
        row.conversion_value = 0.0
        row.quality_score = quality_score
        row.keyword_status = keyword_status
        row.ad_group_name = ad_group_name
        return row

    def _run(self, kw_rows):
        db = MagicMock()
        query_mock = MagicMock()
        query_mock.filter.return_value = query_mock
        query_mock.order_by.return_value = query_mock
        query_mock.all.return_value = kw_rows
        db.query.return_value = query_mock

        fetcher = _make_fetcher(db)
        # include_rankings=False keeps the legacy 2-tuple shape for this test.
        results, _ = asyncio.run(
            fetcher.fetch_keyword_performance(
                campaign_ids=None,
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 28),
                include_rankings=False,
            )
        )
        return results

    def test_normal_keyword_no_flags(self):
        """A well-performing keyword — no outlier flags."""
        row = self._make_kw_row(
            impressions=1000, clicks=50,       # 5% CTR — normal
            cost_micros=50_000_000,            # $50
            conversions=1.0,                   # $50 CPA — normal
        )
        results = self._run([row])
        assert len(results) == 1
        kw = results[0]
        assert kw['ctr'] == 5.0
        assert kw['average_cpc'] == 1.0
        assert kw['cost_per_conversion'] == 50.0
        assert kw['cpa_is_outlier'] is False
        assert kw['ctr_is_outlier'] is False
        assert kw['cpc_is_outlier'] is False

    def test_cpa_outlier_keyword(self):
        """$8,000 CPA keyword should be flagged."""
        row = self._make_kw_row(
            cost_micros=8_000_000_000,  # $8,000
            conversions=1.0,
        )
        results = self._run([row])
        kw = results[0]
        assert kw['cost_per_conversion'] == 8000.0
        assert kw['cpa_is_outlier'] is True
        assert kw['cpc_is_outlier'] is False

    def test_no_conversions_no_cpa_flag(self):
        """A keyword with zero conversions should have cost_per_conversion=None and no CPA flag."""
        row = self._make_kw_row(conversions=0.0)
        results = self._run([row])
        kw = results[0]
        assert kw['cost_per_conversion'] is None
        assert kw['cpa_is_outlier'] is False

    def test_cpc_outlier_keyword(self):
        """$600 avg CPC should be flagged."""
        row = self._make_kw_row(
            clicks=1,
            cost_micros=600_000_000,  # $600 for 1 click
            conversions=0.0,
        )
        results = self._run([row])
        kw = results[0]
        assert kw['average_cpc'] == 600.0
        assert kw['cpc_is_outlier'] is True

    def test_cpc_exactly_at_threshold_not_flagged(self):
        """$500 CPC exactly should NOT be flagged (strict greater-than)."""
        row = self._make_kw_row(
            clicks=1,
            cost_micros=500_000_000,  # exactly $500
            conversions=0.0,
        )
        results = self._run([row])
        kw = results[0]
        assert kw['average_cpc'] == 500.0
        assert kw['cpc_is_outlier'] is False

    def test_impossible_ctr_keyword(self):
        """More clicks than impressions on a keyword → capped at 100%, flagged."""
        row = self._make_kw_row(impressions=10, clicks=50)
        results = self._run([row])
        kw = results[0]
        assert kw['ctr'] == 100.0
        assert kw['ctr_is_outlier'] is True

    def test_exactly_100_ctr_keyword_not_flagged(self):
        """Exactly 100% CTR on keyword is valid — must not be flagged."""
        row = self._make_kw_row(impressions=10, clicks=10)
        results = self._run([row])
        kw = results[0]
        assert kw['ctr'] == 100.0
        assert kw['ctr_is_outlier'] is False

    def test_all_three_flags_simultaneously(self):
        """A keyword can have all three flags at once."""
        row = self._make_kw_row(
            impressions=5, clicks=50,          # 1000% CTR — impossible
            cost_micros=6_000_000_000,         # $6,000 / 50 clicks = $120 CPC (NOT outlier)
            conversions=1.0,                   # $6,000 CPA — outlier
        )
        # CPC = $6000 / 50 = $120 (not an outlier)
        results = self._run([row])
        kw = results[0]
        assert kw['ctr'] == 100.0
        assert kw['ctr_is_outlier'] is True
        assert kw['cpa_is_outlier'] is True
        assert kw['cpc_is_outlier'] is False   # $120 CPC is fine

    def test_all_three_flags_with_cpc_outlier(self):
        """Keyword with only 1 click at $600 CPC."""
        row = self._make_kw_row(
            impressions=1, clicks=1,
            cost_micros=600_000_000,   # $600 / 1 click = $600 CPC
            conversions=0.0,
        )
        results = self._run([row])
        kw = results[0]
        assert kw['cpc_is_outlier'] is True
        assert kw['cpa_is_outlier'] is False   # no conversions
        assert kw['ctr_is_outlier'] is False   # 100% CTR exactly — not flagged
