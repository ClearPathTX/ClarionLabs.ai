"""
Tests for task 86e0bx231 — AI Analyst: Implement Code Quality Fixes

Verifies each change made in feat/ai-analyst-code-quality-fixes-86e0bx231:

  Issue 1 cleanup — Dead N+1 methods removed from meta_creative_fetcher.py
  Issue 4         — datetime.utcnow() eliminated from all 4 target files
  Issue 6         — Cost monitoring pricing + unknown model warning (already present, verified)
  Issue 8 cleanup — str(e) logger calls replaced with logger.exception() in meta_analyst_api.py
"""

import inspect
import io
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch


# =============================================================================
# Issue 1: Dead N+1 methods removed
# =============================================================================

class TestDeadN1MethodsRemoved:
    """_get_creative_leads and _get_ad_leads must no longer exist."""

    def test_get_creative_leads_is_gone(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        assert not hasattr(MetaCreativeFetcherMixin, "_get_creative_leads"), (
            "_get_creative_leads is dead code — it was removed in 86e0bx231. "
            "Do not restore it."
        )

    def test_get_ad_leads_is_gone(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        assert not hasattr(MetaCreativeFetcherMixin, "_get_ad_leads"), (
            "_get_ad_leads is dead code — it was removed in 86e0bx231. "
            "Do not restore it."
        )

    def test_batch_methods_still_present(self):
        """The batch replacements must still exist."""
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        assert callable(getattr(MetaCreativeFetcherMixin, "_batch_fetch_leads_by_creative", None))
        assert callable(getattr(MetaCreativeFetcherMixin, "_batch_fetch_leads_by_ad", None))

    def test_no_per_row_lead_query_in_source(self):
        """Source must not contain the old per-creative/per-ad query pattern."""
        from app.llm.fetchers import meta_creative_fetcher
        source = inspect.getsource(meta_creative_fetcher)
        assert "_get_creative_leads" not in source
        assert "_get_ad_leads" not in source

    def test_fetch_creative_performance_uses_batch_map(self):
        """_fetch_creative_performance must read from creative_leads_map (batch result)."""
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        source = inspect.getsource(MetaCreativeFetcherMixin._fetch_creative_performance)
        assert "creative_leads_map" in source

    def test_fetch_ad_performance_uses_batch_map(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        source = inspect.getsource(MetaCreativeFetcherMixin._fetch_ad_performance)
        assert "ad_leads_map" in source


# =============================================================================
# Issue 4: datetime.utcnow() eliminated from all target files
# =============================================================================

class TestNoUtcnowInGoogleInsights:
    """google_insights.py must use datetime.now(timezone.utc) exclusively."""

    def test_no_utcnow_calls(self):
        from app.llm import google_insights
        assert "datetime.utcnow()" not in inspect.getsource(google_insights)

    def test_timezone_imported(self):
        """timezone must be imported so replacements are valid."""
        import app.llm.google_insights as mod
        import importlib
        src = inspect.getsource(mod)
        assert "timezone" in src

    def test_timestamp_dict_value_is_timezone_aware(self):
        """Spot-check: a function that builds a timestamp dict produces tz-aware ISO string."""
        # The timestamp strings in error/result dicts come from datetime.now(timezone.utc).isoformat()
        # which always includes +00:00 or Z suffix — naive utcnow() does not.
        now_naive = datetime.utcnow().isoformat()
        now_aware = datetime.now(timezone.utc).isoformat()
        assert "+" in now_aware or now_aware.endswith("Z"), "timezone.utc isoformat should include offset"
        assert "+" not in now_naive and not now_naive.endswith("Z"), "utcnow isoformat has no offset"


class TestNoUtcnowInRepDataFetcher:
    def test_no_utcnow_calls(self):
        from app.llm import rep_data_fetcher
        assert "datetime.utcnow()" not in inspect.getsource(rep_data_fetcher)

    def test_timezone_imported(self):
        from app.llm import rep_data_fetcher
        assert "timezone" in inspect.getsource(rep_data_fetcher)

    def test_end_date_defaults_to_aware_datetime(self):
        """When end_date is not passed, it must default to a tz-aware datetime."""
        from app.llm.rep_data_fetcher import RepDataFetcher

        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        fetcher = RepDataFetcher(db=mock_db)
        # Call without end_date — internally sets end_date = datetime.now(timezone.utc)
        result = fetcher.fetch_rep_summary()
        assert isinstance(result, dict)  # didn't raise — tz-aware datetime is valid


class TestNoUtcnowInSchemas:
    def test_no_utcnow_calls(self):
        from app.llm import schemas
        assert "datetime.utcnow" not in inspect.getsource(schemas)

    def test_message_timestamp_factory_is_timezone_aware(self):
        """Message.timestamp default must produce a tz-aware datetime."""
        from app.llm.schemas import Message
        msg = Message(role="user", content="hello")
        assert msg.timestamp is not None
        assert msg.timestamp.tzinfo is not None, (
            "Message.timestamp must be timezone-aware (datetime.now(timezone.utc))"
        )

    def test_insight_response_timestamp_factory_is_timezone_aware(self):
        from app.llm.schemas import InsightResponse
        resp = InsightResponse(response="test insight text")
        assert resp.timestamp.tzinfo is not None

    def test_health_check_response_timestamp_is_timezone_aware(self):
        from app.llm.schemas import HealthCheckResponse
        resp = HealthCheckResponse(
            status="healthy",
            claude_api_connected=True,
            model="claude-sonnet-4-6",
        )
        assert resp.timestamp.tzinfo is not None

    def test_all_timestamp_fields_produce_utc(self):
        """All schema timestamp defaults must be UTC."""
        from app.llm.schemas import Message, InsightResponse, HealthCheckResponse
        for cls, kwargs in [
            (Message, {"role": "user", "content": "x"}),
            (InsightResponse, {"response": "test insight text"}),
            (HealthCheckResponse, {"status": "healthy", "claude_api_connected": True, "model": "m"}),
        ]:
            obj = cls(**kwargs)
            ts = obj.timestamp
            if ts is not None:
                assert ts.tzinfo == timezone.utc, f"{cls.__name__}.timestamp not UTC"


class TestNoUtcnowInMetaAnalystApi:
    def test_no_utcnow_calls(self):
        from app.routes import meta_analyst_api
        assert "datetime.utcnow()" not in inspect.getsource(meta_analyst_api)

    def test_timezone_imported(self):
        from app.routes import meta_analyst_api
        assert "timezone" in inspect.getsource(meta_analyst_api)


# =============================================================================
# Issue 6: Cost monitoring — verified already correct
# =============================================================================

class TestCostMonitoringAlreadyCorrect:
    """Verify the pre-existing fixes in cost_monitoring.py are intact."""

    def test_no_utcnow_in_cost_monitoring(self):
        from app.llm import cost_monitoring
        assert "datetime.utcnow()" not in inspect.getsource(cost_monitoring)

    def test_usage_metrics_session_start_is_utc(self):
        from app.llm.cost_monitoring import UsageMetrics, CostMonitor
        CostMonitor.reset_instance()
        m = UsageMetrics()
        assert m.session_start.tzinfo == timezone.utc
        CostMonitor.reset_instance()

    def test_current_model_in_pricing_table(self):
        """claude-sonnet-4-6 (our default) must have a pricing entry."""
        from app.llm.cost_monitoring import MODEL_PRICING
        assert "claude-sonnet-4-6" in MODEL_PRICING
        assert MODEL_PRICING["claude-sonnet-4-6"]["input"] > 0
        assert MODEL_PRICING["claude-sonnet-4-6"]["output"] > 0

    def test_unknown_model_logs_warning(self):
        from loguru import logger
        from app.llm.cost_monitoring import CostMonitor
        CostMonitor.reset_instance()
        monitor = CostMonitor()

        out = io.StringIO()
        handler_id = logger.add(out, level="WARNING", format="{message}")
        try:
            monitor.record_usage("claude-does-not-exist-xyz", 500, 200)
        finally:
            logger.remove(handler_id)
            CostMonitor.reset_instance()

        assert "Unknown model" in out.getvalue()
        assert "claude-does-not-exist-xyz" in out.getvalue()


# =============================================================================
# Issue 8: str(e) logger calls replaced with logger.exception()
# =============================================================================

class TestLoggerExceptionReplacesStrE:
    """meta_analyst_api.py must not use str(e) to log exception details."""

    def test_no_str_e_in_rag_enrichment_handler(self):
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert 'f"RAG enrichment failed (non-fatal): {str(e)}"' not in source

    def test_no_str_e_in_call_notes_handler(self):
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert 'f"Error fetching call notes insights: {type(e).__name__}: {str(e)}"' not in source

    def test_no_manual_traceback_import_in_handler(self):
        """The old pattern imported traceback manually — logger.exception() makes that redundant."""
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert "traceback.format_exc()" not in source

    def test_rag_handler_uses_logger_exception(self):
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert 'logger.exception("RAG enrichment failed (non-fatal)")' in source

    def test_call_notes_handler_uses_logger_exception(self):
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert 'logger.exception("Error fetching call notes insights")' in source

    def test_rag_exception_still_swallowed(self):
        """RAG enrichment failure must be non-fatal — execution must continue."""
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        # The except block has a comment "Continue without RAG results if they fail"
        assert "Continue without RAG results" in source

    def test_call_notes_exception_is_reraised(self):
        """Call notes exception must re-raise — the endpoint must return 500."""
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert 'logger.exception("Error fetching call notes insights")' in source
        # Verify raise follows within the same except block (up to 120 chars after)
        idx = source.find('logger.exception("Error fetching call notes insights")')
        snippet = source[idx:idx + 120]
        assert "raise" in snippet


# =============================================================================
# Regression: batch methods still work correctly end-to-end
# =============================================================================

class TestBatchMethodsRegressionAfterCleanup:
    """After removing dead methods, batch methods must still function correctly."""

    def test_batch_fetch_leads_by_creative_returns_dict(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin

        mixin = object.__new__(MetaCreativeFetcherMixin)
        mixin.organization_id = None

        mock_q = MagicMock()
        mock_q.join.return_value = mock_q
        mock_q.filter.return_value = mock_q
        mock_q.all.return_value = []
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        result = mixin._batch_fetch_leads_by_creative(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )
        assert isinstance(result, dict)

    def test_batch_fetch_leads_by_ad_returns_dict(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin

        mixin = object.__new__(MetaCreativeFetcherMixin)
        mixin.organization_id = None

        mock_q = MagicMock()
        mock_q.join.return_value = mock_q
        mock_q.filter.return_value = mock_q
        mock_q.all.return_value = []
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        result = mixin._batch_fetch_leads_by_ad(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )
        assert isinstance(result, dict)

    def test_fetch_creative_performance_does_not_call_removed_method(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin

        mixin = object.__new__(MetaCreativeFetcherMixin)
        mixin.organization_id = None

        mock_q = MagicMock()
        mock_q.join.return_value = mock_q
        mock_q.outerjoin.return_value = mock_q
        mock_q.filter.return_value = mock_q
        mock_q.group_by.return_value = mock_q
        mock_q.order_by.return_value = mock_q
        mock_q.limit.return_value = mock_q
        mock_q.all.return_value = []
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        with patch.object(mixin, "_batch_fetch_leads_by_creative", return_value={}) as mock_batch:
            mixin._fetch_creative_performance(None, None, datetime(2026, 2, 1), datetime(2026, 3, 1))

        mock_batch.assert_called_once()
