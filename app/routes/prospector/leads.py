"""
Lead Prospector - Leads Management Endpoints

This module provides endpoints for managing prospector leads including:
- Toggling saved status for prospects
- Getting saved/bookmarked prospects
- My Leads with filtering, sorting, and pagination
- Bulk operations (status update, delete, export)
- Duplicate checking
"""

import csv
import io
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, and_, func, desc, asc
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    Prospect,
    ProspectorSearch,
    ProspectorFolderAssignment,
    ProspectorCustomColumn,
    ProspectorCustomColumnValue,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from .schemas import (
    ToggleSavedRequest,
    ToggleSavedResponse,
    MyLeadsRequest,
    MyLeadsResponse,
    BulkStatusUpdateRequest,
    BulkStatusUpdateResponse,
    BulkDeleteRequest,
    BulkDeleteResponse,
    BulkExportRequest,
    DuplicateCheckRequest,
    DuplicateMatch,
    DuplicateCheckResponse,
    ProspectResponse,
)

router = APIRouter(tags=["Lead Prospector - Leads"])


@router.post("/toggle-saved", response_model=ToggleSavedResponse)
async def toggle_saved_prospect(
    request: ToggleSavedRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Toggle the saved/bookmarked status for a prospect.

    This endpoint allows users to save or unsave prospects for later review.
    The saved status is tracked per user.
    """
    # Find the prospect - must be owned by or accessible to the user
    toggle_q = db.query(Prospect).filter(
        Prospect.id == request.prospect_id,
        Prospect.user_id == current_user.id
    )
    toggle_q = apply_org_filter(toggle_q, Prospect, ctx.org_id)
    prospect = toggle_q.first()

    if not prospect:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prospect not found"
        )

    # Toggle the saved status
    prospect.is_saved = not prospect.is_saved
    prospect.saved_at = datetime.utcnow() if prospect.is_saved else None
    prospect.saved_by_user_id = current_user.id if prospect.is_saved else None

    db.commit()
    db.refresh(prospect)

    return ToggleSavedResponse(
        success=True,
        prospect_id=prospect.id,
        is_saved=prospect.is_saved,
        message=f"Prospect {'saved' if prospect.is_saved else 'unsaved'} successfully"
    )


@router.get("/saved-prospects", response_model=list[ProspectResponse])
async def get_saved_prospects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all saved/bookmarked prospects for the current user.

    Returns prospects that have been saved by the user, ordered by
    the date they were saved (most recent first).
    """
    saved_q = db.query(Prospect).filter(
        Prospect.is_saved == True,
        or_(
            Prospect.saved_by_user_id == current_user.id,
            and_(
                Prospect.user_id == current_user.id,
                Prospect.user_id == current_user.id
            )
        )
    )
    saved_q = apply_org_filter(saved_q, Prospect, ctx.org_id)
    prospects = saved_q.order_by(desc(Prospect.saved_at)).all()

    return [ProspectResponse.model_validate(p) for p in prospects]


@router.delete("/saved-prospects/clear")
async def clear_saved_prospects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Clear all saved prospects for the current user.

    This removes the saved status from all prospects saved by the user
    but does not delete the prospects themselves.
    """
    updated_count = db.query(Prospect).filter(
        Prospect.is_saved == True,
        Prospect.saved_by_user_id == current_user.id
    ).update({
        Prospect.is_saved: False,
        Prospect.saved_at: None,
        Prospect.saved_by_user_id: None
    }, synchronize_session=False)

    db.commit()

    return {
        "success": True,
        "cleared_count": updated_count,
        "message": f"Cleared {updated_count} saved prospects"
    }


@router.post("/my-leads", response_model=MyLeadsResponse)
async def get_my_leads(
    request: MyLeadsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get paginated My Leads with filtering, sorting, and search.

    Supports filtering by:
    - Status (new, contacted, qualified, converted, etc.)
    - Folder assignment
    - Search term (searches name, email, company, phone)
    - Date range (created_at)
    - Tags

    Supports sorting by any field with ascending/descending order.
    """
    # Base query - get prospects owned by or accessible to the user
    query = db.query(Prospect).filter(
        or_(
            Prospect.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    )
    query = apply_org_filter(query, Prospect, ctx.org_id)

    # Apply filters
    if request.status:
        query = query.filter(Prospect.status == request.status)

    if request.statuses and len(request.statuses) > 0:
        query = query.filter(Prospect.status.in_(request.statuses))

    if request.folder_id:
        query = query.join(
            ProspectorFolderAssignment,
            ProspectorFolderAssignment.prospect_id == Prospect.id
        ).filter(ProspectorFolderAssignment.folder_id == request.folder_id)

    if request.search:
        search_term = f"%{request.search}%"
        query = query.filter(
            or_(
                Prospect.first_name.ilike(search_term),
                Prospect.last_name.ilike(search_term),
                Prospect.email.ilike(search_term),
                Prospect.company.ilike(search_term),
                Prospect.phone.ilike(search_term),
                Prospect.title.ilike(search_term),
            )
        )

    if request.date_from:
        query = query.filter(Prospect.created_at >= request.date_from)

    if request.date_to:
        query = query.filter(Prospect.created_at <= request.date_to)

    if request.tags and len(request.tags) > 0:
        # Filter by tags (assuming tags is a JSON array field)
        for tag in request.tags:
            query = query.filter(Prospect.tags.contains([tag]))

    if request.is_saved is not None:
        query = query.filter(Prospect.is_saved == request.is_saved)

    if request.search_id:
        query = query.filter(Prospect.search_id == request.search_id)

    # Get total count before pagination
    total_count = query.count()

    # Apply sorting
    sort_field = request.sort_by or "created_at"
    sort_order = request.sort_order or "desc"

    # Map sort field to actual column
    sort_column_map = {
        "created_at": Prospect.created_at,
        "updated_at": Prospect.updated_at,
        "first_name": Prospect.first_name,
        "last_name": Prospect.last_name,
        "email": Prospect.email,
        "company": Prospect.company,
        "title": Prospect.title,
        "status": Prospect.status,
        "saved_at": Prospect.saved_at,
    }

    sort_column = sort_column_map.get(sort_field, Prospect.created_at)

    if sort_order.lower() == "asc":
        query = query.order_by(asc(sort_column))
    else:
        query = query.order_by(desc(sort_column))

    # Apply pagination
    page = request.page or 1
    page_size = request.page_size or 25
    offset = (page - 1) * page_size

    prospects = query.offset(offset).limit(page_size).all()

    # Calculate pagination metadata
    total_pages = (total_count + page_size - 1) // page_size
    has_next = page < total_pages
    has_previous = page > 1

    return MyLeadsResponse(
        leads=[ProspectResponse.model_validate(p) for p in prospects],
        total_count=total_count,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        has_next=has_next,
        has_previous=has_previous
    )


@router.post("/leads/bulk-status", response_model=BulkStatusUpdateResponse)
async def bulk_update_lead_status(
    request: BulkStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Bulk update the status of multiple leads.

    Allows updating the status of multiple prospects at once.
    Only updates prospects owned by or accessible to the current user.
    """
    if not request.prospect_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No prospect IDs provided"
        )

    # Update prospects
    updated_count = db.query(Prospect).filter(
        Prospect.id.in_(request.prospect_ids),
        or_(
            Prospect.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    ).update({
        Prospect.status: request.status,
        Prospect.updated_at: datetime.utcnow()
    }, synchronize_session=False)

    db.commit()

    failed_ids = []
    if updated_count < len(request.prospect_ids):
        # Find which IDs were not updated
        updated_prospects = db.query(Prospect.id).filter(
            Prospect.id.in_(request.prospect_ids),
            Prospect.status == request.status
        ).all()
        updated_ids = {p.id for p in updated_prospects}
        failed_ids = [pid for pid in request.prospect_ids if pid not in updated_ids]

    return BulkStatusUpdateResponse(
        success=True,
        updated_count=updated_count,
        failed_ids=failed_ids,
        message=f"Updated {updated_count} of {len(request.prospect_ids)} prospects"
    )


@router.post("/leads/bulk-delete", response_model=BulkDeleteResponse)
async def bulk_delete_leads(
    request: BulkDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Bulk delete or unsave multiple leads.

    If soft_delete is True (default), only removes the saved status.
    If soft_delete is False, permanently deletes the prospects.
    Only affects prospects owned by the current user.
    """
    if not request.prospect_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No prospect IDs provided"
        )

    # Get prospects to delete/unsave
    prospects_query = db.query(Prospect).filter(
        Prospect.id.in_(request.prospect_ids),
        or_(
            Prospect.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    )

    if request.soft_delete:
        # Soft delete - just unsave the prospects
        deleted_count = prospects_query.update({
            Prospect.is_saved: False,
            Prospect.saved_at: None,
            Prospect.saved_by_user_id: None,
            Prospect.updated_at: datetime.utcnow()
        }, synchronize_session=False)
    else:
        # Hard delete - use subquery to keep IDs in database
        id_subquery = db.query(Prospect.id).filter(
            Prospect.id.in_(request.prospect_ids),
            Prospect.user_id == current_user.id
        )

        # Delete folder assignments
        db.query(ProspectorFolderAssignment).filter(
            ProspectorFolderAssignment.prospect_id.in_(id_subquery)
        ).delete(synchronize_session=False)

        # Delete custom column values
        db.query(ProspectorCustomColumnValue).filter(
            ProspectorCustomColumnValue.prospect_id.in_(id_subquery)
        ).delete(synchronize_session=False)

        # Delete the prospects
        deleted_count = db.query(Prospect).filter(
            Prospect.id.in_(id_subquery)
        ).delete(synchronize_session=False)

    db.commit()

    failed_ids = []
    if deleted_count < len(request.prospect_ids):
        failed_ids = [
            pid for pid in request.prospect_ids
            if pid not in request.prospect_ids[:deleted_count]
        ]

    return BulkDeleteResponse(
        success=True,
        deleted_count=deleted_count,
        failed_ids=failed_ids,
        message=f"{'Unsaved' if request.soft_delete else 'Deleted'} {deleted_count} prospects"
    )


@router.post("/leads/bulk-export")
async def bulk_export_leads(
    request: BulkExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Export leads to CSV format.

    Exports selected prospects or all prospects matching filters to CSV.
    Returns a streaming CSV file download.
    """
    # Build query
    query = db.query(Prospect).filter(
        or_(
            Prospect.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    )
    query = apply_org_filter(query, Prospect, ctx.org_id)

    # Filter by specific IDs if provided
    if request.prospect_ids and len(request.prospect_ids) > 0:
        query = query.filter(Prospect.id.in_(request.prospect_ids))

    # Apply additional filters
    if request.status:
        query = query.filter(Prospect.status == request.status)

    if request.folder_id:
        query = query.join(
            ProspectorFolderAssignment,
            ProspectorFolderAssignment.prospect_id == Prospect.id
        ).filter(ProspectorFolderAssignment.folder_id == request.folder_id)

    if request.is_saved is not None:
        query = query.filter(Prospect.is_saved == request.is_saved)

    if request.search_id:
        query = query.filter(Prospect.search_id == request.search_id)

    prospects = query.all()

    if not prospects:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No prospects found to export"
        )

    # Define CSV columns
    default_columns = [
        "id", "first_name", "last_name", "email", "phone",
        "company", "title", "location", "status", "tags",
        "linkedin_url", "created_at", "updated_at"
    ]

    columns = request.columns if request.columns else default_columns

    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)

    # Write header
    writer.writerow(columns)

    # Write data rows
    for prospect in prospects:
        row = []
        for col in columns:
            value = getattr(prospect, col, "")
            if isinstance(value, datetime):
                value = value.isoformat()
            elif isinstance(value, list):
                value = ", ".join(str(v) for v in value)
            elif value is None:
                value = ""
            row.append(str(value))
        writer.writerow(row)

    # Prepare response
    output.seek(0)

    filename = f"leads_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Content-Type": "text/csv"
        }
    )


@router.post("/leads/check-duplicates", response_model=DuplicateCheckResponse)
async def check_duplicates(
    request: DuplicateCheckRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Check for duplicate leads based on email, phone, or LinkedIn URL.

    Returns a list of potential duplicate matches with confidence scores.
    Useful before importing or saving new prospects to avoid duplicates.
    """
    duplicates: list[DuplicateMatch] = []

    # Base query for existing prospects
    base_query = db.query(Prospect).filter(
        or_(
            Prospect.user_id == current_user.id,
            Prospect.user_id == current_user.id
        )
    )
    base_query = apply_org_filter(base_query, Prospect, ctx.org_id)

    # Check by email (highest confidence)
    if request.email:
        email_matches = base_query.filter(
            func.lower(Prospect.email) == func.lower(request.email)
        ).all()

        for match in email_matches:
            duplicates.append(DuplicateMatch(
                prospect_id=match.id,
                match_field="email",
                match_value=match.email,
                confidence=1.0,
                prospect=ProspectResponse.model_validate(match)
            ))

    # Check by phone (high confidence)
    if request.phone:
        # Normalize phone for comparison (remove non-digits)
        normalized_phone = "".join(filter(str.isdigit, request.phone))
        if len(normalized_phone) >= 10:
            phone_matches = base_query.filter(
                or_(
                    Prospect.phone.contains(normalized_phone[-10:]),
                    Prospect.phone == request.phone
                )
            ).all()

            for match in phone_matches:
                # Avoid adding duplicates if already matched by email
                if not any(d.prospect_id == match.id for d in duplicates):
                    duplicates.append(DuplicateMatch(
                        prospect_id=match.id,
                        match_field="phone",
                        match_value=match.phone,
                        confidence=0.9,
                        prospect=ProspectResponse.model_validate(match)
                    ))

    # Check by LinkedIn URL (high confidence)
    if request.linkedin_url:
        linkedin_matches = base_query.filter(
            func.lower(Prospect.linkedin_url) == func.lower(request.linkedin_url)
        ).all()

        for match in linkedin_matches:
            if not any(d.prospect_id == match.id for d in duplicates):
                duplicates.append(DuplicateMatch(
                    prospect_id=match.id,
                    match_field="linkedin_url",
                    match_value=match.linkedin_url,
                    confidence=0.95,
                    prospect=ProspectResponse.model_validate(match)
                ))

    # Check by name + company (medium confidence)
    if request.first_name and request.last_name and request.company:
        name_company_matches = base_query.filter(
            and_(
                func.lower(Prospect.first_name) == func.lower(request.first_name),
                func.lower(Prospect.last_name) == func.lower(request.last_name),
                func.lower(Prospect.company) == func.lower(request.company)
            )
        ).all()

        for match in name_company_matches:
            if not any(d.prospect_id == match.id for d in duplicates):
                duplicates.append(DuplicateMatch(
                    prospect_id=match.id,
                    match_field="name_company",
                    match_value=f"{match.first_name} {match.last_name} at {match.company}",
                    confidence=0.7,
                    prospect=ProspectResponse.model_validate(match)
                ))

    # Sort by confidence (highest first)
    duplicates.sort(key=lambda x: x.confidence, reverse=True)

    return DuplicateCheckResponse(
        has_duplicates=len(duplicates) > 0,
        duplicate_count=len(duplicates),
        matches=duplicates
    )
