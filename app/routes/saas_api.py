"""
SaaS Platform API Routes

Endpoints for the multi-tenant SaaS marketing platform:
- User authentication (register, login, profile)
- OAuth integrations (Google Ads, GA4, Salesforce, CTM)
- Connection management and health monitoring
"""

import secrets
import urllib.parse
from datetime import datetime, timedelta
from typing import Optional, List

import httpx
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.encryption import encrypt_token, decrypt_token
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationOAuthConnection
)
from app.models.saas_models import SaaSUser, SaaSRefreshToken
from app.core.saas_security import (
    get_password_hash,
    verify_password,
    create_saas_access_token,
    create_saas_refresh_token,
    validate_refresh_token,
    revoke_refresh_token,
    revoke_all_user_tokens,
    get_current_saas_user,
    ACCESS_TOKEN_EXPIRE_MINUTES
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.email_service import email_service
from app.services.oauth_token_service import (
    get_valid_token,
    validate_and_refresh_connection,
    TokenRefreshError
)


def _get_user_org_id(user_id: int, db: Session) -> str:
    """Get the primary organization_id for a user via OrganizationMember."""
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No organization membership found"
        )
    return member.organization_id

router = APIRouter(prefix="/saas", tags=["SaaS Platform"])


# =============================================================================
# Pydantic Models - Request/Response Schemas
# =============================================================================

class SaaSRegisterRequest(BaseModel):
    """Registration request schema"""
    email: EmailStr
    password: str = Field(..., min_length=8, description="Minimum 8 characters")
    company_name: str = Field(..., min_length=1, max_length=255)
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)


class SaaSLoginRequest(BaseModel):
    """Login request schema"""
    email: EmailStr
    password: str


class SaaSTokenResponse(BaseModel):
    """Token response schema (per OnboardingUi.md spec)"""
    access_token: str
    token_type: str = "bearer"
    user_id: str
    expires_in: int = ACCESS_TOKEN_EXPIRE_MINUTES * 60  # In seconds
    refresh_token: Optional[str] = None


class SaaSProfileResponse(BaseModel):
    """User profile response schema"""
    user_id: str
    email: str
    company_name: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    subscription_tier: str
    subscription_status: str
    trial_ends_at: Optional[datetime] = None
    created_at: datetime


class SaaSRefreshRequest(BaseModel):
    """Refresh token request schema"""
    refresh_token: str


class ServiceConnectionStatus(BaseModel):
    """Individual service connection status"""
    connected: bool
    healthy: bool
    connected_at: Optional[datetime] = None
    last_refresh: Optional[datetime] = None
    error_message: Optional[str] = None


class ConnectionStatusResponse(BaseModel):
    """All service connections status"""
    google_ads: ServiceConnectionStatus
    meta_ads: ServiceConnectionStatus
    ctm: ServiceConnectionStatus
    salesforce: ServiceConnectionStatus


class CTMConnectionRequest(BaseModel):
    """CTM API key connection request"""
    api_key: str
    api_secret: str


class MetaTokenConnectionRequest(BaseModel):
    """Meta System User Token connection request"""
    access_token: str
    account_id: str  # The ad account ID to use (e.g., "act_123456789")


class OAuthUrlResponse(BaseModel):
    """OAuth authorization URL response"""
    auth_url: str


# =============================================================================
# Authentication Endpoints
# =============================================================================

