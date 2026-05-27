"""
SaaS Team Invitation & Member Management API

Endpoints for inviting team members, managing invitations, and member roles.
"""
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationInvitation
)
from app.core.tenant import TenantContext, get_tenant_context, require_access
from app.core.feature_gate import require_admin_role
from app.services import invitation_service
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
from app.services.email_service import email_service

router = APIRouter(prefix="/saas", tags=["SaaS Team"])


# =============================================================================
# Pydantic Models
# =============================================================================

class InvitationCreateRequest(BaseModel):
    email: EmailStr = Field(..., max_length=254)
    role: str = "member"  # admin, member, viewer


class InvitationResponse(BaseModel):
    id: str
    email: str
    role: str
    status: str
    expires_at: str
    created_at: str
    invited_by_name: Optional[str] = None


class InvitationAcceptRequest(BaseModel):
    token: str


class InvitationPreviewResponse(BaseModel):
    """Public, read-only snapshot of an invitation. Returned by the
    /invitations/preview endpoint so the registration UI can render
    'Joining {org} as {role}' before the invitee submits."""
    org_name: str
    role: str
    inviter_name: Optional[str] = None
    email: str
    expires_at: str
    status: str


class MemberResponse(BaseModel):
    id: str
    user_id: int
    email: str
    name: Optional[str] = None
    role: str
    status: str
    joined_at: Optional[str] = None
    last_login: Optional[str] = None


class MemberRoleUpdateRequest(BaseModel):
    role: str  # admin, member, viewer


# =============================================================================
# Invitation Endpoints
# =============================================================================

