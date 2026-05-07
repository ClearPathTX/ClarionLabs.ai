"""
CRM Import Wizard — Multi-object import from external CRM exports (Salesforce, etc.).

Three-phase flow:
  Phase 1: POST /import-wizard/analyze — upload ZIP/CSV, detect objects, suggest mappings
  Phase 2: POST /import-wizard/execute — dispatch background task with confirmed mappings
  Phase 3: GET  /import-wizard/status/{job_id} — poll for progress + results

Designed for Salesforce Weekly Exports up to 500MB with 400K+ rows per CSV.
Files are streamed to /tmp for within-request analysis, then uploaded to S3 and
deleted locally. Celery workers download from S3 — safe across ECS Fargate tasks.
"""

import csv
import io
import json
import os
import shutil
import uuid
import zipfile
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Path, Query, Request, UploadFile
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.crm_models import CRMCustomFieldDefinition
from app.models.sqlalchemy_models import User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE
from app.services.cache_service import get_redis_client
from app.services.s3_meta_media import get_s3_client, S3_META_ADS_BUCKET
from app.services.crm_import_mapper import (
    detect_object_type,
    detect_source_crm,
    generate_field_mappings,
    get_available_targets,
)

from .helpers import get_org_id_for_user, get_user_or_api_key

from app.models.sqlalchemy_models import CRMImportJob, Organization, OrganizationMember


router = APIRouter(tags=["CRM - Import Wizard"])

# Local temp dir used ONLY within-request for analysis before S3 upload
IMPORT_TEMP_DIR = "/tmp/crm_imports"
# S3 prefix for import files (bucket = S3_META_ADS_BUCKET)
_S3_IMPORT_PREFIX = "crm-imports"

# Redis key prefixes and TTLs
_SESSION_PREFIX = "import_session:"
_PROGRESS_PREFIX = "import_progress:"
_ANALYZE_PREFIX = "import_analyze:"   # async analyze job status
_SESSION_TTL = 3600        # 1 hour for session metadata
_PROGRESS_TTL = 7200       # 2 hours for progress data
_RESULT_TTL = 7200         # 2 hours for completed results
_ANALYZE_TTL = 3600        # 1 hour for analyze results
_ZOMBIE_HEARTBEAT_MAX = 600  # 10 min — if no heartbeat for this long, job is dead

# Chunk size for streaming file writes (10MB)
_UPLOAD_CHUNK_SIZE = 10 * 1024 * 1024


def _ensure_org_for_user(user, app_db) -> str:
    """Auto-create an organization + membership for a user who doesn't have one."""
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")

    email = getattr(user, "email", "") or ""
    domain = email.split("@")[1] if "@" in email else "my-organization"
    org_name = domain.split(".")[0].replace("-", " ").title()
    slug = domain.split(".")[0].lower().replace(" ", "-")

    org = Organization(
        name=org_name,
        slug=f"{slug}-{uuid.uuid4().hex[:6]}",
        industry="addiction_treatment",
        status="active",
        subscription_tier="internal",
    )
    app_db.add(org)
    app_db.flush()

    member = OrganizationMember(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        user_id=user.id,
        role="owner",
        status="active",
    )
    app_db.add(member)
    app_db.commit()

    logger.info(f"Auto-created org '{org_name}' (id={org.id}) for user {user.id} ({email})")
    return org.id


# =============================================================================
# SCHEMAS
# =============================================================================

class FieldMappingResponse(BaseModel):
    source_column: str
    sample_values: List[str] = []
    suggested_target: Optional[str] = None
    confidence: float = 0.0
    action: str = "custom"  # "map" | "custom" | "skip"
    inferred_type: str = "text"
    inferred_options: Optional[List[str]] = None


class TargetFieldInfo(BaseModel):
    field_name: str
    field_label: str
    field_type: str
    is_custom: bool = False


class DetectedObjectResponse(BaseModel):
    filename: str
    object_type: str
    row_count: int
    columns: List[str]
    mappings: List[FieldMappingResponse]
    available_targets: List[TargetFieldInfo]


class ImportAnalysisResponse(BaseModel):
    session_id: str
    source_crm: str
    detected_objects: List[DetectedObjectResponse]
    warnings: List[str] = []


class ConfirmedFieldMapping(BaseModel):
    source_column: str
    action: str = Field(..., pattern="^(map|custom|skip)$")
    target_field: Optional[str] = None
    custom_field_label: Optional[str] = None
    custom_field_type: Optional[str] = None


class ObjectImportConfig(BaseModel):
    object_type: str = Field(
        ...,
        pattern="^(lead|contact|account|opportunity|vob|pre_screen|pitch_note|task|opportunity_history|substance|medication|treatment_stay|hospitalization)$",
    )
    filename: str
    mode: str = Field(default="upsert", pattern="^(insert|upsert)$")
    mappings: List[ConfirmedFieldMapping]


class ImportExecuteRequest(BaseModel):
    session_id: str
    objects: List[ObjectImportConfig]


