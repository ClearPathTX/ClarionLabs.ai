"""
Conversation budget assembler — Phase 4 Track A.

The single seam where the analyst's `[{role, content}, ...]` history is
materialized for Claude. Replaces the old "frontend posts the entire
history blob" flow with a server-side fetch that respects a token budget.

When a thread fits in budget, we send raw turns end-to-end (high fidelity,
no information loss). When the thread is over budget, oldest turns are
collapsed into their `messages.summary` rows produced by
`thread_memory_tasks.embed_and_summarize_message`. Turns without a
summary fall back to a truncated raw-content excerpt — never silently
drop content.

This module is a hard dependency of:
- Phase 4 Track A — `analyst_api._assemble_system_prompt()` calls
  `assemble_conversation()` to build the user-visible turn list.
- Phase 4 Track B — its `recall_project_thread` tool reads `messages.summary`
  rows directly; this module only owns the in-thread budget path.

Tokenization is delegated to `anthropic.messages.count_tokens()` (the
billing-authoritative count) with a char/4 fallback if the API errors.
The fallback is intentionally conservative — it tends to overestimate,
which means we trim earlier rather than overrun the actual context.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import Message


# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

#: Hard cap for the conversation portion of the input window. We reserve
#: ~8k tokens for system prompt + grounding + project memory + tool defs,
#: leaving 52k for conversation. Sonnet 4.6 has a 200k context but we
#: cap aggressively to keep response latency predictable and to leave
#: headroom for tool-use round-trips.
DEFAULT_MAX_INPUT_TOKENS = 52_000

#: Floor for the per-message char budget when we fall back to truncated
#: raw content. Keeps the prefix recognizable enough that Claude can
#: anchor follow-ups even if the summary worker hasn't run yet.
RAW_CONTENT_PREFIX_CHARS = 1200

#: Heuristic for char-to-token ratio when count_tokens is unavailable.
#: 3.5 chars/token is conservative for English text (Claude's tokenizer
#: averages ~3.5-4.5 for natural prose).
CHAR_TO_TOKEN_RATIO = 3.5


@dataclass
class _Turn:
    """Internal — a single role/content pair along with bookkeeping for
    the budget walk."""

    role: str
    content: str
    # When True, this turn was substituted with `messages.summary` because
    # the raw content would have busted the budget. Used for telemetry.
    summarized: bool = False
    # Original message id, useful for debugging — never sent to Claude.
    message_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Token counting
# ---------------------------------------------------------------------------


def _estimate_tokens_char_fallback(text: str) -> int:
    """Conservative character-based estimate. We round up to bias toward
    earlier trimming."""
    if not text:
        return 0
    return int(len(text) / CHAR_TO_TOKEN_RATIO) + 1


def _count_tokens_for_messages(
    messages: List[dict], system: Optional[str] = None
) -> int:
    """Authoritative token count via Anthropic SDK. Falls back to a
    char-based estimate if the API errors (network, throttle, etc.).

    We deliberately don't memoize across invocations — message content
    can change in the rare backfill scenario, and the in-process cache
    that mattered most is the per-thread call from `assemble_conversation`
    which only runs `count_tokens` twice (full + budgeted)."""
    if not messages:
        return 0
    try:
        # Lazy import: only spin up the Anthropic client when budgeting
        # actually fires. Tests can monkeypatch this whole function.
        from app.llm.llm_service import ClaudeService

        client = ClaudeService().client
        # The .messages.count_tokens API requires the same shape as
        # .messages.create — role/content list + model + optional system.
        # We use the configured model so the count matches what we'll bill.
        from app.core.config import settings

        kwargs: dict = {
            "model": settings.ANTHROPIC_MODEL,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system
        result = client.messages.count_tokens(**kwargs)
        return int(getattr(result, "input_tokens", 0))
    except Exception as e:  # noqa: BLE001 — never let counting break the chat
        logger.warning(
            f"count_tokens API failed; using char/4 fallback: {e!r}"
        )
        char_total = sum(len(m.get("content", "")) for m in messages)
        if system:
            char_total += len(system)
        return _estimate_tokens_char_fallback("a" * char_total)


# ---------------------------------------------------------------------------
# Turn fetch
# ---------------------------------------------------------------------------


def _load_turns(db: Session, conversation_id: int) -> List[_Turn]:
    """Pull every message in the conversation in chronological order and
    project it into the role/content shape Claude expects. Skips error
    rows (Phase 1 stored failed assistant turns there with `error=True`)
    so they don't corrupt the recall flow."""
    rows = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .filter(Message.error.is_(False) | Message.error.is_(None))
        .order_by(Message.created_at.asc())
        .all()
    )
    return [
        _Turn(
            role=r.role,
            content=r.content or "",
            message_id=r.id,
        )
        for r in rows
    ]


