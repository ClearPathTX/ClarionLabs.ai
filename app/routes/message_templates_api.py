"""
Message Templates API

CRUD operations for message templates used to send welcome messages
to new Meta leads via Mac Mini iMessage fleet.
"""
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import MessageTemplate
from app.models.message_template_schemas import (
    MessageTemplateCreate,
    MessageTemplateUpdate,
    MessageTemplateResponse,
    MessageTemplateListResponse,
    SendTestMessageRequest,
    SendTestMessageResponse,
)
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/message-templates", tags=["Message Templates"])


@router.get("", response_model=MessageTemplateListResponse)
async def list_templates(
    facility_name: Optional[str] = Query(None, description="Filter by facility name"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List all message templates with optional filtering"""
    query = db.query(MessageTemplate).filter(MessageTemplate.organization_id == ctx.org_id)

    if facility_name:
        query = query.filter(MessageTemplate.facility_name == facility_name)
    if is_active is not None:
        query = query.filter(MessageTemplate.is_active == is_active)

    total = query.count()
    templates = query.order_by(
        MessageTemplate.priority.desc(),
        MessageTemplate.created_at.desc()
    ).offset(skip).limit(limit).all()

    return MessageTemplateListResponse(
        templates=[MessageTemplateResponse.model_validate(t) for t in templates],
        total=total
    )


@router.post("", response_model=MessageTemplateResponse, status_code=201)
async def create_template(
    template: MessageTemplateCreate,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Create a new message template"""
    db_template = MessageTemplate(
        name=template.name,
        content=template.content,
        facility_name=template.facility_name,
        form_id=template.form_id,
        campaign_id=template.campaign_id,
        media_url=template.media_url,
        is_active=template.is_active,
        priority=template.priority,
        organization_id=ctx.org_id,
    )

    db.add(db_template)
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_CREATE, "MessageTemplate",
              resource_id=str(db_template.id), ip_address=get_client_ip(request))
    db.commit()
    db.refresh(db_template)

    logger.info(f"Created message template: {db_template.id} - {db_template.name}")
    return MessageTemplateResponse.model_validate(db_template)


@router.get("/{template_id}", response_model=MessageTemplateResponse)
async def get_template(
    template_id: int,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get a specific message template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == template_id, MessageTemplate.organization_id == ctx.org_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return MessageTemplateResponse.model_validate(template)


@router.put("/{template_id}", response_model=MessageTemplateResponse)
async def update_template(
    template_id: int,
    updates: MessageTemplateUpdate,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Update a message template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == template_id, MessageTemplate.organization_id == ctx.org_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    update_data = updates.model_dump(exclude_unset=True)
    original = {k: getattr(template, k) for k in update_data}
    for field, value in update_data.items():
        setattr(template, field, value)

    log_audit(db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "MessageTemplate",
              resource_id=str(template_id), ip_address=get_client_ip(request),
              changes=compute_changes(original, update_data))
    db.commit()
    db.refresh(template)

    logger.info(f"Updated message template: {template_id}")
    return MessageTemplateResponse.model_validate(template)


@router.delete("/{template_id}", status_code=204)
async def delete_template(
    template_id: int,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Delete a message template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == template_id, MessageTemplate.organization_id == ctx.org_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    log_audit(db, ctx.org_id, ctx.user.id, ACTION_DELETE, "MessageTemplate",
              resource_id=str(template_id), ip_address=get_client_ip(request))
    db.delete(template)
    db.commit()

    logger.info(f"Deleted message template: {template_id}")
    return None


@router.post("/test", response_model=SendTestMessageResponse)
async def send_test_message(
    request: SendTestMessageRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Preview a message template with placeholders substituted"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == request.template_id, MessageTemplate.organization_id == ctx.org_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    test_data = request.test_data or {
        "full_name": "Test User",
        "facility_name": "Test Facility",
    }

    # Simple placeholder substitution
    preview_content = template.content
    preview_content = preview_content.replace("{full_name}", test_data.get("full_name", ""))
    preview_content = preview_content.replace("{facility_name}", test_data.get("facility_name", ""))
    preview_content = preview_content.replace("{phone_number}", request.phone_number or "")

    return SendTestMessageResponse(
        success=True,
        preview_content=preview_content,
    )


@router.get("/facilities/list", response_model=list)
async def list_facilities_with_templates(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Get list of unique facility names that have templates"""
    facilities = db.query(MessageTemplate.facility_name).filter(
        MessageTemplate.organization_id == ctx.org_id,
        MessageTemplate.facility_name.isnot(None)
    ).distinct().all()

    return [f[0] for f in facilities if f[0]]
