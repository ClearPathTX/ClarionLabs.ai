"""
Tests for task 86e09pm59 — generate_insight() must not block the FastAPI event loop.

Root cause:
    ClaudeService used anthropic.Anthropic (sync) inside an async def.
    Calling self.client.messages.create() without await blocks the entire
    event loop for 2–10s. Every other request queues behind it.

Fix:
    Switched to anthropic.AsyncAnthropic + await self.client.messages.create().

These tests prove the fix is correct by:

    A. Client class — production init must use AsyncAnthropic, not Anthropic
    B. Awaitable — generate_insight() is a coroutine and resolves via async mock
    C. Args forwarded — model, system prompt, and messages reach messages.create()
    D. Concurrency — 5 simultaneous calls complete in ~1× delay, not 5× delay
                     (the definitive proof that the event loop is no longer blocked)
    E. validate_connection() — uses await directly, no more run_in_executor workaround
"""

import asyncio
import os
import time

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-async-llm-fix-32charsx")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import anthropic
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_service(mock_client=None, model="claude-test", max_tokens=4096):
    """
    Build a ClaudeService with an injected mock client.
    Bypasses __new__ and __init__ so no ANTHROPIC_API_KEY is required.
    Resets the singleton so each test gets a clean instance.
    """
    from app.llm.llm_service import ClaudeService
    ClaudeService._instance = None
    ClaudeService._initialized = False
    svc = object.__new__(ClaudeService)
    svc.client = mock_client or MagicMock()
    svc.model = model
    svc.max_tokens = max_tokens
    svc.api_key = "test"
    ClaudeService._instance = svc
    ClaudeService._initialized = True
    return svc


def _fake_response(text="Campaign spend was $1,234."):
    """Minimal Anthropic response object."""
    resp = MagicMock()
    resp.content = [MagicMock(text=text)]
    resp.usage = MagicMock(input_tokens=100, output_tokens=50)
    return resp


def _patch_sidecars():
    """
    Context manager that silences everything except the client call.
    Patches CircuitBreaker, TokenUsageTracker, LLMQuotaService so tests
    only care about the async client behaviour.
    """
    return (
        patch("app.llm.llm_service.CircuitBreaker",
              return_value=MagicMock(check=MagicMock(), record_success=MagicMock())),
        patch("app.llm.llm_service.TokenUsageTracker"),
        patch("app.llm.llm_service.LLMQuotaService"),
    )


# ---------------------------------------------------------------------------
# A. Client class
# ---------------------------------------------------------------------------

class TestClientIsAsync:
    """
    The production ClaudeService must create an AsyncAnthropic client,
    never the sync Anthropic class.
    """

    def test_production_init_uses_async_anthropic(self):
        """
        ClaudeService.__init__ must call anthropic.AsyncAnthropic(), not
        anthropic.Anthropic(). If this fails, the event loop is still blocked.
        """
        from app.llm.llm_service import ClaudeService
        ClaudeService._instance = None
        ClaudeService._initialized = False

        with patch("app.llm.llm_service.anthropic") as mock_anthropic, \
             patch("app.llm.llm_service.settings") as mock_settings, \
             patch("app.llm.llm_service.httpx"):
            mock_settings.ANTHROPIC_API_KEY = "sk-ant-fake"
            mock_settings.LLM_TIMEOUT_SECONDS = 30
            mock_settings.LLM_CONNECT_TIMEOUT_SECONDS = 5
            mock_settings.ANTHROPIC_MODEL = "claude-test"
            mock_settings.ANTHROPIC_MAX_TOKENS = 4096

            ClaudeService()

            mock_anthropic.AsyncAnthropic.assert_called_once()
            mock_anthropic.Anthropic.assert_not_called(), (
                "Sync anthropic.Anthropic must NOT be called — it blocks the event loop"
            )

    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService._instance = None
        ClaudeService._initialized = False


# ---------------------------------------------------------------------------
# B. Awaitable
# ---------------------------------------------------------------------------

class TestGenerateInsightIsAwaitable:
    """generate_insight() must be a coroutine wired to an async client."""

    def test_generate_insight_is_a_coroutine_function(self):
        """
        If generate_insight is not async def, calling it returns a value
        immediately (blocking). asyncio.iscoroutinefunction catches that.
        """
        import inspect
        from app.llm.llm_service import ClaudeService
        assert inspect.iscoroutinefunction(ClaudeService.generate_insight), (
            "generate_insight must be declared async def"
        )

    def test_generate_insight_resolves_via_async_mock(self):
        """
        With an AsyncMock client, await generate_insight() must complete and
        return the mocked text. Proves the await chain is wired end-to-end.
        """
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(return_value=_fake_response())
        svc = _make_service(mock_client)

        cb, tu, qs = _patch_sidecars()
        with cb, tu, qs:
            result = asyncio.run(
                svc.generate_insight("What was my spend?",
                                     system_prompt="You are an analyst.")
            )

        assert result == "Campaign spend was $1,234."
        mock_client.messages.create.assert_awaited_once()

    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService._instance = None
        ClaudeService._initialized = False


