"""
SaaS Organization API Routes

Endpoints for multi-tenant organization management:
- Organization CRUD
- Member management (invite, remove, update roles)
- Organization settings
"""

import re
import secrets
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field, validator
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.saas_models import (
    SaaSUser, SaaSOrganization, SaaSOrganizationMember,
    SaaSoAuthConnection, OrganizationRole
)
from app.core.saas_security import get_current_saas_user
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/saas/organizations", tags=["SaaS Organizations"])


# =============================================================================
# Pydantic Models
# =============================================================================

class CreateOrganizationRequest(BaseModel):
    """Request to create a new organization"""
    name: str = Field(..., min_length=1, max_length=255)
    slug: Optional[str] = Field(None, max_length=100)

    @validator('slug')
    def validate_slug(cls, v):
        if v is None:
            return v
        if not re.match(r'^[a-z0-9][a-z0-9-]*[a-z0-9]$|^[a-z0-9]$', v):
            raise ValueError('Slug must be lowercase alphanumeric with hyphens, cannot start/end with hyphen')
        return v


class UpdateOrganizationRequest(BaseModel):
    """Request to update organization details"""
    name: Optional[str] = Field(None, max_length=255)
    settings: Optional[dict] = None


class OrganizationResponse(BaseModel):
    """Organization details response"""
    id: str
    name: str
    slug: str
    subscription_tier: str
    subscription_status: str
    trial_ends_at: Optional[datetime]
    is_active: bool
    created_at: datetime
    member_count: int = 0
    user_role: Optional[str] = None


class InviteMemberRequest(BaseModel):
    """Request to invite a user to the organization"""
    email: EmailStr
    role: str = Field(default="member")

    @validator('role')
    def validate_role(cls, v):
        valid_roles = ["admin", "member", "viewer"]
        if v not in valid_roles:
            raise ValueError(f'Role must be one of: {valid_roles}')
        return v


class UpdateMemberRoleRequest(BaseModel):
    """Request to update a member's role"""
    role: str

    @validator('role')
    def validate_role(cls, v):
        valid_roles = ["admin", "member", "viewer"]
        if v not in valid_roles:
            raise ValueError(f'Role must be one of: {valid_roles}')
        return v


class MemberResponse(BaseModel):
    """Organization member details"""
    id: str
    user_id: str
    email: str
    first_name: Optional[str]
    last_name: Optional[str]
    role: str
    is_pending: bool
    invited_at: Optional[datetime]
    accepted_at: Optional[datetime]


class ConnectionResponse(BaseModel):
    """OAuth connection summary"""
    id: str
    service: str
    account_name: Optional[str]
    is_connected: bool
    is_healthy: bool
    connected_at: Optional[datetime]
    connected_by: Optional[str]


# =============================================================================
# Helper Functions
# =============================================================================

def generate_slug(name: str) -> str:
    """Generate a URL-friendly slug from a name"""
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return slug[:100]


def get_user_org_membership(
    user_id: str,
    organization_id: str,
    db: Session
) -> Optional[SaaSOrganizationMember]:
    """Get user's membership in an organization"""
    return db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.user_id == user_id,
        SaaSOrganizationMember.organization_id == organization_id
    ).first()


def require_org_role(
    organization_id: str,
    user_id: str,
    required_roles: List[str],
    db: Session
) -> SaaSOrganizationMember:
    """Verify user has required role in organization"""
    membership = get_user_org_membership(user_id, organization_id, db)

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization"
        )

    if membership.role not in required_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This action requires one of these roles: {required_roles}"
        )

    return membership


# =============================================================================
# Organization CRUD Endpoints
# =============================================================================

