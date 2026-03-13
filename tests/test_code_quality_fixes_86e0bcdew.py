"""
Tests for task 86e0bcdew — AI Analyst: Code Quality & Minor Issues Cleanup

Covers all 8 issues fixed:
  1. N+1 Query on Creative Leads — _batch_fetch_leads_by_creative()
  2. Proven Patterns — information_schema introspection removed
  3. search_messages() — apply_org_filter added (org isolation)
  4. datetime.utcnow() — replaced with datetime.now(timezone.utc)
  5. /llm/health — config-only check, no billable API call, rate-limited
  6. Cost monitoring — unknown model logs warning
  7. Insight digest — dedup guard prevents duplicate emails on retry
  8. Error responses — str(e) removed from HTTP detail fields
"""

import os
import io
import inspect
import pytest
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock


# =============================================================================
# Issue 1: N+1 Query on Creative Leads
# =============================================================================

class TestBatchFetchLeadsByCreative:
    """_batch_fetch_leads_by_creative eliminates N+1 queries."""

    def test_batch_method_exists_on_mixin(self):
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        assert callable(getattr(MetaCreativeFetcherMixin, "_batch_fetch_leads_by_creative", None))

    def test_fetch_creative_performance_calls_batch_not_per_row(self):
        """_get_creative_leads must never fire during _fetch_creative_performance."""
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
        mock_q.all.return_value = []  # empty → loop never runs
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        start = datetime(2026, 2, 1)
        end = datetime(2026, 3, 1)

        with patch.object(mixin, "_batch_fetch_leads_by_creative", return_value={}) as mock_batch:
            with patch.object(mixin, "_get_creative_leads") as mock_per_row:
                mixin._fetch_creative_performance(None, None, start, end)

        mock_batch.assert_called_once_with(None, None, start, end)
        mock_per_row.assert_not_called()

    def test_batch_method_aggregates_leads_across_rows(self):
        """Multiple insight rows for the same creative must be summed."""
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin

        mixin = object.__new__(MetaCreativeFetcherMixin)
        mixin.organization_id = None

        row1 = MagicMock(); row1.creative_id = "c-abc"; row1.actions = None
        row2 = MagicMock(); row2.creative_id = "c-abc"; row2.actions = None
        row3 = MagicMock(); row3.creative_id = "c-xyz"; row3.actions = None

        mock_q = MagicMock()
        mock_q.join.return_value = mock_q
        mock_q.filter.return_value = mock_q
        mock_q.all.return_value = [row1, row2, row3]
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        with patch.object(mixin, "_extract_leads_from_actions", side_effect=[3, 2, 1]):
            result = mixin._batch_fetch_leads_by_creative(
                None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
            )

        assert result["c-abc"] == 5   # 3 + 2
        assert result["c-xyz"] == 1

    def test_batch_method_returns_empty_dict_on_db_error(self):
        """DB error must be swallowed — caller gets {} and loop falls back to 0 leads."""
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin

        mixin = object.__new__(MetaCreativeFetcherMixin)
        mixin.organization_id = None
        mixin.db = MagicMock()
        mixin.db.query.side_effect = RuntimeError("DB connection lost")

        result = mixin._batch_fetch_leads_by_creative(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )
        assert result == {}

    def test_join_direction_does_not_duplicate_ads_table(self):
        """_batch_fetch_leads_by_creative must join MetaAdsInsightsDaily (not MetaAdsAd) to avoid duplicate FROM."""
        from app.llm.fetchers.meta_creative_fetcher import MetaCreativeFetcherMixin
        source = inspect.getsource(MetaCreativeFetcherMixin._batch_fetch_leads_by_creative)
        # The join must be on MetaAdsInsightsDaily (i.e., the second table), not MetaAdsAd again
        assert "MetaAdsInsightsDaily" in source
        # "MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id" is the correct join condition
        assert "MetaAdsInsightsDaily.ad_id == MetaAdsAd.ad_id" in source


