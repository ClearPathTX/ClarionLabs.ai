"""
SaaS Platform Database Models

Models for the multi-tenant SaaS marketing platform:
- SaaSOrganization: Company/team entity for multi-tenancy
- SaaSOrganizationMember: User membership in organizations with roles
- SaaSUser: Customer accounts (separate from internal users)
- SaaSoAuthConnection: OAuth tokens for external service integrations
- SaaSRefreshToken: JWT refresh tokens for session management
"""

import uuid
import secrets
from datetime import datetime, timedelta
from typing import Optional
from enum import Enum

from sqlalchemy import (
    Column, String, DateTime, Boolean, Text, ForeignKey,
    Index, UniqueConstraint, Integer, Enum as SQLEnum
)
from sqlalchemy.dialects.postgresql import ARRAY, JSON
from sqlalchemy.orm import relationship

from app.db.session import Base
from app.core.encryption import encrypt_token, decrypt_token


def generate_uuid():
    """Generate a UUID string for primary keys"""
    return str(uuid.uuid4())


class OrganizationRole(str, Enum):
    """Roles within an organization"""
    OWNER = "owner"      # Full control, can delete org, manage billing
    ADMIN = "admin"      # Can manage members, connections, settings
    MEMBER = "member"    # Can view and use connections
    VIEWER = "viewer"    # Read-only access


