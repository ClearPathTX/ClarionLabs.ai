"""
Tests: CrossPlatformInsightsMixin — parallel data fetching (task 86e00zeew)

Covers:
  _run_meta_in_thread
    - creates a fresh session (never uses self.meta_data_fetcher.db)
    - activates RLS when org_id ContextVar is set
    - skips RLS when org_id is None
    - always closes the session (even on exception)
    - never touches self.meta_data_fetcher (the shared-session instance)

  generate_cross_platform_insight — section 4 (main fetch)
    - both platforms fetched on a standard query
    - Meta and Google fire concurrently (neither waits for the other to start)
    - Meta returns None when facility match yields no IDs; Google still runs

  generate_cross_platform_insight — section 4b (funnel)
    - funnel fetched for both platforms in parallel when funnel keyword present
    - Google funnel error does not kill Meta funnel (return_exceptions=True)
    - Meta funnel error does not kill Google funnel

  generate_cross_platform_insight — section 4c (budget optimization)
    - when budget keyword present and funnels not yet fetched, both are re-fetched in parallel

Note: full_funnel and budget_optimization are placed in context_data sent to Claude,
not in the top-level return dict. Tests assert on generate_insight.call_args accordingly.
"""
import asyncio
import os

# Must be set before any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-cross-platform-parallel-tests-32chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.llm.cross_platform_insights import CrossPlatformInsightsMixin
from app.db.session import _current_org_id as _org_id_var


# ---------------------------------------------------------------------------
# Minimal concrete class satisfying the mixin's self.* expectations
# ---------------------------------------------------------------------------
class _Subject(CrossPlatformInsightsMixin):
    def __init__(self):
        self.data_fetcher = MagicMock()
        self.meta_data_fetcher = MagicMock()
        self.claude_service = MagicMock()
        self.facility_matcher = MagicMock()
        self.budget_optimizer = MagicMock()
        self._registry = MagicMock()


_GOOGLE_DATA = {
    "campaign_performance": [{"id": 1}],
    "summary": {
        "total_cost": 5000, "total_conversions": 10,
        "total_impressions": 100_000, "total_clicks": 500,
        "overall_cpa": 500, "overall_ctr": 0.5, "overall_roas": 2.0,
    },
}
_META_DATA = {
    "campaigns": [{"id": "meta_1"}],
    "summary": {
        "total_spend": 3000, "total_leads": 20,
        "total_impressions": 50_000, "total_clicks": 300,
        "total_reach": 25_000, "overall_cpl": 150,
        "overall_ctr": 0.6, "overall_cpm": 60, "overall_frequency": 2.0,
    },
}
_GOOGLE_FUNNEL = {"stages": [{"name": "click", "count": 500}]}
_META_FUNNEL = {"stages": [{"name": "lead", "count": 20}]}


def _make_subject() -> _Subject:
    s = _Subject()
    s._registry.find_facilities_in_text.return_value = []
    s.facility_matcher.match_meta_accounts.return_value = []
    s.facility_matcher.match_facilities.return_value = []
    s.data_fetcher.fetch_comprehensive_data = AsyncMock(return_value=_GOOGLE_DATA)
    s.data_fetcher.fetch_full_funnel = AsyncMock(return_value=_GOOGLE_FUNNEL)
    s.claude_service.generate_insight = AsyncMock(return_value="Insight text")
    s.budget_optimizer.recommend_allocation.return_value = {"google_pct": 60, "meta_pct": 40}
    return s


def _claude_context(s: _Subject) -> dict:
    """Return the context_data dict that was passed to generate_insight."""
    return s.claude_service.generate_insight.call_args.kwargs["context_data"]