# =============================================================================
# Issue 2: Proven Patterns — information_schema removed
# =============================================================================

class TestProvenPatternsNoSchemaIntrospection:
    """information_schema must never be queried — column guaranteed present since migration 044."""

    def test_no_information_schema_in_source(self):
        from app.llm import proven_patterns
        assert "information_schema" not in inspect.getsource(proven_patterns)

    def test_change_learnings_fires_exactly_one_query(self):
        """No schema-check query before the real query."""
        from app.llm.proven_patterns import _fetch_change_learnings

        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        _fetch_change_learnings(mock_db, organization_id=None, industry=None, min_confidence=60, limit=10)

        assert mock_db.execute.call_count == 1
        query_text = str(mock_db.execute.call_args[0][0]).lower()
        assert "information_schema" not in query_text

    def test_search_term_learnings_fires_exactly_one_query(self):
        from app.llm.proven_patterns import _fetch_search_term_learnings

        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        _fetch_search_term_learnings(mock_db, organization_id=None, industry=None, min_confidence=60, limit=10)

        assert mock_db.execute.call_count == 1
        query_text = str(mock_db.execute.call_args[0][0]).lower()
        assert "information_schema" not in query_text

    def test_tiered_query_includes_global_clause(self):
        """Without org/industry, only the global tier clause is present."""
        from app.llm.proven_patterns import _fetch_change_learnings
        from sqlalchemy import text

        mock_db = MagicMock()
        mock_db.execute.return_value.fetchall.return_value = []

        _fetch_change_learnings(mock_db, organization_id=None, industry=None, min_confidence=60, limit=5)

        query_arg = str(mock_db.execute.call_args[0][0])
        assert "global" in query_arg.lower()
        assert "learning_tier" in query_arg


# =============================================================================
# Issue 3: search_messages() org filter
# =============================================================================

class TestSearchMessagesOrgFilter:
    """search_messages must enforce org isolation — apply_org_filter is in the handler."""

    def test_apply_org_filter_present_in_search_messages_source(self):
        from app.routes.conversation_api import search_messages
        assert "apply_org_filter" in inspect.getsource(search_messages)

    def test_org_a_cannot_see_org_b_messages(self, client_a, db_session, seed_users, seed_orgs):
        """Org A user searching must never find Org B's messages."""
        from app.models.sqlalchemy_models import Conversation, Message
        from tests.conftest import ORG_B_ID

        conv_b = Conversation(
            user_id=seed_users["user_b"].id,
            organization_id=ORG_B_ID,
            title="Org B Private Convo",
        )
        db_session.add(conv_b)
        db_session.flush()

        msg_b = Message(
            conversation_id=conv_b.id,
            organization_id=ORG_B_ID,
            role="user",
            content="secret_org_b_needle_9f3c4a",
        )
        db_session.add(msg_b)
        db_session.commit()

        resp = client_a.get("/conversations/search/messages?query=secret_org_b_needle_9f3c4a")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_user_can_find_own_org_messages(self, client_a, db_session, seed_users, seed_orgs):
        """Org A user can search their own org's messages."""
        from app.models.sqlalchemy_models import Conversation, Message
        from tests.conftest import ORG_A_ID

        conv_a = Conversation(
            user_id=seed_users["user_a"].id,
            organization_id=ORG_A_ID,
            title="My Convo",
        )
        db_session.add(conv_a)
        db_session.flush()

        msg_a = Message(
            conversation_id=conv_a.id,
            organization_id=ORG_A_ID,
            role="user",
            content="unique_org_a_content_b7d2e1",
        )
        db_session.add(msg_a)
        db_session.commit()

        resp = client_a.get("/conversations/search/messages?query=unique_org_a_content_b7d2e1")
        assert resp.status_code == 200
        results = resp.json()
        assert len(results) == 1
        assert results[0]["message"]["content"] == "unique_org_a_content_b7d2e1"


# =============================================================================
# Issue 4: datetime.utcnow() removed from target files
# =============================================================================

