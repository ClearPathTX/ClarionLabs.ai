"""
Token Usage Tracking - Async Batch Insertion

Provides non-blocking token usage tracking using an in-memory queue
with periodic batch insertion to the database.
"""

import threading
from datetime import datetime, timezone
from typing import List, Dict, Any
from loguru import logger

from app.db.session import SessionLocal, get_unscoped_session, get_org_scoped_session


# In-memory queue for token usage records
# This avoids blocking API responses while recording usage data
_token_usage_queue: List[Dict[str, Any]] = []
_queue_lock = threading.Lock()

# Batch configuration
_BATCH_SIZE = 1  # Insert immediately for now (can increase for high volume)
_BATCH_TIMEOUT = 30  # Or every 30 seconds (if implementing timer)


def queue_token_usage_for_insert(usage_data: Dict[str, Any]) -> None:
    """
    Queue a token usage record for batch insertion.

    This function is called from TokenUsageTracker and adds the record
    to an in-memory queue. Records are inserted in batches to minimize
    database roundtrips and avoid blocking API responses.

    Args:
        usage_data: Dictionary with token usage data (matches LLMTokenUsage model)

    Thread-safe: Uses lock to prevent race conditions

    Example:
        >>> queue_token_usage_for_insert({
        ...     "user_id": 123,
        ...     "input_tokens": 500,
        ...     "output_tokens": 200,
        ...     "model": "claude-sonnet-4-5-20250929",
        ...     ...
        ... })
    """
    global _token_usage_queue

    with _queue_lock:
        _token_usage_queue.append(usage_data)

        # Auto-flush if batch size reached
        if len(_token_usage_queue) >= _BATCH_SIZE:
            _flush_token_usage_queue_unsafe()


def _flush_token_usage_queue_unsafe() -> int:
    """
    Internal: Flush queued records to database.

    IMPORTANT: This should only be called while holding _queue_lock

    Returns:
        Number of records inserted
    """
    global _token_usage_queue

    if not _token_usage_queue:
        return 0

    # Import model here to avoid circular dependency
    from app.models.sqlalchemy_models import LLMTokenUsage

    records_to_insert = _token_usage_queue.copy()
    _token_usage_queue.clear()

    db = None
    try:
        db = get_unscoped_session()

        # Convert to model instances
        records = []
        for data in records_to_insert:
            # Handle datetime conversion if needed
            if isinstance(data.get("created_at"), datetime):
                pass  # Already datetime
            elif data.get("created_at"):
                # Convert string to datetime if needed
                try:
                    data["created_at"] = datetime.fromisoformat(data["created_at"])
                except (ValueError, TypeError):
                    data["created_at"] = datetime.now(timezone.utc)
            else:
                data["created_at"] = datetime.now(timezone.utc)

            # Create model instance
            record = LLMTokenUsage(**data)
            records.append(record)

        # Bulk insert
        if records:
            db.bulk_save_objects(records)
            db.commit()
            logger.info(f"Flushed {len(records)} token usage records to database")
            return len(records)

        return 0

    except Exception as e:
        logger.error(f"Failed to flush token usage queue: {e}")
        if db:
            db.rollback()
        # Re-queue failed records
        _token_usage_queue.extend(records_to_insert)
        return 0

    finally:
        if db:
            db.close()


def flush_token_usage_queue() -> int:
    """
    Manually flush all queued token usage records to database.

    This can be called:
    - At application shutdown to persist remaining records
    - From a periodic background task
    - Manually for testing/debugging

    Returns:
        Number of records inserted

    Thread-safe: Acquires lock before flushing

    Example:
        >>> # At app shutdown
        >>> flush_token_usage_queue()
        15
    """
    with _queue_lock:
        return _flush_token_usage_queue_unsafe()


def get_queue_size() -> int:
    """
    Get the current number of queued records.

    Useful for monitoring and health checks.

    Returns:
        Number of records in queue
    """
    with _queue_lock:
        return len(_token_usage_queue)


def clear_queue() -> int:
    """
    Clear the queue without inserting (for testing).

    Returns:
        Number of records cleared
    """
    global _token_usage_queue

    with _queue_lock:
        size = len(_token_usage_queue)
        _token_usage_queue.clear()
        return size


# Optional: Celery task for periodic flushing
# Uncomment if using Celery for background tasks

# from app.workers.celery_app import celery_app
#
# @celery_app.task(name='app.workers.token_tasks.periodic_flush_token_usage')
# def periodic_flush_token_usage() -> Dict[str, Any]:
#     """
#     Celery task to periodically flush token usage queue.
#
#     Configure in celerybeat schedule to run every 30 seconds.
#
#     Returns:
#         Result dict with inserted count
#     """
#     try:
#         inserted = flush_token_usage_queue()
#         return {"status": "success", "inserted": inserted}
#     except Exception as e:
#         logger.error(f"Periodic flush failed: {e}")
#         return {"status": "error", "error": str(e)}
