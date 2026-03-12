"""
Tests for LLM token usage tracking pipeline.

Covers:
- TokenUsageTracker.track_usage() correctly populates organization_id
- TokenUsageTracker.track_usage_from_response() passes org_id through
- token_tasks.py flush correctly persists organization_id to DB
- No double-tracking: cost_monitoring.track_usage is not called inside ClaudeService
- Type safety: organization_id is str (UUID), not int
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-token-usage-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import AsyncMock, MagicMock, call, patch
from datetime import datetime, timezone

from app.services.token_usage_service import TokenUsageTracker
from app.workers.token_tasks import (
    queue_token_usage_for_insert,
    flush_token_usage_queue,
    clear_queue,
    get_queue_size,
    _token_usage_queue,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

ORG_A = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B = "00000000-0000-4000-a000-bbbbbbbb0002"


def _make_response(input_tokens=100, output_tokens=50):
    """Build a minimal mock Anthropic response with usage."""
    resp = MagicMock()
    resp.usage.input_tokens = input_tokens
    resp.usage.output_tokens = output_tokens
    return resp


# ---------------------------------------------------------------------------
# 1. TokenUsageTracker.track_usage — organization_id in queued record
# ---------------------------------------------------------------------------

class TestTrackUsageOrganizationId:
    def setup_method(self):
        clear_queue()

    def teardown_method(self):
        clear_queue()

    def test_organization_id_is_queued(self):
        """organization_id must be present in the usage_data dict queued for insertion."""
        with patch("app.workers.token_tasks.queue_token_usage_for_insert") as mock_queue:
            TokenUsageTracker.track_usage(
                input_tokens=200,
                output_tokens=100,
                model="claude-sonnet-4-5-20250929",
                endpoint="/llm/insights/smart",
                call_type="non_streaming",
                user_id=42,
                organization_id=ORG_A,
                request_type="google_insight_smart",
            )

        mock_queue.assert_called_once()
        queued = mock_queue.call_args[0][0]
        assert queued["organization_id"] == ORG_A

    def test_organization_id_none_by_default(self):
        """organization_id defaults to None — existing callers don't break."""
        with patch("app.workers.token_tasks.queue_token_usage_for_insert") as mock_queue:
            TokenUsageTracker.track_usage(
                input_tokens=10,
                output_tokens=5,
                model="claude-sonnet-4-5-20250929",
                endpoint="/llm/unknown",
                call_type="non_streaming",
            )

        queued = mock_queue.call_args[0][0]
        assert queued["organization_id"] is None

    def test_organization_id_is_string_type(self):
        """organization_id must be a str (UUID), not int."""
        with patch("app.workers.token_tasks.queue_token_usage_for_insert") as mock_queue:
            TokenUsageTracker.track_usage(
                input_tokens=50,
                output_tokens=25,
                model="claude-sonnet-4-5-20250929",
                endpoint="/meta-analyst/insights",
                call_type="non_streaming",
                organization_id=ORG_B,
            )

        queued = mock_queue.call_args[0][0]
        assert isinstance(queued["organization_id"], str)

    def test_two_orgs_produce_separate_records(self):
        """Records from different orgs carry the correct org_id."""
        captured = []

        def capture(data):
            captured.append(data)

        with patch("app.workers.token_tasks.queue_token_usage_for_insert", side_effect=capture):
            TokenUsageTracker.track_usage(
                input_tokens=100, output_tokens=50,
                model="claude-sonnet-4-5-20250929",
                endpoint="/llm/insights", call_type="non_streaming",
                organization_id=ORG_A,
            )
            TokenUsageTracker.track_usage(
                input_tokens=200, output_tokens=80,
                model="claude-sonnet-4-5-20250929",
                endpoint="/llm/insights", call_type="non_streaming",
                organization_id=ORG_B,
            )

        assert captured[0]["organization_id"] == ORG_A
        assert captured[1]["organization_id"] == ORG_B


# ---------------------------------------------------------------------------
# 2. TokenUsageTracker.track_usage_from_response — passes org_id through
# ---------------------------------------------------------------------------

