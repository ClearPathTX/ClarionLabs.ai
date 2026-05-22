"""Facility tier service (Epic 12 Phase 6).

Single source of truth for per-facility tier math:

  - How many free facilities does this org's tier include?
  - Has a sales override raised that cap?
  - How many active facilities does the org currently have?
  - What does the org owe in extra-facility overage this month?
  - Can the org add one more facility, or have they hit the cap?

The pure tier catalog lives in `app/core/tiers.py`; everything that needs a
DB session or an `Organization` row lives here so `tiers.py` stays
framework-free.

Used by:
  - `app/routes/saas_facilities_api.create_facility`     (enforcement)
  - `app/routes/saas_billing_api.get_subscription_status` (Billing UI)
  - `app/routes/saas_billing_api.get_billing_plans`       (Billing UI)
  - `app/routes/admin_meta_transfer_api`                  (sales override)
"""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.core.tiers import (
    UNLIMITED_FACILITIES,
    facility_overage_price_cents,
    get_tier_or_default,
    included_facilities_for,
    is_unlimited_facilities,
)
from app.models.sqlalchemy_models import Facility


def get_facility_cap(org) -> Optional[int]:
    """Effective facility cap for an org.

    Returns `None` when the org is uncapped (Enterprise or an override set
    to the unlimited sentinel). The override always wins over the tier
    default, including when it is more restrictive.
    """
    override = getattr(org, "facility_cap_override", None)
    if override is not None:
        if is_unlimited_facilities(int(override)):
            return None
        return int(override)

    tier_included = included_facilities_for(org.subscription_tier)
    if is_unlimited_facilities(tier_included):
        return None
    return tier_included


def get_facility_count(db: Session, org_id: str) -> int:
    """Count of *billable* facilities for an org.

    Billable = active and not archived. A facility that was created, used,
    and later archived no longer counts against the cap.
    """
    return (
        db.query(Facility)
        .filter(
            and_(
                Facility.organization_id == org_id,
                Facility.is_active == True,  # noqa: E712 — SQLAlchemy expr
                Facility.archived_at.is_(None),
            )
        )
        .count()
    )


def get_facility_pricing_snapshot(db: Session, org) -> dict:
    """Compute the per-facility pricing breakdown for the Billing page.

    Shape mirrors `UsageSnapshot` (used/included/overage) plus the dollar
    figures the UI needs to render the line item without doing math.

    `included` is the tier's free allotment (NOT the override). When an
    override raises the cap above the tier's free count, the gap is *not*
    billed — the override doubles as the "no overage" grandfather. The
    `cap` field exposes the effective hard limit so the UI can render
    `used / cap` instead of `used / included` for grandfathered orgs.
    """
    tier = get_tier_or_default(org.subscription_tier)
    used = get_facility_count(db, org.id)
    cap = get_facility_cap(org)
    override_active = getattr(org, "facility_cap_override", None) is not None

    if is_unlimited_facilities(tier.facilities_included):
        # Enterprise — no overage math regardless of count.
        included = tier.facilities_included
        overage = 0
        monthly_extra_cents = 0
    else:
        included = tier.facilities_included
        overage = max(0, used - included)
        if override_active:
            # Grandfathered: override raises the ceiling and waives the
            # per-facility overage. The customer is on a custom price.
            monthly_extra_cents = 0
        else:
            monthly_extra_cents = overage * tier.per_extra_facility_cents

    monthly_total_cents = tier.monthly_price_cents + monthly_extra_cents

    return {
        "tier_key": tier.key,
        "included": included,
        "used": used,
        "overage": overage,
        "monthly_extra_cents": monthly_extra_cents,
        "monthly_total_cents": monthly_total_cents,
        "cap": cap,                           # None = unlimited
        "override_active": override_active,
        "per_extra_facility_cents": tier.per_extra_facility_cents,
    }


def check_can_add_facility(db: Session, org) -> None:
    """Raise HTTPException(402) when the org has hit its facility cap.

    402 (Payment Required) mirrors the access-tier write-lock pattern in
    `app/core/access.py` so the frontend's existing 402 handler can route
    the upgrade modal. The detail body carries the data the UI needs to
    render the upgrade copy without a follow-up `/saas/billing/plans` round-trip.
    """
    cap = get_facility_cap(org)
    if cap is None:
        return  # Unlimited — Enterprise or override=unlimited

    current = get_facility_count(db, org.id)
    if current < cap:
        return

    tier = get_tier_or_default(org.subscription_tier)
    raise HTTPException(
        status_code=402,
        detail={
            "error": "facility_cap_exceeded",
            "tier": tier.key,
            "tier_name": tier.name,
            "cap": cap,
            "current": current,
            "per_extra_facility_cents": facility_overage_price_cents(org.subscription_tier),
            # Upgrade hint — frontend uses this to deep-link to the right tier
            # on the Pricing page. None when there is no higher tier to suggest.
            # Use the resolved tier key (`tier.key`) rather than the raw
            # `org.subscription_tier`, otherwise legacy values like
            # 'professional' miss the ladder lookup and return None.
            "upgrade_path": _suggest_upgrade_tier(tier.key),
        },
    )


def _suggest_upgrade_tier(current_tier_key: str) -> Optional[str]:
    """The next tier that would give the customer more headroom.

    Pro→Business, Business→Operator, Operator→Enterprise (contact sales).
    Returns None when already at Enterprise.
    """
    ladder = {"pro": "business", "business": "operator", "operator": "enterprise"}
    return ladder.get(current_tier_key)


__all__ = [
    "check_can_add_facility",
    "get_facility_cap",
    "get_facility_count",
    "get_facility_pricing_snapshot",
]