@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
async def create_organization(
    request: CreateOrganizationRequest,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Create a new organization.

    The creating user becomes the owner.
    """
    logger.info(f"Creating organization '{request.name}' for user {current_user.id}")

    # Generate or validate slug
    slug = request.slug or generate_slug(request.name)

    # Check for duplicate slug
    existing = db.query(SaaSOrganization).filter(
        SaaSOrganization.slug == slug
    ).first()

    if existing:
        # Add random suffix to make unique
        slug = f"{slug}-{secrets.token_hex(4)}"

    # Create organization with trial
    trial_ends_at = datetime.utcnow() + timedelta(days=14)

    org = SaaSOrganization(
        name=request.name,
        slug=slug,
        subscription_tier="free",
        subscription_status="trialing",
        trial_ends_at=trial_ends_at,
        is_active=True
    )
    db.add(org)
    db.flush()  # Get the ID

    # Add creating user as owner
    membership = SaaSOrganizationMember(
        organization_id=org.id,
        user_id=current_user.id,
        role="owner",
        accepted_at=datetime.utcnow(),
        is_pending=False
    )
    db.add(membership)

    # Set as user's default org if they don't have one
    if not current_user.default_organization_id:
        current_user.default_organization_id = org.id

    db.commit()

    logger.info(f"Organization created: {org.id} ({org.slug})")

    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        subscription_tier=org.subscription_tier,
        subscription_status=org.subscription_status,
        trial_ends_at=org.trial_ends_at,
        is_active=org.is_active,
        created_at=org.created_at,
        member_count=1,
        user_role="owner"
    )


@router.get("", response_model=List[OrganizationResponse])
async def list_organizations(
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """List all organizations the current user belongs to."""
    memberships = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.user_id == current_user.id,
        SaaSOrganizationMember.is_pending == False
    ).all()

    result = []
    for m in memberships:
        org = m.organization
        if org and org.is_active:
            member_count = db.query(SaaSOrganizationMember).filter(
                SaaSOrganizationMember.organization_id == org.id,
                SaaSOrganizationMember.is_pending == False
            ).count()

            result.append(OrganizationResponse(
                id=org.id,
                name=org.name,
                slug=org.slug,
                subscription_tier=org.subscription_tier,
                subscription_status=org.subscription_status,
                trial_ends_at=org.trial_ends_at,
                is_active=org.is_active,
                created_at=org.created_at,
                member_count=member_count,
                user_role=m.role
            ))

    return result


@router.get("/{org_id}", response_model=OrganizationResponse)
async def get_organization(
    org_id: str,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Get organization details."""
    membership = get_user_org_membership(current_user.id, org_id, db)
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found or you don't have access"
        )

    org = membership.organization

    member_count = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.organization_id == org.id,
        SaaSOrganizationMember.is_pending == False
    ).count()

    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        subscription_tier=org.subscription_tier,
        subscription_status=org.subscription_status,
        trial_ends_at=org.trial_ends_at,
        is_active=org.is_active,
        created_at=org.created_at,
        member_count=member_count,
        user_role=membership.role
    )


@router.patch("/{org_id}", response_model=OrganizationResponse)
async def update_organization(
    org_id: str,
    request: UpdateOrganizationRequest,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Update organization details. Requires admin or owner role."""
    membership = require_org_role(org_id, current_user.id, ["owner", "admin"], db)
    org = membership.organization

    if request.name:
        org.name = request.name

    if request.settings is not None:
        org.settings = request.settings

    org.updated_at = datetime.utcnow()
    db.commit()

    logger.info(f"Organization {org_id} updated by user {current_user.id}")

    member_count = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.organization_id == org.id,
        SaaSOrganizationMember.is_pending == False
    ).count()

    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        subscription_tier=org.subscription_tier,
        subscription_status=org.subscription_status,
        trial_ends_at=org.trial_ends_at,
        is_active=org.is_active,
        created_at=org.created_at,
        member_count=member_count,
        user_role=membership.role
    )


# =============================================================================
# Member Management Endpoints
# =============================================================================

@router.get("/{org_id}/members", response_model=List[MemberResponse])
async def list_members(
    org_id: str,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """List all members of an organization."""
    membership = get_user_org_membership(current_user.id, org_id, db)
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization"
        )

    members = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.organization_id == org_id
    ).all()

    return [
        MemberResponse(
            id=m.id,
            user_id=m.user_id,
            email=m.user.email if m.user else "",
            first_name=m.user.first_name if m.user else None,
            last_name=m.user.last_name if m.user else None,
            role=m.role,
            is_pending=m.is_pending,
            invited_at=m.invited_at,
            accepted_at=m.accepted_at
        )
        for m in members
    ]


@router.post("/{org_id}/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
async def invite_member(
    org_id: str,
    request: InviteMemberRequest,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Invite a user to the organization. Requires admin or owner role."""
    membership = require_org_role(org_id, current_user.id, ["owner", "admin"], db)

    # Check if user exists
    invited_user = db.query(SaaSUser).filter(SaaSUser.email == request.email).first()

    if not invited_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No user found with this email. They must register first."
        )

    # Check if already a member
    existing = get_user_org_membership(invited_user.id, org_id, db)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is already a member of this organization"
        )

    # Create pending membership
    new_member = SaaSOrganizationMember(
        organization_id=org_id,
        user_id=invited_user.id,
        role=request.role,
        invited_by_id=current_user.id,
        invited_at=datetime.utcnow(),
        is_pending=True
    )
    db.add(new_member)
    db.commit()

    logger.info(f"User {invited_user.id} invited to org {org_id} by {current_user.id}")

    # TODO: Send invitation email

    return MemberResponse(
        id=new_member.id,
        user_id=invited_user.id,
        email=invited_user.email,
        first_name=invited_user.first_name,
        last_name=invited_user.last_name,
        role=new_member.role,
        is_pending=True,
        invited_at=new_member.invited_at,
        accepted_at=None
    )


