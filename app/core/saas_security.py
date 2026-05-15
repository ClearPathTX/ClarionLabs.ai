"""
SaaS Platform Security Module

Handles authentication for SaaS platform users:
- 30-minute JWT access tokens (per spec)
- 30-day refresh tokens stored in database
- Password hashing using bcrypt (shared with main app)
- Dependency injection for protected routes
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

import bcrypt
from fastapi import HTTPException, Security, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.saas_models import SaaSRefreshToken

# JWT Bearer token authentication
saas_security = HTTPBearer()
saas_security_optional = HTTPBearer(auto_error=False)

# JWT Configuration (SaaS-specific)
SECRET_KEY = settings.SECRET_KEY
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30            # 30 minutes (sliding window extends active sessions)
REFRESH_TOKEN_EXPIRE_DAYS = 30    # 30 days


# =============================================================================
# Password Utilities (same as main app)
# =============================================================================

def _prehash_password(password: str) -> bytes:
    """SHA-256 pre-hash before bcrypt to preserve full password uniqueness.

    bcrypt silently truncates at 72 bytes. Pre-hashing with SHA-256 produces
    a fixed 64-char hex digest (always under 72 bytes), so passwords differing
    only after byte 72 still produce different bcrypt hashes.

    This is the same approach used by Dropbox and Django.
    """
    return hashlib.sha256(password.encode('utf-8')).hexdigest().encode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against a hash using bcrypt with SHA-256 pre-hash.

    Falls back to legacy raw bcrypt verification for passwords hashed before
    the pre-hash migration. Use ``password_needs_rehash()`` after a successful
    verify to check if the stored hash should be upgraded.
    """
    hash_bytes = hashed_password.encode('utf-8')
    try:
        # Try new pre-hashed method first
        if bcrypt.checkpw(_prehash_password(plain_password), hash_bytes):
            return True
    except Exception as e:
        logger.error(f"SaaS password verification error (pre-hash): {e}")

    try:
        # Fall back to legacy raw bcrypt for pre-migration hashes
        if bcrypt.checkpw(plain_password.encode('utf-8'), hash_bytes):
            return True
    except Exception as e:
        logger.error(f"SaaS password verification error (legacy): {e}")

    return False


