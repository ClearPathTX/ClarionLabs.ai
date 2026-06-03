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

    # --- Rep route observability ---
    # Reps historically had a hard prefix gate (CRM / B.E.N. / Messages only)
    # enforced here. With capabilities now authoritative, a rep granted
    # `synth_report.view` via a user-group override should be able to reach
    # `/analytics/*` and similar without bouncing here. Per-endpoint
    # capability deps are the gate; this block only logs off-surface access
    # so we can spot suspicious patterns. The legacy `viewer` block was
    # removed in PR 5; the role no longer exists after migration 194.
    if membership.role == 'rep' and request:
        path = request.url.path
        rep_default_segments = (
            "/crm", "/saas/crm", "/ben", "/saas/ben",
            "/messages", "/messenger", "/sms", "/messaging",
            "/saas/messages", "/saas/messenger", "/saas/sms",
        )
        rep_default_suffixes = (
            "/profile", "/logout", "/refresh", "/me",
            "/invitations/accept",
            "/onboarding/dismiss", "/onboarding/dismiss-dashboard",
            "/onboarding/tour-completed",
            "/dashboard",
        )
        is_default_surface = (
            any(path == seg or path.startswith(seg + "/") for seg in rep_default_segments)
            or any(path.endswith(p) for p in rep_default_suffixes)
        )
        if not is_default_surface:
            try:
                from loguru import logger as _tenant_log
                _tenant_log.info(
                    "rep off-surface access user_id={} org_id={} path={}",
                    current_user.id, effective_org_id, path,
                )
            except Exception:
                pass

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


def apply_facility_filter(
    query: Query,
    model,
    facility_id: Optional[str],
    *,
    facility_ids: Optional[list] = None,
    include_campaign_overrides: bool = False,
    resolver=None,
    platform: Optional[str] = None,
) -> Query:
    """Apply facility filter to an existing SQLAlchemy query (Epic 12 Phase 3.2).

    Mirrors `apply_org_filter`. Used by Phase 3 read paths to scope
    queries to the current request's facility.

    Args:
      query: an existing SQLAlchemy Query.
      model: the model class being filtered. Must have a `facility_id` column.
      facility_id: the current facility ID, or None for "all facilities"
        mode (org admins viewing aggregate data).
      include_campaign_overrides: when True and the model has a
        `campaign_id` column, also include rows whose campaign_id is in
        the resolver's override list for this facility. Used for the
        shared-account case (one ad account split across facilities by
        campaign).
      resolver: a FacilityResolver instance. Required when
        include_campaign_overrides=True. The resolver provides
        `get_facility_campaign_scope(facility_id, platform)` returning
        (default_account_ids, override_campaign_ids).
      platform: required when include_campaign_overrides=True — 'google'
        or 'meta'. Tells the resolver which platform's overrides to fetch.

    Behavior:
      - facility_id is None → no-op (all-facilities mode).
      - facility_id is set + include_campaign_overrides=False →
        WHERE model.facility_id = facility_id.
      - facility_id is set + include_campaign_overrides=True →
        WHERE model.facility_id = facility_id OR model.campaign_id IN (override_ids).

    Usage:
        # Simple case — query rows owned by current facility:
        query = apply_facility_filter(query, CRMEnhancement, ctx.facility_id)

        # Shared-account case — also include override campaigns:
        query = apply_facility_filter(
            query, MetaAdsInsight, ctx.facility_id,
            include_campaign_overrides=True, resolver=resolver, platform='meta'
        )
    """
    if facility_id is None:
        # No single facility. If a MY-FACILITIES list was supplied, scope to
        # it (IN-list); otherwise this is whole-org / all-facilities (no-op).
        if facility_ids:
            return query.filter(model.facility_id.in_(list(facility_ids)))
        return query  # all-facilities mode — no filter

    if not include_campaign_overrides:
        return query.filter(model.facility_id == facility_id)

    # Shared-account-aware filter.
    if resolver is None:
        raise ValueError(
            "resolver is required when include_campaign_overrides=True"
        )
    if platform is None:
        raise ValueError(
            "platform is required when include_campaign_overrides=True"
        )
    if not hasattr(model, "campaign_id"):
        raise ValueError(
            f"Model {model.__name__} has no campaign_id column; "
            "include_campaign_overrides requires it."
        )

    from sqlalchemy import or_
    _default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, platform
    )
    if not override_campaigns:
        # No overrides for this facility on this platform — fall back to
        # the simple facility_id filter.
        return query.filter(model.facility_id == facility_id)
    return query.filter(
        or_(
            model.facility_id == facility_id,
            model.campaign_id.in_(override_campaigns),
        )
    )


def apply_facility_scope(query: Query, model, ctx) -> Query:
    """Scope a query using a FacilityContext, honoring all three modes.

    Convenience wrapper over ``apply_facility_filter`` for the common case
    where the caller has a resolved ``FacilityContext`` and wants the right
    behavior for SINGLE / MY-FACILITIES / WHOLE-ORG without branching:

      - ctx.facility_id set        → WHERE facility_id = ctx.facility_id
      - ctx.facility_ids set       → WHERE facility_id IN ctx.facility_ids
      - both None (or ctx None)    → no filter (whole org)

    Use this in facility-aware read paths (Pulse, Analyst, dashboards) so the
    "All my facilities" aggregate works without per-call-site logic.
    """
    if ctx is None:
        return query
    return apply_facility_filter(
        query,
        model,
        getattr(ctx, "facility_id", None),
        facility_ids=getattr(ctx, "facility_ids", None),
    )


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
