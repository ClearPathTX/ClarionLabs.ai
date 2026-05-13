"""
Intent-line generator for the AI Analyst.

When the user submits a question, the analyst response goes through three
visual phases on the frontend:
    1. Optimistic intent line ("Let me look into your Google Ads data.")
    2. Tool-progress pills ("Pulling Google Ads data...", "Synthesizing...")
    3. Deliberate reveal of the structured response.

This module generates phase (1) — a single short sentence Clarion "says"
about what it's about to do. Backend-generated (rather than heuristic on
the frontend) because:

  * The classifier sees the full user query and can produce platform-
    accurate framing even when the user's wording is vague ("how's our
    pipeline?" → "Let me check your Salesforce funnel.").
  * Tone consistency is easier to enforce in one place.
  * It runs as the FIRST SSE event of the stream, so total perceived
    latency adds ~200ms (Haiku round-trip) before tool calls begin.

Hermetic fallback path: if the LLM call fails (network, parse error,
disabled flag), `generate_intent_line` returns a deterministic templated
sentence so the UI never gets stuck without an intent line.
"""

from __future__ import annotations

import os
import re
from typing import Optional

from loguru import logger


_HAIKU_MODEL = "claude-haiku-4-5-20251001"

# Hard cap so the intent line never grows into a paragraph if Haiku ignores
# the prompt's word-count instruction. Applied defensively on the way out.
_MAX_WORDS = 16


def _enabled() -> bool:
    """Gate kept separate from ANALYST_PHASE2_LLM_FALLBACK so the intent
    line can be disabled independently in tests / staging if needed."""
    val = os.environ.get("ANALYST_INTENT_LINE_LLM", "true").strip().lower()
    return val not in ("0", "false", "no", "")


def _trim_to_words(text: str, max_words: int = _MAX_WORDS) -> str:
    """Trim text to `max_words` whitespace-separated tokens."""
    if not text:
        return text
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    trimmed = " ".join(words[:max_words]).rstrip(",;:")
    if not trimmed.endswith((".", "!", "?")):
        trimmed += "."
    return trimmed


def _heuristic_intent_line(message: str) -> str:
    """Keyword-based fallback. Used when the LLM call is disabled, fails,
    or while the LLM call is in flight (the frontend uses this as an
    instant placeholder; the real LLM-generated line replaces it when
    the first SSE event lands). Kept generic — better to under-promise
    than to declare the wrong platform."""
    lower = (message or "").lower()
    # Order matters: more-specific phrases before generic ones.
    if "google ads" in lower or "google" in lower:
        return "Let me look into your Google Ads data."
    if "meta" in lower or "facebook" in lower or "instagram" in lower:
        return "Let me look into your Meta Ads data."
    if "ga4" in lower or "analytics" in lower or "sessions" in lower:
        return "Let me pull your GA4 traffic data."
    if "salesforce" in lower or "funnel" in lower or "pipeline" in lower:
        return "Let me check your Salesforce funnel."
    if (
        "call" in lower
        or "dialer" in lower
        or "answer rate" in lower
        or "transfer" in lower
    ):
        return "Let me dig into your dialer call data."
    if "lead" in lower or "vob" in lower or "admit" in lower:
        return "Let me dig into your CRM leads."
    return "Let me dig into that."


async def generate_intent_line(message: str) -> str:
    """Public entry point. Returns the intent-line sentence the frontend
    renders immediately below the assistant avatar.

    Never raises. If anything goes wrong (LLM disabled, network failure,
    Haiku returns garbage) we degrade gracefully to the heuristic
    fallback. The caller can treat the return value as guaranteed-non-
    empty."""
    if not _enabled():
        return _heuristic_intent_line(message)
    if not message or not message.strip():
        return _heuristic_intent_line(message)

    try:
        import anthropic  # type: ignore

        client = anthropic.AsyncAnthropic()

        system_prompt = (
            "You are Clarion, an AI marketing analyst for behavioral-health "
            "facilities. The user just submitted a question and you are "
            "about to fetch data and synthesize an answer. Generate a SINGLE "
            "short sentence — ≤15 words — that acknowledges what they asked "
            "and signals you're about to look into it. Warm, casual, "
            "first-person.\n\n"
            "Examples:\n"
            "  User: 'How are Google Ads performing this month?'\n"
            "  → 'Let me pull your Google Ads numbers for this month.'\n\n"
            "  User: 'Why did our funnel drop last week?'\n"
            "  → 'Looking into your Salesforce funnel for last week now.'\n\n"
            "  User: 'Compare Google vs Meta CPL'\n"
            "  → 'Let me pull both platforms and run the comparison.'\n\n"
            "Rules:\n"
            "  - ONE sentence, ≤15 words, ends with a period.\n"
            "  - Mention the platform/topic by name when the user did.\n"
            "  - Never multi-sentence. Never start with 'Certainly!' or "
            "    'Absolutely'. Never use emojis.\n"
            "  - Reply with ONLY the sentence, no quotes, no preamble."
        )

        response = await client.messages.create(
            model=_HAIKU_MODEL,
            max_tokens=60,
            system=system_prompt,
            messages=[{"role": "user", "content": message.strip()}],
        )

        text = ""
        for block in getattr(response, "content", []) or []:
            block_text = getattr(block, "text", None)
            if block_text:
                text += block_text
        line = text.strip()
        # Strip wrapping quotes if Haiku added them despite the prompt.
        line = re.sub(r'^["\'`]+|["\'`]+$', "", line).strip()
        if not line:
            return _heuristic_intent_line(message)
        return _trim_to_words(line)
    except Exception as e:  # noqa: BLE001
        logger.warning("Intent-line LLM failed; falling back: {}", e)
        return _heuristic_intent_line(message)