@router.post("/register", response_model=SaaSTokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    request: SaaSRegisterRequest,
    http_request: Request,
    db: Session = Depends(get_db)
):
    """
    Register a new SaaS user account.

    Creates User + Organization + OrganizationMember with 14-day free trial.
    Returns JWT access token and refresh token.
    """
    import re
    import uuid as uuid_mod

    logger.info(f"SaaS registration attempt: {request.email}")

    # Check if email already exists in unified users table
    existing_user = db.query(User).filter(User.email == request.email).first()
    if existing_user:
        logger.warning(f"SaaS registration failed - email exists: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    trial_ends_at = datetime.utcnow() + timedelta(days=14)
    full_name = f"{request.first_name} {request.last_name}".strip()

    # 1. Create unified User
    user = User(
        email=request.email,
        hashed_password=get_password_hash(request.password),
        full_name=full_name,
        first_name=request.first_name,
        last_name=request.last_name,
        company_name=request.company_name,
        user_type='saas',
        role='client',
        is_active=True,
        is_email_verified=False
    )
    db.add(user)
    db.flush()  # Get user.id

    # 2. Create Organization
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
    db.add(org)

    # 3. Create OrganizationMember (owner)
    member = OrganizationMember(
        id=str(uuid_mod.uuid4()),
        organization_id=org_id,
        user_id=user.id,
        role='owner',
        status='active'
    )
    db.add(member)

    # 4. Create legacy SaaSUser for refresh token FK compatibility
    legacy_saas_id = str(uuid_mod.uuid4())
    legacy_saas_user = SaaSUser(
        id=legacy_saas_id,
        email=request.email,
        hashed_password=user.hashed_password,
        first_name=request.first_name,
        last_name=request.last_name,
        company_name=request.company_name,
        subscription_tier='free',
        subscription_status='trialing',
        trial_ends_at=trial_ends_at,
        is_active=True,
        is_email_verified=False
    )
    db.add(legacy_saas_user)

    # Link unified user to legacy SaaS user
    user.legacy_saas_user_id = legacy_saas_id

    db.commit()
    db.refresh(user)

    logger.info(f"SaaS user registered: {user.id} ({user.email}), org: {org_id}")

    # Generate email verification token
    verification_token = secrets.token_urlsafe(32)
    user.email_verification_token = verification_token
    user.email_verification_token_expires = datetime.utcnow() + timedelta(hours=24)
    # Also set on legacy user for compatibility
    legacy_saas_user.email_verification_token = verification_token
    legacy_saas_user.email_verification_token_expires = user.email_verification_token_expires
    db.commit()

    try:
        email_service.send_verification_email(
            to_email=user.email,
            verification_token=verification_token,
            user_name=request.first_name
        )
        logger.info(f"Verification email sent to: {user.email}")
    except Exception as e:
        logger.error(f"Failed to send verification email to {user.email}: {e}")

    # Generate tokens (use unified user.id for access token)
    access_token = create_saas_access_token(user.id, user.email)
    # Refresh token uses legacy_saas_user_id for FK compatibility
    refresh_token = create_saas_refresh_token(
        db=db,
        user_id=legacy_saas_id,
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
    logger.info(f"SaaS login attempt: {request.email}")

    # Find user in unified table
    user = db.query(User).filter(
        User.email == request.email,
        User.user_type == 'saas'
    ).first()

    # Fallback to legacy saas_users table
    if not user:
        legacy_user = db.query(SaaSUser).filter(SaaSUser.email == request.email).first()
        if legacy_user:
            # Find unified user by legacy ID
            user = db.query(User).filter(
                User.legacy_saas_user_id == str(legacy_user.id)
            ).first()

    if not user:
        logger.warning(f"SaaS login failed - user not found: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Verify password
    if not verify_password(request.password, user.hashed_password):
        logger.warning(f"SaaS login failed - invalid password: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    if not user.is_active:
        logger.warning(f"SaaS login failed - inactive user: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is disabled"
        )

    # Update last login
    user.last_login = datetime.utcnow()
    db.commit()

    logger.info(f"SaaS login successful: {user.id} ({user.email})")

    # Generate tokens (access token uses unified user.id)
    access_token = create_saas_access_token(user.id, user.email)
    # Refresh token uses legacy_saas_user_id for FK compatibility
    refresh_user_id = user.legacy_saas_user_id or str(user.id)
    refresh_token = create_saas_refresh_token(
        db=db,
        user_id=refresh_user_id,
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
    email: EmailStr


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
        logger.warning(f"Email verification failed - token expired for user: {user.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token has expired. Please request a new verification email."
        )

    # Check if already verified
    if user.is_email_verified:
        logger.info(f"Email already verified for user: {user.email}")
        return {"message": "Email already verified", "verified": True}

    # Mark email as verified
    user.is_email_verified = True
    user.email_verification_token = None
    user.email_verification_token_expires = None
    db.commit()

    logger.info(f"Email verified successfully for user: {user.id} ({user.email})")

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

    Rate limited to prevent abuse. Generates a new token.
    """
    logger.info(f"Resend verification email request for: {request.email}")

    # Find user in unified table
    user = db.query(User).filter(
        User.email == request.email,
        User.user_type == 'saas'
    ).first()

    if not user:
        logger.info(f"Resend verification - email not found (silent): {request.email}")
        return {"message": "If the email exists, a verification link has been sent"}

    if user.is_email_verified:
        logger.info(f"Resend verification - already verified: {request.email}")
        return {"message": "Email is already verified"}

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
        logger.info(f"Verification email resent to: {user.email}")
    except Exception as e:
        logger.error(f"Failed to resend verification email to {user.email}: {e}")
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

    return SaaSProfileResponse(
        user_id=str(current_user.id),
        email=current_user.email,
        company_name=current_user.company_name or (org.name if org else ''),
        first_name=current_user.first_name,
        last_name=current_user.last_name,
        subscription_tier=org.subscription_tier if org else 'free',
        subscription_status=org.subscription_status if org else 'active',
        trial_ends_at=org.trial_ends_at if org else None,
        created_at=current_user.created_at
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

    # Look up unified user via legacy_saas_user_id (refresh tokens reference saas_users.id)
    user = db.query(User).filter(
        User.legacy_saas_user_id == token_record.user_id
    ).first()
    if not user or not user.is_active:
        logger.warning(f"SaaS token refresh failed - user not found/inactive: {token_record.user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive"
        )

    # Revoke old refresh token (token rotation for security)
    revoke_refresh_token(db, request.refresh_token)

    # Generate new tokens (access token uses unified user.id)
    access_token = create_saas_access_token(user.id, user.email)
    new_refresh_token = create_saas_refresh_token(
        db=db,
        user_id=user.legacy_saas_user_id,  # FK compatibility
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


@router.post("/logout")
async def logout(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Logout user and revoke all refresh tokens.

    Client should also clear local storage.
    """
    # Revoke refresh tokens using legacy_saas_user_id (FK to saas_users)
    legacy_id = current_user.legacy_saas_user_id or str(current_user.id)
    revoked_count = revoke_all_user_tokens(db, legacy_id)
    logger.info(f"SaaS logout: {current_user.id}, revoked {revoked_count} tokens")

    return {"message": "Logged out successfully", "tokens_revoked": revoked_count}


# =============================================================================
# OAuth Authorization Endpoints
# =============================================================================

@router.get("/oauth/google-ads/authorize", response_model=OAuthUrlResponse)
async def google_ads_authorize(
    redirect_after: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user)
):
    """
    Get Google Ads OAuth authorization URL.

    User will be redirected to Google to grant access.
    """
    # TODO: Implement with saas_oauth_service
    # For now, return placeholder
    logger.info(f"Google Ads OAuth authorize requested: {current_user.id}")

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Google Ads OAuth not yet configured. Please add SAAS_GOOGLE_CLIENT_ID to environment."
    )


@router.get("/oauth/google-ads/callback")
async def google_ads_callback(
    code: str,
    state: str,
    db: Session = Depends(get_db)
):
    """
    Handle Google Ads OAuth callback.

    Exchanges authorization code for tokens.
    """
    # TODO: Implement with saas_oauth_service
    logger.info(f"Google Ads OAuth callback received")

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Google Ads OAuth callback not yet implemented"
    )


@router.get("/oauth/ga4/authorize", response_model=OAuthUrlResponse)
async def ga4_authorize(
    redirect_after: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user)
):
    """
    Get Google Analytics 4 OAuth authorization URL.
    """
    logger.info(f"GA4 OAuth authorize requested: {current_user.id}")

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="GA4 OAuth not yet configured. Please add SAAS_GOOGLE_CLIENT_ID to environment."
    )


