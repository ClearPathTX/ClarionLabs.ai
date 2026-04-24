"""
CRM Custom Field Definitions — metadata-driven custom fields per tenant.

Supports:
- CRUD for field definitions (per org, per object type)
- Validation helper for custom field values
- Dynamic rendering in UI based on metadata
"""

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.crm_models import CRMCustomFieldDefinition
from app.models.sqlalchemy_models import User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE


router = APIRouter(tags=["CRM - Custom Fields"])

VALID_OBJECT_TYPES = {"lead", "contact", "account"}
VALID_FIELD_TYPES = {"text", "number", "date", "dropdown", "multi_select", "checkbox", "currency"}


# =============================================================================
# SCHEMAS
# =============================================================================

class FieldDefinitionCreate(BaseModel):
    object_type: str = Field(..., pattern="^(lead|contact|account)$")
    field_name: str = Field(..., min_length=1, max_length=100, pattern="^[a-z][a-z0-9_]*$")
    field_type: str = Field(..., pattern="^(text|number|date|dropdown|multi_select|checkbox|currency)$")
    field_label: str = Field(..., min_length=1, max_length=255)
    options: Optional[List[str]] = None  # for dropdown/multi_select
    section_name: str = Field(default="Custom Fields", max_length=100)
    display_order: int = Field(default=0)
    is_required: bool = False


class FieldDefinitionUpdate(BaseModel):
    field_label: Optional[str] = Field(None, min_length=1, max_length=255)
    options: Optional[List[str]] = None
    section_name: Optional[str] = Field(None, max_length=100)
    display_order: Optional[int] = None
    is_required: Optional[bool] = None
    is_active: Optional[bool] = None


class FieldDefinitionResponse(BaseModel):
    id: str
    object_type: str
    field_name: str
    field_type: str
    field_label: str
    options: Optional[List[str]] = None
    section_name: str
    display_order: int
    is_required: bool
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# VALIDATION HELPER (used by leads.py, contacts.py)
# =============================================================================

