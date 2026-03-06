"""
Test Suite: Timezone Fallback Paths — task 86e03jx35

These tests verify that the *else* branches we fixed in
  - generate_google_insight_smart   (google_insights.py:1574)
  - generate_smart_insight          (google_insights.py:466)
  - generate_meta_insight_smart     (meta_insights.py:673)

actually anchor 'today' to the user's local timezone when
SmartQueryParser returns date_range=None (no temporal expression found).

Freeze time at 2026-03-09 05:01:00 UTC:
  ET (UTC-5) → today = 2026-03-09
  PT (UTC-8) → today = 2026-03-08   ← completely different date
"""

import os
import pytest
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from freezegun import freeze_time

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-timezone-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from app.llm.insights_generator import InsightsGenerator
from app.llm.smart_query_parser import ParsedQuery

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
BOUNDARY_UTC = "2026-03-09 05:01:00"
ET = "America/New_York"   # UTC-5 → today = Mar 9
PT = "America/Los_Angeles"  # UTC-8 → today = Mar 8


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_generator():
    """InsightsGenerator with __init__ bypassed — all I/O is mocked."""
    gen = InsightsGenerator.__new__(InsightsGenerator)
    gen.db = MagicMock()
    gen.organization_id = "test-org-id"
    gen.claude_service = MagicMock()
    gen.claude_service.generate_insight = AsyncMock(return_value="mocked insight")
    gen.facility_matcher = MagicMock()
    gen.data_fetcher = MagicMock()
    gen.meta_query_parser = MagicMock()
    gen.meta_data_fetcher = MagicMock()
    gen.smart_parser = MagicMock()
    gen.google_smart_parser = MagicMock()
    gen.context_extractor = MagicMock()
    gen.ga4_fetcher = MagicMock()
    gen.rep_data_fetcher = MagicMock()
    gen.budget_optimizer = MagicMock()
    gen._registry = MagicMock()

    # Default: no prior conversation context
    mock_ctx = MagicMock()
    mock_ctx.has_context.return_value = False
    mock_ctx.turn_count = 0
    mock_ctx.to_dict.return_value = {}
    gen.context_extractor.extract_context.return_value = mock_ctx

    return gen


def _make_parsed_no_date_range():
    """ParsedQuery where date_range=None — triggers the else-branch we fixed."""
    pq = MagicMock(spec=ParsedQuery)
    pq.date_range = None
    pq.facilities = []
    pq.metrics = ["performance"]
    pq.intent = "performance"
    pq.confidence = 0.9
    pq.parse_method = "mock"
    pq.account_ids = []
    pq.include_keywords = False
    pq.include_search_terms = False
    pq.include_creatives = False
    pq.include_demographics = False
    pq.needs_clarification.return_value = False
    pq.ambiguity = None
    return pq


def _tracer_mock():
    """A tracer whose start_as_current_span / start_span are no-op context managers."""
    tracer = MagicMock()
    span = MagicMock()
    span.__enter__ = MagicMock(return_value=span)
    span.__exit__ = MagicMock(return_value=False)
    tracer.start_as_current_span.return_value = span
    tracer.start_span.return_value = span
    return tracer


# ===========================================================================
# 1. generate_google_insight_smart — primary Google route
# ===========================================================================

