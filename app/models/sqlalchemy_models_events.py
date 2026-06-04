"""SQLAlchemy event listeners for the Salesforce bidirectional sync.

What this does
--------------
1. `before_update` on CRMEnhancement: flip `last_modified_by_sync = False`
   whenever the row is updated outside the sync context. Drives the
   "local edits stick" conflict policy (see salesforce_to_crm_sync_tasks).
2. `after_update` on CRMEnhancement: if any of the writeback-eligible
   fields changed AND the row is linked to a SF object AND we're not
   in the sync context, enqueue `push_change_to_salesforce`.

The module is imported from app/main.py so the listeners attach exactly
once at startup. Tests that import sqlalchemy_models directly without
going through main.py won't have writeback fire (which is the
intended behavior for unit tests).
"""
from __future__ import annotations

from typing import Any, Dict, Set

from loguru import logger
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import CRMEnhancement


# Whitelist of fields that, when changed, trigger a writeback. Must be a
# subset of CRMEnhancement's mapped attributes — extra entries trip a
# KeyError on state.attrs[attr] below. `next_step` lives on CRMOpportunity
# (the Salesforce-parity model), not CRMEnhancement, so it stays out of
# this list even though salesforce_writeback._FIELD_MAP knows how to push
# it for the opportunity model.
_WRITEBACK_FIELDS: Set[str] = {
    "status",
    "comments",
    "lead_owner_user_id",
    "vob_approved",
    "vob_priority",
    "pa_approval_status",
}


def _is_in_sync_context() -> bool:
    """Lazy-import to avoid the worker module importing during model load
    (would create a cycle: models → events → worker → celery → models).
    """
    try:
        from app.workers.salesforce_to_crm_sync_tasks import is_in_sync_context
        return is_in_sync_context()
    except Exception:
        return False


@event.listens_for(CRMEnhancement, "before_update")
def _flip_sync_flag_on_user_edit(mapper, connection, target: CRMEnhancement):
    """If a user (not the sync) is updating the row, mark it so the next
    sync respects the local edit ('fill blanks only')."""
    if _is_in_sync_context():
        return
    # Any user-driven update means the row is no longer "owned" by sync.
    target.last_modified_by_sync = False


@event.listens_for(CRMEnhancement, "after_update")
def _enqueue_writeback(mapper, connection, target: CRMEnhancement):
    """Queue a Celery task to push the change back to Salesforce.

    Skips if:
      - We're inside the SF→CRM sync (would create a loop).
      - The row has no salesforce_id (nothing to push to).
      - None of the writeback-eligible fields changed.
    """
    if _is_in_sync_context():
        return
    if not getattr(target, "salesforce_id", None):
        return

    # Detect changed fields by walking the InstanceState history.
    from sqlalchemy import inspect
    state = inspect(target)
    changed_fields: Dict[str, Any] = {}
    for attr in _WRITEBACK_FIELDS:
        # Defensive: a stale entry in _WRITEBACK_FIELDS that names a non-mapped
        # attribute used to crash with KeyError on this line, which propagated
        # out of db.commit() in any handler updating the lead — including the
        # VOB-status PATCH — surfacing in the browser as "Failed to fetch"
        # because the unhandled error escaped the CORS middleware.
        if attr not in state.attrs:
            continue
        hist = state.attrs[attr].history
        if hist.has_changes():
            new_value = hist.added[0] if hist.added else None
            changed_fields[attr] = new_value

    if not changed_fields:
        return

    # Defer the Celery enqueue to after the transaction commits so the
    # task reads the same row state that just got written. SQLAlchemy's
    # after_commit on the session is the right hook; we attach it here
    # with the current session.
    session = Session.object_session(target)

    def _on_commit(_session):
        try:
            from app.workers.salesforce_writeback_tasks import push_change_to_salesforce
            push_change_to_salesforce.delay(
                crm_enhancement_id=target.id,
                changed_fields=changed_fields,
                owner_email=None,  # resolved by the task if needed
            )
        except Exception as e:
            # Never let a queueing failure break the user's edit.
            logger.warning("SF-WRITEBACK: enqueue failed for crm_enhancement={}: {}", target.id, e)

    if session is not None:
        event.listen(session, "after_commit", _on_commit, once=True)


def attach_listeners() -> None:
    """Idempotent — calling this just imports the module, which is enough
    to register the @event.listens_for decorators. Provides a clear
    entrypoint for app/main.py to invoke at startup.
    """
    logger.info("SF-WRITEBACK: SQLAlchemy event listeners attached for CRMEnhancement")
