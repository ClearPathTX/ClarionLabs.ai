"""Phase 8 Track A1 — `hypothesis` query-intent classifier tests.

Verifies the heuristic patterns introduced in Phase 8 fire for the canonical
hypothesis-shaped queries and don't false-fire on neutral questions. The
LLM-fallback path is mocked at the boundary; we don't call Anthropic in tests.
"""
from __future__ import annotations

import asyncio

import pytest

from app.llm.query_classifier import classify_query


def _classify_sync(message: str) -> str:
    """Run the async classifier and return the intent string."""
    result = asyncio.run(classify_query(message))
    return result.intent


# ---------------------------------------------------------------------------
# Hypothesis patterns fire
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "I think Tuesday spend is wasted because lead quality drops",
    "I believe Phoenix Search is overspending",
    "I suspect the new ad set is cannibalizing the others",
    "My theory is that we're paying twice for the same lead",
    "My hunch is the budget cap is hurting us",
    "Is it true that CPL is highest on Tuesdays?",
    "Is it true that admit rate dropped after the rebrand?",
    "Am I right that Meta is more efficient than Google?",
    "Could it be that the LP changes hurt conversion?",
    "Are we sure that the budget shift was the cause?",
])
def test_hypothesis_shaped_queries_classify_as_hypothesis(message: str):
    assert _classify_sync(message) == "hypothesis"


# ---------------------------------------------------------------------------
# Neutral queries do NOT classify as hypothesis
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message,expected", [
    # diagnostic — open-ended "why"
    ("Why did CPL spike last week?", "diagnostic"),
    # trend — neutral movement question
    ("How did CPL trend over the last 14 days?", "trend"),
    # comparison
    ("Compare Meta vs Google CPL last month", "comparison"),
    # kpi_check
    ("What's our current CPL?", "kpi_check"),
    # how_to
    ("How do I add a new keyword?", "how_to"),
])
def test_neutral_queries_do_not_classify_as_hypothesis(message: str, expected: str):
    assert _classify_sync(message) == expected


# ---------------------------------------------------------------------------
# Priority — hypothesis beats diagnostic when both could match
# ---------------------------------------------------------------------------

def test_hypothesis_wins_when_both_diagnostic_and_hypothesis_patterns_match():
    """'I think CPL spiked because X' contains both an `i think` (hypothesis,
    0.88) and a `spike` (diagnostic, 0.70) signal. hypothesis should win
    on confidence; the priority order (hypothesis ABOVE diagnostic) is the
    tie-breaker if confidence ties."""
    message = "I think CPL spiked last Tuesday because we paused Phoenix Search"
    assert _classify_sync(message) == "hypothesis"


def test_diagnostic_still_wins_when_only_diagnostic_signals_present():
    """No hypothesis assertion, just a 'why' question — should stay diagnostic."""
    message = "Why did CPL spike last Tuesday?"
    assert _classify_sync(message) == "diagnostic"
