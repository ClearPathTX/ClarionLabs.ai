"""CRM Workflow Automation Rules — CRUD endpoints."""

import uuid
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import User, CRMWorkflowRule
from .helpers import get_user_or_api_key, get_org_id_for_user, require_role

router = APIRouter(tags=["CRM Workflows"])


class WorkflowRuleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    trigger_field: str = Field(..., min_length=1, max_length=100)
    trigger_operator: str = Field(default='equals')  # equals, not_equals, changed, any_change
    trigger_value: Optional[str] = None
    action_type: str = Field(...)  # create_task, send_notification, change_field, send_email_blast
    action_config: dict = Field(default_factory=dict)
    is_active: bool = True


class WorkflowRuleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    trigger_field: Optional[str] = None
    trigger_operator: Optional[str] = None
    trigger_value: Optional[str] = None
    action_type: Optional[str] = None
    action_config: Optional[dict] = None
    is_active: Optional[bool] = None


class WorkflowRuleResponse(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    is_active: bool
    trigger_field: str
    trigger_operator: str
    trigger_value: Optional[str] = None
    action_type: str
    action_config: dict
    execution_count: int
    last_executed_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/workflows", response_model=List[WorkflowRuleResponse])
async def list_rules(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    rules = db.query(CRMWorkflowRule).filter(
        CRMWorkflowRule.organization_id == org_id,
    ).order_by(CRMWorkflowRule.created_at.desc()).all()
    return [WorkflowRuleResponse.model_validate(r) for r in rules]


@router.post("/workflows", response_model=WorkflowRuleResponse)
async def create_rule(
    data: WorkflowRuleCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    require_role(user, org_id, app_db, 'admin', capability='crm.workflow.manage')

    if data.action_type not in ('create_task', 'send_notification', 'change_field', 'send_email_blast'):
        raise HTTPException(status_code=400, detail="Invalid action_type")
    if data.trigger_operator not in ('equals', 'not_equals', 'changed', 'any_change'):
        raise HTTPException(status_code=400, detail="Invalid trigger_operator")

    rule = CRMWorkflowRule(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        created_by_user_id=user.id if user else None,
        name=data.name,
        description=data.description,
        is_active=data.is_active,
        trigger_field=data.trigger_field,
        trigger_operator=data.trigger_operator,
        trigger_value=data.trigger_value,
        action_type=data.action_type,
        action_config=data.action_config,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return WorkflowRuleResponse.model_validate(rule)


@router.patch("/workflows/{rule_id}", response_model=WorkflowRuleResponse)
async def update_rule(
    rule_id: str = Path(...),
    data: WorkflowRuleUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    require_role(user, org_id, app_db, 'admin', capability='crm.workflow.manage')

    rule = db.query(CRMWorkflowRule).filter(
        CRMWorkflowRule.id == rule_id,
        CRMWorkflowRule.organization_id == org_id,
    ).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(rule, key, value)

    db.commit()
    db.refresh(rule)
    return WorkflowRuleResponse.model_validate(rule)


@router.delete("/workflows/{rule_id}", status_code=204)
async def delete_rule(
    rule_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(user, app_db)
    require_role(user, org_id, app_db, 'admin', capability='crm.workflow.manage')

    rule = db.query(CRMWorkflowRule).filter(
        CRMWorkflowRule.id == rule_id,
        CRMWorkflowRule.organization_id == org_id,
    ).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    db.delete(rule)
    db.commit()
