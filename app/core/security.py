from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, Union, List, TYPE_CHECKING
from uuid import UUID
from fastapi import HTTPException, Security, Depends, Request
from fastapi.security import APIKeyHeader, HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
import bcrypt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_app_db
from app.models.sqlalchemy_models import User, Organization, OrganizationMember

if TYPE_CHECKING:
    pass


# =============================================================================
# Unified User Type for both Internal and SaaS users
# =============================================================================

@dataclass
class UnifiedUser:
    """
    Unified user representation that works for both internal and SaaS users.
    Use this in routes that need to handle both user types.
    """
    id: str  # String to support both int IDs and UUIDs
    email: str
    full_name: Optional[str]
    is_active: bool
    user_type: str  # "internal" or "saas"
    role: Optional[str] = None

    # NOTE: allowed_campaign_ids/allowed_customer_ids removed in Phase 7
    # Access control is now handled by RLS + organization_id

    # SaaS user fields
    company_name: Optional[str] = None
    subscription_tier: Optional[str] = None
    subscription_status: Optional[str] = None
    saas_user_id: Optional[str] = None  # Original SaaS user UUID for DB lookups


# =============================================================================
# Organization Context for Multi-Tenant RLS
# =============================================================================

@dataclass
class OrganizationContext:
    """
    Organization context for multi-tenant data access.

    This context is used to:
    1. Set PostgreSQL session variables for RLS (Row Level Security)
    2. Provide organization info to routes that need it
    3. Track superadmin status for RLS bypass
    """
    organization_id: UUID
    organization_name: str
    organization_slug: str
    org_type: str  # 'platform_provider' or 'client'
    member_role: str  # User's role in this organization
    is_platform_superadmin: bool  # Can see all orgs' data

    @property
    def is_platform_provider(self) -> bool:
        """Check if this is the ClearPath platform provider organization."""
        return self.org_type == 'platform_provider'


# ClearPath's fixed organization ID (assigned during migration)
CLEARPATH_ORG_ID = UUID("11111111-1111-1111-1111-111111111111")


# Password hashing - using bcrypt directly to avoid passlib version issues
# pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# API Key headers (for system-to-system auth)
api_key_header = APIKeyHeader(name="Authorization", auto_error=False)
x_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# JWT Bearer token (for user auth)
security = HTTPBearer()
security_optional = HTTPBearer(auto_error=False)  # For optional auth endpoints

# JWT Configuration
SECRET_KEY = settings.SECRET_KEY if hasattr(settings, 'SECRET_KEY') else "your-secret-key-change-this-in-production"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days


# Password utilities
def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against a hash using bcrypt directly"""
    try:
        # Bcrypt has a 72 byte limit
        password_bytes = plain_password.encode('utf-8')[:72]
        hash_bytes = hashed_password.encode('utf-8')
        return bcrypt.checkpw(password_bytes, hash_bytes)
    except Exception as e:
        print(f"Password verification error: {e}")
        return False


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt directly"""
    # Bcrypt has a 72 byte limit
    password_bytes = password.encode('utf-8')[:72]
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode('utf-8')