class TestDatetimeTimezoneAware:
    """All target files must use datetime.now(timezone.utc) instead of utcnow()."""

    def test_no_utcnow_in_conversation_api(self):
        from app.routes import conversation_api
        assert "datetime.utcnow()" not in inspect.getsource(conversation_api)

    def test_no_utcnow_in_meta_insights(self):
        from app.llm import meta_insights
        assert "datetime.utcnow()" not in inspect.getsource(meta_insights)

    def test_no_utcnow_in_insight_digest_tasks(self):
        from app.workers import insight_digest_tasks
        assert "datetime.utcnow()" not in inspect.getsource(insight_digest_tasks)

    def test_usage_metrics_session_start_is_timezone_aware(self):
        """UsageMetrics.session_start factory must produce a tz-aware datetime."""
        from app.llm.cost_monitoring import UsageMetrics, CostMonitor
        CostMonitor.reset_instance()
        metrics = UsageMetrics()
        assert metrics.session_start.tzinfo is not None
        assert metrics.session_start.tzinfo == timezone.utc
        CostMonitor.reset_instance()

    def test_cost_monitoring_no_utcnow_in_source(self):
        from app.llm import cost_monitoring
        assert "datetime.utcnow()" not in inspect.getsource(cost_monitoring)


# =============================================================================
# Issue 5: /llm/health — config-only, no billable call, rate-limited
# =============================================================================

class TestHealthCheckConfigOnly:
    """Health check uses config inspection only — no Anthropic API call made."""

    def _build_client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.routes.llm_api import router as llm_router
        _app = FastAPI()
        _app.include_router(llm_router, prefix="/api/v1")
        return TestClient(_app)

    def test_healthy_when_api_key_configured(self):
        with patch("app.core.config.settings") as mock_cfg:
            mock_cfg.ANTHROPIC_API_KEY = "sk-ant-test-key-abc"
            mock_cfg.ANTHROPIC_MODEL = "claude-sonnet-4-6"
            resp = self._build_client().get("/api/v1/llm/health")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["claude_api_connected"] is True
        assert data["error_category"] is None
        assert data["model"] == "claude-sonnet-4-6"

    def test_unhealthy_when_api_key_missing(self):
        with patch("app.core.config.settings") as mock_cfg:
            mock_cfg.ANTHROPIC_API_KEY = ""
            mock_cfg.ANTHROPIC_MODEL = "claude-sonnet-4-6"
            resp = self._build_client().get("/api/v1/llm/health")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "unhealthy"
        assert data["claude_api_connected"] is False
        assert data["error_category"] == "auth_error"

    def test_unhealthy_when_api_key_is_none(self):
        with patch("app.core.config.settings") as mock_cfg:
            mock_cfg.ANTHROPIC_API_KEY = None
            mock_cfg.ANTHROPIC_MODEL = "claude-sonnet-4-6"
            resp = self._build_client().get("/api/v1/llm/health")

        assert resp.json()["status"] == "unhealthy"
        assert resp.json()["claude_api_connected"] is False

    def test_no_claude_service_instantiated(self):
        """ClaudeService must NOT be called — no billable Anthropic request."""
        import app.routes.llm_api as llm_api_module
        with patch("app.core.config.settings") as mock_cfg:
            mock_cfg.ANTHROPIC_API_KEY = "sk-ant-test-key"
            mock_cfg.ANTHROPIC_MODEL = "claude-sonnet-4-6"
            with patch.object(llm_api_module, "ClaudeService") as mock_svc:
                self._build_client().get("/api/v1/llm/health")

        mock_svc.assert_not_called()

    def test_rate_limit_dependency_present(self):
        """health_check signature must include rate_limit Depends."""
        from app.routes.llm_api import health_check
        source = inspect.getsource(health_check)
        assert "rate_limit" in source
        assert "Depends" in source


# =============================================================================
# Issue 6: Cost monitoring — unknown model warning
# =============================================================================

