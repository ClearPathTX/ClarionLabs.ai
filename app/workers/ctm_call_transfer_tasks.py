"""
CTM Call Transfer Tasks

Copies CallTrackingMetrics call rows from ClearPath's internal org to external
tenant orgs based on per-tenant `tracking_source` allowlists. Use case:
ClearPath manages CTM tracking for tenants — calls flow into ClearPath's
`call_level_data` via CPTS sync and need to surface in each tenant's CRM /
analyst / dashboards.

Configuration lives in Organization.settings.ctm_call_transfer:
{
    "enabled": true,
    "source_tracking_sources": ["Flagler - Paid Search", "Flagler - Organic"]
}

Mirrors the structure of app/workers/meta_lead_transfer_tasks.py.
"""
from datetime import datetime, timezone

from celery import shared_task
from loguru import logger
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import CallLevelData, Organization
from app.services.cache_service import get_redis_client
from app.services.org_resolver import CLEARPATH_ORG_ID


def _build_upsert_stmt(table, insert_data, conflict_cols, dialect_name):
    """Build a dialect-specific INSERT … ON CONFLICT DO NOTHING statement.

    Postgres in prod; SQLite for tests via `insert(...).on_conflict_do_nothing()`
    on the sqlite dialect. Both signatures match.
    """
    if dialect_name == "sqlite":
        stmt = sqlite_insert(table).values(**insert_data)
        return stmt.on_conflict_do_nothing(index_elements=conflict_cols)
    stmt = pg_insert(table).values(**insert_data)
    return stmt.on_conflict_do_nothing(index_elements=conflict_cols)

WATERMARK_PREFIX = "ctm_transfer"
BATCH_SIZE = 500

# Columns we override on copy; everything else is carried over from the source row.
_OVERRIDE_COLUMNS = {"organization_id", "source_call_id"}


@shared_task(name="app.workers.ctm_call_transfer_tasks.sync_all_ctm_call_transfers")
def sync_all_ctm_call_transfers():
    """Beat task: find all orgs with ctm_call_transfer enabled, dispatch transfers."""
    db = get_unscoped_session()
    try:
        orgs = db.query(Organization).filter(
            text("settings->'ctm_call_transfer'->>'enabled' = 'true'")
        ).all()

        if not orgs:
            logger.debug("No orgs configured for CTM call transfer")
            return {"dispatched": 0}

        dispatched = 0
        for org in orgs:
            transfer_ctm_calls_to_org.delay(str(org.id))
            dispatched += 1

        logger.info(f"CTM call transfer: dispatched {dispatched} org transfers")
        return {"dispatched": dispatched}
    except Exception as e:
        logger.error(f"CTM call transfer dispatch failed: {e}")
        raise
    finally:
        db.close()