@router.patch("/{org_id}/members/{member_id}", response_model=MemberResponse)
async def update_member_role(
    org_id: str,
    member_id: str,
    request: UpdateMemberRoleRequest,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Update a member's role. Requires owner role."""
    my_membership = require_org_role(org_id, current_user.id, ["owner"], db)

    member = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.id == member_id,
        SaaSOrganizationMember.organization_id == org_id
    ).first()

    if not member:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member not found"
        )

    # Cannot change owner role
    if member.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change the owner's role. Transfer ownership first."
        )

    member.role = request.role
    member.updated_at = datetime.utcnow()
    db.commit()

    logger.info(f"Member {member_id} role updated to {request.role} in org {org_id}")

    return MemberResponse(
        id=member.id,
        user_id=member.user_id,
        email=member.user.email if member.user else "",
        first_name=member.user.first_name if member.user else None,
        last_name=member.user.last_name if member.user else None,
        role=member.role,
        is_pending=member.is_pending,
        invited_at=member.invited_at,
        accepted_at=member.accepted_at
    )


@router.delete("/{org_id}/members/{member_id}")
async def remove_member(
    org_id: str,
    member_id: str,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Remove a member from the organization. Requires admin or owner role."""
    my_membership = require_org_role(org_id, current_user.id, ["owner", "admin"], db)

    member = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.id == member_id,
        SaaSOrganizationMember.organization_id == org_id
    ).first()

    if not member:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member not found"
        )

    # Cannot remove owner
    if member.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the owner. Transfer ownership first."
        )

    # Admins cannot remove other admins
    if my_membership.role == "admin" and member.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot remove other admins. Only owners can do this."
        )

    db.delete(member)
    db.commit()

    logger.info(f"Member {member_id} removed from org {org_id} by {current_user.id}")

    return {"message": "Member removed successfully"}


@router.post("/{org_id}/accept-invitation")
async def accept_invitation(
    org_id: str,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """Accept a pending organization invitation."""
    membership = db.query(SaaSOrganizationMember).filter(
        SaaSOrganizationMember.user_id == current_user.id,
        SaaSOrganizationMember.organization_id == org_id,
        SaaSOrganizationMember.is_pending == True
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No pending invitation found"
        )

    membership.is_pending = False
    membership.accepted_at = datetime.utcnow()
    db.commit()

    logger.info(f"User {current_user.id} accepted invitation to org {org_id}")

    return {"message": "Invitation accepted"}


# =============================================================================
# Organization Connections Endpoints
# =============================================================================

@router.get("/{org_id}/connections", response_model=List[ConnectionResponse])
async def list_org_connections(
    org_id: str,
    current_user: SaaSUser = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """List all OAuth connections for an organization."""
    membership = get_user_org_membership(current_user.id, org_id, db)
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization"
        )

    connections = db.query(SaaSoAuthConnection).filter(
        SaaSoAuthConnection.organization_id == org_id
    ).all()

    return [
        ConnectionResponse(
            id=c.id,
            service=c.service,
            account_name=c.account_name,
            is_connected=c.is_connected,
            is_healthy=c.is_healthy,
            connected_at=c.connected_at,
            connected_by=c.connected_by.email if c.connected_by else None
        )
        for c in connections
    ]
