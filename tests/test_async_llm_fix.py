"""
Tests for task 86e03k74g — async LLM event loop blocking fix.

Verifies:
  1. generate_insight() uses asyncio.to_thread() — sync .create() is off-loaded to thread pool
  2. stream_insight() uses async_client.messages.stream — not the sync streaming context manager
  3. async_client is initialized in the normal init path
  4. DI (injected client) path also exposes async_client
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-async-llm-fix-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import pytest
from unittest.mock import MagicMock, AsyncMock, patch, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_sync_response(input_tokens=100, output_tokens=50, text="Test insight"):
    resp = MagicMock()
    resp.usage.input_tokens = input_tokens
    resp.usage.output_tokens = output_tokens
    resp.content = [MagicMock(text=text)]
    return resp


def _make_stream_final_message(input_tokens=80, output_tokens=40):
    msg = MagicMock()
    msg.usage.input_tokens = input_tokens
    msg.usage.output_tokens = output_tokens
    return msg


def _build_service(mock_client=None, mock_async_client=None):
    """Build a ClaudeService instance bypassing the singleton, for test isolation."""
    from app.llm.llm_service import ClaudeService
    ClaudeService.reset()
    svc = object.__new__(ClaudeService)
    svc.client = mock_client or MagicMock()
    svc.async_client = mock_async_client or AsyncMock()
    svc.model = "claude-sonnet-4-5-20250929"
    svc.max_tokens = 4096
    svc.api_key = "test"
    ClaudeService._instance = svc
    ClaudeService._initialized = True
    return svc


# ---------------------------------------------------------------------------
# 1. generate_insight() — must use asyncio.to_thread, not bare .create()
# ---------------------------------------------------------------------------

class TestGenerateInsightUsesThread:
    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()

    def test_to_thread_is_called_with_create(self):
        """asyncio.to_thread must be called with self.client.messages.create as the callable."""
        mock_response = _make_sync_response()
        svc = _build_service()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                    with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                        asyncio.run(svc.generate_insight(
                            user_message="How are my campaigns?",
                            system_prompt="You are a marketing analyst.",
                        ))

        mock_thread.assert_called_once()
        # First positional arg must be the sync create callable
        assert mock_thread.call_args[0][0] == svc.client.messages.create

    def test_sync_create_not_called_directly(self):
        """self.client.messages.create must NOT be called directly (only via to_thread)."""
        mock_response = _make_sync_response()
        svc = _build_service()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                    with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                        asyncio.run(svc.generate_insight(
                            user_message="Show keyword performance.",
                            system_prompt="You are a marketing analyst.",
                        ))

        # The sync client's .create must not have been called directly
        svc.client.messages.create.assert_not_called()

    def test_returns_claude_response_text(self):
        """generate_insight() must return the text from Claude's response."""
        expected = "Campaign performance is strong."
        mock_response = _make_sync_response(text=expected)
        svc = _build_service()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                    with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                        result = asyncio.run(svc.generate_insight(
                            user_message="How are campaigns?",
                            system_prompt="You are a marketing analyst.",
                        ))

        assert result == expected

    def test_to_thread_receives_correct_kwargs(self):
        """asyncio.to_thread must forward model, max_tokens, system, messages to .create."""
        mock_response = _make_sync_response()
        svc = _build_service()

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.return_value = mock_response
            with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                    with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                        asyncio.run(svc.generate_insight(
                            user_message="Test query",
                            system_prompt="System instructions.",
                        ))

        kwargs = mock_thread.call_args[1]
        assert kwargs["model"] == svc.model
        assert kwargs["max_tokens"] == svc.max_tokens
        assert "system" in kwargs
        assert "messages" in kwargs


# ---------------------------------------------------------------------------
# 2. stream_insight() — must use async_client.messages.stream, not sync .stream()
# ---------------------------------------------------------------------------

class _AsyncTextStream:
    """Minimal async iterator yielding text chunks."""

    def __init__(self, chunks):
        self._chunks = iter(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._chunks)
        except StopIteration:
            raise StopAsyncIteration


class _AsyncStreamContext:
    """Mock for `async with async_client.messages.stream(...) as stream:`."""

    def __init__(self, chunks, final_message):
        self.text_stream = _AsyncTextStream(chunks)
        self._final_message = final_message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def get_final_message(self):
        return self._final_message