@shared_task(
    name="app.workers.ctm_call_transfer_tasks.transfer_ctm_calls_to_org",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def transfer_ctm_calls_to_org(self, target_org_id: str, dry_run: bool = False):
    """
    Transfer CTM calls from ClearPath org to a target org.

    Reads source rows from ClearPath's call_level_data filtered by configured
    tracking_source values. INSERTs into the same table with the target org_id.
    Dedup via ON CONFLICT on the composite PK (organization_id, call_id).
    Uses Redis watermark for incremental sync.
    """
    db = get_unscoped_session()
    try:
        org = db.query(Organization).filter(Organization.id == target_org_id).first()
        if not org:
            logger.error(f"CTM call transfer: target org {target_org_id} not found")
            return {"error": "org_not_found"}

        settings = org.settings or {}
        transfer_config = settings.get("ctm_call_transfer", {})
        if not transfer_config.get("enabled"):
            logger.info(f"CTM call transfer: org {target_org_id} not enabled, skipping")
            return {"skipped": "not_enabled"}

        source_tracking_sources = transfer_config.get("source_tracking_sources", [])
        if not source_tracking_sources:
            logger.warning(f"CTM call transfer: org {target_org_id} has no source_tracking_sources")
            return {"skipped": "no_tracking_sources"}

        watermark = _get_watermark(target_org_id)

        # Pull matching source rows from ClearPath as plain row-mappings (dicts).
        # ORM objects expire on db.commit() inside the loop and lose all their
        # attribute state, which previously caused NULL inserts on batch 2+
        # — Core .mappings().all() gives us raw immutable dicts that survive
        # commits. Bypasses EncryptedString descriptors so encrypted columns
        # copy as ciphertext.
        from sqlalchemy import select
        stmt = select(CallLevelData.__table__).where(
            CallLevelData.__table__.c.organization_id == CLEARPATH_ORG_ID,
            CallLevelData.__table__.c.tracking_source.in_(source_tracking_sources),
        )
        if watermark:
            stmt = stmt.where(CallLevelData.__table__.c.call_datetime > watermark)
        stmt = stmt.order_by(CallLevelData.__table__.c.call_datetime.asc())
        source_rows = db.execute(stmt).mappings().all()

        if not source_rows:
            logger.debug(f"CTM call transfer: no new calls for org {target_org_id}")
            return {"transferred": 0, "skipped": 0, "total_source": 0}

        transferred = 0
        skipped_dup = 0
        skipped_err = 0
        last_call_datetime = None

        for i in range(0, len(source_rows), BATCH_SIZE):
            batch = source_rows[i:i + BATCH_SIZE]

            for source in batch:
                # `source` is a row-mapping (dict-like). Access values via [].
                source_call_datetime = source["call_datetime"]
                source_call_id = source["call_id"]

                if dry_run:
                    transferred += 1
                    if source_call_datetime:
                        last_call_datetime = source_call_datetime
                    continue

                try:
                    insert_data = _copy_call(source, target_org_id)
                    upsert_stmt = _build_upsert_stmt(
                        CallLevelData.__table__,
                        insert_data,
                        ['organization_id', 'call_id'],
                        db.bind.dialect.name,
                    )
                    # SAVEPOINT per row so a single bad insert doesn't poison the
                    # outer transaction (Postgres would otherwise raise
                    # InFailedSqlTransaction on every subsequent statement until
                    # the outer block rolls back).
                    savepoint = db.begin_nested()
                    try:
                        result = db.execute(upsert_stmt)
                        savepoint.commit()
                    except Exception:
                        savepoint.rollback()
                        raise
                    # rowcount is 1 on insert, 0 on conflict-skip
                    if result.rowcount and result.rowcount > 0:
                        transferred += 1
                    else:
                        skipped_dup += 1
                    if source_call_datetime:
                        last_call_datetime = source_call_datetime
                except Exception as e:
                    skipped_err += 1
                    logger.warning(
                        f"CTM call transfer: error copying call {source_call_id}: {e}"
                    )

            if not dry_run:
                db.commit()

        if last_call_datetime and not dry_run:
            _set_watermark(target_org_id, last_call_datetime)

        _set_last_run_stats(target_org_id, {
            "transferred": transferred,
            "skipped_dup": skipped_dup,
            "skipped_err": skipped_err,
            "total_source": len(source_rows),
            "dry_run": dry_run,
            "ran_at": datetime.now(timezone.utc).isoformat(),
        })

        logger.info(
            f"CTM call transfer to {target_org_id}: "
            f"transferred={transferred}, skipped_dup={skipped_dup}, "
            f"skipped_err={skipped_err}, total={len(source_rows)}, dry_run={dry_run}"
        )

        return {
            "transferred": transferred,
            "skipped_dup": skipped_dup,
            "skipped_err": skipped_err,
            "total_source": len(source_rows),
            "dry_run": dry_run,
        }

    except Exception as e:
        logger.error(f"CTM call transfer to {target_org_id} failed: {e}")
        db.rollback()
        raise self.retry(exc=e)
    finally:
        db.close()


# =============================================================================
# Field Copy Helper
# =============================================================================

def _copy_call(source, target_org_id: str) -> dict:
    """
    Build an INSERT dict for a new CallLevelData row from `source` (a
    SQLAlchemy Core RowMapping — dict-like), overriding organization_id and
    setting source_call_id for lineage.

    Using a RowMapping instead of an ORM object means values stay intact even
    after a `db.commit()` clears the ORM session — that bug caused NULL
    inserts on every row past the first batch when this used inspect(orm_obj).
    """
    table = CallLevelData.__table__
    insert_data = {}
    for col in table.columns:
        if col.name in _OVERRIDE_COLUMNS:
            continue
        insert_data[col.name] = source[col.name]

    insert_data["organization_id"] = target_org_id
    insert_data["source_call_id"] = source["call_id"]

    return insert_data


# =============================================================================
# Redis Watermark Helpers
# =============================================================================

def _get_watermark(target_org_id: str) -> datetime | None:
    redis_client = get_redis_client()
    if not redis_client:
        return None
    try:
        val = redis_client.get(f"{WATERMARK_PREFIX}:{target_org_id}:last_call_datetime")
        if val:
            return datetime.fromisoformat(val)
    except Exception as e:
        logger.warning(f"Redis watermark read failed for {target_org_id}: {e}")
    return None


def _set_watermark(target_org_id: str, call_datetime: datetime):
    redis_client = get_redis_client()
    if not redis_client:
        return
    try:
        redis_client.set(
            f"{WATERMARK_PREFIX}:{target_org_id}:last_call_datetime",
            call_datetime.isoformat(),
        )
    except Exception as e:
        logger.warning(f"Redis watermark write failed for {target_org_id}: {e}")


def _set_last_run_stats(target_org_id: str, stats: dict):
    redis_client = get_redis_client()
    if not redis_client:
        return
    try:
        import json
        redis_client.setex(
            f"{WATERMARK_PREFIX}:{target_org_id}:last_run",
            86400 * 7,
            json.dumps(stats),
        )
    except Exception as e:
        logger.warning(f"Redis stats write failed for {target_org_id}: {e}")


def get_transfer_stats(target_org_id: str) -> dict | None:
    """Public helper — used by admin API to read last run stats."""
    redis_client = get_redis_client()
    if not redis_client:
        return None
    try:
        import json
        val = redis_client.get(f"{WATERMARK_PREFIX}:{target_org_id}:last_run")
        if val:
            return json.loads(val)
    except Exception as e:
        logger.warning(f"Redis stats read failed for {target_org_id}: {e}")
    return None


def get_watermark(target_org_id: str) -> str | None:
    """Public helper — used by admin API to read watermark."""
    wm = _get_watermark(target_org_id)
    return wm.isoformat() if wm else None