# ---------------------------------------------------------------------------
# _run_meta_in_thread
# ---------------------------------------------------------------------------
class TestRunMetaInThread:

    async def test_creates_fresh_session_not_shared_session(self):
        """A brand-new SessionLocal() is created; self.meta_data_fetcher is never touched."""
        s = _make_subject()
        mock_db = MagicMock()
        mock_fetcher = MagicMock()
        mock_fetcher.my_method.return_value = {"ok": True}

        with patch("app.llm.cross_platform_insights.SessionLocal", return_value=mock_db) as mock_sl, \
             patch("app.llm.cross_platform_insights.MetaDataFetcher", return_value=mock_fetcher), \
             patch("app.llm.cross_platform_insights.activate_rls"):

            result = await s._run_meta_in_thread("my_method", key="val")

        mock_sl.assert_called_once()
        mock_fetcher.my_method.assert_called_once_with(key="val")
        assert result == {"ok": True}
        # The shared-session fetcher must never be called
        s.meta_data_fetcher.my_method.assert_not_called()

    async def test_fresh_fetcher_receives_fresh_db(self):
        """MetaDataFetcher is constructed with the new session, not self.meta_data_fetcher.db."""
        s = _make_subject()
        mock_db = MagicMock()
        mock_fetcher = MagicMock()
        mock_fetcher.m.return_value = {}

        with patch("app.llm.cross_platform_insights.SessionLocal", return_value=mock_db), \
             patch("app.llm.cross_platform_insights.MetaDataFetcher", return_value=mock_fetcher) as mock_cls, \
             patch("app.llm.cross_platform_insights.activate_rls"):

            await s._run_meta_in_thread("m")

        mock_cls.assert_called_once_with(mock_db)

    async def test_activates_rls_when_org_id_set(self):
        """activate_rls is called with the correct org_id on the fresh session."""
        s = _make_subject()
        mock_db = MagicMock()
        mock_fetcher = MagicMock()
        mock_fetcher.m.return_value = {}

        token = _org_id_var.set("org-abc-123")
        try:
            with patch("app.llm.cross_platform_insights.SessionLocal", return_value=mock_db), \
                 patch("app.llm.cross_platform_insights.MetaDataFetcher", return_value=mock_fetcher), \
                 patch("app.llm.cross_platform_insights.activate_rls") as mock_rls:

                await s._run_meta_in_thread("m")

            mock_rls.assert_called_once_with(mock_db, "org-abc-123")
        finally:
            _org_id_var.reset(token)

    async def test_skips_rls_when_no_org_id(self):
        """activate_rls is NOT called when the ContextVar is None (internal/admin calls)."""
        s = _make_subject()
        mock_fetcher = MagicMock()
        mock_fetcher.m.return_value = {}

        token = _org_id_var.set(None)
        try:
            with patch("app.llm.cross_platform_insights.SessionLocal", return_value=MagicMock()), \
                 patch("app.llm.cross_platform_insights.MetaDataFetcher", return_value=mock_fetcher), \
                 patch("app.llm.cross_platform_insights.activate_rls") as mock_rls:

                await s._run_meta_in_thread("m")

            mock_rls.assert_not_called()
        finally:
            _org_id_var.reset(token)

    async def test_session_closed_even_on_method_exception(self):
        """Session.close() is called in finally — no connection leaks on errors."""
        s = _make_subject()
        mock_db = MagicMock()
        mock_fetcher = MagicMock()
        mock_fetcher.boom.side_effect = RuntimeError("something broke")

        with patch("app.llm.cross_platform_insights.SessionLocal", return_value=mock_db), \
             patch("app.llm.cross_platform_insights.MetaDataFetcher", return_value=mock_fetcher), \
             patch("app.llm.cross_platform_insights.activate_rls"):

            with pytest.raises(RuntimeError, match="something broke"):
                await s._run_meta_in_thread("boom")

        mock_db.close.assert_called_once()

    async def test_session_closed_on_happy_path(self):
        """Session.close() is also called when everything succeeds."""
        s = _make_subject()
        mock_db = MagicMock()
        mock_fetcher = MagicMock()
        mock_fetcher.m.return_value = {}

        with patch("app.llm.cross_platform_insights.SessionLocal", return_value=mock_db), \
             patch("app.llm.cross_platform_insights.MetaDataFetcher", return_value=mock_fetcher), \
             patch("app.llm.cross_platform_insights.activate_rls"):

            await s._run_meta_in_thread("m")

        mock_db.close.assert_called_once()


