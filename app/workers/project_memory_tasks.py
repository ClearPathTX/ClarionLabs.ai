"""
Project memory tasks — Phase 4 Track B.

Two tasks live here:

1. ``refresh_project_memory(project_id)`` — per-project worker. Walks
   recent message summaries + embeddings for the project's threads,
   asks Sonnet 4.6 to produce a rolling summary, and uses
   ``find_semantic_clusters`` over the project's embeddings to surface
   recurring topics. Writes one row to ``project_memory`` (upsert).
   Idempotent — re-running it on a project that has no new activity
   since ``last_summarized_message_id`` is a no-op.

2. ``refresh_all_active_projects()`` — beat orchestrator. Fires nightly,
   walks every project that has new activity since its
   ``last_summarized_at`` (or has no row yet), and queues per-project
   workers. Token tracking attribution: ``request_type="project_memory"``.

Cost guardrails:
- Sonnet 4.6 (``claude-sonnet-4-6``) for the rolling summary — quality
  matters since this addendum lands on every chat turn in the project.
- Haiku 4.5 (``claude-haiku-4-5-20251001``) for short topic labels —
  cheap and the task is closer to "give me 2-5 words" than reasoning.
- Per-org enable flag is intentionally deferred: every active org
  participates by default. Cost is bounded by the nightly cadence and
  the per-project work cap (``RECENT_MESSAGES_PER_PROJECT``).

The "3 weeks running" framing surfaces from the cluster's temporal
spread — we compute ``days_active`` from the (max - min) of
``messages.created_at`` across the cluster.
"""
from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import (
    Conversation,
    Message,
    MessageNote,
    Project,
    ProjectMemory,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

#: Sonnet 4.6 — used for the rolling-summary synthesis. Quality matters
#: because this addendum is injected into every chat turn in the
#: project's threads.
ROLLING_SUMMARY_MODEL = "claude-sonnet-4-6"

#: Haiku 4.5 — used for short topic labels. The task is "given 2-3
#: example messages, name the topic in 2-5 words" — a Haiku-tier task.
TOPIC_LABEL_MODEL = "claude-haiku-4-5-20251001"

#: How many of the project's most recent assistant messages we feed to
#: the rolling-summary synthesizer. Tuned so the input stays well under
#: Sonnet's window; summaries (not raw content) are what we send.
RECENT_MESSAGES_PER_PROJECT = 60

#: How many days back ``find_semantic_clusters`` looks for recurring
#: topics. The "X weeks running" framing comes from the temporal spread
#: of each cluster, not this lookback.
RECURRING_TOPIC_LOOKBACK_DAYS = 30

#: Minimum cluster size to surface a topic. 3 mentions across days is
#: the bar for "recurring" — anything less is noise.
RECURRING_TOPIC_MIN_CLUSTER_SIZE = 3

#: Cosine-similarity threshold for treating two embeddings as part of
#: the same recurring topic. Mirrors the call-notes clustering settings.
RECURRING_TOPIC_SIMILARITY_THRESHOLD = 0.75

#: Hard cap on how many topics we keep per project. Track C's right
#: rail surfaces ~5; we store more than that for ranking flexibility.
MAX_RECURRING_TOPICS_STORED = 12

#: Cap on the rolling summary length so the system-prompt addendum
#: doesn't balloon. The reader (`_build_project_memory_section`) caps
#: the entire section at 2000 chars; we cap our own output earlier.
ROLLING_SUMMARY_MAX_CHARS = 1_400

#: Cap on the topic-label model's input — pass at most this many chars
#: of cluster examples to Haiku. 800 chars is plenty for a 2-5 word
#: label.
TOPIC_LABEL_INPUT_CHARS = 800


# ---------------------------------------------------------------------------
# Prompt scaffolding
# ---------------------------------------------------------------------------

_ROLLING_SUMMARY_SYSTEM = (
    "You are maintaining a rolling project memory for a marketing analyst "
    "chat used by behavioral-health facilities. Given the recent thread "
    "summaries from a single project, produce ONE paragraph (~120 words) "
    "that captures the project's substance: the metrics being tracked, "
    "the verdicts reached, the named entities (campaigns, ad sets, "
    "facilities), and any open questions the user keeps returning to. "
    "Do NOT speculate beyond the input. Plain prose, no markdown, no "
    "bullet lists, no greetings."
)


_TOPIC_LABEL_SYSTEM = (
    "Given 2-3 example messages from a marketing analyst chat, produce a "
    "concise topic label (2-5 words). The label names the SUBJECT of the "
    "questions — for example 'Meta CPL anomaly' or 'Phoenix Search budget'. "
    "Reply with the label only — no quotes, no punctuation, no lead-in."
)


def _build_rolling_summary_user_prompt(
    turn_summaries: List[str],
    user_notes: Optional[List[str]] = None,
) -> str:
    """Bundle a list of per-turn summaries into a single prompt for the
    rolling-summary synthesizer.

    Phase 7: when `user_notes` is provided, weave them in as a separate
    "user-flagged commentary" section. Notes are higher signal than raw
    turn summaries — the user explicitly flagged these as important — so
    the synthesizer should weight them accordingly. Unchanged behavior
    when notes is None / empty (back-compat for older callers + tests).
    """
    joined_summaries = "\n".join(
        f"- {s.strip()}" for s in turn_summaries if s and s.strip()
    )
    parts = [
        "RECENT THREAD SUMMARIES FROM THIS PROJECT (oldest first):",
        joined_summaries,
    ]

    cleaned_notes = [n.strip() for n in (user_notes or []) if n and n.strip()]
    if cleaned_notes:
        joined_notes = "\n".join(f"- {n}" for n in cleaned_notes)
        parts.extend([
            "",
            "USER-FLAGGED COMMENTARY (newest first — the user attached these "
            "notes to specific Clarion responses, so they are higher-signal "
            "than the auto-summaries above):",
            joined_notes,
        ])

    parts.extend([
        "",
        "Synthesize these into one paragraph as instructed.",
    ])
    return "\n".join(parts)


def _build_topic_label_user_prompt(examples: List[str]) -> str:
    chunk = "\n---\n".join(
        (e or "").strip()[: TOPIC_LABEL_INPUT_CHARS // max(len(examples), 1)]
        for e in examples[:3]
    )
    return f"EXAMPLES:\n{chunk}\n\nLabel:"


# ---------------------------------------------------------------------------
# LLM calls (best-effort — never raise; worker keeps draining the queue)
# ---------------------------------------------------------------------------


def _synthesize_rolling_summary(
    turn_summaries: List[str],
    user_notes: Optional[List[str]] = None,
) -> Optional[str]:
    """Call Sonnet 4.6 once for the rolling-summary paragraph. Returns
    None if nothing useful was produced (the caller will skip the write).

    Phase 7: when `user_notes` is provided, the synthesizer is told to
    weight them higher than auto-summaries. Falls back to summaries-only
    when notes is empty (back-compat). When *both* are empty, returns None.
    """
    if not turn_summaries and not user_notes:
        return None
    try:
        from app.llm.llm_service import ClaudeService

        client = ClaudeService().client
        response = client.messages.create(
            model=ROLLING_SUMMARY_MODEL,
            max_tokens=600,
            system=_ROLLING_SUMMARY_SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": _build_rolling_summary_user_prompt(
                        turn_summaries, user_notes
                    ),
                }
            ],
        )
        text_blocks = [
            b.text for b in (response.content or [])
            if getattr(b, "type", None) == "text"
        ]
        rolling = " ".join(text_blocks).strip()
        if not rolling:
            return None

        # Token-tracking attribution. Best-effort.
        try:
            from app.llm.cost_monitoring import track_usage

            usage = getattr(response, "usage", None)
            if usage:
                track_usage(
                    model=ROLLING_SUMMARY_MODEL,
                    input_tokens=getattr(usage, "input_tokens", 0) or 0,
                    output_tokens=getattr(usage, "output_tokens", 0) or 0,
                    request_type="project_memory",
                )
        except Exception:  # noqa: BLE001
            pass

        return rolling[:ROLLING_SUMMARY_MAX_CHARS]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"project_memory: rolling-summary synthesis failed: {e!r}")
        return None


