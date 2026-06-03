"""
Background tasks for generating and updating call note embeddings.

Celery tasks for:
1. One-time bulk embedding of all existing call notes
2. Batch processing for initial data population
3. Daily incremental embedding of new call notes
"""

from datetime import datetime, timedelta
from sqlalchemy import text
from loguru import logger
from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session
from app.llm.embedding_service import EmbeddingService
from app.workers.celery_app import celery_app


# Notes whose entire content is a CTM transcription URL ("/api/v1/.../transcription.json"
# or "https://..."). Embedding a URL string carries no semantic signal for the
# AI Analyst RAG over call notes; exclude them at the SQL filter so we don't
# waste OpenAI tokens or pollute the vector index.
_URL_NOTE_FILTER = "AND call_note NOT LIKE 'http%' AND call_note NOT LIKE '/api/%'"


def _generate_embeddings_batch(db, embedding_service, rows) -> int:
    """Embed a fetched batch of (id, call_note) rows and UPDATE rows in place.

    Returns the number of rows successfully embedded.
    """
    if not rows:
        return 0

    note_ids = [row.id for row in rows]
    texts = [row.call_note for row in rows]

    import asyncio
    embeddings = asyncio.run(embedding_service.embed_batch(texts, batch_size=100))

    updated = 0
    for note_id, embedding in zip(note_ids, embeddings):
        if not embedding:
            continue
        embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"
        db.execute(text(
            "UPDATE crm_enhancement"
            " SET call_note_embedding = CAST(:embedding AS vector),"
            " embedding_generated_at = NOW(),"
            " embedding_model = 'text-embedding-3-small'"
            " WHERE id = :note_id"
        ), {"embedding": embedding_str, "note_id": note_id})
        updated += 1

    db.commit()
    return updated


@celery_app.task(
    name="app.workers.call_notes_embedding_tasks.embed_all_call_notes",
    bind=True,
    soft_time_limit=7200,
    time_limit=7500,
)
def embed_all_call_notes(self, batch_size: int = 500, max_batches: int = 100):
    """One-time bulk embedding of all existing call notes that lack one.

    Default cap of 100 batches × 500 rows = 50,000 notes per invocation. Re-run
    until the count reaches 0; this prevents a single 7-hour run from hogging
    the queue if the backlog is large.

    Args:
        batch_size: Notes per OpenAI batch (default 500).
        max_batches: Safety cap on batches per invocation.
    """
    logger.info("Starting bulk embedding task for all call notes...")

    db = get_unscoped_session()
    embedding_service = EmbeddingService()

    try:
        result = db.execute(text(
            "SELECT COUNT(*) FROM crm_enhancement"
            " WHERE call_note IS NOT NULL"
            " AND call_note != ''"
            " AND call_note_embedding IS NULL"
            f" {_URL_NOTE_FILTER}"
        ))
        total_notes = result.scalar()
        logger.info(f"Found {total_notes} notes without embeddings")

        if total_notes == 0:
            logger.info("All call notes already have embeddings")
            return {"status": "noop", "processed": 0, "remaining": 0}

        processed = 0
        batches = 0
        while batches < max_batches:
            result = db.execute(text(
                "SELECT id, call_note FROM crm_enhancement"
                " WHERE call_note IS NOT NULL"
                " AND call_note != ''"
                " AND call_note_embedding IS NULL"
                f" {_URL_NOTE_FILTER}"
                " LIMIT :batch_size"
            ), {"batch_size": batch_size})
            rows = result.fetchall()
            if not rows:
                break

            updated = _generate_embeddings_batch(db, embedding_service, rows)
            processed += updated
            batches += 1

            pct = (processed / total_notes * 100) if total_notes > 0 else 0
            logger.info(f"Progress: {processed}/{total_notes} ({pct:.1f}%)")

        remaining = max(total_notes - processed, 0)
        cost, cost_str = EmbeddingService.estimate_cost(processed)
        logger.info(
            f"Bulk embedding batch complete: {processed} notes embedded "
            f"(remaining: {remaining}, est. cost this run: {cost_str})"
        )
        return {
            "status": "success",
            "processed": processed,
            "remaining": remaining,
            "estimated_cost": cost_str,
        }

    except Exception:
        logger.exception("Error during bulk embedding")
        db.rollback()
        raise

    finally:
        db.close()