class TestTrackUsageFromResponse:
    def test_org_id_forwarded_from_response(self):
        """track_usage_from_response must forward organization_id to track_usage."""
        response = _make_response(input_tokens=300, output_tokens=150)

        with patch.object(TokenUsageTracker, "track_usage") as mock_track:
            TokenUsageTracker.track_usage_from_response(
                response=response,
                endpoint="/meta-analyst/insights/smart",
                call_type="non_streaming",
                model="claude-sonnet-4-5-20250929",
                user_id=7,
                organization_id=ORG_A,
                request_type="meta_insight_smart",
            )

        mock_track.assert_called_once()
        kwargs = mock_track.call_args.kwargs
        assert kwargs["organization_id"] == ORG_A
        assert kwargs["input_tokens"] == 300
        assert kwargs["output_tokens"] == 150

    def test_no_usage_attr_does_not_raise(self):
        """Response without .usage attribute logs a warning and does not raise."""
        bad_response = MagicMock(spec=[])  # no .usage attribute

        # Should not raise
        TokenUsageTracker.track_usage_from_response(
            response=bad_response,
            endpoint="/llm/insights",
            call_type="non_streaming",
            model="claude-sonnet-4-5-20250929",
            organization_id=ORG_A,
        )


# ---------------------------------------------------------------------------
# 3. Queue flush — organization_id persisted to DB
# ---------------------------------------------------------------------------

class TestQueueFlushWithOrgId:
    def setup_method(self):
        clear_queue()

    def teardown_method(self):
        clear_queue()

    def test_flush_creates_record_with_org_id(self):
        """Flush must create an LLMTokenUsage instance with the correct organization_id.

        LLMTokenUsage is a local import inside _flush_token_usage_queue_unsafe,
        so we patch it at its source module (app.models.sqlalchemy_models).
        """
        usage_data = {
            "user_id": 5,
            "organization_id": ORG_A,
            "endpoint": "/llm/insights/smart",
            "model": "claude-sonnet-4-5-20250929",
            "call_type": "non_streaming",
            "input_tokens": 400,
            "output_tokens": 200,
            "total_tokens": 600,
            "input_cost_cents": 120,
            "output_cost_cents": 300,
            "total_cost_cents": 420,
            "input_price_per_mtok_cents": 300,
            "output_price_per_mtok_cents": 1500,
            "request_type": "google_insight_smart",
            "response_time_ms": 850,
            "error": False,
            "error_message": None,
            "extra_data": None,
            "created_at": datetime.now(timezone.utc),
        }

        mock_db = MagicMock()

        # LLMTokenUsage is a local import in the flush function — patch at source
        with patch("app.models.sqlalchemy_models.LLMTokenUsage", side_effect=lambda **kw: kw):
            with patch("app.workers.token_tasks.get_unscoped_session", return_value=mock_db):
                queue_token_usage_for_insert(usage_data)

        mock_db.bulk_save_objects.assert_called_once()
        saved = mock_db.bulk_save_objects.call_args[0][0]
        assert len(saved) == 1
        assert saved[0]["organization_id"] == ORG_A

    def test_flush_sets_created_at_if_missing(self):
        """Flush must set created_at to now(utc) if not provided."""
        usage_data = {
            "organization_id": ORG_A,
            "endpoint": "/llm/insights",
            "model": "claude-sonnet-4-5-20250929",
            "call_type": "non_streaming",
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "input_cost_cents": 3,
            "output_cost_cents": 8,
            "total_cost_cents": 11,
            "input_price_per_mtok_cents": 300,
            "output_price_per_mtok_cents": 1500,
            "request_type": "general_insight",
            "response_time_ms": 200,
            "error": False,
            "error_message": None,
            "extra_data": None,
            # created_at intentionally omitted
        }

        mock_db = MagicMock()

        with patch("app.models.sqlalchemy_models.LLMTokenUsage", side_effect=lambda **kw: kw):
            with patch("app.workers.token_tasks.get_unscoped_session", return_value=mock_db):
                queue_token_usage_for_insert(usage_data)

        saved = mock_db.bulk_save_objects.call_args[0][0]
        assert "created_at" in saved[0]
        assert isinstance(saved[0]["created_at"], datetime)


# ---------------------------------------------------------------------------
# 4. No duplicate tracking — cost_monitoring import removed from llm_service
# ---------------------------------------------------------------------------

