"""Tier-enforcement tests on POST /saas/facilities/ (Epic 12 Phase 6).

These are deliberately separate from `test_saas_facilities_api.py` so the
Phase 6 cap behavior can be evolved without churning the Phase 2 CRUD suite.
"""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from app.models.sqlalchemy_models import Facility, Organization
from tests.conftest import ORG_A_ID


def _set_org_tier(db_session, tier: str, override: int | None = None) -> None:
    org = db_session.query(Organization).filter(Organization.id == ORG_A_ID).one()
    org.subscription_tier = tier
    org.facility_cap_override = override
    db_session.commit()


def _seed_active_facility(db_session, slug: str, is_default: bool = False) -> Facility:
    fac = Facility(
        id=str(uuid.uuid4()),
        organization_id=ORG_A_ID,
        name=slug.replace("-", " ").title(),
        slug=slug,
        is_active=True,
        is_default=is_default,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(fac)
    db_session.commit()
    return fac


def test_create_succeeds_when_under_pro_cap(client_a, db_session, seed_orgs):
    """Pro tier with 0 facilities → create succeeds."""
    _set_org_tier(db_session, "pro")
    r = client_a.post("/saas/facilities/", json={"name": "First", "slug": "first"})
    assert r.status_code == 200, r.text


def test_create_returns_402_when_at_pro_cap(client_a, db_session, seed_orgs):
    """Pro tier already has 1 facility → second create returns 402."""
    _set_org_tier(db_session, "pro")
    _seed_active_facility(db_session, "main-campus", is_default=True)

    r = client_a.post("/saas/facilities/", json={"name": "Annex", "slug": "annex"})
    assert r.status_code == 402, r.text
    detail = r.json()["detail"]
    assert detail["error"] == "facility_cap_exceeded"
    assert detail["tier"] == "pro"
    assert detail["cap"] == 1
    assert detail["current"] == 1
    assert detail["upgrade_path"] == "business"
    # Frontend renders price from this field — don't drop it.
    assert detail["per_extra_facility_cents"] == 25_000


def test_create_with_override_bypasses_tier_cap(client_a, db_session, seed_orgs):
    """Pro tier at cap but with override=5 → create still succeeds."""
    _set_org_tier(db_session, "pro", override=5)
    _seed_active_facility(db_session, "main-campus", is_default=True)
    _seed_active_facility(db_session, "annex-1")

    r = client_a.post("/saas/facilities/", json={"name": "Annex 2", "slug": "annex-2"})
    assert r.status_code == 200, r.text


def test_create_blocked_when_override_lower_than_count(client_a, db_session, seed_orgs):
    """Override=1 on an Operator org with 1 facility → blocks the second."""
    _set_org_tier(db_session, "operator", override=1)
    _seed_active_facility(db_session, "main-campus", is_default=True)

    r = client_a.post("/saas/facilities/", json={"name": "Annex", "slug": "annex"})
    assert r.status_code == 402
    assert r.json()["detail"]["cap"] == 1


def test_create_archived_facility_doesnt_count_toward_cap(
    client_a, db_session, seed_orgs
):
    """Archived facilities are not billable and shouldn't block creation."""
    _set_org_tier(db_session, "pro")
    archived = _seed_active_facility(db_session, "main-campus", is_default=True)
    # Manually archive the row — simulates a soft-archive followed by replace.
    archived.archived_at = datetime.utcnow()
    archived.is_active = False
    archived.is_default = False
    db_session.commit()

    r = client_a.post(
        "/saas/facilities/",
        json={"name": "Replacement", "slug": "replacement", "is_default": True},
    )
    assert r.status_code == 200, r.text


def test_create_enterprise_unlimited(client_a, db_session, seed_orgs):
    """Enterprise tier should never hit the cap regardless of count."""
    _set_org_tier(db_session, "enterprise")
    for i in range(15):
        _seed_active_facility(db_session, f"site-{i}", is_default=(i == 0))

    r = client_a.post("/saas/facilities/", json={"name": "Site 16", "slug": "site-16"})
    assert r.status_code == 200, r.text
