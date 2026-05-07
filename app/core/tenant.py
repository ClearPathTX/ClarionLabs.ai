"""
Multi-Tenant Context Module

Provides tenant isolation via FastAPI dependency injection.
All tenant-scoped routes should use get_tenant_context() or get_org_id()
to ensure data is filtered by organization.

Subscription gating is layered:
  - `get_tenant_context` resolves the org's `access_level` for every request.
  - `require_access(min_level)` is opt-in per write route — it 402s when the
    org's tier falls below `min_level`. See `app/core/access.py` for tiers.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, Request
from jose import JWTError, jwt
from sqlalchemy.orm import Session, Query

from app.core.access import (
    AccessLevel,
    get_subscription_access_level,
    meets_minimum,
)
from app.core.security import get_current_user
from app.db.session import get_db, _current_org_id, activate_rls
from app.models.sqlalchemy_models import User, Organization, OrganizationMember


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
    # Resolved subscription tier — drives `require_access` and the frontend
    # banner. See `app/core/access.py`.
    access_level: AccessLevel = "full"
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

    # --- Subscription tier resolution ---
    # Platform admins bypass the dunning ladder. For everyone else, the tier
    # comes from `get_subscription_access_level` — single source of truth
    # shared with the frontend banner. Per-route `require_access` decorators
    # do the actual blocking; this dependency just resolves the tier and
    # surfaces the legacy trial flags for backwards compat.
    if is_platform_admin:
        access_level: AccessLevel = "full"
    else:
        access_level = get_subscription_access_level(org)

    trial_days_remaining = None
    if org.subscription_status == 'trialing' and org.trial_ends_at:
        remaining_seconds = (org.trial_ends_at - datetime.utcnow()).total_seconds()
        trial_days_remaining = max(0, int(remaining_seconds / 86400))

    # Legacy flags — derived from the new tier so older callers keep working.
    # `is_trial_grace` covers both banner_only and read_only (the post-trial
    # 7-day window). `is_trial_expired` corresponds to `locked`.
    is_trial_grace = access_level in ("banner_only", "read_only")
    is_trial_expired = access_level == "locked"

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

    # --- Rep role route restriction ---
    # Reps can only access CRM, B.E.N., and Messages features.
    if membership.role == 'rep' and request:
        path = request.url.path
        # Prefix segments: path must start with one of these (with or without trailing slash)
        rep_allowed_segments = (
            # CRM
            "/crm", "/saas/crm",
            # B.E.N. (insurance eligibility)
            "/ben", "/saas/ben",
            # Messages — team DMs (/messaging), SMS/iMessage (/messenger),
            # Facebook Messenger (/fb-messenger), templates, conversations
            "/messaging", "/messenger", "/fb-messenger",
            "/message-templates", "/conversations",
        )
        rep_allowed_suffixes = (
            # Auth, profile, onboarding, invitation basics
            "/profile", "/logout", "/refresh", "/me",
            "/invitations/accept",
            "/onboarding/dismiss", "/onboarding/dismiss-dashboard",
            "/onboarding/tour-completed",
            # Allow landing on dashboard (frontend redirects to CRM)
            "/dashboard",
        )
        is_allowed = (
            any(path == seg or path.startswith(seg + "/") for seg in rep_allowed_segments)
            or any(path.endswith(p) for p in rep_allowed_suffixes)
        )
        if not is_allowed:
            raise HTTPException(
                status_code=403,
                detail="Your account has Rep access — limited to CRM, B.E.N., and Messages.",
            )

    return TenantContext(
        organization=org,
        membership=membership,
        user=current_user,
        org_id=effective_org_id,
        is_platform_admin=is_platform_admin,
        access_level=access_level,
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


def require_access(min_level: AccessLevel) -> Callable:
    """FastAPI dependency factory that gates a route on subscription tier.

    Apply to write endpoints (`POST` / `PUT` / `PATCH` / `DELETE`) that should
    pause when an org enters `read_only` (days 4-7 of grace) or `locked`
    (post-grace, canceled, past_due). Reads do not need this — they're gated
    only by authentication.

    Scope: HTTP-verb only. A `read_only` org can still trigger metadata
    side-effects on `GET` paths (last_seen_at bumps, lazy syncs, etc.) — that
    is intentional. The intent of `read_only` is to stop user-driven writes,
    not to freeze every byte of state. The 4-day window is short enough that
    a per-route semantic audit is not worth the maintenance cost.

    Coverage: this branch only wires the dependency into `app/routes/saas_*_api.py`.
    The CRM (`app/routes/crm/`) and auto-dialer (`app/routes/auto_dialer/`)
    surfaces are tracked as a follow-up audit — they use bi-modal auth
    (JWT or API key) and are under active development on parallel branches,
    so gating them was deferred to avoid merge conflicts.

    Always-exempt routes simply do not declare this dependency:
      - `/saas/billing/*` — paying is the way out of `locked`.
      - Auth: `/saas/login`, `/saas/register`, `/saas/logout`, `/saas/refresh`,
        `/saas/verify-email`, `/saas/resend-verification`, password change.
      - `/saas/profile` reads, `/saas/me` — needed to render the lockout banner.
      - Webhooks (`/webhooks/*`, Stripe `/saas/billing/webhook`).

    Usage:
        @router.post("/leads", dependencies=[Depends(require_access("banner_only"))])
        async def create_lead(...): ...

    On failure, raises HTTPException(402) with a body the frontend uses to
    pick the right paywall copy:
        {"error": "subscription_inactive", "tier": <current>, "required": <min>,
         "upgrade_url": "/saas/settings?tab=billing", "message": "..."}
    """
    async def _check_access(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if ctx.is_platform_admin:
            return ctx
        if meets_minimum(ctx.access_level, min_level):
            return ctx

        if ctx.access_level == "locked":
            message = (
                "Your subscription is inactive. Add billing to restore access."
            )
        else:
            message = (
                "Your trial has ended. Add billing in the next few days to keep "
                "writing to your account."
            )
        raise HTTPException(
            status_code=402,
            detail={
                "error": "subscription_inactive",
                "tier": ctx.access_level,
                "required": min_level,
                "upgrade_url": "/saas/settings?tab=billing",
                "message": message,
            },
        )

    return _check_access