# ---------------------------------------------------------------------------
# C. Args forwarded correctly
# ---------------------------------------------------------------------------

class TestArgsForwarded:
    """
    generate_insight() must forward the right values to messages.create().
    Regression guard — if model, system, or messages are dropped, Claude
    gets garbage context and returns hallucinated answers.
    """

    def test_model_system_and_messages_reach_client(self):
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(return_value=_fake_response())
        svc = _make_service(mock_client, model="claude-sonnet-test", max_tokens=1024)

        cb, tu, qs = _patch_sidecars()
        with cb, tu, qs:
            asyncio.run(
                svc.generate_insight("What is my ROAS?",
                                     system_prompt="You are a marketing analyst.")
            )

        kwargs = mock_client.messages.create.call_args.kwargs
        assert kwargs["model"] == "claude-sonnet-test"
        assert kwargs["max_tokens"] == 1024
        assert "You are a marketing analyst." in kwargs["system"]
        assert any(
            "What is my ROAS?" in m.get("content", "")
            for m in kwargs["messages"]
        )

    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService._instance = None
        ClaudeService._initialized = False


# ---------------------------------------------------------------------------
# D. Concurrency — the definitive proof
# ---------------------------------------------------------------------------

class TestEventLoopNotBlocked:
    """
    The most important test.

    We simulate N simultaneous AI Analyst requests via asyncio.gather().
    Each mock API call sleeps for DELAY seconds (simulating a real Anthropic RTT).

    Non-blocking (after fix):
        The event loop services all coroutines concurrently.
        Total wall time ≈ 1× DELAY.

    Blocking (before fix, using sync Anthropic):
        The event loop is held for the full duration of each call.
        Total wall time ≈ N× DELAY.

    We assert total time < 3× DELAY to leave headroom for CI variance.
    Sequential (broken) time would be 5× DELAY = 0.25s.
    """

    DELAY = 0.05        # 50ms per simulated API call
    CONCURRENCY = 5
    MAX_WALL_TIME = DELAY * 3   # pass threshold: ~150ms

    def test_concurrent_calls_overlap_not_queue(self):
        async def slow_api(*args, **kwargs):
            await asyncio.sleep(self.DELAY)
            return _fake_response(text="insight")

        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(side_effect=slow_api)
        svc = _make_service(mock_client)

        async def run():
            cb, tu, qs = _patch_sidecars()
            with cb, tu, qs:
                coros = [
                    svc.generate_insight(f"query {i}",
                                         system_prompt="You are an analyst.")
                    for i in range(self.CONCURRENCY)
                ]
                t0 = time.perf_counter()
                results = await asyncio.gather(*coros)
                return results, time.perf_counter() - t0

        results, elapsed = asyncio.run(run())

        sequential_time = self.DELAY * self.CONCURRENCY

        assert len(results) == self.CONCURRENCY, "All calls must complete"
        assert all(r == "insight" for r in results), "All must return the mocked response"
        assert elapsed < self.MAX_WALL_TIME, (
            f"\n"
            f"  Elapsed:    {elapsed:.3f}s\n"
            f"  Threshold:  {self.MAX_WALL_TIME:.3f}s  (3× per-call delay)\n"
            f"  Sequential: {sequential_time:.3f}s  (what the broken version would take)\n"
            f"\n"
            f"  The event loop is still being blocked. "
            f"  Check that AsyncAnthropic is used and messages.create is awaited."
        )

    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService._instance = None
        ClaudeService._initialized = False


# ---------------------------------------------------------------------------
# E. validate_connection() uses await directly
# ---------------------------------------------------------------------------

class TestValidateConnectionAsync:
    """
    validate_connection() previously worked around the sync client via
    loop.run_in_executor. After the fix it simply awaits the async client.
    Both the happy path and error paths must still work correctly.
    """

    def test_healthy_response_returns_healthy_status(self):
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(return_value=MagicMock())
        svc = _make_service(mock_client)

        result = asyncio.run(svc.validate_connection())

        assert result["status"] == "healthy"
        assert result["error_category"] is None
        mock_client.messages.create.assert_awaited_once()

    def test_timeout_is_caught_and_returns_degraded(self):
        """
        APITimeoutError must be categorised as degraded, not unhealthy.
        Regression: APITimeoutError IS a subclass of APIConnectionError —
        must be caught by the timeout handler first.
        """
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(
            side_effect=anthropic.APITimeoutError(request=MagicMock())
        )
        svc = _make_service(mock_client)

        result = asyncio.run(svc.validate_connection())

        assert result["status"] == "degraded"
        assert result["error_category"] == "timeout"

    def test_auth_error_returns_unhealthy(self):
        mock_client = MagicMock()
        mock_client.messages.create = AsyncMock(
            side_effect=anthropic.AuthenticationError(
                message="invalid key", response=MagicMock(), body={}
            )
        )
        svc = _make_service(mock_client)

        result = asyncio.run(svc.validate_connection())

        assert result["status"] == "unhealthy"
        assert result["error_category"] == "auth_error"

    def teardown_method(self):
        from app.llm.llm_service import ClaudeService
        ClaudeService._instance = None
        ClaudeService._initialized = False
