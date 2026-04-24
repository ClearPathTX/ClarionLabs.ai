"""
CRM Import Wizard — Multi-object import from external CRM exports (Salesforce, etc.).

Two-phase flow:
  Phase 1: POST /import-wizard/analyze — upload ZIP/CSV, detect objects, suggest mappings
  Phase 2: POST /import-wizard/execute — apply confirmed mappings, create records + custom fields
"""

import base64
import csv
import io
import json
import os
import uuid
import zipfile
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Request, UploadFile
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import CRMCustomFieldDefinition
from app.models.sqlalchemy_models import User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE
from app.services.cache_service import get_redis_client
from app.services.crm_import_mapper import (
    detect_object_type,
    detect_source_crm,
    generate_field_mappings,
    get_available_targets,
)
from app.services.crm_import_service import CRMImportOrchestrator

from .helpers import get_org_id_for_user, get_user_or_api_key

from app.models.sqlalchemy_models import Organization, OrganizationMember


router = APIRouter(tags=["CRM - Import Wizard"])


def _ensure_org_for_user(user, app_db) -> str:
    """Auto-create an organization + membership for a user who doesn't have one.

    This removes friction: a user importing CRM data shouldn't need to set up
    an org first. The org is named after the user's email domain.
    """
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")

    # Derive org name from email domain
    email = getattr(user, "email", "") or ""
    domain = email.split("@")[1] if "@" in email else "my-organization"
    org_name = domain.split(".")[0].replace("-", " ").title()
    slug = domain.split(".")[0].lower().replace(" ", "-")

    # Create org
    org = Organization(
        name=org_name,
        slug=f"{slug}-{uuid.uuid4().hex[:6]}",
        industry="addiction_treatment",
        status="active",
        subscription_tier="internal",
    )
    app_db.add(org)
    app_db.flush()

    # Create membership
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

# Redis key prefix and TTL for import sessions
_REDIS_PREFIX = "import_wizard:"
_SESSION_TTL = 1800  # 30 minutes

# No file size limit — Salesforce Weekly Exports can be very large.
# We only extract the relevant CSVs (Lead, Contact, Account) from the ZIP
# so memory usage is bounded regardless of total ZIP size.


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
    object_type: str = Field(..., pattern="^(lead|contact|account)$")
    filename: str
    mode: str = Field(default="insert", pattern="^(insert|upsert)$")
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
    results: List[ObjectImportResult]
    total_created: int = 0
    total_errors: int = 0


# =============================================================================
# HELPERS
# =============================================================================

def _extract_csvs_from_zip(zip_bytes: bytes, only_importable: bool = False) -> Dict[str, bytes]:
    """Extract CSV files from a ZIP archive. Returns {filename: csv_bytes}.

    If only_importable=True, only extracts Lead.csv, Contact.csv, Account.csv
    (case-insensitive). This avoids loading hundreds of irrelevant CSVs from
    Salesforce Weekly Exports.
    """
    from app.services.crm_import_mapper import FILENAME_TO_OBJECT
    result = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in zf.namelist():
            # Skip directories and non-CSV files
            if name.endswith("/") or not name.lower().endswith(".csv"):
                continue
            basename = os.path.basename(name)
            if not basename:
                continue
            if only_importable:
                stem = os.path.splitext(basename)[0].lower().strip()
                if stem not in FILENAME_TO_OBJECT:
                    continue
            result[basename] = zf.read(name)
    return result


def _parse_csv(csv_bytes: bytes, max_rows: int = 0) -> List[dict]:
    """Parse CSV bytes into a list of row dicts.

    Args:
        max_rows: If > 0, only return the first N rows (for analysis/sampling).
                  If 0, return all rows (for import execution).
    """
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = csv_bytes.decode(encoding)
            reader = csv.DictReader(io.StringIO(text))
            if max_rows > 0:
                rows = []
                for i, row in enumerate(reader):
                    if i >= max_rows:
                        break
                    rows.append(row)
                return rows
            else:
                return list(reader)
        except (UnicodeDecodeError, csv.Error):
            continue
    return []


def _count_csv_rows(csv_bytes: bytes) -> int:
    """Fast row count by counting newlines (avoids parsing entire CSV)."""
    # Count newlines minus 1 for header. Handle \r\n and \n.
    count = csv_bytes.count(b"\n")
    # Subtract 1 for header row, and handle trailing newline
    if count > 0 and csv_bytes.endswith(b"\n"):
        count -= 1
    return max(count - 1, 0) if count > 0 else 0


def _store_session(session_id: str, data: dict) -> bool:
    """Store import session data in Redis."""
    r = get_redis_client()
    if not r:
        return False
    try:
        r.setex(f"{_REDIS_PREFIX}{session_id}", _SESSION_TTL, json.dumps(data))
        return True
    except Exception as e:
        logger.warning(f"Redis store failed for import session: {e}")
        return False


