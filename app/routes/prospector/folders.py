"""
Folder management endpoints for Lead Prospector.

Provides endpoints for creating, updating, deleting, and organizing folders
that can contain prospects for better organization and workflow management.
"""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    Prospect,
    ProspectorFolder,
    ProspectorFolderAssignment,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from .helpers import FOLDER_COLORS, prospect_to_dict
from .schemas import (
    FolderCreate,
    FolderUpdate,
    FolderResponse,
    FolderWithProspectsResponse,
    FoldersListResponse,
    AssignToFolderRequest,
    RemoveFromFolderRequest,
)

router = APIRouter()


@router.get(
    "/folders",
    response_model=FoldersListResponse,
    tags=["Lead Prospector - Folders"],
)
async def list_folders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    List all folders for the current user with prospect counts.

    Returns all folders ordered by their display order, including the count
    of prospects assigned to each folder.
    """
    # Query folders with prospect counts using a subquery
    prospect_count_subq = (
        db.query(
            ProspectorFolderAssignment.folder_id,
            func.count(ProspectorFolderAssignment.prospect_id).label("count"),
        )
        .group_by(ProspectorFolderAssignment.folder_id)
        .subquery()
    )

    folders_q = (
        db.query(ProspectorFolder, func.coalesce(prospect_count_subq.c.count, 0).label("prospect_count"))
        .outerjoin(prospect_count_subq, ProspectorFolder.id == prospect_count_subq.c.folder_id)
        .filter(ProspectorFolder.user_id == current_user.id)
    )
    folders_q = apply_org_filter(folders_q, ProspectorFolder, ctx.org_id)
    folders_with_counts = folders_q.order_by(ProspectorFolder.order.asc(), ProspectorFolder.created_at.asc()).all()

    folders = []
    for folder, prospect_count in folders_with_counts:
        folders.append(
            FolderResponse(
                id=folder.id,
                name=folder.name,
                color=folder.color,
                order=folder.order,
                prospect_count=prospect_count,
                created_at=folder.created_at,
                updated_at=folder.updated_at,
            )
        )

    return FoldersListResponse(folders=folders, total=len(folders))


@router.get(
    "/folders/{folder_id}",
    response_model=FolderWithProspectsResponse,
    tags=["Lead Prospector - Folders"],
)
async def get_folder(
    folder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get a specific folder with its prospect IDs.

    Returns the folder details along with a list of all prospect IDs
    that are assigned to this folder.
    """
    folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.id == folder_id,
            ProspectorFolder.user_id == current_user.id,
        )
        .first()
    )

    if not folder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )

    # Get all prospect IDs in this folder
    prospect_ids = (
        db.query(ProspectorFolderAssignment.prospect_id)
        .filter(ProspectorFolderAssignment.folder_id == folder_id)
        .all()
    )
    prospect_ids = [pid[0] for pid in prospect_ids]

    return FolderWithProspectsResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color,
        order=folder.order,
        prospect_count=len(prospect_ids),
        prospect_ids=prospect_ids,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


@router.post(
    "/folders",
    response_model=FolderResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Lead Prospector - Folders"],
)
async def create_folder(
    folder_data: FolderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Create a new folder.

    Creates a new folder with the specified name and optional color.
    The folder will be placed at the end of the folder list by default.
    """
    # Validate color if provided
    if folder_data.color and folder_data.color not in FOLDER_COLORS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid color. Must be one of: {', '.join(FOLDER_COLORS)}",
        )

    # Check for duplicate name
    existing_folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.user_id == current_user.id,
            func.lower(ProspectorFolder.name) == func.lower(folder_data.name),
        )
        .first()
    )

    if existing_folder:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A folder with this name already exists",
        )

    # Get the next order value
    max_order = (
        db.query(func.max(ProspectorFolder.order))
        .filter(ProspectorFolder.user_id == current_user.id)
        .scalar()
    )
    next_order = (max_order or 0) + 1

    # Create the folder
    folder = ProspectorFolder(
        user_id=current_user.id,
        organization_id=ctx.org_id,
        name=folder_data.name,
        color=folder_data.color or "blue",
        order=next_order,
    )

    db.add(folder)
    db.commit()
    db.refresh(folder)

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color,
        order=folder.order,
        prospect_count=0,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


@router.put(
    "/folders/{folder_id}",
    response_model=FolderResponse,
    tags=["Lead Prospector - Folders"],
)
async def update_folder(
    folder_id: int,
    folder_data: FolderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Update a folder's name and/or color.

    Allows updating the folder name and color. If changing the name,
    validates that no other folder has the same name.
    """
    folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.id == folder_id,
            ProspectorFolder.user_id == current_user.id,
        )
        .first()
    )

    if not folder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )

    # Validate color if provided
    if folder_data.color and folder_data.color not in FOLDER_COLORS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid color. Must be one of: {', '.join(FOLDER_COLORS)}",
        )

    # Check for duplicate name if name is being changed
    if folder_data.name and folder_data.name.lower() != folder.name.lower():
        existing_folder = (
            db.query(ProspectorFolder)
            .filter(
                ProspectorFolder.user_id == current_user.id,
                ProspectorFolder.id != folder_id,
                func.lower(ProspectorFolder.name) == func.lower(folder_data.name),
            )
            .first()
        )

        if existing_folder:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A folder with this name already exists",
            )

    # Update fields
    if folder_data.name is not None:
        folder.name = folder_data.name
    if folder_data.color is not None:
        folder.color = folder_data.color
    if folder_data.order is not None:
        folder.order = folder_data.order

    db.commit()
    db.refresh(folder)

    # Get prospect count
    prospect_count = (
        db.query(func.count(ProspectorFolderAssignment.id))
        .filter(ProspectorFolderAssignment.folder_id == folder_id)
        .scalar()
    )

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        color=folder.color,
        order=folder.order,
        prospect_count=prospect_count or 0,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


