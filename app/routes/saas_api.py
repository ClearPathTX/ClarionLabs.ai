"""
SaaS Platform API Routes

Endpoints for the multi-tenant SaaS marketing platform:
- User authentication (register, login, profile)
- OAuth integrations (Google Ads, GA4, Salesforce, CTM)
- Connection management and health monitoring
"""

import html
import re as _re
import secrets
import urllib.parse
from datetime import datetime, date, timedelta
from typing import Optional, List, Literal

import base64

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field, field_validator
from loguru import logger
from sqlalchemy import func as sa_func, null as sql_null
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import encrypt_token, decrypt_token
from app.core.security import validate_path_segment
from app.core.security import get_password_hash as get_internal_password_hash
from app.db.session import get_db, activate_rls
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationOAuthConnection,
    OrganizationGoogleAdsAccount, OrganizationGA4Account,
    OrganizationMetaAdsAccount, OrganizationMetaPage,
    OrganizationSalesforceObject, OrganizationSalesforceField,
    DataSyncJob, BAAAcceptance, OrganizationInvitation,
)
from app.services.organization_service import initialize_organization_settings, ensure_default_settings, deep_merge
from app.services.oauth_state_service import create_oauth_state, consume_oauth_state
from app.models.saas_models import SaaSRefreshToken
from app.core.saas_security import (
    get_password_hash,
    verify_password,
    password_needs_rehash,
    create_saas_access_token,
    create_saas_refresh_token,
    validate_refresh_token,
    revoke_refresh_token,
    revoke_all_user_tokens,
    get_current_saas_user,
    ACCESS_TOKEN_EXPIRE_MINUTES
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter, require_access
from app.services.audit_service import log_audit, get_client_ip, ACTION_LOGIN_SUCCESS, ACTION_LOGIN_FAILURE, ACTION_CREATE, ACTION_DELETE
from app.services.email_service import email_service
from app.services.oauth_token_service import (
    get_valid_token,
    validate_and_refresh_connection,
    TokenRefreshError
)
from app.services.meta_page_subscription import subscribe_page_to_leadgen


# ---------------------------------------------------------------------------
# Discovery Status Tracking (Redis)
# ---------------------------------------------------------------------------
DISCOVERY_STATUS_PREFIX = "discovery_status:"
DISCOVERY_STATUS_TTL = 300  # 5 minutes (discovery should finish well before this)
DISCOVERED_ACCOUNTS_PREFIX = "discovered_accounts:"
DISCOVERED_ACCOUNTS_TTL = 3600  # 1 hour — picker must be used within this window


def _set_discovery_status(
    org_id: str, platform: str, status_val: str,
    accounts_found: int = 0, error: str = None, connection_id: str = None,
):
    """Write discovery progress to Redis for frontend polling."""
    try:
        from app.services.security_service import redis_client
        if not redis_client:
            return
        import json
        key = f"{DISCOVERY_STATUS_PREFIX}{org_id}:{platform}"
        data = {
            "status": status_val,
            "platform": platform,
            "accounts_found": accounts_found,
            "error": error,
            "updated_at": datetime.utcnow().isoformat(),
        }
        if connection_id:
            data["connection_id"] = connection_id
        redis_client.setex(key, DISCOVERY_STATUS_TTL, json.dumps(data))
    except Exception as e:
        logger.warning(f"Failed to set discovery status: {e}")


def _get_discovery_status(org_id: str, platform: str) -> Optional[dict]:
    """Read discovery status from Redis."""
    try:
        from app.services.security_service import redis_client
        if not redis_client:
            return None
        import json
        key = f"{DISCOVERY_STATUS_PREFIX}{org_id}:{platform}"
        data = redis_client.get(key)
        return json.loads(data) if data else None
    except Exception:
        return None


def _cache_discovered_accounts(
    org_id: str, platform: str, connection_id: str,
    mcc_accounts: list = None, regular_accounts: list = None,
):
    """Cache discovered accounts in Redis so the picker can serve them without DB rows."""
    try:
        from app.services.security_service import redis_client
        if not redis_client:
            return
        import json
        key = f"{DISCOVERED_ACCOUNTS_PREFIX}{org_id}:{platform}"
        data = {
            "connection_id": connection_id,
            "mcc_accounts": mcc_accounts or [],
            "regular_accounts": regular_accounts or [],
            "cached_at": datetime.utcnow().isoformat(),
        }
        redis_client.setex(key, DISCOVERED_ACCOUNTS_TTL, json.dumps(data))
    except Exception as e:
        logger.warning(f"Failed to cache discovered accounts: {e}")


def _get_cached_discovered_accounts(org_id: str, platform: str) -> Optional[dict]:
    """Read cached discovered accounts from Redis."""
    try:
        from app.services.security_service import redis_client
        if not redis_client:
            return None
        import json
        key = f"{DISCOVERED_ACCOUNTS_PREFIX}{org_id}:{platform}"
        data = redis_client.get(key)
        return json.loads(data) if data else None
    except Exception:
        return None


def _get_user_org_id(user_id: int, db: Session) -> str:
    """Get the primary organization_id for a user via OrganizationMember.

    Also activates RLS on the db session so subsequent queries on
    tenant-isolated tables return the correct rows.
    """
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No organization membership found"
        )
    activate_rls(db, member.organization_id)
    return member.organization_id

router = APIRouter(prefix="/saas", tags=["SaaS Platform"])


# =============================================================================
# Pydantic Models - Request/Response Schemas
# =============================================================================

class SaaSRegisterRequest(BaseModel):
    """Registration request schema"""
    email: EmailStr = Field(..., max_length=254)
    password: str = Field(..., min_length=8, max_length=128, description="8-128 characters")
    company_name: str = Field(default="", max_length=255)
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    baa_accepted: bool = Field(default=False, description="Whether the user accepted the BAA")
    invitation_token: Optional[str] = Field(default=None, max_length=512, description="Token from team invitation email")

    @field_validator('password')
    @classmethod
    def validate_password(cls, v: str) -> str:
        from app.core.password_validation import validate_password_complexity
        return validate_password_complexity(v)

    @field_validator('company_name', 'first_name', 'last_name')
    @classmethod
    def sanitize_free_text(cls, v: str) -> str:
        """Sanitize free-text fields to prevent stored XSS."""
        if not v:
            return v
        # Strip javascript: URIs (case-insensitive, ignoring whitespace tricks)
        if _re.match(r'\s*javascript\s*:', v, _re.IGNORECASE):
            v = _re.sub(r'\s*javascript\s*:\s*', '', v, count=1, flags=_re.IGNORECASE)
        # HTML-escape to neutralize any tags/attributes
        v = html.escape(v, quote=True)
        return v


class SaaSLoginRequest(BaseModel):
    """Login request schema"""
    email: EmailStr = Field(..., max_length=254)
    password: str = Field(..., max_length=128)


class SaaSTokenResponse(BaseModel):
    """Token response schema (per OnboardingUi.md spec)"""
    access_token: str
    token_type: str = "bearer"
    user_id: str
    expires_in: int = ACCESS_TOKEN_EXPIRE_MINUTES * 60  # In seconds
    refresh_token: Optional[str] = None


class SaaSMembershipInfo(BaseModel):
    """Active org-membership snapshot. Mirrors `MembershipInfo` in auth_api.

    Returned alongside the SaaS profile so the frontend `useCapability`
    hook can read `membership.role` instead of the legacy `User.role`.
    """
    organization_id: str
    role: str
    status: str


class SaaSProfileResponse(BaseModel):
    """User profile response schema"""
    user_id: str
    email: str
    company_name: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    role: str = "member"
    is_email_verified: bool = False
    timezone: str = "America/New_York"
    # Server-persisted UI theme. ``None`` means the user has not picked one
    # and the client should fall back to its own default.
    theme: Optional[Literal["light", "dark"]] = None
    deletion_status: Optional[str] = None
    deletion_scheduled_for: Optional[datetime] = None
    subscription_tier: str
    subscription_status: str
    trial_ends_at: Optional[datetime] = None
    grace_ends_at: Optional[datetime] = None
    trial_days_remaining: Optional[int] = None
    is_trial_expired: bool = False
    # Access-tier fields. Resolved from `app.core.access` so the frontend
    # banner renders the same state the API enforces.
    access_level: str = "full"
    days_until_next_deadline: Optional[int] = None
    next_deadline_at: Optional[datetime] = None
    created_at: datetime
    # Active org-membership for this user. Drives the frontend capability
    # gate. NULL if no active membership exists (rare; orphaned account).
    membership: Optional[SaaSMembershipInfo] = None


class SaaSProfileUpdateRequest(BaseModel):
    """Partial update for SaaS user profile.

    New user-editable profile fields should be added here rather than via a
    new endpoint. The redesigned Settings page (both internal + SaaS) uses
    this single PATCH for name + theme.
    """
    model_config = {"extra": "forbid"}

    # Sending ``null`` explicitly clears the stored preference. A missing key
    # leaves it untouched (handler checks ``model_fields_set``).
    theme: Optional[Literal["light", "dark"]] = None
    full_name: Optional[str] = Field(default=None, max_length=255)
    timezone: Optional[str] = Field(default=None, max_length=64)


class SaaSRefreshRequest(BaseModel):
    """Refresh token request schema"""
    refresh_token: str


class ServiceConnectionStatus(BaseModel):
    """Individual service connection status (aggregated per service)"""
    connected: bool
    healthy: bool
    connected_at: Optional[datetime] = None
    last_refresh: Optional[datetime] = None
    last_data_sync_at: Optional[datetime] = None
    error_message: Optional[str] = None


class DiscoveredAccount(BaseModel):
    """A single discovered account within a connection"""
    id: str
    name: Optional[str] = None
    is_active: bool = True
    access_level: Optional[str] = None
    parent_id: Optional[str] = None
    parent_name: Optional[str] = None


class ServiceConnectionDetail(BaseModel):
    """Detailed info for a single OAuth connection"""
    id: str
    service: str
    label: Optional[str] = None
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    connected: bool
    healthy: bool
    connected_at: Optional[datetime] = None
    last_refresh: Optional[datetime] = None
    error_message: Optional[str] = None
    discovered_accounts_count: int = 0
    discovered_accounts: list[DiscoveredAccount] = []


class ConnectionStatusResponse(BaseModel):
    """All service connections status"""
    google_ads: ServiceConnectionStatus
    ga4: ServiceConnectionStatus
    meta_ads: ServiceConnectionStatus
    ctm: ServiceConnectionStatus
    salesforce: ServiceConnectionStatus
    connections: list = []  # All individual connections (ServiceConnectionDetail)


class CTMConnectionRequest(BaseModel):
    """CTM API key connection request"""
    api_key: str
    api_secret: str
    account_id: Optional[str] = None  # CTM Account ID (for multi-account agencies)
    connection_id: Optional[str] = None  # If provided, reconnects existing connection


class MetaTokenConnectionRequest(BaseModel):
    """Meta System User Token connection request"""
    access_token: str
    connection_id: Optional[str] = None  # If provided, reconnects existing connection


class OAuthUrlResponse(BaseModel):
    """OAuth authorization URL response"""
    auth_url: str


class GoogleAdsAccountSelectionRequest(BaseModel):
    """Request to activate selected Google Ads accounts for syncing."""
    account_ids: List[int]  # Google Ads customer_id values to activate
    connection_id: Optional[str] = None


class GA4PropertySelectionRequest(BaseModel):
    """Request to activate selected GA4 properties for syncing."""
    property_ids: List[str]  # GA4 property_id values to activate
    connection_id: Optional[str] = None


# =============================================================================
# Background Email Helpers
# =============================================================================

def _send_verification_email_bg(email: str, verification_token: str, first_name: str):
    try:
        email_service.send_verification_email(
            to_email=email,
            verification_token=verification_token,
            user_name=first_name,
        )
        from app.core.pii_masking import mask_email
        logger.info(f"Verification email sent to: {mask_email(email)}")
    except Exception as e:
        from app.core.pii_masking import mask_email
        logger.error(f"Failed to send verification email to {mask_email(email)}: {e}")


def _send_welcome_email_bg(email: str, first_name: str, company_name: str, org_id: int):
    from app.db.session import SessionLocal
    try:
        email_service.send_welcome_email(
            to_email=email,
            user_name=first_name,
            org_name=company_name,
        )
        db = SessionLocal()
        try:
            from app.models.sqlalchemy_models import Organization
            org_obj = db.query(Organization).filter(Organization.id == org_id).first()
            if org_obj:
                org_settings_dict = org_obj.settings or {}
                onboarding = org_settings_dict.get("onboarding", {})
                emails_sent = onboarding.get("emails_sent", {})
                emails_sent["day_0"] = datetime.utcnow().isoformat()
                onboarding["emails_sent"] = emails_sent
                org_settings_dict["onboarding"] = onboarding
                org_obj.settings = org_settings_dict
                db.commit()
        finally:
            db.close()
        from app.core.pii_masking import mask_email
        logger.info(f"Welcome email sent to: {mask_email(email)}")
    except Exception as e:
        from app.core.pii_masking import mask_email
        logger.error(f"Failed to send welcome email to {mask_email(email)}: {e}")


# =============================================================================
# Authentication Endpoints
# =============================================================================

