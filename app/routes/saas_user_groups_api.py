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
    Capability,
    RoleCapability,
    UserGroupCapabilityOverride,
    UserCapabilityOverride,
)
from app.core.tenant import TenantContext, get_tenant_context, require_access
from app.core.capability_gate import effective_capability, baseline_capability
from app.core.feature_gate import require_admin_role
from app.services.audit_service import (
    log_audit,
    get_client_ip,
    ACTION_CREATE,
    ACTION_UPDATE,
    ACTION_DELETE,
)
from app.core.capability_catalog import (
    role_has_capability_default,
    EDITABLE_ROLES,
    ALL_ROLES_IN_MATRIX,
    CAPABILITY_KEYS,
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


# =============================================================================
# RBAC — Capability matrix
# =============================================================================
# The catalog endpoint returns capability metadata (key, label, description,
# category). The matrix endpoint returns the effective role × capability
# matrix for the requesting org, taking per-org RoleCapability overrides
# into account on top of the in-code ROLE_DEFAULTS. Per-group overrides are
# returned alongside so the UI can render "Per-group overrides" disclosures.

class RoleCapabilityToggle(BaseModel):
    allowed: bool


class GroupCapabilityOverrideUpdate(BaseModel):
    # Set `allowed` to true/false to upsert the override; set to null to
    # clear the override (revert to role default).
    allowed: Optional[bool] = None


def _serialize_capability(c: Capability) -> dict:
    return {
        "key": c.key,
        "category": c.category,
        "label": c.label,
        "description": c.description,
    }


@router.get("/capabilities/catalog")
async def get_capability_catalog(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return the capability catalog. Any authenticated org member can read it."""
    _ = ctx  # tenant required so this isn't an anonymous endpoint
    caps = db.query(Capability).order_by(Capability.category.asc(), Capability.key.asc()).all()
    return {"capabilities": [_serialize_capability(c) for c in caps]}


@router.get("/capabilities/me")
async def get_my_capabilities(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    The CURRENT user's fully-resolved effective capability set for this org.

    Any authenticated member can read their own. Resolves the complete
    precedence chain — owner → per-user override → per-group override →
    per-org role override → in-code default — so the frontend gate matches
    what the backend will actually enforce (including per-user and per-group
    grants the role matrix alone can't see).

    Returns the list of allowed capability keys (compact; the UI only needs
    to know "can I or not").
    """
    keys = [k for k in CAPABILITY_KEYS]
    allowed = [
        k for k in keys
        if effective_capability(
            user_id=ctx.user.id,
            org_id=ctx.org_id,
            role=ctx.membership.role,
            capability_key=k,
            db=db,
        )
    ]
    return {
        "role": ctx.membership.role,
        "is_owner": ctx.membership.role == "owner",
        "allowed": sorted(allowed),
    }


@router.get(
    "/capabilities/matrix",
    dependencies=[Depends(require_admin_role)],
)
async def get_capability_matrix(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Effective role × capability matrix for the requesting org plus all
    per-group overrides.

    Owner column is always true. Admin/editor/viewer cells fall back to
    `role_has_capability_default(role, key)` when no `role_capabilities`
    row exists for the org.
    """
    caps = db.query(Capability).order_by(Capability.category.asc(), Capability.key.asc()).all()

    role_rows = db.query(RoleCapability).filter(
        RoleCapability.organization_id == ctx.org_id,
    ).all()
    role_overrides: dict[tuple[str, str], bool] = {
        (r.role, r.capability_key): r.allowed for r in role_rows
    }

    matrix: dict[str, dict[str, bool]] = {}
    for role in ALL_ROLES_IN_MATRIX:
        row: dict[str, bool] = {}
        for c in caps:
            if role == "owner":
                row[c.key] = True
            elif (role, c.key) in role_overrides:
                row[c.key] = role_overrides[(role, c.key)]
            else:
                row[c.key] = role_has_capability_default(role, c.key)
        matrix[role] = row

    # Per-group overrides
    override_rows = db.query(UserGroupCapabilityOverride).filter(
        UserGroupCapabilityOverride.organization_id == ctx.org_id,
    ).all()
    overrides_by_group: dict[str, list[dict]] = {}
    for r in override_rows:
        overrides_by_group.setdefault(r.user_group_id, []).append({
            "capability_key": r.capability_key,
            "allowed": r.allowed,
        })

    return {
        "capabilities": [_serialize_capability(c) for c in caps],
        "roles": ALL_ROLES_IN_MATRIX,
        "editable_roles": EDITABLE_ROLES,
        "matrix": matrix,
        "group_overrides": overrides_by_group,
    }


@router.put("/capabilities/role/{role}/{capability_key}")
async def toggle_role_capability(
    role: str,
    capability_key: str,
    body: RoleCapabilityToggle,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Owner-only. Set the role × capability cell for this org.

    Locked-down to owner to prevent privilege escalation: an admin
    shouldn't be able to grant themselves capabilities they don't have.
    """
    if ctx.membership.role != 'owner':
        raise HTTPException(status_code=403, detail="Only the owner can edit role capabilities")
    if role not in EDITABLE_ROLES:
        raise HTTPException(status_code=400, detail=f"Role '{role}' is not editable")
    if capability_key not in CAPABILITY_KEYS:
        raise HTTPException(status_code=404, detail=f"Unknown capability '{capability_key}'")

    existing = db.query(RoleCapability).filter(
        RoleCapability.organization_id == ctx.org_id,
        RoleCapability.role == role,
        RoleCapability.capability_key == capability_key,
    ).first()

    previous = existing.allowed if existing else role_has_capability_default(role, capability_key)

    if existing:
        existing.allowed = body.allowed
    else:
        db.add(RoleCapability(
            organization_id=ctx.org_id,
            role=role,
            capability_key=capability_key,
            allowed=body.allowed,
        ))

    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_UPDATE,
        resource_type='rbac_role_capability',
        resource_id=f"{role}:{capability_key}",
        ip_address=get_client_ip(request),
        changes={
            'role': role,
            'capability_key': capability_key,
            'previous': previous,
            'new': body.allowed,
        },
    )
    db.commit()
    return {'role': role, 'capability_key': capability_key, 'allowed': body.allowed}


@router.put(
    "/{group_id}/capabilities/{capability_key}",
    dependencies=[Depends(require_admin_role)],
)
async def upsert_group_capability_override(
    group_id: str,
    capability_key: str,
    body: GroupCapabilityOverrideUpdate,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Admin+. Upsert a per-user-group override on capability X. If
    `allowed` is null, clears the override (reverts to role default).
    """
    if capability_key not in CAPABILITY_KEYS:
        raise HTTPException(status_code=404, detail=f"Unknown capability '{capability_key}'")
    _ = _get_group_or_404(db, ctx.org_id, group_id)

    existing = db.query(UserGroupCapabilityOverride).filter(
        UserGroupCapabilityOverride.organization_id == ctx.org_id,
        UserGroupCapabilityOverride.user_group_id == group_id,
        UserGroupCapabilityOverride.capability_key == capability_key,
    ).first()

    previous = existing.allowed if existing else None

    if body.allowed is None:
        if existing:
            db.delete(existing)
        action_changes = {
            'group_id': group_id,
            'capability_key': capability_key,
            'previous': previous,
            'new': None,
            'cleared': True,
        }
    elif existing:
        existing.allowed = body.allowed
        action_changes = {
            'group_id': group_id,
            'capability_key': capability_key,
            'previous': previous,
            'new': body.allowed,
        }
    else:
        db.add(UserGroupCapabilityOverride(
            organization_id=ctx.org_id,
            user_group_id=group_id,
            capability_key=capability_key,
            allowed=body.allowed,
            created_by_user_id=ctx.user.id,
        ))
        action_changes = {
            'group_id': group_id,
            'capability_key': capability_key,
            'previous': None,
            'new': body.allowed,
        }

    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_UPDATE,
        resource_type='rbac_group_capability',
        resource_id=f"{group_id}:{capability_key}",
        ip_address=get_client_ip(request),
        changes=action_changes,
    )
    db.commit()
    return {
        'group_id': group_id,
        'capability_key': capability_key,
        'allowed': body.allowed,
    }


# =============================================================================
# RBAC — Per-user capability overrides
# =============================================================================
# "Edit this person's permissions directly." Highest-precedence layer below
# owner: a per-user grant/deny wins over group + role + default. Lets an admin
# give one rep `synth_report.view` without changing their role or spinning up a
# one-member group.


class UserCapabilityOverrideUpdate(BaseModel):
    # true/false upserts a grant/deny; null clears the override (revert to the
    # user's normal role/group resolution).
    allowed: Optional[bool] = None


def _active_member_or_404(db: Session, org_id: str, user_id: int) -> OrganizationMember:
    member = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user_id,
            OrganizationMember.status == 'active',
        )
        .first()
    )
    if not member:
        raise HTTPException(status_code=404, detail="User is not an active member of this organization")
    return member


@router.get(
    "/members/{user_id}/capabilities",
    dependencies=[Depends(require_admin_role)],
)
async def get_member_capabilities(
    user_id: int,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Admin+. Return every capability for one member with: the value resolved
    WITHOUT the per-user override (the role/group baseline), the per-user
    override value if any, and the effective value. The UI renders a tri-state
    per capability (Default / Granted / Denied).
    """
    member = _active_member_or_404(db, ctx.org_id, user_id)
    caps = db.query(Capability).order_by(Capability.category.asc(), Capability.key.asc()).all()

    override_rows = (
        db.query(UserCapabilityOverride)
        .filter(
            UserCapabilityOverride.organization_id == ctx.org_id,
            UserCapabilityOverride.user_id == user_id,
        )
        .all()
    )
    overrides = {r.capability_key: r.allowed for r in override_rows}

    items = []
    for c in caps:
        override_val = overrides.get(c.key)  # None | True | False
        baseline = baseline_capability(
            user_id=user_id,
            org_id=ctx.org_id,
            role=member.role,
            capability_key=c.key,
            db=db,
        )
        effective = baseline if override_val is None else override_val
        items.append({
            "key": c.key,
            "category": c.category,
            "label": c.label,
            "description": c.description,
            "baseline": baseline,            # role/group default
            "override": override_val,        # None = no per-user override
            "effective": effective,
        })

    return {
        "user_id": user_id,
        "role": member.role,
        "is_owner": member.role == 'owner',
        "capabilities": items,
    }


@router.put(
    "/members/{user_id}/capabilities/{capability_key}",
    dependencies=[Depends(require_admin_role)],
)
async def upsert_user_capability_override(
    user_id: int,
    capability_key: str,
    body: UserCapabilityOverrideUpdate,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Admin+. Upsert a per-user override on capability X. `allowed=null` clears
    it. Owner members can't be edited (they implicitly have everything).

    Anti-escalation: the editor can only GRANT a capability they themselves
    hold (mirrors the owner-only guard on role toggles) — an admin shouldn't
    hand out access they don't have.
    """
    if capability_key not in CAPABILITY_KEYS:
        raise HTTPException(status_code=404, detail=f"Unknown capability '{capability_key}'")
    member = _active_member_or_404(db, ctx.org_id, user_id)
    if member.role == 'owner':
        raise HTTPException(status_code=400, detail="Owner permissions can't be overridden")

    # Anti-escalation: granting requires the editor to hold the capability.
    if body.allowed is True and ctx.membership.role != 'owner':
        editor_has = effective_capability(
            user_id=ctx.user.id,
            org_id=ctx.org_id,
            role=ctx.membership.role,
            capability_key=capability_key,
            db=db,
        )
        if not editor_has:
            raise HTTPException(
                status_code=403,
                detail="You can't grant a capability you don't have yourself",
            )

    existing = (
        db.query(UserCapabilityOverride)
        .filter(
            UserCapabilityOverride.organization_id == ctx.org_id,
            UserCapabilityOverride.user_id == user_id,
            UserCapabilityOverride.capability_key == capability_key,
        )
        .first()
    )
    previous = existing.allowed if existing else None

    if body.allowed is None:
        if existing:
            db.delete(existing)
        changes = {
            'user_id': user_id, 'capability_key': capability_key,
            'previous': previous, 'new': None, 'cleared': True,
        }
    elif existing:
        existing.allowed = body.allowed
        changes = {
            'user_id': user_id, 'capability_key': capability_key,
            'previous': previous, 'new': body.allowed,
        }
    else:
        db.add(UserCapabilityOverride(
            organization_id=ctx.org_id,
            user_id=user_id,
            capability_key=capability_key,
            allowed=body.allowed,
            created_by_user_id=ctx.user.id,
        ))
        changes = {
            'user_id': user_id, 'capability_key': capability_key,
            'previous': None, 'new': body.allowed,
        }

    log_audit(
        db, ctx.org_id, ctx.user.id, ACTION_UPDATE,
        resource_type='rbac_user_capability',
        resource_id=f"{user_id}:{capability_key}",
        ip_address=get_client_ip(request),
        changes=changes,
    )
    db.commit()
    return {
        'user_id': user_id,
        'capability_key': capability_key,
        'allowed': body.allowed,
    }
