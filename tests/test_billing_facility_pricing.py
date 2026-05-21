"""Tests for the facility-pricing surface on the billing endpoints (Epic 12
Phase 6).

The billing API drags in Stripe, Redis, and rate-limiting services that
aren't wired into the shared SQLite test app. Rather than register them
just for these checks, we exercise the new behavior by calling the helper
that powers the response (`get_facility_pricing_snapshot`) and asserting
the `/plans` catalog directly from `app.core.tiers`. The route wiring
itself is covered by manual smoke tests in the plan file.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace

from app.core.tiers import (
    BUSINESS,
    CATALOG,
    ENTERPRISE,
    OPERATOR,
    PRO,
    UNLIMITED_FACILITIES,
    is_unlimited_facilities,
)
from app.models.sqlalchemy_models import Facility
from app.services.facility_tier_service import get_facility_pricing_snapshot
from tests.conftest import ORG_A_ID


def _seed_active(db_session, count: int) -> None:
    for i in range(count):
        db_session.add(
            Facility(
                id=str(uuid.uuid4()),
                organization_id=ORG_A_ID,
                name=f"F{i}",
                slug=f"f-{i}",
                is_active=True,
                is_default=(i == 0),
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )
    db_session.commit()


# ---------------------------------------------------------------------------
# /plans catalog shape (Epic 12 Phase 6 fields)
# ---------------------------------------------------------------------------


def test_plans_catalog_exposes_facility_fields():
    """Every plan in the catalog must expose facilities_included and
    per_extra_facility_cents — the frontend BillingPlan interface
    contract."""
    for tier in CATALOG:
        assert isinstance(tier.facilities_included, int)
        assert tier.facilities_included >= 0
        assert isinstance(tier.per_extra_facility_cents, int)
        assert tier.per_extra_facility_cents >= 0


def test_plans_catalog_facility_caps_per_tier():
    """Locked-in pricing decision from the Phase 6 plan."""
    assert PRO.facilities_included == 1
    assert BUSINESS.facilities_included == 3
    assert OPERATOR.facilities_included == 10
    assert is_unlimited_facilities(ENTERPRISE.facilities_included)


def test_plans_catalog_flat_overage_price():
    """Per-extra-facility price is flat across self-serve tiers."""
    assert PRO.per_extra_facility_cents == 25_000
    assert BUSINESS.per_extra_facility_cents == 25_000
    assert OPERATOR.per_extra_facility_cents == 25_000
    # Enterprise is custom contract — no metered overage.
    assert ENTERPRISE.per_extra_facility_cents == 0


# ---------------------------------------------------------------------------
# /subscription snapshot (powered by get_facility_pricing_snapshot)
# ---------------------------------------------------------------------------


def test_subscription_snapshot_pro_at_cap(db_session, seed_orgs):
    """Pro org with 1 facility — Billing page shows 1/1, no overage."""
    _seed_active(db_session, 1)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="pro", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 1
    assert snap["included"] == 1
    assert snap["cap"] == 1
    assert snap["overage"] == 0
    assert snap["monthly_extra_cents"] == 0
    assert snap["monthly_total_cents"] == 150_000


def test_subscription_snapshot_business_two_extras(db_session, seed_orgs):
    """Business org with 5 facilities (2 extras) — $3,500 + $500 = $4,000/mo."""
    _seed_active(db_session, 5)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="business", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 5
    assert snap["included"] == 3
    assert snap["overage"] == 2
    assert snap["monthly_extra_cents"] == 50_000     # 2 × $250
    assert snap["monthly_total_cents"] == 400_000    # $3,500 + $500
    assert snap["per_extra_facility_cents"] == 25_000


def test_subscription_snapshot_enterprise_unlimited(db_session, seed_orgs):
    """Enterprise org with 25 facilities — cap=None, no overage."""
    _seed_active(db_session, 25)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="enterprise", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 25
    assert snap["cap"] is None
    assert snap["overage"] == 0
    assert snap["monthly_extra_cents"] == 0
    # `included` reports the sentinel for Enterprise so the frontend can
    # render "Unlimited" without re-deriving from the tier key.
    assert is_unlimited_facilities(snap["included"])


def test_subscription_snapshot_with_override_no_overage(db_session, seed_orgs):
    """Override raises the ceiling AND waives extra-facility billing —
    the grandfather contract is the customer's flat price."""
    _seed_active(db_session, 4)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="pro", facility_cap_override=10
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 4
    assert snap["cap"] == 10
    assert snap["monthly_extra_cents"] == 0
    assert snap["override_active"] is True
