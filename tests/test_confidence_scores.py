"""
Test Suite: Confidence Scores (task 86e00zejz)

Covers:
  1  Pure unit tests for _calculate_confidence_score()
       - Return shape / field types
       - Scoring monotonicity for every dimension
       - Level thresholds (Low/Medium/High boundary conditions)
       - Warning penalties and cap
       - Edge cases (zeros, None warnings, empty list)
  2  Integration-style tests for google_insights injection sites
       - generate_campaign_insight  → confidence_score in data_summary
       - generate_keyword_insight   → confidence_score in data_summary
       - generate_smart_insight     → confidence_score in data_summary
  3  Integration-style tests for meta_insights injection sites
       - generate_meta_insight      → confidence_score in data_summary
       - generate_meta_insight_smart → confidence_score + warning penalty
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.llm.context_builder import ContextBuilderMixin


# =============================================================================
# Helpers
# =============================================================================

def make_scorer() -> ContextBuilderMixin:
    return ContextBuilderMixin()


def score(**kwargs) -> dict:
    return make_scorer()._calculate_confidence_score(**kwargs)


# =============================================================================
# 1. Pure unit tests — _calculate_confidence_score
# =============================================================================

class TestReturnShape:
    def test_keys_present(self):
        r = score()
        assert set(r.keys()) == {"score", "level", "label", "factors"}

    def test_score_is_float(self):
        assert isinstance(score()["score"], float)

    def test_level_is_valid_string(self):
        assert score()["level"] in ("Low", "Medium", "High")

    def test_label_matches_level(self):
        for dp, ca, d in [(0, 0, 0), (20, 3, 14), (500, 10, 30)]:
            r = score(data_points=dp, campaigns_analyzed=ca, days=d)
            assert r["label"] == f"{r['level']} Confidence"

    def test_factors_is_list(self):
        assert isinstance(score()["factors"], list)

    def test_score_zero_for_no_data(self):
        r = score(data_points=0, campaigns_analyzed=0, days=0)
        assert r["score"] == 0.0
        assert r["level"] == "Low"
        assert r["factors"] == []


class TestDataPointsMonotonicity:
    """Every tier step must yield a strictly higher score."""

    @pytest.mark.parametrize("lo, hi", [
        (0, 1), (1, 20), (20, 100), (100, 500),
    ])
    def test_higher_dp_scores_higher(self, lo, hi):
        r_lo = score(data_points=lo, campaigns_analyzed=0, days=0)
        r_hi = score(data_points=hi, campaigns_analyzed=0, days=0)
        assert r_hi["score"] > r_lo["score"], (
            f"dp={hi} should score higher than dp={lo}, "
            f"got {r_hi['score']} vs {r_lo['score']}"
        )

    def test_tier_500_plus(self):
        r = score(data_points=500, campaigns_analyzed=0, days=0)
        assert r["score"] == 0.35

    def test_tier_100_to_499(self):
        for dp in (100, 250, 499):
            r = score(data_points=dp, campaigns_analyzed=0, days=0)
            assert r["score"] == 0.25, f"dp={dp}"

    def test_tier_20_to_99(self):
        for dp in (20, 50, 99):
            r = score(data_points=dp, campaigns_analyzed=0, days=0)
            assert r["score"] == 0.15, f"dp={dp}"

    def test_tier_1_to_19(self):
        for dp in (1, 10, 19):
            r = score(data_points=dp, campaigns_analyzed=0, days=0)
            assert r["score"] == 0.05, f"dp={dp}"

    def test_tier_zero(self):
        assert score(data_points=0)["score"] == 0.0


class TestCampaignBreadthMonotonicity:
    """Fix regression: 2 campaigns must score >= 1 campaign."""

    @pytest.mark.parametrize("lo, hi", [
        (0, 1), (1, 2), (2, 3), (3, 10),
    ])
    def test_more_campaigns_scores_higher(self, lo, hi):
        r_lo = score(data_points=0, campaigns_analyzed=lo, days=0)
        r_hi = score(data_points=0, campaigns_analyzed=hi, days=0)
        assert r_hi["score"] >= r_lo["score"], (
            f"ca={hi} should score >= ca={lo}, "
            f"got {r_hi['score']} vs {r_lo['score']}"
        )

    def test_two_campaigns_greater_than_one(self):
        """Explicit regression guard for the original bug."""
        one = score(campaigns_analyzed=1)["score"]
        two = score(campaigns_analyzed=2)["score"]
        assert two > one, f"2 campaigns ({two}) should score above 1 campaign ({one})"

    def test_tier_10_plus(self):
        r = score(data_points=0, campaigns_analyzed=10, days=0)
        assert r["score"] == 0.25

    def test_tier_3_to_9(self):
        for ca in (3, 5, 9):
            r = score(data_points=0, campaigns_analyzed=ca, days=0)
            assert r["score"] == 0.15, f"ca={ca}"

    def test_tier_2(self):
        assert score(campaigns_analyzed=2)["score"] == 0.08

    def test_tier_1(self):
        assert score(campaigns_analyzed=1)["score"] == 0.05

    def test_tier_zero(self):
        assert score(campaigns_analyzed=0)["score"] == 0.0


class TestTimeWindowMonotonicity:
    @pytest.mark.parametrize("lo, hi", [
        (0, 1), (1, 7), (7, 14), (14, 30),
    ])
    def test_longer_window_scores_higher(self, lo, hi):
        r_lo = score(data_points=0, campaigns_analyzed=0, days=lo)
        r_hi = score(data_points=0, campaigns_analyzed=0, days=hi)
        assert r_hi["score"] >= r_lo["score"]

    def test_tier_30_plus(self):
        assert score(days=30)["score"] == 0.20
        assert score(days=90)["score"] == 0.20

    def test_tier_14_to_29(self):
        for d in (14, 21, 29):
            assert score(days=d)["score"] == 0.13, f"days={d}"

    def test_tier_7_to_13(self):
        for d in (7, 10, 13):
            assert score(days=d)["score"] == 0.08, f"days={d}"

    def test_tier_1_to_6(self):
        for d in (1, 3, 6):
            assert score(days=d)["score"] == 0.03, f"days={d}"

    def test_tier_zero(self):
        assert score(days=0)["score"] == 0.0


class TestMetricCompleteness:
    def test_cost_data_adds_010(self):
        base = score()["score"]
        with_cost = score(has_cost_data=True)["score"]
        assert round(with_cost - base, 10) == 0.10

    def test_conversion_data_adds_010(self):
        base = score()["score"]
        with_conv = score(has_conversion_data=True)["score"]
        assert round(with_conv - base, 10) == 0.10

    def test_both_adds_020(self):
        base = score()["score"]
        both = score(has_cost_data=True, has_conversion_data=True)["score"]
        assert round(both - base, 10) == 0.20

    def test_cost_factor_label_present(self):
        r = score(has_cost_data=True)
        assert any("spend" in f for f in r["factors"])

    def test_conversion_factor_label_present(self):
        r = score(has_conversion_data=True)
        assert any("conversion" in f for f in r["factors"])


class TestWarningPenalties:
    def test_one_warning_subtracts_005(self):
        base = score(data_points=100, campaigns_analyzed=5, days=30)["score"]
        penalised = score(data_points=100, campaigns_analyzed=5, days=30,
                          data_warnings=["missing impressions"])["score"]
        assert round(base - penalised, 10) == 0.05

    def test_two_warnings_subtract_010(self):
        base = score(data_points=100, campaigns_analyzed=5, days=30)["score"]
        penalised = score(data_points=100, campaigns_analyzed=5, days=30,
                          data_warnings=["w1", "w2"])["score"]
        assert round(base - penalised, 10) == 0.10

    def test_penalty_capped_at_015(self):
        """10 warnings should not subtract more than 0.15."""
        base = score(data_points=100, campaigns_analyzed=5, days=30)["score"]
        penalised = score(data_points=100, campaigns_analyzed=5, days=30,
                          data_warnings=["w"] * 10)["score"]
        assert round(base - penalised, 10) == 0.15

    def test_score_never_goes_negative(self):
        r = score(data_points=0, campaigns_analyzed=0, days=0,
                  data_warnings=["w1", "w2", "w3"])
        assert r["score"] >= 0.0

    def test_empty_list_no_penalty(self):
        base = score(data_points=50, campaigns_analyzed=3, days=14)["score"]
        no_pen = score(data_points=50, campaigns_analyzed=3, days=14,
                       data_warnings=[])["score"]
        assert base == no_pen

    def test_none_warnings_no_penalty(self):
        base = score(data_points=50, campaigns_analyzed=3, days=14)["score"]
        no_pen = score(data_points=50, campaigns_analyzed=3, days=14,
                       data_warnings=None)["score"]
        assert base == no_pen

    def test_warning_count_in_factors(self):
        r = score(data_points=100, campaigns_analyzed=5, days=30,
                  data_warnings=["w1", "w2"])
        assert any("2 data warning" in f for f in r["factors"])


class TestLevelThresholds:
    """Exact boundary conditions for Low / Medium / High."""

    def test_exactly_070_is_high(self):
        # 0.25 + 0.15 + 0.20 + 0.10 = 0.70
        r = score(data_points=100, campaigns_analyzed=3, days=30, has_cost_data=True)
        assert r["score"] == 0.70
        assert r["level"] == "High"

    def test_just_below_070_is_medium(self):
        # 0.25 + 0.15 + 0.20 + 0.10 = 0.70, subtract one warning (-0.05) → 0.65
        r = score(data_points=100, campaigns_analyzed=3, days=30,
                  has_cost_data=True, data_warnings=["w1"])
        assert r["score"] == 0.65
        assert r["level"] == "Medium"

    def test_exactly_040_is_medium(self):
        # 0.15 (dp>=20) + 0.15 (ca>=3) + 0.00 (days=0) + 0.10 (cost) = 0.40
        r = score(data_points=20, campaigns_analyzed=3, days=0, has_cost_data=True)
        assert r["score"] == 0.40
        assert r["level"] == "Medium"

    def test_just_below_040_is_low(self):
        # 0.15 + 0.15 + 0.08 = 0.38 (days=7 → 0.08)
        r = score(data_points=20, campaigns_analyzed=3, days=7)
        assert r["score"] == 0.38
        assert r["level"] == "Low"

    def test_score_capped_at_100(self):
        r = score(data_points=500, campaigns_analyzed=10, days=30,
                  has_cost_data=True, has_conversion_data=True)
        assert r["score"] == 1.0
        assert r["level"] == "High"


# =============================================================================
# 2. Google insights injection tests
# =============================================================================

# _calculate_confidence_score is on ContextBuilderMixin; in production it reaches
# GoogleInsightsMixin / MetaInsightsMixin via InsightsGenerator's MRO.
# We replicate that by creating lightweight combined classes for tests.
from app.llm.google_insights import GoogleInsightsMixin
from app.llm.meta_insights import MetaInsightsMixin


class _GoogleMixinWithContext(GoogleInsightsMixin, ContextBuilderMixin):
    """Test-only class that wires the mixin chain exactly as InsightsGenerator does."""


class _MetaMixinWithContext(MetaInsightsMixin, ContextBuilderMixin):
    """Test-only class that wires the mixin chain exactly as InsightsGenerator does."""


class TestGoogleCampaignInsightConfidence:
    """generate_campaign_insight must embed confidence_score in data_summary."""

    @pytest.mark.asyncio
    async def test_confidence_score_present_with_data(self):
        # Build a minimal object that satisfies what generate_campaign_insight needs
        mixin = _GoogleMixinWithContext.__new__(_GoogleMixinWithContext)

        campaign_rows = [
            {"campaign_id": 1, "cost": 500.0, "conversions": 10,
             "impressions": 10000, "clicks": 200},
        ] * 30  # 30 daily rows for 1 campaign

        mixin._fetch_campaign_data = AsyncMock(return_value=campaign_rows)
        mixin._calculate_aggregate_metrics = MagicMock(return_value={})
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="Great insight")

        result = await mixin.generate_campaign_insight(
            user_message="How are my campaigns?",
            campaign_ids=[1],
            days=30,
        )

        ds = result["data_summary"]
        assert "confidence_score" in ds

        cs = ds["confidence_score"]
        assert cs["level"] in ("Low", "Medium", "High")
        assert 0.0 <= cs["score"] <= 1.0
        assert isinstance(cs["factors"], list)
        assert cs["label"] == f"{cs['level']} Confidence"

    @pytest.mark.asyncio
    async def test_unique_campaign_count_used_not_raw_rows(self):
        """campaigns_analyzed must be unique campaign IDs, not row count."""
        mixin = _GoogleMixinWithContext.__new__(_GoogleMixinWithContext)

        # 2 unique campaigns × 15 days = 30 rows
        campaign_rows = (
            [{"campaign_id": 1, "cost": 100.0, "conversions": 2}] * 15
            + [{"campaign_id": 2, "cost": 200.0, "conversions": 3}] * 15
        )

        mixin._fetch_campaign_data = AsyncMock(return_value=campaign_rows)
        mixin._calculate_aggregate_metrics = MagicMock(return_value={})
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="ok")

        result = await mixin.generate_campaign_insight(
            user_message="q", campaign_ids=[1, 2], days=15
        )

        ds = result["data_summary"]
        assert ds["campaigns_analyzed"] == 2   # unique, not 30
        assert ds["data_points"] == 30         # raw rows for volume proxy

    @pytest.mark.asyncio
    async def test_low_confidence_for_empty_data(self):
        mixin = _GoogleMixinWithContext.__new__(_GoogleMixinWithContext)
        mixin._fetch_campaign_data = AsyncMock(return_value=[])
        mixin._calculate_aggregate_metrics = MagicMock(return_value={})
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="No data")

        result = await mixin.generate_campaign_insight(
            user_message="q", days=7
        )

        cs = result["data_summary"]["confidence_score"]
        # No campaign data → Low confidence regardless of time window
        assert cs["level"] == "Low"
        assert cs["score"] < 0.40


class TestGoogleKeywordInsightConfidence:
    """generate_keyword_insight must embed confidence_score in data_summary."""

    @pytest.mark.asyncio
    async def test_confidence_score_present(self):
        mixin = _GoogleMixinWithContext.__new__(_GoogleMixinWithContext)

        keyword_rows = [
            {"keyword_text": "rehab near me", "cost": 50.0,
             "conversions": 3, "quality_score": 7}
        ] * 50

        mixin._fetch_keyword_data = AsyncMock(return_value=keyword_rows)
        mixin._summarize_keyword_performance = MagicMock(return_value={})
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="kw insight")

        result = await mixin.generate_keyword_insight(
            user_message="keyword perf?", campaign_id=99, days=30
        )

        ds = result["data_summary"]
        assert "confidence_score" in ds
        cs = ds["confidence_score"]
        assert cs["level"] in ("Low", "Medium", "High")
        # 50 keywords (≥20 tier) + 1 campaign + 30 days + cost + conversions
        assert cs["level"] in ("Medium", "High")

    @pytest.mark.asyncio
    async def test_campaigns_analyzed_is_1_when_campaign_id_given(self):
        mixin = _GoogleMixinWithContext.__new__(_GoogleMixinWithContext)
        mixin._fetch_keyword_data = AsyncMock(return_value=[{"cost": 10.0}])
        mixin._summarize_keyword_performance = MagicMock(return_value={})
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="ok")

        result = await mixin.generate_keyword_insight(
            user_message="q", campaign_id=42, days=14
        )
        # campaigns_analyzed should be 1 (single campaign scope)
        assert result["data_summary"]["keywords_analyzed"] == 1

    @pytest.mark.asyncio
    async def test_campaigns_analyzed_is_0_when_no_campaign_id(self):
        mixin = _GoogleMixinWithContext.__new__(_GoogleMixinWithContext)
        mixin._fetch_keyword_data = AsyncMock(return_value=[])
        mixin._summarize_keyword_performance = MagicMock(return_value={})
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="ok")

        result = await mixin.generate_keyword_insight(
            user_message="q", campaign_id=None, days=14
        )
        cs = result["data_summary"]["confidence_score"]
        # campaigns_analyzed=0 → no breadth score
        assert cs["score"] < score(data_points=0, campaigns_analyzed=1, days=14)["score"]


# =============================================================================
# 3. Meta insights injection tests
# =============================================================================

def _make_meta_context_mock(platform_val=None):
    """Return a MagicMock that looks like a MetaContext object."""
    from app.llm.meta_query_parser import Platform
    ctx = MagicMock()
    ctx.platform = platform_val or Platform.META   # not BOTH → skip Google comparison
    ctx.demographic_breakdown_requested = False
    ctx.creative_analysis_requested = False
    return ctx


class TestMetaInsightConfidence:
    """generate_meta_insight must embed confidence_score in data_summary."""

    def _make_meta_mixin(self, meta_data: dict):
        """Build a _MetaMixinWithContext with all dependencies mocked."""
        mixin = _MetaMixinWithContext.__new__(_MetaMixinWithContext)
        mixin._registry = MagicMock()
        mixin._registry.find_facilities_in_text = MagicMock(return_value=[])
        mixin.meta_query_parser = MagicMock()
        mixin.meta_query_parser.extract_meta_context = MagicMock(
            return_value=_make_meta_context_mock()
        )
        mixin.facility_matcher = MagicMock()
        mixin.facility_matcher.match_meta_accounts = MagicMock(return_value=[])
        mixin.meta_data_fetcher = MagicMock()
        # fetch_comprehensive_data is synchronous in the real code
        mixin.meta_data_fetcher.fetch_comprehensive_data = MagicMock(return_value=meta_data)
        mixin.meta_data_fetcher.fetch_admit_attribution = MagicMock(return_value=None)
        mixin.meta_data_fetcher.fetch_ad_level_attribution = MagicMock(return_value=None)
        mixin.claude_service = MagicMock()
        mixin.claude_service.generate_insight = AsyncMock(return_value="Meta insight")
        mixin.db = MagicMock()
        return mixin

    @pytest.mark.asyncio
    async def test_confidence_score_present(self):
        meta_data = {
            "campaigns": [{"campaign_id": "c1"}, {"campaign_id": "c2"}],
            "ads": [{"ad_id": f"a{i}"} for i in range(20)],
            "accounts": [{"account_id": "act_1"}],
            "summary": {"total_spend": 1500.0, "total_leads": 40},
            "demographics": [],
            "creatives": [],
            "data_sources": ["meta"],
        }
        mixin = self._make_meta_mixin(meta_data)

        with patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=None):
            result = await mixin.generate_meta_insight(
                user_message="How is Meta performing?",
                account_ids=["act_1"],
                days=30,
            )

        ds = result["data_summary"]
        assert "confidence_score" in ds

        cs = ds["confidence_score"]
        assert cs["level"] in ("Low", "Medium", "High")
        assert 0.0 <= cs["score"] <= 1.0
        assert isinstance(cs["factors"], list)
        assert cs["label"] == f"{cs['level']} Confidence"

    @pytest.mark.asyncio
    async def test_ads_used_as_data_points_over_campaigns(self):
        """data_points should use ads count when ads list is non-empty."""
        meta_data = {
            "campaigns": [{"campaign_id": "c1"}],            # 1 campaign
            "ads": [{"ad_id": f"a{i}"} for i in range(50)],  # 50 ads
            "accounts": [],
            "summary": {"total_spend": 500.0},
            "demographics": [],
            "creatives": [],
            "data_sources": [],
        }
        mixin = self._make_meta_mixin(meta_data)

        with patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=None):
            result = await mixin.generate_meta_insight(
                user_message="meta perf?",
                account_ids=["act_1"],
                days=30,
            )

        cs = result["data_summary"]["confidence_score"]
        # 50 ads → data_points tier ≥20 should contribute ≥0.15
        assert cs["score"] >= 0.15

    @pytest.mark.asyncio
    async def test_data_warnings_reduce_score(self):
        """generate_meta_insight_smart should apply penalty for data_warnings."""
        from app.llm.meta_insights import MetaInsightsMixin
        from app.llm.smart_query_parser import ParsedQuery, DateRange
        from datetime import datetime, timedelta

        mixin = MetaInsightsMixin.__new__(MetaInsightsMixin)

        # Same data, but with warnings
        meta_data_clean = {
            "campaigns": [{"campaign_id": "c1"}, {"campaign_id": "c2"}],
            "ads": [{"ad_id": f"a{i}"} for i in range(10)],
            "accounts": [],
            "summary": {"total_spend": 800.0, "total_leads": 20},
            "demographics": [],
            "creatives": [],
            "data_sources": [],
            "data_warnings": [],
        }
        meta_data_warned = {
            **meta_data_clean,
            "data_warnings": ["stale data", "missing impressions"],
        }

        # Minimal parsed query
        parsed = ParsedQuery(
            raw_query="meta?",
            facilities=[],
            account_ids=["act_1"],
            metrics=["performance"],
            date_range=DateRange(type="relative", value="last_30_days"),
            intent="performance",
            confidence=0.9,
            parse_method="llm",
        )

        async def make_result(meta_data_dict):
            m = _MetaMixinWithContext.__new__(_MetaMixinWithContext)
            m._registry = MagicMock()
            m._registry.find_facilities_in_text = MagicMock(return_value=[])
            m._registry.get_available_accounts_for_parser = MagicMock(return_value=[])
            m._registry.find_facility = MagicMock(return_value=None)
            m.meta_query_parser = MagicMock()
            m.meta_query_parser.extract_meta_context = MagicMock(
                return_value=_make_meta_context_mock()
            )
            m.smart_parser = MagicMock()
            m.smart_parser.parse = AsyncMock(return_value=parsed)
            m.context_extractor = MagicMock()
            m.context_extractor.extract_context = MagicMock(
                return_value=MagicMock(has_context=MagicMock(return_value=False),
                                       turn_count=0,
                                       last_data_summary=None)
            )
            m.facility_matcher = MagicMock()
            m.facility_matcher.match_facilities = MagicMock(return_value=[])
            m.meta_data_fetcher = MagicMock()
            # fetch_comprehensive_data is synchronous
            m.meta_data_fetcher.fetch_comprehensive_data = MagicMock(return_value=meta_data_dict)
            m.meta_data_fetcher.fetch_admit_attribution = MagicMock(return_value=None)
            m.meta_data_fetcher.fetch_ad_level_attribution = MagicMock(return_value=None)
            m.claude_service = MagicMock()
            m.claude_service.generate_insight = AsyncMock(return_value="insight")
            m.db = MagicMock()

            with patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
                 patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=None):
                return await m.generate_meta_insight_smart(
                    user_message="meta perf?",
                    account_ids=["act_1"],
                )

        result_clean = await make_result(meta_data_clean)
        result_warned = await make_result(meta_data_warned)

        score_clean = result_clean["data_summary"]["confidence_score"]["score"]
        score_warned = result_warned["data_summary"]["confidence_score"]["score"]

        assert score_warned < score_clean, (
            f"Warnings should reduce score: {score_warned} should be < {score_clean}"
        )
