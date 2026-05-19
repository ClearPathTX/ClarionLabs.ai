"""
Authentication API routes for user registration, login, and token management
"""
from datetime import datetime, timedelta
from typing import Optional, List, Literal
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Request, Query
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session
from loguru import logger

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    User,
    FacilityService,
    Organization,
    OrganizationMember,
    Facility,
    UserFacilityAssignment,
)
from app.core.facility_roles import FacilityAccessRole


from app.core.saas_security import (
    verify_password as verify_saas_password,
    create_saas_access_token,
    ACCESS_TOKEN_EXPIRE_MINUTES as SAAS_TOKEN_EXPIRE_MINUTES
)
from app.core.security import (
    get_password_hash,
    verify_password,
    create_access_token,
    get_current_user,
    get_current_active_user,
    create_password_reset_token,
    decode_password_reset_token,
    decode_access_token,
    revoke_token
)
from app.services.email_service import email_service
from app.services.security_service import SecurityService, clear_failed_logins, is_ip_blocked
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, get_client_ip, ACTION_LOGIN_SUCCESS, ACTION_LOGIN_FAILURE, ACTION_UPDATE

router = APIRouter(prefix="/auth", tags=["Authentication"])


# Pydantic models for request/response
class UserRegister(BaseModel):
    email: EmailStr = Field(..., max_length=254)
    password: str = Field(..., min_length=8, max_length=100)
    full_name: Optional[str] = None


class UserLogin(BaseModel):
    email: EmailStr = Field(..., max_length=254)
    password: str
    captcha_token: Optional[str] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict
    user_type: str = "internal"  # "internal" or "saas"


class MembershipInfo(BaseModel):
    """Org-membership snapshot returned alongside the user profile.

    Drives the frontend `useCapability` hook + UI gates. Mirrors the
    `OrganizationMember` row that ties the user to their primary active
    organization (one per user in practice today).
    """
    organization_id: str
    role: str
    status: str


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: Optional[str]
    is_active: bool
    role: str = "admin"
    allowed_campaign_ids: Optional[list] = None
    allowed_customer_ids: Optional[list] = None
    created_at: datetime
    last_login: Optional[datetime]
    is_email_verified: bool = True
    timezone: str = "America/New_York"
    # Server-persisted UI theme preference. NULL means the user has not
    # picked one and the client should fall back to its own default.
    theme: Optional[Literal["light", "dark"]] = None
    deletion_status: Optional[str] = None
    deletion_scheduled_for: Optional[datetime] = None
    # Active org-membership for this user. NULL for Clarion-internal users
    # not yet backfilled into an org or for users with no active membership.
    # Frontend reads `membership.role` for capability gating.
    membership: Optional[MembershipInfo] = None

    class Config:
        from_attributes = True


# Allowed IANA timezone identifiers for PATCH /auth/me. Kept in sync with the
# frontend list in Front_End_UI/clearpath-ui/src/constants/timezones.ts.
ALLOWED_TIMEZONES = {
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Anchorage",
    "Pacific/Honolulu",
    "UTC",
}


class UserProfileUpdate(BaseModel):
    model_config = {"extra": "forbid"}

    full_name: Optional[str] = None
    timezone: Optional[str] = None
    # Theme preference. ``None`` (or omitted) leaves it unchanged when not
    # explicitly sent; sending ``null`` explicitly clears the server-side
    # preference (the client then falls back to localStorage / its default).
    # ``model_fields_set`` is checked in the handler to distinguish "omitted"
    # from "explicitly null".
    theme: Optional[Literal["light", "dark"]] = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in ALLOWED_TIMEZONES:
            raise ValueError(f"Unsupported timezone. Must be one of: {sorted(ALLOWED_TIMEZONES)}")
        return v


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=100)


# Password Reset Models
class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., max_length=254)


class ForgotPasswordResponse(BaseModel):
    message: str


class ValidateResetTokenRequest(BaseModel):
    token: str


class ValidateResetTokenResponse(BaseModel):
    valid: bool
    email: Optional[str] = None


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., max_length=2048)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator('new_password')
    @classmethod
    def validate_password(cls, v: str) -> str:
        from app.core.password_validation import validate_password_complexity
        return validate_password_complexity(v)


class DeleteAccountRequest(BaseModel):
    password: str
    reason: Optional[str] = None