@router.post("/register", response_model=SaaSTokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    request: SaaSRegisterRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Register a new SaaS user account.

    If invitation_token is provided, the user joins an existing organization
    instead of creating a new one.

    Otherwise creates User + Organization + OrganizationMember with 14-day free trial.
    Returns JWT access token and refresh token.
    """
    import re
    import uuid as uuid_mod
    from app.services import invitation_service

    from app.core.pii_masking import mask_email as _me
    logger.info(f"SaaS registration attempt: {_me(request.email)}")

    # Check if email already exists in unified users table
    existing_user = db.query(User).filter(
        sa_func.lower(User.email) == request.email.strip().lower()
    ).first()
    if existing_user:
        logger.warning(f"SaaS registration failed - email exists: {_me(request.email)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # If registering via invitation, validate the token upfront
    invitation = None
    if request.invitation_token:
        invitation = db.query(OrganizationInvitation).filter(
            OrganizationInvitation.token == request.invitation_token,
            OrganizationInvitation.status == 'pending',
        ).first()
        if not invitation:
            raise HTTPException(status_code=400, detail="Invalid or expired invitation")
        if invitation.email.lower() != request.email.lower():
            raise HTTPException(status_code=400, detail="Email does not match invitation")
        if invitation.expires_at < datetime.utcnow():
            invitation.status = 'expired'
            db.commit()
            raise HTTPException(status_code=400, detail="Invitation has expired")

    # Require company_name for non-invitation registrations
    if not request.invitation_token and not request.company_name:
        raise HTTPException(status_code=400, detail="Company name is required")

    full_name = f"{request.first_name} {request.last_name}".strip()

    # Invitations into the Clarion-internal org provision the new user on the
    # internal axis instead of the default SaaS shape. Without this branch the
    # accepted user lands as user_type='saas' / role='client' and the dialer
    # auth gate (PersistentDialerHost -> isClient()) returns null, white-screening
    # the rep on /auto-dialer. We mirror the invitation's org-member role onto
    # the legacy users.role axis the dialer still reads.
    from app.services.org_resolver import CLEARPATH_ORG_ID
    is_internal_invite = bool(
        invitation and invitation.organization_id == CLEARPATH_ORG_ID
    )
    if is_internal_invite:
        user_type_value = 'internal'
        # invitation.role is the org-member role (owner|admin|manager|rep|biller).
        # The legacy users.role axis the dialer reads only has rep / rep_admin /
        # admin / owner / client / media_generator. Map admin-shaped member
        # roles to rep_admin so they get dialer admin tooling; rep -> rep.
        admin_member_roles = {'owner', 'admin', 'manager', 'rep_admin'}
        if invitation.role in admin_member_roles:
            legacy_role = 'rep_admin'
        else:
            legacy_role = 'rep'
    else:
        user_type_value = 'saas'
        legacy_role = 'client'

    # 1. Create unified User
    #
    # Hash with the scheme that user's login verifier expects. Internal users
    # (team-invite into the Clarion org) log in via /auth/login, which uses the
    # raw-bcrypt internal verifier; SaaS users log in via /saas/auth/login,
    # which uses the SHA-256-pre-hash verifier. Hashing internal users with the
    # SaaS scheme here previously locked them out of the dialer (the internal
    # verifier couldn't match the pre-hashed bcrypt hash).
    _hash_password = (
        get_internal_password_hash if user_type_value == 'internal' else get_password_hash
    )
    user = User(
        email=request.email.strip().lower(),
        hashed_password=_hash_password(request.password),
        full_name=full_name,
        first_name=request.first_name,
        last_name=request.last_name,
        company_name=request.company_name or "",
        user_type=user_type_value,
        role=legacy_role,
        is_active=True,
        is_email_verified=False,
    )
    db.add(user)
    db.flush()  # Get user.id

    if invitation:
        # Invitation flow: join existing org, skip org creation
        member = invitation_service.accept_invitation(
            db=db,
            token=request.invitation_token,
            user=user,
        )
        org_id = invitation.organization_id
        logger.info(
            f"SaaS user registered via invitation: {user.id} ({user.email}), "
            f"joined org: {org_id} as {member.role}"
        )
    else:
        # Standard flow: create new Organization + owner membership
        trial_ends_at = datetime.utcnow() + timedelta(days=14)

        slug_base = re.sub(r'[^a-z0-9]+', '-', request.company_name.lower()).strip('-')
        slug = slug_base
        suffix = 1
        while db.query(Organization).filter(Organization.slug == slug).first():
            slug = f"{slug_base}-{suffix}"
            suffix += 1

        org_id = str(uuid_mod.uuid4())
        org = Organization(
            id=org_id,
            name=request.company_name,
            slug=slug,
            subscription_tier='free',
            subscription_status='trialing',
            trial_ends_at=trial_ends_at,
            status='active'
        )
        initialize_organization_settings(org)
        db.add(org)

        member = OrganizationMember(
            id=str(uuid_mod.uuid4()),
            organization_id=org_id,
            user_id=user.id,
            role='owner',
            status='active'
        )
        db.add(member)

        # Record BAA acceptance if accepted during registration
        if request.baa_accepted:
            from app.core.config import settings as app_settings
            baa = BAAAcceptance(
                id=str(uuid_mod.uuid4()),
                organization_id=org_id,
                accepted_by_user_id=user.id,
                baa_version=getattr(app_settings, 'BAA_CURRENT_VERSION', '1.0'),
                ip_address=http_request.client.host if http_request.client else None,
                user_agent=http_request.headers.get("User-Agent"),
            )
            db.add(baa)

        logger.info(f"SaaS user registered: {user.id}, org: {org_id}")

    db.commit()
    db.refresh(user)

    # Seed default CRM picklist values for the new org
    from app.routes.crm.picklists import seed_org_picklists
    seed_org_picklists(db, org_id)

    # HIPAA audit: log registration
    log_audit(db, org_id, user.id, ACTION_CREATE, "user",
              resource_id=str(user.id), ip_address=get_client_ip(http_request),
              changes={"user_type": "saas"})
    log_audit(db, org_id, user.id, ACTION_CREATE, "organization",
              resource_id=org_id, ip_address=get_client_ip(http_request))
    db.commit()

    # Generate email verification token
    verification_token = secrets.token_urlsafe(32)
    user.email_verification_token = verification_token
    user.email_verification_token_expires = datetime.utcnow() + timedelta(hours=24)
    db.commit()

    background_tasks.add_task(
        _send_verification_email_bg,
        email=user.email,
        verification_token=verification_token,
        first_name=request.first_name,
    )

    # Send Day 0 welcome email only for new org registrations (not invitations)
    if not invitation:
        background_tasks.add_task(
            _send_welcome_email_bg,
            email=user.email,
            first_name=request.first_name,
            company_name=request.company_name,
            org_id=org_id,
        )

    # Generate tokens
    access_token = create_saas_access_token(user.id, user.email)
    refresh_token = create_saas_refresh_token(
        db=db,
        user_id=user.id,
        user_agent=http_request.headers.get("User-Agent"),
        ip_address=http_request.client.host if http_request.client else None
    )

    return SaaSTokenResponse(
        access_token=access_token,
        token_type="bearer",
        user_id=str(user.id),
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        refresh_token=refresh_token
    )


@router.post("/login", response_model=SaaSTokenResponse)
async def login(
    request: SaaSLoginRequest,
    http_request: Request,
    db: Session = Depends(get_db)
):
    """
    Authenticate SaaS user.

    Returns JWT access token and refresh token.
    """
    from app.core.pii_masking import mask_email as _me
    logger.info(f"SaaS login attempt: {_me(request.email)}")

    # Find user in unified table
    user = db.query(User).filter(
        sa_func.lower(User.email) == request.email.strip().lower(),
        User.user_type == 'saas'
    ).first()

    if not user:
        logger.warning(f"SaaS login failed - user not found: {_me(request.email)}")
        log_audit(db, '00000000-0000-4000-a000-000000000001', None, ACTION_LOGIN_FAILURE, "auth",
                  ip_address=get_client_ip(http_request), changes={"email": "***"})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Check if user's organization enforces SSO-only login
    from app.models.sqlalchemy_models import OrganizationMember, Organization as OrgModel
    _member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id,
        OrganizationMember.status == 'active'
    ).first()
    if _member:
        _org = db.query(OrgModel).filter(OrgModel.id == _member.organization_id).first()
        _sso_cfg = _org.sso_config if _org else None
        if _sso_cfg and _sso_cfg.get('enabled') and _sso_cfg.get('enforce_sso'):
            # Superusers can bypass SSO enforcement
            if not user.is_superuser:
                logger.warning(f"SaaS login blocked - SSO enforced for org: {_me(request.email)}")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This organization requires SSO login. Please use the 'Sign in with SSO' button."
                )

    # Verify password
    if not verify_password(request.password, user.hashed_password):
        logger.warning(f"SaaS login failed - invalid password: {_me(request.email)}")
        log_audit(db, getattr(user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
                  user.id, ACTION_LOGIN_FAILURE, "auth",
                  ip_address=get_client_ip(http_request), changes={"email": "***"})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Transparently upgrade legacy bcrypt hashes to pre-hashed bcrypt
    if password_needs_rehash(request.password, user.hashed_password):
        user.hashed_password = get_password_hash(request.password)
        logger.info(f"Upgraded legacy password hash for SaaS user {user.id}")

    if not user.is_active:
        logger.warning(f"SaaS login failed - inactive user: {_me(request.email)}")
        log_audit(db, getattr(user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
                  user.id, ACTION_LOGIN_FAILURE, "auth",
                  ip_address=get_client_ip(http_request), changes={"reason": "inactive"})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is disabled"
        )

    # Enforce email verification (HIPAA compliance)
    if not user.is_email_verified:
        logger.warning(f"SaaS login blocked - email not verified: user_id={user.id}")
        log_audit(db, getattr(user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
                  user.id, ACTION_LOGIN_FAILURE, "auth",
                  ip_address=get_client_ip(http_request), changes={"reason": "email_not_verified"})
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before logging in. Check your inbox for a verification link, or request a new one."
        )

    # Update last login
    user.last_login = datetime.utcnow()

    # HIPAA audit: log successful SaaS login
    log_audit(db, getattr(user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
              user.id, ACTION_LOGIN_SUCCESS, "auth",
              ip_address=get_client_ip(http_request),
              changes={"user_type": "saas", "method": "password"})

    db.commit()

    logger.info(f"SaaS login successful: user_id={user.id}")

    # Generate tokens
    access_token = create_saas_access_token(user.id, user.email)
    refresh_token = create_saas_refresh_token(
        db=db,
        user_id=user.id,
        user_agent=http_request.headers.get("User-Agent"),
        ip_address=http_request.client.host if http_request.client else None
    )

    return SaaSTokenResponse(
        access_token=access_token,
        token_type="bearer",
        user_id=str(user.id),
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        refresh_token=refresh_token
    )


# =============================================================================
# Email Verification Endpoints
# =============================================================================

class VerifyEmailRequest(BaseModel):
    """Email verification request"""
    token: str = Field(..., min_length=1, description="Verification token from email")


class ResendVerificationRequest(BaseModel):
    """Resend verification email request"""
    email: EmailStr = Field(..., max_length=254)


@router.post("/verify-email")
async def verify_email(
    request: VerifyEmailRequest,
    db: Session = Depends(get_db)
):
    """
    Verify user's email address using the token from verification email.

    The token is valid for 24 hours from registration.
    """
    logger.info(f"Email verification attempt with token: {request.token[:20]}...")

    # Find user by verification token in unified table
    user = db.query(User).filter(
        User.email_verification_token == request.token
    ).first()

    if not user:
        logger.warning("Email verification failed - invalid token")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token"
        )

    # Check if token is expired
    if user.email_verification_token_expires and datetime.utcnow() > user.email_verification_token_expires:
        logger.warning(f"Email verification failed - token expired for user_id={user.id}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token has expired. Please request a new verification email."
        )

    # Check if already verified
    if user.is_email_verified:
        logger.info(f"Email already verified for user_id={user.id}")
        return {"message": "Email already verified", "verified": True}

    # Mark email as verified
    user.is_email_verified = True
    user.email_verification_token = None
    user.email_verification_token_expires = None
    db.commit()

    logger.info(f"Email verified successfully for user_id={user.id}")

    return {
        "message": "Email verified successfully",
        "verified": True,
        "email": user.email
    }


@router.post("/resend-verification")
async def resend_verification_email(
    request: ResendVerificationRequest,
    db: Session = Depends(get_db)
):
    """
    Resend email verification link.

    Rate limited to 3 per hour per email to prevent abuse. Generates a new token.
    """
    from app.core.pii_masking import mask_email as _me
    logger.info(f"Resend verification email request for: {_me(request.email)}")

    # Find user in unified table
    user = db.query(User).filter(
        sa_func.lower(User.email) == request.email.strip().lower(),
        User.user_type == 'saas'
    ).first()

    if not user:
        logger.info(f"Resend verification - email not found (silent)")
        return {"message": "If the email exists, a verification link has been sent"}

    if user.is_email_verified:
        logger.info(f"Resend verification - already verified: {_me(request.email)}")
        return {"message": "Email is already verified"}

    # Rate limit: max 3 resend requests per hour per user (via Redis)
    try:
        from app.services.security_service import redis_client as _rc
        if _rc:
            rate_key = f"resend_verify:{user.id}"
            count = _rc.incr(rate_key)
            _rc.expire(rate_key, 3600)  # Always set TTL to avoid orphaned keys
            if count > 3:
                logger.warning(f"Resend verification rate limited: user_id={user.id} ({count} attempts)")
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many verification email requests. Please try again in an hour.",
                    headers={"Retry-After": str(_rc.ttl(rate_key))},
                )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Redis unavailable for resend rate limit, allowing request: {e}")

    # Generate new verification token
    verification_token = secrets.token_urlsafe(32)
    user.email_verification_token = verification_token
    user.email_verification_token_expires = datetime.utcnow() + timedelta(hours=24)
    db.commit()

    try:
        user_name = user.first_name if user.first_name else None
        email_service.send_verification_email(
            to_email=user.email,
            verification_token=verification_token,
            user_name=user_name
        )
        logger.info(f"Verification email resent to user_id={user.id}")
    except Exception as e:
        logger.error(f"Failed to resend verification email to user_id={user.id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to send verification email. Please try again later."
        )

    return {"message": "Verification email sent successfully"}


@router.get("/verification-status")
async def get_verification_status(
    current_user: User = Depends(get_current_saas_user)
):
    """
    Get current user's email verification status.

    Requires authentication.
    """
    return {
        "email": current_user.email,
        "is_verified": current_user.is_email_verified
    }


@router.get("/profile", response_model=SaaSProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get current user's profile.

    Requires authentication. Subscription info comes from the user's Organization.
    """
    # Get subscription info from the user's organization
    org_id = _get_user_org_id(current_user.id, db)
    org = db.query(Organization).filter(Organization.id == org_id).first()

    # Get user's role in the organization
    membership = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == current_user.id,
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == 'active',
    ).first()
    user_role = membership.role if membership else 'member'

    # Lazily ensure default settings for existing orgs
    if org and ensure_default_settings(org):
        db.commit()

    # Calculate trial status
    trial_days_remaining = None
    if org and org.trial_ends_at and org.subscription_status == 'trialing':
        remaining = (org.trial_ends_at - datetime.utcnow()).total_seconds()
        trial_days_remaining = max(0, int(remaining / 86400))

    # Resolve access tier + the deadline the banner should surface.
    from app.core.access import get_subscription_access_summary
    if org:
        access_summary = get_subscription_access_summary(org)
    else:
        access_summary = {
            "level": "locked",
            "days_until_next_deadline": None,
            "next_deadline_at": None,
        }

    next_deadline_at_dt = None
    if access_summary["next_deadline_at"]:
        next_deadline_at_dt = datetime.fromisoformat(access_summary["next_deadline_at"])

    membership_info = None
    if membership:
        membership_info = SaaSMembershipInfo(
            organization_id=membership.organization_id,
            role=membership.role,
            status=membership.status,
        )

    return SaaSProfileResponse(
        user_id=str(current_user.id),
        email=current_user.email,
        company_name=current_user.company_name or (org.name if org else ''),
        first_name=current_user.first_name,
        last_name=current_user.last_name,
        role=user_role,
        is_email_verified=current_user.is_email_verified,
        timezone=current_user.timezone or "America/New_York",
        theme=current_user.theme,
        deletion_status=current_user.deletion_status,
        deletion_scheduled_for=current_user.deletion_scheduled_for,
        subscription_tier=org.subscription_tier if org else 'free',
        subscription_status=org.subscription_status if org else 'active',
        trial_ends_at=org.trial_ends_at if org else None,
        grace_ends_at=org.grace_ends_at if org else None,
        trial_days_remaining=trial_days_remaining,
        is_trial_expired=(access_summary["level"] == "locked"),
        access_level=access_summary["level"],
        days_until_next_deadline=access_summary["days_until_next_deadline"],
        next_deadline_at=next_deadline_at_dt,
        created_at=current_user.created_at,
        membership=membership_info,
    )