@router.post(
    "/invitations",
    response_model=InvitationResponse,
    dependencies=[Depends(require_access("banner_only"))],
)
async def create_invitation(
    request: InvitationCreateRequest,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    Send a team invitation. Requires admin or owner role.
    """
    try:
        invitation = invitation_service.create_invitation(
            db=db,
            org_id=ctx.organization.id,
            email=request.email,
            role=request.role,
            invited_by_user_id=ctx.user.id,
        )
        log_audit(db, ctx.org_id, ctx.user.id, ACTION_CREATE, "invitation",
                  resource_id=invitation.id, ip_address=get_client_ip(http_request),
                  changes={"email": "***", "role": request.role})
        db.commit()

        # Send invitation email
        try:
            from app.core.config import settings
            accept_url = f"{settings.FRONTEND_URL}/saas/invite/accept?token={invitation.token}"
            email_service.send_invitation_email(
                to_email=invitation.email,
                org_name=ctx.organization.name,
                inviter_name=ctx.user.first_name or ctx.user.full_name or "A team member",
                role=invitation.role,
                accept_url=accept_url,
            )
        except Exception as e:
            from app.core.pii_masking import mask_email
            logger.error(f"Failed to send invitation email to {mask_email(invitation.email)}: {e}")

        return InvitationResponse(
            id=invitation.id,
            email=invitation.email,
            role=invitation.role,
            status=invitation.status,
            expires_at=invitation.expires_at.isoformat(),
            created_at=invitation.created_at.isoformat(),
            invited_by_name=ctx.user.first_name or ctx.user.full_name,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/invitations", response_model=List[InvitationResponse])
async def list_invitations(
    status_filter: Optional[str] = None,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    List organization invitations. Requires admin or owner role.
    """
    invitations = invitation_service.list_invitations(
        db=db,
        org_id=ctx.organization.id,
        status_filter=status_filter,
    )

    results = []
    for inv in invitations:
        inviter = db.query(User).filter(User.id == inv.invited_by_user_id).first()
        results.append(InvitationResponse(
            id=inv.id,
            email=inv.email,
            role=inv.role,
            status=inv.status,
            expires_at=inv.expires_at.isoformat(),
            created_at=inv.created_at.isoformat(),
            invited_by_name=(inviter.first_name or inviter.full_name) if inviter else None,
        ))
    return results


@router.delete(
    "/invitations/{invitation_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def revoke_invitation(
    invitation_id: str,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    Revoke a pending invitation. Requires admin or owner role.
    """
    try:
        invitation_service.revoke_invitation(
            db=db,
            invitation_id=invitation_id,
            org_id=ctx.organization.id,
        )
        log_audit(db, ctx.org_id, ctx.user.id, ACTION_DELETE, "invitation",
                  resource_id=invitation_id, ip_address=get_client_ip(request))
        db.commit()
        return {"status": "revoked"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/invitations/preview", response_model=InvitationPreviewResponse)
async def preview_invitation(token: str, db: Session = Depends(get_db)):
    """Public preview of an invitation. No auth — the token itself is the
    capability. Returns 404 for unknown tokens, 410 for any non-pending or
    expired invitation so the UI can render the right error state."""
    from datetime import datetime as _dt

    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.token == token,
    ).first()
    if not invitation:
        raise HTTPException(status_code=404, detail="Invalid invitation token")

    # Treat past-expiry rows as expired even if the row's status hasn't been
    # rotated yet — don't mutate state in a GET; the accept route handles that.
    effective_status = invitation.status
    if invitation.status == 'pending' and invitation.expires_at < _dt.utcnow():
        effective_status = 'expired'

    if effective_status != 'pending':
        raise HTTPException(status_code=410, detail=effective_status)

    org = db.query(Organization).filter(
        Organization.id == invitation.organization_id,
    ).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization no longer exists")

    inviter = db.query(User).filter(
        User.id == invitation.invited_by_user_id,
    ).first()
    inviter_name = (
        (inviter.first_name or inviter.full_name) if inviter else None
    )

    return InvitationPreviewResponse(
        org_name=org.name,
        role=invitation.role,
        inviter_name=inviter_name,
        email=invitation.email,
        expires_at=invitation.expires_at.isoformat(),
        status=effective_status,
    )


@router.post("/invitations/accept")
async def accept_invitation(
    request: InvitationAcceptRequest,
    db: Session = Depends(get_db),
):
    """
    Accept an invitation by token.

    The user must already be authenticated. Creates an OrganizationMember
    record linking the user to the organization.
    """
    from app.core.saas_security import get_current_saas_user

    # Look up the invitation first to get the email
    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.token == request.token,
    ).first()

    if not invitation:
        raise HTTPException(status_code=404, detail="Invalid invitation token")

    # Find user by email
    from sqlalchemy import func as sa_func
    user = db.query(User).filter(sa_func.lower(User.email) == invitation.email.strip().lower()).first()
    if not user:
        raise HTTPException(
            status_code=400,
            detail="Please register an account first, then accept the invitation."
        )

    try:
        member = invitation_service.accept_invitation(
            db=db,
            token=request.token,
            user=user,
        )
        db.commit()
        return {
            "status": "accepted",
            "organization_id": invitation.organization_id,
            "role": member.role,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# Member Management Endpoints
# =============================================================================

@router.get("/members", response_model=List[MemberResponse])
async def list_members(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    List organization members. Any authenticated member can view.
    """
    members = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == ctx.organization.id,
        OrganizationMember.status == 'active',
    ).all()

    results = []
    for member in members:
        user = db.query(User).filter(User.id == member.user_id).first()
        last_login_iso = None
        if user and getattr(user, 'last_login', None):
            try:
                last_login_iso = user.last_login.isoformat()
            except Exception:
                last_login_iso = None
        results.append(MemberResponse(
            id=member.id,
            user_id=member.user_id,
            email=user.email if user else "unknown",
            name=(user.first_name or user.full_name) if user else None,
            role=member.role,
            status=member.status,
            joined_at=member.created_at.isoformat() if member.created_at else None,
            last_login=last_login_iso,
        ))
    return results


@router.put(
    "/members/{member_id}/role",
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_member_role(
    member_id: str,
    request: MemberRoleUpdateRequest,
    http_request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    Change a member's role. Requires admin or owner role.
    Cannot change your own role or the last owner's role.
    """
    # Canonical role set after the PR 4 backfill is owner|admin|manager|rep|biller.
    # `member`/`viewer` are retained transitionally so a still-open admin UI
    # can't 400 on a pre-refactor role string — the backend silently treats
    # them as `rep`-equivalent legacy aliases until the frontend caches refresh.
    if request.role not in ('owner', 'admin', 'manager', 'rep', 'biller', 'member', 'viewer'):
        raise HTTPException(status_code=400, detail=f"Invalid role: {request.role}")

    member = db.query(OrganizationMember).filter(
        OrganizationMember.id == member_id,
        OrganizationMember.organization_id == ctx.organization.id,
    ).first()

    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    # Prevent changing own role
    if member.user_id == ctx.user.id:
        raise HTTPException(status_code=400, detail="Cannot change your own role")

    # Prevent removing last owner
    if member.role == 'owner' and request.role != 'owner':
        owner_count = db.query(OrganizationMember).filter(
            OrganizationMember.organization_id == ctx.organization.id,
            OrganizationMember.role == 'owner',
            OrganizationMember.status == 'active',
        ).count()
        if owner_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot change role of the last owner")

    old_role = member.role
    member.role = request.role
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "member_role",
              resource_id=str(member_id), ip_address=get_client_ip(http_request),
              changes={"old_role": old_role, "new_role": request.role, "target_user_id": member.user_id})
    db.commit()

    return {"status": "updated", "role": request.role}


@router.delete(
    "/members/{member_id}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def remove_member(
    member_id: str,
    request: Request,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    Remove a member from the organization. Requires admin or owner role.
    Cannot remove yourself or the last owner.
    """
    member = db.query(OrganizationMember).filter(
        OrganizationMember.id == member_id,
        OrganizationMember.organization_id == ctx.organization.id,
    ).first()

    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    if member.user_id == ctx.user.id:
        raise HTTPException(status_code=400, detail="Cannot remove yourself")

    if member.role == 'owner':
        owner_count = db.query(OrganizationMember).filter(
            OrganizationMember.organization_id == ctx.organization.id,
            OrganizationMember.role == 'owner',
            OrganizationMember.status == 'active',
        ).count()
        if owner_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot remove the last owner")

    log_audit(db, ctx.org_id, ctx.user.id, ACTION_DELETE, "member",
              resource_id=str(member_id), ip_address=get_client_ip(request),
              changes={"target_user_id": member.user_id, "target_role": member.role})
    member.status = 'removed'

    # Deactivate the user's dialer rep-assignments so they stop showing up
    # in the AutoDialer modal's phantom assigned-count. Otherwise the modal
    # filters its rep list to active org members and silently drops the
    # deactivated rep while the assignment row keeps is_active=True.
    from app.services.rep_assignment_cleanup import deactivate_assignments_for_member
    cleanup_counts = deactivate_assignments_for_member(
        db, member.user_id, ctx.organization.id
    )

    db.commit()

    return {"status": "removed", "rep_assignments_deactivated": cleanup_counts}