class TestCostMonitoringUnknownModel:
    """CostMonitor warns when an unrecognized model string is used."""

    def test_known_model_no_warning_logged(self):
        from loguru import logger
        from app.llm.cost_monitoring import CostMonitor
        CostMonitor.reset_instance()
        monitor = CostMonitor()

        out = io.StringIO()
        handler_id = logger.add(out, level="WARNING", format="{message}")
        try:
            monitor.record_usage("claude-sonnet-4-6", 1000, 500)
        finally:
            logger.remove(handler_id)
            CostMonitor.reset_instance()

        assert "Unknown model" not in out.getvalue()

    def test_unknown_model_logs_warning(self):
        from loguru import logger
        from app.llm.cost_monitoring import CostMonitor
        CostMonitor.reset_instance()
        monitor = CostMonitor()

        out = io.StringIO()
        handler_id = logger.add(out, level="WARNING", format="{message}")
        try:
            monitor.record_usage("claude-super-future-9000", 1000, 500)
        finally:
            logger.remove(handler_id)
            CostMonitor.reset_instance()

        assert "Unknown model" in out.getvalue()
        assert "claude-super-future-9000" in out.getvalue()

    def test_unknown_model_falls_back_to_sonnet_pricing(self):
        """Unknown models default to Sonnet rates — 1M input + 1M output = $18."""
        from app.llm.cost_monitoring import CostMonitor
        CostMonitor.reset_instance()
        monitor = CostMonitor()
        cost = monitor.record_usage("claude-totally-unknown-xyz", 1_000_000, 1_000_000)
        CostMonitor.reset_instance()
        assert cost == pytest.approx(18.0, rel=1e-3)

    def test_warning_message_includes_add_to_pricing_hint(self):
        """Warning must tell the developer how to fix it."""
        from loguru import logger
        from app.llm.cost_monitoring import CostMonitor
        CostMonitor.reset_instance()
        monitor = CostMonitor()

        out = io.StringIO()
        handler_id = logger.add(out, level="WARNING", format="{message}")
        try:
            monitor.record_usage("some-unknown-model", 100, 50)
        finally:
            logger.remove(handler_id)
            CostMonitor.reset_instance()

        assert "MODEL_PRICING" in out.getvalue()


# =============================================================================
# Issue 7: Insight digest dedup on retry
# =============================================================================

