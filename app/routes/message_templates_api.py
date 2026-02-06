"""
Message Templates API for SendBlue Auto-Messaging

CRUD operations for message templates used to send welcome messages
to new Meta leads via SendBlue iMessage/SMS.
"""
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_app_db
from app.models.sqlalchemy_models import MessageTemplate
from app.models.message_template_schemas import (
    MessageTemplateCreate,
    MessageTemplateUpdate,
    MessageTemplateResponse,
    MessageTemplateListResponse,
    SendTestMessageRequest,
    SendTestMessageResponse,
)
from app.services.sendblue_service import (
    get_sendblue_service,
    substitute_template_placeholders,
)
from app.services.sendblue_exceptions import SendBlueError
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/message-templates", tags=["Message Templates"])


@router.get("", response_model=MessageTemplateListResponse)
async def list_templates(
    facility_name: Optional[str] = Query(None, description="Filter by facility name"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """List all message templates with optional filtering"""
    query = db.query(MessageTemplate)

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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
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
    )

    db.add(db_template)
    db.commit()
    db.refresh(db_template)

    logger.info(f"Created message template: {db_template.id} - {db_template.name}")
    return MessageTemplateResponse.model_validate(db_template)


@router.get("/{template_id}", response_model=MessageTemplateResponse)
async def get_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """Get a specific message template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return MessageTemplateResponse.model_validate(template)


@router.put("/{template_id}", response_model=MessageTemplateResponse)
async def update_template(
    template_id: int,
    updates: MessageTemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """Update a message template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    update_data = updates.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(template, field, value)

    db.commit()
    db.refresh(template)

    logger.info(f"Updated message template: {template_id}")
    return MessageTemplateResponse.model_validate(template)


@router.delete("/{template_id}", status_code=204)
async def delete_template(
    template_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """Delete a message template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    db.delete(template)
    db.commit()

    logger.info(f"Deleted message template: {template_id}")
    return None


@router.post("/test", response_model=SendTestMessageResponse)
async def send_test_message(
    request: SendTestMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """Send a test message using a template"""
    template = db.query(MessageTemplate).filter(MessageTemplate.id == request.template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    test_data = request.test_data or {
        "full_name": "Test User",
        "facility_name": "Test Facility",
    }

    preview_content = substitute_template_placeholders(
        template.content,
        full_name=test_data.get("full_name"),
        facility_name=test_data.get("facility_name"),
        phone_number=request.phone_number,
    )

    try:
        service = get_sendblue_service()
        result = await service.send_message(
            to_phone=request.phone_number,
            content=preview_content,
            media_url=template.media_url,
        )

        return SendTestMessageResponse(
            success=True,
            message_handle=result.get("message_handle"),
            preview_content=preview_content,
        )

    except SendBlueError as e:
        logger.error(f"SendBlue test message failed: {e.technical_msg}")
        return SendTestMessageResponse(
            success=False,
            preview_content=preview_content,
            error=e.user_msg,
        )
    except Exception as e:
        logger.error(f"Test message error: {e}")
        return SendTestMessageResponse(
            success=False,
            preview_content=preview_content,
            error=str(e),
        )


@router.get("/facilities/list", response_model=list)
async def list_facilities_with_templates(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
):
    """Get list of unique facility names that have templates"""
    facilities = db.query(MessageTemplate.facility_name).filter(
        MessageTemplate.facility_name.isnot(None)
    ).distinct().all()

    return [f[0] for f in facilities if f[0]]