class AdminDeletionOverride(BaseModel):
    action: str  # "cancel" or "extend"
    extend_days: Optional[int] = None
    reason: str


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
async def register(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    """
    Register a new user account.

    - **email**: Valid email address (must be unique)
    - **password**: Minimum 8 characters
    - **full_name**: Optional display name
    """
    try:
        # Check if user already exists
        existing_user = db.query(User).filter(
            func.lower(User.email) == user_data.email.strip().lower()
        ).first()
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered"
            )

        # Create new user
        hashed_password = get_password_hash(user_data.password)
        new_user = User(
            email=user_data.email.strip().lower(),
            hashed_password=hashed_password,
            full_name=user_data.full_name,
            is_active=True,
            is_superuser=False,
        )

        db.add(new_user)
        db.commit()
        db.refresh(new_user)

        # Auto-enroll in the ClearPath sentinel org. Without this, the new user
        # has no OrganizationMember row and any /saas/* endpoint (which all
        # depend on get_tenant_context resolving an org) returns 403. Mirrors
        # the backfill done in migrations 036 + 165.
        CLEARPATH_ORG_ID = '00000000-0000-4000-a000-000000000001'
        member_role = 'admin' if getattr(new_user, 'role', None) in ('admin', 'owner', 'clearpath_employee') else 'member'
        db.add(OrganizationMember(
            organization_id=CLEARPATH_ORG_ID,
            user_id=new_user.id,
            role=member_role,
            status='active',
        ))
        db.commit()

        from app.core.pii_masking import mask_email
        logger.info(f"New user registered: {mask_email(new_user.email)} (ID: {new_user.id})")

        # Create access token
        access_token_expires = timedelta(days=7)
        access_token = create_access_token(
            data={"sub": new_user.id, "email": new_user.email},
            expires_delta=access_token_expires
        )

        return Token(
            access_token=access_token,
            token_type="bearer",
            expires_in=int(access_token_expires.total_seconds()),
            user={
                "id": new_user.id,
                "email": new_user.email,
                "full_name": new_user.full_name,
                "is_active": new_user.is_active,
                "role": getattr(new_user, 'role', 'admin'),
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error registering user: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to register user"
        )


async def _verify_captcha(token: str) -> bool:
    """Verify a reCAPTCHA/hCaptcha token with the provider."""
    import httpx
    from app.core.config import settings

    secret = getattr(settings, "RECAPTCHA_SECRET_KEY", None)
    if not secret:
        # CAPTCHA not configured — skip validation (dev/staging)
        logger.debug("RECAPTCHA_SECRET_KEY not set, skipping CAPTCHA validation")
        return True

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(
                "https://www.google.com/recaptcha/api/siteverify",
                data={"secret": secret, "response": token},
            )
            result = resp.json()
            return result.get("success", False)
    except Exception as e:
        logger.warning(f"CAPTCHA verification failed: {e}")
        # Allow login if CAPTCHA provider is down — don't lock users out
        return True


def _handle_failed_login(
    db: Session,
    ip_address: str,
    email: str,
    user_agent: str,
    user_id: Optional[int] = None,
    user_name: Optional[str] = None,
    organization_id: Optional[str] = None,
) -> dict:
    """
    Record a failed login attempt for both IP and user, send lockout email
    if account gets locked, and return error detail dict.
    """
    # IP-level tracking (existing)
    SecurityService.log_failed_login_event(
        db, ip_address, email, user_agent, user_id, organization_id
    )

    # HIPAA audit: log failed login
    log_audit(db, organization_id or '00000000-0000-4000-a000-000000000001', user_id, ACTION_LOGIN_FAILURE, "auth",
              ip_address=ip_address, changes={"email": "***"})

    detail: dict = {"message": "Incorrect email or password"}

    # Per-user tracking
    if user_id:
        count, is_locked, captcha_required = SecurityService.record_failed_login_for_user(
            user_id, email
        )
        detail["captcha_required"] = captcha_required
        detail["failed_attempts"] = count

        if is_locked:
            # Log ACCOUNT_LOCKED security event
            locked, lock_info = SecurityService.is_account_locked(user_id)
            lockout_number = lock_info.get("lockout_number", 1) if lock_info else 1
            duration = lock_info.get("duration_seconds", 60) if lock_info else 60

            from app.core.pii_masking import mask_email
            SecurityService.log_security_event(
                db=db,
                event_type="account_locked",
                severity="high",
                ip_address=ip_address,
                user_agent=user_agent,
                endpoint="/auth/login",
                description=f"Account locked (#{lockout_number}) for user_id={user_id} after {count} failed attempts",
                metadata={
                    "user_id": user_id,
                    "lockout_number": lockout_number,
                    "duration_seconds": duration,
                    "attempt_count": count,
                },
                user_id=user_id,
                organization_id=organization_id,
            )

            # Send lockout notification email (fire-and-forget)
            try:
                email_service.send_account_lockout_email(
                    to_email=email,
                    user_name=user_name,
                    ip_address=ip_address,
                    lockout_duration_minutes=max(duration // 60, 1),
                    lockout_number=lockout_number,
                )
            except Exception as e:
                logger.warning(f"Failed to send lockout email to user_id={user_id}: {e}")

    return detail


@router.post("/login", response_model=Token)
async def login(
    request: Request,
    credentials: UserLogin,
    db: Session = Depends(get_db)
):
    """
    Authenticate user and return JWT token.

    - **email**: User's email address
    - **password**: User's password
    - **captcha_token**: Required after 3 consecutive failed attempts
    """
    # Get client IP for security logging
    ip_address = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if not ip_address:
        ip_address = request.headers.get("x-real-ip", "")
    if not ip_address and request.client:
        ip_address = request.client.host
    user_agent = request.headers.get("user-agent", "")

    try:
        from app.core.pii_masking import mask_email
        logger.info(f"Login attempt for email: {mask_email(credentials.email)}")

        # Look up user by email (handles both internal and SaaS users)
        user = db.query(User).filter(
            func.lower(User.email) == credentials.email.strip().lower()
        ).first()

        if user:
            user_type = getattr(user, 'user_type', 'internal')
            logger.info(f"User found: ID={user.id}, type={user_type}")
            user_name = user.full_name or user.email

            # Check if user's organization enforces SSO-only login
            _member = db.query(OrganizationMember).filter(
                OrganizationMember.user_id == user.id,
                OrganizationMember.status == 'active',
            ).first()
            if _member:
                _org = db.query(Organization).filter(Organization.id == _member.organization_id).first()
                _sso_cfg = _org.sso_config if _org else None
                if _sso_cfg and _sso_cfg.get('enabled') and _sso_cfg.get('enforce_sso'):
                    if not getattr(user, 'is_superuser', False):
                        logger.warning(f"Login blocked — SSO enforced for user {user.id}")
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="This organization requires SSO login. Please use the 'Sign in with SSO' button.",
                        )
                    # Superuser bypassed enforce_sso — record an audit trail entry
                    # so a compromised superuser cannot quietly sidestep org policy.
                    logger.warning(
                        f"SSO enforce bypass: superuser {user.id} logged in via password "
                        f"to org {_org.slug} (SSO required)"
                    )
                    try:
                        log_audit(
                            db=db,
                            org_id=str(_org.id),
                            user_id=user.id,
                            action="sso_enforce_bypass",
                            resource_type="user",
                            resource_id=str(user.id),
                            ip_address=ip_address,
                            changes={"reason": "superuser_password_login", "org_slug": _org.slug},
                        )
                        db.commit()
                    except Exception as audit_err:
                        logger.warning(f"Failed to write sso_enforce_bypass audit: {audit_err}")

            # Check if account is locked (progressive lockout)
            is_locked, lock_info = SecurityService.is_account_locked(user.id)
            if is_locked:
                seconds_remaining = lock_info.get("seconds_remaining", 60) if isinstance(lock_info, dict) else (lock_info or 60)
                minutes = max(1, seconds_remaining // 60)
                logger.warning(f"Login attempt for locked account: user_id={user.id} ({seconds_remaining}s remaining)")
                raise HTTPException(
                    status_code=status.HTTP_423_LOCKED,
                    detail=f"Account temporarily locked. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
                    headers={"Retry-After": str(seconds_remaining)},
                )

            # Verify password (SaaS users use SHA-256 pre-hash + bcrypt; internal use raw bcrypt)
            if user_type == 'saas':
                password_valid = verify_saas_password(credentials.password, user.hashed_password)
            else:
                password_valid = verify_password(credentials.password, user.hashed_password)

            if not password_valid:
                logger.warning(f"Password verification failed for user_id={user.id}")
                detail = _handle_failed_login(
                    db, ip_address, credentials.email, user_agent,
                    user_id=user.id, user_name=user_name,
                    organization_id=getattr(user, 'organization_id', None),
                )

                # Check if this failure triggered a lockout
                is_locked, lock_info = SecurityService.is_account_locked(user.id)
                if is_locked:
                    seconds_remaining = lock_info.get("seconds_remaining", 60) if isinstance(lock_info, dict) else (lock_info or 60)
                    # Send lockout notification email
                    try:
                        email_service.send_account_lockout_email(
                            to_email=user.email,
                            user_name=user.full_name or user.email,
                            lockout_minutes=max(1, seconds_remaining // 60),
                            ip_address=ip_address,
                        )
                    except Exception as email_err:
                        logger.warning(f"Failed to send lockout email: {email_err}")

                    minutes = max(1, seconds_remaining // 60)
                    raise HTTPException(
                        status_code=status.HTTP_423_LOCKED,
                        detail=f"Account temporarily locked after too many failed attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
                        headers={"Retry-After": str(seconds_remaining)},
                    )

                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=detail,
                    headers={"WWW-Authenticate": "Bearer"},
                )

            # Check if user is active
            if not user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Inactive user account"
                )

            # Clear failed login attempts on successful login (IP + account)
            clear_failed_logins(ip_address, user.id)

            # Update last login
            user.last_login = datetime.utcnow()

            # HIPAA audit: log successful login
            log_audit(db, getattr(user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
                      user.id, ACTION_LOGIN_SUCCESS, "auth",
                      ip_address=ip_address,
                      changes={"user_type": user_type, "method": "password"})

            db.commit()

            if user_type == 'saas':
                # SaaS user — 30-minute token with type: saas_access
                logger.info(f"SaaS user logged in: ID={user.id}")
                access_token = create_saas_access_token(
                    user_id=user.id,
                    email=user.email
                )
                full_name = ' '.join(filter(None, [
                    getattr(user, 'first_name', None),
                    getattr(user, 'last_name', None)
                ])) or user.full_name or ''

                return Token(
                    access_token=access_token,
                    token_type="bearer",
                    expires_in=SAAS_TOKEN_EXPIRE_MINUTES * 60,
                    user={
                        "id": user.id,
                        "email": user.email,
                        "full_name": full_name,
                        "is_active": user.is_active,
                        "role": "saas_user",
                        "company_name": getattr(user, 'company_name', None),
                    },
                    user_type="saas"
                )
            else:
                # Internal user — 7-day token
                logger.info(f"Internal user logged in: ID={user.id}")
                access_token_expires = timedelta(days=7)
                access_token = create_access_token(
                    data={"sub": user.id, "email": user.email},
                    expires_delta=access_token_expires
                )

                return Token(
                    access_token=access_token,
                    token_type="bearer",
                    expires_in=int(access_token_expires.total_seconds()),
                    user={
                        "id": user.id,
                        "email": user.email,
                        "full_name": user.full_name,
                        "is_active": user.is_active,
                        "role": getattr(user, 'role', 'admin'),
                    },
                    user_type="internal"
                )

        # User not found
        logger.warning(f"User not found for login attempt")
        SecurityService.log_failed_login_event(
            db, ip_address, credentials.email, user_agent
        )
        # HIPAA audit: log failed login (user not found)
        log_audit(db, '00000000-0000-4000-a000-000000000001', None, ACTION_LOGIN_FAILURE, "auth",
                  ip_address=ip_address, changes={"email": "***"})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error during login: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Login failed"
        )


def _build_user_response(user: User, db: Session) -> UserResponse:
    """Serialize a user with their active org membership attached.

    Used by both GET and PATCH `/me` so the response shape is consistent.
    Picks the user's first active OrganizationMember row (one per user in
    practice today); falls back to None for Clarion-internal users that
    haven't been backfilled into an org.
    """
    resp = UserResponse.from_orm(user)
    membership = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == "active",
        )
        .order_by(OrganizationMember.created_at.asc())
        .first()
    )
    if membership:
        resp.membership = MembershipInfo(
            organization_id=membership.organization_id,
            role=membership.role,
            status=membership.status,
        )
    return resp


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Get current authenticated user's information.
    Requires valid JWT token in Authorization header.
    """
    return _build_user_response(current_user, db)


@router.patch("/me", response_model=UserResponse)
async def update_current_user(
    request: Request,
    body: UserProfileUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Update current user's profile information.

    Accepts partial updates to ``full_name`` and ``timezone``. Timezone values
    are validated against ``ALLOWED_TIMEZONES``; unknown values raise 422.
    """
    try:
        changes: dict = {}
        if body.full_name is not None:
            current_user.full_name = body.full_name
            changes["full_name"] = body.full_name
        if body.timezone is not None and body.timezone != current_user.timezone:
            current_user.timezone = body.timezone
            changes["timezone"] = body.timezone
        # Theme: only touch if the field was explicitly included in the request
        # body so a missing key never clobbers the stored preference. Sending
        # ``"theme": null`` clears the server-side value back to "no preference".
        if "theme" in body.model_fields_set and body.theme != current_user.theme:
            current_user.theme = body.theme
            changes["theme"] = body.theme

        if changes:
            current_user.updated_at = datetime.utcnow()
            log_audit(db, getattr(current_user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
                      current_user.id, ACTION_UPDATE, "user_profile",
                      resource_id=str(current_user.id), ip_address=get_client_ip(request),
                      changes=changes)
            db.commit()
            db.refresh(current_user)
            logger.info(f"User profile updated: user_id={current_user.id} fields={list(changes.keys())}")

        return _build_user_response(current_user, db)

    except Exception as e:
        db.rollback()
        logger.error(f"Error updating user profile: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update profile"
        )


# ─── Multi-facility tenancy (Epic 12 Phase 1.1) ────────────────────────────


class FacilityListItem(BaseModel):
    """Single facility entry returned by GET /auth/facilities."""
    id: str
    name: str
    slug: str
    role: str  # FacilityAccessRole — kept as string for JSON serialization
    is_default: bool


class FacilityListResponse(BaseModel):
    """Response shape for GET /auth/facilities.

    `is_org_admin` signals the frontend to show the cross-facility
    "All facilities" option in the switcher. `default_facility_id` is
    the user's preferred-landing-pad facility; if it's no longer in
    `facilities` (e.g. archived), the frontend falls back to the first
    listed facility.
    """
    facilities: List[FacilityListItem]
    is_org_admin: bool
    default_facility_id: Optional[str]


@router.get("/facilities", response_model=FacilityListResponse)
async def list_user_facilities(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return the list of facilities the current user can access.

    Resolution:
      - Org admins (organization_members.role IN ('admin','owner')) get
        every active facility in their org with role='admin'. They never
        need rows in user_facility_assignments.
      - Other users get the union of facilities they have
        user_facility_assignments rows for.
      - Inactive (is_active=false) facilities are excluded for everyone.

    Single-facility orgs return a one-row list; multi-facility orgs return
    the full set. The frontend (FacilityProvider) auto-selects when the
    length is 1 and shows the switcher when >1.
    """
    user = tenant.user
    is_org_admin = tenant.membership.role in ("admin", "owner")

    if is_org_admin or tenant.is_platform_admin:
        rows = (
            db.query(Facility)
            .filter(
                Facility.organization_id == tenant.org_id,
                Facility.is_active == True,  # noqa: E712
            )
            .order_by(Facility.is_default.desc(), Facility.name.asc())
            .all()
        )
        facilities = [
            FacilityListItem(
                id=str(f.id),
                name=f.name,
                slug=f.slug,
                role=FacilityAccessRole.ADMIN.value,
                is_default=bool(f.is_default),
            )
            for f in rows
        ]
    else:
        # Pull from user_facility_assignments joined to facilities. The
        # query is scoped to the user's current org via the FK chain —
        # facilities.organization_id matches tenant.org_id implicitly.
        rows = (
            db.query(Facility, UserFacilityAssignment.role)
            .join(
                UserFacilityAssignment,
                UserFacilityAssignment.facility_id == Facility.id,
            )
            .filter(
                UserFacilityAssignment.user_id == user.id,
                Facility.organization_id == tenant.org_id,
                Facility.is_active == True,  # noqa: E712
            )
            .order_by(Facility.is_default.desc(), Facility.name.asc())
            .all()
        )
        facilities = [
            FacilityListItem(
                id=str(f.id),
                name=f.name,
                slug=f.slug,
                role=role_str,
                is_default=bool(f.is_default),
            )
            for f, role_str in rows
        ]

    return FacilityListResponse(
        facilities=facilities,
        is_org_admin=is_org_admin,
        default_facility_id=str(user.default_facility_id) if user.default_facility_id else None,
    )


@router.post("/change-password")
async def change_password(
    request: Request,
    password_data: PasswordChange,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Change current user's password.
    """
    try:
        # Verify current password
        if not verify_password(password_data.current_password, current_user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect"
            )

        # Update password and invalidate all existing tokens
        current_user.hashed_password = get_password_hash(password_data.new_password)
        current_user.updated_at = datetime.utcnow()
        current_user.tokens_invalidated_at = datetime.utcnow()  # Invalidate all previous tokens
        log_audit(db, getattr(current_user, 'organization_id', None) or '00000000-0000-4000-a000-000000000001',
                  current_user.id, ACTION_UPDATE, "password_change",
                  resource_id=str(current_user.id), ip_address=get_client_ip(request))
        db.commit()

        logger.info(f"Password changed for user_id={current_user.id} - all tokens invalidated")

        # Return a new token so current session stays logged in
        new_token = create_access_token(data={"sub": current_user.id})
        return {
            "message": "Password changed successfully",
            "access_token": new_token,
            "token_type": "bearer"
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error changing password: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to change password"
        )


@router.post("/logout")
async def logout(
    request: Request,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Logout endpoint - revokes the current JWT token.

    The token is added to a revocation list, preventing its future use.
    Client should also discard the token locally.
    """
    # Extract and decode the token to get jti
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        try:
            payload = decode_access_token(token)
            jti = payload.get("jti")
            exp = payload.get("exp")

            if jti:
                # Convert exp timestamp to datetime
                expires_at = datetime.utcfromtimestamp(exp) if exp else datetime.utcnow()
                revoke_token(db, jti, current_user.id, expires_at, reason="logout")
                logger.info(f"User logged out and token revoked: user_id={current_user.id} (jti: {jti})")
            else:
                # Legacy token without jti - just log the logout
                logger.info(f"User logged out (legacy token, no jti): user_id={current_user.id}")
        except Exception as e:
            # If we can't decode, still log the logout
            logger.warning(f"User logged out but couldn't revoke token: user_id={current_user.id}, error: {e}")

    return {"message": "Successfully logged out"}


# =============================================================================
# PASSWORD RESET ENDPOINTS
# =============================================================================

from app.services.rate_limit_service import rate_limit


def _send_password_reset_email_bg(email: str, user_name: str, reset_token: str):
    """Background task to send password reset email."""
    try:
        email_service.send_password_reset_email(
            to_email=email,
            user_name=user_name,
            reset_token=reset_token,
        )
        logger.info(f"Password reset email sent")
    except Exception as e:
        logger.error(f"Failed to send password reset email: {e}")


def _send_password_changed_email_bg(email: str, user_name: str):
    """Background task to send password changed confirmation email."""
    try:
        email_service.send_password_changed_email(
            to_email=email,
            user_name=user_name,
        )
    except Exception as e:
        logger.error(f"Failed to send password changed email: {e}")


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    request: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    _: None = Depends(rate_limit(5, 300)),
    db: Session = Depends(get_db)
):
    """
    Request a password reset email.
    Always returns success to prevent email enumeration attacks.
    Rate limited to 5 requests per 5 minutes per IP.
    """
    # Look up user by email — but always return the same response
    user = db.query(User).filter(
        func.lower(User.email) == request.email.strip().lower(),
        User.is_active == True,
    ).first()

    if user:
        reset_token = create_password_reset_token(user.id, user.email)
        display_name = user.first_name or user.full_name or "there"
        background_tasks.add_task(
            _send_password_reset_email_bg,
            user.email,
            display_name,
            reset_token,
        )

    return ForgotPasswordResponse(
        message="If an account with that email exists, a password reset link has been sent."
    )


@router.post("/validate-reset-token", response_model=ValidateResetTokenResponse)
async def validate_reset_token(
    request: ValidateResetTokenRequest,
    db: Session = Depends(get_db)
):
    """
    Validate a password reset token before showing the reset form.
    """
    try:
        payload = decode_password_reset_token(request.token)

        if not payload:
            return ValidateResetTokenResponse(valid=False)

        user_id = payload.get("sub")
        email = payload.get("email")

        # Verify user still exists and is active
        user = db.query(User).filter(User.id == user_id, User.is_active == True).first()

        if not user or user.email != email:
            return ValidateResetTokenResponse(valid=False)

        # Token replay check — reject tokens issued before last invalidation
        token_iat = payload.get("iat")
        if token_iat and user.tokens_invalidated_at:
            issued_at = datetime.utcfromtimestamp(token_iat) if isinstance(token_iat, (int, float)) else token_iat
            if issued_at < user.tokens_invalidated_at:
                return ValidateResetTokenResponse(valid=False)

        return ValidateResetTokenResponse(valid=True, email=email)

    except Exception as e:
        logger.error(f"Error validating reset token: {e}")
        return ValidateResetTokenResponse(valid=False)


@router.post("/reset-password", response_model=ForgotPasswordResponse)
async def reset_password(
    request: ResetPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Reset password using a valid reset token.

    Validates the token, checks for replay attacks via tokens_invalidated_at,
    updates the password, and invalidates all existing sessions.
    """
    payload = decode_password_reset_token(request.token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token"
        )

    user_id = payload.get("sub")
    user = db.query(User).filter(
        User.id == user_id,
        User.is_active == True,
    ).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token"
        )

    # Token replay protection — reject tokens issued before the last invalidation
    token_iat = payload.get("iat")
    if token_iat and user.tokens_invalidated_at:
        issued_at = datetime.utcfromtimestamp(token_iat) if isinstance(token_iat, (int, float)) else token_iat
        if issued_at < user.tokens_invalidated_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired password reset token"
            )

    # Update password and invalidate all existing sessions/tokens
    user.hashed_password = get_password_hash(request.new_password)
    user.updated_at = datetime.utcnow()
    user.tokens_invalidated_at = datetime.utcnow()
    db.commit()

    logger.info(f"Password reset successful for user_id={user.id} - all tokens invalidated")

    # Send confirmation email in background
    display_name = user.first_name or user.full_name or "there"
    background_tasks.add_task(
        _send_password_changed_email_bg,
        user.email,
        display_name,
    )

    return ForgotPasswordResponse(message="Password has been reset successfully")


@router.delete("/me")
async def delete_account_legacy(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    DEPRECATED — Use POST /auth/delete-account instead.

    Redirects to the new grace-period deletion flow with defaults.
    """
    from app.services import gdpr_service

    sole_owner_orgs = gdpr_service.check_sole_owner(db, current_user)
    if sole_owner_orgs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete: you are the sole owner of {len(sole_owner_orgs)} organization(s). Transfer ownership first.",
        )

    from app.core.config import settings as app_settings
    scheduled_date = datetime.utcnow() + timedelta(days=app_settings.DELETION_GRACE_PERIOD_DAYS)

    current_user.deletion_requested_at = datetime.utcnow()
    current_user.deletion_scheduled_for = scheduled_date
    current_user.deletion_status = "pending"
    db.commit()

    logger.warning(f"User {current_user.id} deletion requested via legacy DELETE /me — scheduled for {scheduled_date}")

    return {
        "message": "Account deletion scheduled. Use POST /auth/cancel-deletion to cancel.",
        "deletion_scheduled_for": scheduled_date.isoformat(),
    }


# =============================================================================
# GDPR/CCPA DATA EXPORT & DELETION ENDPOINTS
# =============================================================================

@router.get("/export-data")
async def export_user_data(
    download: bool = Query(False),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """
    Export all user data as JSON (GDPR Article 15 / CCPA right to know).
    Pass ?download=true to get a file download with Content-Disposition header.
    """
    from app.services import gdpr_service
    from app.services.audit_service import log_audit, ACTION_EXPORT, get_client_ip
    from fastapi.responses import JSONResponse

    data = gdpr_service.export_user_data(db, current_user)

    # Audit log
    _m = db.query(OrganizationMember).filter(OrganizationMember.user_id == current_user.id).first()
    org_id = _m.organization_id if _m else None
    ip = get_client_ip(request) if request else None
    log_audit(db, org_id or "unknown", current_user.id, ACTION_EXPORT, "user_data", ip_address=ip)
    db.commit()

    if download:
        return JSONResponse(
            content=data,
            headers={"Content-Disposition": f"attachment; filename=clarionlabs_data_export_{current_user.id}.json"},
        )
    return data


@router.post("/delete-account")
async def delete_account(
    body: DeleteAccountRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """
    Request account deletion with 30-day grace period (GDPR Article 17 / CCPA §1798.105).

    Requires password re-authentication. Records the deletion request but does not
    delete any data — actual deletion strategy is still being finalized.
    """
    from app.services import gdpr_service
    from app.services.audit_service import log_audit, ACTION_DELETE, get_client_ip
    from app.core.config import settings as app_settings

    # Re-authenticate via password
    if not verify_password(body.password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect password")

    # Block if sole owner
    sole_owner_orgs = gdpr_service.check_sole_owner(db, current_user)
    if sole_owner_orgs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "Cannot delete: you are the sole owner of organization(s). Transfer ownership first.",
                "organizations": sole_owner_orgs,
            },
        )

    _m = db.query(OrganizationMember).filter(OrganizationMember.user_id == current_user.id).first()
    org_id = _m.organization_id if _m else None
    ip = get_client_ip(request) if request else None

    # Schedule deletion with grace period
    # Keep is_active=True so user can still log in to cancel
    scheduled_date = datetime.utcnow() + timedelta(days=app_settings.DELETION_GRACE_PERIOD_DAYS)
    current_user.deletion_requested_at = datetime.utcnow()
    current_user.deletion_scheduled_for = scheduled_date
    current_user.deletion_status = "pending"

    log_audit(db, org_id or "unknown", current_user.id, ACTION_DELETE, "user_deletion_request",
              ip_address=ip, changes={"reason": body.reason, "scheduled_for": scheduled_date.isoformat()})
    db.commit()

    # Send notification email
    try:
        email_service.send_deletion_requested_email(
            to_email=current_user.email,
            user_name=current_user.first_name or current_user.full_name,
            scheduled_date=scheduled_date.strftime("%B %d, %Y"),
        )
    except Exception as e:
        logger.error(f"Failed to send deletion request email for user {current_user.id}: {e}")

    logger.warning(f"User {current_user.id} deletion requested — scheduled for {scheduled_date}")

    return {
        "message": "Account deletion scheduled.",
        "deletion_scheduled_for": scheduled_date.isoformat(),
        "grace_period_days": app_settings.DELETION_GRACE_PERIOD_DAYS,
    }


@router.post("/cancel-deletion")
async def cancel_deletion(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """
    Cancel a pending account deletion.

    Uses get_current_user (not get_current_active_user) so deactivated users
    with deletion_status='pending' can still cancel.
    """
    from app.services.audit_service import log_audit, ACTION_UPDATE, get_client_ip

    if not current_user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if current_user.deletion_status != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending deletion to cancel")

    current_user.deletion_requested_at = None
    current_user.deletion_scheduled_for = None
    current_user.deletion_status = "cancelled"
    current_user.is_active = True
    current_user.tokens_invalidated_at = None

    _m = db.query(OrganizationMember).filter(OrganizationMember.user_id == current_user.id).first()
    org_id = _m.organization_id if _m else None
    ip = get_client_ip(request) if request else None
    log_audit(db, org_id or "unknown", current_user.id, ACTION_UPDATE, "user_deletion_cancel", ip_address=ip)
    db.commit()

    # Send cancellation email
    try:
        email_service.send_deletion_cancelled_email(
            to_email=current_user.email,
            user_name=current_user.first_name or current_user.full_name,
        )
    except Exception as e:
        logger.error(f"Failed to send deletion cancel email for user {current_user.id}: {e}")

    logger.info(f"User {current_user.id} deletion cancelled")

    return {"message": "Account deletion cancelled. Your account is active again."}


def require_admin(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> User:
    """Dependency for rep CRUD + admin-deletion endpoints.

    Capability-first: SaaS-tenant admins/managers resolve via the
    `dialer.rep.manage` capability. Clarion-internal staff with the
    legacy `User.role` axis (`admin` / `rep_admin`, or unset for legacy
    admin users) fall through as a safety net.
    """
    from app.core.security import user_has_capability
    if user_has_capability(current_user, "dialer.rep.manage", db):
        return current_user

    role = getattr(current_user, 'role', 'admin')
    if (
        getattr(current_user, "user_type", "internal") == "internal"
        and role in ('admin', 'rep_admin', None, '')
    ):
        return current_user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Admin access required"
    )


@router.post("/admin/deletion-override/{user_id}")
async def admin_deletion_override(
    user_id: int,
    body: AdminDeletionOverride,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """
    Admin override for user deletion: cancel or extend grace period.
    """
    from app.services.audit_service import log_audit, ACTION_UPDATE, get_client_ip

    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    _m = db.query(OrganizationMember).filter(OrganizationMember.user_id == target_user.id).first()
    org_id = _m.organization_id if _m else None
    ip = get_client_ip(request) if request else None

    if body.action == "cancel":
        target_user.deletion_requested_at = None
        target_user.deletion_scheduled_for = None
        target_user.deletion_status = "cancelled"
        target_user.is_active = True
        target_user.tokens_invalidated_at = None

        log_audit(db, org_id or "unknown", current_user.id, ACTION_UPDATE, "admin_deletion_cancel",
                  resource_id=str(user_id), ip_address=ip, changes={"reason": body.reason})
        db.commit()

        try:
            email_service.send_deletion_cancelled_email(
                to_email=target_user.email, user_name=target_user.first_name or target_user.full_name)
        except Exception:
            pass

        return {"message": f"Deletion cancelled for user {user_id}"}

    elif body.action == "extend":
        if not body.extend_days or body.extend_days < 1:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="extend_days must be >= 1")

        if not target_user.deletion_scheduled_for:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No scheduled deletion to extend")

        target_user.deletion_scheduled_for += timedelta(days=body.extend_days)

        log_audit(db, org_id or "unknown", current_user.id, ACTION_UPDATE, "admin_deletion_extend",
                  resource_id=str(user_id), ip_address=ip,
                  changes={"extend_days": body.extend_days, "new_date": target_user.deletion_scheduled_for.isoformat(), "reason": body.reason})
        db.commit()

        return {
            "message": f"Deletion extended by {body.extend_days} days for user {user_id}",
            "new_scheduled_date": target_user.deletion_scheduled_for.isoformat(),
        }

    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="action must be 'cancel' or 'extend'")


# =============================================================================
# FACILITY SETTINGS (for B.E.N. Insurance Eligibility)
# =============================================================================

class FacilitySettings(BaseModel):
    """Facility/Provider settings for insurance eligibility checks"""
    facility_name: Optional[str] = Field(None, max_length=255, description="Legal business name")
    facility_npi: Optional[str] = Field(None, min_length=10, max_length=10, pattern=r'^\d{10}$', description="10-digit NPI")
    facility_taxonomy: Optional[str] = Field(None, max_length=20, description="Provider taxonomy code (e.g., 261QR0405X)")
    facility_address: Optional[str] = Field(None, max_length=500, description="Full facility address")
    facility_phone: Optional[str] = Field(None, max_length=20, description="Contact phone number")
    facility_tax_id: Optional[str] = Field(None, max_length=20, description="Tax ID / EIN (optional)")
    facility_service_codes: Optional[List[str]] = Field(None, description="Service type codes offered (e.g., BJ, AI, MH)")


class FacilitySettingsResponse(BaseModel):
    """Response for facility settings"""
    facility_name: Optional[str] = None
    facility_npi: Optional[str] = None
    facility_taxonomy: Optional[str] = None
    facility_address: Optional[str] = None
    facility_phone: Optional[str] = None
    facility_tax_id: Optional[str] = None
    facility_service_codes: Optional[List[str]] = None
    is_configured: bool = False  # True if at least NPI is set

    class Config:
        from_attributes = True


@router.get("/facility-settings", response_model=FacilitySettingsResponse)
async def get_facility_settings(
    current_user: User = Depends(get_current_active_user)
):
    """
    Get current user's facility/provider settings for insurance eligibility checks.
    """
    return FacilitySettingsResponse(
        facility_name=current_user.facility_name,
        facility_npi=current_user.facility_npi,
        facility_taxonomy=current_user.facility_taxonomy,
        facility_address=current_user.facility_address,
        facility_phone=current_user.facility_phone,
        facility_tax_id=current_user.facility_tax_id,
        facility_service_codes=current_user.facility_service_codes,
        is_configured=bool(current_user.facility_npi)
    )


@router.put("/facility-settings", response_model=FacilitySettingsResponse)
async def update_facility_settings(
    settings: FacilitySettings,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Update current user's facility/provider settings for insurance eligibility checks.

    These settings are used when making eligibility requests to insurance payers.
    The NPI (National Provider Identifier) is required for accurate network status checks.

    Common taxonomy codes for behavioral health:
    - 261QR0405X: Residential Treatment Facility, Mental Illness
    - 261QR0404X: Residential Treatment Facility, Substance Abuse
    - 261QM0801X: Mental Health Clinic
    - 324500000X: Substance Abuse Rehabilitation Facility
    - 323P00000X: Psychiatric Residential Treatment Facility
    """
    try:
        # Update fields if provided
        if settings.facility_name is not None:
            current_user.facility_name = settings.facility_name
        if settings.facility_npi is not None:
            current_user.facility_npi = settings.facility_npi
        if settings.facility_taxonomy is not None:
            current_user.facility_taxonomy = settings.facility_taxonomy
        if settings.facility_address is not None:
            current_user.facility_address = settings.facility_address
        if settings.facility_phone is not None:
            current_user.facility_phone = settings.facility_phone
        if settings.facility_tax_id is not None:
            current_user.facility_tax_id = settings.facility_tax_id
        if settings.facility_service_codes is not None:
            current_user.facility_service_codes = settings.facility_service_codes

        current_user.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(current_user)

        logger.info(f"Facility settings updated for user_id={current_user.id}")

        return FacilitySettingsResponse(
            facility_name=current_user.facility_name,
            facility_npi=current_user.facility_npi,
            facility_taxonomy=current_user.facility_taxonomy,
            facility_address=current_user.facility_address,
            facility_phone=current_user.facility_phone,
            facility_tax_id=current_user.facility_tax_id,
            facility_service_codes=current_user.facility_service_codes,
            is_configured=bool(current_user.facility_npi)
        )

    except Exception as e:
        db.rollback()
        logger.error(f"Error updating facility settings: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update facility settings"
        )


# =============================================================================
# FACILITY SERVICE RATES (for cost estimation)
# =============================================================================

class FacilityServiceCreate(BaseModel):
    """Create a new facility service with rate"""
    service_code: str = Field(..., max_length=10, description="EDI service type code (BJ, AI, MH, etc.)")
    service_name: str = Field(..., max_length=100, description="Human readable name")
    service_category: str = Field(..., description="Category: residential, detox, php, iop, outpatient")
    daily_rate: float = Field(..., gt=0, description="Daily rate in dollars")
    typical_stay_days: Optional[int] = Field(None, gt=0, description="Typical length of stay")
    min_stay_days: Optional[int] = Field(None, gt=0, description="Minimum recommended stay")
    max_stay_days: Optional[int] = Field(None, gt=0, description="Maximum typical stay")
    is_active: bool = Field(True, description="Is this service currently offered?")
    requires_prior_auth: bool = Field(True, description="Does this typically require prior auth?")


class FacilityServiceUpdate(BaseModel):
    """Update a facility service"""
    service_name: Optional[str] = Field(None, max_length=100)
    service_category: Optional[str] = None
    daily_rate: Optional[float] = Field(None, gt=0)
    typical_stay_days: Optional[int] = Field(None, gt=0)
    min_stay_days: Optional[int] = Field(None, gt=0)
    max_stay_days: Optional[int] = Field(None, gt=0)
    is_active: Optional[bool] = None
    requires_prior_auth: Optional[bool] = None


class FacilityServiceResponse(BaseModel):
    """Facility service response"""
    id: str
    service_code: str
    service_name: str
    service_category: str
    daily_rate: float
    typical_stay_days: Optional[int] = None
    min_stay_days: Optional[int] = None
    max_stay_days: Optional[int] = None
    is_active: bool
    requires_prior_auth: bool

    class Config:
        from_attributes = True


# Default services for behavioral health facilities
DEFAULT_SERVICES = [
    {"service_code": "BJ", "service_name": "Residential Treatment", "service_category": "residential", "typical_stay_days": 30, "min_stay_days": 14, "max_stay_days": 90},
    {"service_code": "AI", "service_name": "Detox", "service_category": "detox", "typical_stay_days": 7, "min_stay_days": 3, "max_stay_days": 14},
    {"service_code": "82", "service_name": "PHP (Partial Hospitalization)", "service_category": "php", "typical_stay_days": 21, "min_stay_days": 10, "max_stay_days": 45},
    {"service_code": "AJ", "service_name": "IOP (Intensive Outpatient)", "service_category": "iop", "typical_stay_days": 42, "min_stay_days": 21, "max_stay_days": 90},
    {"service_code": "A7", "service_name": "Outpatient Therapy", "service_category": "outpatient", "typical_stay_days": None, "min_stay_days": None, "max_stay_days": None},
]


@router.get("/facility-services", response_model=List[FacilityServiceResponse])
async def get_facility_services(
    limit: int = Query(100, ge=1, le=500, description="Maximum services to return"),
    offset: int = Query(0, ge=0, description="Number of services to skip"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Get all facility services with rates for the current user with pagination.
    """
    services = db.query(FacilityService).filter(
        FacilityService.user_id == current_user.id
    ).order_by(FacilityService.service_category, FacilityService.service_name).offset(offset).limit(limit).all()

    return [FacilityServiceResponse.model_validate(s) for s in services]


@router.post("/facility-services", response_model=FacilityServiceResponse)
async def create_facility_service(
    service: FacilityServiceCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Create a new facility service with rate.
    """
    import uuid

    # Check for duplicate service code
    existing = db.query(FacilityService).filter(
        FacilityService.user_id == current_user.id,
        FacilityService.service_code == service.service_code
    ).first()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Service with code {service.service_code} already exists"
        )

    new_service = FacilityService(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        service_code=service.service_code,
        service_name=service.service_name,
        service_category=service.service_category,
        daily_rate=service.daily_rate,
        typical_stay_days=service.typical_stay_days,
        min_stay_days=service.min_stay_days,
        max_stay_days=service.max_stay_days,
        is_active=service.is_active,
        requires_prior_auth=service.requires_prior_auth,
    )
    db.add(new_service)
    db.commit()
    db.refresh(new_service)

    logger.info(f"Facility service created: {service.service_code} for user_id={current_user.id}")

    return FacilityServiceResponse.model_validate(new_service)


@router.put("/facility-services/{service_id}", response_model=FacilityServiceResponse)
async def update_facility_service(
    service_id: str,
    update: FacilityServiceUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Update a facility service.
    """
    service = db.query(FacilityService).filter(
        FacilityService.id == service_id,
        FacilityService.user_id == current_user.id
    ).first()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    if update.service_name is not None:
        service.service_name = update.service_name
    if update.service_category is not None:
        service.service_category = update.service_category
    if update.daily_rate is not None:
        service.daily_rate = update.daily_rate
    if update.typical_stay_days is not None:
        service.typical_stay_days = update.typical_stay_days
    if update.min_stay_days is not None:
        service.min_stay_days = update.min_stay_days
    if update.max_stay_days is not None:
        service.max_stay_days = update.max_stay_days
    if update.is_active is not None:
        service.is_active = update.is_active
    if update.requires_prior_auth is not None:
        service.requires_prior_auth = update.requires_prior_auth

    db.commit()
    db.refresh(service)

    return FacilityServiceResponse.model_validate(service)


@router.delete("/facility-services/{service_id}")
async def delete_facility_service(
    service_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Delete a facility service.
    """
    service = db.query(FacilityService).filter(
        FacilityService.id == service_id,
        FacilityService.user_id == current_user.id
    ).first()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    db.delete(service)
    db.commit()

    return {"status": "deleted", "service_id": service_id}


@router.post("/facility-services/initialize-defaults")
async def initialize_default_services(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Initialize default behavioral health services for a facility.
    Rates must be set by the user.
    """
    import uuid

    created = []
    for svc in DEFAULT_SERVICES:
        # Check if already exists
        existing = db.query(FacilityService).filter(
            FacilityService.user_id == current_user.id,
            FacilityService.service_code == svc["service_code"]
        ).first()

        if not existing:
            new_service = FacilityService(
                id=str(uuid.uuid4()),
                user_id=current_user.id,
                service_code=svc["service_code"],
                service_name=svc["service_name"],
                service_category=svc["service_category"],
                daily_rate=0.0,  # Must be configured by user
                typical_stay_days=svc["typical_stay_days"],
                min_stay_days=svc["min_stay_days"],
                max_stay_days=svc["max_stay_days"],
                is_active=False,  # Inactive until rate is configured
                requires_prior_auth=True,
            )
            db.add(new_service)
            created.append(svc["service_code"])

    db.commit()

    logger.info(f"Initialized {len(created)} default services for user_id={current_user.id}")

    return {"message": f"Created {len(created)} default services", "created": created}


# =============================================================================
# REP ACCOUNT MANAGEMENT (Admin Only)
# =============================================================================

class CreateRepAccount(BaseModel):
    """Request to create a rep account (dialer-only access)"""
    email: EmailStr = Field(..., max_length=254)
    password: str = Field(..., min_length=8, max_length=100)
    full_name: str


class RepAccountResponse(BaseModel):
    """Response for rep account"""
    id: int
    email: str
    full_name: Optional[str]
    is_active: bool
    role: str
    created_at: datetime

    class Config:
        from_attributes = True


class UpdateRepAccount(BaseModel):
    """Update rep account details"""
    full_name: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(None, min_length=8, max_length=100)


@router.post("/reps", response_model=RepAccountResponse, status_code=status.HTTP_201_CREATED)
async def create_rep_account(
    rep_data: CreateRepAccount,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """
    Create a new rep account (admin only).

    Rep accounts can only access the Auto-Dialer page.
    """
    if ctx.membership.role not in ('admin', 'owner'):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")

    try:
        # Check if email already exists
        existing_user = db.query(User).filter(
            func.lower(User.email) == rep_data.email.strip().lower()
        ).first()
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered"
            )

        # Create rep user
        hashed_password = get_password_hash(rep_data.password)
        new_rep = User(
            email=rep_data.email.strip().lower(),
            hashed_password=hashed_password,
            full_name=rep_data.full_name,
            is_active=True,
            is_superuser=False,
            role='rep',  # Rep role - only sees Auto-Dialer
        )
        db.add(new_rep)
        db.flush()  # Get new_rep.id before creating membership

        # Add rep to the admin's organization so tenant context resolves
        membership = OrganizationMember(
            organization_id=ctx.org_id,
            user_id=new_rep.id,
            role='member',
            status='active',
        )
        db.add(membership)
        db.commit()
        db.refresh(new_rep)

        logger.info(f"Rep account created: ID={new_rep.id} by admin ID={ctx.user.id} for org={ctx.org_id}")

        return RepAccountResponse(
            id=new_rep.id,
            email=new_rep.email,
            full_name=new_rep.full_name,
            is_active=new_rep.is_active,
            role='rep',
            created_at=new_rep.created_at
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating rep account: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create rep account"
        )


@router.get("/reps", response_model=List[RepAccountResponse])
async def list_rep_accounts(
    limit: int = Query(100, ge=1, le=500, description="Maximum reps to return"),
    offset: int = Query(0, ge=0, description="Number of reps to skip"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    List all rep accounts (admin only) with pagination.
    """
    reps = db.query(User).filter(User.role == 'rep').offset(offset).limit(limit).all()
    return [
        RepAccountResponse(
            id=rep.id,
            email=rep.email,
            full_name=rep.full_name,
            is_active=rep.is_active,
            role='rep',
            created_at=rep.created_at
        )
        for rep in reps
    ]


@router.get("/reps/{rep_id}", response_model=RepAccountResponse)
async def get_rep_account(
    rep_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Get a specific rep account (admin only).
    """
    rep = db.query(User).filter(User.id == rep_id, User.role == 'rep').first()
    if not rep:
        raise HTTPException(status_code=404, detail="Rep account not found")

    return RepAccountResponse(
        id=rep.id,
        email=rep.email,
        full_name=rep.full_name,
        is_active=rep.is_active,
        role='rep',
        created_at=rep.created_at
    )


@router.put("/reps/{rep_id}", response_model=RepAccountResponse)
async def update_rep_account(
    rep_id: int,
    update: UpdateRepAccount,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Update a rep account (admin only).
    """
    rep = db.query(User).filter(User.id == rep_id, User.role == 'rep').first()
    if not rep:
        raise HTTPException(status_code=404, detail="Rep account not found")

    if update.full_name is not None:
        rep.full_name = update.full_name
    if update.is_active is not None:
        rep.is_active = update.is_active
    if update.password is not None:
        rep.hashed_password = get_password_hash(update.password)

    rep.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(rep)

    logger.info(f"Rep account updated: rep_id={rep.id} by admin_id={current_user.id}")

    return RepAccountResponse(
        id=rep.id,
        email=rep.email,
        full_name=rep.full_name,
        is_active=rep.is_active,
        role='rep',
        created_at=rep.created_at
    )


@router.delete("/reps/{rep_id}")
async def delete_rep_account(
    rep_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Delete a rep account (admin only).
    """
    rep = db.query(User).filter(User.id == rep_id, User.role == 'rep').first()
    if not rep:
        raise HTTPException(status_code=404, detail="Rep account not found")

    rep_email = rep.email
    db.delete(rep)
    db.commit()

    logger.info(f"Rep account deleted: rep_id={rep_id} by admin_id={current_user.id}")

    return {"status": "deleted", "rep_id": rep_id, "email": rep_email}


# =============================================================================
# ADMIN: ACCOUNT LOCKOUT MANAGEMENT
# =============================================================================

@router.post("/admin/unlock-account/{user_id}")
async def admin_unlock_account(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Unlock a locked user account (admin only).

    Clears all lockout state including progressive escalation counter.
    """
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    success = SecurityService.unlock_account(user_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not unlock account — Redis unavailable"
        )

    SecurityService.log_security_event(
        db=db,
        event_type="admin_action",
        severity="medium",
        ip_address="admin",
        endpoint="/auth/admin/unlock-account",
        description=f"Admin {current_user.email} unlocked account for {target_user.email}",
        metadata={"target_user_id": user_id, "target_email": target_user.email},
        user_id=current_user.id,
    )

    logger.info(f"Account unlocked: {target_user.email} by admin {current_user.email}")

    return {
        "status": "unlocked",
        "user_id": user_id,
        "email": target_user.email,
        "unlocked_by": current_user.email,
    }


@router.get("/admin/lockout-status/{user_id}")
async def admin_get_lockout_status(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """
    Check the lockout status of a user account (admin only).
    """
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    locked, lock_info = is_account_locked(user_id)
    failed_count = SecurityService.get_user_failed_login_count(user_id)

    return {
        "user_id": user_id,
        "email": target_user.email,
        "is_locked": locked,
        "lock_info": lock_info,
        "current_failed_attempts": failed_count,
        "captcha_required": SecurityService.requires_captcha(user_id),
    }
