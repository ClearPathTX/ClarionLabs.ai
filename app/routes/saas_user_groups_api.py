"""
Organization User Groups API

Org-scoped named user groups. Admins and owners create and manage groups
and their memberships; any authenticated org member can list the groups
they belong to.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    OrganizationMember,
    OrganizationUserGroup,
    OrganizationUserGroupMember,
)
from app.core.tenant import TenantContext, get_tenant_context, require_access
from app.core.feature_gate import require_admin_role
from app.services.audit_service import (
    log_audit,
    get_client_ip,
    ACTION_CREATE,
    ACTION_UPDATE,
    ACTION_DELETE,
)

router = APIRouter(prefix="/saas/user-groups", tags=["SaaS User Groups"])


# =============================================================================
# Pydantic Models
# =============================================================================

class UserGroupCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None


class UserGroupUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = None


class UserGroupMemberAdd(BaseModel):
    user_id: int


def _serialize_group(group: OrganizationUserGroup, member_count: int) -> dict:
    return {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "member_count": member_count,
        "created_by_user_id": group.created_by_user_id,
        "created_at": group.created_at.isoformat() if group.created_at else None,
        "updated_at": group.updated_at.isoformat() if group.updated_at else None,
    }


def _serialize_member(member: OrganizationUserGroupMember) -> dict:
    user = member.user
    return {
        "id": member.id,
        "user_id": member.user_id,
        "email": user.email if user else None,
        "full_name": user.full_name if user else None,
        "added_at": member.added_at.isoformat() if member.added_at else None,
    }


def _get_group_or_404(db: Session, org_id: str, group_id: str) -> OrganizationUserGroup:
    group = (
        db.query(OrganizationUserGroup)
        .filter(
            OrganizationUserGroup.id == group_id,
            OrganizationUserGroup.organization_id == org_id,
        )
        .first()
    )
    if not group:
        raise HTTPException(status_code=404, detail="User group not found")
    return group


# =============================================================================
# Admin-only: Manage groups
# =============================================================================

@router.get("/")
async def list_user_groups(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """List all user groups in the organization with member counts."""
    groups = (
        db.query(OrganizationUserGroup)
        .filter(OrganizationUserGroup.organization_id == ctx.org_id)
        .order_by(OrganizationUserGroup.name.asc())
        .all()
    )
    count_rows = (
        db.query(
            OrganizationUserGroupMember.group_id,
            func.count(OrganizationUserGroupMember.id),
        )
        .filter(OrganizationUserGroupMember.organization_id == ctx.org_id)
        .group_by(OrganizationUserGroupMember.group_id)
        .all()
    )
    count_map = {row[0]: row[1] for row in count_rows}

    return {
        "groups": [_serialize_group(g, count_map.get(g.id, 0)) for g in groups],
    }


@router.post(
    "/",
    dependencies=[Depends(require_access("banner_only"))],
)
async def create_user_group(
    payload: UserGroupCreate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Create a new user group."""
    existing = (
        db.query(OrganizationUserGroup)
        .filter(
            OrganizationUserGroup.organization_id == ctx.org_id,
            OrganizationUserGroup.name == payload.name,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="A group with that name already exists")

    group = OrganizationUserGroup(
        organization_id=ctx.org_id,
        name=payload.name,
        description=payload.description,
        created_by_user_id=ctx.user.id,
    )
    db.add(group)
    db.flush()

    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_CREATE, "user_group",
        resource_id=group.id,
        ip_address=get_client_ip(http_request),
        changes={"name": group.name},
    )
    db.commit()
    db.refresh(group)

    return _serialize_group(group, 0)


@router.put(
    "/{group_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_user_group(
    group_id: str,
    payload: UserGroupUpdate,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Rename a group or update its description."""
    group = _get_group_or_404(db, ctx.org_id, group_id)

    if payload.name is not None and payload.name != group.name:
        conflict = (
            db.query(OrganizationUserGroup)
            .filter(
                OrganizationUserGroup.organization_id == ctx.org_id,
                OrganizationUserGroup.name == payload.name,
                OrganizationUserGroup.id != group.id,
            )
            .first()
        )
        if conflict:
            raise HTTPException(status_code=409, detail="A group with that name already exists")
        group.name = payload.name

    if payload.description is not None:
        group.description = payload.description

    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "user_group",
        resource_id=group.id,
        ip_address=get_client_ip(http_request),
        changes={"name": group.name},
    )
    db.commit()
    db.refresh(group)

    member_count = (
        db.query(OrganizationUserGroupMember)
        .filter(OrganizationUserGroupMember.group_id == group.id)
        .count()
    )
    return _serialize_group(group, member_count)


@router.delete(
    "/{group_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def delete_user_group(
    group_id: str,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Delete a user group. Memberships cascade."""
    group = _get_group_or_404(db, ctx.org_id, group_id)
    removed_name = group.name

    db.delete(group)
    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_DELETE, "user_group",
        resource_id=group_id,
        ip_address=get_client_ip(http_request),
        changes={"name": removed_name},
    )
    db.commit()
    return {"status": "deleted", "id": group_id}