# ---------------------------------------------------------------------------
# Section 4: main parallel comprehensive fetch
# ---------------------------------------------------------------------------
class TestMainParallelFetch:

    async def test_both_platforms_fetched_and_present_in_response(self):
        """Both Meta and Google data are fetched and reflected in the response summary."""
        s = _make_subject()

        with patch.object(s, "_run_meta_in_thread", new_callable=AsyncMock, return_value=_META_DATA):
            result = await s.generate_cross_platform_insight(
                user_message="Compare performance across all platforms", days=30
            )

        s.data_fetcher.fetch_comprehensive_data.assert_called_once()
        assert result["data_summary"]["platforms_compared"]["google"]["available"] is True
        assert result["data_summary"]["platforms_compared"]["meta"]["available"] is True

    async def test_meta_and_google_start_before_either_finishes(self):
        """
        True parallelism check using an asyncio.Event barrier.

        Flow with asyncio.gather (cooperative multitasking):
          1. gather schedules both tasks
          2. _fetch_meta starts → appends meta_start → hits `await asyncio.sleep(0)` → yields
          3. _fetch_google starts → appends google_start → hits `await barrier.wait()` → suspends
          4. _fetch_meta resumes → sets barrier → appends meta_end → returns
          5. _fetch_google unblocks → appends google_end → returns

        If the fetches were sequential this would deadlock: Google would never get to set
        the barrier while Meta is blocked waiting.
        """
        s = _make_subject()
        order = []
        barrier = asyncio.Event()

        async def google_fetch(**kwargs):
            order.append("google_start")
            await barrier.wait()        # suspends until Meta sets it
            order.append("google_end")
            return _GOOGLE_DATA

        async def meta_fetch(method_name, **kwargs):
            order.append("meta_start")
            await asyncio.sleep(0)      # yield so Google can reach its await
            barrier.set()
            order.append("meta_end")
            return _META_DATA

        s.data_fetcher.fetch_comprehensive_data = google_fetch
        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="Compare Google vs Meta", days=7
            )

        assert order.index("google_start") < order.index("meta_end"), \
            f"Expected interleaving but got: {order}"
        assert order.index("meta_start") < order.index("google_end"), \
            f"Expected interleaving but got: {order}"

    async def test_meta_skipped_when_facility_matched_but_no_meta_ids(self):
        """
        When a facility is detected but no Meta accounts match it,
        meta_data is None and Google still succeeds.
        """
        s = _make_subject()
        s._registry.find_facilities_in_text.return_value = ["Unknown Facility"]
        s.facility_matcher.match_meta_accounts.return_value = []
        s.facility_matcher.match_facilities.return_value = []

        meta_calls = []

        async def meta_fetch(method_name, **kwargs):
            meta_calls.append(method_name)
            return _META_DATA

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            result = await s.generate_cross_platform_insight(
                user_message="How is Unknown Facility performing?", days=30
            )

        assert meta_calls == [], "Meta thread should not be called when no IDs matched"
        assert result["data_summary"]["platforms_compared"]["meta"]["available"] is False
        assert result["data_summary"]["platforms_compared"]["google"]["available"] is True

    async def test_meta_fetched_when_no_facility_filter(self):
        """When no facility is specified (fetch-all), Meta IS fetched."""
        s = _make_subject()
        s._registry.find_facilities_in_text.return_value = []

        meta_calls = []

        async def meta_fetch(method_name, **kwargs):
            meta_calls.append(method_name)
            return _META_DATA

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="How are all our campaigns doing?", days=30
            )

        assert "fetch_comprehensive_data" in meta_calls


