from datetime import datetime, timedelta
from typing import Optional
import uuid
import re
import hmac
import ipaddress
import socket
from urllib.parse import urlparse
from fastapi import HTTPException, Security, Depends, Query, Request
from fastapi.security import APIKeyHeader, HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
import bcrypt
from sqlalchemy.orm import Session
from loguru import logger

from app.core.config import settings
from app.db.session import get_db
from app.models.sqlalchemy_models import User, RevokedToken

# Password hashing - using bcrypt directly to avoid passlib version issues
# pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# API Key headers (for system-to-system auth)
api_key_header = APIKeyHeader(name="Authorization", auto_error=False)
x_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# JWT Bearer token (for user auth)
security = HTTPBearer()
security_optional = HTTPBearer(auto_error=False)  # For optional auth endpoints

# JWT Configuration
# SECURITY: Fail startup if SECRET_KEY is not properly configured
# This prevents running with a known default key that attackers could exploit
_DEFAULT_INSECURE_KEY = "your-secret-key"  # Prefix to detect default values
if not hasattr(settings, 'SECRET_KEY') or not settings.SECRET_KEY:
    raise RuntimeError(
        "CRITICAL: SECRET_KEY environment variable is not set. "
        "Generate a secure key with: openssl rand -hex 32"
    )
if settings.SECRET_KEY.startswith(_DEFAULT_INSECURE_KEY):
    raise RuntimeError(
        "CRITICAL: SECRET_KEY is using the default insecure value. "
        "Generate a secure key with: openssl rand -hex 32"
    )
SECRET_KEY = settings.SECRET_KEY
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 120  # 2 hours (internal app)


# Password utilities
def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against a bcrypt hash.

    Accepts hashes written by EITHER scheme used in the codebase:
      - internal: raw bcrypt of the (≤72-byte truncated) password
      - saas:     bcrypt of a SHA-256 pre-hash (app.core.saas_security)

    The two were previously non-interoperable in this direction — an account
    provisioned via the SaaS-scheme hasher (e.g. the team-invite registration
    path) but logging in through the internal endpoint could not be verified,
    locking the user out. Trying the SHA-256 pre-hash here first, with a
    fallback to raw bcrypt, mirrors the SaaS verifier and removes that gap.
    """
    import hashlib

    hash_bytes = hashed_password.encode('utf-8')

    # SaaS-scheme: bcrypt(sha256(password)). Try this first so accounts created
    # via the SaaS hasher verify here too.
    try:
        prehashed = hashlib.sha256(plain_password.encode('utf-8')).hexdigest().encode('utf-8')
        if bcrypt.checkpw(prehashed, hash_bytes):
            return True
    except Exception as e:
        logger.error(f"Password verification error (pre-hash): {e}")

    # Internal-scheme: raw bcrypt of the (truncated) password.
    try:
        # Bcrypt has a 72 byte limit
        password_bytes = plain_password.encode('utf-8')[:72]
        return bcrypt.checkpw(password_bytes, hash_bytes)
    except Exception as e:
        logger.error(f"Password verification error (legacy): {e}")
        return False


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt directly"""
    # Bcrypt has a 72 byte limit
    password_bytes = password.encode('utf-8')[:72]
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode('utf-8')


# JWT token utilities
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """
    Create a JWT access token with unique identifier (jti) for revocation support.

    The jti claim allows tokens to be individually revoked via the RevokedToken table.
    """
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    # Add jti (JWT ID) for token revocation support
    jti = str(uuid.uuid4())
    to_encode.update({
        "exp": expire,
        "iat": datetime.utcnow(),
        "jti": jti
    })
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


def _revoke_token_redis(jti: str, ttl_seconds: int) -> None:
    """Add a token JTI to the Redis blacklist with auto-expiry."""
    try:
        from app.services.cache_service import get_redis_client
        client = get_redis_client()
        if client and ttl_seconds > 0:
            client.setex(f"revoked_token:{jti}", ttl_seconds, "1")
    except Exception as e:
        logger.warning(f"Redis token revocation failed (non-blocking): {e}")


def _is_token_revoked_redis(jti: str) -> Optional[bool]:
    """Check Redis blacklist. Returns None if Redis is unavailable (fall back to DB)."""
    try:
        from app.services.cache_service import get_redis_client
        client = get_redis_client()
        if client:
            return client.exists(f"revoked_token:{jti}") > 0
    except Exception:
        pass
    return None  # Redis unavailable — caller should fall back to DB


