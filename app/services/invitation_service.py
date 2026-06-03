"""
Team Invitation Service

Handles invitation CRUD, token generation, acceptance, and revocation.
"""
import secrets
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger
from sqlalchemy.orm import Session

from sqlalchemy import func as sa_func

from app.models.sqlalchemy_models import (
    Organization, OrganizationMember, OrganizationInvitation, User
)


INVITATION_EXPIRY_DAYS = 7


def _generate_token() -> str:
    """Generate a secure 64-char hex token for invitation links."""
    return secrets.token_hex(32)


def create_invitation(
    db: Session,
    org_id: str,
    email: str,
    role: str,
    invited_by_user_id: int,
    facility_ids: Optional[list[str]] = None,
) -> OrganizationInvitation:
    """
    Create a new invitation for a team member.

    Raises ValueError if the email is already an active member or has a pending invitation.
    """
    email = email.strip().lower()

    # Check if already a member
    existing_user = db.query(User).filter(sa_func.lower(User.email) == email).first()
    if existing_user:
        existing_member = db.query(OrganizationMember).filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == existing_user.id,
            OrganizationMember.status == 'active',
        ).first()
        if existing_member:
            raise ValueError(f"{email} is already a member of this organization")

    # Check for existing pending invitation
    existing_invite = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.organization_id == org_id,
        OrganizationInvitation.email == email,
        OrganizationInvitation.status == 'pending',
    ).first()
    if existing_invite:
        raise ValueError(f"A pending invitation already exists for {email}")

    # Canonical role set: owner|admin|manager|rep|biller.
    # `owner` is created only at org creation, not via invitation.
    # `member`/`viewer` are legacy values retained for backwards-compat with
    # pre-194 invitation tokens that haven't been accepted yet — migration
    # 194 renamed `member`/`viewer` → `rep` on `organization_members`, but
    # pending `organization_invitations.role` rows weren't touched.
    if role not in ('admin', 'manager', 'rep', 'biller', 'member', 'viewer'):
        raise ValueError(f"Invalid role: {role}")

    # Validate facility_ids against the org. We don't want a stale id to
    # silently disappear at accept time, so reject up front.
    scope_ids: list[str] = []
    if facility_ids:
        from app.models.sqlalchemy_models import Facility

        valid = {
            row[0]
            for row in db.query(Facility.id)
            .filter(
                Facility.organization_id == org_id,
                Facility.is_active.is_(True),
                Facility.id.in_(facility_ids),
            )
            .all()
        }
        missing = [fid for fid in facility_ids if fid not in valid]
        if missing:
            raise ValueError(
                f"facility_ids contains values not in org {org_id}: {missing}"
            )
        # Preserve caller order, dedupe.
        seen = set()
        for fid in facility_ids:
            if fid not in seen:
                scope_ids.append(fid)
                seen.add(fid)

    invitation = OrganizationInvitation(
        organization_id=org_id,
        invited_by_user_id=invited_by_user_id,
        email=email,
        role=role,
        facility_ids=scope_ids,
        token=_generate_token(),
        status='pending',
        expires_at=datetime.utcnow() + timedelta(days=INVITATION_EXPIRY_DAYS),
    )
    db.add(invitation)
    db.flush()

    from app.core.pii_masking import mask_email
    logger.info(f"Created invitation {invitation.id} for {mask_email(email)} to org {org_id}")
    return invitation