@router.get("/oauth/ga4/callback")
async def ga4_callback(
    code: str,
    state: str,
    db: Session = Depends(get_db)
):
    """
    Handle GA4 OAuth callback.
    """
    logger.info(f"GA4 OAuth callback received")

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="GA4 OAuth callback not yet implemented"
    )


# In-memory state store for Salesforce OAuth (in production, use Redis)
_salesforce_oauth_states: dict[str, dict] = {}


@router.get("/oauth/salesforce/authorize", response_model=OAuthUrlResponse)
async def salesforce_authorize(
    redirect_after: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get Salesforce OAuth authorization URL.

    User will be redirected to Salesforce to grant access.
    The Connected App must have "Refresh Token Policy" set to "Refresh token is valid until revoked"
    for permanent access.
    """
    logger.info(f"Salesforce OAuth authorize requested by user: {current_user.id}")

    # Check if Salesforce OAuth is configured
    if not settings.SALESFORCE_CLIENT_ID or not settings.SALESFORCE_CLIENT_SECRET:
        logger.error("Salesforce OAuth not configured - missing SALESFORCE_CLIENT_ID or SALESFORCE_CLIENT_SECRET")
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Salesforce OAuth not configured. Please contact support."
        )

    # Generate secure state parameter (CSRF protection)
    state = secrets.token_urlsafe(32)
    org_id = _get_user_org_id(current_user.id, db)
    _salesforce_oauth_states[state] = {
        "user_id": current_user.id,
        "org_id": org_id,
        "created_at": datetime.utcnow(),
        "redirect_after": redirect_after
    }

    # Build OAuth authorization URL
    # https://help.salesforce.com/s/articleView?id=sf.remoteaccess_oauth_web_server_flow.htm
    params = {
        "client_id": settings.SALESFORCE_CLIENT_ID,
        "redirect_uri": settings.SALESFORCE_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "state": state
        # Note: Removed explicit scope - Connected App has "Full access (full)" configured
    }

    auth_url = f"https://login.salesforce.com/services/oauth2/authorize?{urllib.parse.urlencode(params)}"

    logger.info(f"Generated Salesforce OAuth URL for user {current_user.id}")

    return OAuthUrlResponse(auth_url=auth_url)


@router.get("/oauth/salesforce/callback")
async def salesforce_callback(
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
            url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message={error_msg}"
        )

    if not code or not state:
        logger.warning("Salesforce OAuth callback missing code or state")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message=Missing+authorization+code"
        )

    # Validate state (CSRF protection)
    state_data = _salesforce_oauth_states.pop(state, None)
    if not state_data:
        logger.warning(f"Salesforce OAuth invalid or expired state: {state[:20]}...")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message=Invalid+or+expired+session"
        )

    user_id = state_data["user_id"]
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
                    url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message=Token+exchange+failed"
                )

            token_data = token_response.json()
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")
            instance_url = token_data.get("instance_url")

            if not access_token:
                # SECURITY: Don't log token_data as it may contain partial credentials
                logger.error("No access token in Salesforce response")
                return RedirectResponse(
                    url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message=No+access+token+received"
                )

            if not refresh_token:
                logger.warning("No refresh token received - user may need to re-authorize later")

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
            url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message=Connection+error"
        )

    # Get org_id from state, or resolve from user
    org_id = state_data.get("org_id")
    if not org_id:
        sf_user = db.query(User).filter(User.id == user_id).first()
        if not sf_user:
            logger.error(f"No user found for id: {user_id}")
            return RedirectResponse(
                url=f"{settings.FRONTEND_URL}/saas/connections?error=salesforce_oauth_failed&message=User+not+found"
            )
        org_id = _get_user_org_id(sf_user.id, db)

    # Store connection in database
    existing_connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "salesforce"
    ).first()

    now = datetime.utcnow()

    if existing_connection:
        existing_connection.set_access_token(access_token)
        existing_connection.set_refresh_token(refresh_token)
        existing_connection.account_id = instance_url
        existing_connection.account_name = f"Salesforce ({username})" if username else "Salesforce"
        existing_connection.token_expires_at = None
        existing_connection.scopes = ["api", "refresh_token", "offline_access"]
        existing_connection.is_connected = True
        existing_connection.is_healthy = True
        existing_connection.connected_at = now
        existing_connection.last_refresh_at = now
        existing_connection.error_message = None
        existing_connection.updated_at = now
        existing_connection.connected_by_user_id = user_id
    else:
        new_connection = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=user_id,
            service="salesforce",
            account_id=instance_url,
            account_name=f"Salesforce ({username})" if username else "Salesforce",
            token_expires_at=None,
            scopes=["api", "refresh_token", "offline_access"],
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now
        )
        new_connection.set_access_token(access_token)
        new_connection.set_refresh_token(refresh_token)
        db.add(new_connection)

    db.commit()

    logger.info(f"Salesforce OAuth connected for org {org_id}: {instance_url}")

    # Redirect to connections page with success
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/saas/connections?salesforce=connected"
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
    """
    # Fetch all connections for user's organization
    org_id = _get_user_org_id(current_user.id, db)
    connections = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id
    ).all()

    # Build status map
    conn_map = {c.service: c for c in connections}

    def get_status(service: str) -> ServiceConnectionStatus:
        conn = conn_map.get(service)
        if not conn:
            return ServiceConnectionStatus(connected=False, healthy=False)
        return ServiceConnectionStatus(
            connected=conn.is_connected,
            healthy=conn.is_healthy,
            connected_at=conn.connected_at,
            last_refresh=conn.last_refresh_at,
            error_message=conn.error_message
        )

    return ConnectionStatusResponse(
        google_ads=get_status("google_ads"),
        meta_ads=get_status("meta_ads"),
        ctm=get_status("ctm"),
        salesforce=get_status("salesforce")
    )