def is_token_revoked(db: Session, jti: str) -> bool:
    """Check if a token has been revoked (Redis fast path, DB fallback)."""
    if not jti:
        return False  # Legacy tokens without jti are not revoked

    # Fast path: Redis O(1) lookup
    redis_result = _is_token_revoked_redis(jti)
    if redis_result is not None:
        return redis_result

    # Fallback: DB lookup
    return db.query(RevokedToken).filter(RevokedToken.jti == jti).first() is not None


def revoke_token(
    db: Session,
    jti: str,
    user_id: int,
    expires_at: datetime,
    reason: str = "logout"
) -> RevokedToken:
    """
    Revoke a token by adding it to the revoked_tokens table and Redis blacklist.

    Dual-write: Redis for fast O(1) lookups, DB for audit trail.
    """
    # Redis blacklist with TTL matching token expiry (auto-cleanup)
    ttl = max(0, int((expires_at - datetime.utcnow()).total_seconds()))
    _revoke_token_redis(jti, ttl)

    # DB for audit trail
    revoked = RevokedToken(
        jti=jti,
        user_id=user_id,
        expires_at=expires_at,
        reason=reason
    )
    db.add(revoked)
    db.commit()
    return revoked


def revoke_all_user_tokens(db: Session, user_id: int, reason: str = "admin_revoke") -> int:
    """
    Invalidate all tokens for a user by setting tokens_invalidated_at.

    The iat check in get_current_user() rejects any token issued before this timestamp.
    This is immediate and covers all tokens without needing to track them individually.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if user:
        user.tokens_invalidated_at = datetime.utcnow()
        db.commit()
        logger.info(f"All tokens invalidated for user {user_id}. Reason: {reason}")
        return 1
    logger.warning(f"Cannot invalidate tokens — user {user_id} not found")
    return 0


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
    request: Request,
    credentials: HTTPAuthorizationCredentials = Security(security),
    db: Session = Depends(get_db)
) -> User:
    """
    Get the current authenticated user from JWT token.
    Handles both internal tokens (integer sub) and SaaS tokens (type: saas_access).

    SaaS tokens may have either:
    - Integer sub (new tokens, after auth unification)
    - Integer sub (users.id)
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

    # Use cached JWT payload from AuthStateMiddleware if available
    cached_payload = getattr(request.state, "jwt_payload", None)
    if cached_payload is not None:
        payload = cached_payload
        logger.debug(f"Using cached JWT payload: type={payload.get('type', 'internal')}")
    else:
        try:
            payload = decode_access_token(token)
            logger.debug(f"Token decoded successfully: type={payload.get('type', 'internal')}")
        except HTTPException as e:
            logger.warning(f"Token decode failed: {e.detail}")
            raise

    sub = payload.get("sub")
    if sub is None:
        logger.warning(f"No sub in token payload: {payload}")
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Check if token has been revoked (supports logout/forced invalidation)
    jti = payload.get("jti")
    if jti and is_token_revoked(db, jti):
        logger.warning(f"Revoked token used, sub: {sub}, jti: {jti}")
        raise HTTPException(
            status_code=401,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Look up user based on token type
    user = None
    if payload.get("type") == "saas_access":
        # SaaS token — integer sub (users.id)
        try:
            int_id = int(sub)
            user = db.query(User).filter(User.id == int_id).first()
        except (ValueError, TypeError):
            pass
    else:
        # Internal token — integer sub
        user = db.query(User).filter(User.id == sub).first()

    if user is None:
        logger.warning(f"User not found for sub: {sub}")
        raise HTTPException(
            status_code=401,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        logger.warning(f"Inactive user attempted access: {user.id}")
        raise HTTPException(status_code=400, detail="Inactive user")

    # Check if token was issued before password change/invalidation
    # JWT iat is integer seconds (sub-second truncated), but tokens_invalidated_at
    # has fractional seconds — add 2s grace so tokens issued in the same second pass.
    iat = payload.get("iat")
    if iat and user.tokens_invalidated_at:
        token_issued_at = datetime.utcfromtimestamp(iat) if isinstance(iat, (int, float)) else iat
        if token_issued_at < user.tokens_invalidated_at - timedelta(seconds=2):
            logger.warning(f"Token issued before invalidation for user: {user.id}")
            raise HTTPException(
                status_code=401,
                detail="Token has been invalidated - please login again",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # Update last login
    user.last_login = datetime.utcnow()
    db.commit()

    # Sliding-window renewal. Only flagged AFTER all auth checks pass
    # (revocation, tokens_invalidated_at, is_active), so a compromised or
    # logged-out token cannot be swapped for a fresh one. Enforces an
    # absolute session cap via the auth_time claim. Applies to both SaaS
    # tokens and internal CRM tokens — internal tokens previously had no
    # refresh path, which caused the cascading "Could not validate
    # credentials" failures after the 2h TTL elapsed mid-session.
    _maybe_flag_renewal(request, payload, user)

    logger.debug(f"Authentication successful for user ID: {user.id} (type: {user.user_type})")
    return user


# Absolute session cap — sliding-window renewal cannot extend a session
# beyond this horizon from the original login. Applies to both SaaS and
# internal CRM tokens; the per-token lifetime differs (30m for SaaS, 2h
# for internal) but both share the same 24h hard ceiling.
_ABSOLUTE_SESSION_SECONDS = 24 * 60 * 60  # 24 hours

# Backwards-compatible alias — referenced by older code paths.
_SAAS_ABSOLUTE_SESSION_SECONDS = _ABSOLUTE_SESSION_SECONDS


def _maybe_flag_renewal(request: Request, payload: dict, user: User) -> None:
    """Flag the request for sliding-window renewal if the token is past 50%
    of its lifetime and still within the absolute session cap.

    Handles both SaaS tokens (``type=saas_access``) and internal CRM tokens
    (no ``type`` claim). The AuthStateMiddleware reads
    ``request.state.renew_saas_token`` after the response is built and
    attaches ``X-New-Access-Token`` accordingly. The flag name is kept for
    backwards compatibility with the middleware contract; the value is
    semantically "any renewable token type."
    """
    try:
        iat = payload.get("iat")
        exp = payload.get("exp")
        if not iat or not exp:
            return

        now_ts = datetime.utcnow().timestamp()
        total_lifetime = exp - iat
        elapsed = now_ts - iat
        if total_lifetime <= 0 or elapsed <= (total_lifetime * 0.5):
            return

        # Absolute session cap — auth_time is set at login and carried
        # through every renewal. Tokens minted before auth_time support was
        # added fall back to iat, so legacy tokens get a single 24h window
        # from first renewal.
        auth_time = payload.get("auth_time") or iat
        if (now_ts - auth_time) >= _ABSOLUTE_SESSION_SECONDS:
            logger.info(
                f"Session cap reached for user {user.id} "
                f"(type={payload.get('type', 'internal')}) — no renewal"
            )
            return

        token_type = payload.get("type")
        if token_type == "saas_access":
            from app.core.saas_security import create_saas_access_token
            new_token = create_saas_access_token(
                user_id=payload.get("sub"),
                email=payload.get("email", ""),
                extra_claims={"auth_time": int(auth_time)},
            )
        else:
            # Internal CRM token — mint a fresh one via create_access_token.
            #
            # Forward every non-runtime claim from the original payload so
            # downstream consumers see the same shape after renewal as they
            # did before. Strip the JWT-managed lifecycle claims (exp/iat/
            # jti) — create_access_token sets fresh ones — but keep `sub`,
            # `email`, and anything else the issuer originally embedded.
            # Without this, the renewed token loses `email` (set at login
            # in auth_api.py) and any future claim a caller adds, which
            # would silently break any code path that reads payload.email.
            _STRIPPED = {"exp", "iat", "jti"}
            forwarded = {k: v for k, v in payload.items() if k not in _STRIPPED}
            forwarded["sub"] = payload.get("sub")  # belt-and-suspenders
            forwarded["auth_time"] = int(auth_time)  # absolute session cap

            # Match the original token's lifetime so a mid-session renewal
            # doesn't silently downgrade a 7-day login token to the 2-hour
            # ACCESS_TOKEN_EXPIRE_MINUTES default. exp/iat are already
            # epoch-seconds in the payload; their delta is the original
            # `expires_delta` the issuer chose.
            try:
                original_lifetime = int(exp) - int(payload.get("iat") or now_ts)
                if original_lifetime > 0:
                    expires_delta = timedelta(seconds=original_lifetime)
                else:
                    expires_delta = None  # fall back to module default
            except (TypeError, ValueError):
                expires_delta = None

            new_token = create_access_token(forwarded, expires_delta=expires_delta)

        request.state.renew_saas_token = True
        request.state.renew_saas_new_token = new_token
        # Report the new token's full lifetime, not leftover seconds on
        # the old one. SaaS uses its own constant; internal uses whatever
        # delta we just applied to the mint above (falls back to the
        # 2-hour module default if we couldn't reconstruct it).
        if token_type == "saas_access":
            from app.core.saas_security import (
                ACCESS_TOKEN_EXPIRE_MINUTES as _SAAS_TTL_MIN,
            )
            request.state.renew_saas_expires_in = _SAAS_TTL_MIN * 60
        else:
            if expires_delta is not None:
                request.state.renew_saas_expires_in = int(
                    expires_delta.total_seconds()
                )
            else:
                request.state.renew_saas_expires_in = (
                    ACCESS_TOKEN_EXPIRE_MINUTES * 60
                )
    except Exception as e:
        # Never block requests because of a renewal failure.
        logger.debug(f"Token renewal skipped: {e}")


# Backwards-compatible alias for any external caller that imported the old
# name. New code should use _maybe_flag_renewal.
_maybe_flag_saas_renewal = _maybe_flag_renewal


async def get_current_active_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """Get current active user (additional check)"""
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user


async def get_current_user_optional(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_optional),
    db: Session = Depends(get_db)
) -> Optional[User]:
    """
    Get the current authenticated user if token provided, otherwise return None.
    Use this for endpoints that work with or without authentication.
    """
    if not credentials:
        return None

    try:
        # Use cached JWT payload from AuthStateMiddleware if available
        cached_payload = getattr(request.state, "jwt_payload", None)
        if cached_payload is not None:
            payload = cached_payload
        else:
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


async def block_reps(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> User:
    """403 if the current user lacks `synth_report.view` capability.

    Gates SynthReport, Pulse, and State-of-Business / Insights widgets.
    Resolves entirely through the org-membership capability axis; the
    Clarion-internal `User.role == 'rep_admin'` legacy path is preserved
    as a fallback for internal staff who don't have an org membership
    (covers the standalone Auto-Dialer rep_admin accounts).
    """
    if user_has_capability(current_user, "synth_report.view", db):
        return current_user

    # Clarion-internal fallback: rep_admin / admin staff without an org
    # membership still need access. SaaS tenants without the capability
    # bounce here.
    if (
        getattr(current_user, "user_type", "internal") == "internal"
        and getattr(current_user, "role", None) in ("admin", "rep_admin", "clearpath_employee")
    ):
        return current_user

    raise HTTPException(
        status_code=403,
        detail="Not available for rep accounts"
    )


async def require_rep_admin(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> User:
    """Require `dialer.admin` capability OR Clarion-internal staff role.

    Capability-first: SaaS-tenant managers/admins resolve via their
    org-membership role. The legacy `User.role == 'rep_admin'` path
    remains for Clarion-internal staff that pre-date the org-membership
    backfill. New routes should `Depends(require_capability("dialer.admin"))`
    directly rather than using this dep.
    """
    if user_has_capability(current_user, "dialer.admin", db):
        return current_user

    if (
        getattr(current_user, "user_type", "internal") == "internal"
        and getattr(current_user, "role", None) in ("admin", "rep_admin")
    ):
        return current_user

    raise HTTPException(
        status_code=403,
        detail="rep_admin role required"
    )


def user_has_capability(user: User, capability_key: str, db: Session) -> bool:
    """Resolve a capability for a user via their active org membership.

    Returns False if the user has no active membership or if the capability
    resolves to deny. Used by:
      - FastAPI deps that need to fold legacy `User.role` Clarion-internal
        fallbacks alongside the new org-membership capability axis.
      - Workers and non-request contexts that need a capability check
        without a request-scoped `TenantContext` (e.g. scheduled template
        runs, WebSocket auth helpers).

    Routes that have a tenant context should prefer
    `Depends(require_capability(...))` from `app.core.capability_gate` — it
    handles per-request caching and audit logging on deny.
    """
    # Local import — avoids a circular dependency with capability_gate, which
    # imports from app.core.tenant which transitively depends on this module.
    from app.core.capability_gate import effective_capability
    from app.models.sqlalchemy_models import OrganizationMember

    membership = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == "active",
        )
        .order_by(OrganizationMember.created_at.asc())
        .first()
    )
    if not membership:
        return False

    try:
        return effective_capability(
            user_id=user.id,
            org_id=membership.organization_id,
            role=membership.role,
            capability_key=capability_key,
            db=db,
        )
    except Exception as e:
        # Capability resolution failure should never *grant* access.
        logger.warning(f"Capability lookup failed for {capability_key}: {e}")
        return False


async def get_current_clearpath_admin(
    current_user: User = Depends(get_current_active_user)
) -> User:
    """
    Gate for ClearPath-internal admin-only tools (e.g., Meta form → CTM routing).

    Requires an internal (non-SaaS) user with admin role. SaaS tenants and
    non-admin ClearPath employees get 403.
    """
    user_type = getattr(current_user, 'user_type', 'internal') or 'internal'
    role = getattr(current_user, 'role', None)
    if user_type != 'internal' or role != 'admin':
        raise HTTPException(
            status_code=403,
            detail="ClearPath admin access required"
        )
    return current_user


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


def _get_client_ip(request: Request) -> str:
    """Extract client IP for audit logging (internal helper)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    if request.client:
        return request.client.host
    return "unknown"


async def get_api_key_audited(request: Request, api_key: str = Security(api_key_header)):
    """
    Validate API key + write audit entry for HIPAA compliance.

    Uses its own SessionLocal() since API-key routes don't always use get_db().
    Audit failure is non-blocking — never prevents the request.
    """
    validated = await get_api_key(api_key)
    try:
        from app.db.session import SessionLocal
        from app.models.sqlalchemy_models import AuditLog
        audit_db = SessionLocal()
        try:
            audit_db.add(AuditLog(
                organization_id="system",
                user_id=None,
                action="api_key_access",
                resource_type=request.url.path,
                ip_address=_get_client_ip(request),
                changes={"method": request.method},
            ))
            audit_db.commit()
        finally:
            audit_db.close()
    except Exception as e:
        logger.warning(f"API key audit failed (non-blocking): {e}")
    return validated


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
# Salesforce DNC Webhook Authentication
# =============================================================================

async def verify_salesforce_webhook(
    secret: Optional[str] = Query(None),  # Query param for SF Outbound Messages (can't send custom headers)
    webhook_secret: Optional[str] = Security(zapier_webhook_header),  # Reuse X-Webhook-Secret header
    x_api_key: Optional[str] = Security(x_api_key_header)
) -> str:
    """
    Verify Salesforce Outbound Message webhook request.

    Accepts any of:
    1. ?secret= query parameter (for Salesforce Outbound Messages which can't send custom headers)
    2. X-Webhook-Secret header with SALESFORCE_WEBHOOK_SECRET
    3. X-API-Key header with standard API_KEY (for testing)

    Uses a separate secret from Zapier/CTM for least-privilege isolation.
    """
    expected = getattr(settings, 'SALESFORCE_WEBHOOK_SECRET', None)

    # Try query param first (primary method for SF Outbound Messages)
    if secret and expected and secret == expected:
        return secret

    # Try webhook secret header
    if webhook_secret and expected and webhook_secret == expected:
        return webhook_secret

    # Fall back to API key for testing/admin access
    if x_api_key:
        if x_api_key == settings.API_KEY:
            return x_api_key

    raise HTTPException(
        status_code=403,
        detail="Invalid Salesforce webhook credentials. Provide ?secret= query param, X-Webhook-Secret, or X-API-Key header."
    )


# =============================================================================
# SSRF Protection
# =============================================================================

BLOCKED_IP_RANGES = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]


def validate_url_safe(url: str) -> str:
    """
    Validate a URL is safe from SSRF attacks.
    Rejects non-HTTP(S) schemes and URLs that resolve to private/internal IPs.
    Returns the validated URL or raises HTTPException(400).

    NOTE: TOCTOU / DNS rebinding gap — this resolves the hostname at validation time,
    but the actual HTTP client resolves it again. A DNS rebinding attack could return
    a public IP here and a private IP on the second resolution. For higher assurance,
    pin the resolved IP and pass it to the HTTP client. Tracked as a follow-up.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(
            status_code=400,
            detail=f"URL scheme '{parsed.scheme}' not allowed. Use http or https.",
        )

    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(status_code=400, detail="Invalid URL: no hostname found.")

    try:
        resolved = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        raise HTTPException(
            status_code=400, detail=f"Cannot resolve hostname: {hostname}"
        )

    for _family, _type, _proto, _canonname, sockaddr in resolved:
        ip = ipaddress.ip_address(sockaddr[0])
        for blocked in BLOCKED_IP_RANGES:
            if ip in blocked:
                raise HTTPException(
                    status_code=400,
                    detail="URL resolves to a blocked IP range. Internal/private addresses are not allowed.",
                )

    return url


def validate_path_segment(
    value: str, field_name: str, pattern: str = r"^[a-zA-Z0-9_\-]+$"
) -> str:
    """
    Validate a value that will be interpolated into a URL path segment.
    Prevents path traversal and injection via user-supplied IDs.
    """
    if not re.match(pattern, value):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {field_name}: contains disallowed characters.",
        )
    return value


# =============================================================================
# Twilio Webhook Signature Verification
# =============================================================================

async def verify_twilio_signature(request: Request) -> None:
    """
    FastAPI dependency to verify Twilio webhook X-Twilio-Signature.
    Skips validation when TWILIO_WEBHOOK_VALIDATION_ENABLED is false,
    or when TWILIO_AUTH_TOKEN is not configured.
    """
    if not settings.TWILIO_WEBHOOK_VALIDATION_ENABLED:
        return

    auth_token = settings.TWILIO_AUTH_TOKEN
    if not auth_token:
        logger.warning("TWILIO_WEBHOOK_VALIDATION_ENABLED is true but TWILIO_AUTH_TOKEN is not set — skipping validation")
        return

    signature = request.headers.get("X-Twilio-Signature", "")
    if not signature:
        raise HTTPException(status_code=403, detail="Missing Twilio signature")

    from twilio.request_validator import RequestValidator

    validator = RequestValidator(auth_token)

    # Reconstruct URL as Twilio sees it (public-facing, not internal ECS hostname)
    base_url = settings.TWILIO_WEBHOOK_BASE_URL.rstrip("/")
    path = request.url.path
    query = str(request.url.query)
    full_url = f"{base_url}{path}"
    if query:
        full_url = f"{full_url}?{query}"

    # Twilio signs POST bodies using form parameters
    form_data = await request.form()
    params = {k: v for k, v in form_data.items() if isinstance(v, str)}

    if not validator.validate(full_url, params, signature):
        logger.warning(f"Invalid Twilio signature for {path}")
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")


# =============================================================================
# CTM Webhook Authentication
# =============================================================================

# Legacy header-based auth (kept for backwards compat during migration)
ctm_webhook_header = APIKeyHeader(name="X-CTM-Webhook-Secret", auto_error=False)


async def verify_ctm_webhook(
    secret: Optional[str] = Query(None),
    webhook_secret: Optional[str] = Security(ctm_webhook_header),
    x_api_key: Optional[str] = Security(x_api_key_header),
) -> str:
    """
    Legacy CTM webhook verification (global secret).
    Kept for backwards compat — new per-org path uses verify_ctm_webhook_hmac.
    """
    if not settings.CTM_WEBHOOK_VALIDATION_ENABLED:
        return "validation-disabled"

    expected = settings.CTM_WEBHOOK_SECRET

    if not expected:
        return "dev-mode-no-secret"

    if secret and hmac.compare_digest(secret, expected):
        return secret
    if webhook_secret and hmac.compare_digest(webhook_secret, expected):
        return webhook_secret
    if x_api_key and hmac.compare_digest(x_api_key, settings.API_KEY):
        return x_api_key

    raise HTTPException(
        status_code=403,
        detail="Invalid CTM webhook credentials.",
    )


import hashlib
import base64
import time
import json


async def verify_ctm_webhook_hmac(
    request: Request,
    db: Session = Depends(get_db),
) -> str:
    """
    Per-org HMAC-SHA1 signature verification for CTM webhooks.

    CTM signs webhooks with:
        X-CTM-Signature = base64(hmac_sha1(signing_secret, x_ctm_time + raw_body))
        X-CTM-Time = unix timestamp string

    Resolves organization_id from the payload's account_id field via
    ctm_webhook_config lookup. Returns the org_id on success.

    Falls back to legacy global-secret auth if no HMAC headers are present
    (allows gradual per-org migration).
    """
    from app.models.sqlalchemy_models import CTMWebhookConfig
    from app.core.encryption import decrypt_token

    # ── Priority 1: ?secret= query param (checked FIRST, regardless of headers) ──
    secret_param = request.query_params.get("secret")
    org_id_param = request.query_params.get("org_id")

    if secret_param and org_id_param:
        # Check per-org signing secret
        per_org_config = db.query(CTMWebhookConfig).filter(
            CTMWebhookConfig.organization_id == org_id_param,
            CTMWebhookConfig.enabled == True,
        ).first()
        if per_org_config:
            decrypted = decrypt_token(per_org_config.signing_secret_encrypted)
            if hmac.compare_digest(secret_param, decrypted):
                per_org_config.last_webhook_at = datetime.utcnow()
                per_org_config.last_webhook_status = "ok"
                per_org_config.last_error_message = None
                per_org_config.webhooks_received_today += 1
                db.commit()
                return org_id_param

        # Check global CTM_WEBHOOK_SECRET
        expected = settings.CTM_WEBHOOK_SECRET
        if expected and hmac.compare_digest(secret_param, expected):
            return org_id_param

    # ── Priority 2: HMAC-SHA1 signature verification ─────────────────────
    signature = request.headers.get("X-CTM-Signature")
    ctm_time = request.headers.get("X-CTM-Time")

    if not signature or not ctm_time:
        # No HMAC headers and no valid ?secret= — try remaining fallbacks
        webhook_header = request.headers.get("X-CTM-Webhook-Secret")
        api_key_header_val = request.headers.get("X-API-Key")

        if not settings.CTM_WEBHOOK_VALIDATION_ENABLED:
            return org_id_param or "validation-disabled"

        expected = settings.CTM_WEBHOOK_SECRET
        if expected and webhook_header and hmac.compare_digest(webhook_header, expected):
            return org_id_param or "legacy-auth"

        if api_key_header_val and hmac.compare_digest(api_key_header_val, settings.API_KEY):
            return org_id_param or "legacy-auth"

        if not expected:
            return org_id_param or "dev-mode-no-secret"

        raise HTTPException(status_code=403, detail="Invalid CTM webhook credentials.")

    # ── Replay protection: reject timestamps > 5 min old ────────────────
    try:
        ts = int(ctm_time)
        if abs(time.time() - ts) > 300:
            logger.warning(f"[CTM-HMAC] Rejected stale timestamp: {ctm_time}")
            raise HTTPException(status_code=403, detail="CTM webhook timestamp too old (replay protection).")
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid X-CTM-Time header.")

    # ── Read raw body (needed for HMAC computation) ─────────────────────
    raw_body = await request.body()

    # ── Parse payload to extract account_id ─────────────────────────────
    try:
        content_type = request.headers.get("content-type", "")
        if "json" in content_type:
            payload = json.loads(raw_body)
        else:
            # Form-encoded: parse manually for account_id
            from urllib.parse import parse_qs
            parsed = parse_qs(raw_body.decode("utf-8", errors="replace"))
            payload = {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}
        account_id = str(payload.get("account_id", ""))
    except Exception:
        raise HTTPException(status_code=400, detail="Cannot parse CTM webhook payload.")

    if not account_id:
        raise HTTPException(status_code=400, detail="CTM payload missing account_id.")

    # ── Look up per-org config by ctm_account_id ────────────────────────
    config = db.query(CTMWebhookConfig).filter(
        CTMWebhookConfig.ctm_account_id == account_id,
        CTMWebhookConfig.enabled == True,
    ).first()

    if not config:
        logger.warning(f"[CTM-HMAC] No config for account_id={account_id}")
        raise HTTPException(status_code=403, detail="CTM account not configured.")

    # ── Verify HMAC-SHA1 signature ──────────────────────────────────────
    signing_secret = decrypt_token(config.signing_secret_encrypted)
    expected_sig = base64.b64encode(
        hmac.new(
            signing_secret.encode("utf-8"),
            (ctm_time + raw_body.decode("utf-8", errors="replace")).encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("utf-8")

    if not hmac.compare_digest(signature, expected_sig):
        # Record failure for UI health indicator
        config.last_webhook_at = datetime.utcnow()
        config.last_webhook_status = "signature_failed"
        config.last_error_message = "HMAC signature mismatch"
        db.commit()
        logger.warning(f"[CTM-HMAC] Signature mismatch for account_id={account_id}")
        raise HTTPException(status_code=403, detail="Invalid CTM webhook signature.")

    # ── Success — update health metadata ────────────────────────────────
    config.last_webhook_at = datetime.utcnow()
    config.last_webhook_status = "ok"
    config.last_error_message = None
    config.webhooks_received_today += 1
    db.commit()

    return config.organization_id


