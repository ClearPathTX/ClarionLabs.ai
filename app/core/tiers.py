"""
Clarion Subscription Tier Catalog.

Single source of truth for the three self-serve tiers + Enterprise.

  Pro       — single-location boutique (6-30 beds). $1,500/mo.
              250 VOB checks/mo, 1M Analyst tokens/mo.
  Business  — mid-size or multi-loc boutique (30-100 beds). $3,500/mo.
              1,000 VOB checks/mo, 5M Analyst tokens/mo.
  Operator  — large or multi-location group (100+ beds). $10,000/mo.
              3,000 VOB checks/mo, 20M Analyst tokens/mo.
  Enterprise — Custom contract. Anything that doesn't fit the above:
               CRM add-on, custom integrations, dedicated CSM, SLA.

Plus one synthetic value used only for grandfathered customers:

  Legacy Operator — pre-launch customers backfilled to Operator's feature
                    set at no charge. `Organization.is_legacy = True` is
                    the marker; their `subscription_tier` is still
                    `operator` so feature checks Just Work.

Why a code module rather than a DB table:
  - Prices change quarterly at most; a table would add an admin surface
    for one row, which isn't worth the complexity.
  - The frontend pricing page reads the same numbers; sharing a TS file
    by transpiling Python isn't feasible, so we duplicate the constants
    in a small frontend module that's kept in sync by code review.
  - Stripe Products/Prices will be created from these constants by a
    one-off script when the Stripe account is ready — see
    scripts/stripe_setup.py (TBD).

Overage rates are charged via Stripe's metered billing when the org
exceeds its included cap. Pricing here is in cents (the unit Stripe
expects) to avoid float drift.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Literal


TierKey = Literal["pro", "business", "operator", "enterprise"]

# Sentinel for "unlimited" facility allotments. Picked over `math.inf` so the
# value stays an int and round-trips cleanly through Pydantic / JSON without
# becoming `Infinity` (which most clients reject).
UNLIMITED_FACILITIES = sys.maxsize


@dataclass(frozen=True)
class Tier:
    """One row in the catalog. All fields are stable enough to live in code."""
    key: TierKey
    name: str                       # Customer-facing display name
    tagline: str                    # One-line "for who" copy
    monthly_price_cents: int        # 0 for Enterprise (contact sales)
    annual_price_cents: int         # ~17% off the monthly × 12 calculation
    vob_checks_included: int        # Per billing period
    analyst_tokens_included: int    # Per billing period
    facilities_included: int        # Free facility allotment (Epic 12 Phase 6)
    per_extra_facility_cents: int   # Monthly overage charge above the free allotment
    is_self_serve: bool             # False = "Contact sales" CTA
    # Marketing bullets — kept short, used on the pricing page comparison
    # table. Order matters: first bullet is the headline value prop.
    features: tuple[str, ...]


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

PRO = Tier(
    key="pro",
    name="Pro",
    tagline="For single-location boutique facilities (6-30 beds).",
    monthly_price_cents=150_000,             # $1,500.00
    annual_price_cents=1_500_000,            # $15,000.00 — 16.67% off ($1,500×12=$18,000)
    vob_checks_included=250,
    analyst_tokens_included=1_000_000,
    facilities_included=1,                   # Single-location tier — extra facilities billed per-month
    per_extra_facility_cents=25_000,         # $250.00 / extra facility / month
    is_self_serve=True,
    features=(
        "Google Ads, Meta Ads, GA4 + CTM dashboards",
        "AI Analyst & SynthReport",
        "Pulse + anomaly detection",
        "250 VOB checks / month included",
        "1M Analyst tokens / month included",
        "Unlimited seats",
        "Email support",
    ),
)

BUSINESS = Tier(
    key="business",
    name="Business",
    tagline="For mid-size operators (30-100 beds) running real ad spend.",
    monthly_price_cents=350_000,             # $3,500.00
    annual_price_cents=3_500_000,            # $35,000.00 — 16.67% off
    vob_checks_included=1_000,
    analyst_tokens_included=5_000_000,
    facilities_included=3,                   # Mid-size operators typically run 2-3 locations
    per_extra_facility_cents=25_000,         # $250.00 / extra facility / month — flat across tiers
    is_self_serve=True,
    features=(
        "Everything in Pro",
        "1,000 VOB checks / month included",
        "5M Analyst tokens / month included",
        "SSO (SAML / OIDC)",
        "Audit log access",
        "Priority support (Slack channel)",
        "Onboarding session",
    ),
)

OPERATOR = Tier(
    key="operator",
    name="Operator",
    tagline="For multi-location operators (100+ beds) with daily team usage.",
    monthly_price_cents=1_000_000,           # $10,000.00
    annual_price_cents=10_000_000,           # $100,000.00 — 16.67% off
    vob_checks_included=3_000,
    analyst_tokens_included=20_000_000,
    facilities_included=10,                  # Large groups — generous bucket before per-facility billing
    per_extra_facility_cents=25_000,         # $250.00 / extra facility / month
    is_self_serve=True,
    features=(
        "Everything in Business",
        "3,000 VOB checks / month included",
        "20M Analyst tokens / month included",
        "Multi-location aggregation in Mission Control",
        "Per-location SynthReport drill-down",
        "Quarterly business review",
    ),
)

ENTERPRISE = Tier(
    key="enterprise",
    name="Enterprise",
    tagline="Custom contracts for parent orgs + special integrations.",
    monthly_price_cents=0,
    annual_price_cents=0,
    # Operator-level caps are the baseline; real numbers negotiated in the
    # contract. Keeping non-zero defaults here is a guardrail so an
    # Enterprise org never hits a stricter cap than Operator by accident.
    vob_checks_included=3_000,
    analyst_tokens_included=20_000_000,
    facilities_included=UNLIMITED_FACILITIES,  # Custom contract — no cap enforced
    per_extra_facility_cents=0,                # Pricing negotiated, not metered
    is_self_serve=False,
    features=(
        "Everything in Operator",
        "Clarion CRM (early access)",
        "Custom Salesforce / EHR integrations",
        "Dedicated CSM",
        "Custom SLA",
        "Custom data residency",
    ),
)


CATALOG: tuple[Tier, ...] = (PRO, BUSINESS, OPERATOR, ENTERPRISE)
TIERS: dict[TierKey, Tier] = {t.key: t for t in CATALOG}


# ---------------------------------------------------------------------------
# Overage rates (Stripe metered billing)
# ---------------------------------------------------------------------------

# Charged per check beyond the included VOB cap. ~$0.30 estimated Stedi
# COGS leaves healthy margin. Reviewed quarterly.
VOB_OVERAGE_PRICE_CENTS = 100  # $1.00 per check

# Charged per million tokens beyond the included Analyst cap. Anthropic
# claude-sonnet-4 blended cost ~$5.40/M; $25/M is ~4.5x markup, in line
# with typical AI-feature pricing.
ANALYST_TOKEN_OVERAGE_PRICE_CENTS_PER_MILLION = 2_500  # $25.00 per 1M tokens


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_tier(key: str) -> Tier:
    """Look up a tier by its key. Raises KeyError on unknown values so
    callers fail loudly when migrating off legacy tier strings."""
    return TIERS[key]  # type: ignore[index]


def get_tier_or_default(key: str | None, default: TierKey = "pro") -> Tier:
    """Look up a tier by key, falling back when the value is missing or
    matches a pre-launch legacy string (e.g. `internal`, `free`,
    `professional`). Used during the gradual migration off the old tier
    enum until migration 196 backfills everyone.

    The `internal` legacy value maps to Enterprise — internal orgs predate
    the tier catalog and have always had unrestricted feature access; the
    Phase 6 facility cap would otherwise lock them in at Pro's 1-facility
    cap and surprise the team that builds against them.
    """
    if key in TIERS:
        return TIERS[key]  # type: ignore[index]
    if key == "internal":
        return ENTERPRISE
    return TIERS[default]


def included_vob_for(tier_key: str) -> int:
    """VOB cap for an org's tier, with a conservative fallback to Pro."""
    return get_tier_or_default(tier_key).vob_checks_included


