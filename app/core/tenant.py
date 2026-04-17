"""
Multi-Tenant Context Module

Provides tenant isolation via FastAPI dependency injection.
All tenant-scoped routes should use get_tenant_context() or get_org_id()
to ensure data is filtered by organization.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request
from jose import JWTError, jwt
from sqlalchemy.orm import Session, Query

from app.core.security import get_current_user
from app.db.session import get_db, _current_org_id, activate_rls
from app.models.sqlalchemy_models import User, Organization, OrganizationMember

# Grace period after trial expiry before blocking mutations
TRIAL_GRACE_DAYS = 3

# Paths that are always allowed even when trial is expired
TRIAL_EXEMPT_PREFIXES = (
    "/saas/billing", "/saas/profile", "/saas/settings",
    "/saas/baa", "/saas/logout", "/saas/refresh",
    "/saas/features", "/saas/onboarding",
    "/saas/support",
    "/legal", "/health",
)


@dataclass
class TenantContext:
    """
    Resolved tenant context for the current request.

    org_id is always the user's organization ID. Use is_platform_admin
    to check if the user has cross-tenant privileges.
    """
    organization: Organization
    membership: OrganizationMember
    user: User
    org_id: str
    is_platform_admin: bool
    trial_days_remaining: Optional[int] = None
    is_trial_expired: bool = False
    is_trial_grace: bool = False
    is_demo: bool = False


async def get_tenant_context(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_organization_id: Optional[str] = Header(None),
) -> TenantContext:
    """
    Resolve tenant context from the authenticated user.

    - Single membership: auto-selects that org
    - Multiple memberships: requires X-Organization-Id header
    - No membership: raises 403
    """
    memberships = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == current_user.id,
            OrganizationMember.status == 'active',
        )
        .all()
    )

    if not memberships:
        raise HTTPException(
            status_code=403,
            detail="User is not a member of any organization",
        )

    if x_organization_id:
        membership = next(
            (m for m in memberships if m.organization_id == x_organization_id),
            None,
        )
        if not membership:
            raise HTTPException(
                status_code=403,
                detail=f"User is not a member of organization {x_organization_id}",
            )
    elif len(memberships) == 1:
        membership = memberships[0]
    else:
        raise HTTPException(
            status_code=400,
            detail="User belongs to multiple organizations. Provide X-Organization-Id header.",
        )

    org = db.query(Organization).filter(Organization.id == membership.organization_id).first()
    if not org or org.status != 'active':
        raise HTTPException(
            status_code=403,
            detail="Organization is not active",
        )

    is_platform_admin = (
        org.industry == 'platform_provider'
        and membership.role in ('admin', 'owner')
    )

    # Always use the real org_id for query filtering.
    # is_platform_admin flag is available for routes that need cross-tenant access.
    effective_org_id = org.id

    # Activate RLS on the request's db session (SET ROLE app_user + org_id)
    # Also set context var for Celery workers using get_org_scoped_session()
    _current_org_id.set(effective_org_id)
    activate_rls(db, effective_org_id)

    # --- Trial enforcement ---
    trial_days_remaining = None
    is_trial_expired = False
    is_trial_grace = False

    if not is_platform_admin and org.subscription_status == 'trialing' and org.trial_ends_at:
        remaining_seconds = (org.trial_ends_at - datetime.utcnow()).total_seconds()
        trial_days_remaining = max(0, int(remaining_seconds / 86400))

        if remaining_seconds <= 0:
            grace_deadline = org.trial_ends_at + timedelta(days=TRIAL_GRACE_DAYS)
            if datetime.utcnow() <= grace_deadline:
                is_trial_grace = True
            else:
                is_trial_expired = True

            # Block mutating requests on expired trials (past grace)
            if is_trial_expired and request:
                method = request.method
                path = request.url.path
                is_exempt = any(path.startswith(p) for p in TRIAL_EXEMPT_PREFIXES)
                if method in ('POST', 'PUT', 'PATCH', 'DELETE') and not is_exempt:
                    raise HTTPException(
                        status_code=402,
                        detail="Your free trial has expired. Please upgrade to continue.",
                    )

    # --- Demo read-only enforcement ---
    _is_demo = False
    if request:
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            try:
                from app.core.config import settings as _settings
                _payload = jwt.decode(
                    auth_header[7:], _settings.SECRET_KEY,
                    algorithms=["HS256"], options={"verify_sub": False},
                )
                if _payload.get("is_demo"):
                    _is_demo = True
                    _demo_writable = (
                        "/demo-reset", "/demo-login", "/refresh",
                        "/logout", "/profile",
                        # AI Analyst uses POST for queries (read-only, just sends body)
                        "/meta-analyst/insights",
                        "/meta-analyst/insights/smart",
                        "/meta-analyst/insights/stream",
                        "/meta-analyst/insights/call-notes",
                        # Onboarding/tour progress (harmless state for demo)
                        "/onboarding/complete-step",
                        "/onboarding/skip-step",
                        "/onboarding/dismiss",
                        "/onboarding/dismiss-dashboard",
                        "/onboarding/tour-completed",
                    )
                    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                        if not any(request.url.path.endswith(p) for p in _demo_writable):
                            raise HTTPException(
                                status_code=403,
                                detail="Demo mode is read-only. Sign up for a free account to make changes.",
                            )
            except JWTError:
                pass
            except HTTPException:
                raise
            except Exception:
                pass

    # --- Viewer read-only enforcement ---
    if (
        membership.role == 'viewer'
        and request
        and request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
    ):
        path = request.url.path
        # Allow viewers to perform harmless actions (profile, logout, onboarding, invite acceptance)
        viewer_writable = (
            "/profile", "/logout", "/refresh",
            "/onboarding/dismiss", "/onboarding/dismiss-dashboard",
            "/onboarding/tour-completed", "/invitations/accept",
        )
        # Allow viewers to use the messenger (sending messages to leads is a core operational task)
        viewer_writable_prefixes = ("/messenger/",)
        if not any(path.endswith(p) for p in viewer_writable) and not any(
            path.startswith(p) for p in viewer_writable_prefixes
        ):
            raise HTTPException(
                status_code=403,
                detail="Your account has view-only permissions. Contact your admin for write access.",
            )

    return TenantContext(
        organization=org,
        membership=membership,
        user=current_user,
        org_id=effective_org_id,
        is_platform_admin=is_platform_admin,
        trial_days_remaining=trial_days_remaining,
        is_trial_expired=is_trial_expired,
        is_trial_grace=is_trial_grace,
        is_demo=_is_demo,
    )


async def get_org_id(
    ctx: TenantContext = Depends(get_tenant_context),
) -> str:
    """Shorthand dependency that returns just the org_id string."""
    return ctx.org_id


def apply_org_filter(query: Query, model, org_id: Optional[str]) -> Query:
    """
    Apply organization filter to an existing SQLAlchemy query.

    When org_id is None (platform admin), the query is returned unfiltered
    so the caller sees data across all tenants.

    Usage:
        query = db.query(Lead).filter(Lead.status == 'new')
        query = apply_org_filter(query, Lead, ctx.org_id)
    """
    if org_id is None:
        return query  # Platform admin — no filter
    return query.filter(model.organization_id == org_id)


def org_query(db: Session, model, org_id: Optional[str]) -> Query:
    """
    Create a new query pre-filtered by organization_id.

    When org_id is None (platform admin), returns an unfiltered query
    so the caller sees data across all tenants.

    Usage:
        leads = org_query(db, Lead, ctx.org_id).filter(Lead.status == 'new').all()
    """
    if org_id is None:
        return db.query(model)  # Platform admin — no filter
    return db.query(model).filter(model.organization_id == org_id)