class ObjectImportResult(BaseModel):
    object_type: str
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: List[str] = []
    custom_fields_created: List[str] = []


class ImportExecuteResponse(BaseModel):
    """Legacy synchronous response (kept for backwards compat)."""
    results: List[ObjectImportResult]
    total_created: int = 0
    total_errors: int = 0


class AnalyzeStartResponse(BaseModel):
    """Returned immediately by POST /import-wizard/analyze while analysis runs in background."""
    session_id: str
    status: str = "analyzing"


class ImportJobStartResponse(BaseModel):
    """Returned by the async execute endpoint."""
    job_id: str
    status: str = "queued"


class ImportJobProgress(BaseModel):
    """Returned by the status polling endpoint."""
    model_config = {"extra": "ignore"}

    status: str  # queued | running | completed | failed
    current_object: Optional[str] = None
    rows_processed: int = 0
    rows_total: int = 0
    objects_completed: List[dict] = []
    started_at: Optional[str] = None
    error_message: Optional[str] = None
    results: Optional[ImportExecuteResponse] = None


# =============================================================================
# HELPERS — File-based temp storage
# =============================================================================

def _get_session_dir(session_id: str) -> str:
    """Get the temp directory path for an import session."""
    return os.path.join(IMPORT_TEMP_DIR, session_id)