def accept_invitation(
    db: Session,
    token: str,
    user: Optional[User] = None,
) -> OrganizationMember:
    """
    Accept an invitation by token.

    If user is provided, uses that user. Otherwise the caller must handle
    user creation before calling this function.

    Returns the created OrganizationMember.
    Raises ValueError if the token is invalid, expired, or already used.
    """
    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.token == token,
    ).first()

    if not invitation:
        raise ValueError("Invalid invitation token")

    if invitation.status != 'pending':
        raise ValueError(f"Invitation has already been {invitation.status}")

    if invitation.expires_at < datetime.utcnow():
        invitation.status = 'expired'
        db.flush()
        raise ValueError("Invitation has expired")

    if not user:
        raise ValueError("User must be provided to accept invitation")

    # Check if already a member
    existing_member = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == invitation.organization_id,
        OrganizationMember.user_id == user.id,
        OrganizationMember.status == 'active',
    ).first()
    if existing_member:
        invitation.status = 'accepted'
        invitation.accepted_at = datetime.utcnow()
        db.flush()
        return existing_member

    # Create membership
    import uuid
    member = OrganizationMember(
        id=str(uuid.uuid4()),
        organization_id=invitation.organization_id,
        user_id=user.id,
        role=invitation.role,
        status='active',
    )
    db.add(member)

    # Replay per-facility scope chosen at invite time.
    scope_ids = invitation.facility_ids or []
    if scope_ids:
        from app.models.sqlalchemy_models import UserFacilityAssignment

        # Skip facilities that have been archived between invite and accept.
        from app.models.sqlalchemy_models import Facility

        live = {
            row[0]
            for row in db.query(Facility.id)
            .filter(
                Facility.organization_id == invitation.organization_id,
                Facility.is_active.is_(True),
                Facility.id.in_(scope_ids),
            )
            .all()
        }
        for fid in scope_ids:
            if fid not in live:
                continue
            db.add(
                UserFacilityAssignment(
                    id=str(uuid.uuid4()),
                    user_id=user.id,
                    facility_id=fid,
                    role=invitation.role,
                    created_at=datetime.utcnow(),
                )
            )

    invitation.status = 'accepted'
    invitation.accepted_at = datetime.utcnow()
    db.flush()

    logger.info(
        f"Invitation {invitation.id} accepted by user {user.id} "
        f"for org {invitation.organization_id} as {invitation.role} "
        f"with {len(scope_ids)} facility assignment(s)"
    )
    return member


def revoke_invitation(
    db: Session,
    invitation_id: str,
    org_id: str,
) -> OrganizationInvitation:
    """
    Revoke a pending invitation.

    Raises ValueError if the invitation doesn't exist or is not pending.
    """
    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.id == invitation_id,
        OrganizationInvitation.organization_id == org_id,
    ).first()

    if not invitation:
        raise ValueError("Invitation not found")

    if invitation.status != 'pending':
        raise ValueError(f"Cannot revoke invitation with status '{invitation.status}'")

    invitation.status = 'revoked'
    db.flush()

    logger.info(f"Revoked invitation {invitation.id}")
    return invitation


def resend_invitation(
    db: Session,
    invitation_id: str,
    org_id: str,
) -> OrganizationInvitation:
    """
    Re-issue a pending invitation: rotate the token and reset the expiry
    window so a fresh email link can be sent. Returns the refreshed row
    (caller sends the email + commits).

    Raises ValueError if the invitation doesn't exist or is not pending.
    """
    invitation = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.id == invitation_id,
        OrganizationInvitation.organization_id == org_id,
    ).first()

    if not invitation:
        raise ValueError("Invitation not found")

    if invitation.status != 'pending':
        raise ValueError(f"Cannot resend invitation with status '{invitation.status}'")

    # Rotate the token so any previously-sent link is invalidated, and
    # extend the expiry from now.
    invitation.token = _generate_token()
    invitation.expires_at = datetime.utcnow() + timedelta(days=INVITATION_EXPIRY_DAYS)
    db.flush()

    logger.info(f"Resent invitation {invitation.id}")
    return invitation


def list_invitations(
    db: Session,
    org_id: str,
    status_filter: Optional[str] = None,
) -> list:
    """List invitations for an organization, optionally filtered by status."""
    query = db.query(OrganizationInvitation).filter(
        OrganizationInvitation.organization_id == org_id,
    )
    if status_filter:
        query = query.filter(OrganizationInvitation.status == status_filter)
    return query.order_by(OrganizationInvitation.created_at.desc()).all()
