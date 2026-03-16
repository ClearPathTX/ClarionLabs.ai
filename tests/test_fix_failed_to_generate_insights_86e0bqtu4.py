"""
Tests for bug fix: "Failed to Generate insights" (task 86e0bqtu4)

Three bugs caused generate_google_insight_smart / stream_google_insight_smart to
crash with a generic "Failed to generate insight" error instead of responding.

Fix 1 — google_insights.py  : _get_org_allowed_customer_ids() returns Set[str]
         but CampaignPerformance.customer_id is BigInteger. Passing strings to
         .in_() on a bigint column causes a PostgreSQL ProgrammingError.
         Fix: coerce to int at both consumption points (non-streaming line 1123,
         streaming line 1918).

Fix 2 — data_fetcher.py:539 : k['quality_score'] raises KeyError when keyword
         rows from the ad_group_performance fallback path don't include the key.
         Fix: use k.get('quality_score') throughout.

Fix 3 — data_fetcher.py:187,198 : If fetch_keyword_performance or
         fetch_search_term_performance returns None (DB glitch), the tuple-unpack
         `len(None)` raises TypeError.
         Fix: kw_result = kw_result or []  /  st_result = st_result or []
"""

import asyncio
import os
import sys
import unittest.mock as mock
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Stub optional packages not available in the test environment
# ---------------------------------------------------------------------------
_STUBS = [
    "prometheus_client",
    "opentelemetry",
    "opentelemetry.context",
    "opentelemetry.trace",
    "opentelemetry.sdk",
    "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export",
    "opentelemetry.sdk.resources",
    "opentelemetry.exporter",
    "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto",
    "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation",
    "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _s in _STUBS:
    if _s not in sys.modules:
        sys.modules[_s] = MagicMock()

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-insight-fix-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "test_db")

import pytest  # noqa: E402

START = date(2026, 3, 12)  # "yesterday" relative to 2026-03-13
END   = date(2026, 3, 12)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fetcher():
    """Return an EnhancedDataFetcher with a mocked DB session."""
    from app.llm.data_fetcher import EnhancedDataFetcher
    return EnhancedDataFetcher(db=MagicMock())


_CAMPAIGN_ROW = {
    "campaign_id": 22396777377,
    "campaign_name": "Competitor Campaign",
    "campaign_status": "ENABLED",
    "impressions": 1_200,
    "clicks": 57,
    "cost": 312.50,
    "conversions": 0.0,
    "conversion_value": 0.0,
    "ctr": 4.75,
    "cpa": 0.0,
}


# ===========================================================================
# Fix 1 — customer_ids type coercion
# ===========================================================================

