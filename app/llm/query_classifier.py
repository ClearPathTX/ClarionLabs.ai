"""
Query intent classifier for the AI Analyst (Phase 2 Track 1).

Strategy: heuristic first, LLM fallback second.

Why heuristic-first:
    The five intents we care about (comparison, trend, diagnostic, kpi_check,
    how_to) cover the bulk of real analyst questions and are dominated by a
    handful of unambiguous lexical signals ("vs", "trend over time", "why
    did", "how do I"). A regex pass is cheap, deterministic, easy to test,
    and runs in microseconds — exactly what we want on the hot path of every
    user turn. The LLM call (Haiku) is reserved for the rare query that
    slips through every pattern; it costs ~80 tokens and one network round
    trip and is gated behind ANALYST_PHASE2_LLM_FALLBACK so tests stay
    hermetic by default.

Priority order (used as a TIE-BREAKER only; confidence is primary):
    comparison > trend > diagnostic > how_to > kpi_check

Resolution rule: across all matching intents, pick the one whose strongest
matched pattern has the HIGHEST confidence. If two intents tie on
confidence, fall back to the priority order above.

Rationale:
    - "compare CPL trends over time" -> "compare" (0.85, comparison) ties
      with "trend" / "over time" (0.85, trend); priority order breaks the
      tie in favor of comparison. The trend keywords are scaffolding
      around the comparison ask.
    - "why did CPL trend down last week" -> "why" (0.85, diagnostic) is a
      stronger signal than the verb "trend" (0.70, trend) in this
      construction. Diagnostic wins on confidence, not on priority.
    - "how do I read this report" -> instructional; "how do I" (0.85,
      how_to) cleanly beats the kpi_check "how much" (0.65) trigger.
    - kpi_check is intentionally the catch-all for "show me X" / "what's X"
      style probes (mostly 0.65), so it loses to every more specific intent
      whose patterns score higher.

Public surface:
    classify_query(message, conversation_history=None) -> ClassificationResult

`conversation_history` is reserved for future multi-turn intent propagation;
Track 1 ignores it but the parameter is part of the stable signature.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from loguru import logger

from app.llm.block_schemas import QueryIntent


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------


@dataclass
class ClassificationResult:
    intent: QueryIntent
    confidence: float  # 0.0..1.0
    signals: List[str] = field(default_factory=list)  # which patterns matched
    source: str = "heuristic"  # "heuristic" | "llm" | "default"


# ---------------------------------------------------------------------------
# Heuristic patterns
# ---------------------------------------------------------------------------
#
# Each entry: (compiled_regex, signal_name, confidence).
#
# Confidence tiers:
#     0.85 — intent-specific token (e.g. "vs", "why", "how do I")
#     0.70 — strong phrase but slightly more ambiguous
#     0.65 — soft signal (kpi_check catch-alls)
#
# Patterns are case-insensitive and anchored on word boundaries where it
# matters. We deliberately keep per-pattern names so the eval harness can
# debug which trigger fired.

_FLAGS = re.IGNORECASE


_COMPARISON_PATTERNS: List[Tuple[re.Pattern, str, float]] = [
    (re.compile(r"\bvs\.?\b", _FLAGS), "vs", 0.85),
    (re.compile(r"\bversus\b", _FLAGS), "versus", 0.85),
    (re.compile(r"\bcompare(d to)?\b", _FLAGS), "compare", 0.85),
    (re.compile(r"\bcomparison\b", _FLAGS), "comparison", 0.85),
    (re.compile(r"\bbetter than\b", _FLAGS), "better-than", 0.85),
    (re.compile(r"\bworse than\b", _FLAGS), "worse-than", 0.85),
    (re.compile(r"\bwhich (one|of)\b", _FLAGS), "which-one", 0.80),
    (re.compile(r"\bhead[- ]?to[- ]?head\b", _FLAGS), "head-to-head", 0.85),
    (re.compile(r"\bdifference between\b", _FLAGS), "difference-between", 0.80),
]


_TREND_PATTERNS: List[Tuple[re.Pattern, str, float]] = [
    # Bare verb/noun "trend" is softer (could be "did it trend down"). Multi-
    # word phrases below are the real strong signals.
    (re.compile(r"\btrend(s|ing|ed)?\b", _FLAGS), "trend", 0.70),
    (re.compile(r"\bover time\b", _FLAGS), "over-time", 0.85),
    (
        re.compile(
            r"\bover the (last|past) \d+ (day|week|month|quarter)s?\b", _FLAGS
        ),
        "over-last-N",
        0.85,
    ),
    (
        re.compile(r"\b(week|month|day|year)[- ]over[- ]\1\b", _FLAGS),
        "x-over-x",
        0.85,
    ),
    (re.compile(r"\bwow\b", _FLAGS), "wow", 0.80),
    (re.compile(r"\bmom\b", _FLAGS), "mom", 0.80),
    (re.compile(r"\byoy\b", _FLAGS), "yoy", 0.80),
    (re.compile(r"\bover the (last|past)\b", _FLAGS), "over-the-last", 0.70),
    (re.compile(r"\bgrowth (rate|of)\b", _FLAGS), "growth-rate", 0.75),
]


_DIAGNOSTIC_PATTERNS: List[Tuple[re.Pattern, str, float]] = [
    (re.compile(r"\bwhy\b", _FLAGS), "why", 0.85),
    (re.compile(r"\bwhat (caused|happened)\b", _FLAGS), "what-caused", 0.85),
    (re.compile(r"\breason for\b", _FLAGS), "reason-for", 0.85),
    (re.compile(r"\broot cause\b", _FLAGS), "root-cause", 0.85),
    (re.compile(r"\bdrop(ped|ping)?\b", _FLAGS), "drop", 0.70),
    (re.compile(r"\bspike(d|s)?\b", _FLAGS), "spike", 0.70),
    (re.compile(r"\btank(ed|ing)?\b", _FLAGS), "tank", 0.70),
    (re.compile(r"\bcrash(ed|ing)?\b", _FLAGS), "crash", 0.70),
    (re.compile(r"\bbroken\b", _FLAGS), "broken", 0.70),
    (re.compile(r"\bwrong\b", _FLAGS), "wrong", 0.65),
    (re.compile(r"\bplummet(ed|ing)?\b", _FLAGS), "plummet", 0.75),
    (re.compile(r"\bsurge(d|s)?\b", _FLAGS), "surge", 0.70),
]


# Phase 8 — hypothesis. The user is asserting a claim, not asking a question.
# We want the response template to structure as Restate→Evidence→Verdict→
# Caveats rather than free-form prose. Patterns key on first-person assertion
# verbs ("I think", "I suspect", "my theory") and yes/no claim shapes ("is it
# true that"). Confidence runs high because these patterns rarely false-fire
# on neutral queries.
_HYPOTHESIS_PATTERNS: List[Tuple[re.Pattern, str, float]] = [
    (re.compile(r"\bi (think|believe|suspect|bet|reckon|wonder if)\b", _FLAGS), "i-think", 0.88),
    (re.compile(r"\bmy (theory|hunch|guess|hypothesis|suspicion) is\b", _FLAGS), "my-theory", 0.90),
    (re.compile(r"\bis it true (that)?\b", _FLAGS), "is-it-true", 0.85),
    (re.compile(r"\bam i right (that|to think)?\b", _FLAGS), "am-i-right", 0.85),
    (re.compile(r"\bdoes (it|that) (mean|imply)\b", _FLAGS), "does-it-mean", 0.70),
    (re.compile(r"\bif .+ then\b", _FLAGS), "if-then", 0.70),
    (re.compile(r"\bcould it be (that|because)\b", _FLAGS), "could-it-be", 0.80),
    (re.compile(r"\bare we (sure|right) (that|to)\b", _FLAGS), "are-we-sure", 0.75),
    # "X because Y" framing — only fires when there's a verb tense suggesting
    # the user is positing causation, not asking. The non-greedy `.+?` keeps
    # the regex from spanning the whole message.
    (re.compile(r"\b(?:i|we) (?:think|believe|suspect) .+? because\b", _FLAGS), "x-because-y", 0.88),
]


# how_to comes before kpi_check in the priority list, but its patterns are
# explicit enough that we don't worry about overlap.
_HOW_TO_PATTERNS: List[Tuple[re.Pattern, str, float]] = [
    (re.compile(r"\bhow (do|can|should) i\b", _FLAGS), "how-do-i", 0.85),
    (re.compile(r"\bhow to\b", _FLAGS), "how-to", 0.85),
    (re.compile(r"\bguide\b", _FLAGS), "guide", 0.65),
    (re.compile(r"\bwalkthrough\b", _FLAGS), "walkthrough", 0.75),
    (re.compile(r"\bsteps to\b", _FLAGS), "steps-to", 0.80),
    (re.compile(r"\bset ?up\b", _FLAGS), "setup", 0.65),
    (re.compile(r"\bconfigure\b", _FLAGS), "configure", 0.70),
    (re.compile(r"\bteach me\b", _FLAGS), "teach-me", 0.80),
    (re.compile(r"\bexplain how\b", _FLAGS), "explain-how", 0.80),
]


# kpi_check is the broad catch-all — keep confidences modest.
_KPI_CHECK_PATTERNS: List[Tuple[re.Pattern, str, float]] = [
    (re.compile(r"\bwhat(?:'s| is| was| are| were)\b", _FLAGS), "what-is", 0.65),
    (re.compile(r"\bhow (much|many)\b", _FLAGS), "how-much", 0.65),
    (re.compile(r"\bshow me\b", _FLAGS), "show-me", 0.70),
    (re.compile(r"\btell me\b", _FLAGS), "tell-me", 0.65),
    (re.compile(r"\bcurrent\b", _FLAGS), "current", 0.65),
    (re.compile(r"\btoday('s)?\b", _FLAGS), "today", 0.65),
    (re.compile(r"\byesterday('s)?\b", _FLAGS), "yesterday", 0.65),
    (re.compile(r"\bthis (week|month|quarter|year)\b", _FLAGS), "this-period", 0.65),
    (re.compile(r"\bgive me\b", _FLAGS), "give-me", 0.65),
]


# Priority order is fixed by this tuple. Earlier = higher priority.
# Phase 8 — `hypothesis` sits ABOVE `diagnostic` because "I think CPL spiked
# because X" patterns trigger both, and the user-asserted-claim framing of
# hypothesis is the more specific match.
_INTENT_PRIORITY: List[Tuple[QueryIntent, List[Tuple[re.Pattern, str, float]]]] = [
    ("comparison", _COMPARISON_PATTERNS),
    ("trend", _TREND_PATTERNS),
    ("hypothesis", _HYPOTHESIS_PATTERNS),
    ("diagnostic", _DIAGNOSTIC_PATTERNS),
    ("how_to", _HOW_TO_PATTERNS),
    ("kpi_check", _KPI_CHECK_PATTERNS),
]


def _normalize(message: str) -> str:
    """Lowercase, strip surrounding whitespace, drop trailing punctuation runs.

    We keep internal punctuation (apostrophes, hyphens) since several patterns
    rely on them ("what's", "head-to-head").
    """
    if not message:
        return ""
    cleaned = message.strip().lower()
    # Drop trailing "?", "!", "." runs that don't change semantics.
    cleaned = re.sub(r"[?!.\s]+$", "", cleaned)
    return cleaned


def _heuristic_match(message: str) -> Optional[ClassificationResult]:
    """Return a ClassificationResult if any pattern matches, else None.

    Resolution: pick the intent whose strongest matched pattern has the
    highest confidence. On ties, fall back to the priority order
    comparison > trend > diagnostic > how_to > kpi_check (see module
    docstring for rationale).

    The returned `signals` list contains every matched pattern across every
    intent (prefixed with the intent name) so the eval harness can debug
    near-misses, but the `intent` and `confidence` reflect only the winner.
    """
    normalized = _normalize(message)
    if not normalized:
        return None

    # Walk all intents and collect matches per-intent.
    all_signals: List[str] = []
    # candidates: list of (priority_index, intent, best_confidence, signals)
    candidates: List[Tuple[int, QueryIntent, float, List[str]]] = []

    for priority_idx, (intent, patterns) in enumerate(_INTENT_PRIORITY):
        intent_signals: List[str] = []
        intent_best_conf = 0.0
        for regex, name, conf in patterns:
            if regex.search(normalized):
                intent_signals.append(f"{intent}:{name}")
                if conf > intent_best_conf:
                    intent_best_conf = conf

        if intent_signals:
            all_signals.extend(intent_signals)
            candidates.append(
                (priority_idx, intent, intent_best_conf, intent_signals)
            )

    if not candidates:
        return None

    # Sort: highest confidence first; tie-break by priority index (lower wins).
    candidates.sort(key=lambda c: (-c[2], c[0]))
    _, intent, confidence, _ = candidates[0]

    return ClassificationResult(
        intent=intent,
        confidence=confidence,
        signals=all_signals,
        source="heuristic",
    )


# ---------------------------------------------------------------------------
# LLM fallback (Haiku)
# ---------------------------------------------------------------------------


_LLM_LABELS = {"comparison", "trend", "diagnostic", "kpi_check", "how_to", "hypothesis"}
_HAIKU_MODEL = "claude-haiku-4-5-20251001"


async def _llm_classify(message: str) -> Optional[ClassificationResult]:
    """Haiku fallback. Returns None on any failure (network, parse, etc.).

    Caller is responsible for capping invocations to one per turn — we do
    not enforce a rate limit here.
    """
    try:
        # Imported lazily so test environments without anthropic still load
        # this module cleanly.
        import anthropic  # type: ignore

        client = anthropic.AsyncAnthropic()

        system_prompt = (
            "Classify this analyst message into one of: comparison, trend, "
            "diagnostic, kpi_check, how_to, hypothesis. Reply with ONLY the "
            "single label, nothing else.\n\n"
            "Definitions:\n"
            "- comparison: head-to-head between two things ('Meta vs Google CPL')\n"
            "- trend: how a metric moved over time\n"
            "- diagnostic: asking *why* something happened (open-ended)\n"
            "- hypothesis: user is *asserting* a claim and wants it tested "
            "  ('I think Tuesday spend is wasted because...', 'My theory is...')\n"
            "- kpi_check: just wants the current value of a metric\n"
            "- how_to: setup / instructions / walkthrough"
        )

        response = await client.messages.create(
            model=_HAIKU_MODEL,
            max_tokens=80,
            system=system_prompt,
            messages=[{"role": "user", "content": message}],
        )

        # response.content is a list of content blocks; we expect a single
        # text block with the label.
        text = ""
        for block in getattr(response, "content", []) or []:
            block_text = getattr(block, "text", None)
            if block_text:
                text += block_text
        label = text.strip().lower()
        # Defensive: strip surrounding punctuation/quotes.
        label = re.sub(r"[^a-z_]+", "", label)

        if label not in _LLM_LABELS:
            logger.warning(
                "LLM classifier returned unknown label '{}' for message; "
                "falling back to default",
                label,
            )
            return None

        return ClassificationResult(
            intent=label,  # type: ignore[arg-type]
            confidence=0.7,
            signals=[f"llm:{label}"],
            source="llm",
        )
    except Exception as e:  # noqa: BLE001 — any failure -> None
        logger.warning("LLM classifier fallback failed: {}", e)
        return None


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def classify_query(
    message: str,
    conversation_history: Optional[list] = None,
) -> ClassificationResult:
    """Public entry point. Heuristic first; LLM fallback gated by env var.

    Args:
        message: The raw user message to classify.
        conversation_history: Reserved for multi-turn intent propagation.
            Track 1 does not consume it — the parameter exists so callers
            can pass history without us having to widen the API later.

    Returns:
        A ClassificationResult. When nothing matches and the LLM fallback
        is disabled (or fails), returns intent='unknown', confidence=0.0,
        source='default'.
    """
    # Suppress an unused-arg lint without changing the signature.
    _ = conversation_history

    if not message or not message.strip():
        return ClassificationResult(
            intent="unknown",
            confidence=0.0,
            signals=[],
            source="default",
        )

    heuristic = _heuristic_match(message)
    if heuristic is not None:
        return heuristic

    if os.getenv("ANALYST_PHASE2_LLM_FALLBACK", "0") == "1":
        llm_result = await _llm_classify(message)
        if llm_result is not None:
            return llm_result

    return ClassificationResult(
        intent="unknown",
        confidence=0.0,
        signals=[],
        source="default",
    )
