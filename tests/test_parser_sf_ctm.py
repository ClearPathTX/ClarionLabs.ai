"""
Tests for Salesforce, CTM, and cross-attribution parser extensions.

Covers:
- ParsedQuery new fields (defaults, to_dict)
- Post-parse detection patterns for include_salesforce, include_ctm, include_cross_attribution
- Metric extraction for new metric names
- Freshness methods with mock DB
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import json
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock
from dataclasses import asdict

from app.llm.smart_query_parser import ParsedQuery, DateRange, SmartQueryParser


def _run_async(coro):
    """Helper to run async coroutine in sync test."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ---------------------------------------------------------------------------
# ParsedQuery dataclass tests
# ---------------------------------------------------------------------------


class TestParsedQueryNewFields:
    """Test that new fields exist with correct defaults."""

    def test_new_fields_default_false(self):
        pq = ParsedQuery(raw_query="test query")
        assert pq.include_salesforce is False
        assert pq.include_ctm is False
        assert pq.include_cross_attribution is False

    def test_new_fields_settable(self):
        pq = ParsedQuery(
            raw_query="test query",
            include_salesforce=True,
            include_ctm=True,
            include_cross_attribution=True,
        )
        assert pq.include_salesforce is True
        assert pq.include_ctm is True
        assert pq.include_cross_attribution is True

    def test_to_dict_includes_new_fields(self):
        pq = ParsedQuery(raw_query="test query")
        d = pq.to_dict()
        assert "include_salesforce" in d
        assert "include_ctm" in d
        assert "include_cross_attribution" in d
        assert d["include_salesforce"] is False
        assert d["include_ctm"] is False
        assert d["include_cross_attribution"] is False

    def test_to_dict_new_fields_true(self):
        pq = ParsedQuery(
            raw_query="test query",
            include_salesforce=True,
            include_ctm=True,
            include_cross_attribution=True,
        )
        d = pq.to_dict()
        assert d["include_salesforce"] is True
        assert d["include_ctm"] is True
        assert d["include_cross_attribution"] is True


# ---------------------------------------------------------------------------
# Post-parse detection tests (exercises _json_to_parsed_query via parse())
# ---------------------------------------------------------------------------


def _make_claude_response(**overrides):
    """Build a mock Claude JSON response for the parser."""
    base = {
        "facilities": [],
        "metrics": [],
        "date_range": {"type": "relative", "value": "last_30_days", "start_date": None, "end_date": None},
        "intent": "performance",
        "comparison": {"type": None, "entities": []},
        "include_demographics": False,
        "include_creatives": False,
        "include_ads": False,
        "include_keywords": False,
        "include_search_terms": False,
        "include_ga4": False,
        "include_salesforce": False,
        "include_ctm": False,
        "include_cross_attribution": False,
        "confidence": 0.9,
        "ambiguity": None,
        "suggested_clarification": None,
        "suggested_options": [],
        "search_term": None,
        "search_type": None,
    }
    base.update(overrides)
    return json.dumps(base)


class TestPostParseDetection:
    """Test that post-parse keyword detection sets flags correctly."""

    def _make_parser(self):
        with patch("app.llm.smart_query_parser.settings") as mock_settings:
            mock_settings.ANTHROPIC_API_KEY = "test-key"
            parser = SmartQueryParser(platform="google")
        # Clear shared state to avoid cross-test pollution
        from collections import deque
        SmartQueryParser._shared_response_times = deque(maxlen=20)
        return parser

    def _run_parse(self, query, mock_response):
        """Run the parser with mocked Claude response and return the result."""
        parser = self._make_parser()
        mock_registry_instance = MagicMock(
            get_all_facilities=MagicMock(return_value=[]),
            find_facility_smart=MagicMock(return_value=None),
        )
        mock_registry_cls = MagicMock()
        mock_registry_cls.get_instance.return_value = mock_registry_instance

        # Create a mock Platform enum
        mock_platform = MagicMock()
        mock_platform.META = "meta"
        mock_platform.GOOGLE = "google"

        # Create the mock module with all needed attributes
        import types
        fake_module = types.ModuleType("app.llm.facility_registry")
        fake_module.FacilityRegistry = mock_registry_cls
        fake_module.ABBREVIATION_PRIORITY = {}
        fake_module.Platform = mock_platform

        import sys
        original_module = sys.modules.get("app.llm.facility_registry")
        sys.modules["app.llm.facility_registry"] = fake_module

        try:
            with patch.object(parser, "_call_claude", new_callable=AsyncMock, return_value=mock_response):
                with patch("app.services.parser_accuracy_service.ParserAccuracyService") as mock_pas:
                    mock_pas.log_parse = MagicMock()
                    return _run_async(parser.parse(
                        query=query,
                        available_accounts=[],
                        organization_id="org-1",
                    ))
        finally:
            if original_module is not None:
                sys.modules["app.llm.facility_registry"] = original_module
            else:
                sys.modules.pop("app.llm.facility_registry", None)

    def test_salesforce_query_detected(self):
        """'Show me the Salesforce pipeline' should set include_salesforce=True."""
        result = self._run_parse(
            "Show me the Salesforce pipeline",
            _make_claude_response(metrics=["salesforce_pipeline"]),
        )
        assert result.include_salesforce is True
        assert result.include_ctm is False
        assert result.include_cross_attribution is False

    def test_ctm_query_detected(self):
        """'What tracking sources generate the most calls?' should set include_ctm=True."""
        result = self._run_parse(
            "What tracking sources generate the most calls?",
            _make_claude_response(metrics=["tracking_sources"]),
        )
        assert result.include_ctm is True
        assert result.include_salesforce is False
        assert result.include_cross_attribution is False

    def test_cross_attribution_query_detected(self):
        """'Show me ad spend to revenue attribution' should set include_cross_attribution=True."""
        result = self._run_parse(
            "Show me ad spend to revenue attribution",
            _make_claude_response(metrics=["ad_to_revenue"]),
        )
        assert result.include_cross_attribution is True

    def test_roas_query_no_new_flags(self):
        """'What's my ROAS?' should not set any new flags (existing behavior)."""
        result = self._run_parse(
            "What's my ROAS?",
            _make_claude_response(metrics=["roas"]),
        )
        assert result.include_salesforce is False
        assert result.include_ctm is False
        assert result.include_cross_attribution is False

    def test_sf_keyword_in_query_text(self):
        """Detection should work from query text even if Claude missed the metric."""
        result = self._run_parse(
            "Show me Salesforce lead statuses",
            _make_claude_response(metrics=[]),
        )
        assert result.include_salesforce is True

    def test_gclid_keyword_in_query_text(self):
        """Detection should catch gclid mention in query text."""
        result = self._run_parse(
            "Trace the gclid from ad click to revenue",
            _make_claude_response(metrics=[]),
        )
        assert result.include_cross_attribution is True

    def test_ctm_keyword_in_query_text(self):
        """Detection should catch CTM mention in query text."""
        result = self._run_parse(
            "Show me CTM call data",
            _make_claude_response(metrics=[]),
        )
        assert result.include_ctm is True