class TestNoDuplicateTracking:
    def test_cost_monitoring_not_imported_in_llm_service(self):
        """cost_monitoring.track_usage must NOT be imported in llm_service after refactor."""
        import importlib
        import ast
        import pathlib

        source = pathlib.Path(
            "app/llm/llm_service.py"
        ).read_text()

        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.module == "app.llm.cost_monitoring":
                    pytest.fail(
                        "app.llm.cost_monitoring is still imported in llm_service.py — "
                        "duplicate tracking call was not removed"
                    )

    def test_track_usage_called_once_per_api_call(self):
        """ClaudeService.generate_insight must call TokenUsageTracker.track_usage exactly once.

        The singleton __new__ in Python 3.9 doesn't accept kwargs, so we inject
        the mock client by directly setting instance attributes after reset().
        """
        from app.llm.llm_service import ClaudeService

        ClaudeService.reset()

        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        mock_response.content = [MagicMock(text="Test insight response")]
        mock_client.messages.create = AsyncMock(return_value=mock_response)

        # Bypass singleton __new__ kwargs restriction by constructing and wiring manually
        service = object.__new__(ClaudeService)
        service.client = mock_client
        service.model = "claude-sonnet-4-5-20250929"
        service.max_tokens = 4096
        service.api_key = "test"
        ClaudeService._instance = service
        ClaudeService._initialized = True

        import asyncio

        with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
            with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                    asyncio.run(
                        service.generate_insight(
                            user_message="How are my campaigns?",
                            system_prompt="You are a marketing analyst.",
                            endpoint="/llm/insights/smart",
                            user_id=1,
                            organization_id=ORG_A,
                            request_type="google_insight_smart",
                        )
                    )

        # Must be called exactly once — no duplicate from cost_monitoring
        assert mock_track.call_count == 1
        kwargs = mock_track.call_args.kwargs
        assert kwargs["organization_id"] == ORG_A

        ClaudeService.reset()


# ---------------------------------------------------------------------------
# 5. Cost calculation sanity check
# ---------------------------------------------------------------------------

class TestCostCalculation:
    def test_cost_is_calculated_and_queued(self):
        """track_usage must queue a record with non-zero cost for real token counts.

        Pricing formula: tokens * price_cents // 1_000_000
        claude-sonnet: 300 input cents/Mtok, 1500 output cents/Mtok
        Need >=3,334 tokens for input_cost >= 1 cent.
        Using 10,000 / 5,000 tokens → 3c input + 7c output = 10c total.
        """
        with patch("app.workers.token_tasks.queue_token_usage_for_insert") as mock_queue:
            TokenUsageTracker.track_usage(
                input_tokens=10_000,
                output_tokens=5_000,
                model="claude-sonnet-4-5-20250929",
                endpoint="/llm/insights",
                call_type="non_streaming",
                organization_id=ORG_A,
            )

        queued = mock_queue.call_args[0][0]
        assert queued["input_cost_cents"] > 0   # 10000 * 300 // 1M = 3 cents
        assert queued["output_cost_cents"] > 0  # 5000 * 1500 // 1M = 7 cents
        assert queued["total_cost_cents"] == queued["input_cost_cents"] + queued["output_cost_cents"]
        assert queued["total_tokens"] == 15_000


# ---------------------------------------------------------------------------
# 6. SmartQueryParser._call_claude uses TokenUsageTracker (86e03k74p)
# ---------------------------------------------------------------------------