@router.delete(
    "/folders/{folder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Lead Prospector - Folders"],
)
async def delete_folder(
    folder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Delete a folder.

    Deletes the folder and all its prospect assignments. The prospects
    themselves are not deleted, only the folder assignments.
    """
    folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.id == folder_id,
            ProspectorFolder.user_id == current_user.id,
        )
        .first()
    )

    if not folder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )

    # Delete all folder assignments first
    db.query(ProspectorFolderAssignment).filter(
        ProspectorFolderAssignment.folder_id == folder_id
    ).delete()

    # Delete the folder
    db.delete(folder)
    db.commit()

    return None


@router.post(
    "/folders/assign",
    response_model=dict,
    tags=["Lead Prospector - Folders"],
)
async def assign_prospects_to_folder(
    request: AssignToFolderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Assign prospects to a folder.

    Assigns one or more prospects to the specified folder. If a prospect
    is already in the folder, it will be skipped. Returns the count of
    newly assigned and already existing prospects.
    """
    # Verify folder exists and belongs to user
    folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.id == request.folder_id,
            ProspectorFolder.user_id == current_user.id,
        )
        .first()
    )

    if not folder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )

    # Verify all prospects exist and belong to user
    valid_prospect_ids = (
        db.query(Prospect.id)
        .filter(
            Prospect.id.in_(request.prospect_ids),
            Prospect.user_id == current_user.id,
        )
        .all()
    )
    valid_prospect_ids = {pid[0] for pid in valid_prospect_ids}

    invalid_ids = set(request.prospect_ids) - valid_prospect_ids
    if invalid_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid prospect IDs: {list(invalid_ids)}",
        )

    # Get existing assignments to avoid duplicates
    existing_assignments = (
        db.query(ProspectorFolderAssignment.prospect_id)
        .filter(
            ProspectorFolderAssignment.folder_id == request.folder_id,
            ProspectorFolderAssignment.prospect_id.in_(request.prospect_ids),
        )
        .all()
    )
    existing_ids = {a[0] for a in existing_assignments}

    # Create new assignments
    new_assignments = []
    for prospect_id in request.prospect_ids:
        if prospect_id not in existing_ids:
            new_assignments.append(
                ProspectorFolderAssignment(
                    folder_id=request.folder_id,
                    prospect_id=prospect_id,
                )
            )

    if new_assignments:
        db.add_all(new_assignments)
        db.commit()

    return {
        "message": "Prospects assigned to folder successfully",
        "folder_id": request.folder_id,
        "assigned_count": len(new_assignments),
        "already_in_folder_count": len(existing_ids),
        "total_requested": len(request.prospect_ids),
    }


@router.post(
    "/folders/remove",
    response_model=dict,
    tags=["Lead Prospector - Folders"],
)
async def remove_prospects_from_folder(
    request: RemoveFromFolderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Remove prospects from a folder.

    Removes one or more prospects from the specified folder. The prospects
    themselves are not deleted, only the folder assignments.
    """
    # Verify folder exists and belongs to user
    folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.id == request.folder_id,
            ProspectorFolder.user_id == current_user.id,
        )
        .first()
    )

    if not folder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )

    # Delete the assignments
    deleted_count = (
        db.query(ProspectorFolderAssignment)
        .filter(
            ProspectorFolderAssignment.folder_id == request.folder_id,
            ProspectorFolderAssignment.prospect_id.in_(request.prospect_ids),
        )
        .delete(synchronize_session=False)
    )

    db.commit()

    return {
        "message": "Prospects removed from folder successfully",
        "folder_id": request.folder_id,
        "removed_count": deleted_count,
        "total_requested": len(request.prospect_ids),
    }


@router.get(
    "/folders/{folder_id}/prospects",
    response_model=dict,
    tags=["Lead Prospector - Folders"],
)
async def get_folder_prospects(
    folder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get all prospects in a folder.

    Returns full prospect details for all prospects assigned to the
    specified folder, along with folder metadata.
    """
    # Verify folder exists and belongs to user
    folder = (
        db.query(ProspectorFolder)
        .filter(
            ProspectorFolder.id == folder_id,
            ProspectorFolder.user_id == current_user.id,
        )
        .first()
    )

    if not folder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )

    # Get all prospects in folder
    prospects = (
        db.query(Prospect)
        .join(
            ProspectorFolderAssignment,
            Prospect.id == ProspectorFolderAssignment.prospect_id,
        )
        .filter(ProspectorFolderAssignment.folder_id == folder_id)
        .all()
    )

    return {
        "folder": {
            "id": folder.id,
            "name": folder.name,
            "color": folder.color,
        },
        "prospects": [prospect_to_dict(p) for p in prospects],
        "total": len(prospects),
    }
