"""
Parser Accuracy Tracking - Async Batch Insertion

Provides non-blocking persistence for SmartQueryParser accuracy logs using
the same in-memory queue pattern as token_tasks.py.

Two queues:
- _parse_log_queue: new parse event records to INSERT
- _correction_queue: parse_log_ids whose correction_received should be set True
"""

import threading
from datetime import datetime, timezone
from typing import List, Dict, Any
from loguru import logger

from app.db.session import get_unscoped_session


# --- Insert queue (new parse log records) ---
_parse_log_queue: List[Dict[str, Any]] = []
_parse_log_lock = threading.Lock()

# --- Correction queue (UPDATE correction_received=True) ---
_correction_queue: List[str] = []  # list of parse_log_ids
_correction_lock = threading.Lock()

_BATCH_SIZE = 1  # Insert immediately; raise for high-volume deployments


def queue_parse_log_for_insert(record: Dict[str, Any]) -> None:
    """
    Queue a parse log record for async insertion.

    Thread-safe. Auto-flushes when batch size is reached.

    Args:
        record: Dict matching ParserAccuracyLog columns
    """
    global _parse_log_queue

    with _parse_log_lock:
        _parse_log_queue.append(record)
        if len(_parse_log_queue) >= _BATCH_SIZE:
            _flush_parse_logs_unsafe()


def queue_correction_update(parse_log_id: str) -> None:
    """
    Queue a correction update for a previous parse log row.

    Sets correction_received=True on the row identified by parse_log_id.

    Thread-safe. Auto-flushes immediately.

    Args:
        parse_log_id: UUID from the original ParsedQuery.parse_log_id
    """
    global _correction_queue

    with _correction_lock:
        _correction_queue.append(parse_log_id)
        _flush_corrections_unsafe()


def _flush_parse_logs_unsafe() -> int:
    """
    Internal: flush parse log records to DB. Caller must hold _parse_log_lock.

    Returns:
        Number of records inserted
    """
    global _parse_log_queue

    if not _parse_log_queue:
        return 0

    from app.models.sqlalchemy_models import ParserAccuracyLog

    records_to_insert = _parse_log_queue.copy()
    _parse_log_queue.clear()

    db = None
    try:
        db = get_unscoped_session()
        objects = []
        for data in records_to_insert:
            # Ensure created_at is a datetime
            if not isinstance(data.get("created_at"), datetime):
                data["created_at"] = datetime.now(timezone.utc)

            objects.append(ParserAccuracyLog(**data))

        if objects:
            db.bulk_save_objects(objects)
            db.commit()
            logger.debug(f"Flushed {len(objects)} parser accuracy log(s) to database")
            return len(objects)

        return 0

    except Exception as e:
        logger.error(f"Failed to flush parser accuracy logs: {e}")
        if db:
            db.rollback()
        _parse_log_queue.extend(records_to_insert)
        return 0

    finally:
        if db:
            db.close()


def _flush_corrections_unsafe() -> int:
    """
    Internal: flush correction updates to DB. Caller must hold _correction_lock.

    Returns:
        Number of rows updated
    """
    global _correction_queue

    if not _correction_queue:
        return 0

    from app.models.sqlalchemy_models import ParserAccuracyLog

    ids_to_update = _correction_queue.copy()
    _correction_queue.clear()

    db = None
    try:
        db = get_unscoped_session()
        updated = (
            db.query(ParserAccuracyLog)
            .filter(ParserAccuracyLog.parse_log_id.in_(ids_to_update))
            .update({"correction_received": True}, synchronize_session=False)
        )
        db.commit()
        logger.debug(f"Marked {updated} parser log(s) as correction_received=True")
        return updated

    except Exception as e:
        logger.error(f"Failed to flush parser corrections: {e}")
        if db:
            db.rollback()
        _correction_queue.extend(ids_to_update)
        return 0

    finally:
        if db:
            db.close()


def flush_parse_logs() -> int:
    """Manually flush all queued parse log records. Thread-safe."""
    with _parse_log_lock:
        return _flush_parse_logs_unsafe()


def flush_corrections() -> int:
    """Manually flush all queued correction updates. Thread-safe."""
    with _correction_lock:
        return _flush_corrections_unsafe()


def flush_all() -> Dict[str, int]:
    """Flush both queues. Useful at app shutdown."""
    return {
        "parse_logs_inserted": flush_parse_logs(),
        "corrections_applied": flush_corrections(),
    }


def get_queue_sizes() -> Dict[str, int]:
    """Health check: return current queue depths."""
    with _parse_log_lock:
        logs = len(_parse_log_queue)
    with _correction_lock:
        corrections = len(_correction_queue)
    return {"parse_logs": logs, "corrections": corrections}