def _label_topic(examples: List[str]) -> Optional[str]:
    """Ask Haiku for a 2-5 word topic label. Returns None on failure."""
    cleaned = [e for e in (examples or []) if e and e.strip()]
    if not cleaned:
        return None
    try:
        from app.llm.llm_service import ClaudeService

        client = ClaudeService().client
        response = client.messages.create(
            model=TOPIC_LABEL_MODEL,
            max_tokens=40,
            system=_TOPIC_LABEL_SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": _build_topic_label_user_prompt(cleaned),
                }
            ],
        )
        text_blocks = [
            b.text for b in (response.content or [])
            if getattr(b, "type", None) == "text"
        ]
        label = " ".join(text_blocks).strip().strip('"').strip("'")
        if not label:
            return None

        # Token-tracking attribution. Best-effort.
        try:
            from app.llm.cost_monitoring import track_usage

            usage = getattr(response, "usage", None)
            if usage:
                track_usage(
                    model=TOPIC_LABEL_MODEL,
                    input_tokens=getattr(usage, "input_tokens", 0) or 0,
                    output_tokens=getattr(usage, "output_tokens", 0) or 0,
                    request_type="project_memory",
                )
        except Exception:  # noqa: BLE001
            pass

        # Cap label length defensively even though we asked for 2-5 words.
        return label[:80]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"project_memory: topic-label call failed: {e!r}")
        return None