# ---------------------------------------------------------------------------
# Section 4b: funnel parallel fetch
# ---------------------------------------------------------------------------
class TestFunnelParallelFetch:

    async def test_both_funnels_fetched_when_funnel_keyword_present(self):
        """'funnel' keyword triggers parallel funnel fetches; both end up in context_data."""
        s = _make_subject()
        meta_calls = []

        async def meta_fetch(method_name, **kwargs):
            meta_calls.append(method_name)
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="Show me the full funnel", days=30
            )

        assert "fetch_full_funnel" in meta_calls
        s.data_fetcher.fetch_full_funnel.assert_called_once()
        ctx = _claude_context(s)
        assert ctx.get("full_funnel", {}).get("meta") == _META_FUNNEL
        assert ctx.get("full_funnel", {}).get("google") == _GOOGLE_FUNNEL

    async def test_other_funnel_keywords_trigger_fetch(self):
        """Keywords like 'pipeline', 'attribution', 'stages' also trigger funnel fetch."""
        for keyword in ("pipeline", "attribution", "stages", "cost per admit"):
            s = _make_subject()
            meta_calls = []

            async def meta_fetch(method_name, **kwargs):
                meta_calls.append(method_name)
                return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

            with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
                await s.generate_cross_platform_insight(
                    user_message=f"What does the {keyword} look like?", days=30
                )

            assert "fetch_full_funnel" in meta_calls, \
                f"funnel not fetched for keyword '{keyword}'"

    async def test_google_funnel_error_does_not_kill_meta_funnel(self):
        """Google funnel failure is caught; Meta funnel still makes it into context_data."""
        s = _make_subject()
        s.data_fetcher.fetch_full_funnel = AsyncMock(
            side_effect=RuntimeError("Google funnel timeout")
        )

        async def meta_fetch(method_name, **kwargs):
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="Show the full funnel breakdown", days=30
            )

        ctx = _claude_context(s)
        assert ctx["full_funnel"]["meta"] == _META_FUNNEL
        assert "google" not in ctx["full_funnel"]

    async def test_meta_funnel_error_does_not_kill_google_funnel(self):
        """Meta funnel failure is caught; Google funnel still makes it into context_data."""
        s = _make_subject()

        async def meta_fetch(method_name, **kwargs):
            if method_name == "fetch_comprehensive_data":
                return _META_DATA
            raise RuntimeError("Meta funnel DB error")

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="Walk me through the funnel stages", days=30
            )

        ctx = _claude_context(s)
        assert ctx["full_funnel"]["google"] == _GOOGLE_FUNNEL
        assert "meta" not in ctx["full_funnel"]

    async def test_no_funnel_data_when_no_funnel_keyword(self):
        """Without a funnel keyword the funnel fetchers are never called."""
        s = _make_subject()

        async def meta_fetch(method_name, **kwargs):
            return _META_DATA

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            # Deliberately avoid budget keywords ("split", "allocat", etc.) too
            await s.generate_cross_platform_insight(
                user_message="How did Google and Meta perform this month?", days=30
            )

        s.data_fetcher.fetch_full_funnel.assert_not_called()
        ctx = _claude_context(s)
        assert "full_funnel" not in ctx


# ---------------------------------------------------------------------------
# Section 4c: budget optimization funnel re-fetch
# ---------------------------------------------------------------------------
class TestBudgetOptimizationFetch:

    async def test_budget_recommendation_passed_to_claude(self):
        """'budget' keyword triggers optimization; result appears in context_data for Claude."""
        s = _make_subject()

        async def meta_fetch(method_name, **kwargs):
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="How should we split the budget between platforms?", days=30
            )

        ctx = _claude_context(s)
        assert ctx.get("budget_optimization") == {"google_pct": 60, "meta_pct": 40}

    async def test_funnels_fetched_in_parallel_for_budget_when_not_already_cached(self):
        """
        When budget keyword is present but no funnel keyword, funnels are fetched
        fresh in section 4c — both fetchers are called.
        """
        s = _make_subject()
        meta_calls = []

        async def meta_fetch(method_name, **kwargs):
            meta_calls.append(method_name)
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="How should we allocate spend?", days=30
            )

        assert "fetch_full_funnel" in meta_calls
        s.data_fetcher.fetch_full_funnel.assert_called_once()

    async def test_budget_error_does_not_crash_response(self):
        """A budget optimization failure is swallowed; the rest of the response is intact."""
        s = _make_subject()
        s.budget_optimizer.recommend_allocation.side_effect = RuntimeError("optimizer failed")

        async def meta_fetch(method_name, **kwargs):
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            result = await s.generate_cross_platform_insight(
                user_message="Reallocate budget across platforms", days=30
            )

        assert "response" in result
        ctx = _claude_context(s)
        assert "budget_optimization" not in ctx

    async def test_funnels_not_re_fetched_when_cached_from_4b(self):
        """
        When a query has both funnel AND budget keywords, 4b fetches the funnels and
        4c must reuse them — fetch_full_funnel is called exactly once per platform.
        """
        s = _make_subject()
        meta_calls = []

        async def meta_fetch(method_name, **kwargs):
            meta_calls.append(method_name)
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="Show the full funnel and how should we allocate the budget?",
                days=30,
            )

        assert meta_calls.count("fetch_full_funnel") == 1, \
            "Meta funnel re-fetched in 4c even though 4b already cached it"
        s.data_fetcher.fetch_full_funnel.assert_called_once()

    async def test_budget_none_recommendation_absent_from_context(self):
        """When recommend_allocation returns None, budget_optimization is not in context_data."""
        s = _make_subject()
        s.budget_optimizer.recommend_allocation.return_value = None

        async def meta_fetch(method_name, **kwargs):
            return _META_DATA if method_name == "fetch_comprehensive_data" else _META_FUNNEL

        with patch.object(s, "_run_meta_in_thread", side_effect=meta_fetch):
            await s.generate_cross_platform_insight(
                user_message="How should we allocate the budget?", days=30
            )

        ctx = _claude_context(s)
        assert "budget_optimization" not in ctx