class SaaSOrganization(Base):
    """
    Organization/Company entity for multi-tenancy.

    Organizations:
    - Own OAuth connections (shared across members)
    - Have billing/subscription (Stripe)
    - Can have multiple members with different roles
    """
    __tablename__ = "saas_organizations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)  # URL-friendly identifier

    # Billing (subscription at org level)
    stripe_customer_id = Column(String(255), nullable=True, unique=True, index=True)
    stripe_subscription_id = Column(String(255), nullable=True, unique=True, index=True)
    subscription_tier = Column(String(50), default='free', nullable=False)  # free, professional, enterprise
    subscription_status = Column(String(50), default='trialing', nullable=False)
    subscription_current_period_end = Column(DateTime, nullable=True)
    subscription_cancel_at_period_end = Column(Boolean, default=False)
    trial_ends_at = Column(DateTime, nullable=True)

    # Settings
    settings = Column(JSON, nullable=True)  # timezone, branding, notification preferences

    # Status
    is_active = Column(Boolean, default=True, index=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    members = relationship(
        "SaaSOrganizationMember",
        back_populates="organization",
        cascade="all, delete-orphan"
    )
    oauth_connections = relationship(
        "SaaSoAuthConnection",
        back_populates="organization",
        foreign_keys="SaaSoAuthConnection.organization_id",
        cascade="all, delete-orphan"
    )
    billing_events = relationship(
        "SaaSBillingEvent",
        back_populates="organization",
        foreign_keys="SaaSBillingEvent.organization_id",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index('ix_saas_org_subscription', 'subscription_tier', 'subscription_status'),
    )

    def __repr__(self):
        return f"<SaaSOrganization(id={self.id}, name={self.name}, slug={self.slug})>"


class SaaSOrganizationMember(Base):
    """
    Membership linking users to organizations with roles.

    Supports:
    - Multiple users per organization
    - Different roles (owner, admin, member, viewer)
    - Invitation tracking
    """
    __tablename__ = "saas_organization_members"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    organization_id = Column(
        String(36),
        ForeignKey('saas_organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    user_id = Column(
        String(36),
        ForeignKey('saas_users.id', ondelete='CASCADE'),
        nullable=False,
        index=True
    )

    # Role within organization
    role = Column(String(20), default='member', nullable=False)  # owner, admin, member, viewer

    # Invitation tracking
    invited_by_id = Column(String(36), ForeignKey('saas_users.id'), nullable=True)
    invited_at = Column(DateTime, nullable=True)
    accepted_at = Column(DateTime, nullable=True)
    is_pending = Column(Boolean, default=False)  # True if invitation pending

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    organization = relationship("SaaSOrganization", back_populates="members")
    user = relationship("SaaSUser", back_populates="organization_memberships", foreign_keys=[user_id])
    invited_by = relationship("SaaSUser", foreign_keys=[invited_by_id])

    __table_args__ = (
        UniqueConstraint('organization_id', 'user_id', name='uix_org_member_user'),
        Index('ix_org_member_role', 'organization_id', 'role'),
    )

    def __repr__(self):
        return f"<SaaSOrganizationMember(org={self.organization_id}, user={self.user_id}, role={self.role})>"


class SaaSUser(Base):
    """
    SaaS platform user accounts.

    Separate from internal User model to maintain clear separation
    between internal ClearPath employees and external SaaS customers.

    Users can belong to organizations via SaaSOrganizationMember.
    Legacy fields (subscription, billing) are kept for backwards compatibility
    but new users should use organization-level billing.
    """
    __tablename__ = "saas_users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    company_name = Column(String(255), nullable=False)

    # Default organization (for quick access to primary org)
    default_organization_id = Column(
        String(36),
        ForeignKey('saas_organizations.id', ondelete='SET NULL'),
        nullable=True,
        index=True
    )

    # Subscription information (legacy - prefer organization-level billing)
    subscription_tier = Column(String(50), default='free', nullable=False)  # free, professional
    subscription_status = Column(String(50), default='trialing', nullable=False)  # trialing, active, canceled, past_due
    trial_ends_at = Column(DateTime, nullable=True)

    # Stripe billing (legacy - prefer organization-level billing)
    stripe_customer_id = Column(String(255), nullable=True, unique=True, index=True)
    stripe_subscription_id = Column(String(255), nullable=True, unique=True, index=True)
    subscription_current_period_end = Column(DateTime, nullable=True)
    subscription_cancel_at_period_end = Column(Boolean, default=False)

    # Account status
    is_active = Column(Boolean, default=True, index=True)
    is_email_verified = Column(Boolean, default=False)

    # Email verification
    email_verification_token = Column(String(64), nullable=True, index=True)
    email_verification_token_expires = Column(DateTime, nullable=True)
    email_verification_sent_at = Column(DateTime, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)

    # Relationships
    default_organization = relationship(
        "SaaSOrganization",
        foreign_keys=[default_organization_id]
    )
    organization_memberships = relationship(
        "SaaSOrganizationMember",
        back_populates="user",
        foreign_keys="SaaSOrganizationMember.user_id",
        cascade="all, delete-orphan"
    )
    oauth_connections = relationship(
        "SaaSoAuthConnection",
        back_populates="user",
        foreign_keys="SaaSoAuthConnection.user_id",
        cascade="all, delete-orphan"
    )
    refresh_tokens = relationship(
        "SaaSRefreshToken",
        back_populates="user",
        cascade="all, delete-orphan"
    )
    billing_events = relationship(
        "SaaSBillingEvent",
        back_populates="user",
        foreign_keys="SaaSBillingEvent.user_id",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index('ix_saas_user_email_active', 'email', 'is_active'),
        Index('ix_saas_user_subscription', 'subscription_tier', 'subscription_status'),
    )

    @property
    def organizations(self):
        """Get all organizations this user belongs to."""
        return [m.organization for m in self.organization_memberships if m.organization]

    def get_role_in_org(self, organization_id: str) -> str:
        """Get user's role in a specific organization."""
        for m in self.organization_memberships:
            if m.organization_id == organization_id:
                return m.role
        return None

    def __repr__(self):
        return f"<SaaSUser(id={self.id}, email={self.email}, company={self.company_name})>"

    # =========================================================================
    # Email Verification Helper Methods
    # =========================================================================

    def generate_verification_token(self, expires_hours: int = 24) -> str:
        """
        Generate a new email verification token.

        Args:
            expires_hours: Hours until the token expires (default 24)

        Returns:
            The generated token string
        """
        self.email_verification_token = secrets.token_urlsafe(32)
        self.email_verification_token_expires = datetime.utcnow() + timedelta(hours=expires_hours)
        return self.email_verification_token

    def verify_email_token(self, token: str) -> bool:
        """
        Verify an email verification token.

        Args:
            token: The token to verify

        Returns:
            True if the token is valid and not expired
        """
        if not self.email_verification_token:
            return False
        if self.email_verification_token != token:
            return False
        if self.email_verification_token_expires and datetime.utcnow() > self.email_verification_token_expires:
            return False
        return True

    def mark_email_verified(self) -> None:
        """Mark the email as verified and clear the verification token."""
        self.is_email_verified = True
        self.email_verification_token = None
        self.email_verification_token_expires = None

    def is_verification_token_expired(self) -> bool:
        """Check if the verification token has expired."""
        if not self.email_verification_token_expires:
            return True  # No token means expired
        return datetime.utcnow() > self.email_verification_token_expires


class SaaSoAuthConnection(Base):
    """
    OAuth connections for external service integrations.

    Connections can be owned by:
    - An organization (shared across team members) - preferred
    - A user (legacy, for backwards compatibility)

    Stores encrypted access/refresh tokens for:
    - Google Ads (MCC and individual accounts)
    - Google Analytics 4
    - Salesforce CRM
    - Meta (Facebook) Ads
    - Call Tracking Metrics (API key, not OAuth)
    """
    __tablename__ = "saas_oauth_connections"

    id = Column(String(36), primary_key=True, default=generate_uuid)

    # Owner - either organization or user (one must be set)
    organization_id = Column(
        String(36),
        ForeignKey('saas_organizations.id', ondelete='CASCADE'),
        nullable=True,
        index=True
    )
    user_id = Column(
        String(36),
        ForeignKey('saas_users.id', ondelete='CASCADE'),
        nullable=True,  # Changed to nullable for org-level connections
        index=True
    )

    # Who created/connected this (for audit)
    connected_by_user_id = Column(
        String(36),
        ForeignKey('saas_users.id'),
        nullable=True
    )

    # Service identification
    service = Column(String(50), nullable=False)  # google_ads, ga4, salesforce, ctm, meta_ads

    # OAuth tokens (encrypted at rest using Fernet)
    access_token_encrypted = Column(Text, nullable=True)
    refresh_token_encrypted = Column(Text, nullable=True)
    token_expires_at = Column(DateTime, nullable=True)

    # Service-specific data
    account_id = Column(String(255), nullable=True)  # e.g., Google Ads customer ID
    account_name = Column(String(255), nullable=True)  # Human-readable account name
    scopes = Column(ARRAY(String), nullable=True)  # OAuth scopes granted

    # Connection health tracking
    is_connected = Column(Boolean, default=False)
    is_healthy = Column(Boolean, default=False)
    last_refresh_at = Column(DateTime, nullable=True)
    last_health_check = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    # Timestamps
    connected_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    organization = relationship(
        "SaaSOrganization",
        back_populates="oauth_connections",
        foreign_keys=[organization_id]
    )
    user = relationship(
        "SaaSUser",
        back_populates="oauth_connections",
        foreign_keys=[user_id]
    )
    connected_by = relationship("SaaSUser", foreign_keys=[connected_by_user_id])

    __table_args__ = (
        # Unique constraint: one connection per service per owner (org or user)
        UniqueConstraint('organization_id', 'service', name='uix_saas_oauth_org_service'),
        UniqueConstraint('user_id', 'service', name='uix_saas_oauth_user_service'),
        Index('ix_saas_oauth_service', 'service'),
        Index('ix_saas_oauth_health', 'is_connected', 'is_healthy'),
    )

    @property
    def owner_id(self) -> str:
        """Get the owner ID (organization or user)."""
        return self.organization_id or self.user_id

    @property
    def owner_type(self) -> str:
        """Get the owner type ('organization' or 'user')."""
        return "organization" if self.organization_id else "user"

    def __repr__(self):
        owner = f"org={self.organization_id}" if self.organization_id else f"user={self.user_id}"
        return f"<SaaSoAuthConnection({owner}, service={self.service}, connected={self.is_connected})>"

    # =========================================================================
    # Token Encryption/Decryption Helper Methods
    # =========================================================================

    def set_access_token(self, token: str) -> None:
        """Set the access token with encryption."""
        self.access_token_encrypted = encrypt_token(token) if token else None

    def get_access_token(self) -> Optional[str]:
        """Get the decrypted access token."""
        if not self.access_token_encrypted:
            return None
        return decrypt_token(self.access_token_encrypted)

    def set_refresh_token(self, token: str) -> None:
        """Set the refresh token with encryption."""
        self.refresh_token_encrypted = encrypt_token(token) if token else None

    def get_refresh_token(self) -> Optional[str]:
        """Get the decrypted refresh token."""
        if not self.refresh_token_encrypted:
            return None
        return decrypt_token(self.refresh_token_encrypted)

    def set_tokens(
        self,
        access_token: str,
        refresh_token: Optional[str] = None,
        expires_at: Optional[datetime] = None
    ) -> None:
        """
        Set both tokens with encryption in a single call.

        Args:
            access_token: The OAuth access token
            refresh_token: The OAuth refresh token (optional)
            expires_at: When the access token expires (optional)
        """
        self.set_access_token(access_token)
        if refresh_token:
            self.set_refresh_token(refresh_token)
        if expires_at:
            self.token_expires_at = expires_at

    def is_token_expired(self) -> bool:
        """Check if the access token has expired."""
        if not self.token_expires_at:
            return False  # No expiration set
        return datetime.utcnow() > self.token_expires_at

    def is_token_expiring_soon(self, days: int = 7) -> bool:
        """Check if the token will expire within the specified number of days."""
        if not self.token_expires_at:
            return False
        expiring_threshold = datetime.utcnow() + timedelta(days=days)
        return self.token_expires_at < expiring_threshold


class SaaSRefreshToken(Base):
    """
    JWT refresh tokens for SaaS authentication.

    Enables short-lived access tokens (30 min) with longer refresh tokens (30 days).
    Tokens are stored as SHA256 hashes for security.
    """
    __tablename__ = "saas_refresh_tokens"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(
        String(36),
        ForeignKey('saas_users.id', ondelete='CASCADE'),
        nullable=False,
        index=True
    )

    # Token (stored as hash)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)  # SHA256 = 64 hex chars
    expires_at = Column(DateTime, nullable=False)

    # Revocation
    revoked = Column(Boolean, default=False, index=True)
    revoked_at = Column(DateTime, nullable=True)

    # Session metadata (for security auditing)
    user_agent = Column(String(500), nullable=True)
    ip_address = Column(String(50), nullable=True)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    user = relationship("SaaSUser", back_populates="refresh_tokens")

    __table_args__ = (
        Index('ix_saas_refresh_token_user_valid', 'user_id', 'revoked', 'expires_at'),
    )

    def __repr__(self):
        return f"<SaaSRefreshToken(user_id={self.user_id}, revoked={self.revoked})>"


class SaaSBillingEvent(Base):
    """
    Audit log for Stripe billing events.

    Records all webhook events for debugging, compliance, and analytics.
    Can be associated with an organization (preferred) or user (legacy).
    """
    __tablename__ = "saas_billing_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)

    # Owner - either organization or user
    organization_id = Column(
        String(36),
        ForeignKey('saas_organizations.id', ondelete='CASCADE'),
        nullable=True,
        index=True
    )
    user_id = Column(
        String(36),
        ForeignKey('saas_users.id', ondelete='CASCADE'),
        nullable=True,  # Changed to nullable for org-level billing
        index=True
    )

    # Stripe event data
    stripe_event_id = Column(String(255), nullable=False, unique=True)
    event_type = Column(String(100), nullable=False)  # checkout.session.completed, invoice.paid, etc.
    amount_cents = Column(Integer, nullable=True)
    currency = Column(String(3), nullable=True)
    status = Column(String(50), nullable=True)
    event_metadata = Column(JSON, nullable=True)  # Store full Stripe event data

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    # Relationships
    organization = relationship(
        "SaaSOrganization",
        back_populates="billing_events",
        foreign_keys=[organization_id]
    )
    user = relationship(
        "SaaSUser",
        back_populates="billing_events",
        foreign_keys=[user_id]
    )

    __table_args__ = (
        Index('ix_saas_billing_events_event_type', 'event_type'),
        Index('ix_saas_billing_events_org', 'organization_id', 'created_at'),
    )

    def __repr__(self):
        return f"<SaaSBillingEvent(id={self.id}, type={self.event_type})>"
