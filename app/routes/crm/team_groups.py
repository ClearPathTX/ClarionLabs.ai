"""
CRM Team Groups API — CRUD for @mention groups (@Closers, @Clinical, @Billing).

Admin-only create/update/delete; all org members can list groups.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, require_role
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User, CRMTeamGroup, CRMTeamGroupMember, OrganizationMember,
)
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE


router = APIRouter(tags=["CRM - Team Groups"])


# =============================================================================
# SCHEMAS
# =============================================================================

class TeamGroupCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None


class TeamGroupUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class TeamGroupMemberAdd(BaseModel):
    user_ids: List[int] = Field(..., min_length=1)


class MemberResponse(BaseModel):
    user_id: int
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    added_at: datetime

    model_config = {"from_attributes": True}


class TeamGroupResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_active: bool
    member_count: int = 0
    created_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TeamGroupMembersAddResponse(BaseModel):
    added: int
    skipped_invalid: int
    skipped_duplicate: int


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/team-groups", response_model=List[TeamGroupResponse])
async def list_team_groups(
    include_inactive: bool = Query(False),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List all team groups for the org."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    query = db.query(CRMTeamGroup).filter(CRMTeamGroup.organization_id == org_id)
    if not include_inactive:
        query = query.filter(CRMTeamGroup.is_active == True)

    groups = query.order_by(CRMTeamGroup.name).all()

    return [
        TeamGroupResponse(
            id=g.id,
            name=g.name,
            description=g.description,
            is_active=g.is_active,
            member_count=len(g.members),
            created_by_user_id=g.created_by_user_id,
            created_at=g.created_at,
            updated_at=g.updated_at,
        )
        for g in groups
    ]


@router.post("/team-groups", response_model=TeamGroupResponse, status_code=201)
async def create_team_group(
    request: Request,
    data: TeamGroupCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a new team group (admin only)."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")
    require_role(user, org_id, app_db, min_role="admin", capability="crm.team_group.manage")

    # Check name uniqueness
    existing = db.query(CRMTeamGroup).filter(
        CRMTeamGroup.organization_id == org_id,
        CRMTeamGroup.name == data.name,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Group '{data.name}' already exists")

    group = CRMTeamGroup(
        organization_id=org_id,
        name=data.name,
        description=data.description,
        created_by_user_id=user.id if user else None,
    )
    db.add(group)
    db.commit()
    db.refresh(group)

    log_audit(db, org_id, user.id if user else None, ACTION_CREATE, "crm_team_group",
              resource_id=str(group.id), ip_address=get_client_ip(request))

    return TeamGroupResponse(
        id=group.id, name=group.name, description=group.description,
        is_active=group.is_active, member_count=0,
        created_by_user_id=group.created_by_user_id,
        created_at=group.created_at, updated_at=group.updated_at,
    )


@router.patch("/team-groups/{group_id}", response_model=TeamGroupResponse)
async def update_team_group(
    request: Request,
    group_id: int = Path(...),
    data: TeamGroupUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Update a team group (admin only)."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")
    require_role(user, org_id, app_db, min_role="admin", capability="crm.team_group.manage")

    group = db.query(CRMTeamGroup).filter(
        CRMTeamGroup.id == group_id,
        CRMTeamGroup.organization_id == org_id,
    ).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    payload = data.model_dump(exclude_unset=True)

    # Check name uniqueness if renaming
    if "name" in payload and payload["name"] != group.name:
        dup = db.query(CRMTeamGroup).filter(
            CRMTeamGroup.organization_id == org_id,
            CRMTeamGroup.name == payload["name"],
            CRMTeamGroup.id != group_id,
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"Group '{payload['name']}' already exists")

    for k, v in payload.items():
        setattr(group, k, v)

    log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "crm_team_group",
              resource_id=str(group_id), ip_address=get_client_ip(request))

    db.commit()
    db.refresh(group)

    return TeamGroupResponse(
        id=group.id, name=group.name, description=group.description,
        is_active=group.is_active, member_count=len(group.members),
        created_by_user_id=group.created_by_user_id,
        created_at=group.created_at, updated_at=group.updated_at,
    )


@router.delete("/team-groups/{group_id}", status_code=204)
async def delete_team_group(
    request: Request,
    group_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Deactivate a team group (admin only). Does not delete — sets is_active=False."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")
    require_role(user, org_id, app_db, min_role="admin", capability="crm.team_group.manage")

    group = db.query(CRMTeamGroup).filter(
        CRMTeamGroup.id == group_id,
        CRMTeamGroup.organization_id == org_id,
    ).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    group.is_active = False
    db.commit()

    log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "crm_team_group",
              resource_id=str(group_id), ip_address=get_client_ip(request))


# =============================================================================
# GROUP MEMBERS
# =============================================================================

@router.get("/team-groups/{group_id}/members", response_model=List[MemberResponse])
async def list_group_members(
    group_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List members of a team group."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    group = db.query(CRMTeamGroup).filter(
        CRMTeamGroup.id == group_id,
        CRMTeamGroup.organization_id == org_id,
    ).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    members = (
        db.query(CRMTeamGroupMember)
        .filter(CRMTeamGroupMember.group_id == group_id)
        .all()
    )

    # Batch lookup users from app_db
    user_ids = [m.user_id for m in members]
    users = {}
    if user_ids:
        user_rows = app_db.query(User).filter(User.id.in_(user_ids)).all()
        users = {u.id: u for u in user_rows}

    return [
        MemberResponse(
            user_id=m.user_id,
            user_name=users[m.user_id].full_name if m.user_id in users else None,
            user_email=users[m.user_id].email if m.user_id in users else None,
            added_at=m.added_at,
        )
        for m in members
    ]


@router.post("/team-groups/{group_id}/members", response_model=TeamGroupMembersAddResponse, status_code=201)
async def add_group_members(
    request: Request,
    group_id: int = Path(...),
    data: TeamGroupMemberAdd = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Add members to a team group (admin only). Skips duplicates."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")
    require_role(user, org_id, app_db, min_role="admin", capability="crm.team_group.manage")

    group = db.query(CRMTeamGroup).filter(
        CRMTeamGroup.id == group_id,
        CRMTeamGroup.organization_id == org_id,
    ).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    # Verify all user_ids are active org members
    valid_members = app_db.query(OrganizationMember.user_id).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.user_id.in_(data.user_ids),
        OrganizationMember.status == "active",
    ).all()
    valid_ids = {m.user_id for m in valid_members}

    # Get existing members to skip duplicates
    existing = db.query(CRMTeamGroupMember.user_id).filter(
        CRMTeamGroupMember.group_id == group_id,
    ).all()
    existing_ids = {m.user_id for m in existing}

    added = 0
    for uid in valid_ids:
        if uid not in existing_ids:
            db.add(CRMTeamGroupMember(group_id=group_id, user_id=uid))
            added += 1

    if added:
        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "crm_team_group_members",
                  resource_id=str(group_id), ip_address=get_client_ip(request),
                  changes={"added_user_ids": list(valid_ids - existing_ids)})
        db.commit()

    return TeamGroupMembersAddResponse(
        added=added,
        skipped_invalid=len(data.user_ids) - len(valid_ids),
        skipped_duplicate=len(valid_ids & existing_ids),
    )


@router.delete("/team-groups/{group_id}/members/{member_user_id}", status_code=204)
async def remove_group_member(
    request: Request,
    group_id: int = Path(...),
    member_user_id: int = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Remove a member from a team group (admin only)."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")
    require_role(user, org_id, app_db, min_role="admin", capability="crm.team_group.manage")

    membership = db.query(CRMTeamGroupMember).filter(
        CRMTeamGroupMember.group_id == group_id,
        CRMTeamGroupMember.user_id == member_user_id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Member not found in group")

    db.delete(membership)
    db.commit()