def included_tokens_for(tier_key: str) -> int:
    """Analyst-token cap for an org's tier, with a conservative fallback to Pro."""
    return get_tier_or_default(tier_key).analyst_tokens_included


def included_facilities_for(tier_key: str) -> int:
    """Free facility allotment for an org's tier, with a conservative fallback to Pro.

    Enterprise returns `UNLIMITED_FACILITIES`. Callers comparing against this
    sentinel should use `is_unlimited_facilities()` rather than `>=` math.
    """
    return get_tier_or_default(tier_key).facilities_included


def facility_overage_price_cents(tier_key: str) -> int:
    """Per-extra-facility monthly charge for an org's tier."""
    return get_tier_or_default(tier_key).per_extra_facility_cents


def is_unlimited_facilities(included: int) -> bool:
    """True when `included` is the unlimited-facilities sentinel (Enterprise)."""
    return included >= UNLIMITED_FACILITIES


__all__ = [
    "ANALYST_TOKEN_OVERAGE_PRICE_CENTS_PER_MILLION",
    "BUSINESS",
    "CATALOG",
    "ENTERPRISE",
    "OPERATOR",
    "PRO",
    "Tier",
    "TierKey",
    "TIERS",
    "UNLIMITED_FACILITIES",
    "VOB_OVERAGE_PRICE_CENTS",
    "facility_overage_price_cents",
    "get_tier",
    "get_tier_or_default",
    "included_facilities_for",
    "included_tokens_for",
    "included_vob_for",
    "is_unlimited_facilities",
]
