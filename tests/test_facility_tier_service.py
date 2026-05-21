"""Unit tests for app.services.facility_tier_service (Epic 12 Phase 6).

Exercises the pure-math layer that feeds the create_facility gate, the
Billing page, and the admin override endpoint.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.sqlalchemy_models import Facility
from app.services.facility_tier_service import (
    check_can_add_facility,
    get_facility_cap,
    get_facility_count,
    get_facility_pricing_snapshot,
)
from tests.conftest import ORG_A_ID


def _seed_facilities(db_session, org_id: str, count: int) -> list[Facility]:
    """Insert `count` active facilities for `org_id`. First one is default."""
    rows: list[Facility] = []
    for i in range(count):
        fac = Facility(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            name=f"Facility {i}",
            slug=f"facility-{i}",
            is_active=True,
            is_default=(i == 0),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db_session.add(fac)
        rows.append(fac)
    db_session.commit()
    return rows


# ---------------------------------------------------------------------------
# get_facility_cap
# ---------------------------------------------------------------------------


def test_get_facility_cap_returns_tier_default_when_no_override():
    org = SimpleNamespace(subscription_tier="pro", facility_cap_override=None)
    assert get_facility_cap(org) == 1


def test_get_facility_cap_returns_override_when_set():
    org = SimpleNamespace(subscription_tier="pro", facility_cap_override=25)
    assert get_facility_cap(org) == 25


def test_get_facility_cap_override_can_be_lower_than_tier():
    # Override always wins, even when more restrictive — useful for testing /
    # demo orgs that should be capped at 0.
    org = SimpleNamespace(subscription_tier="operator", facility_cap_override=2)
    assert get_facility_cap(org) == 2


def test_get_facility_cap_enterprise_is_unlimited():
    org = SimpleNamespace(subscription_tier="enterprise", facility_cap_override=None)
    assert get_facility_cap(org) is None


def test_get_facility_cap_business_tier():
    org = SimpleNamespace(subscription_tier="business", facility_cap_override=None)
    assert get_facility_cap(org) == 3


def test_get_facility_cap_operator_tier():
    org = SimpleNamespace(subscription_tier="operator", facility_cap_override=None)
    assert get_facility_cap(org) == 10


# ---------------------------------------------------------------------------
# get_facility_count
# ---------------------------------------------------------------------------


def test_get_facility_count_excludes_archived(db_session, seed_orgs):
    facs = _seed_facilities(db_session, ORG_A_ID, 3)
    # Archive one — should drop out of the count.
    facs[1].archived_at = datetime.utcnow()
    facs[1].is_active = False
    db_session.commit()
    assert get_facility_count(db_session, ORG_A_ID) == 2


def test_get_facility_count_zero_for_empty_org(db_session, seed_orgs):
    assert get_facility_count(db_session, ORG_A_ID) == 0


# ---------------------------------------------------------------------------
# get_facility_pricing_snapshot — math
# ---------------------------------------------------------------------------


def test_snapshot_pro_no_overage(db_session, seed_orgs):
    _seed_facilities(db_session, ORG_A_ID, 1)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="pro", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 1
    assert snap["included"] == 1
    assert snap["overage"] == 0
    assert snap["monthly_extra_cents"] == 0
    assert snap["monthly_total_cents"] == 150_000   # $1,500 Pro
    assert snap["cap"] == 1
    assert snap["override_active"] is False


def test_snapshot_business_at_cap_no_overage(db_session, seed_orgs):
    _seed_facilities(db_session, ORG_A_ID, 3)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="business", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 3
    assert snap["included"] == 3
    assert snap["overage"] == 0
    assert snap["monthly_extra_cents"] == 0
    assert snap["monthly_total_cents"] == 350_000   # $3,500 Business


def test_snapshot_operator_with_one_extra(db_session, seed_orgs):
    # Operator includes 10 facilities; one extra triggers $250 overage.
    _seed_facilities(db_session, ORG_A_ID, 11)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="operator", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 11
    assert snap["included"] == 10
    assert snap["overage"] == 1
    assert snap["monthly_extra_cents"] == 25_000   # $250
    assert snap["monthly_total_cents"] == 1_025_000  # $10,000 + $250


def test_snapshot_override_waives_overage(db_session, seed_orgs):
    # Sales gave a Pro customer a 5-facility cap as part of a grandfather
    # deal. The override doubles as "no overage charge".
    _seed_facilities(db_session, ORG_A_ID, 4)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="pro", facility_cap_override=5
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 4
    assert snap["included"] == 1            # tier default
    assert snap["overage"] == 3             # 4 - 1
    assert snap["monthly_extra_cents"] == 0  # waived by override
    assert snap["monthly_total_cents"] == 150_000  # Pro base only
    assert snap["cap"] == 5
    assert snap["override_active"] is True


def test_snapshot_enterprise_unlimited(db_session, seed_orgs):
    _seed_facilities(db_session, ORG_A_ID, 25)
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="enterprise", facility_cap_override=None
    )
    snap = get_facility_pricing_snapshot(db_session, org)
    assert snap["used"] == 25
    assert snap["overage"] == 0
    assert snap["monthly_extra_cents"] == 0
    assert snap["cap"] is None


# ---------------------------------------------------------------------------
# check_can_add_facility — enforcement
# ---------------------------------------------------------------------------


def test_check_can_add_under_cap_passes(db_session, seed_orgs):
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="business", facility_cap_override=None
    )
    _seed_facilities(db_session, ORG_A_ID, 2)
    # Should not raise (cap=3, used=2).
    check_can_add_facility(db_session, org)


def test_check_can_add_at_cap_raises_402(db_session, seed_orgs):
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="pro", facility_cap_override=None
    )
    _seed_facilities(db_session, ORG_A_ID, 1)
    with pytest.raises(HTTPException) as exc:
        check_can_add_facility(db_session, org)
    assert exc.value.status_code == 402
    detail = exc.value.detail
    assert detail["error"] == "facility_cap_exceeded"
    assert detail["tier"] == "pro"
    assert detail["cap"] == 1
    assert detail["current"] == 1
    assert detail["upgrade_path"] == "business"


def test_check_can_add_override_allows_through(db_session, seed_orgs):
    # Pro org with a 5-cap override has used 4 of 5 → can still add.
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="pro", facility_cap_override=5
    )
    _seed_facilities(db_session, ORG_A_ID, 4)
    check_can_add_facility(db_session, org)  # no raise


def test_check_can_add_enterprise_unlimited(db_session, seed_orgs):
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="enterprise", facility_cap_override=None
    )
    _seed_facilities(db_session, ORG_A_ID, 50)
    check_can_add_facility(db_session, org)  # no raise


def test_check_can_add_operator_upgrade_path_is_enterprise(db_session, seed_orgs):
    org = SimpleNamespace(
        id=ORG_A_ID, subscription_tier="operator", facility_cap_override=None
    )
    _seed_facilities(db_session, ORG_A_ID, 10)
    with pytest.raises(HTTPException) as exc:
        check_can_add_facility(db_session, org)
    assert exc.value.detail["upgrade_path"] == "enterprise"
