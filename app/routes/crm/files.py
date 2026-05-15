"""CRM Lead File Attachments — upload, list, download, delete."""

import uuid
from datetime import datetime
from typing import Optional, List

import boto3
from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Path, UploadFile, File as FastAPIFile, Form, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.sqlalchemy_models import User, CRMLeadFile
from app.models.crm_models import CRMVOBRecord
from .helpers import get_user_or_api_key, get_org_id_for_user, get_lead_or_403, require_org_for_writer
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_DELETE

# Two routers so __init__.py can apply the biller-gate dependency to lead-file
# routes at include-time, while leaving VOB-file routes biller-accessible.
lead_files_router = APIRouter(tags=["CRM Lead Files"])
vob_files_router = APIRouter(tags=["CRM VOB Files"])

S3_BUCKET = getattr(settings, 'S3_META_ADS_BUCKET', 'clarion-meta-ads-media')
MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB

# VOB attachments are realistically scans + insurance docs. Reject .exe/.sh
# uploads outright. Lead-level files stay permissive (the closer may need to
# attach arbitrary docs); content-type is not validated there.
_VOB_FILE_ALLOWED_TYPES = {
    'application/pdf',
    'image/png', 'image/jpeg', 'image/jpg', 'image/gif', 'image/webp',
    'image/heic', 'image/heif',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-excel',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'text/plain', 'text/csv',
    # Browsers fall back to this for unknown types — allow, since blocking it
    # would break legitimate uploads on Safari + drag-drop.
    'application/octet-stream',
}


def _reject_oversize_before_read(request: Request, max_bytes: int) -> None:
    """Reject uploads that declare more than ``max_bytes`` in Content-Length.

    /crm has ``client_max_body_size 0`` in nginx (the importer needs it), so
    without this check a malicious 1 GB upload would be fully streamed into
    the worker before the post-read length check fires.
    """
    declared_len = request.headers.get("content-length")
    if declared_len and declared_len.isdigit() and int(declared_len) > max_bytes + 8192:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max {max_bytes // (1024 * 1024)}MB",
        )


class FileResponse(BaseModel):
    id: str
    lead_id: int
    file_name: str
    file_size: Optional[int] = None
    content_type: Optional[str] = None
    description: Optional[str] = None
    uploaded_by_user_id: Optional[int] = None
    uploaded_by_name: Optional[str] = None
    download_url: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


def _s3_client():
    return boto3.client('s3', region_name=getattr(settings, 'AWS_REGION', 'us-east-2'))


def _file_key(org_id: str, lead_id: int, file_id: str, file_name: str) -> str:
    """Generate the S3 key for a lead file."""
    safe_name = file_name.replace(' ', '_')
    return f"crm-files/{org_id}/{lead_id}/{file_id}_{safe_name}"


def _presigned_url(key: str, expiry: int = 3600) -> Optional[str]:
    try:
        return _s3_client().generate_presigned_url(
            'get_object', Params={'Bucket': S3_BUCKET, 'Key': key}, ExpiresIn=expiry
        )
    except Exception:
        return None


def _to_response(f: CRMLeadFile) -> FileResponse:
    return FileResponse(
        id=f.id,
        lead_id=f.lead_id,
        file_name=f.file_name,
        file_size=f.file_size,
        content_type=f.content_type,
        description=f.description,
        uploaded_by_user_id=f.uploaded_by_user_id,
        uploaded_by_name=f.uploaded_by.first_name + ' ' + f.uploaded_by.last_name if f.uploaded_by and f.uploaded_by.first_name else None,
        download_url=_presigned_url(f.file_key),
        created_at=f.created_at,
    )


@lead_files_router.get("/leads/{lead_id}/files", response_model=List[FileResponse])
async def list_files(
    lead_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)
    files = db.query(CRMLeadFile).filter(
        CRMLeadFile.lead_id == lead_id,
        CRMLeadFile.organization_id == org_id,
    ).order_by(CRMLeadFile.created_at.desc()).all()
    return [_to_response(f) for f in files]


@lead_files_router.post("/leads/{lead_id}/files", response_model=FileResponse)
async def upload_file(
    request: Request,
    lead_id: int = Path(...),
    file: UploadFile = FastAPIFile(...),
    description: Optional[str] = Form(None),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    lead = get_lead_or_403(lead_id, org_id, db)

    # Reject oversize uploads before reading them into memory.
    _reject_oversize_before_read(request, MAX_FILE_SIZE)

    # Read file content
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail=f"File too large. Max {MAX_FILE_SIZE // (1024*1024)}MB")

    file_id = str(uuid.uuid4())
    key = _file_key(org_id, lead_id, file_id, file.filename or 'unnamed')

    # Upload to S3
    try:
        _s3_client().put_object(
            Bucket=S3_BUCKET,
            Key=key,
            Body=content,
            ContentType=file.content_type or 'application/octet-stream',
        )
    except ClientError as e:
        logger.error(f"S3 upload failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to upload file")

    record = CRMLeadFile(
        id=file_id,
        organization_id=org_id,
        lead_id=lead_id,
        uploaded_by_user_id=user.id,
        file_name=file.filename or 'unnamed',
        file_key=key,
        file_size=len(content),
        content_type=file.content_type,
        description=description,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    log_audit(db, org_id, user.id, ACTION_CREATE, "crm_lead_file",
              resource_id=file_id, ip_address=get_client_ip(request))
    logger.info(
        f"Lead file uploaded by user={user.id} ({user.email}) "
        f"on lead {lead_id}: {file.filename!r}, {len(content)} bytes, "
        f"type={file.content_type!r}"
    )

    return _to_response(record)


@lead_files_router.delete("/leads/{lead_id}/files/{file_id}", status_code=204)
async def delete_file(
    request: Request,
    lead_id: int = Path(...),
    file_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)

    record = db.query(CRMLeadFile).filter(
        CRMLeadFile.id == file_id, CRMLeadFile.lead_id == lead_id
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="File not found")
    if org_id and record.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Delete from S3 (best-effort)
    try:
        _s3_client().delete_object(Bucket=S3_BUCKET, Key=record.file_key)
    except Exception:
        pass

    db.delete(record)
    db.commit()

    log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "crm_lead_file",
              resource_id=file_id, ip_address=get_client_ip(request))


