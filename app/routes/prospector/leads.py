"""
Lead Prospector - Leads Management Endpoints

This module provides endpoints for managing prospector leads including:
- Toggling saved status for prospects (bulk)
- Getting saved/bookmarked prospects
- My Leads with filtering, sorting, and pagination
- Bulk operations (status update, delete, export)
- Duplicate checking
"""

import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, desc, asc, or_
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    Prospect,
    ProspectorFolderAssignment,
)
from app.core.tenant import TenantContext, get_tenant_context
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

VALID_LEAD_STATUSES = ["new", "contacted", "qualified", "converted", "not_interested"]


@router.post("/toggle-saved", response_model=ToggleSavedResponse)
async def toggle_saved_prospect(
    request: ToggleSavedRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Set the saved/bookmarked status for one or more prospects.

    Accepts a list of prospect IDs and a target is_saved value.
    Only affects prospects accessible to the current user's org.
    """
    if not request.prospect_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No prospect IDs provided"
        )

    saved_at_value = datetime.utcnow() if request.is_saved else None

    updated_count = db.query(Prospect).filter(
        Prospect.id.in_(request.prospect_ids),
        Prospect.organization_id == ctx.org_id
    ).update(
        {Prospect.is_saved: request.is_saved, Prospect.saved_at: saved_at_value},
        synchronize_session=False
    )

    db.commit()

    return ToggleSavedResponse(
        success=True,
        updated_count=updated_count,
        message=f"{'Saved' if request.is_saved else 'Unsaved'} {updated_count} prospects"
    )


@router.get("/saved-prospects", response_model=list[ProspectResponse])
async def get_saved_prospects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all saved/bookmarked prospects for the current user's org.

    Returns prospects that have been saved, ordered by the date they were
    saved (most recent first).
    """
    query = db.query(Prospect).filter(
        Prospect.is_saved == True,
        Prospect.organization_id == ctx.org_id
    )
    prospects = query.order_by(desc(Prospect.saved_at)).all()

    return [ProspectResponse.model_validate(p) for p in prospects]


@router.delete("/saved-prospects/clear")
async def clear_saved_prospects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Clear all saved prospects for the current org.

    Removes the saved status from all saved prospects but does not delete them.
    """
    updated_count = db.query(Prospect).filter(
        Prospect.is_saved == True,
        Prospect.organization_id == ctx.org_id
    ).update(
        {Prospect.is_saved: False, Prospect.saved_at: None},
        synchronize_session=False
    )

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
    Get paginated My Leads with filtering and sorting.

    Supports filtering by:
    - status_filter: lead status (new, contacted, qualified, converted, not_interested)
    - website_filter: has_website, no_website, or all
    - rating_filter: rated, unrated, 4+, 3+, or all
    - folder_id: assigned folder
    - search: searches name and phone

    Supports sorting by: name, rating, lead_status, saved_at, created_at.
    """
    query = db.query(Prospect).filter(
        Prospect.organization_id == ctx.org_id
    )

    # Text search — name and phone are the real fields on this model
    if request.search:
        search_term = f"%{request.search}%"
        query = query.filter(
            or_(
                Prospect.name.ilike(search_term),
                Prospect.phone.ilike(search_term),
                Prospect.formatted_address.ilike(search_term),
            )
        )

    # Status filter
    if request.status_filter:
        query = query.filter(Prospect.lead_status == request.status_filter)

    # Website filter
    if request.website_filter == "has_website":
        query = query.filter(Prospect.has_website == True)
    elif request.website_filter == "no_website":
        query = query.filter(Prospect.has_website == False)

    # Rating filter
    if request.rating_filter == "rated":
        query = query.filter(Prospect.rating != None)
    elif request.rating_filter == "unrated":
        query = query.filter(Prospect.rating == None)
    elif request.rating_filter == "4+":
        query = query.filter(Prospect.rating >= 4.0)
    elif request.rating_filter == "3+":
        query = query.filter(Prospect.rating >= 3.0)

    # Folder filter
    if request.folder_id:
        query = query.join(
            ProspectorFolderAssignment,
            ProspectorFolderAssignment.prospect_id == Prospect.id
        ).filter(ProspectorFolderAssignment.folder_id == request.folder_id)

    # Total count before pagination
    total_count = query.count()

    # Sort
    sort_column_map = {
        "name": Prospect.name,
        "rating": Prospect.rating,
        "lead_status": Prospect.lead_status,
        "saved_at": Prospect.saved_at,
        "created_at": Prospect.created_at,
        "updated_at": Prospect.updated_at,
    }
    sort_column = sort_column_map.get(request.sort_field, Prospect.saved_at)

    if request.sort_order.lower() == "asc":
        query = query.order_by(asc(sort_column))
    else:
        query = query.order_by(desc(sort_column))

    # Pagination
    offset = (request.page - 1) * request.page_size
    prospects = query.offset(offset).limit(request.page_size).all()

    total_pages = (total_count + request.page_size - 1) // request.page_size

    return MyLeadsResponse(
        prospects=[ProspectResponse.model_validate(p) for p in prospects],
        total_count=total_count,
        page=request.page,
        page_size=request.page_size,
        total_pages=total_pages,
        has_next=request.page < total_pages,
        has_prev=request.page > 1
    )


@router.post("/leads/bulk-status", response_model=BulkStatusUpdateResponse)
async def bulk_update_lead_status(
    request: BulkStatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Bulk update the lead_status of multiple prospects.

    Only updates prospects within the current user's org.
    """
    if not request.prospect_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No prospect IDs provided"
        )

    if request.new_status not in VALID_LEAD_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status. Must be one of: {', '.join(VALID_LEAD_STATUSES)}"
        )

    updated_count = db.query(Prospect).filter(
        Prospect.id.in_(request.prospect_ids),
        Prospect.organization_id == ctx.org_id
    ).update(
        {Prospect.lead_status: request.new_status, Prospect.updated_at: datetime.utcnow()},
        synchronize_session=False
    )

    db.commit()

    return BulkStatusUpdateResponse(
        success=True,
        updated_count=updated_count,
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
    Bulk unsave (soft delete) multiple leads.

    Removes the saved status from the selected prospects but does not
    permanently delete them. Only affects prospects in the current org.
    """
    if not request.prospect_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No prospect IDs provided"
        )

    deleted_count = db.query(Prospect).filter(
        Prospect.id.in_(request.prospect_ids),
        Prospect.organization_id == ctx.org_id
    ).update(
        {
            Prospect.is_saved: False,
            Prospect.saved_at: None,
            Prospect.updated_at: datetime.utcnow()
        },
        synchronize_session=False
    )

    db.commit()

    return BulkDeleteResponse(
        success=True,
        deleted_count=deleted_count,
        message=f"Unsaved {deleted_count} prospects"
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

    Exports selected prospects (or all in org) to a downloadable CSV file.
    Columns match the actual Prospect model fields.
    """
    query = db.query(Prospect).filter(
        Prospect.organization_id == ctx.org_id
    )

    if request.prospect_ids:
        query = query.filter(Prospect.id.in_(request.prospect_ids))

    prospects = query.order_by(desc(Prospect.saved_at)).all()

    if not prospects:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No prospects found to export"
        )

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "id", "name", "phone", "formatted_address", "website", "has_website",
        "rating", "user_ratings_total", "business_status", "lead_status",
        "notes", "is_saved", "saved_at", "created_at"
    ])

    for p in prospects:
        writer.writerow([
            p.id,
            p.name or "",
            p.phone or "",
            p.formatted_address or "",
            p.website or "",
            "Yes" if p.has_website else "No",
            p.rating or "",
            p.user_ratings_total or "",
            p.business_status or "",
            p.lead_status,
            p.notes or "",
            "Yes" if p.is_saved else "No",
            p.saved_at.isoformat() if p.saved_at else "",
            p.created_at.isoformat() if p.created_at else "",
        ])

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
    Check for duplicate prospects based on phone or name.

    Returns potential duplicate matches with confidence levels.
    Useful before saving new prospects to avoid duplicates.
    """
    duplicates: list[DuplicateMatch] = []

    base_query = db.query(Prospect).filter(
        Prospect.organization_id == ctx.org_id
    )

    # Check by phone (high confidence)
    if request.phone:
        normalized_phone = "".join(filter(str.isdigit, request.phone))
        if len(normalized_phone) >= 10:
            phone_matches = base_query.filter(
                Prospect.phone.contains(normalized_phone[-10:])
            ).all()

            for match in phone_matches:
                duplicates.append(DuplicateMatch(
                    id=match.id,
                    name=match.name,
                    phone=match.phone,
                    email=None,
                    match_reason="phone",
                    confidence="high"
                ))

    # Check by name (medium confidence)
    if request.name:
        matched_ids = {d.id for d in duplicates}
        name_matches = base_query.filter(
            func.lower(Prospect.name) == func.lower(request.name)
        ).all()

        for match in name_matches:
            if match.id not in matched_ids:
                duplicates.append(DuplicateMatch(
                    id=match.id,
                    name=match.name,
                    phone=match.phone,
                    email=None,
                    match_reason="name",
                    confidence="medium"
                ))

    # Sort high before medium
    confidence_order = {"high": 0, "medium": 1, "low": 2}
    duplicates.sort(key=lambda x: confidence_order.get(x.confidence, 2))

    return DuplicateCheckResponse(
        has_duplicates=len(duplicates) > 0,
        duplicates=duplicates,
        message=f"Found {len(duplicates)} potential duplicate(s)"
    )