@router.post("/connections/{service}/test")
async def test_connection(
    service: str,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Test a service connection health.
    """
    valid_services = ["google_ads", "ga4", "salesforce", "ctm", "meta_ads"]
    if service not in valid_services:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid service. Must be one of: {valid_services}"
        )

    # Find connection
    org_id = _get_user_org_id(current_user.id, db)
    connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == service
    ).first()

    if not connection or not connection.is_connected:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active connection found for {service}"
        )

    logger.info(f"Testing {service} connection for user: {current_user.id}")

    # Validate connection and refresh token if needed
    is_valid, error_message = await validate_and_refresh_connection(connection, db)

    if not is_valid:
        return {
            "service": service,
            "healthy": False,
            "message": f"Connection test failed: {error_message}",
            "requires_reauth": "expired" in error_message.lower() or "revoked" in error_message.lower()
        }

    return {"service": service, "healthy": True, "message": "Connection test passed"}


@router.delete("/connections/{service}")
async def disconnect_service(
    service: str,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Disconnect a service.
    """
    valid_services = ["google_ads", "ga4", "salesforce", "ctm", "meta_ads"]
    if service not in valid_services:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid service. Must be one of: {valid_services}"
        )

    # Find and delete connection
    org_id = _get_user_org_id(current_user.id, db)
    connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == service
    ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No connection found for {service}"
        )

    db.delete(connection)
    db.commit()

    logger.info(f"Disconnected {service} for user: {current_user.id}")

    return {"message": f"{service} disconnected successfully"}