class TestStreamInsightUsesAsyncClient:
    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()

    def test_async_client_stream_is_called(self):
        """async_client.messages.stream must be called, not sync client.messages.stream."""
        chunks = ["Hello", " world", "!"]
        final = _make_stream_final_message()
        mock_async_client = MagicMock()
        mock_async_client.messages.stream.return_value = _AsyncStreamContext(chunks, final)

        svc = _build_service(mock_async_client=mock_async_client)

        with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
            with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                    async def _collect():
                        result = []
                        async for chunk in svc.stream_insight(
                            user_message="Stream test",
                            system_prompt="You are a marketing analyst.",
                        ):
                            result.append(chunk)
                        return result

                    collected = asyncio.run(_collect())

        mock_async_client.messages.stream.assert_called_once()
        assert collected == chunks

    def test_sync_client_stream_not_called(self):
        """sync client.messages.stream must NOT be called during stream_insight."""
        chunks = ["A", "B"]
        final = _make_stream_final_message()
        mock_async_client = MagicMock()
        mock_async_client.messages.stream.return_value = _AsyncStreamContext(chunks, final)

        svc = _build_service(mock_async_client=mock_async_client)

        with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
            with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                    async def _run():
                        async for _ in svc.stream_insight(
                            user_message="Stream test",
                            system_prompt="You are a marketing analyst.",
                        ):
                            pass

                    asyncio.run(_run())

        svc.client.messages.stream.assert_not_called()

    def test_chunks_are_yielded_in_order(self):
        """stream_insight must yield chunks in the same order as the async stream."""
        chunks = ["Campaign ", "spend ", "is ", "$20k."]
        final = _make_stream_final_message()
        mock_async_client = MagicMock()
        mock_async_client.messages.stream.return_value = _AsyncStreamContext(chunks, final)

        svc = _build_service(mock_async_client=mock_async_client)

        with patch("app.services.token_usage_service.TokenUsageTracker.track_usage"):
            with patch("app.services.llm_quota_service.LLMQuotaService.increment_query"):
                with patch("app.services.llm_quota_service.LLMQuotaService.increment_tokens"):
                    async def _collect():
                        result = []
                        async for chunk in svc.stream_insight(
                            user_message="What is my total spend?",
                            system_prompt="You are a marketing analyst.",
                        ):
                            result.append(chunk)
                        return result

                    result = asyncio.run(_collect())

        assert result == chunks
        assert "".join(result) == "Campaign spend is $20k."


# ---------------------------------------------------------------------------
# 3. async_client initialization
# ---------------------------------------------------------------------------

class TestAsyncClientInitialization:
    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()

    def test_normal_init_sets_async_client(self):
        """When initialized normally (not DI), async_client must be an AsyncAnthropic instance."""
        import anthropic
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()

        with patch("anthropic.Anthropic"):
            with patch("anthropic.AsyncAnthropic") as mock_async_cls:
                mock_async_instance = MagicMock()
                mock_async_cls.return_value = mock_async_instance
                with patch("app.core.config.settings") as mock_settings:
                    mock_settings.ANTHROPIC_API_KEY = "sk-test"
                    mock_settings.LLM_TIMEOUT_SECONDS = 90
                    mock_settings.LLM_CONNECT_TIMEOUT_SECONDS = 10
                    mock_settings.ANTHROPIC_MODEL = "claude-sonnet-4-5-20250929"
                    mock_settings.ANTHROPIC_MAX_TOKENS = 4096
                    svc = ClaudeService()

        assert svc.async_client is mock_async_instance
        mock_async_cls.assert_called_once()

    def test_di_path_sets_async_client_to_injected_client(self):
        """When a client is injected (DI path), async_client must equal the injected client.

        Python 3.9 __new__ doesn't accept kwargs; call __init__ directly on a
        pre-constructed instance to test the DI wiring in isolation.
        """
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()

        mock_client = MagicMock()
        svc = object.__new__(ClaudeService)
        svc.__init__(client=mock_client)

        assert svc.async_client is mock_client
        assert svc.client is mock_client

    def test_async_and_sync_clients_are_separate_in_normal_init(self):
        """In normal init, async_client and client must be separate instances."""
        from app.llm.llm_service import ClaudeService
        ClaudeService.reset()

        mock_sync = MagicMock()
        mock_async = MagicMock()

        with patch("anthropic.Anthropic", return_value=mock_sync):
            with patch("anthropic.AsyncAnthropic", return_value=mock_async):
                with patch("app.core.config.settings") as mock_settings:
                    mock_settings.ANTHROPIC_API_KEY = "sk-test"
                    mock_settings.LLM_TIMEOUT_SECONDS = 90
                    mock_settings.LLM_CONNECT_TIMEOUT_SECONDS = 10
                    mock_settings.ANTHROPIC_MODEL = "claude-sonnet-4-5-20250929"
                    mock_settings.ANTHROPIC_MAX_TOKENS = 4096
                    svc = ClaudeService()

        assert svc.client is mock_sync
        assert svc.async_client is mock_async
        assert svc.client is not svc.async_client