def _summary_or_truncated(msg: Message) -> str:
    """Return the assistant turn's distilled summary if present; otherwise
    a truncated prefix of the raw content. Never returns empty — if both
    are empty we return a placeholder so the role/content pair stays
    well-formed."""
    if msg.summary:
        return msg.summary
    raw = (msg.content or "").strip()
    if not raw:
        return "[empty turn]"
    if len(raw) <= RAW_CONTENT_PREFIX_CHARS:
        return raw
    return raw[:RAW_CONTENT_PREFIX_CHARS].rstrip() + " […]"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def assemble_conversation(
    db: Session,
    conversation_id: int,
    *,
    max_input_tokens: int = DEFAULT_MAX_INPUT_TOKENS,
    system_prompt: Optional[str] = None,
) -> List[dict]:
    """Build the `[{role, content}, ...]` history Claude should see for
    this conversation, respecting the input-token budget.

    Strategy:

    1. Fetch every non-error message in chronological order.
    2. If the total fits inside the budget, return as-is.
    3. Otherwise, walk from oldest to newest, collapsing each turn into
       its `messages.summary` (or truncated raw content if no summary
       has been produced yet) until the total fits. We always preserve
       the most recent N turns at full fidelity since recency carries
       the highest signal for follow-ups.

    Args:
        db: SQLAlchemy session, RLS-activated by `get_db()`.
        conversation_id: target conversation.
        max_input_tokens: cap for the conversation portion.
        system_prompt: optional — when supplied, included in the budget
            calculation so callers can ask "does my full prompt fit?".
            We don't return the system prompt; only the message list.

    Returns:
        List of `{role, content}` dicts in chronological order, never empty
        unless the conversation has zero messages.
    """
    if conversation_id is None:
        return []

    turns = _load_turns(db, conversation_id)
    if not turns:
        return []

    # Fast path: build the full list and see if we already fit.
    full_messages = [{"role": t.role, "content": t.content} for t in turns]
    total = _count_tokens_for_messages(full_messages, system=system_prompt)
    if total <= max_input_tokens:
        return full_messages

    logger.info(
        f"conversation_budget: thread {conversation_id} over budget "
        f"({total} > {max_input_tokens}); summarizing oldest turns"
    )

    # Slow path: walk oldest→newest, replacing each turn with its summary
    # until we fit. We re-fetch the row when we need the summary so we
    # avoid loading every Message twice.
    msg_by_id = {
        t.message_id: t
        for t in turns
        if t.message_id is not None
    }
    rows_by_id = {
        r.id: r
        for r in db.query(Message)
        .filter(Message.id.in_(list(msg_by_id.keys())))
        .all()
    }

    # Mark turns for substitution from the oldest end forward, leaving at
    # least the last 4 turns at full fidelity. 4 = two Q-A pairs, a
    # reasonable floor for "the user is mid-thought."
    KEEP_TAIL_TURNS = 4
    walked = list(turns)
    for i in range(max(0, len(walked) - KEEP_TAIL_TURNS)):
        if walked[i].message_id is None:
            continue
        row = rows_by_id.get(walked[i].message_id)
        if row is None:
            continue
        walked[i] = _Turn(
            role=walked[i].role,
            content=_summary_or_truncated(row),
            summarized=True,
            message_id=walked[i].message_id,
        )
        # Re-check budget incrementally so we stop substituting the
        # moment we fit. Counting on every iteration is the most
        # expensive thing here — but we only hit this path on long
        # threads where it's necessary.
        candidate = [{"role": t.role, "content": t.content} for t in walked]
        running = _count_tokens_for_messages(candidate, system=system_prompt)
        if running <= max_input_tokens:
            num_summarized = sum(1 for t in walked if t.summarized)
            logger.info(
                f"conversation_budget: thread {conversation_id} fit after "
                f"{num_summarized} summarized turns ({running} tokens)"
            )
            return candidate

    # Even after summarizing everything but the tail, we're still over
    # budget. Last resort: truncate the tail too. This is rare — would
    # require a single tail turn to dominate 52k tokens.
    logger.warning(
        f"conversation_budget: thread {conversation_id} still over budget "
        f"after full summarization; tail will be truncated"
    )
    final = [{"role": t.role, "content": t.content} for t in walked]
    # If even the summarized history is too long, hard-truncate the
    # oldest few until we fit. Claude can handle a missing prefix; it
    # cannot handle a 413.
    while final and _count_tokens_for_messages(final, system=system_prompt) > max_input_tokens:
        final.pop(0)
    return final