class TestCustomerIdTypeCoercion:
    """
    _get_org_allowed_customer_ids returns Set[str].  Both generate and stream
    methods must coerce these to int before passing to the data fetcher.
    """

    def test_org_allowed_returns_strings(self):
        """Confirm the source returns strings (so the fix is needed)."""
        from app.llm.insights_generator import InsightsGenerator

        # Simulate a DB row with integer customer_id (as SQLAlchemy returns it)
        mock_row = MagicMock()
        mock_row.customer_id = 3362544966  # int from DB

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_row]

        gen = InsightsGenerator.__new__(InsightsGenerator)
        gen.db = mock_db

        result = gen._get_org_allowed_customer_ids("some-org-id")

        assert result == {"3362544966"}, "Source still returns strings (test assumption)"
        assert all(isinstance(v, str) for v in result), "All values are strings"

    def test_int_coercion_roundtrip(self):
        """[int(c) for c in org_allowed] converts string customer_ids to ints."""
        org_allowed = {"3362544966", "4777502421"}
        coerced = [int(c) for c in org_allowed]

        assert set(coerced) == {3362544966, 4777502421}
        assert all(isinstance(v, int) for v in coerced), "All values must be int after coercion"

    def test_non_streaming_path_passes_int_customer_ids(self):
        """
        generate_google_insight_smart must pass int customer_ids to
        fetch_comprehensive_data, not the raw strings from _get_org_allowed.
        """
        from app.llm.insights_generator import InsightsGenerator

        captured = {}

        async def fake_fetch(campaign_ids, customer_ids, start_date, end_date, metrics_focus):
            captured["customer_ids"] = customer_ids
            return {
                "campaign_performance": [_CAMPAIGN_ROW],
                "keyword_performance": [],
                "call_data": {},
            }

        # FacilityRegistry is imported locally inside generate_google_insight_smart at
        # line 876: `from app.llm.facility_registry import FacilityRegistry, Platform`
        # Patching app.llm.google_insights.FacilityRegistry would miss this local import.
        # We must patch at the SOURCE module so all imports resolve to our mock.
        with (
            patch.object(InsightsGenerator, "__init__", return_value=None),
            patch("app.llm.facility_registry.FacilityRegistry") as mock_reg,
            patch.object(InsightsGenerator, "_get_org_allowed_customer_ids",
                         return_value={"3362544966"}),
            patch.object(InsightsGenerator, "_build_campaign_map", return_value=[]),
            patch.object(InsightsGenerator, "_get_google_data_freshness",
                         return_value={"data_age_hours": 2, "freshness_status": "fresh",
                                       "freshness_warning": None, "latest_data_date": "2026-03-12"}),
            patch.object(InsightsGenerator, "_build_google_clarification_response",
                         return_value={}),
        ):
            # Registry returns one available account so the guard passes
            mock_reg.get_instance.return_value.get_available_accounts_for_parser.return_value = [
                {"account_id": "3362544966", "name": "Wellness Haven"}
            ]

            gen = InsightsGenerator.__new__(InsightsGenerator)
            gen.db = MagicMock()
            gen.data_fetcher = MagicMock()
            gen.data_fetcher.fetch_comprehensive_data = AsyncMock(side_effect=fake_fetch)
            gen.ga4_fetcher = MagicMock()
            gen.ga4_fetcher.fetch_comprehensive_ga4_data = MagicMock(return_value={})
            gen.context_extractor = MagicMock()
            gen.context_extractor.extract_context.return_value = MagicMock(
                has_context=MagicMock(return_value=False),
                turn_count=0,
                to_dict=MagicMock(return_value={}),
            )

            # Mock the smart parser to return a parsed query for "yesterday"
            from app.llm.smart_query_parser import DateRange
            mock_parsed = MagicMock()
            mock_parsed.needs_clarification.return_value = False
            mock_parsed.ambiguity = None
            mock_parsed.facilities = []
            mock_parsed.account_ids = []
            mock_parsed.metrics = ["spend"]
            mock_parsed.intent = "performance"
            mock_parsed.confidence = 0.92
            mock_parsed.parse_method = "claude"
            mock_parsed.include_keywords = False
            mock_parsed.include_search_terms = False
            mock_parsed.date_range = DateRange(type="relative", value="yesterday")

            gen.google_smart_parser = MagicMock()
            gen.google_smart_parser.parse = AsyncMock(return_value=mock_parsed)

            # Mock Claude service so it returns a response without a real API call
            gen.claude_service = MagicMock()
            gen.claude_service.generate_insight = AsyncMock(return_value="Spend yesterday was $312.50.")

            result = asyncio.get_event_loop().run_until_complete(
                gen.generate_google_insight_smart(
                    user_message="What was our google ads spend yesterday?",
                    organization_id="wh-org-uuid",
                    user_tz="America/Los_Angeles",
                )
            )

        assert "customer_ids" in captured, "fetch_comprehensive_data was called"
        assert all(isinstance(cid, int) for cid in captured["customer_ids"]), (
            f"customer_ids must be ints, got: {captured['customer_ids']}"
        )
        assert captured["customer_ids"] == [3362544966]

    def test_streaming_path_passes_int_customer_ids(self):
        """
        stream_google_insight_smart must also coerce customer_ids to int.
        """
        from app.llm.insights_generator import InsightsGenerator

        captured = {}

        async def fake_fetch(campaign_ids, customer_ids, start_date, end_date, metrics_focus):
            captured["customer_ids"] = customer_ids
            return {
                "campaign_performance": [_CAMPAIGN_ROW],
                "keyword_performance": [],
                "call_data": {},
            }

        async def collect_stream(gen_coro):
            chunks = []
            async for chunk in gen_coro:
                chunks.append(chunk)
            return chunks

        with (
            patch.object(InsightsGenerator, "__init__", return_value=None),
            patch("app.llm.facility_registry.FacilityRegistry") as mock_reg,
            patch.object(InsightsGenerator, "_get_org_allowed_customer_ids",
                         return_value={"3362544966"}),
            patch.object(InsightsGenerator, "_build_campaign_map", return_value=[]),
            patch.object(InsightsGenerator, "_get_google_data_freshness",
                         return_value={"data_age_hours": 2, "freshness_status": "fresh",
                                       "freshness_warning": None, "latest_data_date": "2026-03-12"}),
        ):
            mock_reg.get_instance.return_value.get_available_accounts_for_parser.return_value = [
                {"account_id": "3362544966", "name": "Wellness Haven"}
            ]

            gen = InsightsGenerator.__new__(InsightsGenerator)
            gen.db = MagicMock()
            gen.data_fetcher = MagicMock()
            gen.data_fetcher.fetch_comprehensive_data = AsyncMock(side_effect=fake_fetch)
            gen.ga4_fetcher = MagicMock()
            gen.ga4_fetcher.fetch_comprehensive_ga4_data = MagicMock(return_value={})
            gen.context_extractor = MagicMock()
            gen.context_extractor.extract_context.return_value = MagicMock(
                has_context=MagicMock(return_value=False),
                turn_count=0,
                to_dict=MagicMock(return_value={}),
            )

            from app.llm.smart_query_parser import DateRange
            mock_parsed = MagicMock()
            mock_parsed.needs_clarification.return_value = False
            mock_parsed.ambiguity = None
            mock_parsed.facilities = []
            mock_parsed.account_ids = []
            mock_parsed.metrics = ["spend"]
            mock_parsed.intent = "performance"
            mock_parsed.confidence = 0.92
            mock_parsed.parse_method = "claude"
            mock_parsed.include_keywords = False
            mock_parsed.include_search_terms = False
            mock_parsed.date_range = DateRange(type="relative", value="yesterday")

            gen.google_smart_parser = MagicMock()
            gen.google_smart_parser.parse = AsyncMock(return_value=mock_parsed)

            # Mock streaming Claude response
            async def fake_stream(*args, **kwargs):
                yield "Spend yesterday was $312.50."

            gen.claude_service = MagicMock()
            gen.claude_service.stream_insight = fake_stream

            asyncio.get_event_loop().run_until_complete(
                collect_stream(
                    gen.stream_google_insight_smart(
                        user_message="What was our google ads spend yesterday?",
                        organization_id="wh-org-uuid",
                        user_tz="America/Los_Angeles",
                    )
                )
            )

        assert "customer_ids" in captured, "fetch_comprehensive_data was called in streaming path"
        assert all(isinstance(cid, int) for cid in captured["customer_ids"]), (
            f"Streaming path customer_ids must be ints, got: {captured['customer_ids']}"
        )
        assert captured["customer_ids"] == [3362544966]