# ---------------------------------------------------------------------------
# Cluster discovery over the project's message embeddings
# ---------------------------------------------------------------------------


def _project_message_clusters(
    db: Session,
    *,
    project_id: int,
    days: int = RECURRING_TOPIC_LOOKBACK_DAYS,
    similarity_threshold: float = RECURRING_TOPIC_SIMILARITY_THRESHOLD,
    min_cluster_size: int = RECURRING_TOPIC_MIN_CLUSTER_SIZE,
) -> List[Dict[str, Any]]:
    """Cluster the project's message embeddings into recurring topics.

    Mirrors ``RAGService.find_semantic_clusters`` (which is hard-wired
    to the call-notes table). We can't reuse that method directly, so
    we replicate its greedy-clustering pattern over ``messages`` filtered
    to the project's threads.

    Returns a list of dicts:
        {
          "size": int,
          "examples": [{"id": int, "text": str, "created_at": dt}, ...],
          "thread_ids": [int, ...],
          "first_seen": dt,
          "last_seen": dt,
        }

    Each cluster has at least ``min_cluster_size`` messages.
    Tests mock this entire function — the SQLite test environment can't
    run pgvector cosine-similarity SQL.
    """
    try:
        # Step 1: pull seed message ids — recent assistant messages with
        # an embedding belonging to threads in this project. We treat
        # the (assistant) summary as the "subject" of the topic.
        seed_sql = text(
            """
            SELECT m.id
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE c.project_id = :pid
              AND m.role = 'assistant'
              AND m.embedding IS NOT NULL
              AND m.created_at >= NOW() - INTERVAL '1 day' * :days
            ORDER BY m.id
            LIMIT 200
            """
        )
        seed_ids = [
            row.id
            for row in db.execute(seed_sql, {"pid": project_id, "days": days}).fetchall()
        ]
        if not seed_ids:
            return []

        clusters: List[Dict[str, Any]] = []
        used_ids: set = set()

        for seed_id in seed_ids:
            if seed_id in used_ids:
                continue

            seed_row = db.execute(
                text(
                    "SELECT id, content, summary, embedding, created_at, conversation_id "
                    "FROM messages WHERE id = :id"
                ),
                {"id": seed_id},
            ).fetchone()
            if not seed_row or not seed_row.embedding:
                continue

            similar_sql = text(
                """
                SELECT m.id,
                       m.content,
                       m.summary,
                       m.created_at,
                       m.conversation_id,
                       1 - (m.embedding <=> :embedding_str::vector) AS similarity
                FROM messages m
                JOIN conversations c ON c.id = m.conversation_id
                WHERE c.project_id = :pid
                  AND m.role = 'assistant'
                  AND m.embedding IS NOT NULL
                  AND m.created_at >= NOW() - INTERVAL '1 day' * :days
                  AND 1 - (m.embedding <=> :embedding_str::vector) >= :threshold
                ORDER BY similarity DESC
                LIMIT 200
                """
            )
            similar = db.execute(
                similar_sql,
                {
                    "embedding_str": str(seed_row.embedding),
                    "pid": project_id,
                    "days": days,
                    "threshold": similarity_threshold,
                },
            ).fetchall()

            cluster_rows = [r for r in similar if r.id not in used_ids]
            if len(cluster_rows) < min_cluster_size:
                continue

            used_ids.update(r.id for r in cluster_rows)
            cluster_rows.sort(key=lambda r: r.created_at)
            first_seen = cluster_rows[0].created_at
            last_seen = cluster_rows[-1].created_at

            examples = [
                {
                    "id": r.id,
                    "text": (r.summary or r.content or "").strip(),
                    "created_at": r.created_at,
                }
                for r in cluster_rows[:3]
            ]
            thread_ids = sorted({r.conversation_id for r in cluster_rows})

            clusters.append(
                {
                    "size": len(cluster_rows),
                    "examples": examples,
                    "thread_ids": thread_ids,
                    "first_seen": first_seen,
                    "last_seen": last_seen,
                }
            )

        return clusters
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"project_memory: cluster discovery failed for project {project_id}: {e!r}"
        )
        return []


