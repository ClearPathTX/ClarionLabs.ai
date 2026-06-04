from typing import TYPE_CHECKING, List, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session, Query

from sqlalchemy import or_

from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, OrganizationMember, FacilityRepAssignmentDB
from app.models.crm_models import CRMLead, CRMContact
from app.core.tenant import (
    TenantContext,
    get_tenant_context,
    org_query,
    apply_org_filter,
    apply_facility_filter as apply_facility_id_filter_core,
)

if TYPE_CHECKING:
    from app.core.facility_context import FacilityContext  # pragma: no cover

security = HTTPBearer(auto_error=False)


async def get_user_or_api_key(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_db)
) -> Optional[User]:
    """
    Accept either JWT token (for user auth) or API key (legacy).
    Returns User object if JWT is valid, None if API key is used.
    """
    if credentials:
        try:
            # Try JWT authentication - use app_db for user lookup
            user = await get_current_user(request=request, credentials=credentials, db=app_db)
            return user
        except:
            # If JWT fails, try API key
            pass

    # Fall back to API key authentication
    try:
        await get_api_key(credentials.credentials if credentials else None)
        return None  # API key auth - no user restrictions
    except:
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_org_id_for_user(user: Optional[User], db: Session) -> Optional[str]:
    """
    Resolve organization_id for a CRM user.
    Returns None for API-key auth (no org filtering).

    NOTE: This queries the main DB (clarion_postgres) because
    organizations and organization_members live there.

    Filters by status='active' — a user who was removed from an org must
    not have that org's data resolve as their "primary" tenant. Without
    this filter, .first() is non-deterministic across the user's full
    membership history (incl. removed/disabled ones), and deep-links from
    notification emails were 404'ing for cross-tenant users because the
    helper returned a stale removed-membership org.
    """
    if user is None:
        return None
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id,
        OrganizationMember.status == "active",
    ).first()
    if member:
        return member.organization_id
    return None


# =========================================================================
# Facility-Scoped Access Control
# =========================================================================
# Mirrors the pattern in power_dialer_leads_api.py (lines 49-65).
# Non-admin users only see leads from their assigned facilities.

def is_admin_user(user: Optional[User], db: Optional[Session] = None) -> bool:
    """Check if user has unrestricted facility access.

    Returns True for:
      - API-key auth (user=None): no restrictions.
      - Platform staff: user.is_superuser or user.role == 'clearpath_employee'.
      - Org owners / admins: organization_members.role IN ('owner', 'admin')
        for ANY active org membership the user holds, when ``db`` is provided.

    All other org-membership roles (rep_admin, rep, viewer, biller, etc.)
    remain scoped to their facility_rep_assignments.

    2026-05-29 bug fix: previously this function only checked the
    user.role column on the users table ('clearpath_employee') and missed
    the org-membership admin/owner role entirely. Result: Flagler's
    `onboarding@flagler.com` was an `admin` in organization_members but
    had no facility_rep_assignments — the leads list silently filtered
    every facility-tagged row out of their view (10,616 Flagler-tagged
    leads hidden), making it look like search was broken (e.g. "Major
    Jackson III" returned 0 even though the row existed).

    The ``db`` parameter is optional for backward compatibility — callers
    that don't have a session in scope skip the membership lookup and
    fall back to the platform-staff check. Existing callers
    (apply_facility_filter, check_facility_access) both have a session
    and are updated to pass it through.
    """
    if user is None:
        return True  # API-key auth — no restrictions
    if user.is_superuser or user.role == "clearpath_employee":
        return True
    if db is None:
        return False
    # Org-membership admin check. A user belongs to at most one active org
    # in practice (multi-org membership is rare), but we OR across all
    # active memberships to be safe.
    has_admin_membership = (
        db.query(OrganizationMember.id)
        .filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == "active",
            OrganizationMember.role.in_(("owner", "admin")),
        )
        .first()
        is not None
    )
    return has_admin_membership