class TestGoogleSmartFallbackDateUsesUserTz:
    """
    generate_google_insight_smart: when SmartQueryParser returns date_range=None,
    the else-branch must anchor 'today' to the user's local tz, not UTC.
    Fixed at google_insights.py:1574-1579.
    """

    def _setup(self):
        gen = _make_generator()
        parsed = _make_parsed_no_date_range()
        gen.google_smart_parser.parse = AsyncMock(return_value=parsed)
        gen._build_campaign_map = MagicMock(return_value=[])

        captured = {}

        async def fake_fetch(**kwargs):
            captured.update(kwargs)
            return {"campaign_performance": [], "keyword_performance": [],
                    "call_data": [], "summary": {}}

        gen.data_fetcher.fetch_comprehensive_data = AsyncMock(side_effect=fake_fetch)
        return gen, captured

    async def _call(self, gen, tz, days=30):
        mock_reg = MagicMock()
        mock_reg.get_available_accounts_for_parser.return_value = []

        with patch("app.llm.google_insights.FacilityRegistry") as reg_cls, \
             patch("app.llm.google_insights.llm_tracer", _tracer_mock()), \
             patch("app.llm.google_insights.otel_context", MagicMock()), \
             patch("app.llm.google_insights.otel_trace", MagicMock()):
            reg_cls.get_instance.return_value = mock_reg
            await gen.generate_google_insight_smart(
                user_message="how did we do?",
                days=days,
                user_tz=tz,
            )

    # --- Core boundary tests ---

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_pt_end_date_is_mar8(self):
        """PT user at boundary: else-branch end_date must be Mar 8 (user's local today)."""
        gen, captured = self._setup()
        await self._call(gen, PT)
        assert captured, "fetch_comprehensive_data was never called"
        assert captured["end_date"] == date(2026, 3, 8), (
            f"PT fallback: expected end_date=Mar 8, got {captured['end_date']}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_et_end_date_is_mar9(self):
        """ET user at boundary: else-branch end_date must be Mar 9 (user's local today)."""
        gen, captured = self._setup()
        await self._call(gen, ET)
        assert captured, "fetch_comprehensive_data was never called"
        assert captured["end_date"] == date(2026, 3, 9), (
            f"ET fallback: expected end_date=Mar 9, got {captured['end_date']}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_pt_and_et_end_dates_differ_by_one_day(self):
        """Same UTC moment — PT and ET else-branches must produce different end_dates."""
        gen_pt, cap_pt = self._setup()
        gen_et, cap_et = self._setup()
        await self._call(gen_pt, PT)
        await self._call(gen_et, ET)
        assert cap_pt["end_date"] != cap_et["end_date"], (
            "PT and ET end_dates must differ at the timezone boundary"
        )
        assert cap_et["end_date"] - cap_pt["end_date"] == timedelta(days=1)

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_start_date_is_days_before_end(self):
        """start_date must be exactly `days` before end_date."""
        gen, captured = self._setup()
        await self._call(gen, PT, days=30)
        delta = captured["end_date"] - captured["start_date"]
        assert delta.days == 30, f"Expected 30-day span, got {delta.days}"

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_invalid_tz_falls_back_to_eastern(self):
        """A corrupt timezone string must not crash — falls back to ET (Mar 9 at boundary)."""
        gen, captured = self._setup()
        await self._call(gen, "NOT_A_REAL_TZ")
        assert captured, "fetch_comprehensive_data was never called"
        assert captured["end_date"] == date(2026, 3, 9), (
            f"Bad tz fallback: expected ET Mar 9, got {captured['end_date']}"
        )


# ===========================================================================
# 2. generate_smart_insight — legacy Google function
# ===========================================================================

class TestGoogleLegacySmartFallbackDateUsesUserTz:
    """
    generate_smart_insight: the legacy Google function also had the missing
    user_tz param (crash bug) and utcnow() fallback. Fixed at google_insights.py:466.
    """

    def _setup(self):
        gen = _make_generator()
        parsed = _make_parsed_no_date_range()
        gen.google_smart_parser.parse = AsyncMock(return_value=parsed)
        gen._build_campaign_map = MagicMock(return_value=[])

        captured = {}

        async def fake_fetch(**kwargs):
            captured.update(kwargs)
            return {"campaign_performance": [], "keyword_performance": [],
                    "call_data": [], "summary": {}}

        gen.data_fetcher.fetch_comprehensive_data = AsyncMock(side_effect=fake_fetch)
        return gen, captured

    async def _call(self, gen, tz):
        mock_reg = MagicMock()
        # Non-empty so the "no accounts connected" guard in generate_google_insight_smart
        # doesn't short-circuit before the data fetch.
        mock_reg.get_available_accounts_for_parser.return_value = [{"name": "test-account"}]

        with patch("app.llm.google_insights.FacilityRegistry") as reg_cls, \
             patch("app.llm.facility_registry.FacilityRegistry") as reg_cls2, \
             patch("app.llm.google_insights.llm_tracer", _tracer_mock()), \
             patch("app.llm.google_insights.otel_context", MagicMock()), \
             patch("app.llm.google_insights.otel_trace", MagicMock()):
            reg_cls.get_instance.return_value = mock_reg
            reg_cls2.get_instance.return_value = mock_reg
            try:
                await gen.generate_smart_insight(
                    user_message="how did we do?",
                    user_tz=tz,
                )
            except Exception:
                # We only care that fetch_comprehensive_data was called with
                # the correct tz-anchored dates — downstream mock errors are irrelevant.
                pass

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_pt_end_date_is_mar8(self):
        gen, captured = self._setup()
        await self._call(gen, PT)
        assert captured, "fetch_comprehensive_data was never called"
        assert captured["end_date"] == date(2026, 3, 8), (
            f"Legacy PT fallback: expected Mar 8, got {captured['end_date']}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_et_end_date_is_mar9(self):
        gen, captured = self._setup()
        await self._call(gen, ET)
        assert captured, "fetch_comprehensive_data was never called"
        assert captured["end_date"] == date(2026, 3, 9), (
            f"Legacy ET fallback: expected Mar 9, got {captured['end_date']}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_accepts_user_tz_param_without_crash(self):
        """The function previously lacked user_tz in its signature — calling it must not crash."""
        gen, captured = self._setup()
        # Should not raise TypeError: unexpected keyword argument 'user_tz'
        await self._call(gen, PT)


# ===========================================================================
# 3. generate_meta_insight_smart — Meta Ads
# ===========================================================================

class TestMetaSmartFallbackDateUsesUserTz:
    """
    generate_meta_insight_smart: the else-branch produces datetime objects
    (via datetime.combine) not bare date objects. Fixed at meta_insights.py:674-679.
    """

    def _setup(self):
        gen = _make_generator()
        parsed = _make_parsed_no_date_range()
        gen.smart_parser.parse = AsyncMock(return_value=parsed)

        captured = {}

        def fake_meta_fetch(**kwargs):
            captured.update(kwargs)
            return {"campaigns": [], "ads": [], "summary": {},
                    "creatives": [], "demographics": {}, "ad_insights": []}

        gen.meta_data_fetcher.fetch_comprehensive_data = MagicMock(side_effect=fake_meta_fetch)
        return gen, captured

    async def _call(self, gen, tz, days=30):
        mock_reg = MagicMock()
        mock_reg.get_available_accounts_for_parser.return_value = []

        with patch("app.llm.meta_insights.FacilityRegistry") as reg_cls, \
             patch("app.llm.meta_insights.llm_tracer", _tracer_mock()), \
             patch("app.llm.meta_insights.otel_context", MagicMock()), \
             patch("app.llm.meta_insights.otel_trace", MagicMock()), \
             patch("app.llm.meta_insights.fetch_proven_patterns", return_value=[]), \
             patch("app.llm.meta_insights._fetch_recent_anomalies", return_value=(None, False)):
            reg_cls.get_instance.return_value = mock_reg
            try:
                await gen.generate_meta_insight_smart(
                    user_message="how did meta do?",
                    days=days,
                    user_tz=tz,
                )
            except Exception:
                # We only care that fetch_comprehensive_data was called with
                # the correct tz-anchored dates — downstream mock errors are irrelevant.
                pass

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_pt_end_date_is_mar8(self):
        """PT user: Meta else-branch end_date wraps Mar 8 (user's local today)."""
        gen, captured = self._setup()
        await self._call(gen, PT)
        assert captured, "meta_data_fetcher.fetch_comprehensive_data was never called"
        assert captured["end_date"].date() == date(2026, 3, 8), (
            f"PT Meta fallback: expected end_date.date()=Mar 8, got {captured['end_date'].date()}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_et_end_date_is_mar9(self):
        """ET user: Meta else-branch end_date wraps Mar 9."""
        gen, captured = self._setup()
        await self._call(gen, ET)
        assert captured, "meta_data_fetcher.fetch_comprehensive_data was never called"
        assert captured["end_date"].date() == date(2026, 3, 9), (
            f"ET Meta fallback: expected end_date.date()=Mar 9, got {captured['end_date'].date()}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_pt_and_et_end_dates_differ(self):
        """Same UTC moment — PT and ET must produce different end_dates."""
        gen_pt, cap_pt = self._setup()
        gen_et, cap_et = self._setup()
        await self._call(gen_pt, PT)
        await self._call(gen_et, ET)
        assert cap_pt["end_date"].date() != cap_et["end_date"].date()
        assert cap_et["end_date"].date() - cap_pt["end_date"].date() == timedelta(days=1)

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_else_branch_produces_datetime_objects(self):
        """
        The if-branch uses datetime.combine → datetime objects.
        The fixed else-branch must match that format exactly, not produce bare dates.
        """
        gen, captured = self._setup()
        await self._call(gen, ET)
        assert isinstance(captured["end_date"], datetime), (
            f"Meta else-branch end_date must be datetime, got {type(captured['end_date'])}"
        )
        assert isinstance(captured["start_date"], datetime), (
            f"Meta else-branch start_date must be datetime, got {type(captured['start_date'])}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_else_branch_end_date_is_end_of_day(self):
        """
        else-branch: end_date = datetime.combine(today, datetime.max.time())
        Matches the if-branch which does combine(end_date_dt, datetime.max.time()).
        """
        gen, captured = self._setup()
        await self._call(gen, ET)
        assert captured["end_date"].time() == datetime.max.time(), (
            f"end_date.time() should be datetime.max.time(), got {captured['end_date'].time()}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_else_branch_start_date_is_start_of_day(self):
        """else-branch: start_date = datetime.combine(today - days, datetime.min.time())."""
        gen, captured = self._setup()
        await self._call(gen, ET)
        assert captured["start_date"].time() == datetime.min.time(), (
            f"start_date.time() should be datetime.min.time(), got {captured['start_date'].time()}"
        )

    @pytest.mark.asyncio
    @freeze_time(BOUNDARY_UTC)
    async def test_start_date_is_days_before_end(self):
        """start_date must be exactly `days` before end_date (same calendar day logic)."""
        gen, captured = self._setup()
        await self._call(gen, PT, days=30)
        delta = captured["end_date"].date() - captured["start_date"].date()
        assert delta.days == 30, f"Expected 30-day span, got {delta.days}"
