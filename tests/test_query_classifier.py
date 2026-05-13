"""
Tests for app.llm.query_classifier.

Covers:
- Heuristic positive/negative cases per intent
- Priority resolution when multiple intents match
- Empty/whitespace input -> unknown
- LLM fallback NOT called on heuristic hit
- LLM fallback IS called when heuristic returns None and env gate is on
- LLM failure -> unknown
- The 5 manual E2E queries from the Phase 2 plan

Async tests are wrapped in asyncio.run() so they pass with or without
pytest-asyncio installed (some local containers don't have it).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

# Ensure project root is on sys.path so `app...` imports resolve.
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Match the env-var setup pattern used by tests/test_analyst_api.py so the
# config module loads without requiring real secrets.
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-classifier-tests-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.llm.query_classifier import (  # noqa: E402
    ClassificationResult,
    _heuristic_match,
    classify_query,
)


def _run(coro):
    """Run an async coroutine to completion in a fresh event loop.

    We don't rely on pytest-asyncio because some dev environments don't
    install it. Each call gets its own loop so tests stay isolated.
    """
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ---------------------------------------------------------------------------
# Fixture: positive + negative examples per intent
# ---------------------------------------------------------------------------

# Positive examples are expected to classify to the keyed intent. Negative
# examples are NOT expected to classify to that intent (they may match a
# different intent, or none).
INTENT_FIXTURES = {
    "comparison": {
        "positive": [
            "Compare Google Ads vs Meta CPL last 14 days",
            "Which one performs better, Google or Meta?",
            "Head-to-head comparison of campaigns",
            "How does Google compare to Meta?",
        ],
        "negative": [
            "What was Google spend yesterday?",
        ],
    },
    "trend": {
        "positive": [
            "Show me spend trends over the last 30 days",
            "What's the week over week change in CPL?",
            "Plot CPL over time",
            "How is spend trending?",
        ],
        "negative": [
            "How do I configure Salesforce?",
        ],
    },
    "diagnostic": {
        "positive": [
            "Why is CPL up this week?",
            "What caused the spike in spend?",
            "Why did conversions drop yesterday?",
            "Root cause for the CPL spike",
        ],
        "negative": [
            "Show me Google spend yesterday",
        ],
    },
    "kpi_check": {
        "positive": [
            "What was Google spend yesterday?",
            "Show me current CPL",
            "How much did we spend today?",
            "Tell me this month's leads",
        ],
        "negative": [
            "Why did spend drop yesterday?",
        ],
    },
    "how_to": {
        "positive": [
            "How do I read the Salesforce funnel?",
            "How to configure the auto dialer?",
            "Walkthrough for setting up Meta Ads",
            "Steps to set up a new campaign",
        ],
        "negative": [
            "What was Google spend yesterday?",
        ],
    },
}


# ---------------------------------------------------------------------------
# Heuristic positive cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "intent,query",
    [
        (intent, q)
        for intent, data in INTENT_FIXTURES.items()
        for q in data["positive"]
    ],
)
def test_heuristic_positive(intent: str, query: str) -> None:
    result = _heuristic_match(query)
    assert result is not None, f"Expected heuristic to match {query!r}"
    assert result.intent == intent, (
        f"Expected intent {intent!r} for {query!r}, got {result.intent!r} "
        f"(signals: {result.signals})"
    )
    assert result.confidence >= 0.6, (
        f"Confidence {result.confidence} too low for {query!r}"
    )
    assert result.source == "heuristic"
    assert result.signals, "Expected at least one matched signal"


# ---------------------------------------------------------------------------
# Heuristic negative cases — confirm we don't misclassify these as the keyed
# intent. They may legitimately match a different intent.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "intent,query",
    [
        (intent, q)
        for intent, data in INTENT_FIXTURES.items()
        for q in data["negative"]
    ],
)
def test_heuristic_negative(intent: str, query: str) -> None:
    result = _heuristic_match(query)
    if result is not None:
        assert result.intent != intent, (
            f"Did NOT expect intent {intent!r} for {query!r} "
            f"(signals: {result.signals})"
        )


# ---------------------------------------------------------------------------
# Priority / confidence resolution
# ---------------------------------------------------------------------------


def test_priority_compare_beats_trend() -> None:
    """compare CPL trends over time -> comparison wins over trend."""
    result = _heuristic_match("compare CPL trends over time")
    assert result is not None
    assert result.intent == "comparison"
    # Both intents should have shown up in signals for debug.
    sig_str = " ".join(result.signals)
    assert "comparison:" in sig_str
    assert "trend:" in sig_str


def test_priority_diagnostic_beats_trend() -> None:
    """why did CPL trend down -> diagnostic wins over trend on confidence."""
    result = _heuristic_match("why did CPL trend down last week")
    assert result is not None
    assert result.intent == "diagnostic"


def test_priority_diagnostic_beats_kpi_check() -> None:
    """'what caused' should be diagnostic, not kpi_check."""
    result = _heuristic_match("what caused CPL to spike?")
    assert result is not None
    assert result.intent == "diagnostic"


def test_priority_how_to_beats_kpi_check() -> None:
    """'how do I' should be how_to, not kpi_check (despite 'how' overlap)."""
    result = _heuristic_match("how do I read the Salesforce funnel?")
    assert result is not None
    assert result.intent == "how_to"


# ---------------------------------------------------------------------------
# Manual E2E queries from the Phase 2 plan
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query,expected",
    [
        ("Compare Google Ads vs Meta CPL last 14 days", "comparison"),
        ("Show me spend trends over the last 30 days", "trend"),
        ("Why is CPL up this week?", "diagnostic"),
        ("What was Google spend yesterday?", "kpi_check"),
        ("How do I read the Salesforce funnel?", "how_to"),
    ],
)
def test_manual_e2e_queries(query: str, expected: str) -> None:
    result = _run(classify_query(query))
    assert result.intent == expected, (
        f"Expected {expected!r} for {query!r}, got {result.intent!r} "
        f"(signals: {result.signals}, source: {result.source})"
    )


# ---------------------------------------------------------------------------
# Empty / whitespace
# ---------------------------------------------------------------------------


def test_empty_string_is_unknown() -> None:
    result = _run(classify_query(""))
    assert result.intent == "unknown"
    assert result.confidence == 0.0
    assert result.source == "default"


def test_whitespace_only_is_unknown() -> None:
    result = _run(classify_query("   \n\t  "))
    assert result.intent == "unknown"
    assert result.confidence == 0.0
    assert result.source == "default"


# ---------------------------------------------------------------------------
# LLM fallback gating
# ---------------------------------------------------------------------------


def test_llm_not_called_when_heuristic_matches() -> None:
    """If the heuristic returns a result, _llm_classify must not be invoked."""
    with patch(
        "app.llm.query_classifier._llm_classify", new_callable=AsyncMock
    ) as mock_llm:
        # Force the env gate ON so we can prove gating-on isn't enough on its own.
        with patch.dict(os.environ, {"ANALYST_PHASE2_LLM_FALLBACK": "1"}):
            result = _run(classify_query("Compare Google vs Meta CPL"))

    assert result.intent == "comparison"
    assert result.source == "heuristic"
    mock_llm.assert_not_awaited()


def test_llm_called_when_heuristic_misses_and_gate_on() -> None:
    """Heuristic miss + gate ON -> LLM fallback is invoked and result is used."""
    fake_result = ClassificationResult(
        intent="comparison",
        confidence=0.7,
        signals=["llm:comparison"],
        source="llm",
    )
    with patch(
        "app.llm.query_classifier._llm_classify",
        new_callable=AsyncMock,
        return_value=fake_result,
    ) as mock_llm:
        with patch.dict(os.environ, {"ANALYST_PHASE2_LLM_FALLBACK": "1"}):
            # A query the heuristic can't classify (no triggers).
            result = _run(classify_query("blargh florp xyzzy"))

    mock_llm.assert_awaited_once()
    assert result.intent == "comparison"
    assert result.source == "llm"
    assert result.confidence == 0.7


def test_llm_not_called_when_gate_off() -> None:
    """Heuristic miss + gate OFF -> stay with default 'unknown'."""
    with patch(
        "app.llm.query_classifier._llm_classify", new_callable=AsyncMock
    ) as mock_llm:
        with patch.dict(os.environ, {"ANALYST_PHASE2_LLM_FALLBACK": "0"}):
            result = _run(classify_query("blargh florp xyzzy"))

    mock_llm.assert_not_awaited()
    assert result.intent == "unknown"
    assert result.confidence == 0.0
    assert result.source == "default"


def test_llm_failure_falls_back_to_unknown() -> None:
    """When _llm_classify returns None (failure), result is 'unknown'."""
    with patch(
        "app.llm.query_classifier._llm_classify",
        new_callable=AsyncMock,
        return_value=None,
    ) as mock_llm:
        with patch.dict(os.environ, {"ANALYST_PHASE2_LLM_FALLBACK": "1"}):
            result = _run(classify_query("blargh florp xyzzy"))

    mock_llm.assert_awaited_once()
    assert result.intent == "unknown"
    assert result.source == "default"


# ---------------------------------------------------------------------------
# LLM fallback: real anthropic client mock (proves the parsing code path)
# ---------------------------------------------------------------------------


def _make_fake_anthropic(text_or_exc):
    """Build a fake `anthropic` module whose AsyncAnthropic().messages.create
    returns a response with content=[Block(text=text)] — or raises if given
    an Exception instance.
    """

    class _FakeBlock:
        def __init__(self, text: str) -> None:
            self.text = text

    class _FakeResponse:
        def __init__(self, text: str) -> None:
            self.content = [_FakeBlock(text)]

    fake_messages = AsyncMock()
    if isinstance(text_or_exc, Exception):
        fake_messages.create = AsyncMock(side_effect=text_or_exc)
    else:
        fake_messages.create = AsyncMock(return_value=_FakeResponse(text_or_exc))

    fake_client = AsyncMock()
    fake_client.messages = fake_messages

    fake_anthropic = type("FakeAnthropic", (), {})()
    fake_anthropic.AsyncAnthropic = lambda: fake_client  # type: ignore[attr-defined]
    return fake_anthropic, fake_messages


def test_llm_classify_parses_label_from_anthropic_response() -> None:
    """Mock anthropic.AsyncAnthropic to return 'comparison' and assert
    _llm_classify parses it correctly.
    """
    from app.llm import query_classifier as qc

    fake_anthropic, fake_messages = _make_fake_anthropic("comparison")

    with patch.dict(sys.modules, {"anthropic": fake_anthropic}):
        result = _run(qc._llm_classify("anything"))

    assert result is not None
    assert result.intent == "comparison"
    assert result.source == "llm"
    assert result.confidence == 0.7
    fake_messages.create.assert_awaited_once()


def test_llm_classify_rejects_unknown_label() -> None:
    """If Haiku returns a label outside the 5 known intents, return None."""
    from app.llm import query_classifier as qc

    fake_anthropic, _ = _make_fake_anthropic("nonsense")

    with patch.dict(sys.modules, {"anthropic": fake_anthropic}):
        result = _run(qc._llm_classify("anything"))

    assert result is None


def test_llm_classify_handles_network_exception() -> None:
    """Any exception in the LLM path returns None (caller treats as unknown)."""
    from app.llm import query_classifier as qc

    fake_anthropic, _ = _make_fake_anthropic(RuntimeError("boom"))

    with patch.dict(sys.modules, {"anthropic": fake_anthropic}):
        result = _run(qc._llm_classify("anything"))

    assert result is None


# ---------------------------------------------------------------------------
# conversation_history is accepted but ignored
# ---------------------------------------------------------------------------


def test_conversation_history_accepted() -> None:
    """The signature accepts conversation_history without choking."""
    history = [{"role": "user", "content": "earlier turn"}]
    result = _run(
        classify_query("Compare Google vs Meta CPL", conversation_history=history)
    )
    assert result.intent == "comparison"