# JWT token utilities
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode.update({"exp": expire, "iat": datetime.utcnow()})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT token"""
    try:
        # Disable subject validation since we use integer user IDs
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_sub": False})
        return payload
    except JWTError:
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


# Password reset token utilities
PASSWORD_RESET_TOKEN_EXPIRE_MINUTES = 60  # 1 hour


def create_password_reset_token(user_id: int, email: str) -> str:
    """Create a JWT token specifically for password reset"""
    expires_delta = timedelta(minutes=PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
    expire = datetime.utcnow() + expires_delta

    to_encode = {
        "sub": user_id,
        "email": email,
        "purpose": "password_reset",
        "exp": expire,
        "iat": datetime.utcnow()
    }

    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_password_reset_token(token: str) -> Optional[dict]:
    """
    Decode and validate a password reset token.
    Returns None if invalid or expired.
    """
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_sub": False})

        # Verify this is a password reset token
        if payload.get("purpose") != "password_reset":
            return None

        # Verify required fields exist
        if not payload.get("sub") or not payload.get("email"):
            return None

        return payload
    except JWTError:
        return None


# Authentication dependencies
async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security),
    db: Session = Depends(get_app_db)
) -> User:
    """
    Get the current authenticated user from JWT token.
    This should be used as a dependency in protected routes.
    """
    from loguru import logger

    if not credentials:
        logger.warning("Authentication failed: No credentials provided")
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    logger.debug(f"Attempting authentication with token: {token[:20]}...")

    try:
        payload = decode_access_token(token)
        logger.debug(f"Token decoded successfully: {payload}")
    except HTTPException as e:
        logger.warning(f"Token decode failed: {e.detail}")
        raise

    user_id: int = payload.get("sub")
    if user_id is None:
        logger.warning(f"No user_id in token payload: {payload}")
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Fetch user from database
    logger.debug(f"Looking up user with ID: {user_id}")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        logger.warning(f"User not found in database: {user_id}")
        raise HTTPException(
            status_code=401,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        logger.warning(f"Inactive user attempted access: {user_id}")
        raise HTTPException(status_code=400, detail="Inactive user")

    # Update last login
    user.last_login = datetime.utcnow()
    db.commit()

    logger.debug(f"Authentication successful for user: {user.email} (ID: {user_id})")
    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """Get current active user (additional check)"""
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_optional),
    db: Session = Depends(get_app_db)
) -> Optional[User]:
    """
    Get the current authenticated user if token provided, otherwise return None.
    Use this for endpoints that work with or without authentication.
    """
    if not credentials:
        return None

    try:
        payload = decode_access_token(credentials.credentials)
        user_id: int = payload.get("sub")
        if user_id is None:
            return None

        user = db.query(User).filter(User.id == user_id).first()
        if user is None or not user.is_active:
            return None

        return user
    except Exception:
        return None


async def get_current_admin_user(
    current_user: User = Depends(get_current_active_user)
) -> User:
    """Get current user and verify they have admin role"""
    if hasattr(current_user, 'role') and current_user.role != 'admin':
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )
    return current_user


async def get_current_client_user(
    current_user: User = Depends(get_current_active_user)
) -> User:
    """Get current user and verify they have client role"""
    if hasattr(current_user, 'role') and current_user.role != 'client':
        raise HTTPException(
            status_code=403,
            detail="Client access required"
        )
    return current_user


async def get_current_clearpath_employee(
    current_user: User = Depends(get_current_active_user)
) -> User:
    """Get current user and verify they are a ClearPath employee or admin"""
    allowed_roles = ['clearpath_employee', 'admin']
    if hasattr(current_user, 'role') and current_user.role not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail="ClearPath employee access required"
        )
    return current_user


# =============================================================================
# Multi-Tenant Organization Context
# =============================================================================

async def get_current_organization(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
    x_organization_id: Optional[str] = None  # Header for org switching (future)
) -> OrganizationContext:
    """
    Get the organization context for the current user.

    This dependency:
    1. Looks up the user's organization membership
    2. Returns organization context for RLS filtering
    3. Determines if user is a platform superadmin

    For users in multiple organizations (future), the X-Organization-ID header
    can be used to specify which organization context to use.

    Usage:
        @router.get("/data")
        async def get_data(
            org: OrganizationContext = Depends(get_current_organization),
            db: Session = Depends(get_app_db)
        ):
            # RLS will automatically filter by org.organization_id
            return db.query(SomeModel).all()
    """
    from loguru import logger

    # Find user's organization membership
    membership = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == current_user.id,
        OrganizationMember.status == 'active'
    ).first()

    if not membership:
        logger.warning(f"User {current_user.id} has no active organization membership")
        raise HTTPException(
            status_code=403,
            detail="No organization membership found. Please contact support."
        )

    # Get the organization
    organization = db.query(Organization).filter(
        Organization.id == membership.organization_id
    ).first()

    if not organization:
        logger.error(f"Organization {membership.organization_id} not found for user {current_user.id}")
        raise HTTPException(
            status_code=500,
            detail="Organization not found"
        )

    if organization.status != 'active':
        logger.warning(f"User {current_user.id} tried to access inactive organization {organization.id}")
        raise HTTPException(
            status_code=403,
            detail="Organization is inactive"
        )

    # Determine if user is a platform superadmin
    # Superadmins are members of the platform_provider org with 'superadmin' role
    is_superadmin = (
        organization.org_type == 'platform_provider' and
        membership.role == 'superadmin'
    )

    logger.debug(
        f"Organization context: user={current_user.id}, org={organization.slug}, "
        f"role={membership.role}, superadmin={is_superadmin}"
    )

    return OrganizationContext(
        organization_id=organization.id,
        organization_name=organization.name,
        organization_slug=organization.slug,
        org_type=organization.org_type,
        member_role=membership.role,
        is_platform_superadmin=is_superadmin
    )


async def get_current_organization_optional(
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_app_db)
) -> Optional[OrganizationContext]:
    """
    Get organization context if user is authenticated, otherwise return None.
    Use this for endpoints that work with or without authentication.
    """
    if not current_user:
        return None

    try:
        # Reuse the main function logic
        membership = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == current_user.id,
            OrganizationMember.status == 'active'
        ).first()

        if not membership:
            return None

        organization = db.query(Organization).filter(
            Organization.id == membership.organization_id
        ).first()

        if not organization or organization.status != 'active':
            return None

        is_superadmin = (
            organization.org_type == 'platform_provider' and
            membership.role == 'superadmin'
        )

        return OrganizationContext(
            organization_id=organization.id,
            organization_name=organization.name,
            organization_slug=organization.slug,
            org_type=organization.org_type,
            member_role=membership.role,
            is_platform_superadmin=is_superadmin
        )
    except Exception:
        return None


# Legacy API Key authentication (kept for backward compatibility)
async def get_api_key(api_key: str = Security(api_key_header)):
    """
    Validate API key from Authorization header (legacy system-to-system auth)
    """
    if not api_key:
        raise HTTPException(status_code=403, detail="Missing API Key")

    # Remove 'Bearer ' prefix if present
    if api_key.startswith("Bearer "):
        api_key = api_key[7:]

    if api_key != settings.API_KEY:
        raise HTTPException(status_code=403, detail="Invalid API Key")

    return api_key


async def verify_api_key(x_api_key: str = Security(x_api_key_header)):
    """
    Validate API key from X-API-Key header (for LLM endpoints, legacy)
    """
    if not x_api_key:
        raise HTTPException(status_code=403, detail="Missing API Key")

    if x_api_key != settings.API_KEY:
        raise HTTPException(status_code=403, detail="Invalid API Key")

    return x_api_key


# =============================================================================
# Zapier Webhook Authentication (for Power Dialer lead ingestion)
# =============================================================================

# Webhook secret header
zapier_webhook_header = APIKeyHeader(name="X-Webhook-Secret", auto_error=False)


async def verify_zapier_webhook(
    webhook_secret: Optional[str] = Security(zapier_webhook_header),
    x_api_key: Optional[str] = Security(x_api_key_header)
) -> str:
    """
    Verify Zapier webhook request.

    Accepts either:
    1. X-Webhook-Secret header with ZAPIER_WEBHOOK_SECRET
    2. X-API-Key header with standard API_KEY (for testing)

    Returns the validated credential.
    """
    # Try webhook secret first
    if webhook_secret:
        expected = getattr(settings, 'ZAPIER_WEBHOOK_SECRET', None)
        if expected and webhook_secret == expected:
            return webhook_secret

    # Fall back to API key for testing/admin access
    if x_api_key:
        if x_api_key == settings.API_KEY:
            return x_api_key

    raise HTTPException(
        status_code=403,
        detail="Invalid webhook credentials. Provide X-Webhook-Secret or X-API-Key header."
    )


# =============================================================================
# Unified Authentication (supports both Internal and SaaS users)
# =============================================================================

async def get_unified_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security),
    db: Session = Depends(get_app_db)
) -> UnifiedUser:
    """
    Get the current authenticated user from JWT token.
    Works with both internal user tokens and SaaS user tokens.

    Returns a UnifiedUser object that provides a common interface
    for routes that need to handle both user types.

    The user_type field indicates which type of user:
    - "internal": ClearPath employee (full access to all data)
    - "saas": SaaS platform user (access only to their connected data)
    """
    from loguru import logger
    from app.models.saas_models import SaaSUser

    if not credentials:
        logger.warning("Unified auth failed: No credentials provided")
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    logger.debug(f"Unified auth attempt with token: {token[:20]}...")

    try:
        # Decode token (works for both types since they use same secret/algorithm)
        payload = jwt.decode(
            token, SECRET_KEY, algorithms=[ALGORITHM],
            options={"verify_sub": False}
        )
        logger.debug(f"Token decoded successfully: type={payload.get('type')}")
    except JWTError as e:
        logger.warning(f"Token decode failed: {e}")
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Check if this is a SaaS token
    if payload.get("type") == "saas_access":
        # SaaS USER
        user_id = payload.get("sub")
        if not user_id:
            logger.warning("No user_id in SaaS token payload")
            raise HTTPException(
                status_code=401,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Fetch SaaS user from database
        saas_user = db.query(SaaSUser).filter(SaaSUser.id == user_id).first()
        if not saas_user:
            logger.warning(f"SaaS user not found: {user_id}")
            raise HTTPException(
                status_code=401,
                detail="User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not saas_user.is_active:
            logger.warning(f"Inactive SaaS user attempted access: {user_id}")
            raise HTTPException(status_code=400, detail="Inactive user")

        # Update last login
        saas_user.last_login = datetime.utcnow()
        db.commit()

        full_name = f"{saas_user.first_name or ''} {saas_user.last_name or ''}".strip() or None

        logger.debug(f"SaaS auth successful: {saas_user.email} (ID: {user_id})")
        return UnifiedUser(
            id=str(saas_user.id),
            email=saas_user.email,
            full_name=full_name,
            is_active=saas_user.is_active,
            user_type="saas",
            role="saas_user",
            company_name=saas_user.company_name,
            subscription_tier=saas_user.subscription_tier,
            subscription_status=saas_user.subscription_status,
            saas_user_id=str(saas_user.id)
        )

    else:
        # INTERNAL USER
        user_id = payload.get("sub")
        if user_id is None:
            logger.warning(f"No user_id in token payload: {payload}")
            raise HTTPException(
                status_code=401,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Fetch internal user from database
        user = db.query(User).filter(User.id == user_id).first()
        if user is None:
            logger.warning(f"Internal user not found: {user_id}")
            raise HTTPException(
                status_code=401,
                detail="User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not user.is_active:
            logger.warning(f"Inactive internal user attempted access: {user_id}")
            raise HTTPException(status_code=400, detail="Inactive user")

        # Update last login
        user.last_login = datetime.utcnow()
        db.commit()

        logger.debug(f"Internal auth successful: {user.email} (ID: {user_id})")
        return UnifiedUser(
            id=str(user.id),
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            user_type="internal",
            role=getattr(user, 'role', 'admin'),
            # allowed_campaign_ids/allowed_customer_ids removed - RLS handles access control
        )