def get_rep_facility_names(rep_id: int, db: Session) -> List[str]:
    """Return active facility-name assignments for a rep."""
    rows = db.query(FacilityRepAssignmentDB.facility_name).filter(
        FacilityRepAssignmentDB.rep_id == rep_id,
        FacilityRepAssignmentDB.is_active == True,
    ).all()
    return [r.facility_name for r in rows]


def apply_facility_filter(query, user: Optional[User], db: Session, model_cls=None):
    """Apply facility scoping to a SQLAlchemy query.

    Admins / API-key auth: query unchanged.
    Non-admin users: filtered to their assigned facilities + unassigned
    leads (facility_name IS NULL) which are visible to everyone in the org.
    Users with no facility assignments: see only unassigned leads.
    """
    if is_admin_user(user, db):
        return query
    if model_cls is None:
        model_cls = CRMLead
    facilities = get_rep_facility_names(user.id, db)
    if not facilities:
        # No assignments — only see unassigned leads
        return query.filter(model_cls.facility_name.is_(None))
    # Assigned facilities + unassigned leads
    return query.filter(
        or_(model_cls.facility_name.in_(facilities), model_cls.facility_name.is_(None))
    )


def check_facility_access(user: Optional[User], lead, db: Session):
    """Raise 403 if a non-admin user accesses a lead outside their facilities."""
    if is_admin_user(user, db):
        return
    facilities = get_rep_facility_names(user.id, db)
    if lead.facility_name and lead.facility_name not in facilities:
        raise HTTPException(status_code=403, detail="Access denied")


def get_lead_or_403(
    lead_id: int,
    org_id: Optional[str],
    crm_db: Session,
    *,
    exclude_deleted: bool = False,
) -> CRMLead:
    """Fetch a lead from CRM DB, enforcing org isolation. Raises 404 if not found, 403 if cross-org.

    Always raise 403 (not 404) when a lead exists but belongs to another org —
    returning 404 in that case leaks existence on probing.
    """
    query = crm_db.query(CRMLead).filter(CRMLead.id == lead_id)
    if exclude_deleted:
        query = query.filter(
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))
        )
    lead = query.first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    if org_id and lead.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return lead


def get_contact_or_403(
    contact_id: str,
    org_id: Optional[str],
    crm_db: Session,
    *,
    exclude_deleted: bool = True,
) -> CRMContact:
    """Fetch a nurture contact from CRM DB, enforcing org isolation. 404 if absent, 403 if cross-org."""
    query = crm_db.query(CRMContact).filter(CRMContact.id == contact_id)
    if exclude_deleted:
        query = query.filter(
            or_(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None))
        )
    contact = query.first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    if org_id and contact.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return contact


# =========================================================================
# RBAC Permission Checking
# =========================================================================

# Role hierarchy (fallback only). Capability checks are the canonical gate;
# this hierarchy exists so `require_role` calls without a `capability=` arg
# (e.g. /pitch-notes/recent which has no semantic capability) still work.
# `editor` / `viewer` are retained at 0 so any stragglers from before the
# 194 backfill still fail closed instead of crashing on KeyError.
ROLE_HIERARCHY = {
    'owner': 4, 'admin': 3, 'manager': 3,
    'rep': 2, 'member': 2,
    'biller': 1,
    'editor': 0, 'viewer': 0,
}


def get_member_role(user: Optional[User], org_id: Optional[str], app_db: Session) -> str:
    """Get the user's role in the organization. Returns 'rep' as default
    (matches `useCapability.ts` frontend default after the PR 4 backfill)."""
    if not user or not org_id:
        return 'rep'
    member = app_db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id,
        OrganizationMember.organization_id == org_id,
        OrganizationMember.status == 'active',
    ).first()
    return member.role if member else 'rep'


