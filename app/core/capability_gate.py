"""
Capability gate — single entry point for checking org-membership capabilities.

Backend counterpart to `Front_End_UI/.../hooks/useCapability.ts`. Resolves
the effective allow/deny for a (user, org, capability) tuple using the same
precedence the matrix endpoint exposes, plus per-user-group overrides:

  1. `membership.role == 'owner'`              → allow.
  2. Per-user `UserCapabilityOverride`         → explicit grant/deny wins.
  3. Per-group `UserGroupCapabilityOverride`   → deny-overrides-allow.
  4. Per-org `RoleCapability` row              → use stored value.
  5. Fallback to in-code `role_has_capability_default()`.

When a check denies, an audit row is written with action='capability_denied'
so we can detect surprise lockouts and investigate.

Usage in routes:

    from app.core.capability_gate import require_capability

    @router.get("/admin/things", dependencies=[Depends(require_capability("dialer.admin"))])
    async def list_things(...):
        ...

Or fetched into the handler as the resolved TenantContext:

    @router.get("/things")
    async def list_things(
        ctx: TenantContext = Depends(require_capability("crm.lead.view")),
    ):
        ...

Workers and other non-request callers should use `effective_capability()`
directly with an explicit DB session.
"""
from __future__ import annotations

from typing import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.capability_catalog import CAPABILITY_KEYS, role_has_capability_default
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    OrganizationUserGroupMember,
    RoleCapability,
    UserCapabilityOverride,
    UserGroupCapabilityOverride,
)
from app.services.audit_service import log_audit, get_client_ip


def _request_cache(request: Request) -> dict:
    """Per-request capability resolution cache. Built lazily on first read."""
    cache = getattr(request.state, "capability_cache", None)
    if cache is None:
        cache = {}
        request.state.capability_cache = cache
    return cache


def effective_capability(
    *,
    user_id: int,
    org_id: str,
    role: str,
    capability_key: str,
    db: Session,
) -> bool:
    """Resolve the effective allow/deny for a (user, org, role, capability).

    Owner short-circuits to True. Group overrides apply deny-overrides-allow.
    Falls back to per-org RoleCapability row, then in-code ROLE_DEFAULTS.

    Callable from workers / non-FastAPI contexts; FastAPI routes should
    prefer `require_capability()` so the result is cached on the request
    and the deny path is audited.
    """
    if role == "owner":
        return True
    if capability_key not in CAPABILITY_KEYS:
        # Unknown capability — fail closed. A typo in the key should not
        # silently grant access.
        return False

    # Per-user override: highest-precedence layer below owner. An explicit
    # grant/deny on the individual wins over group, role, and default — this
    # is the "edit this person's permissions directly" mechanism.
    user_override = (
        db.query(UserCapabilityOverride.allowed)
        .filter(
            UserCapabilityOverride.organization_id == org_id,
            UserCapabilityOverride.user_id == user_id,
            UserCapabilityOverride.capability_key == capability_key,
        )
        .first()
    )
    if user_override is not None:
        return bool(user_override.allowed)

    return baseline_capability(
        user_id=user_id,
        org_id=org_id,
        role=role,
        capability_key=capability_key,
        db=db,
    )


def baseline_capability(
    *,
    user_id: int,
    org_id: str,
    role: str,
    capability_key: str,
    db: Session,
) -> bool:
    """Resolve a capability IGNORING any per-user override.

    This is the group → per-org role → in-code default chain — i.e. what the
    user would get from their role and group memberships alone. The Team UI
    uses it to show the "Default" baseline a per-user override departs from.
    """
    if role == "owner":
        return True
    if capability_key not in CAPABILITY_KEYS:
        return False

    # Per-group overrides: deny wins over allow.
    overrides = (
        db.query(UserGroupCapabilityOverride.allowed)
        .join(
            OrganizationUserGroupMember,
            OrganizationUserGroupMember.group_id == UserGroupCapabilityOverride.user_group_id,
        )
        .filter(
            UserGroupCapabilityOverride.organization_id == org_id,
            UserGroupCapabilityOverride.capability_key == capability_key,
            OrganizationUserGroupMember.user_id == user_id,
            OrganizationUserGroupMember.organization_id == org_id,
        )
        .all()
    )
    if overrides:
        if any(o.allowed is False for o in overrides):
            return False
        if any(o.allowed is True for o in overrides):
            return True

    # Per-org role override.
    row = (
        db.query(RoleCapability.allowed)
        .filter(
            RoleCapability.organization_id == org_id,
            RoleCapability.role == role,
            RoleCapability.capability_key == capability_key,
        )
        .first()
    )
    if row is not None:
        return bool(row.allowed)

    return role_has_capability_default(role, capability_key)


def require_capability(capability_key: str) -> Callable[..., TenantContext]:
    """FastAPI dependency factory: 403 unless the caller has the capability.

    Returns the resolved `TenantContext` so handlers can chain it without a
    second `Depends(get_tenant_context)` call.
    """

    if capability_key not in CAPABILITY_KEYS:
        raise ValueError(
            f"require_capability: unknown capability '{capability_key}' "
            f"(must be in app/core/capability_catalog.CAPABILITIES)"
        )

    async def _dep(
        request: Request,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
    ) -> TenantContext:
        cache = _request_cache(request)
        cache_key = (ctx.org_id, ctx.user.id, ctx.membership.role, capability_key)
        if cache_key in cache:
            allowed = cache[cache_key]
        else:
            allowed = effective_capability(
                user_id=ctx.user.id,
                org_id=ctx.org_id,
                role=ctx.membership.role,
                capability_key=capability_key,
                db=db,
            )
            cache[cache_key] = allowed

        if not allowed:
            log_audit(
                db,
                ctx.org_id,
                ctx.user.id,
                action="capability_denied",
                resource_type="capability",
                resource_id=capability_key,
                ip_address=get_client_ip(request),
                changes={"role": ctx.membership.role},
            )
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "missing_capability",
                    "capability": capability_key,
                    "role": ctx.membership.role,
                },
            )

        return ctx

    return _dep
