"""
Audit Trail API — HIPAA §164.312(b) compliant audit log access.

Endpoints for querying, exporting, and summarizing the audit trail.
All endpoints require admin/owner role.
"""
import csv
import io
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.feature_gate import require_admin_role
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.models.sqlalchemy_models import AuditLog, User
from app.services.audit_service import log_audit, ACTION_EXPORT

router = APIRouter(tags=["Audit Trail"])


# =============================================================================
# Pydantic Models
# =============================================================================

class AuditLogItem(BaseModel):
    id: int
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    user_name: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    ip_address: Optional[str] = None
    changes: Optional[dict] = None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: List[AuditLogItem]
    total: int
    page: int
    page_size: int


class AuditLogSummary(BaseModel):
    total_events: int
    by_action: dict
    by_resource_type: dict
    top_users: List[dict]


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/audit/logs", response_model=AuditLogListResponse)
async def get_audit_logs(
    date_from: datetime = Query(..., description="Start date (required)"),
    date_to: datetime = Query(..., description="End date (required)"),
    action: Optional[str] = Query(None, description="Filter by action"),
    resource_type: Optional[str] = Query(None, description="Filter by resource type"),
    user_id: Optional[int] = Query(None, description="Filter by user ID"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Paginated audit log query with filters. Requires admin role."""
    query = db.query(AuditLog).filter(
        AuditLog.organization_id == ctx.org_id,
        AuditLog.created_at >= date_from,
        AuditLog.created_at <= date_to,
    )

    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if user_id:
        query = query.filter(AuditLog.user_id == user_id)

    total = query.count()
    offset = (page - 1) * page_size
    rows = query.order_by(AuditLog.created_at.desc()).offset(offset).limit(page_size).all()

    # Batch-load user info
    user_ids = {r.user_id for r in rows if r.user_id}
    users_map = {}
    if user_ids:
        users = db.query(User).filter(User.id.in_(user_ids)).all()
        users_map = {u.id: u for u in users}

    items = []
    for r in rows:
        u = users_map.get(r.user_id)
        items.append(AuditLogItem(
            id=r.id,
            user_id=r.user_id,
            user_email=u.email if u else None,
            user_name=(u.first_name or u.full_name) if u else None,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            ip_address=r.ip_address,
            changes=r.changes,
            created_at=r.created_at,
        ))

    return AuditLogListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/audit/logs/export")
async def export_audit_logs(
    date_from: datetime = Query(..., description="Start date (required)"),
    date_to: datetime = Query(..., description="End date (required)"),
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None),
    user_id: Optional[int] = Query(None),
    format: str = Query("csv", description="Export format: csv or json"),
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Export audit logs as CSV or JSON. Max 10,000 rows. Requires admin role."""
    query = db.query(AuditLog).filter(
        AuditLog.organization_id == ctx.org_id,
        AuditLog.created_at >= date_from,
        AuditLog.created_at <= date_to,
    )

    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if user_id:
        query = query.filter(AuditLog.user_id == user_id)

    rows = query.order_by(AuditLog.created_at.desc()).limit(10000).all()

    # Audit the export itself
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_EXPORT, "audit_log",
              changes={"format": format, "date_from": str(date_from), "date_to": str(date_to), "rows": len(rows)})
    db.commit()

    if format == "json":
        import json
        data = [
            {
                "id": r.id,
                "user_id": r.user_id,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "ip_address": r.ip_address,
                "changes": r.changes,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
        content = json.dumps(data, indent=2)
        return StreamingResponse(
            iter([content]),
            media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename=audit_log_{date_from.strftime('%Y%m%d')}_{date_to.strftime('%Y%m%d')}.json"},
        )

    # Default: CSV
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Timestamp", "User ID", "Action", "Resource Type", "Resource ID", "IP Address", "Changes"])
    for r in rows:
        writer.writerow([
            r.id,
            r.created_at.isoformat(),
            r.user_id,
            r.action,
            r.resource_type,
            r.resource_id,
            r.ip_address,
            str(r.changes) if r.changes else "",
        ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=audit_log_{date_from.strftime('%Y%m%d')}_{date_to.strftime('%Y%m%d')}.csv"},
    )


@router.get("/audit/logs/summary", response_model=AuditLogSummary)
async def get_audit_summary(
    date_from: datetime = Query(..., description="Start date (required)"),
    date_to: datetime = Query(..., description="End date (required)"),
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Aggregated audit stats for a date range. Requires admin role."""
    base_filter = [
        AuditLog.organization_id == ctx.org_id,
        AuditLog.created_at >= date_from,
        AuditLog.created_at <= date_to,
    ]

    total = db.query(func.count(AuditLog.id)).filter(*base_filter).scalar() or 0

    # By action
    action_rows = db.query(AuditLog.action, func.count(AuditLog.id)).filter(
        *base_filter
    ).group_by(AuditLog.action).all()
    by_action = {row[0]: row[1] for row in action_rows}

    # By resource type
    rt_rows = db.query(AuditLog.resource_type, func.count(AuditLog.id)).filter(
        *base_filter
    ).group_by(AuditLog.resource_type).all()
    by_resource_type = {row[0]: row[1] for row in rt_rows}

    # Top users
    user_rows = db.query(AuditLog.user_id, func.count(AuditLog.id)).filter(
        *base_filter, AuditLog.user_id.isnot(None)
    ).group_by(AuditLog.user_id).order_by(func.count(AuditLog.id).desc()).limit(10).all()

    user_ids = [row[0] for row in user_rows]
    users_map = {}
    if user_ids:
        users = db.query(User).filter(User.id.in_(user_ids)).all()
        users_map = {u.id: u for u in users}

    top_users = []
    for uid, count in user_rows:
        u = users_map.get(uid)
        top_users.append({
            "user_id": uid,
            "email": u.email if u else None,
            "name": (u.first_name or u.full_name) if u else None,
            "count": count,
        })

    return AuditLogSummary(
        total_events=total,
        by_action=by_action,
        by_resource_type=by_resource_type,
        top_users=top_users,
    )
