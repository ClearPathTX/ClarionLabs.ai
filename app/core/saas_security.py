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
from fastapi import HTTPException, Security, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_app_db
from app.models.saas_models import SaaSUser, SaaSRefreshToken

# JWT Bearer token authentication
saas_security = HTTPBearer()
saas_security_optional = HTTPBearer(auto_error=False)

# JWT Configuration (SaaS-specific)
SECRET_KEY = settings.SECRET_KEY
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30  # 30 minutes per spec
REFRESH_TOKEN_EXPIRE_DAYS = 30    # 30 days


# =============================================================================
# Password Utilities (same as main app)
# =============================================================================

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against a hash using bcrypt"""
    try:
        password_bytes = plain_password.encode('utf-8')[:72]  # bcrypt 72 byte limit
        hash_bytes = hashed_password.encode('utf-8')
        return bcrypt.checkpw(password_bytes, hash_bytes)
    except Exception as e:
        logger.error(f"SaaS password verification error: {e}")
        return False


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt"""
    password_bytes = password.encode('utf-8')[:72]
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode('utf-8')


# =============================================================================
# JWT Access Token Utilities
# =============================================================================

def create_saas_access_token(
    user_id: str,
    email: str,
    expires_delta: Optional[timedelta] = None
) -> str:
    """
    Create a JWT access token for SaaS user.
    Default expiry: 30 minutes
    """
    if expires_delta is None:
        expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    expire = datetime.utcnow() + expires_delta

    to_encode = {
        "sub": user_id,
        "email": email,
        "type": "saas_access",
        "exp": expire,
        "iat": datetime.utcnow()
    }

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
    user_id: str,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None
) -> str:
    """
    Create and store a refresh token for SaaS user.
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


def revoke_all_user_tokens(db: Session, user_id: str) -> int:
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
    credentials: HTTPAuthorizationCredentials = Security(saas_security),
    db: Session = Depends(get_app_db)
) -> SaaSUser:
    """
    Get the current authenticated SaaS user from JWT token.
    Use as dependency in protected SaaS routes.
    """
    if not credentials:
        logger.warning("SaaS auth failed: No credentials provided")
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    logger.debug(f"SaaS auth attempt with token: {token[:20]}...")

    payload = decode_saas_access_token(token)

    user_id = payload.get("sub")
    if not user_id:
        logger.warning(f"No user_id in SaaS token payload")
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Fetch user from database
    user = db.query(SaaSUser).filter(SaaSUser.id == user_id).first()
    if not user:
        logger.warning(f"SaaS user not found: {user_id}")
        raise HTTPException(
            status_code=401,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        logger.warning(f"Inactive SaaS user attempted access: {user_id}")
        raise HTTPException(status_code=400, detail="Inactive user")

    # Update last login
    user.last_login = datetime.utcnow()
    db.commit()

    logger.debug(f"SaaS auth successful: {user.email}")
    return user


async def get_current_saas_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(saas_security_optional),
    db: Session = Depends(get_app_db)
) -> Optional[SaaSUser]:
    """
    Get current SaaS user if token provided, otherwise return None.
    Use for endpoints that work with or without authentication.
    """
    if not credentials:
        return None

    try:
        payload = decode_saas_access_token(credentials.credentials)
        user_id = payload.get("sub")
        if not user_id:
            return None

        user = db.query(SaaSUser).filter(SaaSUser.id == user_id).first()
        if not user or not user.is_active:
            return None

        return user
    except Exception:
        return None