@router.patch(
    "/profile",
    response_model=SaaSProfileResponse,
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_profile(
    body: SaaSProfileUpdateRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Update partial profile fields for the current SaaS user.

    Currently supports updating ``theme`` (light/dark/null). Returns the same
    shape as ``GET /saas/profile`` so the client can refresh its cached user.
    """
    changes: dict = {}
    if "theme" in body.model_fields_set and body.theme != current_user.theme:
        current_user.theme = body.theme
        changes["theme"] = body.theme
    if "full_name" in body.model_fields_set:
        new_name = (body.full_name or "").strip() or None
        if new_name != current_user.full_name:
            current_user.full_name = new_name
            changes["full_name"] = new_name
    if "timezone" in body.model_fields_set:
        # Validate against the same IANA list the internal endpoint uses so
        # the two paths stay in lockstep (the User row is unified).
        from app.routes.auth_api import ALLOWED_TIMEZONES
        new_tz = body.timezone
        if new_tz is not None and new_tz not in ALLOWED_TIMEZONES:
            raise HTTPException(status_code=422, detail=f"Invalid timezone '{new_tz}'")
        if new_tz != current_user.timezone:
            current_user.timezone = new_tz
            changes["timezone"] = new_tz

    if changes:
        current_user.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(current_user)
        logger.info(f"SaaS user profile updated: user_id={current_user.id} fields={list(changes.keys())}")

    # Reuse the existing builder so subscription/org info stays consistent.
    return await get_profile(current_user=current_user, db=db)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator('new_password')
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        from app.core.password_validation import validate_password_complexity
        return validate_password_complexity(v)


@router.put("/profile/password")
async def change_password(
    request: ChangePasswordRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Change current SaaS user's password."""
    if not verify_password(request.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    try:
        current_user.hashed_password = get_password_hash(request.new_password)
        current_user.updated_at = datetime.utcnow()

        # Invalidate all existing access tokens (iat check in get_current_user)
        current_user.tokens_invalidated_at = datetime.utcnow()

        # Revoke all existing refresh tokens
        revoke_all_user_tokens(db, current_user.id)
        db.commit()

        logger.info(f"SaaS password changed for user {current_user.id}")

        # Return a fresh access token so the current session stays alive
        new_token = create_saas_access_token(
            user_id=current_user.id,
            email=current_user.email,
        )

        return {
            "message": "Password changed successfully",
            "access_token": new_token,
            "token_type": "bearer",
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error changing SaaS password: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to change password",
        )


@router.post("/refresh", response_model=SaaSTokenResponse)
async def refresh_token(
    request: SaaSRefreshRequest,
    http_request: Request,
    db: Session = Depends(get_db)
):
    """
    Refresh access token using refresh token.

    Returns new access token and new refresh token.
    Old refresh token is revoked (rotation).
    """
    logger.info("SaaS token refresh attempt")

    # Validate refresh token
    token_record = validate_refresh_token(db, request.refresh_token)
    if not token_record:
        logger.warning("SaaS token refresh failed - invalid token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token"
        )

    # Look up user via users.id
    user = db.query(User).filter(
        User.id == token_record.user_id
    ).first()
    if not user or not user.is_active:
        logger.warning(f"SaaS token refresh failed - user not found/inactive: {token_record.user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive"
        )

    # Revoke old refresh token (token rotation for security)
    revoke_refresh_token(db, request.refresh_token)

    # Generate new tokens
    access_token = create_saas_access_token(user.id, user.email)
    new_refresh_token = create_saas_refresh_token(
        db=db,
        user_id=user.id,
        user_agent=http_request.headers.get("User-Agent"),
        ip_address=http_request.client.host if http_request.client else None
    )

    logger.info(f"SaaS token refresh successful: {user.id}")

    return SaaSTokenResponse(
        access_token=access_token,
        token_type="bearer",
        user_id=str(user.id),
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        refresh_token=new_refresh_token
    )


class LogoutRequest(BaseModel):
    """Logout request — optionally includes the refresh token to revoke only this session"""
    refresh_token: Optional[str] = None


@router.post("/logout")
async def logout(
    body: Optional[LogoutRequest] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Logout user. If refresh_token is provided, revoke only that session.
    Otherwise revoke all refresh tokens (legacy behavior / "logout everywhere").

    Client should also clear local storage.
    """
    if body and body.refresh_token:
        # Revoke only the current device's refresh token
        revoke_refresh_token(db, body.refresh_token)
        logger.info(f"SaaS logout: {current_user.id}, revoked 1 token (single device)")
        return {"message": "Logged out successfully", "tokens_revoked": 1}
    else:
        # Legacy: revoke all tokens (explicit "logout everywhere")
        revoked_count = revoke_all_user_tokens(db, current_user.id)
        logger.info(f"SaaS logout: {current_user.id}, revoked {revoked_count} tokens (all devices)")
        return {"message": "Logged out successfully", "tokens_revoked": revoked_count}


# =============================================================================
# OAuth Authorization Endpoints
# =============================================================================

@router.get("/oauth/google-ads/authorize", response_model=OAuthUrlResponse)
async def google_ads_authorize(
    redirect_after: Optional[str] = None,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Get Google Ads OAuth authorization URL.

    User will be redirected to Google to grant access to their Google Ads accounts.
    Uses the same Google OAuth Client as GA4 (shared credentials).

    Pass connection_id to reconnect an existing connection instead of creating a new one.
    """
    logger.info(f"Google Ads OAuth authorize requested by user: {current_user.id}")

    if not settings.GOOGLE_SAAS_CLIENT_ID or not settings.GOOGLE_SAAS_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Google Ads OAuth not configured. Please contact support.",
        )

    org_id = _get_user_org_id(current_user.id, db)
    state_token = create_oauth_state(
        user_id=current_user.id,
        organization_id=org_id,
        service="google_ads",
        redirect_after=redirect_after,
        connection_id=connection_id,
    )

    params = {
        "client_id": settings.GOOGLE_SAAS_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_ADS_OAUTH_REDIRECT_URI,
        "scope": "https://www.googleapis.com/auth/adwords",
        "response_type": "code",
        "state": state_token,
        "access_type": "offline",
        "prompt": "consent",
    }
    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"
    return OAuthUrlResponse(auth_url=auth_url)


@router.get("/oauth/google-ads/callback")
async def google_ads_callback(
    background_tasks: BackgroundTasks,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Handle Google Ads OAuth callback.

    Exchanges authorization code for tokens, discovers accessible accounts
    via MCC hierarchy traversal, and creates data_sync_jobs for backfill.
    """
    logger.info(f"Google Ads OAuth callback received: code={bool(code)}, error={error}")

    if error:
        logger.warning(f"Google Ads OAuth error: {error} - {error_description}")
        error_msg = urllib.parse.quote(error_description or error)
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=google_ads_oauth_failed&message={error_msg}"
        )

    if not code or not state:
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=google_ads_oauth_failed&message=Missing+authorization+code"
        )

    state_data = consume_oauth_state(state, expected_service="google_ads")
    if not state_data:
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=google_ads_oauth_failed&message=Invalid+or+expired+session"
        )

    user_id = int(state_data["user_id"])
    org_id = state_data["organization_id"]

    # Activate RLS for this org so INSERT/SELECT on tenant-isolated tables works
    activate_rls(db, org_id)

    # Exchange code for tokens
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            token_response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.GOOGLE_SAAS_CLIENT_ID,
                    "client_secret": settings.GOOGLE_SAAS_CLIENT_SECRET,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.GOOGLE_ADS_OAUTH_REDIRECT_URI,
                },
            )
            if token_response.status_code != 200:
                logger.error(f"Google Ads token exchange failed: status={token_response.status_code}")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=google_ads_oauth_failed&message=Token+exchange+failed"
                )

            token_data = token_response.json()
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")

            if not access_token:
                logger.error("No access token in Google Ads response")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=google_ads_oauth_failed&message=No+access+token+received"
                )
    except Exception as e:
        logger.error(f"Google Ads token exchange error: {e}")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=google_ads_oauth_failed&message=Connection+error"
        )

    # Store tokens — reconnect existing or create new connection
    now = datetime.utcnow()
    reconnect_id = state_data.get("connection_id")
    conn = None

    if reconnect_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == reconnect_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()

    google_ads_scopes = [
        "https://www.googleapis.com/auth/adwords",
    ]

    if conn:
        # Reconnect: update existing connection
        conn.set_access_token(access_token)
        if refresh_token:
            conn.set_refresh_token(refresh_token)
        conn.scopes = google_ads_scopes
        conn.is_connected = True
        conn.is_healthy = True
        conn.connected_at = now
        conn.last_refresh_at = now
        conn.error_message = None
        conn.updated_at = now
        conn.connected_by_user_id = user_id
    else:
        # New connection
        conn = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=user_id,
            service="google_ads",
            scopes=google_ads_scopes,
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now,
        )
        conn.set_access_token(access_token)
        if refresh_token:
            conn.set_refresh_token(refresh_token)
        db.add(conn)
        db.flush()  # Get the ID for discovery

    connection_id = conn.id  # Capture before commit expires the object (RLS hides it on refresh)
    db.commit()
    logger.info(f"Google Ads OAuth connected for org {org_id}, connection={connection_id}")

    # Run account discovery for Google Ads in background
    background_tasks.add_task(_discover_google_ads_accounts, org_id, connection_id)

    redirect_after = state_data.get("redirect_after")
    if redirect_after:
        return RedirectResponse(url=f"{redirect_after}?google_ads=connected")
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&google_ads=connected"
    )


@router.get("/google-ads/accounts/discovered")
async def get_discovered_google_ads_accounts(
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Return discovered Google Ads accounts for the account picker.
    Reads from Redis cache (populated by discovery background task).
    Already-active accounts from DB are merged in for reconnect scenarios.
    """
    org_id = _get_user_org_id(current_user.id, db)

    # Get cached discovery results from Redis
    cached = _get_cached_discovered_accounts(org_id, "google_ads")

    # Build result from Redis cache
    result = []

    if cached:
        # Filter by connection_id if provided
        if connection_id and cached.get("connection_id") != connection_id:
            cached = None

    if cached:
        # Add MCC accounts from cache
        for mcc in cached.get("mcc_accounts", []):
            result.append({
                "id": None,
                "customer_id": mcc["customer_id"],
                "customer_name": mcc["customer_name"],
                "is_active": False,
                "sync_enabled": False,
                "is_manager_account": True,
                "access_level": "mcc",
                "historical_sync_status": "awaiting_selection",
            })

        # Add regular accounts from cache
        for acct in cached.get("regular_accounts", []):
            result.append({
                "id": None,
                "customer_id": acct["customer_id"],
                "customer_name": acct["customer_name"],
                "is_active": False,
                "sync_enabled": False,
                "is_manager_account": False,
                "access_level": acct.get("access_level", "standalone"),
                "historical_sync_status": "awaiting_selection",
            })

    # Merge in already-active accounts from DB (reconnect scenario)
    # These override the cached version so the picker shows their active state
    active_query = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
        OrganizationGoogleAdsAccount.is_active == True,
    )
    if connection_id:
        active_query = active_query.filter(
            OrganizationGoogleAdsAccount.oauth_connection_id == connection_id,
        )
    active_accounts = {a.customer_id: a for a in active_query.all()}

    # Update cached entries with DB state for active accounts
    for item in result:
        db_acct = active_accounts.pop(item["customer_id"], None)
        if db_acct:
            item["id"] = str(db_acct.id)
            item["is_active"] = True
            item["sync_enabled"] = db_acct.sync_enabled
            item["historical_sync_status"] = db_acct.historical_sync_status

    # Add any active DB accounts not in cache (e.g. cache expired)
    for cid, db_acct in active_accounts.items():
        result.append({
            "id": str(db_acct.id),
            "customer_id": db_acct.customer_id,
            "customer_name": db_acct.customer_name,
            "is_active": True,
            "sync_enabled": db_acct.sync_enabled,
            "is_manager_account": db_acct.is_manager_account or False,
            "access_level": db_acct.access_level,
            "historical_sync_status": db_acct.historical_sync_status,
        })

    # Sort by name
    result.sort(key=lambda x: (x.get("customer_name") or "").lower())
    return result


@router.post(
    "/google-ads/accounts/activate",
    dependencies=[Depends(require_access("banner_only"))],
)
async def activate_google_ads_accounts(
    request: GoogleAdsAccountSelectionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Activate selected Google Ads accounts for data syncing.
    Creates DB rows ONLY for selected accounts (discovery stores in Redis, not DB).
    Sets historical_sync_status=NULL so the CPTS backend creates chunked backfill jobs.
    """
    org_id = _get_user_org_id(current_user.id, db)

    if not request.account_ids:
        raise HTTPException(status_code=400, detail="No accounts selected")

    # Get cached discovery data from Redis to look up account metadata
    cached = _get_cached_discovered_accounts(org_id, "google_ads")
    cached_accounts_by_cid = {}
    if cached:
        for acct in cached.get("mcc_accounts", []):
            cached_accounts_by_cid[acct["customer_id"]] = {
                **acct, "is_manager_account": True, "access_level": "mcc"
            }
        for acct in cached.get("regular_accounts", []):
            cached_accounts_by_cid[acct["customer_id"]] = {
                **acct, "is_manager_account": False
            }

    # Determine connection_id — from request, from cache, or from DB
    conn_id = request.connection_id
    if not conn_id and cached:
        conn_id = cached.get("connection_id")
    if not conn_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "google_ads",
            OrganizationOAuthConnection.is_connected == True,
        ).first()
        conn_id = conn.id if conn else None

    activated = []
    for cid in request.account_ids:
        # Check if already exists in DB (reconnect scenario)
        existing = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.customer_id == cid,
        ).first()

        cached_meta = cached_accounts_by_cid.get(cid, {})

        if existing:
            # Re-activate existing account
            existing.is_active = True
            existing.sync_enabled = True
            existing.oauth_connection_id = conn_id or existing.oauth_connection_id
            if cached_meta:
                existing.customer_name = cached_meta.get("customer_name", existing.customer_name)
                existing.access_level = cached_meta.get("access_level", existing.access_level)
            # CPTS detects NULL historical_sync_status → creates chunked backfill.
            # Set unconditionally because CPTS may have pre-created the row during
            # discovery with the server-side default ('pending'), which doesn't
            # match the awaiting_selection/None guard and would never trigger backfill.
            existing.historical_sync_status = None
            activated.append({
                "customer_id": existing.customer_id,
                "customer_name": existing.customer_name,
            })
        elif cached_meta:
            # Create new DB row — account was only in Redis cache until now.
            # historical_sync_status uses sql_null() (not Python None): the
            # column has Python default='pending', and SQLAlchemy converts
            # explicit None back to that default at flush. sql_null() forces
            # a real NULL into the INSERT so CPTS's auto-create poller
            # (which filters historical_sync_status IS NULL) sees it.
            new_acct = OrganizationGoogleAdsAccount(
                organization_id=org_id,
                customer_id=cid,
                customer_name=cached_meta.get("customer_name", f"Account {cid}"),
                is_active=True,
                sync_enabled=True,
                is_manager_account=cached_meta.get("is_manager_account", False),
                access_level=cached_meta.get("access_level", "standalone"),
                historical_sync_status=sql_null(),
                oauth_connection_id=conn_id,
            )
            db.add(new_acct)
            db.flush()
            activated.append({
                "customer_id": cid,
                "customer_name": cached_meta.get("customer_name", f"Account {cid}"),
            })
        else:
            logger.warning(f"Google Ads activate: account {cid} not found in cache or DB for org {org_id}")

    # Also store the MCC row if selected accounts are MCC children
    # (needed for display grouping in the connections page)
    if cached:
        for mcc in cached.get("mcc_accounts", []):
            mcc_cid = mcc["customer_id"]
            existing_mcc = db.query(OrganizationGoogleAdsAccount).filter(
                OrganizationGoogleAdsAccount.organization_id == org_id,
                OrganizationGoogleAdsAccount.customer_id == mcc_cid,
            ).first()
            # Only create MCC row if at least one child was selected under it
            has_selected_child = any(
                cached_accounts_by_cid.get(cid, {}).get("access_level", "").startswith(f"mcc_child:{mcc_cid}")
                for cid in request.account_ids
            )
            if has_selected_child and not existing_mcc:
                existing_mcc = OrganizationGoogleAdsAccount(
                    organization_id=org_id,
                    customer_id=mcc_cid,
                    customer_name=mcc["customer_name"],
                    is_active=False,
                    sync_enabled=False,
                    is_manager_account=True,
                    access_level="mcc",
                    historical_sync_status="awaiting_selection",
                    oauth_connection_id=conn_id,
                )
                db.add(existing_mcc)

    # Deactivate any previously-active accounts that were NOT re-selected
    # (reconnect scenario where user changes their selection)
    if conn_id:
        previously_active = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.oauth_connection_id == conn_id,
            OrganizationGoogleAdsAccount.is_active == True,
            OrganizationGoogleAdsAccount.is_manager_account == False,
            OrganizationGoogleAdsAccount.customer_id.notin_(request.account_ids),
        ).all()
        for old_acct in previously_active:
            # Cancel pending jobs and deactivate
            db.query(DataSyncJob).filter(
                DataSyncJob.organization_id == org_id,
                DataSyncJob.platform == "google_ads",
                DataSyncJob.account_id == str(old_acct.customer_id),
                DataSyncJob.status.in_(["pending", "running", "dispatched"]),
            ).update({"status": "cancelled", "error_message": "Account deselected"}, synchronize_session=False)
            old_acct.is_active = False
            old_acct.sync_enabled = False

    # Update the connection display info
    if conn_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == conn_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()
    else:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "google_ads",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if conn:
        if len(activated) == 1:
            conn.account_id = str(activated[0]["customer_id"])
            conn.account_name = activated[0]["customer_name"]
            conn.label = activated[0]["customer_name"]
        elif len(activated) > 1:
            conn.account_name = f"{len(activated)} accounts selected"
            conn.label = conn.account_name

    db.commit()

    # Update discovery status to completed
    _set_discovery_status(org_id, "google_ads", "completed", accounts_found=len(activated))

    logger.info(f"Google Ads accounts activated for org {org_id}: {len(activated)} accounts")
    return {
        "message": f"{len(activated)} account(s) activated for syncing",
        "activated": len(activated),
        "accounts": activated,
    }


@router.get("/ga4/accounts/discovered")
async def get_discovered_ga4_properties(
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Return discovered GA4 properties for the property picker.
    Reads from Redis cache (populated by discovery background task).
    Already-active properties from DB are merged in for reconnect scenarios.
    """
    org_id = _get_user_org_id(current_user.id, db)

    cached = _get_cached_discovered_accounts(org_id, "ga4")

    result = []

    if cached:
        if connection_id and cached.get("connection_id") != connection_id:
            cached = None

    if cached:
        for prop in cached.get("regular_accounts", []):
            result.append({
                "id": None,
                "property_id": prop["property_id"],
                "property_name": prop.get("property_name"),
                "account_id": prop.get("account_id"),
                "account_name": prop.get("account_name"),
                "is_active": False,
                "sync_enabled": False,
            })

    # Merge in already-active properties from DB (reconnect scenario)
    active_query = db.query(OrganizationGA4Account).filter(
        OrganizationGA4Account.organization_id == org_id,
        OrganizationGA4Account.is_active == True,
    )
    if connection_id:
        active_query = active_query.filter(
            OrganizationGA4Account.oauth_connection_id == connection_id,
        )
    active_properties = {a.property_id: a for a in active_query.all()}

    for item in result:
        db_prop = active_properties.pop(item["property_id"], None)
        if db_prop:
            item["id"] = str(db_prop.id)
            item["is_active"] = True
            item["sync_enabled"] = bool(db_prop.sync_enabled)

    # Any remaining active properties weren't in the cache — add them so
    # the picker shows their state (e.g., if cache expired)
    for prop_id, db_prop in active_properties.items():
        result.append({
            "id": str(db_prop.id),
            "property_id": db_prop.property_id,
            "property_name": db_prop.property_name,
            "account_id": db_prop.account_id,
            "account_name": db_prop.account_name,
            "is_active": True,
            "sync_enabled": bool(db_prop.sync_enabled),
        })

    return result


@router.post(
    "/ga4/accounts/activate",
    dependencies=[Depends(require_access("banner_only"))],
)
async def activate_ga4_properties(
    request: GA4PropertySelectionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Activate selected GA4 properties for data syncing.
    Creates DB rows ONLY for selected properties (discovery stores in Redis, not DB).
    Sets historical_sync_status=NULL so the CPTS backend creates chunked backfill jobs.
    """
    org_id = _get_user_org_id(current_user.id, db)

    if not request.property_ids:
        raise HTTPException(status_code=400, detail="No properties selected")

    cached = _get_cached_discovered_accounts(org_id, "ga4")
    cached_props_by_id = {}
    if cached:
        for prop in cached.get("regular_accounts", []):
            cached_props_by_id[prop["property_id"]] = prop

    conn_id = request.connection_id
    if not conn_id and cached:
        conn_id = cached.get("connection_id")
    if not conn_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "ga4",
            OrganizationOAuthConnection.is_connected == True,
        ).first()
        conn_id = conn.id if conn else None

    activated = []
    for prop_id in request.property_ids:
        existing = db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == org_id,
            OrganizationGA4Account.property_id == prop_id,
        ).first()

        cached_meta = cached_props_by_id.get(prop_id, {})

        if existing:
            existing.is_active = True
            existing.sync_enabled = True
            existing.oauth_connection_id = conn_id or existing.oauth_connection_id
            if cached_meta:
                existing.property_name = cached_meta.get("property_name", existing.property_name)
                existing.account_name = cached_meta.get("account_name", existing.account_name)
                existing.account_id = cached_meta.get("account_id", existing.account_id)
            # CPTS detects NULL historical_sync_status → creates chunked backfill.
            # Set unconditionally; the row may have been pre-created by CPTS
            # during discovery with the server-side default ('pending').
            existing.historical_sync_status = None
            activated.append({
                "property_id": existing.property_id,
                "property_name": existing.property_name,
            })
        elif cached_meta:
            # See activate_google_ads_accounts comment — sql_null() is required
            # to bypass the Column(default='pending') override at flush.
            new_prop = OrganizationGA4Account(
                organization_id=org_id,
                property_id=prop_id,
                property_name=cached_meta.get("property_name", f"Property {prop_id}"),
                account_id=cached_meta.get("account_id"),
                account_name=cached_meta.get("account_name"),
                is_active=True,
                sync_enabled=True,
                historical_sync_status=sql_null(),
                oauth_connection_id=conn_id,
            )
            db.add(new_prop)
            db.flush()
            activated.append({
                "property_id": prop_id,
                "property_name": cached_meta.get("property_name", f"Property {prop_id}"),
            })
        else:
            logger.warning(f"GA4 activate: property {prop_id} not found in cache or DB for org {org_id}")

    # Deactivate any previously-active properties that were NOT re-selected
    if conn_id:
        previously_active = db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == org_id,
            OrganizationGA4Account.oauth_connection_id == conn_id,
            OrganizationGA4Account.is_active == True,
            OrganizationGA4Account.property_id.notin_(request.property_ids),
        ).all()
        for old_prop in previously_active:
            db.query(DataSyncJob).filter(
                DataSyncJob.organization_id == org_id,
                DataSyncJob.platform == "ga4",
                DataSyncJob.account_id == str(old_prop.property_id),
                DataSyncJob.status.in_(["pending", "running", "dispatched"]),
            ).update({"status": "cancelled", "error_message": "Property deselected"}, synchronize_session=False)
            old_prop.is_active = False
            old_prop.sync_enabled = False

    # Update the connection display info
    if conn_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == conn_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()
    else:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "ga4",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if conn:
        if len(activated) == 1:
            conn.account_id = str(activated[0]["property_id"])
            conn.account_name = activated[0]["property_name"]
            conn.label = activated[0]["property_name"]
        elif len(activated) > 1:
            conn.account_name = f"{len(activated)} properties selected"
            conn.label = conn.account_name

    db.commit()

    _set_discovery_status(org_id, "ga4", "completed", accounts_found=len(activated))

    logger.info(f"GA4 properties activated for org {org_id}: {len(activated)} properties")
    return {
        "message": f"{len(activated)} property(ies) activated for syncing",
        "activated": len(activated),
        "properties": activated,
    }


class AccountActionRequest(BaseModel):
    """Request to deactivate or reactivate a single account"""
    service: str  # "google_ads", "meta_ads", "ga4"
    account_id: str  # customer_id, meta account_id, or GA4 property_id


@router.post(
    "/accounts/deactivate",
    dependencies=[Depends(require_access("banner_only"))],
)
async def deactivate_account(
    request: AccountActionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Deactivate a single account and cancel its sync jobs.
    The account row is deleted so CPTS won't dispatch jobs for it.
    """
    org_id = _get_user_org_id(current_user.id, db)

    if request.service == "google_ads":
        acct = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.customer_id == int(request.account_id),
            OrganizationGoogleAdsAccount.is_manager_account == False,
        ).first()
        platform = "google_ads"
        acct_id_str = request.account_id
    elif request.service == "meta_ads":
        acct = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id == request.account_id,
        ).first()
        platform = "meta_ads"
        acct_id_str = request.account_id
    elif request.service == "ga4":
        acct = db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == org_id,
            OrganizationGA4Account.property_id == request.account_id,
        ).first()
        platform = "ga4"
        acct_id_str = request.account_id
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported service: {request.service}")

    if not acct:
        raise HTTPException(status_code=404, detail="Account not found")

    # Cancel pending/running/dispatched sync jobs for this specific account
    jobs_cancelled = db.query(DataSyncJob).filter(
        DataSyncJob.organization_id == org_id,
        DataSyncJob.platform == platform,
        DataSyncJob.account_id == acct_id_str,
        DataSyncJob.status.in_(["pending", "running", "dispatched"]),
    ).update({"status": "cancelled", "error_message": "Account deactivated by user"}, synchronize_session=False)

    # Delete the account row so CPTS won't dispatch for it
    conn_id = getattr(acct, 'oauth_connection_id', None)
    db.delete(acct)

    # Update connection label to reflect remaining active accounts
    if conn_id and request.service == "google_ads":
        remaining = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.oauth_connection_id == conn_id,
            OrganizationGoogleAdsAccount.is_active == True,
            OrganizationGoogleAdsAccount.is_manager_account == False,
        ).all()
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == conn_id,
        ).first()
        if conn:
            if len(remaining) == 1:
                conn.account_name = remaining[0].customer_name
                conn.label = remaining[0].customer_name
            elif len(remaining) > 1:
                conn.account_name = f"{len(remaining)} accounts selected"
                conn.label = conn.account_name
            elif len(remaining) == 0:
                conn.account_name = "No accounts selected"
                conn.label = conn.account_name

    db.commit()
    logger.info(f"Account {acct_id_str} deactivated for org {org_id}, {jobs_cancelled} jobs cancelled")
    return {"message": "Account deactivated", "account_id": acct_id_str, "jobs_cancelled": jobs_cancelled}


@router.post(
    "/accounts/reactivate",
    dependencies=[Depends(require_access("banner_only"))],
)
async def reactivate_account(
    request: AccountActionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Reactivate a previously deactivated account.
    For Google Ads, the user must re-do OAuth discovery to re-add deleted accounts.
    This endpoint handles accounts that still exist in the DB (Meta, GA4).
    """
    org_id = _get_user_org_id(current_user.id, db)

    if request.service == "google_ads":
        acct = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.customer_id == int(request.account_id),
        ).first()
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found. Re-connect via OAuth to rediscover accounts.")
        acct.is_active = True
        acct.sync_enabled = True
        platform = "google_ads"
        acct_id_str = request.account_id
    elif request.service == "meta_ads":
        acct = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id == request.account_id,
        ).first()
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        acct.is_active = True
        acct.sync_enabled = True
        platform = "meta_ads"
        acct_id_str = request.account_id
    elif request.service == "ga4":
        acct = db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == org_id,
            OrganizationGA4Account.property_id == request.account_id,
        ).first()
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        acct.is_active = True
        acct.sync_enabled = True
        platform = "ga4"
        acct_id_str = request.account_id
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported service: {request.service}")

    # Create backfill job if none pending/running
    existing_job = db.query(DataSyncJob).filter(
        DataSyncJob.organization_id == org_id,
        DataSyncJob.platform == platform,
        DataSyncJob.account_id == acct_id_str,
        DataSyncJob.status.in_(["pending", "running"]),
    ).first()

    if not existing_job:
        job = DataSyncJob(
            organization_id=org_id,
            platform=platform,
            job_type="historical_backfill",
            account_id=acct_id_str,
            status="pending",
            date_start=date.today() - timedelta(days=3 * 365),
            date_end=date.today(),
            worker_codebase="cpts" if platform in ("google_ads", "ga4") else "meta_pipeline",
        )
        db.add(job)

    db.commit()
    logger.info(f"Account {acct_id_str} reactivated for org {org_id}")
    return {"message": "Account reactivated", "account_id": acct_id_str}


@router.get("/oauth/ga4/authorize", response_model=OAuthUrlResponse)
async def ga4_authorize(
    redirect_after: Optional[str] = None,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Get Google Analytics 4 OAuth authorization URL.

    Uses the same Google OAuth Client as Google Ads (shared credentials).
    Pass connection_id to reconnect an existing connection.
    """
    logger.info(f"GA4 OAuth authorize requested by user: {current_user.id}")

    if not settings.GOOGLE_SAAS_CLIENT_ID or not settings.GOOGLE_SAAS_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="GA4 OAuth not configured. Please contact support.",
        )

    org_id = _get_user_org_id(current_user.id, db)
    state_token = create_oauth_state(
        user_id=current_user.id,
        organization_id=org_id,
        service="ga4",
        redirect_after=redirect_after,
        connection_id=connection_id,
    )

    params = {
        "client_id": settings.GOOGLE_SAAS_CLIENT_ID,
        "redirect_uri": settings.GA4_OAUTH_REDIRECT_URI,
        "scope": "https://www.googleapis.com/auth/analytics.readonly https://www.googleapis.com/auth/analytics",
        "response_type": "code",
        "state": state_token,
        "access_type": "offline",
        "prompt": "consent",
    }
    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"
    return OAuthUrlResponse(auth_url=auth_url)