# ---------------------------------------------------------------------------
# Response shape and parameter forwarding
# ---------------------------------------------------------------------------
class TestResponseShape:

    async def test_top_level_keys_always_present(self):
        """Return dict always contains response, data_summary, attribution_disclaimer, timestamp."""
        s = _make_subject()
        with patch.object(s, "_run_meta_in_thread", new_callable=AsyncMock, return_value=_META_DATA):
            result = await s.generate_cross_platform_insight(
                user_message="How are we doing?", days=30
            )
        assert "response" in result
        assert "data_summary" in result
        assert "attribution_disclaimer" in result
        assert "timestamp" in result

    async def test_data_summary_includes_time_period_and_comparison(self):
        """data_summary carries time_period_days and comparison_summary."""
        s = _make_subject()
        with patch.object(s, "_run_meta_in_thread", new_callable=AsyncMock, return_value=_META_DATA):
            result = await s.generate_cross_platform_insight(
                user_message="Compare platforms", days=14
            )
        ds = result["data_summary"]
        assert ds["time_period_days"] == 14
        assert "comparison_summary" in ds
        assert "platforms_compared" in ds

    async def test_conversation_history_forwarded_to_claude(self):
        """conversation_history param reaches generate_insight kwargs."""
        s = _make_subject()
        history = [{"role": "user", "content": "what about last week?"}]
        with patch.object(s, "_run_meta_in_thread", new_callable=AsyncMock, return_value=_META_DATA):
            await s.generate_cross_platform_insight(
                user_message="Continue the analysis", days=30,
                conversation_history=history,
            )
        assert s.claude_service.generate_insight.call_args.kwargs["conversation_history"] == history

    async def test_user_id_forwarded_to_claude(self):
        """user_id param reaches generate_insight kwargs for quota tracking."""
        s = _make_subject()
        with patch.object(s, "_run_meta_in_thread", new_callable=AsyncMock, return_value=_META_DATA):
            await s.generate_cross_platform_insight(
                user_message="Question", days=30, user_id=99
            )
        assert s.claude_service.generate_insight.call_args.kwargs["user_id"] == 99

    async def test_claude_exception_propagates(self):
        """When claude_service.generate_insight raises, the error is re-raised (not swallowed)."""
        s = _make_subject()
        s.claude_service.generate_insight = AsyncMock(side_effect=RuntimeError("Claude unavailable"))
        with patch.object(s, "_run_meta_in_thread", new_callable=AsyncMock, return_value=_META_DATA):
            with pytest.raises(RuntimeError, match="Claude unavailable"):
                await s.generate_cross_platform_insight(
                    user_message="Compare platforms", days=30
                )