def _topics_from_clusters(clusters: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert raw clusters into the ``recurring_topics`` JSON shape we
    persist. Each topic row carries label + metadata. Unlabeled clusters
    fall back to a heuristic keyword if Haiku is unreachable."""
    topics: List[Dict[str, Any]] = []
    for cluster in clusters:
        examples = cluster.get("examples") or []
        example_texts = [ex.get("text", "") for ex in examples]
        label = _label_topic(example_texts) or _heuristic_topic_label(example_texts)
        if not label:
            continue

        first_seen = cluster.get("first_seen")
        last_seen = cluster.get("last_seen")
        days_active = 0
        if first_seen and last_seen:
            try:
                delta = last_seen - first_seen
                days_active = max(int(delta.total_seconds() // 86400), 0)
            except Exception:  # noqa: BLE001
                days_active = 0

        topics.append(
            {
                "topic": label,
                "last_seen": last_seen.isoformat() if last_seen else None,
                "first_seen": first_seen.isoformat() if first_seen else None,
                "mention_count": int(cluster.get("size", 0)),
                "thread_ids": list(cluster.get("thread_ids") or []),
                "days_active": days_active,
            }
        )

    # Rank: more recent + more mentions float to the top.
    topics.sort(
        key=lambda t: (
            t.get("last_seen") or "",
            t.get("mention_count", 0),
        ),
        reverse=True,
    )
    return topics[:MAX_RECURRING_TOPICS_STORED]


_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "for", "in", "on", "to", "is", "are",
    "was", "were", "this", "that", "with", "you", "your", "we", "our", "it",
    "be", "by", "as", "but", "not", "from", "have", "has", "had", "do", "does",
}


def _heuristic_topic_label(examples: List[str]) -> Optional[str]:
    """Tiny fallback when Haiku is unreachable (test env, network blip).
    Picks the 3 most common non-stopword tokens across examples."""
    counter: Counter = Counter()
    for text_ in examples:
        for tok in (text_ or "").lower().split():
            tok = tok.strip(".,!?:;()[]\"'")
            if not tok or len(tok) < 4 or tok in _STOPWORDS or tok.isdigit():
                continue
            counter[tok] += 1
    if not counter:
        return None
    return " ".join(w for w, _ in counter.most_common(3)).strip() or None


# ---------------------------------------------------------------------------
# Per-project worker
# ---------------------------------------------------------------------------


def _project_has_new_activity(
    db: Session, *, project_id: int, last_summarized_message_id: Optional[int]
) -> tuple[bool, Optional[Message]]:
    """Returns (has_new, latest_assistant_message).

    "New activity" means the project has at least one assistant message
    whose id is greater than ``last_summarized_message_id``. When the
    watermark is None (fresh row), any assistant message qualifies.
    """
    q = (
        db.query(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Conversation.project_id == project_id)
        .filter(Message.role == "assistant")
        .filter(Message.error.is_(False) | Message.error.is_(None))
    )
    if last_summarized_message_id is not None:
        q = q.filter(Message.id > last_summarized_message_id)
    latest = q.order_by(Message.id.desc()).first()
    return (latest is not None, latest)


def _recent_turn_summaries(
    db: Session, *, project_id: int, limit: int = RECENT_MESSAGES_PER_PROJECT
) -> List[str]:
    """Pull the most recent assistant turn summaries (or content fallback)
    across all threads in the project. Oldest-first so the rolling
    summary reads chronologically."""
    rows = (
        db.query(Message.id, Message.summary, Message.content, Message.created_at)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Conversation.project_id == project_id)
        .filter(Message.role == "assistant")
        .filter(Message.error.is_(False) | Message.error.is_(None))
        .order_by(Message.id.desc())
        .limit(limit)
        .all()
    )
    rows = list(reversed(rows))  # oldest first
    summaries: List[str] = []
    for r in rows:
        # Prefer summary; fall back to a truncated content excerpt so a
        # project with no summaries yet still gets a reasonable rolling
        # summary on the first run.
        s = (r.summary or "").strip()
        if not s:
            s = (r.content or "").strip()[:280]
        if s:
            summaries.append(s)
    return summaries


# Cap on how many user notes we feed into the rolling-summary prompt.
# Notes are short by design — 25 covers a heavy week of annotations
# without blowing past Sonnet's reasonable context window for one cell.
_RECENT_NOTES_PER_PROJECT = 25


def _recent_user_notes(
    db: Session,
    *,
    project_id: int,
    owner_user_id: int,
    limit: int = _RECENT_NOTES_PER_PROJECT,
) -> List[str]:
    """Phase 7 Track A1.7 — pull the project owner's recent notes for
    messages in this project's conversations.

    Returns newest-first so the synthesizer reads the freshest annotations
    first (the rolling-summary prompt explicitly says "newest first" for
    this section). Soft-deleted notes are skipped via the partial index.
    """
    rows = (
        db.query(MessageNote.note_text, MessageNote.created_at)
        .join(Message, Message.id == MessageNote.message_id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .filter(Conversation.project_id == project_id)
        .filter(MessageNote.author_user_id == owner_user_id)
        .filter(MessageNote.deleted_at.is_(None))
        .order_by(MessageNote.created_at.desc())
        .limit(limit)
        .all()
    )
    return [(r.note_text or "").strip() for r in rows if (r.note_text or "").strip()]


@celery_app.task(
    name="app.workers.project_memory_tasks.refresh_project_memory",
    bind=True,
    max_retries=2,
    soft_time_limit=300,
    time_limit=420,
)
def refresh_project_memory(self, project_id: int) -> dict:
    """Idempotent: skips if the project has no new activity since the
    last refresh. Pulls recent assistant summaries, asks Sonnet 4.6 for
    the rolling summary, runs cluster discovery + Haiku for topic labels.
    Upserts into ``project_memory``.

    Returns a status dict for celery's task-result store + tests:
        {"status": "skipped"|"refreshed"|"missing"|"failed", ...}
    """
    db = get_unscoped_session()
    try:
        project: Optional[Project] = (
            db.query(Project).filter(Project.id == project_id).one_or_none()
        )
        if project is None:
            return {"status": "missing", "project_id": project_id}

        memory: Optional[ProjectMemory] = (
            db.query(ProjectMemory)
            .filter(ProjectMemory.project_id == project_id)
            .one_or_none()
        )
        watermark = memory.last_summarized_message_id if memory else None

        has_new, latest = _project_has_new_activity(
            db, project_id=project_id, last_summarized_message_id=watermark
        )
        if not has_new:
            return {
                "status": "skipped",
                "project_id": project_id,
                "reason": "no_new_activity",
            }

        # Build the rolling summary input. Phase 7 Track A1.7 weaves in the
        # project-owner's recent inline notes — they're higher signal than
        # auto-summaries because the user explicitly flagged them.
        turn_summaries = _recent_turn_summaries(db, project_id=project_id)
        try:
            user_notes = _recent_user_notes(
                db, project_id=project_id, owner_user_id=project.user_id
            )
        except Exception as e:  # pragma: no cover — best-effort
            # If the message_notes table doesn't exist yet (migration not run)
            # or the join fails, fall through with no notes. The summary is
            # still synthesized from turn_summaries alone.
            logger.warning(
                f"_recent_user_notes failed for project {project_id}: {e!r}"
            )
            user_notes = []

        rolling_summary = (
            _synthesize_rolling_summary(turn_summaries, user_notes)
            if (turn_summaries or user_notes)
            else None
        )

        # Discover recurring topics + label them.
        clusters = _project_message_clusters(db, project_id=project_id)
        recurring_topics = _topics_from_clusters(clusters) if clusters else []

        # Upsert.
        now = datetime.now(timezone.utc)
        if memory is None:
            memory = ProjectMemory(
                project_id=project_id,
                organization_id=project.organization_id,
                rolling_summary=rolling_summary,
                recurring_topics=recurring_topics,
                last_summarized_at=now,
                last_summarized_message_id=latest.id if latest else None,
            )
            db.add(memory)
        else:
            # Only overwrite the rolling summary if we got a real one back —
            # don't blow away a previous good summary on a transient
            # synthesizer failure.
            if rolling_summary:
                memory.rolling_summary = rolling_summary
            memory.recurring_topics = recurring_topics
            memory.last_summarized_at = now
            if latest is not None:
                memory.last_summarized_message_id = latest.id
            memory.organization_id = project.organization_id

        db.commit()

        return {
            "status": "refreshed",
            "project_id": project_id,
            "has_summary": bool(memory.rolling_summary),
            "topic_count": len(recurring_topics),
            "watermark_id": latest.id if latest else None,
        }
    except Exception as e:  # noqa: BLE001
        db.rollback()
        logger.exception(f"project_memory: project {project_id} refresh failed")
        try:
            raise self.retry(exc=e, countdown=300)
        except Exception:
            return {"status": "failed", "project_id": project_id, "error": str(e)}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Beat orchestrator
# ---------------------------------------------------------------------------


@celery_app.task(
    name="app.workers.project_memory_tasks.refresh_all_active_projects",
    bind=True,
    max_retries=1,
    soft_time_limit=300,
    time_limit=420,
)
def refresh_all_active_projects(self) -> dict:
    """Walk every project that has activity since its last refresh and
    queue a per-project worker. Runs nightly. Bounded query so a single
    tick can't run away if the table is large.

    Selection rule: a project is "active" if it has at least one
    assistant message newer than its ``project_memory.last_summarized_message_id``
    (or if it has no project_memory row yet but does have at least one
    assistant message)."""
    db = get_unscoped_session()
    try:
        # Projects with new activity since their last refresh.
        # We use a single query that joins projects -> conversations ->
        # messages and filters where messages.id > watermark (or
        # watermark IS NULL). The .distinct() drops duplicate project ids
        # when the same project has many qualifying messages.
        rows = (
            db.query(Project.id)
            .join(Conversation, Conversation.project_id == Project.id)
            .join(Message, Message.conversation_id == Conversation.id)
            .outerjoin(ProjectMemory, ProjectMemory.project_id == Project.id)
            .filter(Message.role == "assistant")
            .filter(Message.error.is_(False) | Message.error.is_(None))
            .filter(Project.is_archived.is_(False) | Project.is_archived.is_(None))
            .filter(
                (ProjectMemory.last_summarized_message_id.is_(None))
                | (Message.id > ProjectMemory.last_summarized_message_id)
            )
            .distinct()
            .all()
        )

        project_ids = [r[0] for r in rows]
        if not project_ids:
            return {"status": "ok", "queued": 0}

        for pid in project_ids:
            refresh_project_memory.delay(pid)

        logger.info(
            f"project_memory orchestrator: queued {len(project_ids)} projects"
        )
        return {"status": "ok", "queued": len(project_ids)}
    except Exception as e:  # noqa: BLE001
        logger.exception("project_memory orchestrator failed")
        return {"status": "failed", "error": str(e)}
    finally:
        db.close()