class TestQueryParserTokenTracking:
    """
    Verify that SmartQueryParser._call_claude routes token usage to
    TokenUsageTracker (DB-backed) and not cost_monitoring (in-memory ghost).
    """

    def _make_mock_response(self, input_tokens=120, output_tokens=60):
        resp = MagicMock()
        resp.usage.input_tokens = input_tokens
        resp.usage.output_tokens = output_tokens
        resp.content = [MagicMock(text='{"facilities":[],"date_range":{"type":"last_30_days"},"intent":"performance","metrics":[],"confidence":{"intent":0.9,"date_range":0.9,"facilities":0.9}}')]
        return resp

    def test_cost_monitoring_not_imported_in_smart_query_parser(self):
        """cost_monitoring must NOT be imported in smart_query_parser after the fix."""
        import ast, pathlib
        source = pathlib.Path("app/llm/smart_query_parser.py").read_text()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "app.llm.cost_monitoring":
                pytest.fail(
                    "app.llm.cost_monitoring is still imported in smart_query_parser.py — "
                    "legacy ghost tracker was not removed"
                )

    def test_call_claude_calls_token_usage_tracker(self):
        """_call_claude must call TokenUsageTracker.track_usage, not cost_monitoring."""
        import asyncio
        from unittest.mock import AsyncMock
        from app.llm.smart_query_parser import SmartQueryParser

        parser = SmartQueryParser(platform="google")
        mock_response = self._make_mock_response()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
                asyncio.run(parser._call_claude("test query"))

        mock_track.assert_called_once()

    def test_call_claude_passes_user_id_and_org_id_to_tracker(self):
        """user_id and organization_id must flow from _call_claude args into TokenUsageTracker."""
        import asyncio
        from unittest.mock import AsyncMock
        from app.llm.smart_query_parser import SmartQueryParser

        parser = SmartQueryParser(platform="google")
        mock_response = self._make_mock_response(input_tokens=200, output_tokens=80)

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
                asyncio.run(parser._call_claude("test query", user_id=42, organization_id=ORG_A))

        kwargs = mock_track.call_args.kwargs
        assert kwargs["user_id"] == 42
        assert kwargs["organization_id"] == ORG_A

    def test_call_claude_uses_correct_endpoint_and_request_type(self):
        """Tracker must record endpoint=/llm/query-parsing and request_type=query_parsing."""
        import asyncio
        from unittest.mock import AsyncMock
        from app.llm.smart_query_parser import SmartQueryParser

        parser = SmartQueryParser(platform="meta")
        mock_response = self._make_mock_response()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
                asyncio.run(parser._call_claude("what are my top ads?"))

        kwargs = mock_track.call_args.kwargs
        assert kwargs["endpoint"] == "/llm/query-parsing"
        assert kwargs["request_type"] == "query_parsing"
        assert kwargs["call_type"] == "non_streaming"

    def test_call_claude_uses_haiku_model(self):
        """Tracker must record the haiku model, not sonnet."""
        import asyncio
        from unittest.mock import AsyncMock
        from app.llm.smart_query_parser import SmartQueryParser

        parser = SmartQueryParser(platform="google")
        mock_response = self._make_mock_response()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
                asyncio.run(parser._call_claude("show keyword data"))

        kwargs = mock_track.call_args.kwargs
        assert kwargs["model"] == "claude-haiku-4-5-20251001"

    def test_call_claude_populates_response_time_ms(self):
        """response_time_ms must be a positive integer in the tracker call."""
        import asyncio
        from unittest.mock import AsyncMock
        from app.llm.smart_query_parser import SmartQueryParser

        parser = SmartQueryParser(platform="google")
        mock_response = self._make_mock_response()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
                asyncio.run(parser._call_claude("test"))

        kwargs = mock_track.call_args.kwargs
        assert "response_time_ms" in kwargs
        assert isinstance(kwargs["response_time_ms"], int)
        assert kwargs["response_time_ms"] >= 0

    def test_call_claude_no_tracking_when_no_usage_attr(self):
        """If the response has no .usage attribute, TokenUsageTracker must NOT be called."""
        import asyncio
        from unittest.mock import AsyncMock
        from app.llm.smart_query_parser import SmartQueryParser

        parser = SmartQueryParser(platform="google")
        bare_response = MagicMock(spec=["content"])
        bare_response.content = [MagicMock(text="{}")]

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = bare_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage") as mock_track:
                asyncio.run(parser._call_claude("test"))

        mock_track.assert_not_called()

    def test_parse_forwards_user_id_org_id_to_call_claude(self):
        """parse() must forward user_id and organization_id down to _call_claude."""
        import asyncio
        from unittest.mock import AsyncMock, patch
        from app.llm.smart_query_parser import SmartQueryParser

        valid_json = (
            '{"facilities":[],'
            '"date_range":{"type":"last_30_days","start_date":null,"end_date":null},'
            '"intent":"performance","metrics":[],'
            '"confidence":{"intent":0.9,"date_range":0.9,"facilities":0.9}}'
        )

        parser = SmartQueryParser(platform="google")

        mock_call_claude = AsyncMock(return_value=valid_json)
        parser._call_claude = mock_call_claude

        with patch.object(parser, "_get_facility_aliases_text", return_value=""):
            with patch.object(parser, "_record_response_time"):
                with patch("app.services.parser_accuracy_service.ParserAccuracyService.log_parse"):
                    asyncio.run(parser.parse(
                        query="show campaign performance",
                        available_accounts=[{"name": "Wellness Haven", "account_id": "3362544966"}],
                        user_id=99,
                        organization_id=ORG_B,
                    ))

        mock_call_claude.assert_called_once()
        _, kwargs = mock_call_claude.call_args
        assert kwargs.get("user_id") == 99
        assert kwargs.get("organization_id") == ORG_B