def is_biller_role(user: Optional[User], org_id: Optional[str], app_db: Session) -> bool:
    """Check if the user has the external biller role."""
    return get_member_role(user, org_id, app_db) == 'biller'


def reject_biller(user: Optional[User], org_id: Optional[str], app_db: Session):
    """Raise 403 if user is a biller. Use on non-VOB routes to restrict biller access."""
    if is_biller_role(user, org_id, app_db):
        raise HTTPException(status_code=403, detail="Biller role can only access VOB endpoints")


def require_role(
    user: Optional[User],
    org_id: Optional[str],
    app_db: Session,
    min_role: str = 'rep',
    capability: Optional[str] = None,
):
    """Raise 403 unless the user can perform the action.

    Capability-first: when `capability` is provided, the call passes if the
    per-org / per-group RBAC matrix grants it. Hierarchy fallback: if the
    capability is unset or doesn't grant, the user's org-membership role
    must meet `min_role` on `ROLE_HIERARCHY`. The hierarchy fallback exists
    only so endpoints without a semantically-fitting capability (e.g. a
    role-tiered display gate) still work — new routes should pass
    `capability=` explicitly.
    """
    role = get_member_role(user, org_id, app_db)

    if capability and user and org_id:
        from app.core.capability_gate import effective_capability
        try:
            if effective_capability(
                user_id=user.id,
                org_id=org_id,
                role=role,
                capability_key=capability,
                db=app_db,
            ):
                return
        except Exception:
            # Capability lookup failure must not grant access.
            pass

    if ROLE_HIERARCHY.get(role, 0) >= ROLE_HIERARCHY.get(min_role, 0):
        return

    raise HTTPException(status_code=403, detail=f"Requires {min_role} role or higher")


async def get_optional_facility_context(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
):
    """Dependency that returns ``FacilityContext`` for JWT auth and ``None``
    for API-key / unauthenticated paths.

    Why: CRM endpoints use bimodal auth (``get_user_or_api_key`` — JWT or
    API key). API-key callers can't supply ``X-Facility-Id`` and we don't
    want to break them. JWT callers get the resolved context; API-key
    callers see an unscoped query (the legacy rep-based helper still
    enforces facility_name scoping for non-admin reps).

    Explicit 403s from ``get_facility_context`` (e.g. JWT user supplied a
    bogus ``X-Facility-Id``) propagate so the request still fails closed.
    Other exceptions (network, DB unavailable, etc.) are downgraded to
    None — the request continues with unscoped facility filtering.

    Epic 12 kill switch: when ``CRM_FACILITY_SCOPING_ENABLED`` is False (the
    default), this returns None unconditionally. Returning None makes every
    downstream helper (apply_facility_id_scope / check_lead_facility_id_access
    / resolve_write_facility_id) a no-op and never activates the RLS facility
    session var, so the CRM stays org-scoped regardless of the X-Facility-Id
    header / global facility picker. The columns + RLS plumbing stay in place;
    flip the flag to re-enable. The CRM is not yet ready for facility scoping.
    """
    from app.core.config import settings

    if not settings.CRM_FACILITY_SCOPING_ENABLED:
        return None

    # Lazy import to avoid circulars during module load.
    from app.core.facility_context import get_facility_context
    from app.core.tenant import get_tenant_context

    if not credentials:
        return None

    # Try to authenticate as a JWT user. If JWT auth fails, treat as API
    # key (or anonymous) — no facility context.
    try:
        user = await get_current_user(request=request, credentials=credentials, db=db)
    except Exception:
        return None

    try:
        tenant = await get_tenant_context(
            request=request,
            current_user=user,
            db=db,
            x_organization_id=request.headers.get("x-organization-id"),
        )
        ctx = await get_facility_context(
            request=request,
            tenant=tenant,
            db=db,
            x_facility_id=request.headers.get("x-facility-id"),
        )
        return ctx
    except HTTPException:
        # Explicit auth/permission failures bubble up — do not silently downgrade.
        raise
    except Exception:
        return None