@celery_app.task(
    name="app.workers.call_notes_embedding_tasks.embed_new_call_notes_daily",
    bind=True,
    soft_time_limit=1800,
    time_limit=1920,
)
def embed_new_call_notes_daily(self, max_rows: int = 5000):
    """Daily task to embed call notes that lack an embedding.

    Originally filtered on `lead_created_at >= NOW() - 24h`, which produced 0
    rows in steady state because call notes are added to *existing* leads over
    days/weeks/months — the lead row's created_at stays anchored at acquisition
    time, but `call_note` text gets appended later. The right filter is
    `call_note_embedding IS NULL`: it picks up newly-written notes regardless
    of when the parent lead was created.

    Args:
        max_rows: Cap on rows per daily run. Default 5000 lets one day's typical
            note volume drain and still finishes well under the soft-time-limit.
    """
    logger.info("Running daily embedding task for call notes...")

    db = get_unscoped_session()
    embedding_service = EmbeddingService()

    try:
        result = db.execute(text(
            "SELECT COUNT(*) FROM crm_enhancement"
            " WHERE call_note IS NOT NULL"
            " AND call_note != ''"
            " AND call_note_embedding IS NULL"
            f" {_URL_NOTE_FILTER}"
        ))
        total_pending = result.scalar()
        logger.info(f"Found {total_pending} unembedded notes")

        if total_pending == 0:
            logger.info("No notes to embed")
            return {"status": "noop", "processed": 0}

        result = db.execute(text(
            "SELECT id, call_note FROM crm_enhancement"
            " WHERE call_note IS NOT NULL"
            " AND call_note != ''"
            " AND call_note_embedding IS NULL"
            f" {_URL_NOTE_FILTER}"
            " ORDER BY id DESC"
            " LIMIT :max_rows"
        ), {"max_rows": max_rows})
        rows = result.fetchall()

        updated = _generate_embeddings_batch(db, embedding_service, rows)

        cost, cost_str = EmbeddingService.estimate_cost(updated)
        logger.info(
            f"Daily embedding complete: {updated} embedded "
            f"(remaining: {max(total_pending - updated, 0)}, est. cost: {cost_str})"
        )
        return {
            "status": "success",
            "processed": updated,
            "remaining": max(total_pending - updated, 0),
        }

    except Exception:
        logger.exception("Error in daily embedding task")
        db.rollback()
        raise

    finally:
        db.close()


@celery_app.task(
    name="app.workers.call_notes_embedding_tasks.embed_call_notes_batch",
    bind=True,
    soft_time_limit=1800,
    time_limit=1920,
)
def embed_call_notes_batch(self, offset: int = 0, limit: int = 1000):
    """Manual batch helper for ad-hoc backfill operations.

    Unlike the daily/bulk tasks, this one explicitly OFFSETs into the unembedded
    backlog so an operator can chunk a large backfill by hand if needed.
    """
    logger.info(f"Processing batch: offset={offset}, limit={limit}")

    db = get_unscoped_session()
    embedding_service = EmbeddingService()

    try:
        result = db.execute(text(
            "SELECT id, call_note FROM crm_enhancement"
            " WHERE call_note IS NOT NULL"
            " AND call_note != ''"
            " AND call_note_embedding IS NULL"
            f" {_URL_NOTE_FILTER}"
            " ORDER BY id"
            " OFFSET :offset LIMIT :limit"
        ), {"offset": offset, "limit": limit})

        rows = result.fetchall()
        if not rows:
            logger.info("No notes found for this batch")
            return {"status": "noop", "processed": 0}

        updated = _generate_embeddings_batch(db, embedding_service, rows)
        logger.info(f"Batch complete: {updated}/{len(rows)} notes embedded")
        return {"status": "success", "processed": updated, "scanned": len(rows)}

    except Exception:
        logger.exception("Error in batch embedding")
        db.rollback()
        raise

    finally:
        db.close()
