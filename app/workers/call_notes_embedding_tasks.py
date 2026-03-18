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


def embed_all_call_notes():
    """
    One-time bulk embedding of all existing call notes.

    This task processes all 18,850+ call notes without embeddings.
    Can be run as: celery -A app.workers call_notes_embedding_tasks.embed_all_call_notes
    Or triggered with: embed_all_call_notes.delay()
    """
    logger.info("🚀 Starting bulk embedding task for all call notes...")

    db = get_unscoped_session()
    embedding_service = EmbeddingService()

    try:
        # Count notes without embeddings
        result = db.execute(text("""
            SELECT COUNT(*) FROM crm_enhancement
            WHERE call_note IS NOT NULL
            AND call_note != ''
            AND (call_note_embedding IS NULL OR embedding_generated_at IS NULL)
        """))
        total_notes = result.scalar()
        logger.info(f"Found {total_notes} notes without embeddings")

        if total_notes == 0:
            logger.info("✓ All call notes already have embeddings!")
            return

        # Process in batches
        batch_size = 1000
        processed = 0

        while processed < total_notes:
            logger.info(f"Processing batch {processed // batch_size + 1}...")

            # Fetch batch of notes without embeddings
            result = db.execute(text(
                "SELECT id, call_note FROM crm_enhancement"
                " WHERE call_note IS NOT NULL"
                " AND call_note != ''"
                " AND (call_note_embedding IS NULL OR embedding_generated_at IS NULL)"
                " LIMIT :batch_size"
            ), {"batch_size": batch_size})

            rows = result.fetchall()
            if not rows:
                break

            # Extract texts and note IDs
            note_ids = [row.id for row in rows]
            texts = [row.call_note for row in rows]

            # Generate embeddings in parallel
            import asyncio
            embeddings = asyncio.run(embedding_service.embed_batch(texts, batch_size=100))

            # Update database with embeddings
            for note_id, embedding in zip(note_ids, embeddings):
                if embedding:
                    embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"
                    db.execute(text(
                        "UPDATE crm_enhancement"
                        " SET call_note_embedding = :embedding::vector,"
                        " embedding_generated_at = NOW(),"
                        " embedding_model = 'text-embedding-3-small'"
                        " WHERE id = :note_id"
                    ), {"embedding": embedding_str, "note_id": note_id})

            db.commit()
            processed += len(rows)

            # Log progress
            pct = (processed / total_notes * 100) if total_notes > 0 else 0
            logger.info(f"✓ Progress: {processed}/{total_notes} ({pct:.1f}%)")

        logger.info(f"✓ Bulk embedding complete! Processed {processed} notes")
        cost, cost_str = EmbeddingService.estimate_cost(processed)
        logger.info(f"Estimated cost: {cost_str}")

    except Exception as e:
        logger.error(f"Error during bulk embedding: {str(e)}")
        db.rollback()
        raise

    finally:
        db.close()


def embed_call_notes_batch(offset: int = 0, limit: int = 1000):
    """
    Process a batch of call notes for embedding.

    Useful for backfilling embeddings for large datasets.

    Args:
        offset: Starting position
        limit: Number of notes to process in this batch
    """
    logger.info(f"Processing batch: offset={offset}, limit={limit}")

    db = get_unscoped_session()
    embedding_service = EmbeddingService()

    try:
        # Fetch batch
        result = db.execute(text(
            "SELECT id, call_note FROM crm_enhancement"
            " WHERE call_note IS NOT NULL"
            " AND call_note != ''"
            " OFFSET :offset LIMIT :limit"
        ), {"offset": offset, "limit": limit})

        rows = result.fetchall()
        if not rows:
            logger.info("No notes found for this batch")
            return

        # Extract data
        note_ids = [row.id for row in rows]
        texts = [row.call_note for row in rows]

        # Generate embeddings
        import asyncio
        embeddings = asyncio.run(embedding_service.embed_batch(texts))

        # Update database
        updated = 0
        for note_id, embedding in zip(note_ids, embeddings):
            if embedding:
                embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"
                db.execute(text(
                    "UPDATE crm_enhancement"
                    " SET call_note_embedding = :embedding::vector,"
                    " embedding_generated_at = NOW(),"
                    " embedding_model = 'text-embedding-3-small'"
                    " WHERE id = :note_id"
                ), {"embedding": embedding_str, "note_id": note_id})
                updated += 1

        db.commit()
        logger.info(f"✓ Batch complete: {updated}/{len(rows)} notes embedded")

    except Exception as e:
        logger.error(f"Error in batch embedding: {str(e)}")
        db.rollback()
        raise

    finally:
        db.close()


def embed_new_call_notes_daily():
    """
    Daily task to embed new call notes (those created since yesterday).

    Scheduled to run every day at 7 AM.
    Keeps embeddings current for new leads added overnight.
    """
    logger.info("🌅 Running daily embedding task for new call notes...")

    db = get_unscoped_session()
    embedding_service = EmbeddingService()

    try:
        # Find new notes from last 24 hours without embeddings
        result = db.execute(text("""
            SELECT COUNT(*) FROM crm_enhancement
            WHERE call_note IS NOT NULL
            AND call_note != ''
            AND lead_created_at >= NOW() - INTERVAL '24 hours'
            AND call_note_embedding IS NULL
        """))

        count = result.scalar()
        logger.info(f"Found {count} new call notes to embed")

        if count == 0:
            logger.info("✓ No new notes to embed")
            return

        # Fetch new notes
        result = db.execute(text("""
            SELECT id, call_note FROM crm_enhancement
            WHERE call_note IS NOT NULL
            AND call_note != ''
            AND lead_created_at >= NOW() - INTERVAL '24 hours'
            AND call_note_embedding IS NULL
            LIMIT 1000
        """))

        rows = result.fetchall()

        # Extract data
        note_ids = [row.id for row in rows]
        texts = [row.call_note for row in rows]

        # Generate embeddings
        import asyncio
        embeddings = asyncio.run(embedding_service.embed_batch(texts))

        # Update database
        updated = 0
        for note_id, embedding in zip(note_ids, embeddings):
            if embedding:
                embedding_str = "[" + ",".join(str(x) for x in embedding) + "]"
                db.execute(text(
                    "UPDATE crm_enhancement"
                    " SET call_note_embedding = :embedding::vector,"
                    " embedding_generated_at = NOW(),"
                    " embedding_model = 'text-embedding-3-small'"
                    " WHERE id = :note_id"
                ), {"embedding": embedding_str, "note_id": note_id})
                updated += 1

        db.commit()

        cost, cost_str = EmbeddingService.estimate_cost(updated)
        logger.info(f"✓ Daily embedding complete: {updated} notes embedded (cost: {cost_str})")

    except Exception as e:
        logger.error(f"Error in daily embedding task: {str(e)}")
        db.rollback()
        raise

    finally:
        db.close()
