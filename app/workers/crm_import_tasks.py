"""
CRM Import Background Task — processes large Salesforce exports asynchronously.

Runs on the Celery `batch` queue (3-hour time limit). Downloads the ZIP/CSV from S3
to a worker-local /tmp directory, streams rows through the import orchestrator in
5000-row batches, reports progress to Redis for frontend polling, then cleans up
both the local file and the S3 object.

Heartbeat / zombie detection:
  - Lock TTL is 10 minutes, refreshed on every progress callback.
  - Every progress update writes a `last_heartbeat` ISO timestamp.
  - The status-polling endpoint checks `last_heartbeat`; if stale (>10 min)
    it marks the job failed and releases the lock so a new import can start.
"""

import json
import os
import shutil
from datetime import datetime

from loguru import logger

from app.workers.celery_app import celery_app

from app.services.cache_service import get_redis_client

_PROGRESS_PREFIX = "import_progress:"
_PROGRESS_TTL = 7200       # 2 hours — matches route-side TTL
_RESULT_TTL = 7200
_IMPORT_LOCK_PREFIX = "crm_import_lock:"
_LOCK_HEARTBEAT_TTL = 600  # 10 minutes — auto-expires if worker dies


def _update_progress(job_id: str, progress: dict):
    """Update import progress in Redis with a heartbeat timestamp."""
    r = get_redis_client()
    if not r:
        return
    try:
        progress["last_heartbeat"] = datetime.utcnow().isoformat()
        r.setex(f"{_PROGRESS_PREFIX}{job_id}", _PROGRESS_TTL, json.dumps(progress))
    except Exception as e:
        logger.debug(f"Failed to update progress: {e}")


def _refresh_lock(r, lock_key: str, job_id: str):
    """Extend the lock TTL — proves the worker is still alive."""
    if not r:
        return
    try:
        # Only refresh if we still own the lock
        if r.get(lock_key) == job_id.encode():
            r.expire(lock_key, _LOCK_HEARTBEAT_TTL)
    except Exception as e:
        logger.debug(f"Failed to refresh import lock: {e}")