# ===========================================================================
# Fix 2 — quality_score KeyError
# ===========================================================================

class TestQualityScoreKeyError:
    """
    _calculate_comprehensive_summary must not raise KeyError when keyword
    rows are missing the 'quality_score' key (common from ad_group fallback).
    """

    def _summary(self, data):
        fetcher = _make_fetcher()
        return fetcher._calculate_comprehensive_summary(data)

    def test_keywords_without_quality_score_key(self):
        """Keywords missing the quality_score key entirely must not raise KeyError."""
        data = {
            "keyword_performance": [
                {"keyword_text": "drug rehab near me", "cost": 289.23, "conversions": 0},
                {"keyword_text": "alcohol rehab", "cost": 120.00, "conversions": 0},
                # No 'quality_score' key at all
            ]
        }
        # Must not raise
        result = self._summary(data)
        assert "avg_quality_score" not in result, (
            "avg_quality_score should be absent when no rows have quality_score"
        )

    def test_keywords_with_none_quality_score(self):
        """Keywords with quality_score=None must be filtered out, not crash."""
        data = {
            "keyword_performance": [
                {"keyword_text": "rehab center", "quality_score": None, "cost": 50.0},
                {"keyword_text": "detox center", "quality_score": 7,    "cost": 60.0},
            ]
        }
        result = self._summary(data)
        assert result.get("avg_quality_score") == 7.0

    def test_keywords_mixed_present_and_missing(self):
        """Mix of rows with and without quality_score key must not crash."""
        data = {
            "keyword_performance": [
                {"keyword_text": "a", "quality_score": 8},
                {"keyword_text": "b"},                       # key missing
                {"keyword_text": "c", "quality_score": 6},
                {"keyword_text": "d", "quality_score": None},
            ]
        }
        result = self._summary(data)
        # Only rows with truthy quality_score (8 and 6) contribute
        assert result.get("avg_quality_score") == 7.0

    def test_all_keywords_have_quality_score_zero(self):
        """quality_score=0 is falsy — should be excluded, no division by zero."""
        data = {
            "keyword_performance": [
                {"keyword_text": "a", "quality_score": 0},
                {"keyword_text": "b", "quality_score": 0},
            ]
        }
        result = self._summary(data)
        assert "avg_quality_score" not in result

    def test_empty_keyword_list(self):
        """Empty keyword list must skip the quality_score block entirely."""
        data = {"keyword_performance": []}
        result = self._summary(data)
        assert "avg_quality_score" not in result


# ===========================================================================
# Fix 3 — None unpack guards for kw_result / st_result
# ===========================================================================