class TestInsightDigestDedup:
    """_generate_digest_for_org skips if digest already sent this ISO week."""

    def _mock_db_with_rows(self, org_row, dedup_row):
        """Mock DB that returns org_row then dedup_row for consecutive fetchone() calls."""
        mock_db = MagicMock()
        mock_db.execute.return_value.fetchone.side_effect = [org_row, dedup_row]
        mock_db.execute.return_value.fetchall.return_value = []
        return mock_db

    def test_dedup_guard_in_source(self):
        """Source must contain notifications table check and weekly_digest type."""
        from app.workers.insight_digest_tasks import _generate_digest_for_org
        source = inspect.getsource(_generate_digest_for_org)
        assert "weekly_digest" in source
        assert "week_start" in source
        assert "notifications" in source

    def test_skips_claude_when_already_sent_this_week(self):
        from app.workers.insight_digest_tasks import _generate_digest_for_org

        org_row = ('{"notifications": {"email_digest": true}}', "active")
        dedup_row = (1,)  # truthy — already sent

        mock_db = self._mock_db_with_rows(org_row, dedup_row)

        with patch("app.workers.insight_digest_tasks.get_org_scoped_session", return_value=mock_db):
            with patch("app.workers.insight_digest_tasks._call_claude_for_digest") as mock_claude:
                _generate_digest_for_org(
                    "org-test-dedup",
                    "Test Org Dedup",
                    datetime(2026, 3, 6),
                    datetime(2026, 3, 13),
                )

        mock_claude.assert_not_called()

    def test_proceeds_past_dedup_when_not_sent_yet(self):
        """When dedup returns None, execution goes past the guard (no early return from dedup)."""
        from app.workers.insight_digest_tasks import _generate_digest_for_org

        org_row = ('{"notifications": {"email_digest": true}}', "active")
        dedup_row = None  # not yet sent

        mock_db = self._mock_db_with_rows(org_row, dedup_row)

        # _fetch_digest_data returns {} → no ad data → skips before calling Claude
        # This proves execution went past the dedup guard (if it had hit dedup, would also not call Claude)
        # The distinguishing factor: dedup returns None, so the "Skipping ... already generated" log won't appear
        log_output = io.StringIO()
        from loguru import logger
        handler_id = logger.add(log_output, level="INFO", format="{message}")
        try:
            with patch("app.workers.insight_digest_tasks.get_org_scoped_session", return_value=mock_db):
                with patch("app.workers.insight_digest_tasks._fetch_digest_data", return_value={}):
                    _generate_digest_for_org(
                        "org-test-no-dedup",
                        "Test Org No Dedup",
                        datetime(2026, 3, 6),
                        datetime(2026, 3, 13),
                    )
        finally:
            logger.remove(handler_id)

        assert "already generated this week" not in log_output.getvalue()

    def test_dedup_logs_skip_message(self):
        """When skipping, must log that digest was already generated this week."""
        from app.workers.insight_digest_tasks import _generate_digest_for_org

        org_row = ('{"notifications": {"email_digest": true}}', "active")
        dedup_row = (1,)

        mock_db = self._mock_db_with_rows(org_row, dedup_row)

        log_output = io.StringIO()
        from loguru import logger
        handler_id = logger.add(log_output, level="INFO", format="{message}")
        try:
            with patch("app.workers.insight_digest_tasks.get_org_scoped_session", return_value=mock_db):
                with patch("app.workers.insight_digest_tasks._call_claude_for_digest"):
                    _generate_digest_for_org(
                        "org-test-log",
                        "Log Test Org",
                        datetime(2026, 3, 6),
                        datetime(2026, 3, 13),
                    )
        finally:
            logger.remove(handler_id)

        assert "already generated this week" in log_output.getvalue()


# =============================================================================
# Issue 8: Error responses do not expose internal details
# =============================================================================

class TestErrorResponsesGeneric:
    """HTTP 500 responses must return generic messages — no str(e) in detail fields."""

    def test_no_raw_str_e_in_conversation_api(self):
        from app.routes import conversation_api
        source = inspect.getsource(conversation_api)
        assert "detail=str(e)" not in source

    def test_no_str_e_in_meta_analyst_api_insight_endpoints(self):
        """The two task-specified lines (240, 372) must not expose str(e)."""
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert 'detail=f"Error generating insight: {str(e)}"' not in source
        assert 'detail=f"Error generating smart Meta insight: {str(e)}"' not in source

    def test_conversation_api_uses_logger_exception(self):
        """All exception blocks must use logger.exception (captures full traceback server-side)."""
        from app.routes import conversation_api
        source = inspect.getsource(conversation_api)
        assert "logger.exception" in source

    def test_meta_analyst_api_uses_logger_exception(self):
        from app.routes import meta_analyst_api
        source = inspect.getsource(meta_analyst_api)
        assert "logger.exception" in source

    def test_conversation_500_does_not_leak_exception_text(self, client_a, db_session, seed_users):
        """Runtime check: 500 from a broken DB query must not echo exception text."""
        from app.db.session import get_db
        from tests.conftest import app as test_app

        internal_sentinel = "pg_internal_col_missing_DO_NOT_EXPOSE_8f3b2c"

        def broken_db():
            broken_session = MagicMock()
            broken_session.query.side_effect = Exception(internal_sentinel)
            yield broken_session

        test_app.dependency_overrides[get_db] = broken_db
        try:
            resp = client_a.get("/conversations/999999")
            assert resp.status_code in (404, 500)
            assert internal_sentinel not in resp.text
        finally:
            test_app.dependency_overrides.pop(get_db, None)
