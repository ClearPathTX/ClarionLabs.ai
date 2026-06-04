"""Celery task for CRM → Salesforce write-back.

Enqueued by the SQLAlchemy after_update event listener
(`app/models/sqlalchemy_models_events.py`) whenever a CRMEnhancement row
is modified by a user (not by the SF→CRM sync). The task pulls the row,
re-checks `salesforce_id` + `last_modified_by_sync`, and dispatches to
[`app/services/salesforce_writeback.py`](app/services/salesforce_writeback.py).

Retry policy: 3 retries with exponential backoff on transient SF errors
(429 rate limit, 5xx). Permanent errors (4xx other than 429) fail fast
so they don't queue-spam.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session
from app.models.sqlalchemy_models import CRMEnhancement
from app.services.salesforce_writeback import push_change_sync


@celery_app.task(
    name="app.workers.salesforce_writeback_tasks.push_change_to_salesforce",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
    soft_time_limit=30,
    time_limit=60,
)
def push_change_to_salesforce(
    self,
    crm_enhancement_id: int,
    changed_fields: Dict[str, Any],
    owner_email: Optional[str] = None,
):
    """Push the listed field changes from a CRMEnhancement row to SF.

    Re-reads the row to capture any subsequent edits that occurred
    between the event listener firing and this task executing. If the
    row no longer has `salesforce_id` or the last write was a sync,
    silently skips.

    `changed_fields` is the {col: new_value} snapshot at the time the
    event fired. We don't re-derive from the DB — the event listener's
    snapshot is the source of truth for what to push (and avoids
    races with subsequent edits).
    """
    db = get_unscoped_session()
    try:
        row = db.query(CRMEnhancement).filter(CRMEnhancement.id == crm_enhancement_id).one_or_none()
        if row is None:
            logger.info("SF-WRITEBACK: row {} gone — skipping", crm_enhancement_id)
            return {"skipped": "row_deleted"}
        if not row.salesforce_id:
            return {"skipped": "no_salesforce_id"}
        if row.last_modified_by_sync:
            # The most recent write was the SF→CRM sync — nothing to push.
            return {"skipped": "last_write_was_sync"}

        sf_object_type = row.salesforce_object_type or "Opportunity"
        ok = push_change_sync(
            salesforce_id=row.salesforce_id,
            sf_object_type=sf_object_type,
            changed_fields=changed_fields,
            owner_email=owner_email,
        )
        return {"pushed": ok, "fields": list(changed_fields)}
    finally:
        db.close()
