"""CRM search-column backfills.

One-shot Celery tasks that populate denormalized search columns added by
migrations. Designed to be run-once-and-forget — re-invoking is idempotent
(only rows missing the target column are touched), so the worker can be
restarted mid-run without losing progress or double-writing.

Tasks
-----
backfill_crm_contact_name_search
    Populates ``crm_enhancement.contact_name_search`` (added by migration
    216_crm_enhancement_contact_name_search) from the encrypted
    ``contact_name`` column. After this task completes, the Prospects
    search endpoint can ``ilike`` against substrings of the patient's
    name. Backed by the pg_trgm GIN index from the same migration.

Why this isn't a synchronous data migration
------------------------------------------
``contact_name`` is ``EncryptedString``. Decrypting 1.4M+ rows during the
alembic ``upgrade`` would (a) block the migration for an unbounded amount
of time, (b) risk triggering the CPTS alembic-conflict path documented in
``CLAUDE.md``, and (c) hold a single transaction open against the largest
CRM table for the duration. A Celery task in batched, committed chunks
is the right shape.

Invocation
----------
    celery -A app.workers.celery_app call \\
        app.workers.crm_search_backfill_tasks.backfill_crm_contact_name_search

Or via flower / the admin UI. No arguments required.
"""

from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import CRMEnhancement


# How many rows to materialize-and-update per commit cycle. 1000 is a
# safe default for the EncryptedString decryption cost: ~1ms/row gives a
# ~1s per chunk wall time, leaving the worker responsive to other queue
# traffic between commits. Bump to 2500-5000 for dedicated backfill runs
# in a maintenance window.
_CHUNK_SIZE = 1000


def _normalize(name: Optional[str]) -> Optional[str]:
    """Match the ORM listener's transform exactly so backfilled rows are
    indistinguishable from rows written through the listener."""
    if name is None:
        return None
    normalized = str(name).strip().lower()
    return normalized[:255] if normalized else None


def _process_chunk(db: Session) -> int:
    """Process one chunk. Returns the number of rows updated.

    The query is deliberately narrow:
      - ``contact_name_search IS NULL``  — skip rows the ORM listener has
        already filled (new writes since migration 216 land already-synced)
      - ``contact_name IS NOT NULL``     — empty plaintext stays NULL on
        the search side too; matches the listener's behavior
    """
    rows = (
        db.query(CRMEnhancement)
        .filter(CRMEnhancement.contact_name_search.is_(None))
        .filter(CRMEnhancement.contact_name.isnot(None))
        .limit(_CHUNK_SIZE)
        .all()
    )
    if not rows:
        return 0

    updated = 0
    for row in rows:
        normalized = _normalize(row.contact_name)
        if normalized is None:
            # Decrypted-but-empty case (whitespace-only name). Still flip
            # the column from NULL → empty-string-equivalent so the next
            # query's `IS NULL` filter doesn't re-pick the row forever.
            # Using '' instead of NULL is a deliberate sentinel: it means
            # "we looked at this row and there's nothing to search on."
            row.contact_name_search = ""
        else:
            row.contact_name_search = normalized
        updated += 1

    db.commit()
    return updated


@celery_app.task(
    name="app.workers.crm_search_backfill_tasks.backfill_crm_contact_name_search",
    bind=True,
    max_retries=0,        # Idempotent — retries don't help; just re-invoke
    soft_time_limit=3300,  # 55 min
    time_limit=3600,        # 60 min hard limit
)
def backfill_crm_contact_name_search(self) -> dict:
    """Populate ``crm_enhancement.contact_name_search`` for existing rows.

    Iterates ``_CHUNK_SIZE`` rows at a time, decrypting each row's
    ``contact_name`` via the EncryptedString TypeDecorator and writing the
    lowercased projection back. Commits per chunk so a worker restart
    resumes cleanly without redoing finished work.

    Returns a dict suitable for logging / dashboard display:
        {"chunks": int, "rows_updated": int, "completed": bool}
    """
    logger.info("Starting backfill_crm_contact_name_search")
    db = get_unscoped_session()
    chunks = 0
    total = 0
    completed = False
    try:
        while True:
            n = _process_chunk(db)
            if n == 0:
                completed = True
                break
            chunks += 1
            total += n
            if chunks % 10 == 0:
                logger.info(
                    f"backfill_crm_contact_name_search: "
                    f"{chunks} chunks, {total} rows updated"
                )
    except Exception:
        logger.exception("backfill_crm_contact_name_search failed mid-run")
        raise
    finally:
        db.close()

    logger.info(
        f"backfill_crm_contact_name_search done: "
        f"chunks={chunks}, rows_updated={total}, completed={completed}"
    )
    return {"chunks": chunks, "rows_updated": total, "completed": completed}