def validate_custom_fields(db: Session, org_id: str, object_type: str, values: dict) -> dict:
    """Validate custom field values against definitions. Returns cleaned values."""
    if not values:
        return {}

    definitions = (
        db.query(CRMCustomFieldDefinition)
        .filter(
            CRMCustomFieldDefinition.organization_id == org_id,
            CRMCustomFieldDefinition.object_type == object_type,
            CRMCustomFieldDefinition.is_active == True,
        )
        .all()
    )

    defs_by_name = {d.field_name: d for d in definitions}
    cleaned = {}
    errors = []

    for key, value in values.items():
        defn = defs_by_name.get(key)
        if not defn:
            continue  # skip unknown fields silently

        if defn.is_required and (value is None or value == ""):
            errors.append(f"Field '{defn.field_label}' is required")
            continue

        if value is None or value == "":
            cleaned[key] = None
            continue

        # Type validation
        if defn.field_type == "number":
            try:
                cleaned[key] = float(value)
            except (ValueError, TypeError):
                errors.append(f"Field '{defn.field_label}' must be a number")
        elif defn.field_type == "currency":
            try:
                cleaned[key] = round(float(value), 2)
            except (ValueError, TypeError):
                errors.append(f"Field '{defn.field_label}' must be a currency value")
        elif defn.field_type == "checkbox":
            cleaned[key] = bool(value)
        elif defn.field_type == "dropdown":
            if defn.options and value not in defn.options:
                errors.append(f"Field '{defn.field_label}' must be one of: {', '.join(defn.options)}")
            else:
                cleaned[key] = value
        elif defn.field_type == "multi_select":
            if not isinstance(value, list):
                errors.append(f"Field '{defn.field_label}' must be a list")
            elif defn.options:
                invalid = [v for v in value if v not in defn.options]
                if invalid:
                    errors.append(f"Field '{defn.field_label}' has invalid options: {', '.join(invalid)}")
                else:
                    cleaned[key] = value
            else:
                cleaned[key] = value
        else:
            cleaned[key] = str(value)

    if errors:
        raise HTTPException(status_code=422, detail={"custom_field_errors": errors})

    # Check for missing required fields
    for defn in definitions:
        if defn.is_required and defn.field_name not in values:
            errors.append(f"Field '{defn.field_label}' is required")

    if errors:
        raise HTTPException(status_code=422, detail={"custom_field_errors": errors})

    return cleaned


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/custom-fields/definitions", response_model=List[FieldDefinitionResponse])
async def list_field_definitions(
    request: Request,
    object_type: Optional[str] = Query(None, pattern="^(lead|contact|account)$"),
    include_inactive: bool = Query(False),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List custom field definitions for the organization."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []

    query = db.query(CRMCustomFieldDefinition).filter(
        CRMCustomFieldDefinition.organization_id == org_id,
    )

    if object_type:
        query = query.filter(CRMCustomFieldDefinition.object_type == object_type)
    if not include_inactive:
        query = query.filter(CRMCustomFieldDefinition.is_active == True)

    return query.order_by(CRMCustomFieldDefinition.object_type, CRMCustomFieldDefinition.display_order).all()


@router.post("/custom-fields/definitions", response_model=FieldDefinitionResponse, status_code=201)
async def create_field_definition(
    request: Request,
    data: FieldDefinitionCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a custom field definition."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization required")

    # Check for duplicate
    existing = db.query(CRMCustomFieldDefinition).filter(
        CRMCustomFieldDefinition.organization_id == org_id,
        CRMCustomFieldDefinition.object_type == data.object_type,
        CRMCustomFieldDefinition.field_name == data.field_name,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Field '{data.field_name}' already exists for {data.object_type}")

    # Validate options for dropdown/multi_select
    if data.field_type in ("dropdown", "multi_select") and not data.options:
        raise HTTPException(status_code=422, detail="Options are required for dropdown/multi_select fields")

    defn = CRMCustomFieldDefinition(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        object_type=data.object_type,
        field_name=data.field_name,
        field_type=data.field_type,
        field_label=data.field_label,
        options=data.options,
        section_name=data.section_name,
        display_order=data.display_order,
        is_required=data.is_required,
    )

    db.add(defn)
    db.commit()
    db.refresh(defn)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "custom_field_definition", resource_id=defn.id,
              ip_address=get_client_ip(request),
              changes={"field_name": data.field_name, "object_type": data.object_type})

    return defn


@router.patch("/custom-fields/definitions/{definition_id}", response_model=FieldDefinitionResponse)
async def update_field_definition(
    request: Request,
    definition_id: str = Path(...),
    data: FieldDefinitionUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Update a custom field definition."""
    org_id = get_org_id_for_user(user, app_db)

    defn = db.query(CRMCustomFieldDefinition).filter(
        CRMCustomFieldDefinition.id == definition_id,
    ).first()
    if not defn:
        raise HTTPException(status_code=404, detail="Field definition not found")
    if org_id and defn.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    if data.field_label is not None:
        defn.field_label = data.field_label
    if data.options is not None:
        defn.options = data.options
    if data.section_name is not None:
        defn.section_name = data.section_name
    if data.display_order is not None:
        defn.display_order = data.display_order
    if data.is_required is not None:
        defn.is_required = data.is_required
    if data.is_active is not None:
        defn.is_active = data.is_active

    defn.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(defn)

    return defn


@router.delete("/custom-fields/definitions/{definition_id}", status_code=204)
async def delete_field_definition(
    request: Request,
    definition_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_crm_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Deactivate a custom field definition (soft delete)."""
    org_id = get_org_id_for_user(user, app_db)

    defn = db.query(CRMCustomFieldDefinition).filter(
        CRMCustomFieldDefinition.id == definition_id,
    ).first()
    if not defn:
        raise HTTPException(status_code=404, detail="Field definition not found")
    if org_id and defn.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    defn.is_active = False
    defn.updated_at = datetime.utcnow()
    db.commit()

    log_audit(db, org_id, user.id if user else None,
              ACTION_DELETE, "custom_field_definition", resource_id=defn.id,
              ip_address=get_client_ip(request))