@router.post("/connections/ctm")
async def connect_ctm(
    request: CTMConnectionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Connect Call Tracking Metrics using API credentials (not OAuth).
    """
    logger.info(f"CTM connection attempt for user: {current_user.id}")

    # Check for existing connection
    org_id = _get_user_org_id(current_user.id, db)
    existing = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "ctm"
    ).first()

    if existing:
        existing.set_access_token(request.api_key)
        existing.set_refresh_token(request.api_secret)
        existing.is_connected = True
        existing.is_healthy = True
        existing.connected_at = datetime.utcnow()
        existing.updated_at = datetime.utcnow()
        existing.connected_by_user_id = current_user.id
        db.commit()
    else:
        connection = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=current_user.id,
            service="ctm",
            is_connected=True,
            is_healthy=True,
            connected_at=datetime.utcnow()
        )
        connection.set_access_token(request.api_key)
        connection.set_refresh_token(request.api_secret)
        db.add(connection)
        db.commit()

    logger.info(f"CTM connected for user: {current_user.id}")

    return {"message": "CTM connected successfully", "service": "ctm", "connected": True}


# =============================================================================
# Meta (Facebook) Ads - System User Token Connection
# =============================================================================

@router.post("/connections/meta-ads/token")
async def connect_meta_with_token(
    request: MetaTokenConnectionRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Connect Meta Ads using a System User access token.

    System User tokens can be set to never expire in Meta Business Manager.
    This is the recommended method for permanent access.

    Steps for users to generate a System User token:
    1. Go to Meta Business Manager → Business Settings
    2. Navigate to Users → System Users
    3. Create a new System User (or use existing)
    4. Click "Generate Token"
    5. Select your app and grant "ads_read" permission
    6. Set expiration to "Never"
    7. Copy the token and paste it here
    """
    logger.info(f"Meta token connection attempt for user: {current_user.id}")

    # Validate the token by making a test API call
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # First, verify the token is valid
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

            # Verify the ad account exists and is accessible
            account_response = await client.get(
                f"https://graph.facebook.com/v18.0/{request.account_id}",
                params={
                    "access_token": request.access_token,
                    "fields": "id,name,account_status,currency,business_name"
                }
            )

            if account_response.status_code != 200:
                error_data = account_response.json().get("error", {})
                error_message = error_data.get("message", "Cannot access ad account")
                logger.warning(f"Meta ad account access failed: {error_message}")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot access ad account: {error_message}. Make sure the System User has access to this ad account."
                )

            account_data = account_response.json()
            account_name = account_data.get("name", "Unknown")

            # Check account status
            if account_data.get("account_status") != 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This ad account is not active. Please select an active ad account."
                )

            logger.info(f"Token validated for account: {account_name} ({request.account_id})")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Meta token validation error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error validating token. Please try again."
        )

    # Store connection in database
    org_id = _get_user_org_id(current_user.id, db)
    existing = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads"
    ).first()

    now = datetime.utcnow()

    if existing:
        existing.set_access_token(request.access_token)
        existing.token_expires_at = None  # System User tokens don't expire
        existing.account_id = request.account_id
        existing.account_name = account_name
        existing.scopes = ["ads_read", "ads_management"]
        existing.is_connected = True
        existing.is_healthy = True
        existing.connected_at = now
        existing.last_refresh_at = now
        existing.error_message = None
        existing.updated_at = now
        existing.connected_by_user_id = current_user.id
    else:
        new_connection = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=current_user.id,
            service="meta_ads",
            token_expires_at=None,  # System User tokens don't expire
            account_id=request.account_id,
            account_name=account_name,
            scopes=["ads_read", "ads_management"],
            is_connected=True,
            is_healthy=True,
            connected_at=now,
            last_refresh_at=now
        )
        new_connection.set_access_token(request.access_token)
        db.add(new_connection)

    db.commit()

    logger.info(f"Meta Ads connected via token for org {org_id}: {account_name}")

    return {
        "message": "Meta Ads connected successfully",
        "service": "meta_ads",
        "connected": True,
        "account_id": request.account_id,
        "account_name": account_name,
        "expires": "never"
    }