@router.get("/oauth/ga4/callback")
async def ga4_callback(
    background_tasks: BackgroundTasks,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Handle GA4 OAuth callback.

    Exchanges authorization code for tokens, discovers accessible GA4 properties,
    and creates data_sync_jobs for backfill.
    """
    logger.info(f"GA4 OAuth callback received: code={bool(code)}, error={error}")

    if error:
        logger.warning(f"GA4 OAuth error: {error} - {error_description}")
        error_msg = urllib.parse.quote(error_description or error)
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=ga4_oauth_failed&message={error_msg}"
        )

    if not code or not state:
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=ga4_oauth_failed&message=Missing+authorization+code"
        )

    state_data = consume_oauth_state(state, expected_service="ga4")
    if not state_data:
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=ga4_oauth_failed&message=Invalid+or+expired+session"
        )

    user_id = int(state_data["user_id"])
    org_id = state_data["organization_id"]

    # Activate RLS for this org so INSERT/SELECT on tenant-isolated tables works
    activate_rls(db, org_id)

    # Exchange code for tokens
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            token_response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.GOOGLE_SAAS_CLIENT_ID,
                    "client_secret": settings.GOOGLE_SAAS_CLIENT_SECRET,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.GA4_OAUTH_REDIRECT_URI,
                },
            )
            if token_response.status_code != 200:
                logger.error(f"GA4 token exchange failed: status={token_response.status_code}")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=ga4_oauth_failed&message=Token+exchange+failed"
                )

            token_data = token_response.json()
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")

            if not access_token:
                logger.error("No access token in GA4 response")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=ga4_oauth_failed&message=No+access+token+received"
                )
    except Exception as e:
        logger.error(f"GA4 token exchange error: {e}")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=ga4_oauth_failed&message=Connection+error"
        )

    # Store tokens — reconnect existing or create new connection
    now = datetime.utcnow()
    reconnect_id = state_data.get("connection_id")
    conn = None

    ga4_scopes = [
        "https://www.googleapis.com/auth/analytics.readonly",
        "https://www.googleapis.com/auth/analytics",
    ]

    if reconnect_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == reconnect_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()

    if conn:
        conn.set_access_token(access_token)
        if refresh_token:
            conn.set_refresh_token(refresh_token)
        conn.scopes = ga4_scopes
        conn.is_connected = True
        conn.is_healthy = True
        conn.connected_at = now
        conn.last_refresh_at = now
        conn.error_message = None
        conn.updated_at = now
        conn.connected_by_user_id = user_id
    else:
        conn = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=user_id,
            service="ga4",
            scopes=ga4_scopes,
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now,
        )
        conn.set_access_token(access_token)
        if refresh_token:
            conn.set_refresh_token(refresh_token)
        db.add(conn)
        db.flush()

    connection_id = conn.id  # Capture before commit expires the object (RLS hides it on refresh)
    db.commit()
    logger.info(f"GA4 OAuth connected for org {org_id}, connection {connection_id}")

    # Run property discovery in background
    background_tasks.add_task(_discover_ga4_properties, org_id, connection_id)

    redirect_after = state_data.get("redirect_after")
    if redirect_after:
        return RedirectResponse(url=f"{redirect_after}?ga4=connected")
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&ga4=connected"
    )


# All OAuth state is now managed via Redis (oauth_state_service).
# The service has its own in-memory fallback if Redis is unavailable.


@router.get("/oauth/salesforce/authorize", response_model=OAuthUrlResponse)
async def salesforce_authorize(
    redirect_after: Optional[str] = None,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get Salesforce OAuth authorization URL.

    User will be redirected to Salesforce to grant access.
    The Connected App must have "Refresh Token Policy" set to "Refresh token is valid until revoked"
    for permanent access.

    Pass connection_id to reconnect an existing connection instead of creating a new one.
    """
    logger.info(f"Salesforce OAuth authorize requested by user: {current_user.id}")

    # Check if Salesforce OAuth is configured
    if not settings.SALESFORCE_CLIENT_ID or not settings.SALESFORCE_CLIENT_SECRET:
        logger.error("Salesforce OAuth not configured - missing SALESFORCE_CLIENT_ID or SALESFORCE_CLIENT_SECRET")
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Salesforce OAuth not configured. Please contact support."
        )

    # Generate secure state parameter (CSRF protection) via Redis
    org_id = _get_user_org_id(current_user.id, db)
    state = create_oauth_state(
        user_id=current_user.id,
        organization_id=org_id,
        service="salesforce",
        redirect_after=redirect_after,
        connection_id=connection_id,
    )

    # Build OAuth authorization URL
    # https://help.salesforce.com/s/articleView?id=sf.remoteaccess_oauth_web_server_flow.htm
    params = {
        "client_id": settings.SALESFORCE_CLIENT_ID,
        "redirect_uri": settings.SALESFORCE_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "state": state
        # Scope omitted — defaults to Connected App's configured scopes.
        # The Connected App MUST have "Perform requests at any time
        # (refresh_token, offline_access)" enabled to return a refresh token.
    }

    auth_url = f"https://login.salesforce.com/services/oauth2/authorize?{urllib.parse.urlencode(params)}"

    logger.info(f"Generated Salesforce OAuth URL for user {current_user.id}")

    return OAuthUrlResponse(auth_url=auth_url)


@router.get("/oauth/salesforce/callback")
async def salesforce_callback(
    background_tasks: BackgroundTasks,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Handle Salesforce OAuth callback.

    Exchanges authorization code for access token and refresh token.
    Stores the refresh token (which doesn't expire if Connected App is configured correctly).
    """
    logger.info(f"Salesforce OAuth callback received: code={bool(code)}, error={error}")

    # Handle OAuth errors
    if error:
        logger.warning(f"Salesforce OAuth error: {error} - {error_description}")
        error_msg = urllib.parse.quote(error_description or error)
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message={error_msg}"
        )

    if not code or not state:
        logger.warning("Salesforce OAuth callback missing code or state")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message=Missing+authorization+code"
        )

    # Validate state (CSRF protection) via Redis
    state_data = consume_oauth_state(state, expected_service="salesforce")
    if not state_data:
        logger.warning(f"Salesforce OAuth invalid or expired state: {state[:20]}...")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message=Invalid+or+expired+session"
        )

    user_id = int(state_data["user_id"])
    logger.info(f"Salesforce OAuth callback for user: {user_id}")

    # Exchange code for tokens
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            token_response = await client.post(
                "https://login.salesforce.com/services/oauth2/token",
                data={
                    "grant_type": "authorization_code",
                    "client_id": settings.SALESFORCE_CLIENT_ID,
                    "client_secret": settings.SALESFORCE_CLIENT_SECRET,
                    "redirect_uri": settings.SALESFORCE_OAUTH_REDIRECT_URI,
                    "code": code
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            )

            if token_response.status_code != 200:
                # SECURITY: Don't log response body as it may contain tokens
                logger.error(f"Salesforce token exchange failed: status={token_response.status_code}")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message=Token+exchange+failed"
                )

            token_data = token_response.json()
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")
            instance_url = token_data.get("instance_url")

            if not access_token:
                # SECURITY: Don't log token_data as it may contain partial credentials
                logger.error("No access token in Salesforce response")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message=No+access+token+received"
                )

            if not refresh_token:
                logger.error("No refresh token in Salesforce response - CPTS sync will fail without it")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message=No+refresh+token+received.+Please+try+again."
                )

            logger.info(f"Salesforce token exchange successful, instance: {instance_url}")

            # Get user/org info using the access token
            identity_url = token_data.get("id")
            org_name = "Salesforce"
            username = ""

            if identity_url:
                try:
                    identity_response = await client.get(
                        identity_url,
                        headers={"Authorization": f"Bearer {access_token}"}
                    )
                    if identity_response.status_code == 200:
                        identity_data = identity_response.json()
                        org_name = identity_data.get("organization_id", "Salesforce")
                        username = identity_data.get("username", "")
                        display_name = identity_data.get("display_name", username)
                        logger.info(f"Salesforce identity: {display_name} ({username})")
                except Exception as e:
                    logger.warning(f"Failed to fetch Salesforce identity: {e}")

    except Exception as e:
        logger.error(f"Salesforce OAuth token exchange error: {e}")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?tab=connections&error=salesforce_oauth_failed&message=Connection+error"
        )

    # Get org_id from state
    org_id = state_data.get("organization_id")

    # Activate RLS for this org so INSERT/SELECT on tenant-isolated tables works
    activate_rls(db, org_id)

    # Reconnect existing connection or create new one
    reconnect_id = state_data.get("connection_id")
    conn = None
    if reconnect_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == reconnect_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()

    now = datetime.utcnow()
    label = f"Salesforce ({username})" if username else "Salesforce"

    if conn:
        # Reconnect: update existing connection
        conn.set_access_token(access_token)
        conn.set_refresh_token(refresh_token)
        conn.account_id = instance_url
        conn.account_name = label
        conn.label = label
        conn.token_expires_at = None
        conn.scopes = ["api", "refresh_token", "offline_access"]
        conn.is_connected = True
        conn.is_healthy = True
        conn.connected_at = now
        conn.last_refresh_at = now
        conn.error_message = None
        conn.updated_at = now
        conn.connected_by_user_id = user_id
    else:
        # New connection
        conn = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=user_id,
            service="salesforce",
            account_id=instance_url,
            account_name=label,
            label=label,
            token_expires_at=None,
            scopes=["api", "refresh_token", "offline_access"],
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now,
        )
        conn.set_access_token(access_token)
        conn.set_refresh_token(refresh_token)
        db.add(conn)

    db.commit()

    logger.info(f"Salesforce OAuth connected for org {org_id}: {instance_url}")

    # Run initial Salesforce setup as a FastAPI background task — discovery
    # (objects + fields + auto-mapping) followed by a backfill DataSyncJob row
    # that the CPTS poller picks up via DB. Mirrors the inline pattern used by
    # Google Ads / GA4 discovery (no celery, no Redis broker hop). The work
    # was previously dispatched to a celery task that lived in CPTS's codebase
    # — but our broker (clearpath-redis) is separate from CPTS's worker broker
    # (clarion-redis), so dispatched tasks never reached CPTS workers.
    background_tasks.add_task(
        _discover_salesforce_objects,
        organization_id=str(org_id),
        connection_id=str(conn.id),
    )
    logger.info(f"Scheduled inline Salesforce discovery for org {org_id}")

    # Redirect to Salesforce mapping wizard for field/stage configuration
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/saas/salesforce-mapping?new=true"
    )


# =============================================================================
# Connection Management Endpoints
# =============================================================================

@router.get("/connections/status", response_model=ConnectionStatusResponse)
async def get_connection_status(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get status of all service connections.

    Returns both per-service aggregated status (backwards compat) and
    a `connections` list with details for each individual connection
    (supports multiple connections per service).
    """
    # Fetch all connections for user's organization
    org_id = _get_user_org_id(current_user.id, db)
    all_connections = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id
    ).all()

    # Build per-service aggregated status (connected if ANY connection for that service is connected)
    service_groups = {}
    for c in all_connections:
        service_groups.setdefault(c.service, []).append(c)

    # Latest data-sync timestamp per platform — sourced from each platform's
    # per-account table (`last_sync_at`), which sync workers update on every
    # successful pull. This is more accurate than `data_sync_jobs.completed_at`,
    # which only records explicit job rows (backfills, manual triggers) and
    # misses the daily incremental syncs that actually refresh the data.
    last_sync_by_platform: dict[str, datetime] = {}

    def _max_sync(model, scope=None) -> datetime | None:
        q = db.query(sa_func.max(model.last_sync_at)).filter(
            model.organization_id == org_id
        )
        if scope is not None:
            q = q.filter(scope)
        return q.scalar()

    gads_last = _max_sync(OrganizationGoogleAdsAccount, OrganizationGoogleAdsAccount.is_active == True)
    if gads_last is not None:
        last_sync_by_platform["google_ads"] = gads_last

    meta_last = _max_sync(OrganizationMetaAdsAccount, OrganizationMetaAdsAccount.is_active == True)
    if meta_last is not None:
        last_sync_by_platform["meta_ads"] = meta_last

    ga4_last = _max_sync(OrganizationGA4Account, OrganizationGA4Account.is_active == True)
    if ga4_last is not None:
        last_sync_by_platform["ga4"] = ga4_last

    sf_last = _max_sync(OrganizationSalesforceObject, OrganizationSalesforceObject.sync_enabled == True)
    if sf_last is not None:
        last_sync_by_platform["salesforce"] = sf_last

    # CTM has no per-account sync timestamp on a dedicated model — fall back to
    # the most recent completed DataSyncJob for ctm only.
    ctm_last = db.query(sa_func.max(DataSyncJob.completed_at)).filter(
        DataSyncJob.organization_id == org_id,
        DataSyncJob.platform == "ctm",
        DataSyncJob.status == "completed",
        DataSyncJob.completed_at.isnot(None),
    ).scalar()
    if ctm_last is not None:
        last_sync_by_platform["ctm"] = ctm_last

    def get_status(service: str) -> ServiceConnectionStatus:
        conns = service_groups.get(service, [])
        if not conns:
            return ServiceConnectionStatus(connected=False, healthy=False)
        any_connected = any(c.is_connected for c in conns)
        any_healthy = any(c.is_healthy for c in conns)
        # Use the most recent connected_at
        connected_at = max((c.connected_at for c in conns if c.connected_at), default=None)
        last_refresh = max((c.last_refresh_at for c in conns if c.last_refresh_at), default=None)
        # Show first error if any unhealthy
        error_msg = next((c.error_message for c in conns if c.error_message), None)
        return ServiceConnectionStatus(
            connected=any_connected,
            healthy=any_healthy,
            connected_at=connected_at,
            last_refresh=last_refresh,
            last_data_sync_at=last_sync_by_platform.get(service),
            error_message=error_msg,
        )

    # Build discovered accounts lists per connection
    discovered_accounts_map: dict[str, list[DiscoveredAccount]] = {}

    # Google Ads accounts — active non-MCC accounts with grouping data
    # First build MCC name lookup for parent_name
    mcc_name_map = {}
    mcc_rows = db.query(
        OrganizationGoogleAdsAccount.customer_id,
        OrganizationGoogleAdsAccount.customer_name,
    ).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
        OrganizationGoogleAdsAccount.is_manager_account == True,
    ).all()
    for mcc_cid, mcc_name in mcc_rows:
        mcc_name_map[str(mcc_cid)] = mcc_name

    gads_rows = db.query(
        OrganizationGoogleAdsAccount.oauth_connection_id,
        OrganizationGoogleAdsAccount.customer_id,
        OrganizationGoogleAdsAccount.customer_name,
        OrganizationGoogleAdsAccount.is_active,
        OrganizationGoogleAdsAccount.access_level,
    ).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
        OrganizationGoogleAdsAccount.oauth_connection_id.isnot(None),
        OrganizationGoogleAdsAccount.is_active == True,
        OrganizationGoogleAdsAccount.is_manager_account == False,
    ).all()
    for conn_id, cust_id, cust_name, is_active, access_level in gads_rows:
        parent_id = None
        parent_name = None
        if access_level and access_level.startswith("mcc_child:"):
            parent_id = access_level.split(":", 1)[1]
            parent_name = mcc_name_map.get(parent_id)
        discovered_accounts_map.setdefault(conn_id, []).append(
            DiscoveredAccount(
                id=str(cust_id),
                name=cust_name,
                is_active=is_active,
                access_level=access_level,
                parent_id=parent_id,
                parent_name=parent_name,
            )
        )

    # Meta Ads accounts
    meta_rows = db.query(
        OrganizationMetaAdsAccount.oauth_connection_id,
        OrganizationMetaAdsAccount.account_id,
        OrganizationMetaAdsAccount.account_name,
        OrganizationMetaAdsAccount.is_active,
    ).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
        OrganizationMetaAdsAccount.oauth_connection_id.isnot(None),
        OrganizationMetaAdsAccount.is_active == True,
    ).all()
    for conn_id, acct_id, acct_name, is_active in meta_rows:
        discovered_accounts_map.setdefault(conn_id, []).append(
            DiscoveredAccount(id=acct_id, name=acct_name, is_active=is_active)
        )

    # GA4 accounts
    ga4_rows = db.query(
        OrganizationGA4Account.oauth_connection_id,
        OrganizationGA4Account.property_id,
        OrganizationGA4Account.property_name,
        OrganizationGA4Account.is_active,
    ).filter(
        OrganizationGA4Account.organization_id == org_id,
        OrganizationGA4Account.oauth_connection_id.isnot(None),
        OrganizationGA4Account.is_active == True,
    ).all()
    for conn_id, prop_id, prop_name, is_active in ga4_rows:
        discovered_accounts_map.setdefault(conn_id, []).append(
            DiscoveredAccount(id=prop_id, name=prop_name, is_active=is_active)
        )

    connections_detail = [
        ServiceConnectionDetail(
            id=c.id,
            service=c.service,
            label=c.label,
            account_id=c.account_id,
            account_name=c.account_name,
            connected=c.is_connected,
            healthy=c.is_healthy,
            connected_at=c.connected_at,
            last_refresh=c.last_refresh_at,
            error_message=c.error_message,
            discovered_accounts=discovered_accounts_map.get(c.id, []),
            discovered_accounts_count=len(discovered_accounts_map.get(c.id, [])),
        )
        for c in all_connections
    ]

    return ConnectionStatusResponse(
        google_ads=get_status("google_ads"),
        ga4=get_status("ga4"),
        meta_ads=get_status("meta_ads"),
        ctm=get_status("ctm"),
        salesforce=get_status("salesforce"),
        connections=connections_detail,
    )


@router.post(
    "/connections/{service}/test",
    dependencies=[Depends(require_access("banner_only"))],
)
async def test_connection(
    service: str,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Test a service connection health.

    Pass connection_id to test a specific connection. Otherwise tests
    the first healthy connection for that service.
    """
    valid_services = ["google_ads", "ga4", "salesforce", "ctm", "meta_ads"]
    if service not in valid_services:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid service. Must be one of: {valid_services}"
        )

    # Find connection
    org_id = _get_user_org_id(current_user.id, db)
    if connection_id:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()
    else:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == service,
        ).first()

    if not connection or not connection.is_connected:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active connection found for {service}"
        )

    logger.info(f"Testing {service} connection {connection.id} for user: {current_user.id}")

    # Validate connection and refresh token if needed
    is_valid, error_message = await validate_and_refresh_connection(connection, db)

    if not is_valid:
        return {
            "service": service,
            "connection_id": connection.id,
            "healthy": False,
            "message": f"Connection test failed: {error_message}",
            "requires_reauth": "expired" in error_message.lower() or "revoked" in error_message.lower()
        }

    return {"service": service, "connection_id": connection.id, "healthy": True, "message": "Connection test passed"}


def _cleanup_on_disconnect(
    db: Session,
    org_id: str,
    service: str,
    connection_id: Optional[str] = None,
) -> dict:
    """
    Clean up account records and sync jobs when a service is disconnected.

    - Cancels pending/running DataSyncJobs for the service
    - Deactivates discovered account records
    - Returns counts of affected records
    """
    # Map service to platform name used in DataSyncJob
    platform_map = {
        "google_ads": "google_ads",
        "ga4": "ga4",
        "meta_ads": "meta_ads",
        "salesforce": "salesforce",
        "ctm": "ctm",
    }
    platform = platform_map.get(service, service)

    # 1. Cancel pending/running sync jobs for this platform
    jobs_cancelled = db.query(DataSyncJob).filter(
        DataSyncJob.organization_id == org_id,
        DataSyncJob.platform == platform,
        DataSyncJob.status.in_(["pending", "running"]),
    ).update(
        {"status": "cancelled", "error_message": "Disconnected by user", "updated_at": datetime.utcnow()},
        synchronize_session="fetch",
    )

    # 2. Deactivate discovered account records
    accounts_deactivated = 0
    if service == "google_ads":
        acct_filter = [OrganizationGoogleAdsAccount.organization_id == org_id]
        if connection_id:
            acct_filter.append(OrganizationGoogleAdsAccount.oauth_connection_id == connection_id)
        accounts_deactivated = db.query(OrganizationGoogleAdsAccount).filter(
            *acct_filter
        ).update({"is_active": False, "sync_enabled": False}, synchronize_session="fetch")

    elif service == "meta_ads":
        acct_filter = [OrganizationMetaAdsAccount.organization_id == org_id]
        if connection_id:
            acct_filter.append(OrganizationMetaAdsAccount.oauth_connection_id == connection_id)
        accounts_deactivated = db.query(OrganizationMetaAdsAccount).filter(
            *acct_filter
        ).update({"is_active": False}, synchronize_session="fetch")

        page_filter = [OrganizationMetaPage.organization_id == org_id]
        if connection_id:
            page_filter.append(OrganizationMetaPage.oauth_connection_id == connection_id)
        page_rows = db.query(OrganizationMetaPage).filter(*page_filter).all()
        for p in page_rows:
            if p.is_subscribed and p.page_access_token_encrypted:
                try:
                    page_token = p.get_page_access_token()
                    with httpx.Client(timeout=15.0) as client:
                        client.delete(
                            f"https://graph.facebook.com/v21.0/{p.page_id}/subscribed_apps",
                            params={"access_token": page_token},
                        )
                except Exception as unsub_err:
                    logger.warning(
                        f"Disconnect: failed to unsubscribe page {p.page_id} "
                        f"for org {org_id}: {unsub_err}"
                    )
            db.delete(p)
        pages_removed = len(page_rows)

    elif service == "ga4":
        acct_filter = [OrganizationGA4Account.organization_id == org_id]
        if connection_id:
            acct_filter.append(OrganizationGA4Account.oauth_connection_id == connection_id)
        accounts_deactivated = db.query(OrganizationGA4Account).filter(
            *acct_filter
        ).update({"is_active": False}, synchronize_session="fetch")

    pages_removed = locals().get("pages_removed", 0)
    logger.info(
        f"Disconnect cleanup for {service} org={org_id}: "
        f"cancelled {jobs_cancelled} jobs, deactivated {accounts_deactivated} accounts, "
        f"removed {pages_removed} meta pages"
    )

    return {
        "jobs_cancelled": jobs_cancelled,
        "accounts_deactivated": accounts_deactivated,
        "pages_removed": pages_removed,
    }


@router.delete(
    "/connections/{service}",
    dependencies=[Depends(require_access("banner_only"))],
)
async def disconnect_service(
    service: str,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Disconnect a service.

    Pass connection_id to disconnect a specific connection.
    Without it, disconnects ALL connections for that service.

    Cleanup performed:
    1. Cancel any pending/running DataSyncJobs for the affected accounts
    2. Deactivate discovered account records
    3. Delete the OAuth connection (tokens are purged)
    """
    valid_services = ["google_ads", "ga4", "salesforce", "ctm", "meta_ads"]
    if service not in valid_services:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid service. Must be one of: {valid_services}"
        )

    org_id = _get_user_org_id(current_user.id, db)

    if connection_id:
        # Disconnect specific connection
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == service,
        ).first()

        if not connection:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No connection found for {service} with id {connection_id}"
            )

        cleanup = _cleanup_on_disconnect(db, org_id, service, connection_id=connection_id)
        log_audit(db, org_id, current_user.id, ACTION_DELETE, "oauth_connection",
                  resource_id=connection_id,
                  changes={"service": service})
        db.delete(connection)
        db.commit()
        logger.info(
            f"Disconnected {service} connection {connection_id} for user: {current_user.id} "
            f"(cancelled {cleanup['jobs_cancelled']} jobs, deactivated {cleanup['accounts_deactivated']} accounts)"
        )

        return {
            "message": f"{service} connection disconnected successfully",
            "connection_id": connection_id,
            **cleanup,
        }
    else:
        # Disconnect ALL connections for this service (backwards compat)
        connections = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == service,
        ).all()

        if not connections:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No connection found for {service}"
            )

        cleanup = _cleanup_on_disconnect(db, org_id, service)
        count = len(connections)
        log_audit(db, org_id, current_user.id, ACTION_DELETE, "oauth_connection",
                  changes={"service": service, "count": count})
        for c in connections:
            db.delete(c)
        db.commit()

        if count > 1:
            logger.warning(f"Disconnected ALL {count} {service} connections for user: {current_user.id} (no connection_id specified)")
        else:
            logger.info(f"Disconnected {service} for user: {current_user.id}")

        return {"message": f"{service} disconnected successfully", "count": count, **cleanup}