def _load_session(session_id: str) -> Optional[dict]:
    """Load import session data from Redis."""
    r = get_redis_client()
    if not r:
        return None
    try:
        raw = r.get(f"{_REDIS_PREFIX}{session_id}")
        if raw:
            return json.loads(raw)
        return None
    except Exception as e:
        logger.warning(f"Redis load failed for import session: {e}")
        return None


def _delete_session(session_id: str):
    """Delete import session from Redis."""
    r = get_redis_client()
    if r:
        try:
            r.delete(f"{_REDIS_PREFIX}{session_id}")
        except Exception:
            pass


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("/import-wizard/analyze", response_model=ImportAnalysisResponse)
async def analyze_import(
    request: Request,
    file: UploadFile = File(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Upload a ZIP or CSV file and analyze it for import.

    Detects source CRM, object types, column headers, and suggests field mappings.
    Stores the file in a Redis session for the execute phase.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        # Auto-create an org for the user so they can import without setup friction
        org_id = _ensure_org_for_user(user, app_db)

    contents = await file.read()

    filename = file.filename or "upload"
    is_zip = filename.lower().endswith(".zip") or contents[:4] == b"PK\x03\x04"

    # Extract only importable CSVs (Lead, Contact, Account) — skip the hundreds
    # of irrelevant objects in Salesforce Weekly Exports.
    csv_files: Dict[str, bytes] = {}
    skipped_objects: List[str] = []
    if is_zip:
        try:
            # First pass: list all CSVs to detect source CRM and note skipped objects
            with zipfile.ZipFile(io.BytesIO(contents)) as zf:
                all_csv_names = [
                    os.path.basename(n) for n in zf.namelist()
                    if n.lower().endswith(".csv") and not n.endswith("/") and os.path.basename(n)
                ]
                # Detect source CRM from filenames
                source_crm_columns = []
                # Read first importable CSV's headers for CRM detection
                for name in zf.namelist():
                    if name.lower().endswith(".csv") and not name.endswith("/"):
                        try:
                            sample = zf.read(name)[:4096].decode("utf-8-sig", errors="replace")
                            first_line = sample.split("\n")[0] if sample else ""
                            source_crm_columns.extend(h.strip().strip('"') for h in first_line.split(","))
                            break
                        except Exception:
                            continue

                # Second pass: extract only importable CSVs
                from app.services.crm_import_mapper import FILENAME_TO_OBJECT, SKIPPABLE_OBJECTS
                for name in zf.namelist():
                    if name.endswith("/") or not name.lower().endswith(".csv"):
                        continue
                    basename = os.path.basename(name)
                    if not basename:
                        continue
                    stem = os.path.splitext(basename)[0].lower().strip()
                    if stem in FILENAME_TO_OBJECT:
                        csv_files[basename] = zf.read(name)
                    elif stem in SKIPPABLE_OBJECTS:
                        skipped_objects.append(basename)

        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Invalid ZIP file")
        if not csv_files:
            raise HTTPException(
                status_code=400,
                detail=f"No importable objects found in ZIP ({len(all_csv_names)} CSVs total). "
                       f"Expected Lead.csv, Contact.csv, or Account.csv.",
            )
    elif filename.lower().endswith(".csv"):
        csv_files[filename] = contents
        source_crm_columns = []
    else:
        raise HTTPException(status_code=400, detail="Unsupported file format. Upload a ZIP or CSV file.")

    # Free the full ZIP from memory — we only need the extracted CSVs now
    del contents

    # Detect source CRM
    all_columns = list(source_crm_columns) if is_zip else []
    parsed_csvs: Dict[str, List[dict]] = {}
    row_counts: Dict[str, int] = {}
    for fname, csv_bytes in csv_files.items():
        # Only parse 100 sample rows for analysis (fast, even for 281MB CSVs)
        sample = _parse_csv(csv_bytes, max_rows=100)
        if sample:
            # Fast row count via newline counting (avoids parsing entire file)
            row_counts[fname] = _count_csv_rows(csv_bytes)
            parsed_csvs[fname] = sample
            if not all_columns:
                all_columns.extend(sample[0].keys())

    source_crm = detect_source_crm(filename, all_columns)

    # Analyze each CSV
    detected_objects = []
    warnings = []

    # Add warnings for skipped Salesforce objects
    if skipped_objects:
        warnings.append(
            f"{len(skipped_objects)} object type(s) skipped (e.g. {', '.join(skipped_objects[:3])})"
        )

    for fname, sample_rows in parsed_csvs.items():
        obj_type, warning = detect_object_type(fname)
        if warning:
            warnings.append(warning)
        if not obj_type:
            continue

        columns = list(sample_rows[0].keys()) if sample_rows else []

        # Generate field mapping suggestions
        mappings = generate_field_mappings(obj_type, columns, sample_rows, source_crm)

        # Get available target fields (native + custom)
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

        detected_objects.append(DetectedObjectResponse(
            filename=fname,
            object_type=obj_type,
            row_count=row_counts.get(fname, len(sample_rows)),
            columns=columns,
            mappings=[FieldMappingResponse(**m) for m in mappings],
            available_targets=[TargetFieldInfo(**t) for t in targets],
        ))

    if not detected_objects:
        raise HTTPException(status_code=400, detail="No importable objects found. Expected CSV files named Lead.csv, Contact.csv, or Account.csv.")

    # Store only the relevant CSV bytes in Redis (NOT the full ZIP)
    csv_files_b64 = {
        fname: base64.b64encode(data).decode("ascii")
        for fname, data in csv_files.items()
    }
    del csv_files  # free memory

    session_id = str(uuid.uuid4())
    session_data = {
        "org_id": org_id,
        "user_id": user.id if user else None,
        "csv_files_b64": csv_files_b64,
        "is_zip": is_zip,
        "original_filename": filename,
        "source_crm": source_crm,
        "created_at": datetime.utcnow().isoformat(),
    }

    stored = _store_session(session_id, session_data)
    if not stored:
        logger.warning("Redis unavailable — import session stored in memory only")
        # Fallback: store in-process (works for single-instance dev, not production)
        _in_memory_sessions[session_id] = session_data

    logger.info(
        f"Import analysis: session={session_id}, source={source_crm}, "
        f"objects={[o.object_type for o in detected_objects]}, "
        f"org={org_id}"
    )

    return ImportAnalysisResponse(
        session_id=session_id,
        source_crm=source_crm,
        detected_objects=detected_objects,
        warnings=warnings,
    )


# In-memory fallback for dev when Redis is unavailable
_in_memory_sessions: Dict[str, dict] = {}


@router.post("/import-wizard/execute", response_model=ImportExecuteResponse)
async def execute_import(
    request: Request,
    data: ImportExecuteRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Execute the import with confirmed field mappings.

    Retrieves the previously uploaded file from Redis, creates custom field
    definitions, and imports records in dependency order (Account → Contact → Lead).
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        org_id = _ensure_org_for_user(user, app_db)

    # Load session
    session = _load_session(data.session_id) or _in_memory_sessions.pop(data.session_id, None)
    if not session:
        raise HTTPException(status_code=404, detail="Import session expired or not found. Please re-upload the file.")

    # Verify org matches
    if session.get("org_id") != org_id:
        raise HTTPException(status_code=403, detail="Session belongs to a different organization")

    # Decode CSV files from session (stored individually, not as full ZIP)
    csv_files_b64 = session.get("csv_files_b64")
    if not csv_files_b64:
        # Legacy fallback for sessions stored with old format
        try:
            file_bytes = base64.b64decode(session["file_b64"])
            is_zip = session.get("is_zip", False)
            if is_zip:
                raw_files = _extract_csvs_from_zip(file_bytes, only_importable=True)
            else:
                raw_files = {session.get("original_filename", "upload.csv"): file_bytes}
        except Exception:
            raise HTTPException(status_code=500, detail="Failed to decode stored file")
    else:
        raw_files = {
            fname: base64.b64decode(b64_data)
            for fname, b64_data in csv_files_b64.items()
        }

    # Build config dicts for the orchestrator
    configs = []
    for obj_config in data.objects:
        configs.append({
            "object_type": obj_config.object_type,
            "filename": obj_config.filename,
            "mode": obj_config.mode,
            "mappings": [m.model_dump() for m in obj_config.mappings],
        })

    # Run import — parse each CSV lazily so we don't hold all 3 in memory
    orchestrator = CRMImportOrchestrator(
        db=db,
        org_id=org_id,
        user_id=user.id if user else None,
    )

    try:
        raw_results = orchestrator.execute_lazy(raw_files, configs, _parse_csv)
    except Exception as e:
        logger.error(f"Import execution failed: {e}")
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")

    # Build response
    results = [ObjectImportResult(**r) for r in raw_results]
    total_created = sum(r.created for r in results)
    total_errors = sum(len(r.errors) for r in results)

    # Audit log
    log_audit(
        db, org_id, user.id if user else None,
        ACTION_CREATE, "CRM_import_wizard",
        ip_address=get_client_ip(request),
        changes={
            "source_crm": session.get("source_crm"),
            "original_filename": session.get("original_filename"),
            "objects": [
                {"type": r.object_type, "created": r.created, "errors": len(r.errors)}
                for r in results
            ],
            "total_created": total_created,
            "custom_fields_created": sum(len(r.custom_fields_created) for r in results),
        },
    )

    # Cleanup session
    _delete_session(data.session_id)

    logger.info(f"Import complete: created={total_created}, errors={total_errors}, org={org_id}")

    return ImportExecuteResponse(
        results=results,
        total_created=total_created,
        total_errors=total_errors,
    )


@router.get("/import-wizard/target-fields/{object_type}", response_model=List[TargetFieldInfo])
async def get_target_fields(
    request: Request,
    object_type: str = Path(..., pattern="^(lead|contact|account)$"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get available Clarion target fields for a given object type.

    Includes both native fields and any existing custom field definitions.
    """
    org_id = get_org_id_for_user(user, app_db)

    # Get existing custom field definitions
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