@celery_app.task(
    name="crm_import.run",
    bind=True,
    queue="batch",
    max_retries=0,
    time_limit=180 * 60,     # 3 hours — large Salesforce exports (1M+ rows) need it
    soft_time_limit=170 * 60,
    acks_late=True,
)
def run_crm_import(
    self,
    job_id: str,
    session_id: str,
    org_id: str,
    user_id: int | None,
    s3_key: str,
    is_zip: bool,
    zip_entries: dict,
    configs: list,
    source_crm: str,
    original_filename: str,
    total_rows: int = 0,
):
    """Background task for CRM data import.

    Args:
        job_id: Unique job ID for progress tracking
        session_id: Import session ID (for cleanup)
        org_id: Organization ID
        user_id: User who initiated the import
        s3_key: S3 key of the uploaded ZIP/CSV (bucket = S3_META_ADS_BUCKET)
        is_zip: Whether the file is a ZIP archive
        zip_entries: Mapping of {csv_filename: zip_entry_name}
        configs: List of object import configs with mappings
        source_crm: Detected source CRM (salesforce, hubspot, etc.)
        original_filename: Original uploaded filename
    """
    from app.db.crm_session import get_crm_org_scoped_session
    from app.db.session import SessionLocal
    from app.models.sqlalchemy_models import CRMImportJob
    from app.services.crm_import_service import CRMImportOrchestrator
    from app.services.audit_service import log_audit, ACTION_CREATE
    from app.services.s3_meta_media import get_s3_client, S3_META_ADS_BUCKET

    started_at = datetime.utcnow().isoformat()

    # Acquire per-org lock — prevents concurrent imports from racing on the same org's tables.
    # TTL is intentionally short (10 min). The progress callback refreshes it on every tick,
    # so a healthy worker keeps it alive indefinitely. If the worker dies, the lock
    # auto-expires instead of blocking the org for hours.
    r_lock = get_redis_client()
    lock_key = f"{_IMPORT_LOCK_PREFIX}{org_id}"
    lock_acquired = False
    if r_lock:
        lock_acquired = bool(r_lock.set(lock_key, job_id, nx=True, ex=_LOCK_HEARTBEAT_TTL))
        if not lock_acquired:
            existing = r_lock.get(lock_key)
            existing_job = existing.decode() if existing else "unknown"
            err = (
                f"Another import is already running for this organization "
                f"(job: {existing_job}). Wait for it to finish, then re-run."
            )
            logger.warning(f"Import lock held by {existing_job}: blocking job {job_id} for org {org_id}")
            _update_progress(job_id, {
                "status": "failed",
                "error_message": err,
                "started_at": started_at,
                "results": None,
            })
            try:
                from app.db.crm_session import get_crm_org_scoped_session
                from app.models.sqlalchemy_models import CRMImportJob
                _db = get_crm_org_scoped_session(org_id)
                _db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                    {"status": "failed", "error_message": err[:2000], "completed_at": datetime.utcnow()},
                    synchronize_session=False,
                )
                _db.commit()
                _db.close()
            except Exception as _e:
                logger.warning(f"Failed to mark blocked import job as failed: {_e}")
            return
    else:
        # Redis unavailable — allow import but log the risk
        logger.warning(f"Redis unavailable: import lock skipped for org {org_id}, job {job_id}")
        lock_acquired = False

    _update_progress(job_id, {
        "status": "running",
        "current_object": None,
        "rows_processed": 0,
        "rows_total": total_rows,
        "objects_completed": [],
        "started_at": started_at,
        "error_message": None,
        "results": None,
    })

    # Download file from S3 to worker-local /tmp
    local_dir = f"/tmp/crm_imports/job_{job_id}"
    local_file = os.path.join(local_dir, "upload.zip" if is_zip else "upload.csv")
    try:
        os.makedirs(local_dir, exist_ok=True)
        get_s3_client().download_file(S3_META_ADS_BUCKET, s3_key, local_file)
        logger.info(f"Import file downloaded from S3: {s3_key} → {local_file}")
    except Exception as e:
        logger.error(f"S3 download failed for job {job_id}: {e}")
        _update_progress(job_id, {
            "status": "failed",
            "error_message": "Import file not accessible. Please re-upload.",
            "started_at": started_at,
            "results": None,
        })
        if r_lock and lock_acquired:
            try:
                if r_lock.get(lock_key) == job_id.encode():
                    r_lock.delete(lock_key)
            except Exception:
                pass
        return

    db = None
    app_db = None
    try:
        # Get org-scoped CRM session (RLS activated) — also used for CRMImportJob updates
        db = get_crm_org_scoped_session(org_id)
        app_db = SessionLocal()

        # Mark job as running in DB
        try:
            db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                {"status": "running", "started_at": datetime.utcnow()},
                synchronize_session=False,
            )
            db.commit()
        except Exception as e:
            logger.warning(f"DB job start update failed: {e}")
            try:
                db.rollback()
            except Exception:
                pass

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
            # Keep the lock alive — proves this worker is still making progress
            _refresh_lock(r_lock, lock_key, job_id)
            try:
                db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                    {
                        "current_object": current_object,
                        "rows_processed": rows_processed,
                        "rows_total": rows_total,
                    },
                    synchronize_session=False,
                )
                db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass

        orchestrator = CRMImportOrchestrator(
            db=db,
            org_id=org_id,
            user_id=user_id,
            progress_callback=progress_callback,
            total_rows=total_rows,
        )

        raw_results = orchestrator.execute_from_file(local_file, is_zip, zip_entries, configs)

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

        # Persist final results to DB (survives Redis TTL expiry)
        try:
            db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                {
                    "status": "completed",
                    "objects_completed": raw_results,
                    "results": response,
                    "completed_at": datetime.utcnow(),
                },
                synchronize_session=False,
            )
            db.commit()
        except Exception as e:
            logger.warning(f"DB job completion update failed: {e}")
            try:
                db.rollback()
            except Exception:
                pass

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
        if db:
            try:
                db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                    {
                        "status": "failed",
                        "error_message": str(e)[:2000],
                        "completed_at": datetime.utcnow(),
                    },
                    synchronize_session=False,
                )
                db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
    finally:
        # Release import lock so the next import can run
        if r_lock and lock_acquired:
            try:
                if r_lock.get(lock_key) == job_id.encode():
                    r_lock.delete(lock_key)
                    logger.debug(f"Import lock released for org {org_id}, job {job_id}")
            except Exception as e:
                logger.warning(f"Failed to release import lock: {e}")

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

        # Cleanup local download
        try:
            shutil.rmtree(local_dir, ignore_errors=True)
        except Exception as e:
            logger.warning(f"Local cleanup failed: {e}")

        # Delete S3 file
        try:
            from app.services.s3_meta_media import get_s3_client, S3_META_ADS_BUCKET
            get_s3_client().delete_object(Bucket=S3_META_ADS_BUCKET, Key=s3_key)
            logger.debug(f"S3 import file deleted: {s3_key}")
        except Exception as e:
            logger.warning(f"S3 cleanup failed for {s3_key}: {e}")

        # Delete Redis session metadata
        r = get_redis_client()
        if r:
            try:
                r.delete(f"import_session:{session_id}")
            except Exception:
                pass