# =============================================================================
# Meta (Facebook) Ads OAuth (Legacy - kept for backwards compatibility)
# =============================================================================

# In-memory state store for OAuth (in production, use Redis)
_meta_oauth_states: dict[str, dict] = {}


@router.get("/oauth/meta-ads/authorize", response_model=OAuthUrlResponse)
async def meta_ads_authorize(
    request: Request,
    redirect_after: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get Meta Ads OAuth authorization URL.

    Returns the URL to redirect user to Facebook for authorization.
    Required scopes: ads_read, ads_management, business_management
    """
    logger.info(f"Meta Ads OAuth authorize requested by user: {current_user.id}")

    # Check if Meta OAuth is configured
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        logger.error("Meta OAuth not configured - missing META_APP_ID or META_APP_SECRET")
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Meta Ads OAuth not configured. Please contact support."
        )

    # Generate secure state parameter (CSRF protection)
    state = secrets.token_urlsafe(32)
    org_id = _get_user_org_id(current_user.id, db)
    _meta_oauth_states[state] = {
        "user_id": current_user.id,
        "org_id": org_id,
        "created_at": datetime.utcnow(),
        "redirect_after": redirect_after
    }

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

    # Validate state (CSRF protection)
    state_data = _meta_oauth_states.pop(state, None)
    if not state_data:
        logger.warning(f"Meta OAuth invalid or expired state: {state[:20]}...")
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/saas/settings?error=meta_oauth_failed&message=Invalid+or+expired+session"
        )

    user_id = state_data["user_id"]
    org_id = state_data.get("org_id")
    logger.info(f"Meta OAuth callback for user: {user_id}, org: {org_id}")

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

    # If org_id not in state (legacy state), resolve it
    if not org_id:
        resolved_user = db.query(User).filter(User.id == user_id).first()
        if resolved_user:
            org_id = _get_user_org_id(resolved_user.id, db)

    # Store connection in database (no account selected yet - user will pick)
    existing_connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads"
    ).first()

    token_expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

    if existing_connection:
        existing_connection.set_access_token(access_token)
        existing_connection.token_expires_at = token_expires_at
        existing_connection.scopes = settings.META_OAUTH_SCOPES.split(",")
        existing_connection.is_connected = True
        existing_connection.is_healthy = True
        existing_connection.connected_at = datetime.utcnow()
        existing_connection.last_refresh_at = datetime.utcnow()
        existing_connection.error_message = None
        existing_connection.updated_at = datetime.utcnow()
        existing_connection.connected_by_user_id = user_id
    else:
        new_connection = OrganizationOAuthConnection(
            organization_id=org_id,
            connected_by_user_id=user_id,
            service="meta_ads",
            token_expires_at=token_expires_at,
            account_id=None,
            account_name=None,
            scopes=settings.META_OAUTH_SCOPES.split(","),
            is_connected=True,
            is_healthy=True,
            connected_at=datetime.utcnow(),
            last_refresh_at=datetime.utcnow()
        )
        new_connection.set_access_token(access_token)
        db.add(new_connection)

    db.commit()

    logger.info(f"Meta Ads OAuth connected for org {org_id}, found {len(ad_accounts)} accounts")

    # Redirect to account picker page
    # If only one account, we could auto-select, but let's show picker for transparency
    return RedirectResponse(
        url=f"{settings.FRONTEND_URL}/saas/meta-accounts?connected=true&count={len(ad_accounts)}"
    )


@router.get("/oauth/meta-ads/accounts")
async def get_meta_ad_accounts(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Get list of connected Meta ad accounts for the current user.
    """
    org_id = _get_user_org_id(current_user.id, db)
    connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads",
        OrganizationOAuthConnection.is_connected == True
    ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found. Please connect your Meta Ads account."
        )

    # Fetch current ad accounts from Meta API
    try:
        # Get valid token (decrypts and refreshes if needed)
        access_token = await get_valid_token(connection, db)

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://graph.facebook.com/v18.0/me/adaccounts",
                params={
                    "access_token": access_token,
                    "fields": "id,name,account_status,currency,business_name"
                }
            )

            if response.status_code != 200:
                logger.error(f"Failed to fetch Meta ad accounts: {response.text}")
                # Mark connection as unhealthy
                connection.is_healthy = False
                connection.error_message = "Failed to fetch ad accounts"
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to fetch ad accounts from Meta. Please reconnect."
                )

            accounts_data = response.json().get("data", [])

            return {
                "accounts": [
                    {
                        "id": acc["id"],
                        "name": acc.get("name", "Unknown"),
                        "business_name": acc.get("business_name"),
                        "currency": acc.get("currency"),
                        "status": "active" if acc.get("account_status") == 1 else "inactive",
                        "is_selected": acc["id"] == connection.account_id
                    }
                    for acc in accounts_data
                ],
                "selected_account_id": connection.account_id
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching Meta ad accounts: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching ad accounts"
        )