# ---------------------------------------------------------------------------
# Freshness method tests
# ---------------------------------------------------------------------------


class TestSalesforceDataFreshness:
    """Test _get_salesforce_data_freshness with mock DB."""

    def _make_mixin(self, mock_db):
        from app.llm.context_builder import ContextBuilderMixin
        obj = ContextBuilderMixin()
        obj.db = mock_db
        return obj

    def test_no_data_returns_unknown(self):
        mock_db = MagicMock()
        mock_row = MagicMock()
        mock_row.latest = None
        mock_db.execute.return_value.first.return_value = mock_row

        mixin = self._make_mixin(mock_db)
        result = mixin._get_salesforce_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "unknown"
        assert result["freshness_warning"] == "No Salesforce data available"
        assert result["latest_data_date"] is None

    def test_fresh_data(self):
        mock_db = MagicMock()
        mock_row = MagicMock()
        # Synced 2 hours ago
        mock_row.latest = datetime.now(timezone.utc) - timedelta(hours=2)
        mock_db.execute.return_value.first.return_value = mock_row

        mixin = self._make_mixin(mock_db)
        result = mixin._get_salesforce_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "fresh"
        assert result["freshness_warning"] is None
        assert result["data_age_hours"] is not None
        assert result["data_age_hours"] < 24

    def test_stale_data(self):
        mock_db = MagicMock()
        mock_row = MagicMock()
        # Synced 48 hours ago
        mock_row.latest = datetime.now(timezone.utc) - timedelta(hours=48)
        mock_db.execute.return_value.first.return_value = mock_row

        mixin = self._make_mixin(mock_db)
        result = mixin._get_salesforce_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "stale"
        assert "days old" in result["freshness_warning"]

    def test_exception_returns_unknown(self):
        mock_db = MagicMock()
        mock_db.execute.side_effect = Exception("DB error")

        mixin = self._make_mixin(mock_db)
        result = mixin._get_salesforce_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "unknown"
        assert "Unable to determine" in result["freshness_warning"]


class TestCTMDataFreshness:
    """Test _get_ctm_data_freshness with mock DB."""

    def _make_mixin(self, mock_db):
        from app.llm.context_builder import ContextBuilderMixin
        obj = ContextBuilderMixin()
        obj.db = mock_db
        return obj

    def test_no_data_returns_unknown(self):
        mock_db = MagicMock()
        mock_row = MagicMock()
        mock_row.latest = None
        mock_db.execute.return_value.first.return_value = mock_row

        mixin = self._make_mixin(mock_db)
        result = mixin._get_ctm_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "unknown"
        assert result["freshness_warning"] == "No CTM call data available"

    def test_fresh_data(self):
        mock_db = MagicMock()
        mock_row = MagicMock()
        mock_row.latest = datetime.now(timezone.utc) - timedelta(hours=5)
        mock_db.execute.return_value.first.return_value = mock_row

        mixin = self._make_mixin(mock_db)
        result = mixin._get_ctm_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "fresh"
        assert result["freshness_warning"] is None

    def test_very_stale_data(self):
        mock_db = MagicMock()
        mock_row = MagicMock()
        # 5 days old
        mock_row.latest = datetime.now(timezone.utc) - timedelta(hours=120)
        mock_db.execute.return_value.first.return_value = mock_row

        mixin = self._make_mixin(mock_db)
        result = mixin._get_ctm_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "very_stale"
        assert "days old" in result["freshness_warning"]

    def test_exception_returns_unknown(self):
        mock_db = MagicMock()
        mock_db.execute.side_effect = Exception("Connection refused")

        mixin = self._make_mixin(mock_db)
        result = mixin._get_ctm_data_freshness(organization_id="org-1")

        assert result["freshness_status"] == "unknown"
        assert "Unable to determine" in result["freshness_warning"]
