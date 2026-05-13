"""
Thread memory tasks — Phase 4 Track A.

Two tasks live here:

1. ``embed_and_summarize_message(message_id)`` — idempotent per-message
   worker. Embeds ``[user_message + "\\n\\n" + assistant_summary]`` for
   the given assistant turn and writes the embedding + Haiku-distilled
   ~1-sentence summary back to ``messages.embedding`` /
   ``messages.summary``. Skips if already summarized. Track B's nightly
   project-memory task can call this same function to backfill missing
   rows — that's why it's idempotent and message-id-keyed.

2. ``backfill_pending_thread_memory()`` — Celery beat task that walks
   recent assistant messages without a summary and queues per-message
   workers. Runs every 5 minutes; the cadence gives a debounce window
   so a fast-moving conversation doesn't get summarized after every
   single turn (we'd rather wait 5min and capture a stable thread).

Cost guardrails:
- Summary uses **Haiku 4.5** (``claude-haiku-4-5-20251001``) — ~5x cheaper
  than Sonnet for a 1-sentence distillation.
- Embedding uses OpenAI ``text-embedding-3-small`` via the existing
  ``EmbeddingService`` singleton ($0.02 / 1M tokens — negligible).
- Token usage is attributed via ``request_type="thread_summary"`` so the
  cost monitor can break out memory-related spend.

The pair "user message + assistant summary" is embedded together (rather
than per-message) so semantic recall preserves the Q-A context. One
embedding per assistant turn means ~half the embeddings vs per-message
without sacrificing recall quality.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import Message


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

#: Model used for the per-turn summary. Haiku 4.5 is sufficient for
#: ~1-sentence distillations and ~5x cheaper than Sonnet.
SUMMARY_MODEL = "claude-haiku-4-5-20251001"

#: Cap on the input prompt content sent to Haiku. The full assistant
#: turn can be very long (multi-paragraph narration plus blocks); we
#: truncate before summarizing to keep summary cost predictable.
SUMMARY_INPUT_MAX_CHARS = 6_000

#: Cap on the produced summary itself. Keeps the budget-fallback content
#: tight so dozens of summarized turns still fit comfortably.
SUMMARY_OUTPUT_MAX_CHARS = 280

#: How often the backfill beat task fires. 5 minutes is a deliberate
#: debounce — fast-moving conversations only get summarized after a
#: brief pause, capturing a stable thread state.
BACKFILL_INTERVAL_MINUTES = 5

#: Skip messages older than this when backfilling, to bound the work
#: per beat tick. Anything older is picked up by Track B's nightly
#: project-memory backfill.
BACKFILL_LOOKBACK_HOURS = 6

#: Hard cap on per-tick work so a stalled summarizer doesn't pile up.
BACKFILL_MAX_PER_TICK = 100


# ---------------------------------------------------------------------------
# Summary prompt
# ---------------------------------------------------------------------------

_SUMMARY_SYSTEM = (
    "You are summarizing a single assistant turn from a marketing analyst chat "
    "for behavioral-health facilities. Produce ONE sentence (≤ 50 words) that "
    "captures the substance of the answer — the metric named, the verdict, the "
    "key drivers if any. No greetings, no caveats. Plain prose, no markdown, "
    "no lead-in phrase like 'The assistant said'."
)


def _build_summary_user_prompt(user_q: str, assistant_a: str) -> str:
    """Bundle the user question with the assistant answer so the summary
    captures the Q→A context, not just the answer in isolation."""
    user_q = (user_q or "").strip()[:1_500]
    assistant_a = (assistant_a or "").strip()[:SUMMARY_INPUT_MAX_CHARS]
    return (
        f"USER QUESTION:\n{user_q}\n\n"
        f"ASSISTANT ANSWER:\n{assistant_a}\n\n"
        "Summarize the assistant's answer in one sentence."
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _previous_user_message(db: Session, msg: Message) -> Optional[Message]:
    """Find the user message that immediately preceded this assistant
    turn in the same conversation. Used to build the embedding pair and
    the summary input. Returns None if not found (e.g. the message was
    the first turn or the conversation has been edited)."""
    return (
        db.query(Message)
        .filter(Message.conversation_id == msg.conversation_id)
        .filter(Message.role == "user")
        .filter(Message.created_at < msg.created_at)
        .order_by(Message.created_at.desc())
        .first()
    )


def _summarize_with_haiku(user_q: str, assistant_a: str) -> Optional[str]:
    """Call Haiku 4.5 once for a 1-sentence summary. Returns None on
    failure — never raises so the worker keeps draining the queue."""
    try:
        from app.llm.llm_service import ClaudeService

        client = ClaudeService().client
        response = client.messages.create(
            model=SUMMARY_MODEL,
            max_tokens=200,
            system=_SUMMARY_SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": _build_summary_user_prompt(user_q, assistant_a),
                }
            ],
        )
        # Anthropic SDK returns a list of content blocks; we only asked
        # for plain text, so the first text block is what we want.
        text_blocks = [
            b.text for b in (response.content or []) if getattr(b, "type", None) == "text"
        ]
        summary = " ".join(text_blocks).strip()
        if not summary:
            return None
        return summary[:SUMMARY_OUTPUT_MAX_CHARS]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"thread_memory: Haiku summary failed: {e!r}")
        return None


def _embed_pair(user_q: str, assistant_summary: str) -> Optional[list[float]]:
    """Embed the Q-A pair as a single vector. Sync wrapper around the
    async EmbeddingService — Celery tasks are sync so we bridge with
    asyncio.run."""
    pair = f"{(user_q or '').strip()}\n\n{(assistant_summary or '').strip()}".strip()
    if not pair:
        return None
    try:
        from app.llm.embedding_service import EmbeddingService

        svc = EmbeddingService()
        # Sync entrypoint: spin a fresh loop. Embedding calls are the only
        # async work in this task, so the cost of a one-shot loop is fine.
        return asyncio.run(svc.embed_text(pair))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"thread_memory: embedding failed: {e!r}")
        return None


# ---------------------------------------------------------------------------
# Per-message worker
# ---------------------------------------------------------------------------


@celery_app.task(
    name="app.workers.thread_memory_tasks.embed_and_summarize_message",
    bind=True,
    max_retries=2,
    soft_time_limit=120,
    time_limit=180,
)
def embed_and_summarize_message(self, message_id: int) -> dict:
    """Idempotent: skips if the message already has a summary. Embeds and
    summarizes the assistant turn identified by ``message_id``.

    Returns a status dict for celery's task-result store and for tests:
        {"status": "skipped"|"summarized"|"missing"|"not_assistant"|"failed", ...}
    """
    db = get_unscoped_session()
    try:
        msg: Optional[Message] = (
            db.query(Message).filter(Message.id == message_id).one_or_none()
        )
        if msg is None:
            return {"status": "missing", "message_id": message_id}
        if msg.role != "assistant":
            return {"status": "not_assistant", "message_id": message_id, "role": msg.role}
        if msg.summary and msg.embedding is not None:
            return {"status": "skipped", "message_id": message_id}

        # Find the user question that precedes this assistant turn for
        # the embedding pair + summary input.
        prev_user = _previous_user_message(db, msg)
        user_q = prev_user.content if prev_user else ""

        # Summary first (drives the embedding text and also stands alone
        # as the budget-fallback content). If summary fails we still try
        # to embed off the raw assistant content so recall isn't blocked.
        summary = msg.summary
        if not summary:
            summary = _summarize_with_haiku(user_q, msg.content or "")

        # Embedding source — prefer summary for tighter semantic recall;
        # fall back to truncated raw if no summary is available.
        embed_src_a = summary or (msg.content or "")[:SUMMARY_INPUT_MAX_CHARS]
        embedding = msg.embedding
        if embedding is None:
            embedding = _embed_pair(user_q, embed_src_a)

        # Persist whatever succeeded. Partial success is fine — the next
        # backfill tick will retry the missing piece.
        if summary and not msg.summary:
            msg.summary = summary
            msg.summary_generated_at = datetime.now(timezone.utc)
        if embedding is not None and msg.embedding is None:
            msg.embedding = embedding

        db.commit()

        return {
            "status": "summarized",
            "message_id": message_id,
            "has_summary": bool(msg.summary),
            "has_embedding": msg.embedding is not None,
        }
    except Exception as e:  # noqa: BLE001
        db.rollback()
        logger.exception(f"thread_memory: message {message_id} failed")
        # Retry on transient errors; bail after max_retries.
        try:
            raise self.retry(exc=e, countdown=60)
        except Exception:
            return {"status": "failed", "message_id": message_id, "error": str(e)}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Backfill beat task
# ---------------------------------------------------------------------------


@celery_app.task(
    name="app.workers.thread_memory_tasks.backfill_pending_thread_memory",
    bind=True,
    max_retries=1,
    soft_time_limit=600,
    time_limit=720,
)
def backfill_pending_thread_memory(self) -> dict:
    """Find recent assistant messages that haven't been summarized yet
    and queue per-message workers. Bounded to ``BACKFILL_LOOKBACK_HOURS``
    so a single tick can't run away if the table is huge."""
    db = get_unscoped_session()
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=BACKFILL_LOOKBACK_HOURS)

        pending_ids = [
            row[0]
            for row in (
                db.query(Message.id)
                .filter(Message.role == "assistant")
                .filter(Message.error.is_(False) | Message.error.is_(None))
                .filter(Message.created_at >= cutoff)
                .filter(
                    (Message.summary.is_(None))
                    | (Message.embedding.is_(None))
                )
                .order_by(Message.created_at.asc())
                .limit(BACKFILL_MAX_PER_TICK)
                .all()
            )
        ]

        if not pending_ids:
            return {"status": "ok", "queued": 0}

        for mid in pending_ids:
            embed_and_summarize_message.delay(mid)

        logger.info(
            f"thread_memory backfill: queued {len(pending_ids)} messages "
            f"(lookback={BACKFILL_LOOKBACK_HOURS}h, cap={BACKFILL_MAX_PER_TICK})"
        )
        return {"status": "ok", "queued": len(pending_ids)}
    except Exception as e:  # noqa: BLE001
        logger.exception("thread_memory backfill failed")
        return {"status": "failed", "error": str(e)}
    finally:
        db.close()
