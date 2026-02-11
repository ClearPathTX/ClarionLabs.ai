"""
Custom Columns endpoints for Lead Prospector.

This module provides endpoints for managing custom columns and their values
for prospects in the Lead Prospector feature.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    Prospect,
    ProspectorCustomColumn,
    ProspectorCustomColumnValue,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

from .schemas import (
    CustomColumnCreate,
    CustomColumnResponse,
    CustomColumnValueUpdate,
    CustomColumnValueResponse,
    CustomColumnsWithValuesResponse,
)

router = APIRouter()


@router.get(
    "/custom-columns",
    response_model=CustomColumnsWithValuesResponse,
    tags=["Lead Prospector - Custom Columns"],
)
async def get_custom_columns(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all custom columns with their values for the current user's organization.

    Returns a list of all custom columns defined for the organization,
    along with all values associated with each column across all prospects.
    Columns are ordered by their display_order field.

    Returns:
        CustomColumnsWithValuesResponse: List of custom columns with their values.
    """
    # Get all custom columns for the organization, ordered by display_order
    col_q = db.query(ProspectorCustomColumn).filter(
        ProspectorCustomColumn.user_id == current_user.id
    )
    col_q = apply_org_filter(col_q, ProspectorCustomColumn, ctx.org_id)
    columns = col_q.order_by(ProspectorCustomColumn.display_order.asc()).all()

    # Build response with values for each column
    columns_with_values = []
    for column in columns:
        # Get all values for this column
        values = (
            db.query(ProspectorCustomColumnValue)
            .filter(ProspectorCustomColumnValue.column_id == column.id)
            .all()
        )

        # Build values dict mapping prospect_id to value
        values_dict = {str(v.prospect_id): v.value for v in values}

        columns_with_values.append(
            {
                "id": column.id,
                "name": column.name,
                "column_type": column.column_type,
                "display_order": column.display_order,
                "created_at": column.created_at,
                "values": values_dict,
            }
        )

    return CustomColumnsWithValuesResponse(columns=columns_with_values)


@router.post(
    "/custom-columns",
    response_model=CustomColumnResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Lead Prospector - Custom Columns"],
)
async def create_custom_column(
    column_data: CustomColumnCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Create a new custom column for the current user's organization.

    Creates a custom column that can be used to store additional data
    for prospects. Column names must be unique within an organization.
    The new column is automatically assigned the next available display_order.

    Args:
        column_data: The custom column creation data including name and type.

    Returns:
        CustomColumnResponse: The newly created custom column.

    Raises:
        HTTPException: 400 if a column with the same name already exists.
    """
    # Check for duplicate column name within the organization
    existing_column = (
        db.query(ProspectorCustomColumn)
        .filter(
            ProspectorCustomColumn.user_id == current_user.id,
            func.lower(ProspectorCustomColumn.name) == func.lower(column_data.name),
        )
        .first()
    )

    if existing_column:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A custom column with the name '{column_data.name}' already exists.",
        )

    # Get the next display_order value
    max_order = (
        db.query(func.max(ProspectorCustomColumn.display_order))
        .filter(ProspectorCustomColumn.user_id == current_user.id)
        .scalar()
    )
    next_order = (max_order or 0) + 1

    # Create the new custom column
    new_column = ProspectorCustomColumn(
        user_id=current_user.id,
        organization_id=ctx.org_id,
        name=column_data.name,
        column_type=column_data.column_type,
        display_order=next_order,
    )

    db.add(new_column)
    db.commit()
    db.refresh(new_column)

    return CustomColumnResponse(
        id=new_column.id,
        name=new_column.name,
        column_type=new_column.column_type,
        display_order=new_column.display_order,
        created_at=new_column.created_at,
    )


@router.delete(
    "/custom-columns/{column_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Lead Prospector - Custom Columns"],
)
async def delete_custom_column(
    column_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Delete a custom column and all its associated values.

    Permanently removes the custom column and all values stored for it
    across all prospects. This action cannot be undone.

    Args:
        column_id: The ID of the custom column to delete.

    Raises:
        HTTPException: 404 if the column is not found or doesn't belong
                       to the user's organization.
    """
    # Find the column and verify it belongs to the user's organization
    column = (
        db.query(ProspectorCustomColumn)
        .filter(
            ProspectorCustomColumn.id == column_id,
            ProspectorCustomColumn.user_id == current_user.id,
        )
        .first()
    )

    if not column:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Custom column not found.",
        )

    # Delete all values associated with this column first
    db.query(ProspectorCustomColumnValue).filter(
        ProspectorCustomColumnValue.column_id == column_id
    ).delete()

    # Delete the column
    db.delete(column)
    db.commit()

    return None


@router.put(
    "/custom-columns/{column_id}/value",
    response_model=CustomColumnValueResponse,
    tags=["Lead Prospector - Custom Columns"],
)
async def update_custom_column_value(
    column_id: int,
    value_data: CustomColumnValueUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Update or create a custom column value for a specific prospect.

    Uses upsert logic: if a value already exists for the column/prospect
    combination, it will be updated. Otherwise, a new value will be created.
    If the value is set to None or empty string, the existing value will be deleted.

    Args:
        column_id: The ID of the custom column.
        value_data: The value update data including prospect_id and value.

    Returns:
        CustomColumnValueResponse: The updated or created value.

    Raises:
        HTTPException: 404 if the column or prospect is not found,
                       or doesn't belong to the user's organization.
    """
    # Verify the column exists and belongs to the user's organization
    column = (
        db.query(ProspectorCustomColumn)
        .filter(
            ProspectorCustomColumn.id == column_id,
            ProspectorCustomColumn.user_id == current_user.id,
        )
        .first()
    )

    if not column:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Custom column not found.",
        )

    # Verify the prospect exists and belongs to the user's organization
    prospect = (
        db.query(Prospect)
        .filter(
            Prospect.id == value_data.prospect_id,
            Prospect.user_id == current_user.id,
        )
        .first()
    )

    if not prospect:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prospect not found.",
        )

    # Check if a value already exists for this column/prospect combination
    existing_value = (
        db.query(ProspectorCustomColumnValue)
        .filter(
            ProspectorCustomColumnValue.column_id == column_id,
            ProspectorCustomColumnValue.prospect_id == value_data.prospect_id,
        )
        .first()
    )

    # Handle empty value - delete the existing record if present
    if value_data.value is None or value_data.value == "":
        if existing_value:
            db.delete(existing_value)
            db.commit()
        return CustomColumnValueResponse(
            column_id=column_id,
            prospect_id=value_data.prospect_id,
            value=None,
        )

    # Upsert logic: update existing or create new
    if existing_value:
        existing_value.value = value_data.value
        db.commit()
        db.refresh(existing_value)
        return CustomColumnValueResponse(
            column_id=existing_value.column_id,
            prospect_id=existing_value.prospect_id,
            value=existing_value.value,
        )
    else:
        new_value = ProspectorCustomColumnValue(
            column_id=column_id,
            prospect_id=value_data.prospect_id,
            value=value_data.value,
        )
        db.add(new_value)
        db.commit()
        db.refresh(new_value)
        return CustomColumnValueResponse(
            column_id=new_value.column_id,
            prospect_id=new_value.prospect_id,
            value=new_value.value,
        )
