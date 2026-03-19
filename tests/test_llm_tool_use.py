"""
Tests for ClaudeService tool-use support.

Verifies the tool-use loop in generate_insight() and stream_insight():
- Tool loop executes and re-calls API with tool results
- max_tool_rounds cap prevents infinite loops
- Backward compat: tools=None works identically to before
- Streaming yields tool_executed events between rounds
"""

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

# Ensure project root is on sys.path (needed when running with --noconftest)
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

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

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tool-use-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_usage(input_tokens=100, output_tokens=50):
    usage = MagicMock()
    usage.input_tokens = input_tokens
    usage.output_tokens = output_tokens
    return usage


def _make_text_block(text):
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


def _make_tool_use_block(name, input_data, tool_id="tool_123"):
    block = MagicMock()
    block.type = "tool_use"
    block.name = name
    block.input = input_data
    block.id = tool_id
    return block


def _make_response(stop_reason, content_blocks, input_tokens=100, output_tokens=50):
    resp = MagicMock()
    resp.stop_reason = stop_reason
    resp.content = content_blocks
    resp.usage = _make_usage(input_tokens, output_tokens)
    return resp


# ---------------------------------------------------------------------------
# Tests for generate_insight with tools
# ---------------------------------------------------------------------------

class TestGenerateInsightToolUse:
    """Tests for the tool-use loop in generate_insight()."""

    @pytest.fixture(autouse=True)
    def setup(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()
        self.mock_client = MagicMock()
        # Bypass singleton __new__ by directly setting attributes
        service = ClaudeService.__new__(ClaudeService)
        service.client = self.mock_client
        service.model = "test-model"
        service.max_tokens = 16384
        service.api_key = "test"
        ClaudeService._instance = service
        ClaudeService._initialized = True
        self.service = service
        yield
        ClaudeService.reset()

    @pytest.mark.asyncio
    async def test_no_tools_backward_compat(self):
        """When tools=None, behavior is identical to before."""
        text_response = _make_response(
            "end_turn", [_make_text_block("Hello world")]
        )
        self.mock_client.messages.create = AsyncMock(return_value=text_response)

        result = await self.service.generate_insight(
            user_message="test",
            system_prompt="test prompt",
        )

        assert result == "Hello world"
        call_kwargs = self.mock_client.messages.create.call_args.kwargs
        assert "tools" not in call_kwargs

    @pytest.mark.asyncio
    async def test_tools_no_tool_use(self):
        """When tools provided but Claude doesn't call any, returns text directly."""
        text_response = _make_response(
            "end_turn", [_make_text_block("Direct answer")]
        )
        self.mock_client.messages.create = AsyncMock(return_value=text_response)

        tools = [{"name": "test_tool", "description": "test", "input_schema": {}}]
        result = await self.service.generate_insight(
            user_message="What is CPL?",
            system_prompt="test",
            tools=tools,
            tool_executor=AsyncMock(),
        )

        assert result == "Direct answer"
        call_kwargs = self.mock_client.messages.create.call_args.kwargs
        assert call_kwargs["tools"] == tools

    @pytest.mark.asyncio
    async def test_single_tool_round(self):
        """Claude calls one tool, then responds with text."""
        tool_block = _make_tool_use_block("fetch_data", {"date": "2026-01-01"})
        tool_response = _make_response("tool_use", [tool_block])
        text_response = _make_response("end_turn", [_make_text_block("Here is your data")])

        self.mock_client.messages.create = AsyncMock(
            side_effect=[tool_response, text_response]
        )

        mock_executor = AsyncMock(return_value=[
            {"type": "tool_result", "tool_use_id": "tool_123", "content": "data here"}
        ])

        tools = [{"name": "fetch_data", "description": "test", "input_schema": {}}]
        result = await self.service.generate_insight(
            user_message="show me data",
            system_prompt="test",
            tools=tools,
            tool_executor=mock_executor,
        )

        assert result == "Here is your data"
        assert self.mock_client.messages.create.call_count == 2
        mock_executor.assert_called_once()

    @pytest.mark.asyncio
    async def test_multiple_tool_rounds(self):
        """Claude calls tools across two rounds before responding."""
        tool_block_1 = _make_tool_use_block("get_facilities", {}, "t1")
        tool_block_2 = _make_tool_use_block("fetch_data", {"facility": "X"}, "t2")

        resp_1 = _make_response("tool_use", [tool_block_1])
        resp_2 = _make_response("tool_use", [tool_block_2])
        resp_3 = _make_response("end_turn", [_make_text_block("Final answer")])

        self.mock_client.messages.create = AsyncMock(
            side_effect=[resp_1, resp_2, resp_3]
        )

        mock_executor = AsyncMock(return_value=[
            {"type": "tool_result", "tool_use_id": "t", "content": "ok"}
        ])

        result = await self.service.generate_insight(
            user_message="test",
            system_prompt="test",
            tools=[{"name": "t", "description": "t", "input_schema": {}}],
            tool_executor=mock_executor,
        )

        assert result == "Final answer"
        assert self.mock_client.messages.create.call_count == 3
        assert mock_executor.call_count == 2

    @pytest.mark.asyncio
    async def test_max_tool_rounds_cap(self):
        """Tool loop stops after max_tool_rounds even if Claude keeps asking."""
        tool_block = _make_tool_use_block("infinite_tool", {})
        tool_response = _make_response("tool_use", [tool_block])

        self.mock_client.messages.create = AsyncMock(return_value=tool_response)

        mock_executor = AsyncMock(return_value=[
            {"type": "tool_result", "tool_use_id": "tool_123", "content": "ok"}
        ])

        result = await self.service.generate_insight(
            user_message="test",
            system_prompt="test",
            tools=[{"name": "t", "description": "t", "input_schema": {}}],
            tool_executor=mock_executor,
            max_tool_rounds=3,
        )

        # Should have initial call + 3 rounds = 4 total API calls
        assert self.mock_client.messages.create.call_count == 4
        assert mock_executor.call_count == 3

    @pytest.mark.asyncio
    async def test_tools_without_executor_no_loop(self):
        """If tools provided but no executor, tool_use responses aren't looped."""
        tool_block = _make_tool_use_block("some_tool", {})
        tool_response = _make_response("tool_use", [tool_block])

        self.mock_client.messages.create = AsyncMock(return_value=tool_response)

        result = await self.service.generate_insight(
            user_message="test",
            system_prompt="test",
            tools=[{"name": "t", "description": "t", "input_schema": {}}],
        )

        assert self.mock_client.messages.create.call_count == 1


# ---------------------------------------------------------------------------
# Tests for stream_insight with tools
# ---------------------------------------------------------------------------

class TestStreamInsightToolUse:
    """Tests for tool-use in stream_insight()."""

    @pytest.fixture(autouse=True)
    def setup(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()
        self.mock_client = MagicMock()
        # Bypass singleton __new__ by directly setting attributes
        service = ClaudeService.__new__(ClaudeService)
        service.client = self.mock_client
        service.model = "test-model"
        service.max_tokens = 16384
        service.api_key = "test"
        ClaudeService._instance = service
        ClaudeService._initialized = True
        self.service = service
        yield
        ClaudeService.reset()

    @pytest.mark.asyncio
    async def test_no_tools_streams_normally(self):
        """Without tools, stream_insight yields text chunks as before."""
        mock_stream = MagicMock()

        async def _text_stream():
            yield "chunk1"
            yield "chunk2"

        mock_stream.text_stream = _text_stream()
        final_msg = MagicMock()
        final_msg.usage = _make_usage()
        mock_stream.get_final_message = AsyncMock(return_value=final_msg)

        mock_ctx = MagicMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=mock_stream)
        mock_ctx.__aexit__ = AsyncMock(return_value=False)
        self.mock_client.messages.stream = MagicMock(return_value=mock_ctx)

        chunks = []
        async for chunk in self.service.stream_insight(
            user_message="test",
            system_prompt="test",
        ):
            chunks.append(chunk)

        assert chunks == ["chunk1", "chunk2"]
        call_kwargs = self.mock_client.messages.stream.call_args.kwargs
        assert "tools" not in call_kwargs

    @pytest.mark.asyncio
    async def test_tool_use_yields_events_then_text(self):
        """With tools, yields tool_executed events then final text."""
        tool_block = _make_tool_use_block("fetch_meta", {"start": "2026-01-01"})
        tool_response = _make_response("tool_use", [tool_block])
        text_response = _make_response(
            "end_turn", [_make_text_block("Your Meta data shows...")]
        )

        self.mock_client.messages.create = AsyncMock(
            side_effect=[tool_response, text_response]
        )

        mock_executor = AsyncMock(return_value=[
            {"type": "tool_result", "tool_use_id": "tool_123", "content": "data"}
        ])

        tools = [{"name": "fetch_meta", "description": "t", "input_schema": {}}]

        events = []
        async for event in self.service.stream_insight(
            user_message="show meta data",
            system_prompt="test",
            tools=tools,
            tool_executor=mock_executor,
        ):
            events.append(event)

        # First event should be tool_executed dict
        assert isinstance(events[0], dict)
        assert events[0]["type"] == "tool_executed"
        assert events[0]["tool"] == "fetch_meta"

        # Second event should be the text content
        assert events[1] == "Your Meta data shows..."

    @pytest.mark.asyncio
    async def test_tool_use_multiple_tools_parallel(self):
        """When Claude requests multiple tools at once, all are reported."""
        tool_block_1 = _make_tool_use_block("fetch_google", {}, "t1")
        tool_block_2 = _make_tool_use_block("fetch_meta", {}, "t2")
        tool_response = _make_response("tool_use", [tool_block_1, tool_block_2])
        text_response = _make_response(
            "end_turn", [_make_text_block("Cross-platform analysis")]
        )

        self.mock_client.messages.create = AsyncMock(
            side_effect=[tool_response, text_response]
        )

        mock_executor = AsyncMock(return_value=[
            {"type": "tool_result", "tool_use_id": "t1", "content": "google data"},
            {"type": "tool_result", "tool_use_id": "t2", "content": "meta data"},
        ])

        tools = [
            {"name": "fetch_google", "description": "t", "input_schema": {}},
            {"name": "fetch_meta", "description": "t", "input_schema": {}},
        ]

        events = []
        async for event in self.service.stream_insight(
            user_message="compare platforms",
            system_prompt="test",
            tools=tools,
            tool_executor=mock_executor,
        ):
            events.append(event)

        tool_events = [e for e in events if isinstance(e, dict)]
        text_events = [e for e in events if isinstance(e, str)]

        assert len(tool_events) == 2
        assert {e["tool"] for e in tool_events} == {"fetch_google", "fetch_meta"}
        assert text_events == ["Cross-platform analysis"]

    @pytest.mark.asyncio
    async def test_stream_max_tool_rounds_cap(self):
        """Stream tool loop respects max_tool_rounds."""
        tool_block = _make_tool_use_block("loop_tool", {})
        tool_response = _make_response("tool_use", [tool_block])

        self.mock_client.messages.create = AsyncMock(return_value=tool_response)

        mock_executor = AsyncMock(return_value=[
            {"type": "tool_result", "tool_use_id": "tool_123", "content": "ok"}
        ])

        events = []
        async for event in self.service.stream_insight(
            user_message="test",
            system_prompt="test",
            tools=[{"name": "t", "description": "t", "input_schema": {}}],
            tool_executor=mock_executor,
            max_tool_rounds=2,
        ):
            events.append(event)

        tool_events = [e for e in events if isinstance(e, dict)]
        assert len(tool_events) == 2
        assert mock_executor.call_count == 2