# =========================================================================
# Facility-id Scoping (Epic 12 Phase 3.7 — substrate-driven)
# =========================================================================
# These helpers are the Phase-3 layer that scopes CRM queries to the
# resolved facility_id from FacilityContext. Distinct from the legacy
# rep-based ``apply_facility_filter(query, user, db, model_cls)`` helper
# above, which uses ``facility_name`` and rep-assignment tables.
#
# Both layers compose: routes typically call the legacy rep filter for
# backwards compat AND the substrate facility_id filter so behaviour is
# consistent under both the existing rep-assignment system and the new
# facility-context (X-Facility-Id header) system.

def apply_facility_id_scope(
    query: "Query",
    model,
    ctx: Optional["FacilityContext"],
):
    """Scope a query to ``ctx.facility_id`` using the substrate filter.

    Returns the query unchanged when ``ctx`` is None (e.g. API-key auth
    that bypasses facility resolution) or when ``ctx.facility_id`` is
    None (all-facilities mode for org admins).

    Args:
        query: an existing SQLAlchemy Query.
        model: the model class being filtered — must expose ``facility_id``.
        ctx: the resolved FacilityContext, or None for unscoped queries.
    """
    if ctx is None:
        return query
    return apply_facility_id_filter_core(query, model, ctx.facility_id)


def check_lead_facility_id_access(
    lead,
    ctx: Optional["FacilityContext"],
):
    """Raise 403 when ``ctx.facility_id`` doesn't match the lead's facility.

    Used after ``get_lead_or_403`` to enforce the request's facility
    scope on per-lead detail / mutation endpoints. No-op when ctx is
    None (API-key path) or ctx.facility_id is None (all-facilities
    mode).
    """
    if ctx is None or ctx.facility_id is None:
        return
    lead_facility = getattr(lead, "facility_id", None)
    if lead_facility is None:
        # Unassigned leads are visible from any facility; the org-default
        # facility backfill is the migration's responsibility, not the
        # request handler's. Allow through.
        return
    if str(lead_facility) != str(ctx.facility_id):
        raise HTTPException(
            status_code=403,
            detail="Lead does not belong to the current facility",
        )


def resolve_write_facility_id(
    ctx: Optional["FacilityContext"],
    body_facility_id: Optional[str] = None,
) -> Optional[str]:
    """Resolve which facility_id to write for a CREATE/UPDATE.

    Precedence:
      1. If a facility context is set and not all-facilities, use it.
      2. Otherwise, fall back to ``body_facility_id`` if provided.
      3. In all-facilities mode without an explicit body value, raise 400
         — the user must pick a facility for new records.

    Returns the resolved facility_id, or None when no context is present
    (API-key auth bypass).
    """
    if ctx is None:
        # API-key path — caller may pass an explicit body value or leave NULL.
        return body_facility_id
    if ctx.facility_id is not None:
        return ctx.facility_id
    # All-facilities mode — caller must supply facility_id.
    if body_facility_id:
        return body_facility_id
    raise HTTPException(
        status_code=400,
        detail=(
            "facility_id is required for new records when using all-facilities "
            "mode. Pick a specific facility or supply facility_id in the body."
        ),
    )


def require_org_for_writer(user: Optional[User], org_id: Optional[str]):
    """Refuse mutating requests that aren't bound to a specific org.

    Why: API-key auth resolves to ``user=None`` / ``org_id=None`` and would
    sail past per-org RLS filters on writer endpoints (parse-pdf, apply-parsed,
    file upload, etc.). Reader endpoints can be more permissive; writers must
    not. Also catches a logged-in JWT user whose ``organization_members`` row
    is missing or inactive.
    """
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="API-key auth is not allowed on this endpoint — use a user JWT",
        )
    if not org_id:
        raise HTTPException(
            status_code=403,
            detail="No active organization membership for this user",
        )