@router.post("/oauth/meta-ads/select-account")
async def select_meta_ad_account(
    request: Request,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    """
    Select which Meta ad account to use for this user.
    """
    body = await request.json()
    account_id = body.get("account_id")

    if not account_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="account_id is required"
        )

    org_id = _get_user_org_id(current_user.id, db)
    connection = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service == "meta_ads",
        OrganizationOAuthConnection.is_connected == True
    ).first()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Meta Ads connection found"
        )

    # Verify the account belongs to this user
    try:
        # Get valid token (decrypts and refreshes if needed)
        access_token = await get_valid_token(connection, db)

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://graph.facebook.com/v18.0/me/adaccounts",
                params={
                    "access_token": access_token,
                    "fields": "id,name"
                }
            )

            if response.status_code == 200:
                accounts = response.json().get("data", [])
                account_ids = [acc["id"] for acc in accounts]

                if account_id not in account_ids:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="This ad account does not belong to your Meta account"
                    )

                # Find account name
                account_name = next(
                    (acc.get("name") for acc in accounts if acc["id"] == account_id),
                    None
                )

                # Update connection with selected account
                connection.account_id = account_id
                connection.account_name = account_name
                connection.updated_at = datetime.utcnow()
                db.commit()

                logger.info(f"User {current_user.id} selected Meta ad account: {account_id}")

                return {
                    "message": "Ad account selected successfully",
                    "account_id": account_id,
                    "account_name": account_name
                }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error selecting Meta ad account: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error selecting ad account"
        )