@router.post(
    "/connections/ctm",
    dependencies=[Depends(require_access("banner_only"))],
)
async def connect_ctm(
    request: CTMConnectionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Connect Call Tracking Metrics using API credentials (not OAuth).

    Validates credentials against the CTM API before storing.
    Stores access_key:secret_key as base64-encoded token (matching CPTS worker expectations).
    """
    logger.info(f"CTM connection attempt for user: {current_user.id}")

    # Validate credentials against CTM API
    auth_token = base64.b64encode(f"{request.api_key}:{request.api_secret}".encode()).decode()
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            # Try agency endpoint first
            url = "https://api.calltrackingmetrics.com/api/v1/accounts.json"
            if request.account_id:
                validate_path_segment(request.account_id, "account_id")
                url = f"https://api.calltrackingmetrics.com/api/v1/accounts/{request.account_id}.json"
            resp = await client.get(url, headers={"Authorization": f"Basic {auth_token}"})
            if resp.status_code not in (200, 201):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid CTM credentials. Please verify your API key, secret, and account ID.",
                )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="CTM API did not respond. Please try again.",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CTM validation error: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not connect to CTM API.",
        )

    # Auto-populate account_id from API response if not explicitly provided.
    # When no account_id is given we call the agency list endpoint; parse the
    # first account so that DataSyncJob.account_id is never None.
    effective_account_id = request.account_id
    if not effective_account_id:
        try:
            data = resp.json()
            accounts = data.get("accounts", [])
            if isinstance(accounts, list) and accounts:
                first_id = accounts[0].get("id")
                if first_id:
                    effective_account_id = str(first_id)
        except Exception:
            pass  # Non-blocking: leave as None if parse fails

    org_id = _get_user_org_id(current_user.id, db)
    now = datetime.utcnow()

    # Reconnect existing connection or create new one
    conn = None
    if request.connection_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == request.connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()

    if conn:
        # Reconnect: update existing connection
        conn.set_access_token(auth_token)
        conn.account_id = effective_account_id
        conn.is_connected = True
        conn.is_healthy = True
        conn.connected_at = now
        conn.updated_at = now
        conn.connected_by_user_id = current_user.id
        conn.error_message = None
    else:
        # New connection
        conn = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=current_user.id,
            service="ctm",
            account_id=effective_account_id,
            is_connected=True,
            is_healthy=True,
            connected_at=now,
        )
        conn.set_access_token(auth_token)
        db.add(conn)

    # CPTS backend detects accounts with historical_sync_status IS NULL
    # and creates properly chunked backfill jobs with dynamic date detection

    log_audit(db, org_id, current_user.id, ACTION_CREATE, "oauth_connection",
              resource_id=conn.id if hasattr(conn, 'id') else None,
              changes={"service": "ctm"})
    db.commit()
    logger.info(f"CTM connected for user: {current_user.id}, org: {org_id}")

    return {"message": "CTM connected successfully", "service": "ctm", "connected": True}


# =============================================================================
# Meta (Facebook) Ads - System User Token Connection
# =============================================================================

@router.post(
    "/connections/meta-ads/token",
    dependencies=[Depends(require_access("banner_only"))],
)
async def connect_meta_with_token(
    request: MetaTokenConnectionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Connect Meta Ads using a System User access token.

    Validates the token, stores the OAuth connection, and discovers
    all accessible ad accounts. The user then selects which account(s)
    to sync via the MetaAccountPicker (select-account endpoint).
    """
    logger.info(f"Meta token connection attempt for user: {current_user.id}")

    ad_accounts = []

    # Validate the token and discover ad accounts
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Verify the token is valid
            me_response = await client.get(
                "https://graph.facebook.com/v18.0/me",
                params={"access_token": request.access_token}
            )

            if me_response.status_code != 200:
                error_data = me_response.json().get("error", {})
                error_message = error_data.get("message", "Invalid token")
                logger.warning(f"Meta token validation failed: {error_message}")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid token: {error_message}"
                )

            # Discover all accessible ad accounts
            accounts_response = await client.get(
                "https://graph.facebook.com/v18.0/me/adaccounts",
                params={
                    "access_token": request.access_token,
                    "fields": "id,name,account_status,currency,business_name"
                }
            )

            if accounts_response.status_code == 200:
                accounts_data = accounts_response.json().get("data", [])
                ad_accounts = [
                    {
                        "id": acc["id"],
                        "name": acc.get("name", "Unknown"),
                        "business_name": acc.get("business_name"),
                        "currency": acc.get("currency"),
                        "status": "active" if acc.get("account_status") == 1 else "inactive",
                    }
                    for acc in accounts_data
                ]
                logger.info(f"Discovered {len(ad_accounts)} ad accounts for user {current_user.id}")
            else:
                logger.warning(f"Failed to fetch ad accounts: {accounts_response.text}")

            if not ad_accounts:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No ad accounts found for this token. Make sure the System User has access to at least one ad account."
                )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Meta token validation error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error validating token. Please try again."
        )

    # Reconnect existing connection or create new one
    org_id = _get_user_org_id(current_user.id, db)
    conn = None
    if request.connection_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == request.connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()

    now = datetime.utcnow()

    if conn:
        # Reconnect: update existing connection
        conn.set_access_token(request.access_token)
        conn.token_expires_at = None  # System User tokens don't expire
        conn.account_id = None  # Will be set when user selects account
        conn.account_name = None
        conn.label = None
        conn.scopes = ["ads_read", "ads_management"]
        conn.is_connected = True
        conn.is_healthy = True
        conn.connected_at = now
        conn.last_refresh_at = now
        conn.error_message = None
        conn.updated_at = now
        conn.connected_by_user_id = current_user.id
    else:
        # New connection
        conn = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=current_user.id,
            service="meta_ads",
            token_expires_at=None,  # System User tokens don't expire
            account_id=None,  # Will be set when user selects account
            account_name=None,
            scopes=["ads_read", "ads_management"],
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now,
        )
        conn.set_access_token(request.access_token)
        db.add(conn)

    db.flush()
    connection_id = conn.id  # Capture before commit expires the object (RLS hides it on refresh)
    db.commit()

    logger.info(f"Meta Ads connected via token for org {org_id}, connection {connection_id}, found {len(ad_accounts)} accounts")

    return {
        "message": "Meta Ads token validated successfully",
        "service": "meta_ads",
        "connected": True,
        "connection_id": connection_id,
        "accounts": ad_accounts,
        "expires": "never"
    }


# =============================================================================
# Meta (Facebook) Ads OAuth (Legacy - kept for backwards compatibility)
# =============================================================================



@router.get("/oauth/meta-ads/authorize", response_model=OAuthUrlResponse)
async def meta_ads_authorize(
    request: Request,
    redirect_after: Optional[str] = None,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get Meta Ads OAuth authorization URL.

    Returns the URL to redirect user to Facebook for authorization.
    Required scopes: ads_read, ads_management, business_management

    Pass connection_id to reconnect an existing connection instead of creating a new one.
    """
    logger.info(f"Meta Ads OAuth authorize requested by user: {current_user.id}")

    # Check if Meta OAuth is configured
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        logger.error("Meta OAuth not configured - missing META_APP_ID or META_APP_SECRET")
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Meta Ads OAuth not configured. Please contact support."
        )

    # Generate secure state parameter (CSRF protection) via Redis
    org_id = _get_user_org_id(current_user.id, db)
    state = create_oauth_state(
        user_id=current_user.id,
        organization_id=org_id,
        service="meta_ads",
        redirect_after=redirect_after,
        connection_id=connection_id,
    )

    # Build OAuth authorization URL
    # https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow
    params = {
        "client_id": settings.META_APP_ID,
        "redirect_uri": settings.META_OAUTH_REDIRECT_URI,
        "state": state,
        "scope": settings.META_OAUTH_SCOPES,
        "response_type": "code"
    }

    auth_url = f"https://www.facebook.com/v18.0/dialog/oauth?{urllib.parse.urlencode(params)}"

    logger.info(f"Generated Meta OAuth URL for user {current_user.id}")

    return OAuthUrlResponse(auth_url=auth_url)


@router.get("/oauth/meta-ads/callback")
async def meta_ads_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Handle Meta Ads OAuth callback.

    Exchanges authorization code for access token and stores connection.
    """
    logger.info(f"Meta Ads OAuth callback received: code={bool(code)}, error={error}")

    # Handle OAuth errors
    if error:
        logger.warning(f"Meta OAuth error: {error} - {error_description}")
        # Redirect to frontend with error
        error_msg = urllib.parse.quote(error_description or error)
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message={error_msg}"
        )

    if not code or not state:
        logger.warning("Meta OAuth callback missing code or state")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message=Missing+authorization+code"
        )

    # Validate state (CSRF protection) via Redis
    state_data = consume_oauth_state(state, expected_service="meta_ads")
    if not state_data:
        logger.warning(f"Meta OAuth invalid or expired state: {state[:20]}...")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message=Invalid+or+expired+session"
        )

    user_id = int(state_data["user_id"])
    org_id = state_data.get("organization_id")
    logger.info(f"Meta OAuth callback for user: {user_id}, org: {org_id}")

    # Activate RLS for this org so INSERT/SELECT on tenant-isolated tables works
    if org_id:
        activate_rls(db, org_id)

    # Exchange code for access token
    try:
        async with httpx.AsyncClient() as client:
            token_response = await client.get(
                "https://graph.facebook.com/v18.0/oauth/access_token",
                params={
                    "client_id": settings.META_APP_ID,
                    "client_secret": settings.META_APP_SECRET,
                    "redirect_uri": settings.META_OAUTH_REDIRECT_URI,
                    "code": code
                }
            )

            if token_response.status_code != 200:
                # SECURITY: Don't log response body as it may contain tokens
                logger.error(f"Meta token exchange failed: status={token_response.status_code}")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message=Token+exchange+failed"
                )

            token_data = token_response.json()
            access_token = token_data.get("access_token")

            if not access_token:
                # SECURITY: Don't log token_data as it may contain partial credentials
                logger.error("No access token in Meta response")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message=No+access+token+received"
                )

            # Get long-lived token (60 days instead of short-lived)
            long_lived_response = await client.get(
                "https://graph.facebook.com/v18.0/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": settings.META_APP_ID,
                    "client_secret": settings.META_APP_SECRET,
                    "fb_exchange_token": access_token
                }
            )

            if long_lived_response.status_code == 200:
                long_lived_data = long_lived_response.json()
                access_token = long_lived_data.get("access_token", access_token)
                expires_in = long_lived_data.get("expires_in", 5184000)  # Default 60 days
                logger.info(f"Obtained long-lived token (expires in {expires_in}s)")
            else:
                logger.warning("Failed to get long-lived token, using short-lived")
                expires_in = 3600  # 1 hour for short-lived

            # Get user's ad accounts
            me_response = await client.get(
                "https://graph.facebook.com/v18.0/me/adaccounts",
                params={
                    "access_token": access_token,
                    "fields": "id,name,account_status"
                }
            )

            ad_accounts = []
            if me_response.status_code == 200:
                accounts_data = me_response.json().get("data", [])
                ad_accounts = [
                    {"id": acc["id"], "name": acc.get("name", "Unknown")}
                    for acc in accounts_data
                    if acc.get("account_status") == 1  # Active accounts only
                ]
                logger.info(f"Found {len(ad_accounts)} active ad accounts for user {user_id}")
            else:
                logger.warning(f"Failed to fetch ad accounts: {me_response.text}")

    except Exception as e:
        logger.error(f"Meta OAuth token exchange error: {e}")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message=Connection+error"
        )

    # Resolve org_id if not in state
    if not org_id:
        org_id = _get_user_org_id(user_id, db)

    # Reconnect existing connection or create new one
    reconnect_id = state_data.get("connection_id")
    conn = None
    if reconnect_id:
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == reconnect_id,
            OrganizationOAuthConnection.organization_id == org_id,
        ).first()

    token_expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
    now = datetime.utcnow()

    if conn:
        # Reconnect: update existing connection
        conn.set_access_token(access_token)
        conn.token_expires_at = token_expires_at
        conn.scopes = settings.META_OAUTH_SCOPES.split(",")
        conn.is_connected = True
        conn.is_healthy = True
        conn.connected_at = now
        conn.last_refresh_at = now
        conn.error_message = None
        conn.updated_at = now
        conn.connected_by_user_id = user_id
    else:
        # New connection
        conn = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=user_id,
            service="meta_ads",
            token_expires_at=token_expires_at,
            account_id=None,
            account_name=None,
            scopes=settings.META_OAUTH_SCOPES.split(","),
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now,
        )
        conn.set_access_token(access_token)
        db.add(conn)

    db.flush()
    connection_id = conn.id  # Capture before commit expires the object (RLS hides it on refresh)
    db.commit()

    logger.info(f"Meta Ads OAuth connected for org {org_id}, connection {connection_id}, found {len(ad_accounts)} accounts")

    # Redirect to account picker page
    # If only one account, we could auto-select, but let's show picker for transparency
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/saas/meta-accounts?connected=true&count={len(ad_accounts)}"
    )


@router.get("/oauth/meta-ads/accounts")
async def get_meta_ad_accounts(
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get list of connected Meta ad accounts for the current user.

    Pass connection_id to fetch accounts for a specific connection.
    """
    org_id = _get_user_org_id(current_user.id, db)
    if connection_id:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.is_connected == True,
        ).first()
    else:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "meta_ads",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found. Please connect your Meta Ads account."
        )

    # Fetch Business Managers and their ad accounts from Meta API
    try:
        access_token = await get_valid_token(connection, db)

        # Get previously selected account IDs for this org
        selected_meta_accounts = db.query(OrganizationMetaAdsAccount.account_id).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.is_active == True,
        ).all()
        selected_ids = {row[0] for row in selected_meta_accounts}

        async with httpx.AsyncClient(timeout=30.0) as client:
            # Step 1: Fetch all Business Managers the user belongs to
            businesses = []
            bm_response = await client.get(
                "https://graph.facebook.com/v18.0/me/businesses",
                params={
                    "access_token": access_token,
                    "fields": "id,name",
                    "limit": 100,
                }
            )
            if bm_response.status_code == 200:
                businesses = bm_response.json().get("data", [])
            else:
                logger.warning(f"Failed to fetch Meta businesses: {bm_response.text}")

            # Step 2: For each BM, fetch its owned ad accounts
            bm_accounts = {}  # bm_id -> list of accounts
            bm_account_ids = set()  # Track all accounts found via BMs
            for biz in businesses:
                bm_id = biz["id"]
                bm_accounts[bm_id] = []
                accts_response = await client.get(
                    f"https://graph.facebook.com/v18.0/{bm_id}/owned_ad_accounts",
                    params={
                        "access_token": access_token,
                        "fields": "id,name,account_status,currency,business_name",
                        "limit": 200,
                    }
                )
                if accts_response.status_code == 200:
                    for acc in accts_response.json().get("data", []):
                        bm_accounts[bm_id].append(acc)
                        bm_account_ids.add(acc["id"])
                else:
                    logger.warning(f"Failed to fetch accounts for BM {bm_id}: {accts_response.text}")

            # Step 3: Fetch all ad accounts via /me/adaccounts to find standalone ones
            all_response = await client.get(
                "https://graph.facebook.com/v18.0/me/adaccounts",
                params={
                    "access_token": access_token,
                    "fields": "id,name,account_status,currency,business_name",
                    "limit": 200,
                }
            )

            if all_response.status_code != 200:
                logger.error(f"Failed to fetch Meta ad accounts: {all_response.text}")
                connection.is_healthy = False
                connection.error_message = "Failed to fetch ad accounts"
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to fetch ad accounts from Meta. Please reconnect."
                )

            all_accounts_data = all_response.json().get("data", [])
            standalone_accounts = [
                acc for acc in all_accounts_data
                if acc["id"] not in bm_account_ids
            ]

            # Build response with grouping
            def format_account(acc, business_id=None):
                return {
                    "id": acc["id"],
                    "name": acc.get("name", "Unknown"),
                    "business_name": acc.get("business_name"),
                    "business_id": business_id,
                    "currency": acc.get("currency"),
                    "status": "active" if acc.get("account_status") == 1 else "inactive",
                    "is_selected": acc["id"] in selected_ids,
                }

            formatted_accounts = []
            # Add BM-grouped accounts
            for biz in businesses:
                for acc in bm_accounts.get(biz["id"], []):
                    formatted_accounts.append(format_account(acc, business_id=biz["id"]))
            # Add standalone accounts
            for acc in standalone_accounts:
                formatted_accounts.append(format_account(acc, business_id=None))

            return {
                "accounts": formatted_accounts,
                "businesses": [
                    {
                        "id": biz["id"],
                        "name": biz.get("name", "Unknown Business"),
                        "accounts_count": len(bm_accounts.get(biz["id"], [])),
                    }
                    for biz in businesses
                ],
                "selected_account_id": connection.account_id,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching Meta ad accounts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching ad accounts"
        )


@router.post(
    "/oauth/meta-ads/select-account",
    dependencies=[Depends(require_access("banner_only"))],
)
async def select_meta_ad_account(
    request: Request,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Select which Meta ad account(s) to use for this connection.

    Accepts a single account_id or an array of account_ids.
    Creates OrganizationMetaAdsAccount records and triggers historical
    backfills via DataSyncJob so the Meta Ads Pipeline picks them up.

    Pass connection_id query param to target a specific connection.
    """
    body = await request.json()
    # Support both single account_id and array of account_ids
    account_ids_input = body.get("account_ids") or []
    if not account_ids_input and body.get("account_id"):
        account_ids_input = [body["account_id"]]

    if not account_ids_input:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="account_ids is required"
        )

    org_id = _get_user_org_id(current_user.id, db)
    if connection_id:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.is_connected == True,
        ).first()
    else:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "meta_ads",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found"
        )

    # Verify all accounts belong to this user
    try:
        access_token = await get_valid_token(connection, db)

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://graph.facebook.com/v18.0/me/adaccounts",
                params={
                    "access_token": access_token,
                    "fields": "id,name"
                }
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to verify account ownership with Meta API"
                )

            api_accounts = response.json().get("data", [])
            valid_account_ids = {acc["id"] for acc in api_accounts}
            account_name_map = {acc["id"]: acc.get("name", "Unknown") for acc in api_accounts}

            invalid = [aid for aid in account_ids_input if aid not in valid_account_ids]
            if invalid:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"These ad accounts do not belong to your Meta account: {', '.join(invalid)}"
                )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error verifying Meta ad accounts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error verifying ad accounts"
        )

    now = datetime.utcnow()

    # Update connection with first selected account (for display purposes)
    first_id = account_ids_input[0]

    # Check if another connection already holds this account_id (e.g. system user token)
    existing_conn = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads",
        OrganizationOAuthConnection.account_id == first_id,
        OrganizationOAuthConnection.id != connection.id,
    ).first()

    if existing_conn:
        # Clear account_id on the old connection so the new OAuth one can claim it
        existing_conn.account_id = None
        existing_conn.updated_at = now
        db.flush()

    connection.account_id = first_id
    connection.account_name = account_name_map.get(first_id, "Unknown")
    connection.label = account_name_map.get(first_id, "Unknown")
    connection.updated_at = now
    db.flush()

    # Create OrganizationMetaAdsAccount + DataSyncJob for each selected account
    results = []
    for account_id in account_ids_input:
        account_name = account_name_map.get(account_id, "Unknown")

        meta_account = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id == account_id,
        ).first()

        if not meta_account:
            # See activate_google_ads_accounts — sql_null() bypasses the
            # Column(default='pending') override at flush so Meta Pipeline's
            # NULL-trigger contract is honoured.
            meta_account = OrganizationMetaAdsAccount(
                organization_id=org_id,
                account_id=account_id,
                account_name=account_name,
                is_active=True,
                sync_enabled=True,
                oauth_connection_id=connection.id,
                historical_sync_status=sql_null(),
            )
            db.add(meta_account)
        else:
            meta_account.account_name = account_name
            meta_account.oauth_connection_id = connection.id
            meta_account.is_active = True
            meta_account.sync_enabled = True
            meta_account.historical_sync_status = None

        # Meta Pipeline doesn't poll-and-create like CPTS does for Google Ads/GA4 —
        # it expects a DataSyncJob row to already exist. Create one now if there
        # isn't a pending/running backfill for this account.
        existing_job = db.query(DataSyncJob).filter(
            DataSyncJob.organization_id == org_id,
            DataSyncJob.platform == "meta_ads",
            DataSyncJob.account_id == account_id,
            DataSyncJob.job_type == "historical_backfill",
            DataSyncJob.status.in_(["pending", "running", "dispatched"]),
        ).first()
        if not existing_job:
            db.add(DataSyncJob(
                organization_id=org_id,
                platform="meta_ads",
                job_type="historical_backfill",
                account_id=account_id,
                status="pending",
                date_start=date.today() - timedelta(days=3 * 365),
                date_end=date.today(),
                worker_codebase="meta_pipeline",
            ))

        results.append({
            "account_id": account_id,
            "account_name": account_name,
        })

    db.commit()

    logger.info(f"User {current_user.id} selected {len(account_ids_input)} Meta ad account(s): {account_ids_input}")

    return {
        "message": f"{len(results)} ad account(s) connected successfully",
        "accounts": results,
    }