class TestNoneUnpackGuards:
    """
    fetch_comprehensive_data must not raise TypeError when
    fetch_keyword_performance or fetch_search_term_performance returns None.
    """

    def _run(self, coro):
        return asyncio.get_event_loop().run_until_complete(coro)

    def test_keyword_fetch_returns_none(self):
        """fetch_keyword_performance returning None must not crash."""
        fetcher = _make_fetcher()

        with (
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
            patch.object(fetcher, "fetch_campaign_performance",
                         new_callable=AsyncMock, return_value=[_CAMPAIGN_ROW]),
            patch.object(fetcher, "fetch_keyword_performance",
                         new_callable=AsyncMock, return_value=None),   # ← None
            patch.object(fetcher, "fetch_call_data",
                         new_callable=AsyncMock, return_value={}),
            patch.object(fetcher, "fetch_crm_data",
                         new_callable=AsyncMock, return_value={}),
            patch.object(fetcher, "fetch_search_term_performance",
                         new_callable=AsyncMock, return_value=[]),
        ):
            result = self._run(
                fetcher.fetch_comprehensive_data(
                    campaign_ids=[22396777377],
                    start_date=START,
                    end_date=END,
                    metrics_focus=["performance", "keywords"],
                )
            )

        assert result["keyword_performance"] == [], (
            "keyword_performance must be empty list, not cause a crash"
        )

    def test_search_term_fetch_returns_none(self):
        """fetch_search_term_performance returning None must not crash."""
        fetcher = _make_fetcher()

        with (
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
            patch.object(fetcher, "fetch_campaign_performance",
                         new_callable=AsyncMock, return_value=[_CAMPAIGN_ROW]),
            patch.object(fetcher, "fetch_search_term_performance",
                         new_callable=AsyncMock, return_value=None),   # ← None
            patch.object(fetcher, "fetch_call_data",
                         new_callable=AsyncMock, return_value={}),
        ):
            result = self._run(
                fetcher.fetch_comprehensive_data(
                    campaign_ids=[22396777377],
                    start_date=START,
                    end_date=END,
                    metrics_focus=["performance", "search_terms"],
                )
            )

        assert result["search_term_performance"] == [], (
            "search_term_performance must be empty list, not cause a crash"
        )

    def test_keyword_fetch_returns_tuple(self):
        """Normal tuple return (data, total) must still unpack correctly."""
        fetcher = _make_fetcher()
        kw_rows = [
            {"keyword_text": "drug rehab", "quality_score": 7, "cost": 100.0,
             "match_type": "BROAD", "impressions": 500, "clicks": 20, "conversions": 0,
             "cost_micros": 100_000_000, "campaign_id": 22396777377},
        ]

        with (
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
            patch.object(fetcher, "fetch_campaign_performance",
                         new_callable=AsyncMock, return_value=[_CAMPAIGN_ROW]),
            patch.object(fetcher, "fetch_keyword_performance",
                         new_callable=AsyncMock, return_value=(kw_rows, 1)),  # ← tuple
            patch.object(fetcher, "fetch_call_data",
                         new_callable=AsyncMock, return_value={}),
            patch.object(fetcher, "fetch_crm_data",
                         new_callable=AsyncMock, return_value={}),
            patch.object(fetcher, "fetch_search_term_performance",
                         new_callable=AsyncMock, return_value=[]),
        ):
            result = self._run(
                fetcher.fetch_comprehensive_data(
                    campaign_ids=[22396777377],
                    start_date=START,
                    end_date=END,
                    metrics_focus=["performance", "keywords"],
                )
            )

        assert result["keyword_performance"] == kw_rows

    def test_keyword_fetch_returns_empty_list(self):
        """Empty list return (no data for the day) must produce empty keyword_performance."""
        fetcher = _make_fetcher()

        with (
            patch("app.llm.data_fetcher.cache_get", return_value=None),
            patch("app.llm.data_fetcher.cache_set"),
            patch.object(fetcher, "fetch_campaign_performance",
                         new_callable=AsyncMock, return_value=[_CAMPAIGN_ROW]),
            patch.object(fetcher, "fetch_keyword_performance",
                         new_callable=AsyncMock, return_value=[]),   # ← empty list
            patch.object(fetcher, "fetch_call_data",
                         new_callable=AsyncMock, return_value={}),
            patch.object(fetcher, "fetch_crm_data",
                         new_callable=AsyncMock, return_value={}),
            patch.object(fetcher, "fetch_search_term_performance",
                         new_callable=AsyncMock, return_value=[]),
        ):
            result = self._run(
                fetcher.fetch_comprehensive_data(
                    campaign_ids=[22396777377],
                    start_date=START,
                    end_date=END,
                    metrics_focus=["performance", "keywords"],
                )
            )

        assert result["keyword_performance"] == []