def _save_upload_to_disk(file: UploadFile, session_id: str) -> str:
    """Stream uploaded file to disk in chunks. Returns the file path."""
    session_dir = _get_session_dir(session_id)
    os.makedirs(session_dir, exist_ok=True)
    file_path = os.path.join(session_dir, "upload.zip")

    with open(file_path, "wb") as f:
        while True:
            chunk = file.file.read(_UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            f.write(chunk)

    return file_path


def _cleanup_session_files(session_id: str):
    """Remove temp files for a session."""
    session_dir = _get_session_dir(session_id)
    try:
        if os.path.exists(session_dir):
            shutil.rmtree(session_dir)
    except Exception as e:
        logger.warning(f"Failed to cleanup import session files: {e}")


def _parse_csv_sample(csv_path_or_bytes, max_rows: int = 100):
    """Parse first N rows from a CSV file path or bytes. Returns list of dicts."""
    if isinstance(csv_path_or_bytes, bytes):
        data = csv_path_or_bytes
    elif hasattr(csv_path_or_bytes, 'read'):
        data = csv_path_or_bytes.read()
    else:
        with open(csv_path_or_bytes, 'rb') as f:
            data = f.read()

    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = data.decode(encoding)
            reader = csv.DictReader(io.StringIO(text))
            rows = []
            for i, row in enumerate(reader):
                if i >= max_rows:
                    break
                rows.append(row)
            return rows
        except (UnicodeDecodeError, csv.Error):
            continue
    return []


def _count_rows_streaming(file_path: str, csv_name: Optional[str] = None) -> int:
    """Count CSV rows by streaming 1MB chunks. Never loads full file into RAM.

    If file_path is a ZIP and csv_name is provided, counts rows in that CSV within the ZIP.
    If file_path is a plain CSV, counts its rows directly.
    """
    count = 0
    chunk_size = 1024 * 1024  # 1MB

    if csv_name and zipfile.is_zipfile(file_path):
        with zipfile.ZipFile(file_path) as zf:
            with zf.open(csv_name) as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    count += chunk.count(b"\n")
    else:
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                count += chunk.count(b"\n")

    # Subtract 1 for header, handle trailing newline
    return max(count - 1, 0)


def _upload_to_s3(local_path: str, session_id: str) -> str:
    """Upload a local file to S3 after analysis. Returns the S3 key."""
    filename = os.path.basename(local_path)
    s3_key = f"{_S3_IMPORT_PREFIX}/{session_id}/{filename}"
    s3 = get_s3_client()
    s3.upload_file(local_path, S3_META_ADS_BUCKET, s3_key)
    logger.info(f"Import file uploaded to S3: s3://{S3_META_ADS_BUCKET}/{s3_key}")
    return s3_key


def _delete_from_s3(s3_key: str):
    """Delete an import file from S3."""
    try:
        s3 = get_s3_client()
        s3.delete_object(Bucket=S3_META_ADS_BUCKET, Key=s3_key)
        logger.debug(f"Import file deleted from S3: {s3_key}")
    except Exception as e:
        logger.warning(f"Failed to delete S3 import file {s3_key}: {e}")


def _download_from_s3(s3_key: str, local_path: str):
    """Download an S3 import file to a local path for processing."""
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    s3 = get_s3_client()
    s3.download_file(S3_META_ADS_BUCKET, s3_key, local_path)
    logger.info(f"Import file downloaded from S3: {s3_key} → {local_path}")


def _store_session_metadata(session_id: str, data: dict) -> bool:
    """Store lightweight session metadata in Redis (~10KB, not file bytes)."""
    r = get_redis_client()
    if not r:
        return False
    try:
        r.setex(f"{_SESSION_PREFIX}{session_id}", _SESSION_TTL, json.dumps(data))
        return True
    except Exception as e:
        logger.warning(f"Redis store failed for import session: {e}")
        return False


def _load_session_metadata(session_id: str) -> Optional[dict]:
    """Load session metadata from Redis."""
    r = get_redis_client()
    if not r:
        return None
    try:
        raw = r.get(f"{_SESSION_PREFIX}{session_id}")
        if raw:
            return json.loads(raw)
        return None
    except Exception as e:
        logger.warning(f"Redis load failed for import session: {e}")
        return None


def _delete_session(session_id: str, s3_key: Optional[str] = None):
    """Delete session metadata from Redis. If s3_key provided, also delete from S3."""
    r = get_redis_client()
    if r:
        try:
            r.delete(f"{_SESSION_PREFIX}{session_id}")
        except Exception:
            pass
    if s3_key:
        _delete_from_s3(s3_key)


def _update_progress(job_id: str, progress: dict):
    """Update import progress in Redis for polling."""
    r = get_redis_client()
    if not r:
        return
    try:
        r.setex(f"{_PROGRESS_PREFIX}{job_id}", _PROGRESS_TTL, json.dumps(progress))
    except Exception as e:
        logger.debug(f"Failed to update import progress: {e}")


def _get_progress(job_id: str) -> Optional[dict]:
    """Get import progress from Redis."""
    r = get_redis_client()
    if not r:
        return None
    try:
        raw = r.get(f"{_PROGRESS_PREFIX}{job_id}")
        if raw:
            return json.loads(raw)
        return None
    except Exception:
        return None


def _store_progress(job_id: str, progress: dict):
    """Write progress back to Redis (used by zombie detection to persist 'failed' state)."""
    r = get_redis_client()
    if not r:
        return
    try:
        r.setex(f"{_PROGRESS_PREFIX}{job_id}", _RESULT_TTL, json.dumps(progress))
    except Exception as e:
        logger.debug(f"Failed to store progress: {e}")


def _store_analyze_status(session_id: str, data: dict):
    """Store async analyze job status in Redis."""
    r = get_redis_client()
    if not r:
        return
    try:
        r.setex(f"{_ANALYZE_PREFIX}{session_id}", _ANALYZE_TTL, json.dumps(data))
    except Exception as e:
        logger.warning(f"Failed to store analyze status: {e}")


def _get_analyze_status(session_id: str) -> Optional[dict]:
    """Retrieve async analyze job status from Redis."""
    r = get_redis_client()
    if not r:
        return None
    try:
        raw = r.get(f"{_ANALYZE_PREFIX}{session_id}")
        return json.loads(raw) if raw else None
    except Exception:
        return None


# In-memory fallback for dev when Redis is unavailable
_in_memory_sessions: Dict[str, dict] = {}


# =============================================================================
# ANALYZE BACKGROUND WORKER
# =============================================================================

def _run_analyze_background(
    session_id: str,
    file_path: str,
    filename: str,
    org_id: str,
    user_id: Optional[str],
):
    """Heavy analysis work — runs in a thread pool after the HTTP response is sent.

    Reads the ZIP/CSV, counts rows, generates mappings, uploads to S3, and
    stores the completed ImportAnalysisResponse (as JSON) under the analyze
    status Redis key so the polling endpoint can return it.
    """
    from app.db.session import SessionLocal
    from app.services.crm_import_mapper import FILENAME_TO_OBJECT, SKIPPABLE_OBJECTS

    try:
        is_zip = filename.lower().endswith(".zip")

        # Detect by magic bytes if extension is ambiguous
        if not is_zip:
            with open(file_path, "rb") as f:
                is_zip = f.read(4) == b"PK\x03\x04"

        csv_files_info: Dict[str, dict] = {}
        skipped_objects: List[str] = []
        source_crm_columns: List[str] = []

        if is_zip:
            with zipfile.ZipFile(file_path) as zf:
                all_entries = zf.namelist()
                all_csv_names = [
                    os.path.basename(n) for n in all_entries
                    if n.lower().endswith(".csv") and not n.endswith("/") and os.path.basename(n)
                ]
                logger.info(f"[analyze bg] ZIP has {len(all_entries)} entries, {len(all_csv_names)} CSVs")

                for name in zf.namelist():
                    if name.lower().endswith(".csv") and not name.endswith("/"):
                        try:
                            sample = zf.read(name)[:4096].decode("utf-8-sig", errors="replace")
                            first_line = sample.split("\n")[0] if sample else ""
                            source_crm_columns.extend(h.strip().strip('"') for h in first_line.split(","))
                            break
                        except Exception:
                            continue

                for name in zf.namelist():
                    if name.endswith("/") or not name.lower().endswith(".csv"):
                        continue
                    basename = os.path.basename(name)
                    if not basename:
                        continue
                    stem = os.path.splitext(basename)[0].lower().strip()
                    if stem in FILENAME_TO_OBJECT:
                        csv_head = zf.read(name)[:200 * 1024]
                        sample_rows = _parse_csv_sample(csv_head, max_rows=100)
                        if sample_rows:
                            row_count = _count_rows_streaming(file_path, name)
                            csv_files_info[basename] = {
                                "sample_rows": sample_rows,
                                "row_count": row_count,
                                "columns": list(sample_rows[0].keys()),
                                "zip_entry_name": name,
                            }
                    elif stem in SKIPPABLE_OBJECTS:
                        skipped_objects.append(basename)

            if not csv_files_info:
                _store_analyze_status(session_id, {
                    "status": "failed",
                    "error": (
                        f"No importable objects found in ZIP ({len(all_csv_names)} CSVs total). "
                        f"Expected Lead.csv, Contact.csv, Account.csv, or Opportunity.csv."
                    ),
                })
                _cleanup_session_files(session_id)
                return

        elif filename.lower().endswith(".csv"):
            sample_rows = _parse_csv_sample(file_path, max_rows=100)
            if sample_rows:
                row_count = _count_rows_streaming(file_path)
                csv_files_info[filename] = {
                    "sample_rows": sample_rows,
                    "row_count": row_count,
                    "columns": list(sample_rows[0].keys()),
                    "zip_entry_name": None,
                }
        else:
            _store_analyze_status(session_id, {
                "status": "failed",
                "error": "Unsupported file format. Upload a ZIP or CSV file.",
            })
            _cleanup_session_files(session_id)
            return

        all_columns = list(source_crm_columns) or (
            list(next(iter(csv_files_info.values()))["columns"]) if csv_files_info else []
        )
        source_crm = detect_source_crm(filename, all_columns)

        warnings = []
        if skipped_objects:
            warnings.append(
                f"{len(skipped_objects)} object type(s) skipped (e.g. {', '.join(skipped_objects[:3])})"
            )

        zip_entries = {}
        detected_objects = []

        db = SessionLocal()
        try:
            for fname, info in csv_files_info.items():
                obj_type, warning = detect_object_type(fname)
                if warning:
                    warnings.append(warning)
                if not obj_type:
                    continue

                zip_entries[fname] = info.get("zip_entry_name")
                mappings = generate_field_mappings(obj_type, info["columns"], info["sample_rows"], source_crm)

                try:
                    custom_defs = (
                        db.query(CRMCustomFieldDefinition)
                        .filter(
                            CRMCustomFieldDefinition.organization_id == org_id,
                            CRMCustomFieldDefinition.object_type == obj_type,
                            CRMCustomFieldDefinition.is_active == True,
                        )
                        .all()
                    )
                    custom_def_dicts = [
                        {"field_name": d.field_name, "field_label": d.field_label, "field_type": d.field_type}
                        for d in custom_defs
                    ]
                except Exception:
                    custom_def_dicts = []

                targets = get_available_targets(obj_type, custom_def_dicts)
                detected_objects.append({
                    "filename": fname,
                    "object_type": obj_type,
                    "row_count": info["row_count"],
                    "columns": info["columns"],
                    "mappings": mappings,
                    "available_targets": targets,
                })
        finally:
            db.close()

        if not detected_objects:
            _store_analyze_status(session_id, {"status": "failed", "error": "No importable objects found."})
            _cleanup_session_files(session_id)
            return

        # Upload to S3 so Celery workers can access the file
        s3_key = None
        try:
            s3_key = _upload_to_s3(file_path, session_id)
        except Exception as e:
            logger.error(f"[analyze bg] S3 upload failed for session {session_id}: {e}")
            _store_analyze_status(session_id, {"status": "failed", "error": "Failed to store import file. Please try again."})
            _cleanup_session_files(session_id)
            return
        finally:
            _cleanup_session_files(session_id)

        # Persist session metadata for the execute phase
        session_data = {
            "org_id": org_id,
            "user_id": user_id,
            "s3_key": s3_key,
            "is_zip": is_zip,
            "original_filename": filename,
            "source_crm": source_crm,
            "zip_entries": zip_entries,
            "row_counts": {fname: info["row_count"] for fname, info in csv_files_info.items()},
            "created_at": datetime.utcnow().isoformat(),
        }
        stored = _store_session_metadata(session_id, session_data)
        if not stored:
            _in_memory_sessions[session_id] = session_data

        logger.info(
            f"[analyze bg] session={session_id}, source={source_crm}, "
            f"objects={[o['object_type'] for o in detected_objects]}, "
            f"total_rows={sum(info['row_count'] for info in csv_files_info.values()):,}"
        )

        # Store completed result for polling
        _store_analyze_status(session_id, {
            "status": "done",
            "result": {
                "session_id": session_id,
                "source_crm": source_crm,
                "detected_objects": detected_objects,
                "warnings": warnings,
            },
        })

    except Exception as e:
        logger.exception(f"[analyze bg] Unexpected error for session {session_id}: {e}")
        _cleanup_session_files(session_id)
        _store_analyze_status(session_id, {"status": "failed", "error": str(e)})


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/import-wizard/analyze", response_model=AnalyzeStartResponse)
async def analyze_import(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Upload a ZIP or CSV file and start async analysis.

    Returns immediately with session_id + status="analyzing".
    Poll GET /import-wizard/analyze-status/{session_id} for results.
    Supports Salesforce Weekly Exports up to 500MB.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        org_id = _ensure_org_for_user(user, app_db)

    session_id = str(uuid.uuid4())
    filename = file.filename or "upload"

    # Save file to disk within this request — file object is only valid here
    file_path = _save_upload_to_disk(file, session_id)
    file_size = os.path.getsize(file_path)
    logger.info(f"Import upload saved: {file_path} ({file_size / 1024 / 1024:.1f} MB), session={session_id}")

    # Mark as "analyzing" immediately so the status endpoint returns something
    _store_analyze_status(session_id, {"status": "analyzing"})

    # Schedule the heavy work (row counting, S3 upload, mapping generation) AFTER
    # the response is sent. FastAPI runs plain `def` background tasks in a thread pool,
    # so this won't block the event loop or the ALB health checks.
    background_tasks.add_task(
        _run_analyze_background,
        session_id=session_id,
        file_path=file_path,
        filename=filename,
        org_id=org_id,
        user_id=user.id if user else None,
    )

    return AnalyzeStartResponse(session_id=session_id, status="analyzing")


@router.get("/import-wizard/analyze-status/{session_id}")
async def analyze_status(
    session_id: str = Path(...),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Poll for async analyze job status.

    Returns:
      {"status": "analyzing"}                            — still running
      {"status": "done", "result": ImportAnalysisResponse}  — finished
      {"status": "failed", "error": "..."}              — failed
    """
    data = _get_analyze_status(session_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Analyze session not found or expired.")
    return data


@router.post("/import-wizard/execute", response_model=ImportJobStartResponse)
async def execute_import(
    request: Request,
    data: ImportExecuteRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Dispatch background import task with confirmed field mappings.

    Returns a job_id immediately. Poll GET /import-wizard/status/{job_id} for progress.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        org_id = _ensure_org_for_user(user, app_db)

    # Load session
    session = _load_session_metadata(data.session_id) or _in_memory_sessions.pop(data.session_id, None)
    if not session:
        raise HTTPException(status_code=404, detail="Import session expired or not found. Please re-upload the file.")

    # Verify org matches
    if session.get("org_id") != org_id:
        raise HTTPException(status_code=403, detail="Session belongs to a different organization")

    # Verify S3 file exists (session stores s3_key, not a local file path)
    s3_key = session.get("s3_key")
    if not s3_key:
        raise HTTPException(status_code=410, detail="Import file expired. Please re-upload.")

    # Build config for the background task
    job_id = str(uuid.uuid4())
    configs = [obj.model_dump() for obj in data.objects]

    # Calculate total rows for progress tracking
    row_counts = session.get("row_counts", {})
    total_rows = sum(
        row_counts.get(obj.filename, 0)
        for obj in data.objects
    )

    # Initialize progress
    _update_progress(job_id, {
        "status": "queued",
        "current_object": None,
        "rows_processed": 0,
        "rows_total": total_rows,
        "objects_completed": [],
        "started_at": datetime.utcnow().isoformat(),
        "error_message": None,
        "results": None,
    })

    # Persist job in DB so status survives Redis TTL expiry
    try:
        import_job = CRMImportJob(
            id=job_id,
            organization_id=org_id,
            created_by_user_id=user.id if user else None,
            status="queued",
            rows_total=total_rows,
            source_crm=session.get("source_crm", "unknown"),
            original_filename=session.get("original_filename", "upload"),
            created_at=datetime.utcnow(),
        )
        app_db.add(import_job)
        app_db.commit()
    except Exception as e:
        logger.warning(f"Failed to persist import job to DB: {e}")
        try:
            app_db.rollback()
        except Exception:
            pass

    # In production, dispatch to Celery. In dev, run in a background thread.
    is_production = os.environ.get("ENVIRONMENT") == "production"

    if is_production:
        celery_dispatched = False
        try:
            from app.workers.crm_import_tasks import run_crm_import
            run_crm_import.delay(
                job_id=job_id,
                session_id=data.session_id,
                org_id=org_id,
                user_id=user.id if user else None,
                s3_key=s3_key,
                is_zip=session.get("is_zip", False),
                zip_entries=session.get("zip_entries", {}),
                configs=configs,
                source_crm=session.get("source_crm", "unknown"),
                original_filename=session.get("original_filename", "upload"),
                total_rows=total_rows,
            )
            celery_dispatched = True
        except Exception as e:
            logger.error(f"Celery dispatch failed — falling back to thread: {e}")

        if not celery_dispatched:
            # Celery unavailable: run in background thread so the import still proceeds
            import threading
            thread = threading.Thread(
                target=_run_import_sync,
                args=(
                    job_id, data.session_id, org_id,
                    user.id if user else None,
                    s3_key, session.get("is_zip", False),
                    session.get("zip_entries", {}), configs,
                    session.get("source_crm", "unknown"),
                    session.get("original_filename", "upload"),
                    total_rows,
                ),
                daemon=True,
            )
            thread.start()
            logger.warning(f"Import job {job_id} running in fallback thread (Celery unavailable)")
    else:
        # Dev mode: run in background thread (Celery worker may not have the task)
        logger.info(f"Running import in background thread (dev mode): job_id={job_id}")
        import threading
        thread = threading.Thread(
            target=_run_import_sync,
            args=(
                job_id, data.session_id, org_id,
                user.id if user else None,
                s3_key, session.get("is_zip", False),
                session.get("zip_entries", {}), configs,
                session.get("source_crm", "unknown"),
                session.get("original_filename", "upload"),
                total_rows,
            ),
            daemon=True,
        )
        thread.start()

    logger.info(f"Import job dispatched: job_id={job_id}, session={data.session_id}, objects={[c['object_type'] for c in configs]}")

    return ImportJobStartResponse(job_id=job_id, status="queued")


def _run_import_sync(
    job_id, session_id, org_id, user_id, s3_key, is_zip,
    zip_entries, configs, source_crm, original_filename,
    total_rows=0,
    _db=None, _app_db=None, _request=None, _user=None,
):
    """Synchronous import fallback for dev when Celery is not running.

    Runs in a background thread with its own DB sessions (thread-safe).
    Downloads file from S3 to local /tmp, processes it, then cleans up.
    """
    from app.db.crm_session import CRMSessionLocal
    from app.db.session import SessionLocal
    from app.services.crm_import_service import CRMImportOrchestrator

    started_at = datetime.utcnow().isoformat()
    logger.info(f"Import thread started: job_id={job_id}, org_id={org_id}, session_id={session_id}")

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

    # Download from S3 to local /tmp for processing
    local_dir = os.path.join(IMPORT_TEMP_DIR, f"job_{job_id}")
    local_file = os.path.join(local_dir, "upload.zip" if is_zip else "upload.csv")
    try:
        _download_from_s3(s3_key, local_file)
    except Exception as e:
        logger.error(f"S3 download failed for job {job_id}: {e}")
        _update_progress(job_id, {
            "status": "failed",
            "error_message": "Import file not accessible. Please re-upload.",
            "started_at": started_at,
            "results": None,
        })
        _delete_session(session_id, s3_key)
        return

    # Create own sessions for thread safety
    db = CRMSessionLocal()
    app_db = SessionLocal()

    try:
        # Activate RLS and extend timeouts for large imports
        sa_text = __import__('sqlalchemy').text
        db.execute(sa_text("SET ROLE app_user"))
        db.execute(sa_text(f"SET app.current_org_id = '{org_id}'"))
        db.execute(sa_text("SET statement_timeout = '600000'"))
        db.execute(sa_text("SET idle_in_transaction_session_timeout = '600000'"))

        # Mark job running in DB
        try:
            db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                {"status": "running", "started_at": datetime.utcnow()},
                synchronize_session=False,
            )
            db.commit()
        except Exception as e_db:
            logger.warning(f"DB job start update failed: {e_db}")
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

        results = [ObjectImportResult(**r) for r in raw_results]
        total_created = sum(r.created for r in results)
        total_errors = sum(len(r.errors) for r in results)

        response = ImportExecuteResponse(
            results=results,
            total_created=total_created,
            total_errors=total_errors,
        )

        _update_progress(job_id, {
            "status": "completed",
            "current_object": None,
            "rows_processed": 0,
            "rows_total": 0,
            "objects_completed": [r.model_dump() for r in results],
            "started_at": started_at,
            "error_message": None,
            "results": response.model_dump(),
        })

        # Persist final results to DB
        try:
            db.query(CRMImportJob).filter(CRMImportJob.id == job_id).update(
                {
                    "status": "completed",
                    "objects_completed": [r.model_dump() for r in results],
                    "results": response.model_dump(),
                    "completed_at": datetime.utcnow(),
                },
                synchronize_session=False,
            )
            db.commit()
        except Exception as e_db:
            logger.warning(f"DB job completion update failed: {e_db}")
            try:
                db.rollback()
            except Exception:
                pass

        logger.info(f"Sync import complete: job={job_id}, created={total_created}, errors={total_errors}")

    except Exception as e:
        logger.opt(exception=True).error("Sync import failed: " + repr(e))
        _update_progress(job_id, {
            "status": "failed",
            "error_message": str(e),
            "started_at": started_at,
            "results": None,
        })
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
        try:
            db.close()
        except Exception:
            pass
        try:
            app_db.close()
        except Exception:
            pass
        # Cleanup local download and S3 file
        try:
            shutil.rmtree(local_dir, ignore_errors=True)
        except Exception:
            pass
        _delete_session(session_id, s3_key)


@router.get("/import-wizard/status/{job_id}", response_model=ImportJobProgress)
async def get_import_status(
    request: Request,
    job_id: str = Path(...),
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Poll for import job progress.

    Returns current status, rows processed, and final results when complete.
    Falls back to DB when Redis TTL has expired (large imports can take hours).

    Zombie detection: if the job claims to be "running" but its last_heartbeat
    is older than _ZOMBIE_HEARTBEAT_MAX (10 min), the worker is dead. We mark
    the job failed, release the org lock, and return the failure immediately
    so the user isn't stuck staring at a spinner.
    """
    from datetime import timedelta

    progress = _get_progress(job_id)
    if not progress:
        # Redis TTL expired — fall back to DB record
        try:
            job = app_db.query(CRMImportJob).filter(CRMImportJob.id == job_id).first()
            if job:
                progress = {
                    "status": job.status,
                    "current_object": job.current_object,
                    "rows_processed": job.rows_processed or 0,
                    "rows_total": job.rows_total or 0,
                    "objects_completed": job.objects_completed or [],
                    "started_at": job.started_at.isoformat() if job.started_at else None,
                    "error_message": job.error_message,
                    "results": job.results,
                }
        except Exception as e:
            logger.warning(f"DB fallback for import job {job_id} failed: {e}")

    if not progress:
        raise HTTPException(status_code=404, detail="Import job not found or expired")

    # --- Zombie detection ---
    # If status is "running" but the worker hasn't sent a heartbeat in 10 min,
    # the worker is dead (OOM, deploy, crash). Mark it failed right now.
    if progress.get("status") in ("running", "queued"):
        last_hb = progress.get("last_heartbeat")
        is_zombie = False

        if last_hb:
            try:
                hb_time = datetime.fromisoformat(last_hb)
                if datetime.utcnow() - hb_time > timedelta(seconds=_ZOMBIE_HEARTBEAT_MAX):
                    is_zombie = True
            except (ValueError, TypeError):
                pass
        else:
            # No heartbeat field at all — check started_at as fallback
            started = progress.get("started_at")
            if started:
                try:
                    st_time = datetime.fromisoformat(started)
                    if datetime.utcnow() - st_time > timedelta(seconds=_ZOMBIE_HEARTBEAT_MAX):
                        is_zombie = True
                except (ValueError, TypeError):
                    pass

        if is_zombie:
            logger.warning(f"Zombie import detected: job_id={job_id}, last_heartbeat={last_hb}")
            err = "Import timed out — worker was killed or restarted. Please re-run."

            progress["status"] = "failed"
            progress["error_message"] = err

            # Update Redis so subsequent polls also see "failed"
            _store_progress(job_id, progress)

            # Update DB record
            try:
                app_db.query(CRMImportJob).filter(
                    CRMImportJob.id == job_id,
                    CRMImportJob.status.in_(["running", "queued"]),
                ).update(
                    {
                        "status": "failed",
                        "error_message": err,
                        "completed_at": datetime.utcnow(),
                    },
                    synchronize_session=False,
                )
                app_db.commit()
            except Exception as e:
                logger.warning(f"DB zombie update failed for job {job_id}: {e}")
                try:
                    app_db.rollback()
                except Exception:
                    pass

            # Release the org lock so a new import can start immediately
            r = get_redis_client()
            if r:
                try:
                    # Derive org_id from the DB job record
                    job = app_db.query(CRMImportJob).filter(CRMImportJob.id == job_id).first()
                    if job:
                        lock_key = f"crm_import_lock:{job.organization_id}"
                        r.delete(lock_key)
                        logger.info(f"Released zombie import lock for org {job.organization_id}")
                except Exception as e:
                    logger.warning(f"Failed to release zombie lock: {e}")

    return ImportJobProgress(**progress)


# =============================================================================
# IMPORT JOB HISTORY
# =============================================================================

@router.get("/import-wizard/jobs")
async def list_import_jobs(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List recent import jobs for the current org, newest first.

    Zombie detection: jobs stuck in 'running' or 'queued' for more than 4 hours
    are marked failed automatically — Celery workers have a 3-hour hard limit,
    so anything older than that is a dead worker that never updated the DB.
    """
    from datetime import timedelta
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return {"jobs": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 0}

    # Mark zombie jobs (running/queued for > 30 min with no progress) as failed
    zombie_cutoff = datetime.utcnow() - timedelta(minutes=30)
    try:
        zombie_count = (
            app_db.query(CRMImportJob)
            .filter(
                CRMImportJob.organization_id == org_id,
                CRMImportJob.status.in_(["running", "queued"]),
                CRMImportJob.created_at < zombie_cutoff,
            )
            .update(
                {
                    "status": "failed",
                    "error_message": "Import timed out — worker was killed or restarted. Please re-run.",
                    "completed_at": datetime.utcnow(),
                },
                synchronize_session=False,
            )
        )
        if zombie_count:
            app_db.commit()
            logger.info(f"Marked {zombie_count} zombie import job(s) as failed for org {org_id}")
            # Release the Redis import lock so the next import can run
            r = get_redis_client()
            if r:
                lock_key = f"crm_import_lock:{org_id}"
                try:
                    r.delete(lock_key)
                    logger.info(f"Released stale import lock for org {org_id}")
                except Exception as re:
                    logger.warning(f"Failed to release import lock: {re}")
    except Exception as e:
        logger.warning(f"Zombie import job cleanup failed: {e}")
        try:
            app_db.rollback()
        except Exception:
            pass

    q = (
        app_db.query(CRMImportJob)
        .filter(CRMImportJob.organization_id == org_id)
        .order_by(CRMImportJob.created_at.desc())
    )
    total = q.count()
    jobs = q.offset((page - 1) * page_size).limit(page_size).all()

    return {
        "jobs": [
            {
                "id": j.id,
                "status": j.status,
                "source_crm": j.source_crm,
                "original_filename": j.original_filename,
                "rows_processed": j.rows_processed or 0,
                "rows_total": j.rows_total or 0,
                "error_message": j.error_message,
                "results": j.results,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "started_at": j.started_at.isoformat() if j.started_at else None,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
            }
            for j in jobs
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


# =============================================================================
# MAPPING TEMPLATES
# =============================================================================

@router.get("/import-wizard/templates")
async def list_mapping_templates(
    request: Request,
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List saved field-mapping templates for the current org."""
    from app.models.sqlalchemy_models import CRMImportMappingTemplate
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []

    templates = (
        app_db.query(CRMImportMappingTemplate)
        .filter(CRMImportMappingTemplate.organization_id == org_id)
        .order_by(CRMImportMappingTemplate.created_at.desc())
        .all()
    )
    return [
        {
            "id": t.id,
            "name": t.name,
            "source_crm": t.source_crm,
            "mappings": t.mappings,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }
        for t in templates
    ]


class MappingTemplateSaveRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    source_crm: Optional[str] = None
    # keyed by object_type → list of ConfirmedFieldMapping dicts
    mappings: dict


@router.post("/import-wizard/templates")
async def save_mapping_template(
    request: Request,
    body: MappingTemplateSaveRequest,
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create or replace a saved field-mapping template (upsert by name within org)."""
    from app.models.sqlalchemy_models import CRMImportMappingTemplate
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=403, detail="No org context")

    existing = (
        app_db.query(CRMImportMappingTemplate)
        .filter(
            CRMImportMappingTemplate.organization_id == org_id,
            CRMImportMappingTemplate.name == body.name,
        )
        .first()
    )

    if existing:
        existing.source_crm = body.source_crm
        existing.mappings = body.mappings
        existing.updated_at = datetime.utcnow()
        app_db.commit()
        app_db.refresh(existing)
        t = existing
    else:
        t = CRMImportMappingTemplate(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            name=body.name,
            source_crm=body.source_crm,
            mappings=body.mappings,
            created_by_user_id=user.id if user else None,
            created_at=datetime.utcnow(),
        )
        app_db.add(t)
        app_db.commit()
        app_db.refresh(t)

    return {
        "id": t.id,
        "name": t.name,
        "source_crm": t.source_crm,
        "mappings": t.mappings,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


@router.delete("/import-wizard/templates/{template_id}")
async def delete_mapping_template(
    request: Request,
    template_id: str = Path(...),
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Delete a saved field-mapping template."""
    from app.models.sqlalchemy_models import CRMImportMappingTemplate
    org_id = get_org_id_for_user(user, app_db)
    t = app_db.query(CRMImportMappingTemplate).filter(
        CRMImportMappingTemplate.id == template_id,
        CRMImportMappingTemplate.organization_id == org_id,
    ).first()
    if not t:
        raise HTTPException(status_code=404, detail="Template not found")
    app_db.delete(t)
    app_db.commit()
    return {"ok": True}


@router.get("/import-wizard/target-fields/{object_type}", response_model=List[TargetFieldInfo])
async def get_target_fields(
    request: Request,
    object_type: str = Path(
        ...,
        pattern="^(lead|contact|account|opportunity|vob|pre_screen|pitch_note|task|opportunity_history|substance|medication|treatment_stay|hospitalization)$",
    ),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get available Clarion target fields for a given object type."""
    org_id = get_org_id_for_user(user, app_db)

    custom_defs = []
    if org_id:
        defs = (
            db.query(CRMCustomFieldDefinition)
            .filter(
                CRMCustomFieldDefinition.organization_id == org_id,
                CRMCustomFieldDefinition.object_type == object_type,
                CRMCustomFieldDefinition.is_active == True,
            )
            .all()
        )
        custom_defs = [
            {"field_name": d.field_name, "field_label": d.field_label, "field_type": d.field_type}
            for d in defs
        ]

    targets = get_available_targets(object_type, custom_defs)
    return [TargetFieldInfo(**t) for t in targets]
