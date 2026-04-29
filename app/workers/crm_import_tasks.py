"""
CRM Import Background Task — processes large Salesforce exports asynchronously.

Runs on the Celery `batch` queue (30-min time limit). Reads ZIP/CSV from /tmp,
streams rows through the import orchestrator in 5000-row batches, and reports
progress to Redis for frontend polling.
"""

import json
import os
from datetime import datetime

from loguru import logger

from app.workers.celery_app import celery_app

from app.services.cache_service import get_redis_client

_PROGRESS_PREFIX = "import_progress:"
_PROGRESS_TTL = 3600
_RESULT_TTL = 7200


def _update_progress(job_id: str, progress: dict):
    """Update import progress in Redis."""
    r = get_redis_client()
    if not r:
        return
    try:
        r.setex(f"{_PROGRESS_PREFIX}{job_id}", _PROGRESS_TTL, json.dumps(progress))
    except Exception as e:
        logger.debug(f"Failed to update progress: {e}")


@celery_app.task(
    name="crm_import.run",
    bind=True,
    queue="batch",
    max_retries=0,
    time_limit=30 * 60,
    soft_time_limit=25 * 60,
    acks_late=True,
)
def run_crm_import(
    self,
    job_id: str,
    session_id: str,
    org_id: str,
    user_id: int | None,
    file_path: str,
    is_zip: bool,
    zip_entries: dict,
    configs: list,
    source_crm: str,
    original_filename: str,
):
    """Background task for CRM data import.

    Args:
        job_id: Unique job ID for progress tracking
        session_id: Import session ID (for cleanup)
        org_id: Organization ID
        user_id: User who initiated the import
        file_path: Path to the uploaded ZIP/CSV on disk
        is_zip: Whether the file is a ZIP archive
        zip_entries: Mapping of {csv_filename: zip_entry_name}
        configs: List of object import configs with mappings
        source_crm: Detected source CRM (salesforce, hubspot, etc.)
        original_filename: Original uploaded filename
    """
    from app.db.crm_session import get_crm_org_scoped_session
    from app.db.session import SessionLocal
    from app.services.crm_import_service import CRMImportOrchestrator
    from app.services.audit_service import log_audit, ACTION_CREATE

    started_at = datetime.utcnow().isoformat()

    _update_progress(job_id, {
        "status": "running",
        "current_object": None,
        "rows_processed": 0,
        "rows_total": 0,
        "objects_completed": [],
        "started_at": started_at,
        "error_message": None,
        "results": None,
    })

    # Verify file exists
    if not os.path.exists(file_path):
        _update_progress(job_id, {
            "status": "failed",
            "error_message": "Import file not found on disk. Session may have expired.",
            "started_at": started_at,
            "results": None,
        })
        return

    db = None
    app_db = None
    try:
        # Get org-scoped CRM session (RLS activated)
        db = get_crm_org_scoped_session(org_id)
        app_db = SessionLocal()

        def progress_callback(current_object, rows_processed, rows_total, objects_completed):
            _update_progress(job_id, {
                "status": "running",
                "current_object": current_object,
                "rows_processed": rows_processed,
                "rows_total": rows_total,
                "objects_completed": objects_completed,
                "started_at": started_at,
                "error_message": None,
                "results": None,
            })

        orchestrator = CRMImportOrchestrator(
            db=db,
            org_id=org_id,
            user_id=user_id,
            progress_callback=progress_callback,
        )

        raw_results = orchestrator.execute_from_file(file_path, is_zip, zip_entries, configs)

        # Build final response
        total_created = sum(r.get("created", 0) for r in raw_results)
        total_errors = sum(len(r.get("errors", [])) for r in raw_results)

        response = {
            "results": raw_results,
            "total_created": total_created,
            "total_errors": total_errors,
        }

        _update_progress(job_id, {
            "status": "completed",
            "current_object": None,
            "rows_processed": 0,
            "rows_total": 0,
            "objects_completed": raw_results,
            "started_at": started_at,
            "error_message": None,
            "results": response,
        })

        # Extend TTL for completed results
        r = get_redis_client()
        if r:
            r.expire(f"{_PROGRESS_PREFIX}{job_id}", _RESULT_TTL)

        # Audit log
        try:
            log_audit(
                db, org_id, user_id,
                ACTION_CREATE, "CRM_import_wizard",
                changes={
                    "source_crm": source_crm,
                    "original_filename": original_filename,
                    "objects": [
                        {"type": r.get("object_type"), "created": r.get("created", 0), "errors": len(r.get("errors", []))}
                        for r in raw_results
                    ],
                    "total_created": total_created,
                },
            )
        except Exception as e:
            logger.warning(f"Audit log failed for import: {e}")

        logger.info(
            f"Import job complete: job_id={job_id}, created={total_created}, "
            f"errors={total_errors}, org={org_id}"
        )

    except Exception as e:
        logger.error(f"Import job failed: job_id={job_id}, error={e}")
        _update_progress(job_id, {
            "status": "failed",
            "error_message": str(e),
            "started_at": started_at,
            "results": None,
        })
    finally:
        if db:
            try:
                db.close()
            except Exception:
                pass
        if app_db:
            try:
                app_db.close()
            except Exception:
                pass

        # Cleanup temp files and session
        try:
            import shutil
            session_dir = os.path.dirname(file_path)
            if os.path.exists(session_dir) and "crm_imports" in session_dir:
                shutil.rmtree(session_dir)
        except Exception as e:
            logger.warning(f"Cleanup failed: {e}")

        # Delete Redis session metadata
        r = get_redis_client()
        if r:
            try:
                r.delete(f"import_session:{session_id}")
            except Exception:
                pass