# =============================================================================
# Admin-only: Manage memberships
# =============================================================================

@router.get("/{group_id}/members")
async def list_group_members(
    group_id: str,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """List members of a group."""
    _get_group_or_404(db, ctx.org_id, group_id)

    members = (
        db.query(OrganizationUserGroupMember)
        .options(joinedload(OrganizationUserGroupMember.user))
        .filter(OrganizationUserGroupMember.group_id == group_id)
        .order_by(OrganizationUserGroupMember.added_at.asc())
        .all()
    )
    return {"members": [_serialize_member(m) for m in members]}


@router.post(
    "/{group_id}/members",
    dependencies=[Depends(require_access("banner_only"))],
)
async def add_group_member(
    group_id: str,
    payload: UserGroupMemberAdd,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Add a user (who must be an org member) to a group."""
    group = _get_group_or_404(db, ctx.org_id, group_id)

    # User must be an active member of this org
    org_membership = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == ctx.org_id,
            OrganizationMember.user_id == payload.user_id,
            OrganizationMember.status == 'active',
        )
        .first()
    )
    if not org_membership:
        raise HTTPException(status_code=404, detail="User is not a member of this organization")

    existing = (
        db.query(OrganizationUserGroupMember)
        .filter(
            OrganizationUserGroupMember.group_id == group.id,
            OrganizationUserGroupMember.user_id == payload.user_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="User is already in this group")

    membership = OrganizationUserGroupMember(
        organization_id=ctx.org_id,
        group_id=group.id,
        user_id=payload.user_id,
        added_by_user_id=ctx.user.id,
    )
    db.add(membership)
    db.flush()

    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_CREATE, "user_group_member",
        resource_id=membership.id,
        ip_address=get_client_ip(http_request),
        changes={"group_id": group.id, "user_id": payload.user_id},
    )
    db.commit()
    db.refresh(membership)

    return _serialize_member(membership)


@router.delete(
    "/{group_id}/members/{user_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def remove_group_member(
    group_id: str,
    user_id: int,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Remove a user from a group."""
    _get_group_or_404(db, ctx.org_id, group_id)

    membership = (
        db.query(OrganizationUserGroupMember)
        .filter(
            OrganizationUserGroupMember.group_id == group_id,
            OrganizationUserGroupMember.user_id == user_id,
        )
        .first()
    )
    if not membership:
        raise HTTPException(status_code=404, detail="Membership not found")

    membership_id = membership.id
    db.delete(membership)
    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_DELETE, "user_group_member",
        resource_id=membership_id,
        ip_address=get_client_ip(http_request),
        changes={"group_id": group_id, "user_id": user_id},
    )
    db.commit()
    return {"status": "removed"}


# =============================================================================
# Any authenticated member: view own groups
# =============================================================================

@router.get("/me")
async def list_my_groups(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List groups the current user belongs to, with each group's members."""
    rows = (
        db.query(OrganizationUserGroup, OrganizationUserGroupMember.added_at)
        .join(
            OrganizationUserGroupMember,
            OrganizationUserGroupMember.group_id == OrganizationUserGroup.id,
        )
        .filter(
            OrganizationUserGroup.organization_id == ctx.org_id,
            OrganizationUserGroupMember.user_id == ctx.user.id,
        )
        .order_by(OrganizationUserGroup.name.asc())
        .all()
    )

    group_ids = [group.id for group, _ in rows]
    members_by_group: dict[str, list[dict]] = {}
    if group_ids:
        all_members = (
            db.query(OrganizationUserGroupMember)
            .options(joinedload(OrganizationUserGroupMember.user))
            .filter(OrganizationUserGroupMember.group_id.in_(group_ids))
            .order_by(OrganizationUserGroupMember.added_at.asc())
            .all()
        )
        for m in all_members:
            members_by_group.setdefault(m.group_id, []).append(_serialize_member(m))

    return {
        "groups": [
            {
                "id": group.id,
                "name": group.name,
                "description": group.description,
                "added_at": added_at.isoformat() if added_at else None,
                "members": members_by_group.get(group.id, []),
            }
            for group, added_at in rows
        ]
    }