# =============================================================================
# META PAGES — List & Select Pages for Lead Retrieval
# =============================================================================


@router.get("/oauth/meta-ads/pages")
async def get_meta_pages(
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    List Facebook Pages accessible via the Meta OAuth connection.

    Returns pages with their lead form availability and selection status.
    Used by the MetaPagePicker component after ad account selection.
    """
    org_id = _get_user_org_id(current_user.id, db)

    if connection_id:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.is_connected == True,
        ).first()
    else:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "meta_ads",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found"
        )

    try:
        access_token = await get_valid_token(connection, db)

        async with httpx.AsyncClient(timeout=30.0) as client:
            # Fetch pages the user has direct admin role on. With Business
            # Manager-managed pages (the common case for ad agencies), this
            # returns empty even when the user manages many pages — those
            # come from Business Manager owned/client pages instead. We
            # union all three sources and dedupe by id.
            async def _fetch_paginated(url: str, params: dict) -> list:
                """Walk Meta's `paging.next` cursors until exhausted."""
                results = []
                next_url = url
                next_params = params
                # Cap pages traversed defensively — Meta sometimes returns
                # cursor loops on stale tokens. 20 pages × 100 limit = 2000
                # entries, plenty for the picker.
                for _ in range(20):
                    r = await client.get(next_url, params=next_params)
                    if r.status_code != 200:
                        break
                    body = r.json()
                    results.extend(body.get("data", []))
                    nxt = (body.get("paging") or {}).get("next")
                    if not nxt:
                        break
                    next_url = nxt
                    next_params = None  # next URL already includes query params
                return results

            me_accounts = await _fetch_paginated(
                "https://graph.facebook.com/v21.0/me/accounts",
                {"access_token": access_token, "fields": "id,name,access_token", "limit": 100},
            )

            biz_resp = await client.get(
                "https://graph.facebook.com/v21.0/me/businesses",
                params={"access_token": access_token, "fields": "id,name", "limit": 50},
            )
            businesses = (biz_resp.json().get("data", []) if biz_resp.status_code == 200 else [])

            bm_pages: list = []
            for biz in businesses:
                biz_id = biz.get("id")
                if not biz_id:
                    continue
                for kind in ("owned_pages", "client_pages"):
                    bm_pages.extend(await _fetch_paginated(
                        f"https://graph.facebook.com/v21.0/{biz_id}/{kind}",
                        {"access_token": access_token, "fields": "id,name", "limit": 100},
                    ))

            # Dedupe by id; prefer the /me/accounts entry when present so we
            # keep its page-scoped access_token for downstream leadgen calls.
            by_id: dict = {}
            for p in me_accounts:
                pid = p.get("id")
                if pid:
                    by_id[pid] = p
            for p in bm_pages:
                pid = p.get("id")
                if pid and pid not in by_id:
                    by_id[pid] = p
            pages_data = list(by_id.values())

            if not pages_data:
                logger.info(
                    f"Meta pages: org={org_id} user has 0 pages "
                    f"(/me/accounts={len(me_accounts)}, /me/businesses={len(businesses)}, bm_pages={len(bm_pages)})"
                )

            # Get already-connected pages for this org
            connected_pages = {
                p.page_id: p
                for p in db.query(OrganizationMetaPage).filter(
                    OrganizationMetaPage.organization_id == org_id,
                ).all()
            }

            # Check for lead forms on each page (quick check)
            result_pages = []
            for page in pages_data:
                page_id = page["id"]
                page_name = page.get("name", "Unknown")

                # Page-scoped token preferred — only /me/accounts returns one.
                # For Business Manager-assigned pages, fetch via the page node
                # itself so the leadgen_forms call has the right scope. Falls
                # back to the user token if the page-token fetch fails (which
                # is common for client_pages that the user doesn't directly
                # admin) — leadgen still works in some of those cases via
                # business_management.
                page_token = page.get("access_token")
                if not page_token:
                    try:
                        token_resp = await client.get(
                            f"https://graph.facebook.com/v21.0/{page_id}",
                            params={"access_token": access_token, "fields": "access_token"},
                        )
                        if token_resp.status_code == 200:
                            page_token = token_resp.json().get("access_token")
                    except Exception:
                        pass

                # Quick check for leadgen forms
                has_forms = False
                try:
                    forms_response = await client.get(
                        f"https://graph.facebook.com/v21.0/{page_id}/leadgen_forms",
                        params={
                            "access_token": page_token or access_token,
                            "limit": 1,
                            "fields": "id",
                        }
                    )
                    if forms_response.status_code == 200:
                        has_forms = len(forms_response.json().get("data", [])) > 0
                except Exception:
                    pass  # Non-critical: just mark as unknown

                connected_page = connected_pages.get(page_id)
                result_pages.append({
                    "id": page_id,
                    "name": page_name,
                    "has_leadgen_forms": has_forms,
                    "is_selected": connected_page is not None and connected_page.is_active,
                    "is_subscribed": connected_page.is_subscribed if connected_page else False,
                    "leads_count": connected_page.leads_count if connected_page else 0,
                })

        return {
            "pages": result_pages,
            "connection_id": connection.id,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching Meta pages: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching pages from Meta"
        )


@router.post(
    "/oauth/meta-ads/select-pages",
    dependencies=[Depends(require_access("banner_only"))],
)
async def select_meta_pages(
    request: Request,
    connection_id: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Connect selected Facebook Pages for lead retrieval via webhooks.

    For each selected page:
    1. Stores the OrganizationMetaPage record with encrypted page token
    2. Subscribes the page to leadgen webhooks
    3. Sets is_subscribed based on subscription result

    Idempotent: re-selecting an existing page is a no-op (upsert).
    """
    body = await request.json()
    page_ids = body.get("page_ids", [])

    if not page_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="page_ids is required"
        )

    org_id = _get_user_org_id(current_user.id, db)

    if connection_id:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.is_connected == True,
        ).first()
    else:
        connection = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "meta_ads",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found"
        )

    try:
        access_token = await get_valid_token(connection, db)

        # Fetch pages to get page-specific tokens
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                "https://graph.facebook.com/v21.0/me/accounts",
                params={
                    "access_token": access_token,
                    "fields": "id,name,access_token",
                    "limit": 200,
                }
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to fetch pages from Meta"
                )

            pages_data = response.json().get("data", [])
            page_map = {p["id"]: p for p in pages_data}

            # Validate all requested pages belong to this user
            invalid = [pid for pid in page_ids if pid not in page_map]
            if invalid:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Pages not accessible: {', '.join(invalid)}"
                )

            now = datetime.utcnow()
            results = []

            for pid in page_ids:
                page_info = page_map[pid]
                page_token = page_info.get("access_token")
                page_name = page_info.get("name", "Unknown")

                # Upsert OrganizationMetaPage
                page_record = db.query(OrganizationMetaPage).filter(
                    OrganizationMetaPage.organization_id == org_id,
                    OrganizationMetaPage.page_id == pid,
                ).first()

                if not page_record:
                    page_record = OrganizationMetaPage(
                        organization_id=org_id,
                        oauth_connection_id=connection.id,
                        page_id=pid,
                        page_name=page_name,
                        is_active=True,
                        connected_at=now,
                    )
                    db.add(page_record)
                else:
                    page_record.oauth_connection_id = connection.id
                    page_record.page_name = page_name
                    page_record.is_active = True

                # Store encrypted page token
                if page_token:
                    page_record.set_page_access_token(page_token)

                db.flush()

                subscription_success = False
                subscription_error = None
                if page_token:
                    subscription_success, subscription_error = await subscribe_page_to_leadgen(
                        pid, page_token, client
                    )
                    if subscription_success:
                        logger.info(f"Subscribed page {pid} to leadgen webhook for org {org_id}")
                    else:
                        logger.warning(f"Failed to subscribe page {pid} for org {org_id}: {subscription_error}")

                page_record.is_subscribed = subscription_success
                page_record.subscription_error = subscription_error

                results.append({
                    "page_id": pid,
                    "page_name": page_name,
                    "is_subscribed": subscription_success,
                    "subscription_error": subscription_error,
                })

            db.commit()

        # Trigger historical backfill for each successfully subscribed page
        from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page
        for result_item in results:
            if result_item["is_subscribed"]:
                page_rec = (
                    db.query(OrganizationMetaPage)
                    .filter(
                        OrganizationMetaPage.organization_id == org_id,
                        OrganizationMetaPage.page_id == result_item["page_id"],
                    )
                    .first()
                )
                if page_rec:
                    backfill_meta_leads_for_page.delay(
                        page_record_id=page_rec.id,
                        organization_id=org_id,
                        since_timestamp=None,  # Fetch all available leads
                    )
                    logger.info(f"Backfill dispatched for page {result_item['page_id']} (org={org_id})")

        logger.info(f"User {current_user.id} connected {len(page_ids)} Meta page(s) for lead retrieval")

        return {
            "message": f"{len(results)} page(s) connected for lead retrieval",
            "pages": results,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error selecting Meta pages: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error connecting pages"
        )


# =============================================================================
# Meta Leads Access health (Business Manager → Leads Access assignment)
# =============================================================================
# Surfaces the per-Page status written by
# app/workers/meta_leads_health_tasks.py so the frontend banner can prompt
# the org admin to (re-)assign ClarionLabs as a CRM in Meta Business Manager
# when leads stop flowing.


@router.get("/meta/leads-access-status")
async def get_meta_leads_access_status(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Return the org's Meta Pages whose Leads Access assignment looks
    broken or stale, so the banner can render. `needs_attention` is True
    iff at least one Page is in a non-healthy state."""
    org_id = _get_user_org_id(current_user.id, db)

    pages = (
        db.query(OrganizationMetaPage)
        .filter(
            OrganizationMetaPage.organization_id == org_id,
            OrganizationMetaPage.is_active.is_(True),
            OrganizationMetaPage.is_subscribed.is_(True),
            OrganizationMetaPage.lead_access_status.in_(("revoked", "stale")),
        )
        .all()
    )
    return {
        "needs_attention": len(pages) > 0,
        "pages": [
            {
                "page_id": p.page_id,
                "page_name": p.page_name,
                "status": p.lead_access_status,
                "last_checked_at": (
                    p.lead_access_last_checked_at.isoformat()
                    if p.lead_access_last_checked_at
                    else None
                ),
                "last_lead_received_at": (
                    p.last_lead_received_at.isoformat()
                    if p.last_lead_received_at
                    else None
                ),
            }
            for p in pages
        ],
    }


@router.post("/meta/leads-access-status/recheck")
async def recheck_meta_leads_access(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Dispatch an on-demand probe for this org's Meta Pages (banner
    'Re-check Leads Access' button). Returns immediately; the banner polls
    `/meta/leads-access-status` to pick up the updated state."""
    org_id = _get_user_org_id(current_user.id, db)
    from app.workers.meta_leads_health_tasks import probe_org_meta_leads_access

    probe_org_meta_leads_access.delay(str(org_id))
    return {"status": "dispatched", "org_id": str(org_id)}


# =============================================================================
# Background Discovery Tasks (Google Ads MCC + GA4 Properties)
# =============================================================================

def _discover_google_ads_accounts(organization_id: str, connection_id: str = None) -> None:
    """
    Background task: discover Google Ads accounts via MCC hierarchy traversal.

    After OAuth, lists all accessible customer accounts and stores them
    in organization_google_ads_accounts. For reconnected active accounts,
    resets historical_sync_status so CPTS backend re-creates backfill jobs.

    Args:
        organization_id: The org to discover accounts for.
        connection_id: Specific OAuth connection to use (supports multi-connection).
    """
    from app.db.session import SessionLocal

    db = SessionLocal()
    _set_discovery_status(organization_id, "google_ads", "discovering")
    try:
        if connection_id:
            oauth_conn = db.query(OrganizationOAuthConnection).filter(
                OrganizationOAuthConnection.id == connection_id,
                OrganizationOAuthConnection.organization_id == organization_id,
                OrganizationOAuthConnection.is_connected == True,
            ).first()
        else:
            oauth_conn = db.query(OrganizationOAuthConnection).filter(
                OrganizationOAuthConnection.organization_id == organization_id,
                OrganizationOAuthConnection.service == "google_ads",
                OrganizationOAuthConnection.is_connected == True,
            ).first()
            connection_id = oauth_conn.id if oauth_conn else None

        if not oauth_conn:
            logger.error(f"Google Ads discovery: no connection for org {organization_id}")
            _set_discovery_status(organization_id, "google_ads", "failed", error="No OAuth connection found")
            return

        refresh_token = oauth_conn.get_refresh_token()
        if not refresh_token:
            logger.error(f"Google Ads discovery: no refresh token for org {organization_id}")
            _set_discovery_status(organization_id, "google_ads", "failed", error="No refresh token")
            return

        from google.ads.googleads.client import GoogleAdsClient

        # IMPORTANT: Do NOT set login_customer_id here. Using the internal ClearPath
        # MCC (GOOGLE_ADS_LOGIN_CUSTOMER_ID) would cause list_accessible_customers()
        # to return ALL portfolio accounts across every client, and Step 3 would then
        # store all of them under this org's ID — leaking other tenants' accounts.
        # Each SaaS client's OAuth token scopes discovery to their own accounts only.
        client_config = {
            "client_id": settings.GOOGLE_SAAS_CLIENT_ID,
            "client_secret": settings.GOOGLE_SAAS_CLIENT_SECRET,
            "refresh_token": refresh_token,
            "developer_token": settings.GOOGLE_ADS_DEVELOPER_TOKEN,
            "use_proto_plus": True,
        }

        gads_client = GoogleAdsClient.load_from_dict(client_config, version="v22")

        # Step 1: List accessible customers
        customer_service = gads_client.get_service("CustomerService")
        accessible = customer_service.list_accessible_customers()
        resource_names = accessible.resource_names
        logger.info(f"Google Ads discovery: {len(resource_names)} accessible customers for org {organization_id}")

        # Step 2: For each accessible customer, check if MCC or regular account
        mcc_accounts = []  # List of {id, name} for MCCs
        standalone_accounts = []  # Directly accessible non-MCC accounts
        mcc_children = {}  # mcc_id -> list of {customer_id, customer_name}

        for resource_name in resource_names:
            customer_id = resource_name.split("/")[-1]
            try:
                test_config = dict(client_config)
                test_config["login_customer_id"] = customer_id
                test_client = GoogleAdsClient.load_from_dict(test_config, version="v22")
                ga_service = test_client.get_service("GoogleAdsService")

                query = """
                    SELECT customer.id, customer.descriptive_name, customer.manager,
                           customer.status
                    FROM customer LIMIT 1
                """
                response = ga_service.search(customer_id=customer_id, query=query)
                for row in response:
                    if row.customer.manager:
                        mcc_accounts.append({
                            "customer_id": row.customer.id,
                            "customer_name": row.customer.descriptive_name,
                        })
                        logger.info(f"Found MCC account: {row.customer.id} ({row.customer.descriptive_name})")
                    elif row.customer.status.name == "ENABLED":
                        standalone_accounts.append({
                            "customer_id": row.customer.id,
                            "customer_name": row.customer.descriptive_name,
                        })
            except Exception as e:
                logger.warning(f"Google Ads discovery: error checking customer {customer_id}: {e}")
                continue

        # Step 3: For each MCC, discover child accounts
        for mcc in mcc_accounts:
            mcc_id_str = str(mcc["customer_id"])
            mcc_children[mcc_id_str] = []
            try:
                mcc_config = dict(client_config)
                mcc_config["login_customer_id"] = mcc_id_str
                mcc_client = GoogleAdsClient.load_from_dict(mcc_config, version="v22")
                ga_service = mcc_client.get_service("GoogleAdsService")

                query = """
                    SELECT customer_client.client_customer, customer_client.level,
                           customer_client.manager, customer_client.descriptive_name,
                           customer_client.status, customer_client.test_account
                    FROM customer_client
                    WHERE customer_client.level > 0
                """
                response = ga_service.search(customer_id=mcc_id_str, query=query)
                for row in response:
                    cc = row.customer_client
                    if not cc.manager and not cc.test_account and cc.status.name == "ENABLED":
                        cid = int(cc.client_customer.split("/")[-1])
                        # Don't duplicate if also listed as standalone
                        standalone_ids = [a["customer_id"] for a in standalone_accounts]
                        if cid not in standalone_ids:
                            mcc_children[mcc_id_str].append({
                                "customer_id": cid,
                                "customer_name": cc.descriptive_name,
                            })
            except Exception as e:
                logger.warning(f"Google Ads discovery: MCC {mcc_id_str} child query error: {e}")

        # Build flat list of all accounts with grouping metadata
        # access_level stores: "standalone" or "mcc_child:<mcc_customer_id>"
        regular_accounts = []
        for acct in standalone_accounts:
            acct["access_level"] = "standalone"
            regular_accounts.append(acct)
        for mcc_id_str, children in mcc_children.items():
            for acct in children:
                acct["access_level"] = f"mcc_child:{mcc_id_str}"
                regular_accounts.append(acct)

        # Use first MCC for connection display (backwards compat)
        mcc_id = str(mcc_accounts[0]["customer_id"]) if mcc_accounts else None
        mcc_name = mcc_accounts[0]["customer_name"] if mcc_accounts else None

        logger.info(f"Google Ads discovery: found {len(regular_accounts)} accounts for org {organization_id}")

        # Step 4: Store discovered accounts in Redis (NOT the database).
        # Only accounts the user explicitly selects in the picker get written
        # to organization_google_ads_accounts (via the /activate endpoint).
        # This prevents CPTS from creating backfill jobs for unselected accounts.

        # Store connection display info on the OAuth connection row
        if oauth_conn and mcc_id:
            oauth_conn.account_id = mcc_id
            oauth_conn.account_name = mcc_name or f"MCC {mcc_id}"
            if not oauth_conn.label:
                oauth_conn.label = oauth_conn.account_name
        elif oauth_conn and len(regular_accounts) == 1:
            oauth_conn.account_id = str(regular_accounts[0]["customer_id"])
            oauth_conn.account_name = regular_accounts[0]["customer_name"]
            if not oauth_conn.label:
                oauth_conn.label = oauth_conn.account_name
        elif oauth_conn and len(regular_accounts) > 1:
            oauth_conn.account_name = f"{len(regular_accounts)} accounts"
            if not oauth_conn.label:
                oauth_conn.label = oauth_conn.account_name

        # For reconnected active accounts, reset historical_sync_status so
        # CPTS backend re-detects and creates properly chunked backfill jobs
        active_account_cids = {a.customer_id for a in db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == organization_id,
            OrganizationGoogleAdsAccount.is_active == True,
        ).all()}
        for acct_row in db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == organization_id,
            OrganizationGoogleAdsAccount.is_active == True,
        ).all():
            # Update name/access_level from fresh discovery data
            for discovered in regular_accounts:
                if discovered["customer_id"] == acct_row.customer_id:
                    acct_row.customer_name = discovered["customer_name"]
                    acct_row.access_level = discovered.get("access_level", acct_row.access_level)
                    if not acct_row.is_active or acct_row.oauth_connection_id == connection_id:
                        acct_row.oauth_connection_id = connection_id
                    acct_row.historical_sync_status = None
                    break

        has_previously_activated = len(active_account_cids) > 0

        db.commit()
        logger.info(f"Google Ads discovery complete for org {organization_id}: {len(regular_accounts)} accounts found")

        # Cache discovered accounts in Redis so the picker endpoint can serve them
        # without needing DB rows. TTL = 1 hour (plenty of time to pick).
        _cache_discovered_accounts(
            organization_id, "google_ads", connection_id,
            mcc_accounts=mcc_accounts,
            regular_accounts=regular_accounts,
        )

        # Always show the account picker when multiple accounts are discovered
        # (even on reconnect, so users can change their selection).
        # For single account with prior activation, auto-complete.
        if len(regular_accounts) == 1 and has_previously_activated:
            _set_discovery_status(organization_id, "google_ads", "completed", accounts_found=len(regular_accounts), connection_id=connection_id)
        else:
            _set_discovery_status(organization_id, "google_ads", "pending_selection", accounts_found=len(regular_accounts), connection_id=connection_id)

    except Exception as e:
        logger.error(f"Google Ads discovery failed for org {organization_id}: {e}", exc_info=True)
        _set_discovery_status(organization_id, "google_ads", "failed", error=str(e)[:200])
        db.rollback()
    finally:
        db.close()


def _discover_ga4_properties(organization_id: str, connection_id: str = None) -> None:
    """
    Background task: discover GA4 properties via the Analytics Admin API.

    Lists all GA4 accounts and properties accessible to the authenticated user,
    stores them in organization_ga4_accounts, and creates data_sync_jobs
    for historical backfill.

    Args:
        organization_id: The org to discover properties for.
        connection_id: Specific OAuth connection to use (supports multi-connection).
    """
    from app.db.session import SessionLocal

    db = SessionLocal()
    _set_discovery_status(organization_id, "ga4", "discovering")
    try:
        if connection_id:
            oauth_conn = db.query(OrganizationOAuthConnection).filter(
                OrganizationOAuthConnection.id == connection_id,
                OrganizationOAuthConnection.organization_id == organization_id,
                OrganizationOAuthConnection.is_connected == True,
            ).first()
        else:
            oauth_conn = db.query(OrganizationOAuthConnection).filter(
                OrganizationOAuthConnection.organization_id == organization_id,
                OrganizationOAuthConnection.service == "ga4",
                OrganizationOAuthConnection.is_connected == True,
            ).first()
            connection_id = oauth_conn.id if oauth_conn else None

        if not oauth_conn:
            logger.error(f"GA4 discovery: no connection for org {organization_id}")
            _set_discovery_status(organization_id, "ga4", "failed", error="No OAuth connection found")
            return

        access_token = oauth_conn.get_access_token()
        refresh_token = oauth_conn.get_refresh_token()
        if not refresh_token:
            logger.error(f"GA4 discovery: no refresh token for org {organization_id}")
            _set_discovery_status(organization_id, "ga4", "failed", error="No refresh token")
            return

        from google.oauth2.credentials import Credentials
        from google.analytics.admin import AnalyticsAdminServiceClient
        from google.analytics.admin_v1alpha.types import ListPropertiesRequest

        creds = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.GOOGLE_SAAS_CLIENT_ID,
            client_secret=settings.GOOGLE_SAAS_CLIENT_SECRET,
            scopes=[
                "https://www.googleapis.com/auth/analytics.readonly",
                "https://www.googleapis.com/auth/analytics",
            ],
        )

        admin_client = AnalyticsAdminServiceClient(credentials=creds)

        # Step 1: List all accounts
        accounts = list(admin_client.list_account_summaries())
        logger.info(f"GA4 discovery: found {len(accounts)} account summaries for org {organization_id}")

        discovered_properties = []
        for account_summary in accounts:
            ga_account_id = account_summary.account.split("/")[-1] if account_summary.account else None
            ga_account_name = account_summary.display_name

            for prop_summary in account_summary.property_summaries:
                property_id = prop_summary.property.split("/")[-1] if prop_summary.property else None
                if property_id:
                    discovered_properties.append({
                        "property_id": property_id,
                        "property_name": prop_summary.display_name,
                        "account_id": ga_account_id,
                        "account_name": ga_account_name,
                    })

        logger.info(f"GA4 discovery: found {len(discovered_properties)} properties for org {organization_id}")

        # Store GA4 account info on the connection record so users can identify it
        if accounts and oauth_conn:
            if len(accounts) == 1:
                acct_name = accounts[0].display_name
                acct_id = accounts[0].account.split("/")[-1] if accounts[0].account else None
            else:
                # Multiple GA4 accounts — use first name + count
                acct_name = f"{accounts[0].display_name} (+{len(accounts) - 1} more)"
                acct_id = accounts[0].account.split("/")[-1] if accounts[0].account else None

            if not oauth_conn.account_name:
                oauth_conn.account_name = acct_name
            if not oauth_conn.account_id and acct_id:
                oauth_conn.account_id = acct_id
            if not oauth_conn.label:
                oauth_conn.label = oauth_conn.account_name

        # Do NOT auto-write properties to the DB. Cache in Redis and let the
        # user explicitly pick which properties to sync via the picker modal.
        # Only accounts the user selects in the picker get written to
        # organization_ga4_accounts (via the /activate endpoint).

        # For reconnected active properties, reset historical_sync_status so
        # CPTS backend re-detects and creates properly chunked backfill jobs
        active_property_ids = {p.property_id for p in db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == organization_id,
            OrganizationGA4Account.is_active == True,
        ).all()}
        for acct_row in db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == organization_id,
            OrganizationGA4Account.is_active == True,
        ).all():
            # Update name/account info from fresh discovery data
            for discovered in discovered_properties:
                if discovered["property_id"] == acct_row.property_id:
                    acct_row.property_name = discovered["property_name"]
                    acct_row.account_name = discovered["account_name"]
                    if not acct_row.is_active or acct_row.oauth_connection_id == connection_id:
                        acct_row.oauth_connection_id = connection_id
                    acct_row.historical_sync_status = None
                    break

        has_previously_activated = len(active_property_ids) > 0

        db.commit()
        logger.info(f"GA4 discovery complete for org {organization_id}: {len(discovered_properties)} properties found")

        # Cache discovered properties in Redis so the picker endpoint can serve them
        # without needing DB rows. TTL = 1 hour (plenty of time to pick).
        _cache_discovered_accounts(
            organization_id, "ga4", connection_id,
            mcc_accounts=[],
            regular_accounts=discovered_properties,
        )

        # Always show the account picker when multiple properties are discovered
        # (even on reconnect, so users can change their selection).
        # For single property with prior activation, auto-complete.
        if len(discovered_properties) == 1 and has_previously_activated:
            _set_discovery_status(organization_id, "ga4", "completed", accounts_found=len(discovered_properties), connection_id=connection_id)
        else:
            _set_discovery_status(organization_id, "ga4", "pending_selection", accounts_found=len(discovered_properties), connection_id=connection_id)

    except Exception as e:
        logger.error(f"GA4 discovery failed for org {organization_id}: {e}", exc_info=True)
        _set_discovery_status(organization_id, "ga4", "failed", error=str(e)[:200])
        db.rollback()
    finally:
        db.close()


# =============================================================================
# Salesforce Discovery — inline replacement for the legacy CPTS-side celery
# task. Runs as a FastAPI BackgroundTask from `salesforce_callback` so the
# work happens on this codebase's broker (none — we just hit the DB) instead
# of dispatching to celery. Pattern mirrors _discover_google_ads_accounts /
# _discover_ga4_properties. CPTS poller picks up the DataSyncJob row from
# Postgres on its 2-min tick to actually run the backfill.
# =============================================================================

# SF objects we discover for every connected org. Mirrors CPTS's
# SUPPORTED_OBJECTS list. Order is sync_priority — earlier objects sync first.
_SF_SUPPORTED_OBJECTS = [
    "Lead",
    "Contact",
    "Account",
    "Opportunity",
    "Campaign",
    "CampaignMember",
]

# Salesforce REST API version. Bumping this is a one-line change; keep in sync
# with whatever CPTS's discovery + sync workers use to avoid metadata drift.
_SF_API_VERSION = "v59.0"

# Auto-mapping rules: standard SF field → ClarionLabs standard concept.
# Conservative — high confidence on exact matches to standard SF picklists.
# Users tweak the rest in the mapping wizard.
_SF_AUTO_MAP_RULES = {
    # (object_api_name, field_api_name) → (standard_concept, confidence)
    ("Lead", "Status"):              ("lead_status", 0.95),
    ("Lead", "LeadSource"):          ("lead_source", 0.95),
    ("Opportunity", "StageName"):    ("opp_stage", 0.95),
    ("Opportunity", "LeadSource"):   ("opp_lead_source", 0.95),
}


async def _sf_refresh_access_token(
    refresh_token: str, db: Session, conn: OrganizationOAuthConnection
) -> str:
    """Exchange a Salesforce refresh token for a fresh access token. Updates
    the OrganizationOAuthConnection row with the new encrypted token.
    Raises if the refresh fails — caller should mark discovery failed."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://login.salesforce.com/services/oauth2/token",
            data={
                "grant_type": "refresh_token",
                "client_id": settings.SALESFORCE_CLIENT_ID,
                "client_secret": settings.SALESFORCE_CLIENT_SECRET,
                "refresh_token": refresh_token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    if resp.status_code != 200:
        raise RuntimeError(f"SF token refresh failed: status={resp.status_code}")
    data = resp.json()
    new_access = data.get("access_token")
    if not new_access:
        raise RuntimeError("SF token refresh returned no access_token")
    conn.set_access_token(new_access)
    conn.last_refresh_at = datetime.utcnow()
    db.commit()
    return new_access


async def _sf_get(
    instance_url: str, path: str, access_token: str
) -> tuple[int, dict]:
    """Plain SF REST GET. Returns (status_code, json_or_empty)."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"{instance_url}{path}",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    body: dict = {}
    if resp.headers.get("content-type", "").startswith("application/json"):
        try:
            body = resp.json()
        except Exception:
            body = {}
    return resp.status_code, body


def _sf_field_to_row(
    org_id: str, sf_object_id: int, raw: dict
) -> dict:
    """Map a Salesforce describe-field dict to OrganizationSalesforceField kwargs.
    Picklist values are extracted into JSONB; auto-mapping is left to the caller."""
    picklist = None
    if raw.get("type") in ("picklist", "multipicklist"):
        picklist = [
            {"value": v.get("value"), "label": v.get("label"), "active": v.get("active", True)}
            for v in (raw.get("picklistValues") or [])
        ]
    refs = raw.get("referenceTo") or []
    return {
        "organization_id": org_id,
        "object_id": sf_object_id,
        "field_api_name": raw.get("name"),
        "field_label": raw.get("label"),
        "field_type": raw.get("type"),
        "field_length": raw.get("length"),
        "is_custom": bool(raw.get("custom", False)),
        "is_required": (not raw.get("nillable", True)) and (not raw.get("defaultedOnCreate", False)),
        "is_unique": bool(raw.get("unique", False)),
        "is_filterable": bool(raw.get("filterable", True)),
        "is_sortable": bool(raw.get("sortable", True)),
        "reference_to": ",".join(refs) if refs else None,
        "picklist_values": picklist,
    }


async def _discover_salesforce_objects_async(
    organization_id: str, connection_id: str
) -> None:
    """Async core of SF discovery. Hits SF describe endpoints for the supported
    object set, upserts organization_salesforce_objects + organization_salesforce_fields
    rows, auto-maps known standard fields, then writes a DataSyncJob row with
    worker_codebase='cpts' so the CPTS poller picks it up on its next tick.

    Token refresh is handled inline on 401. The function is designed to never
    raise — failures are logged and the connection is marked unhealthy so the
    user sees a meaningful state in the UI.
    """
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        activate_rls(db, organization_id)
        conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.id == connection_id,
            OrganizationOAuthConnection.organization_id == organization_id,
            OrganizationOAuthConnection.service == "salesforce",
        ).first()
        if not conn:
            logger.error(f"SF discovery: connection {connection_id} not found for org {organization_id}")
            return

        instance_url = conn.account_id  # OAuth callback stored instance_url here
        if not instance_url:
            logger.error(f"SF discovery: no instance_url on connection {connection_id}")
            conn.is_healthy = False
            conn.error_message = "Missing instance URL — please reconnect Salesforce"
            db.commit()
            return

        access_token = conn.get_access_token()
        refresh_token = conn.get_refresh_token()
        if not access_token or not refresh_token:
            logger.error(f"SF discovery: missing tokens for connection {connection_id}")
            conn.is_healthy = False
            conn.error_message = "Missing OAuth tokens — please reconnect Salesforce"
            db.commit()
            return

        async def _get_with_retry(path: str) -> tuple[int, dict]:
            nonlocal access_token
            status, body = await _sf_get(instance_url, path, access_token)
            if status == 401:
                # Access token expired — refresh and retry once.
                logger.info(f"SF discovery: refreshing access token for org {organization_id}")
                access_token = await _sf_refresh_access_token(refresh_token, db, conn)
                status, body = await _sf_get(instance_url, path, access_token)
            return status, body

        # Pull org info → store in connection.label as "<sf_org_id>|<sf_org_name>"
        # for parity with CPTS's task. Non-fatal on failure.
        try:
            status, body = await _get_with_retry(
                f"/services/data/{_SF_API_VERSION}/query/?q=SELECT+Id,Name+FROM+Organization+LIMIT+1"
            )
            if status == 200 and body.get("records"):
                rec = body["records"][0]
                sf_org_id = rec.get("Id", "")
                sf_org_name = rec.get("Name", "")
                if sf_org_id and sf_org_name:
                    conn.label = f"{sf_org_id}|{sf_org_name}"
                    db.commit()
        except Exception as exc:
            logger.warning(f"SF discovery: org lookup failed (non-fatal): {exc}")

        objects_stored = 0
        fields_stored = 0
        fields_mapped = 0

        for sf_object_name in _SF_SUPPORTED_OBJECTS:
            try:
                status, describe = await _get_with_retry(
                    f"/services/data/{_SF_API_VERSION}/sobjects/{sf_object_name}/describe/"
                )
                if status != 200:
                    logger.warning(f"SF discovery: describe {sf_object_name} returned {status}")
                    continue

                # Upsert OrganizationSalesforceObject row
                obj_row = db.query(OrganizationSalesforceObject).filter(
                    OrganizationSalesforceObject.organization_id == organization_id,
                    OrganizationSalesforceObject.object_api_name == sf_object_name,
                ).first()
                if obj_row is None:
                    obj_row = OrganizationSalesforceObject(
                        organization_id=organization_id,
                        object_api_name=sf_object_name,
                        sync_enabled=True,
                        # See activate_google_ads_accounts — sql_null() bypasses
                        # the Column(default='pending') override at flush so the
                        # NULL-trigger contract for CPTS works.
                        historical_sync_status=sql_null(),
                    )
                    db.add(obj_row)
                obj_row.object_label = describe.get("label")
                obj_row.object_label_plural = describe.get("labelPlural")
                obj_row.is_custom = bool(describe.get("custom", False))
                obj_row.is_queryable = bool(describe.get("queryable", True))
                obj_row.is_searchable = bool(describe.get("searchable", True))
                obj_row.is_createable = bool(describe.get("createable", False))
                obj_row.is_updateable = bool(describe.get("updateable", False))
                obj_row.is_deletable = bool(describe.get("deletable", False))
                if obj_row.id is None:
                    db.flush()  # need the PK for field rows
                objects_stored += 1

                # Upsert OrganizationSalesforceField rows
                fields_raw = describe.get("fields") or []
                # SF excludes 'Converted' from Lead.Status describe metadata;
                # inject it so downstream stage-mapping has the full picklist.
                if sf_object_name == "Lead":
                    for f in fields_raw:
                        if f.get("name") == "Status" and f.get("type") == "picklist":
                            existing = {pv.get("value") for pv in (f.get("picklistValues") or [])}
                            if "Converted" not in existing:
                                pv = list(f.get("picklistValues") or [])
                                pv.append({"value": "Converted", "label": "Converted", "active": True})
                                f["picklistValues"] = pv
                            break

                for field_raw in fields_raw:
                    field_kwargs = _sf_field_to_row(organization_id, obj_row.id, field_raw)
                    field_row = db.query(OrganizationSalesforceField).filter(
                        OrganizationSalesforceField.organization_id == organization_id,
                        OrganizationSalesforceField.object_id == obj_row.id,
                        OrganizationSalesforceField.field_api_name == field_kwargs["field_api_name"],
                    ).first()
                    if field_row is None:
                        field_row = OrganizationSalesforceField(**field_kwargs)
                        db.add(field_row)
                    else:
                        # Refresh metadata; preserve any existing manual mapping
                        # so re-running discovery doesn't clobber a user-curated
                        # mapping_to_standard.
                        for k, v in field_kwargs.items():
                            setattr(field_row, k, v)
                    fields_stored += 1

                    # Auto-map standard fields (only if no existing mapping).
                    rule = _SF_AUTO_MAP_RULES.get((sf_object_name, field_row.field_api_name))
                    if rule and not field_row.mapped_to_standard:
                        concept, confidence = rule
                        field_row.mapped_to_standard = concept
                        field_row.is_auto_mapped = True
                        field_row.mapping_confidence = confidence
                        fields_mapped += 1

                db.commit()
            except Exception as exc:
                logger.error(f"SF discovery: object {sf_object_name} failed for org {organization_id}: {exc}")
                db.rollback()
                # Continue with the remaining objects rather than abort.

        # Create the backfill DataSyncJob row that CPTS's poller will pick up.
        # 4-year window (1460 days) — same fallback CPTS uses when the
        # MIN(CreatedDate) detection fails. Skip earliest-date SOQL detection
        # for now; CPTS's sync worker can refine the range from progress_details.
        existing_job = db.query(DataSyncJob).filter(
            DataSyncJob.organization_id == organization_id,
            DataSyncJob.platform == "salesforce",
            DataSyncJob.job_type == "historical_backfill",
            DataSyncJob.status.in_(["pending", "running", "dispatched"]),
        ).first()
        if not existing_job:
            db.add(DataSyncJob(
                organization_id=organization_id,
                platform="salesforce",
                job_type="historical_backfill",
                account_id=instance_url,
                status="pending",
                date_start=date.today() - timedelta(days=4 * 365),
                date_end=date.today(),
                worker_codebase="cpts",
                progress_details={"phase": "initial"},
            ))
            db.commit()

        logger.info(
            f"SF discovery complete for org {organization_id}: "
            f"objects={objects_stored}, fields={fields_stored}, auto_mapped={fields_mapped}"
        )

    except Exception as exc:
        logger.error(f"SF discovery failed for org {organization_id}: {exc}", exc_info=True)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def _discover_salesforce_objects(organization_id: str, connection_id: str) -> None:
    """Sync wrapper around _discover_salesforce_objects_async — FastAPI's
    BackgroundTasks.add_task accepts both sync and async callables, but
    keeping this wrapper here matches the _discover_google_ads_accounts /
    _discover_ga4_properties signatures and gives us a single place to
    add retry/backoff later if SF flakiness becomes an issue."""
    import asyncio
    asyncio.run(_discover_salesforce_objects_async(organization_id, connection_id))


# =============================================================================
# Organization Settings Endpoints
# =============================================================================

@router.get("/settings")
async def get_org_settings(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Get current organization settings."""
    org = ctx.organization
    ensure_default_settings(org)
    db.commit()
    return {"settings": org.settings}


class UpdateSettingsRequest(BaseModel):
    """Partial settings update request"""
    settings: dict


@router.put(
    "/settings",
    dependencies=[Depends(require_access("banner_only"))],
)
async def update_org_settings(
    request: UpdateSettingsRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """
    Update organization settings via deep merge.

    Only owner/admin can update settings. Accepts partial updates —
    only the provided keys are merged, preserving existing values.
    """
    if ctx.membership.role not in ('owner', 'admin'):
        raise HTTPException(status_code=403, detail="Only owners and admins can update settings")

    # Validate timezone if present — must be one of the IANA names the
    # frontend offers, kept in sync with auth_api.ALLOWED_TIMEZONES.
    if "timezone" in request.settings:
        from app.routes.auth_api import ALLOWED_TIMEZONES
        tz = request.settings.get("timezone")
        if tz not in ALLOWED_TIMEZONES:
            raise HTTPException(status_code=422, detail=f"Invalid timezone '{tz}'")

    org = ctx.organization
    ensure_default_settings(org)

    # Deep merge the incoming settings into existing
    org.settings = deep_merge(org.settings or {}, request.settings)
    db.commit()

    logger.info(f"Org {org.id} settings updated by user {ctx.user.id}")
    return {"settings": org.settings}


# =============================================================================
# Ownership Transfer (O.4 Danger Zone)
# =============================================================================

class TransferOwnershipRequest(BaseModel):
    """Transfer org ownership to another existing member."""
    new_owner_email: str = Field(..., description="Email of the user to become the new owner")
    confirm_email: str = Field(..., description="Re-typed new-owner email — guards against typos")


class TransferOwnershipResponse(BaseModel):
    new_owner_id: int
    new_owner_email: str
    previous_owner_id: int
    previous_owner_email: str


@router.post("/org/transfer-ownership", response_model=TransferOwnershipResponse)
async def transfer_organization_ownership(
    request: TransferOwnershipRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Transfer ownership of the current org to another existing member.

    Only the current owner can call this. The new owner must already be an
    active member of the org. The caller becomes an admin in their place.
    Emits an audit log entry. Idempotent only if new_owner == current owner
    (returns 400 — no-op).
    """
    if ctx.membership.role != 'owner':
        raise HTTPException(status_code=403, detail="Only the current owner can transfer ownership")

    if request.new_owner_email.strip().lower() != request.confirm_email.strip().lower():
        raise HTTPException(status_code=400, detail="Confirmation email does not match")

    new_owner_email = request.new_owner_email.strip().lower()
    if new_owner_email == ctx.user.email.lower():
        raise HTTPException(status_code=400, detail="You are already the owner of this organization")

    # Find target user
    new_owner_user = db.query(User).filter(User.email == new_owner_email).first()
    if not new_owner_user:
        raise HTTPException(
            status_code=404,
            detail=f"No user found with email {new_owner_email}",
        )

    # Confirm they're an active member of this org
    new_owner_member = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == ctx.organization.id,
        OrganizationMember.user_id == new_owner_user.id,
        OrganizationMember.status == 'active',
    ).first()
    if not new_owner_member:
        raise HTTPException(
            status_code=400,
            detail="The target user must already be an active member of this organization",
        )

    # Swap roles atomically
    previous_owner_id = ctx.user.id
    previous_owner_email = ctx.user.email
    ctx.membership.role = 'admin'
    new_owner_member.role = 'owner'

    # Audit
    from app.services.audit_service import log_audit, ACTION_UPDATE
    log_audit(
        db, str(ctx.organization.id), ctx.user.id, ACTION_UPDATE,
        resource_type='organization_ownership',
        resource_id=str(ctx.organization.id),
        changes={
            'previous_owner_id': previous_owner_id,
            'previous_owner_email': previous_owner_email,
            'new_owner_id': new_owner_user.id,
            'new_owner_email': new_owner_user.email,
        },
    )

    db.commit()
    logger.info(
        f"Org {ctx.organization.id} ownership transferred from "
        f"user {previous_owner_id} to user {new_owner_user.id}"
    )

    # Transactional emails — best-effort, never block the response. We send
    # AFTER the commit so we never email about a transfer that was rolled back.
    new_owner_name = (new_owner_user.full_name or "").strip() or new_owner_user.email
    previous_owner_name = (ctx.user.full_name or "").strip() or previous_owner_email
    org_name = ctx.organization.name or "Your workspace"
    workspace_url = f"{settings.FRONTEND_URL}/saas/dashboard"
    try:
        email_service.send_ownership_transferred_to_new_owner(
            to_email=new_owner_user.email,
            new_owner_name=new_owner_name,
            previous_owner_name=previous_owner_name,
            previous_owner_email=previous_owner_email,
            org_name=org_name,
            workspace_url=workspace_url,
        )
    except Exception as e:
        logger.warning(f"Failed to send ownership-transfer notice to new owner: {e}")
    try:
        email_service.send_ownership_transferred_to_previous_owner(
            to_email=previous_owner_email,
            previous_owner_name=previous_owner_name,
            new_owner_name=new_owner_name,
            new_owner_email=new_owner_user.email,
            org_name=org_name,
        )
    except Exception as e:
        logger.warning(f"Failed to send ownership-transfer receipt to previous owner: {e}")

    return TransferOwnershipResponse(
        new_owner_id=new_owner_user.id,
        new_owner_email=new_owner_user.email,
        previous_owner_id=previous_owner_id,
        previous_owner_email=previous_owner_email,
    )


# =============================================================================
# BAA (Business Associate Agreement) Endpoints
# =============================================================================

class BAAAcceptRequest(BaseModel):
    """BAA acceptance request"""
    baa_version: str = Field(default="1.0", description="Version of BAA being accepted")


class BAAStatusResponse(BaseModel):
    """BAA acceptance status"""
    accepted: bool
    version: Optional[str] = None
    accepted_at: Optional[datetime] = None


@router.get("/baa/status", response_model=BAAStatusResponse)
async def get_baa_status(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Check whether the organization has accepted the current BAA version."""
    from app.core.config import settings as app_settings
    current_version = getattr(app_settings, 'BAA_CURRENT_VERSION', '1.0')

    baa = db.query(BAAAcceptance).filter(
        BAAAcceptance.organization_id == ctx.organization.id,
        BAAAcceptance.baa_version == current_version,
    ).first()

    if baa:
        return BAAStatusResponse(accepted=True, version=baa.baa_version, accepted_at=baa.accepted_at)
    return BAAStatusResponse(accepted=False)


@router.post(
    "/baa/accept",
    response_model=BAAStatusResponse,
    dependencies=[Depends(require_access("banner_only"))],
)
async def accept_baa(
    request: BAAAcceptRequest,
    http_request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Record BAA acceptance for the organization."""
    import uuid as uuid_mod

    # Check if already accepted this version
    existing = db.query(BAAAcceptance).filter(
        BAAAcceptance.organization_id == ctx.organization.id,
        BAAAcceptance.baa_version == request.baa_version,
    ).first()

    if existing:
        return BAAStatusResponse(accepted=True, version=existing.baa_version, accepted_at=existing.accepted_at)

    baa = BAAAcceptance(
        id=str(uuid_mod.uuid4()),
        organization_id=ctx.organization.id,
        accepted_by_user_id=ctx.user.id,
        baa_version=request.baa_version,
        ip_address=http_request.client.host if http_request.client else None,
        user_agent=http_request.headers.get("User-Agent"),
    )
    db.add(baa)
    db.commit()

    logger.info(f"BAA v{request.baa_version} accepted by user {ctx.user.id} for org {ctx.organization.id}")
    return BAAStatusResponse(accepted=True, version=baa.baa_version, accepted_at=baa.accepted_at)


# =============================================================================
# Feature Access Endpoint
# =============================================================================

@router.get("/features")
async def get_available_features(
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Return the features available to the current organization.

    Used by the frontend to determine which nav items to show/lock.
    """
    from app.core.config import settings as app_settings
    tier = ctx.organization.subscription_tier
    tier_config = app_settings.SUBSCRIPTION_TIERS.get(tier, app_settings.SUBSCRIPTION_TIERS.get("free", {}))
    tier_features = tier_config.get("features", [])

    # Internal orgs get everything
    if "all" in tier_features:
        features = list(app_settings.SUBSCRIPTION_TIERS.get("standard", {}).get("features", []))
        features.extend(["ben", "media_generator"])
    else:
        features = list(tier_features)

    # Add active add-on features
    add_ons = ctx.organization.add_ons or {}
    active_add_ons = {}
    for module_key, module_config in app_settings.ADD_ON_MODULES.items():
        is_active = add_ons.get(module_key, False)
        active_add_ons[module_key] = {
            "active": is_active,
            "display_name": module_config["display_name"],
        }
        if is_active:
            features.append(module_config["feature"])

    return {
        "tier": tier,
        "features": features,
        "add_ons": active_add_ons,
    }


# =============================================================================
# Onboarding Wizard Endpoints
# =============================================================================

ONBOARDING_STEPS = [
    {"id": "org_profile", "title": "Set Up Your Organization"},
    {"id": "connect_platforms", "title": "Connect Your Platforms"},
    {"id": "import_leads", "title": "Import Your Leads"},
    {"id": "invite_team", "title": "Invite Your Team"},
    {"id": "explore_dashboard", "title": "Explore Your Dashboard"},
]


@router.get("/onboarding/status")
async def get_onboarding_status(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Get current onboarding wizard progress."""
    org = ctx.organization
    ensure_default_settings(org)
    db.commit()

    onboarding = org.settings.get("onboarding", {})
    completed = set(onboarding.get("completed_steps", []))
    skipped = set(onboarding.get("skipped_steps", []))
    wizard_dismissed = onboarding.get("wizard_dismissed", False)

    steps = []
    for step in ONBOARDING_STEPS:
        steps.append({
            "id": step["id"],
            "title": step["title"],
            "completed": step["id"] in completed,
            "skipped": step["id"] in skipped,
        })

    done_count = len(completed) + len(skipped)
    total = len(ONBOARDING_STEPS)

    return {
        "steps": steps,
        "percent_complete": int((done_count / total) * 100) if total > 0 else 0,
        "wizard_dismissed": wizard_dismissed,
        "all_complete": done_count >= total,
    }


class OnboardingStepRequest(BaseModel):
    """Request to complete or skip an onboarding step"""
    step_id: str


@router.post(
    "/onboarding/complete-step",
    dependencies=[Depends(require_access("banner_only"))],
)
async def complete_onboarding_step(
    request: OnboardingStepRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Mark an onboarding step as completed."""
    valid_ids = {s["id"] for s in ONBOARDING_STEPS}
    if request.step_id not in valid_ids:
        raise HTTPException(status_code=400, detail=f"Invalid step_id: {request.step_id}")

    org = ctx.organization
    ensure_default_settings(org)

    settings = dict(org.settings)
    onboarding = dict(settings.get("onboarding", {}))
    completed = list(onboarding.get("completed_steps", []))

    if request.step_id not in completed:
        completed.append(request.step_id)
    onboarding["completed_steps"] = completed
    settings["onboarding"] = onboarding
    org.settings = settings
    db.commit()

    return {"status": "ok", "step_id": request.step_id}


@router.post(
    "/onboarding/skip-step",
    dependencies=[Depends(require_access("banner_only"))],
)
async def skip_onboarding_step(
    request: OnboardingStepRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Mark an onboarding step as skipped."""
    valid_ids = {s["id"] for s in ONBOARDING_STEPS}
    if request.step_id not in valid_ids:
        raise HTTPException(status_code=400, detail=f"Invalid step_id: {request.step_id}")

    org = ctx.organization
    ensure_default_settings(org)

    settings = dict(org.settings)
    onboarding = dict(settings.get("onboarding", {}))
    skipped = list(onboarding.get("skipped_steps", []))

    if request.step_id not in skipped:
        skipped.append(request.step_id)
    onboarding["skipped_steps"] = skipped
    settings["onboarding"] = onboarding
    org.settings = settings
    db.commit()

    return {"status": "ok", "step_id": request.step_id}


@router.post(
    "/onboarding/dismiss",
    dependencies=[Depends(require_access("banner_only"))],
)
async def dismiss_onboarding(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Dismiss the onboarding wizard."""
    org = ctx.organization
    ensure_default_settings(org)

    settings = dict(org.settings)
    onboarding = dict(settings.get("onboarding", {}))
    onboarding["wizard_dismissed"] = True
    settings["onboarding"] = onboarding
    org.settings = settings
    db.commit()

    return {"status": "ok"}


# =============================================================================
# Onboarding Dashboard Status (Data-Driven)
# =============================================================================


class OnboardingChecklistItem(BaseModel):
    """A single onboarding checklist item with real completion status."""
    id: str
    title: str
    description: str
    completed: bool
    completed_at: Optional[datetime] = None
    action_url: Optional[str] = None
    action_label: Optional[str] = None


class IntegrationHealthSummary(BaseModel):
    """Lightweight integration health counts."""
    total_accounts: int = 0
    healthy: int = 0
    warning: int = 0
    stale: int = 0
    failing: int = 0


class OnboardingDashboardResponse(BaseModel):
    """Comprehensive onboarding dashboard status."""
    checklist: List[OnboardingChecklistItem]
    progress_percent: int
    all_complete: bool
    integration_health: IntegrationHealthSummary
    show_onboarding: bool
    dismissed: bool


@router.get("/onboarding/dashboard-status")
async def get_onboarding_dashboard_status(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Aggregated onboarding dashboard status with real completion data.

    Unlike /onboarding/status (which tracks manual wizard steps),
    this endpoint checks actual database state to determine completion.
    """
    org = ctx.organization
    org_id = ctx.org_id
    ensure_default_settings(org)
    db.commit()

    checklist = []

    # 1. Account created (always true)
    checklist.append(OnboardingChecklistItem(
        id="account_created",
        title="Create your account",
        description="Sign up for ClarionLabs.AI",
        completed=True,
        completed_at=org.created_at,
    ))

    # 2. BAA accepted
    baa_version = getattr(settings, "BAA_CURRENT_VERSION", "1.0")
    baa = db.query(BAAAcceptance).filter(
        BAAAcceptance.organization_id == org_id,
        BAAAcceptance.baa_version == baa_version,
    ).first()
    checklist.append(OnboardingChecklistItem(
        id="baa_accepted",
        title="Accept Business Associate Agreement",
        description="Required for HIPAA compliance",
        completed=baa is not None,
        completed_at=baa.accepted_at if baa else None,
        action_url="/saas/settings?tab=baa",
        action_label="Review BAA",
    ))

    # 3. At least one platform connected
    connected_count = db.query(sa_func.count(OrganizationOAuthConnection.id)).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.is_connected.is_(True),
    ).scalar()
    first_connection = db.query(OrganizationOAuthConnection.connected_at).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.is_connected.is_(True),
    ).order_by(OrganizationOAuthConnection.connected_at.asc()).first()
    platform_desc = (
        f"{connected_count} platform{'s' if connected_count != 1 else ''} connected"
        if connected_count > 0
        else "Link Google Ads, Meta Ads, or Salesforce"
    )
    checklist.append(OnboardingChecklistItem(
        id="platform_connected",
        title="Connect a data platform",
        description=platform_desc,
        completed=connected_count > 0,
        completed_at=first_connection[0] if first_connection else None,
        action_url="/saas/settings?tab=connections",
        action_label="Connect platforms",
    ))

    # 4. Team members invited (count > 1 active members)
    member_count = db.query(sa_func.count(OrganizationMember.id)).filter(
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == "active",
    ).scalar()
    team_desc = (
        f"{member_count - 1} team member{'s' if member_count - 1 != 1 else ''} added"
        if member_count > 1
        else "Add team members to collaborate"
    )
    checklist.append(OnboardingChecklistItem(
        id="team_invited",
        title="Invite your team",
        description=team_desc,
        completed=member_count > 1,
        action_url="/saas/settings?tab=team",
        action_label="Invite members",
    ))

    # 5. Subscription active
    sub_active = org.subscription_status == "active" and org.subscription_tier not in ("free",)
    checklist.append(OnboardingChecklistItem(
        id="subscription_active",
        title="Activate your subscription",
        description="Active subscription" if sub_active else "Upgrade from free trial",
        completed=sub_active,
        action_url="/saas/settings?tab=billing",
        action_label="View plans",
    ))

    # Calculate progress
    completed_count = sum(1 for item in checklist if item.completed)
    total = len(checklist)
    progress_percent = int((completed_count / total) * 100) if total > 0 else 0

    # Integration health summary
    health = IntegrationHealthSummary()
    now = datetime.utcnow()
    stale_cutoff = now - timedelta(hours=48)

    for model_cls in [OrganizationMetaAdsAccount, OrganizationGoogleAdsAccount, OrganizationGA4Account]:
        accounts = db.query(model_cls).filter(
            model_cls.organization_id == org_id,
        ).all()
        for acct in accounts:
            is_active = getattr(acct, "is_active", True)
            if not is_active:
                continue
            health.total_accounts += 1
            failures = getattr(acct, "consecutive_failures", 0) or 0
            last_sync = getattr(acct, "last_sync_at", None)

            if failures >= 3:
                health.failing += 1
            elif last_sync and last_sync < stale_cutoff:
                health.stale += 1
            elif failures > 0:
                health.warning += 1
            else:
                health.healthy += 1

    # Determine visibility
    onboarding_settings = org.settings.get("onboarding", {})
    dashboard_dismissed = onboarding_settings.get("dashboard_dismissed", False)
    show_onboarding = not dashboard_dismissed and progress_percent < 100

    return OnboardingDashboardResponse(
        checklist=checklist,
        progress_percent=progress_percent,
        all_complete=progress_percent >= 100,
        integration_health=health,
        show_onboarding=show_onboarding,
        dismissed=dashboard_dismissed,
    )


@router.post(
    "/onboarding/dismiss-dashboard",
    dependencies=[Depends(require_access("banner_only"))],
)
async def dismiss_onboarding_dashboard(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Dismiss the onboarding dashboard checklist (separate from wizard modal)."""
    org = ctx.organization
    ensure_default_settings(org)

    settings_dict = dict(org.settings)
    onboarding = dict(settings_dict.get("onboarding", {}))
    onboarding["dashboard_dismissed"] = True
    settings_dict["onboarding"] = onboarding
    org.settings = settings_dict
    db.commit()

    return {"status": "ok"}


# =============================================================================
# Product Tour Tracking
# =============================================================================


@router.post(
    "/onboarding/tour-completed",
    dependencies=[Depends(require_access("banner_only"))],
)
async def mark_tour_completed(
    body: dict,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Record that a user completed a specific product tour."""
    tour_id = body.get("tour_id")
    if not tour_id or not isinstance(tour_id, str):
        raise HTTPException(status_code=400, detail="tour_id is required")

    org = ctx.organization
    ensure_default_settings(org)

    settings_dict = dict(org.settings)
    onboarding = dict(settings_dict.get("onboarding", {}))
    tours_completed = dict(onboarding.get("tours_completed", {}))
    tours_completed[tour_id] = datetime.utcnow().isoformat()
    onboarding["tours_completed"] = tours_completed
    settings_dict["onboarding"] = onboarding
    org.settings = settings_dict

    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(org, "settings")
    db.commit()

    return {"status": "ok", "tour_id": tour_id}


@router.get("/onboarding/tour-status")
async def get_tour_status(
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Return which product tours have been completed."""
    org = ctx.organization
    onboarding = (org.settings or {}).get("onboarding", {})
    tours_completed = onboarding.get("tours_completed", {})

    return {"tours_completed": tours_completed}


# =============================================================================
# Demo / Sandbox Mode
# =============================================================================

DEMO_TOKEN_EXPIRE_HOURS = 4


class DemoLoginResponse(BaseModel):
    """Demo login response — same shape as SaaSTokenResponse with demo flag."""
    access_token: str
    token_type: str = "bearer"
    user_id: str
    expires_in: int = DEMO_TOKEN_EXPIRE_HOURS * 3600
    refresh_token: Optional[str] = None
    is_demo: bool = True


@router.post("/demo-login", response_model=DemoLoginResponse)
async def demo_login(db: Session = Depends(get_db)):
    """
    Instant demo login — no credentials required.

    Returns a read-only JWT scoped to the demo organization.
    The token includes an ``is_demo`` claim that triggers read-only
    enforcement in the tenant context layer.
    """
    from app.services.demo_service import DEMO_ORG_ID, DEMO_USER_EMAIL, seed_all_demo_data
    from app.models.sqlalchemy_models import CampaignPerformance

    user = db.query(User).filter(
        sa_func.lower(User.email) == DEMO_USER_EMAIL.strip().lower(),
        User.user_type == "saas",
    ).first()

    if not user:
        # Auto-provision demo org + user + sample data on first use
        try:
            logger.info("Demo environment not found — auto-provisioning...")
            seed_all_demo_data(db)
            user = db.query(User).filter(
                sa_func.lower(User.email) == DEMO_USER_EMAIL.strip().lower(),
                User.user_type == "saas",
            ).first()
        except Exception as e:
            logger.error(f"Failed to auto-provision demo environment: {e}")
            db.rollback()
    else:
        # User exists but data may be missing (partial seed from earlier failure).
        # Re-run seed — each function is idempotent and skips if data exists.
        has_data = db.query(CampaignPerformance).filter(
            CampaignPerformance.organization_id == DEMO_ORG_ID
        ).first()
        if not has_data:
            try:
                logger.info("Demo user exists but data missing — re-seeding...")
                seed_all_demo_data(db)
            except Exception as e:
                logger.error(f"Failed to re-seed demo data: {e}")
                db.rollback()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo environment not configured. Please contact support.",
        )

    access_token = create_saas_access_token(
        user_id=user.id,
        email=user.email,
        expires_delta=timedelta(hours=DEMO_TOKEN_EXPIRE_HOURS),
        extra_claims={"is_demo": True, "demo_org_id": DEMO_ORG_ID},
    )

    logger.info(f"Demo login issued for user {user.id}")

    return DemoLoginResponse(
        access_token=access_token,
        user_id=str(user.id),
    )


@router.post("/demo-reset")
async def demo_reset(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Reset demo data to baseline. Only available for demo org members.

    Deletes all demo data and re-seeds fresh sample data.
    """
    from app.services.demo_service import DEMO_ORG_ID, is_demo_org, reset_demo_data

    org_id = _get_user_org_id(current_user.id, db)
    if not is_demo_org(org_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reset is only available for demo accounts.",
        )

    reset_demo_data(db)
    logger.info(f"Demo data reset by user {current_user.id}")

    return {"message": "Demo data has been reset to baseline.", "status": "success"}