# ---------------------------------------------------------------------------
# _build_cross_platform_comparison — pure-logic unit tests (no mocks needed)
# ---------------------------------------------------------------------------
class TestComparisonBuilder:

    def test_both_platforms_spend_allocation_percentages(self):
        """Spend allocation percentages are correctly proportioned between platforms."""
        s = _make_subject()
        result = s._build_cross_platform_comparison(
            meta_data=_META_DATA, google_data=_GOOGLE_DATA, days=30
        )
        alloc = result["unified_metrics"]["spend_allocation"]
        # Meta: 3000, Google: 5000, Total: 8000
        assert alloc["meta_percent"] == 37.5
        assert alloc["google_percent"] == 62.5

    def test_both_platforms_action_allocation_percentages(self):
        """Action allocation uses Meta leads + Google conversions as the denominator."""
        s = _make_subject()
        result = s._build_cross_platform_comparison(
            meta_data=_META_DATA, google_data=_GOOGLE_DATA, days=30
        )
        alloc = result["unified_metrics"]["action_allocation"]
        # Meta leads: 20, Google conversions: 10, Total: 30
        assert alloc["meta_percent"] == round(20 / 30 * 100, 1)
        assert alloc["google_percent"] == round(10 / 30 * 100, 1)

    def test_both_platforms_cpl_cpa_comparison(self):
        """CPL/CPA comparison direction and magnitude are computed correctly."""
        s = _make_subject()
        result = s._build_cross_platform_comparison(
            meta_data=_META_DATA, google_data=_GOOGLE_DATA, days=30
        )
        cmp = result["performance_indicators"]["cpl_cpa_comparison"]
        assert cmp["meta_cpl"] == 150
        assert cmp["google_cpa"] == 500
        # (150 - 500) / 500 * 100 = -70.0
        assert cmp["difference_percent"] == -70.0

    def test_both_platforms_ctr_comparison_present(self):
        """CTR comparison is always built when both platforms have data."""
        s = _make_subject()
        result = s._build_cross_platform_comparison(
            meta_data=_META_DATA, google_data=_GOOGLE_DATA, days=30
        )
        ctr = result["performance_indicators"]["ctr_comparison"]
        assert ctr["meta_ctr"] == 0.6
        assert ctr["google_ctr"] == 0.5

    def test_only_meta_no_unified_metrics(self):
        """When only Meta is present, unified_metrics is empty and google_summary is None."""
        s = _make_subject()
        result = s._build_cross_platform_comparison(
            meta_data=_META_DATA, google_data=None, days=30
        )
        assert result["unified_metrics"] == {}
        assert result["meta_summary"] is not None
        assert result["google_summary"] is None
        assert "Meta (Facebook/Instagram)" in result["platforms_available"]
        assert "Google Ads" not in result["platforms_available"]

    def test_only_google_no_unified_metrics(self):
        """When only Google is present, unified_metrics is empty and meta_summary is None."""
        s = _make_subject()
        result = s._build_cross_platform_comparison(
            meta_data=None, google_data=_GOOGLE_DATA, days=30
        )
        assert result["unified_metrics"] == {}
        assert result["google_summary"] is not None
        assert result["meta_summary"] is None
        assert "Google Ads" in result["platforms_available"]
        assert "Meta (Facebook/Instagram)" not in result["platforms_available"]

    def test_zero_total_spend_no_division_error(self):
        """Zero combined spend yields 0% allocations without ZeroDivisionError."""
        s = _make_subject()
        zero_meta = {
            "campaigns": [],
            "summary": {
                "total_spend": 0, "total_leads": 5, "overall_cpl": None,
                "overall_ctr": 0, "overall_cpm": 0, "overall_frequency": 0,
                "total_impressions": 0, "total_clicks": 0, "total_reach": 0,
            },
        }
        zero_google = {
            "campaign_performance": [],
            "summary": {
                "total_cost": 0, "total_conversions": 3, "overall_cpa": None,
                "overall_ctr": 0, "overall_roas": 0,
                "total_impressions": 0, "total_clicks": 0,
            },
        }
        result = s._build_cross_platform_comparison(
            meta_data=zero_meta, google_data=zero_google, days=30
        )
        assert result["unified_metrics"]["spend_allocation"]["meta_percent"] == 0
        assert result["unified_metrics"]["spend_allocation"]["google_percent"] == 0

    def test_zero_total_actions_no_division_error(self):
        """Zero combined leads/conversions yields 0% allocations without ZeroDivisionError."""
        s = _make_subject()
        no_action_meta = {
            "campaigns": [],
            "summary": {
                "total_spend": 1000, "total_leads": 0, "overall_cpl": None,
                "overall_ctr": 0, "overall_cpm": 10, "overall_frequency": 1,
                "total_impressions": 50_000, "total_clicks": 100, "total_reach": 30_000,
            },
        }
        no_action_google = {
            "campaign_performance": [],
            "summary": {
                "total_cost": 1000, "total_conversions": 0, "overall_cpa": None,
                "overall_ctr": 0, "overall_roas": 0,
                "total_impressions": 60_000, "total_clicks": 120,
            },
        }
        result = s._build_cross_platform_comparison(
            meta_data=no_action_meta, google_data=no_action_google, days=30
        )
        assert result["unified_metrics"]["action_allocation"]["meta_percent"] == 0
        assert result["unified_metrics"]["action_allocation"]["google_percent"] == 0