# =============================================================================
# VOB-LEVEL FILE ATTACHMENTS
# =============================================================================

def _vob_file_key(org_id: str, lead_id: int, vob_id: str, file_id: str, file_name: str) -> str:
    safe_name = file_name.replace(' ', '_')
    return f"crm-files/{org_id}/{lead_id}/vob-{vob_id}/{file_id}_{safe_name}"


@vob_files_router.get("/leads/{lead_id}/vob-records/{vob_id}/files", response_model=List[FileResponse])
async def list_vob_files(
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List files attached to a specific VOB record."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)
    files = db.query(CRMLeadFile).filter(
        CRMLeadFile.lead_id == lead_id,
        CRMLeadFile.vob_record_id == vob_id,
        CRMLeadFile.organization_id == org_id,
    ).order_by(CRMLeadFile.created_at.desc()).all()
    return [_to_response(f) for f in files]


@vob_files_router.post("/leads/{lead_id}/vob-records/{vob_id}/files", response_model=FileResponse)
async def upload_vob_file(
    request: Request,
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    file: UploadFile = FastAPIFile(...),
    description: Optional[str] = Form(None),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Upload a file attached to a specific VOB record (e.g., verification PDF)."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    get_lead_or_403(lead_id, org_id, db)

    # Verify VOB record exists and belongs to this lead
    vob = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.id == vob_id, CRMVOBRecord.lead_id == lead_id
    ).first()
    if not vob:
        raise HTTPException(status_code=404, detail="VOB record not found")
    if vob.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Reject oversize before reading; reject unexpected content-types early.
    _reject_oversize_before_read(request, MAX_FILE_SIZE)
    if file.content_type and file.content_type not in _VOB_FILE_ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type for VOB attachment: {file.content_type}",
        )

    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail=f"File too large. Max {MAX_FILE_SIZE // (1024*1024)}MB")

    file_id = str(uuid.uuid4())
    key = _vob_file_key(org_id, lead_id, vob_id, file_id, file.filename or 'unnamed')

    try:
        _s3_client().put_object(
            Bucket=S3_BUCKET, Key=key, Body=content,
            ContentType=file.content_type or 'application/octet-stream',
        )
    except ClientError as e:
        logger.error(f"S3 upload failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to upload file")

    record = CRMLeadFile(
        id=file_id,
        organization_id=org_id,
        lead_id=lead_id,
        vob_record_id=vob_id,
        uploaded_by_user_id=user.id,
        file_name=file.filename or 'unnamed',
        file_key=key,
        file_size=len(content),
        content_type=file.content_type,
        description=description,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    log_audit(db, org_id, user.id, ACTION_CREATE, "crm_vob_file",
              resource_id=file_id, ip_address=get_client_ip(request))
    logger.info(
        f"VOB file uploaded by user={user.id} ({user.email}) "
        f"on lead {lead_id} / vob {vob_id}: {file.filename!r}, "
        f"{len(content)} bytes, type={file.content_type!r}"
    )

    return _to_response(record)


@vob_files_router.delete("/leads/{lead_id}/vob-records/{vob_id}/files/{file_id}", status_code=204)
async def delete_vob_file(
    request: Request,
    lead_id: int = Path(...),
    vob_id: str = Path(...),
    file_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Delete a file attached to a VOB record."""
    org_id = get_org_id_for_user(user, app_db)
    get_lead_or_403(lead_id, org_id, db)

    query = db.query(CRMLeadFile).filter(
        CRMLeadFile.id == file_id,
        CRMLeadFile.lead_id == lead_id,
        CRMLeadFile.vob_record_id == vob_id,
    )
    if org_id:
        query = query.filter(CRMLeadFile.organization_id == org_id)
    record = query.first()
    if not record:
        raise HTTPException(status_code=404, detail="File not found")

    try:
        _s3_client().delete_object(Bucket=S3_BUCKET, Key=record.file_key)
    except Exception:
        pass

    db.delete(record)
    db.commit()

    log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "crm_vob_file",
              resource_id=file_id, ip_address=get_client_ip(request))