def password_needs_rehash(plain_password: str, hashed_password: str) -> bool:
    """Check if a verified password was matched via legacy raw bcrypt.

    Call this after ``verify_password()`` returns True. Returns True when the
    stored hash is a legacy (non-pre-hashed) hash that should be upgraded.
    """
    try:
        return not bcrypt.checkpw(
            _prehash_password(plain_password),
            hashed_password.encode('utf-8'),
        )
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt with SHA-256 pre-hash"""
    password_bytes = _prehash_password(password)
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode('utf-8')


# =============================================================================
# JWT Access Token Utilities
# =============================================================================

def create_saas_access_token(
    user_id,
    email: str,
    expires_delta: Optional[timedelta] = None,
    extra_claims: Optional[dict] = None,
) -> str:
    """
    Create a JWT access token for SaaS user.
    Default expiry: 30 minutes.

    user_id: Integer ID from the unified users table.
    extra_claims: Optional dict merged into the JWT payload (e.g. {"is_demo": True}).
    """
    if expires_delta is None:
        expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    now = datetime.utcnow()
    expire = now + expires_delta

    to_encode = {
        "sub": user_id,
        "email": email,
        "type": "saas_access",
        "exp": expire,
        "iat": now,
        # auth_time anchors the absolute session cap. Renewals pass the
        # original value via extra_claims; fresh logins default to iat.
        "auth_time": int(now.timestamp()),
    }

    if extra_claims:
        to_encode.update(extra_claims)

    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_saas_access_token(token: str) -> dict:
    """Decode and validate a SaaS JWT access token"""
    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"verify_sub": False}
        )

        # Verify this is a SaaS token
        if payload.get("type") != "saas_access":
            raise HTTPException(
                status_code=401,
                detail="Invalid token type",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return payload
    except JWTError as e:
        logger.warning(f"SaaS token decode failed: {e}")
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


# =============================================================================
# Refresh Token Utilities
# =============================================================================

def generate_refresh_token() -> str:
    """Generate a secure random refresh token"""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """Hash a refresh token using SHA256 for storage"""
    return hashlib.sha256(token.encode()).hexdigest()


def create_saas_refresh_token(
    db: Session,
    user_id: int,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None
) -> str:
    """
    Create and store a refresh token for SaaS user.
    user_id is the Integer PK from the unified users table.
    Returns the raw token (to send to client).
    """
    raw_token = generate_refresh_token()
    token_hash = hash_refresh_token(raw_token)
    expires_at = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    refresh_token = SaaSRefreshToken(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
        user_agent=user_agent,
        ip_address=ip_address
    )

    db.add(refresh_token)
    db.commit()

    logger.info(f"Created refresh token for SaaS user: {user_id}")
    return raw_token


def validate_refresh_token(db: Session, raw_token: str) -> Optional[SaaSRefreshToken]:
    """
    Validate a refresh token.
    Returns the token record if valid, None otherwise.
    """
    token_hash = hash_refresh_token(raw_token)

    refresh_token = db.query(SaaSRefreshToken).filter(
        SaaSRefreshToken.token_hash == token_hash,
        SaaSRefreshToken.revoked == False,
        SaaSRefreshToken.expires_at > datetime.utcnow()
    ).first()

    return refresh_token


def revoke_refresh_token(db: Session, raw_token: str) -> bool:
    """Revoke a refresh token"""
    token_hash = hash_refresh_token(raw_token)

    result = db.query(SaaSRefreshToken).filter(
        SaaSRefreshToken.token_hash == token_hash
    ).update({
        "revoked": True,
        "revoked_at": datetime.utcnow()
    })

    db.commit()
    return result > 0


def revoke_all_user_tokens(db: Session, user_id: int) -> int:
    """Revoke all refresh tokens for a user (logout from all devices)"""
    result = db.query(SaaSRefreshToken).filter(
        SaaSRefreshToken.user_id == user_id,
        SaaSRefreshToken.revoked == False
    ).update({
        "revoked": True,
        "revoked_at": datetime.utcnow()
    })

    db.commit()
    logger.info(f"Revoked {result} refresh tokens for SaaS user: {user_id}")
    return result


# =============================================================================
# Authentication Dependencies
# =============================================================================

async def get_current_saas_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Security(saas_security),
    db: Session = Depends(get_db)
) -> "User":
    """
    Get the current authenticated user from JWT token for endpoints originally
    scoped to SaaS users.

    Originally this gated by user_type='saas' to keep internal users out of
    SaaS-only surfaces. After the Settings consolidation (migration 165 +
    auth/register backfill), internal users are first-class members of the
    ClearPath sentinel org with industry='platform_provider', so they can
    safely use these endpoints — get_tenant_context still resolves their org
    and require_access still applies (the platform_provider org bypasses
    tier checks, which is correct for Clarion staff).

    The dependency is kept rather than collapsing into get_current_user
    because many endpoints inject `get_current_saas_user` as a typed marker
    of "this endpoint operates inside a SaaS-style tenant context."

    Returns a User object from the unified users table.
    """
    from app.core.security import get_current_user as _get_unified_user

    return await _get_unified_user(request=request, credentials=credentials, db=db)


async def get_current_saas_user_optional(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(saas_security_optional),
    db: Session = Depends(get_db)
) -> Optional["User"]:
    """
    Get current SaaS user if token provided, otherwise return None.
    Returns a User object from the unified users table.
    """
    if not credentials:
        return None

    try:
        from app.core.security import get_current_user as _get_unified_user
        user = await _get_unified_user(request=request, credentials=credentials, db=db)
        if getattr(user, 'user_type', 'internal') != 'saas':
            return None
        return user
    except Exception:
        return None
