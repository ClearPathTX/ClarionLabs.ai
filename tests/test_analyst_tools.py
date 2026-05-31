"""
Tests for analyst tool definitions and AnalystToolExecutor.

Verifies:
- Tool definitions are valid Anthropic format
- Each tool handler calls correct fetcher with correct params
- Org-scoping: facility resolution and account validation
- Error handling for unknown tools and failed fetchers
"""

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

# Ensure project root is on sys.path
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Stub optional packages
_STUBS = [
    "prometheus_client",
    "opentelemetry", "opentelemetry.context", "opentelemetry.trace",
    "opentelemetry.sdk", "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export", "opentelemetry.sdk.resources",
    "opentelemetry.exporter", "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto", "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation", "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _s in _STUBS:
    if _s not in sys.modules:
        sys.modules[_s] = MagicMock()

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-analyst-tools-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.llm.analyst_tools import (
    ANALYST_TOOL_DEFINITIONS,
    get_analyst_tool_definitions,
    AnalystToolExecutor,
    _parse_date,
    _format_data_for_claude,
)


# ---------------------------------------------------------------------------
# Tool Definition Tests
# ---------------------------------------------------------------------------

class TestToolDefinitions:
    """Verify tool definitions are valid Anthropic format."""

    def test_all_tools_have_required_fields(self):
        for tool in ANALYST_TOOL_DEFINITIONS:
            assert "name" in tool, f"Tool missing 'name': {tool}"
            assert "description" in tool, f"Tool {tool['name']} missing 'description'"
            assert "input_schema" in tool, f"Tool {tool['name']} missing 'input_schema'"
            assert tool["input_schema"]["type"] == "object"

    def test_tool_count(self):
        assert len(ANALYST_TOOL_DEFINITIONS) == 11

    def test_tool_names(self):
        names = {t["name"] for t in ANALYST_TOOL_DEFINITIONS}
        expected = {
            "fetch_google_ads_data",
            "fetch_meta_ads_data",
            "fetch_ga4_website_data",
            "search_call_notes",
            "get_available_ad_accounts",
            "fetch_salesforce_data",
            "fetch_dialer_analytics",
            "emit_takeaways",
            "recall_project_thread",
            "compare_facilities",
            "get_facility_structure",
        }
        assert names == expected

    def test_google_ads_required_params(self):
        tool = next(t for t in ANALYST_TOOL_DEFINITIONS if t["name"] == "fetch_google_ads_data")
        assert set(tool["input_schema"]["required"]) == {"start_date", "end_date"}

    def test_meta_ads_required_params(self):
        tool = next(t for t in ANALYST_TOOL_DEFINITIONS if t["name"] == "fetch_meta_ads_data")
        assert set(tool["input_schema"]["required"]) == {"start_date", "end_date"}

    def test_call_notes_required_params(self):
        tool = next(t for t in ANALYST_TOOL_DEFINITIONS if t["name"] == "search_call_notes")
        assert "query" in tool["input_schema"]["required"]

    def test_get_ad_accounts_no_required_params(self):
        tool = next(t for t in ANALYST_TOOL_DEFINITIONS if t["name"] == "get_available_ad_accounts")
        assert "required" not in tool["input_schema"] or not tool["input_schema"].get("required")

    def test_get_definitions_returns_copy(self):
        defs1 = get_analyst_tool_definitions()
        defs2 = get_analyst_tool_definitions()
        assert defs1 is not defs2
        assert defs1 == defs2


# ---------------------------------------------------------------------------
# Utility Tests
# ---------------------------------------------------------------------------

class TestParseDate:
    def test_standard_format(self):
        from datetime import date
        assert _parse_date("2026-03-15") == date(2026, 3, 15)

    def test_invalid_format_returns_today(self):
        from datetime import date
        result = _parse_date("not-a-date")
        assert result == date.today()


class TestFormatDataForClaude:
    def test_empty_data(self):
        result = _format_data_for_claude({}, "Test")
        assert "No Test data found" in result

    def test_normal_data(self):
        data = {"total_spend": 1000, "campaigns": [{"name": "test"}]}
        result = _format_data_for_claude(data, "Google Ads")
        assert "Google Ads Data" in result
        assert "total_spend" in result
        assert "1000" in result

    def test_large_data_truncated(self):
        data = {"big_field": "x" * 250_000}
        result = _format_data_for_claude(data, "Test")
        assert "truncated" in result


# ---------------------------------------------------------------------------
# Executor Tests
# ---------------------------------------------------------------------------

class TestAnalystToolExecutor:
    """Tests for AnalystToolExecutor tool dispatch and org-scoping."""

    @pytest.fixture
    def mock_db(self):
        return MagicMock()

    @pytest.fixture
    def mock_registry(self):
        registry = MagicMock()
        # Default: find_facility_smart returns a matching facility
        mapping = MagicMock()
        mapping.google_customer_ids = ["12345"]
        mapping.google_campaign_ids = [100, 200]
        mapping.meta_account_ids = ["act_999"]
        mapping.ga4_property_ids = ["prop_1"]
        registry.find_facility_smart.return_value = (mapping, 0.95)
        registry.get_available_accounts_for_parser.return_value = [
            {"name": "Test Facility", "google_customer_ids": ["12345"],
             "meta_account_ids": ["act_999"], "ga4_property_ids": ["prop_1"]},
        ]
        return registry

    @pytest.fixture
    def executor(self, mock_db, mock_registry):
        with patch(
            "app.llm.analyst_tools.FacilityRegistry.get_instance",
            return_value=mock_registry,
        ):
            ex = AnalystToolExecutor(
                db=mock_db,
                organization_id="org-123",
                user_id=1,
                accessible_meta_accounts=["act_999"],
            )
        return ex

    def _make_tool_block(self, name, input_data, tool_id="t1"):
        block = MagicMock()
        block.name = name
        block.input = input_data
        block.id = tool_id
        return block

    # --- execute() dispatch ---

    @pytest.mark.asyncio
    async def test_execute_returns_tool_results(self, executor):
        """execute() returns properly formatted tool_result dicts."""
        with patch.object(executor, "_execute_one", new_callable=AsyncMock) as mock:
            mock.return_value = "some data"
            blocks = [self._make_tool_block("fetch_google_ads_data", {}, "t1")]
            results = await executor.execute(blocks)

        assert len(results) == 1
        assert results[0]["type"] == "tool_result"
        assert results[0]["tool_use_id"] == "t1"
        assert results[0]["content"] == "some data"

    @pytest.mark.asyncio
    async def test_execute_handles_errors(self, executor):
        """execute() catches exceptions and returns is_error results."""
        with patch.object(executor, "_execute_one", new_callable=AsyncMock) as mock:
            mock.side_effect = RuntimeError("DB connection failed")
            blocks = [self._make_tool_block("fetch_google_ads_data", {}, "t1")]
            results = await executor.execute(blocks)

        assert results[0]["is_error"] is True
        assert "Error" in results[0]["content"]

    @pytest.mark.asyncio
    async def test_unknown_tool_returns_message(self, executor):
        result = await executor._execute_one("nonexistent_tool", {})
        assert "Unknown tool" in result

    # --- Google Ads handler ---

    @pytest.mark.asyncio
    async def test_google_ads_with_facility(self, executor, mock_registry):
        """Google handler resolves facility name and calls fetcher."""
        mock_fetcher = AsyncMock(return_value={
            "summary": {"total_cost": 5000},
            "campaign_performance": [{"name": "Camp1"}],
        })
        executor._google_fetcher = MagicMock()
        executor._google_fetcher.fetch_comprehensive_data = mock_fetcher

        result = await executor._handle_google_ads({
            "facility_name": "Test Facility",
            "start_date": "2026-03-01",
            "end_date": "2026-03-15",
        })

        mock_registry.find_facility_smart.assert_called_once()
        mock_fetcher.assert_called_once()
        assert "Google Ads Data" in result
        assert len(executor.fetched_summaries) == 1

    @pytest.mark.asyncio
    async def test_google_ads_facility_not_found(self, executor, mock_registry):
        """Google handler returns helpful message when facility not found."""
        mock_registry.find_facility_smart.return_value = None

        result = await executor._handle_google_ads({
            "facility_name": "Nonexistent Facility",
            "start_date": "2026-03-01",
            "end_date": "2026-03-15",
        })

        assert "No Google Ads account found" in result
        assert "get_available_ad_accounts" in result

    # --- Meta Ads handler ---

    @pytest.mark.asyncio
    async def test_meta_ads_with_facility(self, executor, mock_registry):
        """Meta handler resolves facility and calls fetcher."""
        mock_fetcher = MagicMock(return_value={
            "summary": {"total_spend": 3000},
            "campaigns": [],
        })
        executor._meta_fetcher = MagicMock()
        executor._meta_fetcher.fetch_comprehensive_data = mock_fetcher

        result = await executor._handle_meta_ads({
            "facility_name": "Test Facility",
            "start_date": "2026-03-01",
            "end_date": "2026-03-15",
            "include_demographics": True,
            "include_creatives": False,
        })

        mock_registry.find_facility_smart.assert_called()
        mock_fetcher.assert_called_once()
        call_kwargs = mock_fetcher.call_args.kwargs
        assert call_kwargs["include_demographics"] is True
        assert call_kwargs["include_creatives"] is False

    @pytest.mark.asyncio
    async def test_meta_ads_facility_not_found(self, executor, mock_registry):
        mock_registry.find_facility_smart.return_value = None

        result = await executor._handle_meta_ads({
            "facility_name": "Unknown",
            "start_date": "2026-03-01",
            "end_date": "2026-03-15",
        })

        assert "No Meta Ads account found" in result

    # --- Call notes handler ---

    @pytest.mark.asyncio
    async def test_call_notes_search(self, executor):
        """Call notes handler passes org_id and returns formatted results."""
        mock_search = AsyncMock(return_value=[
            {"call_note": "Patient asked about insurance", "admitted": True,
             "similarity": 0.85, "campaign": "Camp1"},
            {"call_note": "Caller hung up", "admitted": False,
             "similarity": 0.70},
        ])
        executor._rag_service = MagicMock()
        executor._rag_service.semantic_search = mock_search

        result = await executor._handle_call_notes({
            "query": "insurance barriers",
            "days": 90,
        })

        mock_search.assert_called_once()
        call_kwargs = mock_search.call_args.kwargs
        assert call_kwargs["organization_id"] == "org-123"
        assert call_kwargs["days"] == 90
        assert "2 matches" in result
        assert "insurance" in result

    @pytest.mark.asyncio
    async def test_call_notes_no_results(self, executor):
        executor._rag_service = MagicMock()
        executor._rag_service.semantic_search = AsyncMock(return_value=[])

        result = await executor._handle_call_notes({"query": "xyz"})
        assert "No call notes found" in result

    # --- Get ad accounts handler ---

    @pytest.mark.asyncio
    async def test_get_ad_accounts(self, executor, mock_registry):
        result = await executor._handle_get_ad_accounts({})
        assert "Test Facility" in result
        assert "Google Ads" in result
        assert "Meta Ads" in result

    @pytest.mark.asyncio
    async def test_get_ad_accounts_empty(self, executor, mock_registry):
        mock_registry.get_available_accounts_for_parser.return_value = []
        result = await executor._handle_get_ad_accounts({})
        assert "No advertising accounts" in result
