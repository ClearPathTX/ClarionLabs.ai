"""
Feature Gating Module

Provides FastAPI dependencies for:
- Feature-level access control (tier features + add-on modules)
- Admin role enforcement
"""
from fastapi import Depends, HTTPException

from app.core.config import settings
from app.core.tenant import TenantContext, get_tenant_context


def require_feature(feature_name: str):
    """
    FastAPI dependency factory for feature gating.

    Checks the org's subscription tier features list and active add-ons.
    Internal orgs ("all" in features) bypass all checks.

    Usage:
        @router.get("/ben/check", dependencies=[Depends(require_feature("ben"))])
        async def check_eligibility(...): ...
    """
    async def _check(ctx: TenantContext = Depends(get_tenant_context)):
        tier = ctx.organization.subscription_tier
        tier_config = settings.SUBSCRIPTION_TIERS.get(tier, settings.SUBSCRIPTION_TIERS.get("free", {}))
        allowed_features = tier_config.get("features", [])

        # Internal orgs get everything
        if "all" in allowed_features:
            return ctx

        # Check tier features
        if feature_name in allowed_features:
            return ctx

        # Check add-on modules
        add_ons = ctx.organization.add_ons or {}
        for module_key, module_config in settings.ADD_ON_MODULES.items():
            if module_config.get("feature") == feature_name and add_ons.get(module_key, False):
                return ctx

        # Determine if this is an add-on feature or a tier feature
        is_add_on = any(
            m.get("feature") == feature_name
            for m in settings.ADD_ON_MODULES.values()
        )

        raise HTTPException(
            status_code=403,
            detail={
                "message": f"Feature '{feature_name}' is not available on your current plan",
                "upgrade_type": "add_on" if is_add_on else "subscription",
                "feature": feature_name,
            }
        )
    return _check


async def require_admin_role(ctx: TenantContext = Depends(get_tenant_context)):
    """
    Require the current user to be an owner or admin of the organization.

    Usage:
        @router.put("/admin/settings", dependencies=[Depends(require_admin_role)])
        async def update_settings(...): ...
    """
    if ctx.membership.role not in ('owner', 'admin'):
        raise HTTPException(
            status_code=403,
            detail="This action requires admin or owner role"
        )
    return ctx


async def require_member_role(ctx: TenantContext = Depends(get_tenant_context)):
    """
    Require at least member-level access (blocks viewer-only users).

    Viewers are read-only and cannot perform mutations (CRM edits, dialer
    actions, AI queries, etc.).

    Usage:
        @router.post("/crm/leads", dependencies=[Depends(require_member_role)])
        async def create_lead(...): ...
    """
    if ctx.membership.role == 'viewer':
        raise HTTPException(
            status_code=403,
            detail="This action requires member access. Your account has view-only permissions."
        )
    return ctx


def get_available_features(org) -> list:
    """
    Return all features available to an organization (tier + add-ons).

    Used by the /saas/features endpoint.
    """
    tier = org.subscription_tier
    tier_config = settings.SUBSCRIPTION_TIERS.get(tier, settings.SUBSCRIPTION_TIERS.get("free", {}))
    tier_features = tier_config.get("features", [])

    if "all" in tier_features:
        features = list(settings.SUBSCRIPTION_TIERS.get("standard", {}).get("features", []))
        features.extend(m["feature"] for m in settings.ADD_ON_MODULES.values())
        return features

    features = list(tier_features)
    add_ons = org.add_ons or {}
    for module_key, module_config in settings.ADD_ON_MODULES.items():
        if add_ons.get(module_key, False):
            features.append(module_config["feature"])

    return features
