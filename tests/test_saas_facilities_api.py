"""Tests for the SaaS Facilities admin API (Epic 12 Phase 2b).

Covers the tenant-tier facility CRUD + ad-account assignment + campaign
override endpoints exposed under `/saas/facilities/*`.

Coverage:
  - List returns only the caller org's facilities (tenant isolation).
  - Create with explicit slug and auto-slug; rejects duplicates.
  - PATCH renames, toggles is_active, and swaps the default flag
    (verifying the two-statement demote-then-promote transaction).
  - DELETE soft-archives; cannot archive the default facility.
  - Ad-account reassignment moves facility_id and rejects unknown
    platforms / accounts owned by a different org.
  - Campaign-override create rejects duplicates and DELETE clears the row.
  - Non-admin (rep) role is gated out with a 403.
"""
from __future__ import annotations

import uuid

import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID, app
from app.core.security import create_access_token, get_password_hash
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    Facility,
    FacilityCampaignOverride,
    OrganizationGoogleAdsAccount,
    OrganizationMember,
    OrganizationMetaAdsAccount,
    User,
)
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _new_facility(
    org_id: str, name: str, slug: str, is_default: bool = False, is_active: bool = True
) -> Facility:
    """Build a Facility row with explicit values for SQLite.

    The model uses `server_default=text("gen_random_uuid()::text")` for
    `id` and `text("now()")` for the timestamps; we set both explicitly
    to make the test deterministic and avoid relying on SQLite's
    expression evaluation of Postgres helpers.
    """
    from datetime import datetime

    return Facility(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        name=name,
        slug=slug,
        is_active=is_active,
        is_default=is_default,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )


@pytest.fixture
def seed_default_facility(db_session, seed_orgs):
    """Each org needs a default facility to anchor inserts in the partial
    unique index. We pre-create it so PATCH/promote flows have something
    to operate on."""
    fac_a = _new_facility(ORG_A_ID, "Main Campus", "main-campus", is_default=True)
    fac_b = _new_facility(ORG_B_ID, "HQ", "hq", is_default=True)
    db_session.add_all([fac_a, fac_b])
    db_session.commit()
    return {"fac_a": fac_a, "fac_b": fac_b}


@pytest.fixture
def rep_user(db_session, seed_orgs):
    """A rep-role user in Org A — fails require_admin_role."""
    user = User(
        email="rep-a@orgalpha.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Rep Alpha",
        is_active=True,
        role="client",
    )
    db_session.add(user)
    db_session.flush()
    mem = OrganizationMember(
        id="mem-aaa-rep-001",
        organization_id=ORG_A_ID,
        user_id=user.id,
        role="rep",
        status="active",
    )
    db_session.add(mem)
    db_session.commit()
    return user


@pytest.fixture
def client_rep(db_session, rep_user):
    """TestClient authenticated as a rep-role user in Org A."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": rep_user.id})
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# LIST
# ---------------------------------------------------------------------------


def test_list_returns_only_caller_org_facilities(client_a, seed_default_facility):
    """Tenant isolation — Org A admin only sees Org A's facilities."""
    r = client_a.get("/saas/facilities/")
    assert r.status_code == 200, r.text
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["organization_id"] == ORG_A_ID
    assert rows[0]["slug"] == "main-campus"
    assert rows[0]["is_default"] is True
    # Aggregated counts start at zero on a fresh org.
    assert rows[0]["user_count"] == 0
    assert rows[0]["google_account_count"] == 0
    assert rows[0]["meta_account_count"] == 0


def test_list_excludes_other_org_rows(client_a, seed_default_facility):
    """Org A admin does NOT see Org B's HQ facility."""
    r = client_a.get("/saas/facilities/")
    assert r.status_code == 200
    rows = r.json()
    assert not any(row["organization_id"] == ORG_B_ID for row in rows)
    assert not any(row["slug"] == "hq" for row in rows)


# ---------------------------------------------------------------------------
# CREATE
# ---------------------------------------------------------------------------


def test_create_with_explicit_slug(client_a, db_session, seed_default_facility):
    r = client_a.post(
        "/saas/facilities/",
        json={"name": "Annex", "slug": "annex"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Annex"
    assert body["slug"] == "annex"
    assert body["is_default"] is False
    assert body["organization_id"] == ORG_A_ID

    persisted = (
        db_session.query(Facility)
        .filter_by(organization_id=ORG_A_ID, slug="annex")
        .one()
    )
    assert persisted.created_by_user_id is not None


def test_create_auto_slugifies_name(client_a, db_session, seed_default_facility):
    r = client_a.post(
        "/saas/facilities/",
        json={"name": "South Wing Recovery Center"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["slug"] == "south-wing-recovery-center"


def test_create_rejects_duplicate_slug(client_a, seed_default_facility):
    r = client_a.post(
        "/saas/facilities/",
        json={"name": "Other Main", "slug": "main-campus"},
    )
    assert r.status_code == 409
    assert "already in use" in r.json()["detail"].lower()


def test_create_with_is_default_demotes_existing_default(
    client_a, db_session, seed_default_facility
):
    """Two-statement transaction — old default flipped before new one is created."""
    r = client_a.post(
        "/saas/facilities/",
        json={"name": "New HQ", "slug": "new-hq", "is_default": True},
    )
    assert r.status_code == 200, r.text

    defaults = (
        db_session.query(Facility)
        .filter_by(organization_id=ORG_A_ID, is_default=True)
        .all()
    )
    assert len(defaults) == 1
    assert defaults[0].slug == "new-hq"


def test_create_rejects_invalid_slug_format(client_a, seed_default_facility):
    r = client_a.post(
        "/saas/facilities/",
        json={"name": "Bad", "slug": "Bad Slug!"},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# UPDATE (rename / promote / demote / deactivate)
# ---------------------------------------------------------------------------


def test_patch_renames_facility(client_a, db_session, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    r = client_a.patch(
        f"/saas/facilities/{fac.id}",
        json={"name": "Main Campus (East)"},
    )
    assert r.status_code == 200, r.text
    db_session.refresh(fac)
    assert fac.name == "Main Campus (East)"


def test_patch_promote_demotes_old_default(client_a, db_session, seed_default_facility):
    # Create a second facility, then PATCH it to is_default=True.
    second = _new_facility(ORG_A_ID, "West Wing", "west-wing")
    db_session.add(second)
    db_session.commit()

    r = client_a.patch(
        f"/saas/facilities/{second.id}",
        json={"is_default": True},
    )
    assert r.status_code == 200, r.text

    db_session.refresh(second)
    db_session.refresh(seed_default_facility["fac_a"])
    assert second.is_default is True
    assert seed_default_facility["fac_a"].is_default is False


def test_patch_cannot_demote_last_default(client_a, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    r = client_a.patch(
        f"/saas/facilities/{fac.id}",
        json={"is_default": False},
    )
    assert r.status_code == 400
    assert "promote another facility" in r.json()["detail"].lower()


def test_patch_cannot_deactivate_default(client_a, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    r = client_a.patch(
        f"/saas/facilities/{fac.id}",
        json={"is_active": False},
    )
    assert r.status_code == 400


def test_patch_404_for_other_org_facility(client_a, seed_default_facility):
    """Org A admin cannot PATCH Org B's facility."""
    other = seed_default_facility["fac_b"]
    r = client_a.patch(f"/saas/facilities/{other.id}", json={"name": "Pwned"})
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# DELETE (soft-archive)
# ---------------------------------------------------------------------------


def test_delete_soft_archives_non_default(client_a, db_session, seed_default_facility):
    secondary = _new_facility(ORG_A_ID, "Annex", "annex")
    db_session.add(secondary)
    db_session.commit()

    r = client_a.delete(f"/saas/facilities/{secondary.id}")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "archived"

    db_session.refresh(secondary)
    assert secondary.is_active is False
    assert secondary.archived_at is not None


def test_delete_cannot_archive_default(client_a, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    r = client_a.delete(f"/saas/facilities/{fac.id}")
    assert r.status_code == 400
    assert "default" in r.json()["detail"].lower()


# ---------------------------------------------------------------------------
# ACCOUNT REASSIGNMENT
# ---------------------------------------------------------------------------


def test_reassign_meta_account_to_facility(client_a, db_session, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    new_fac = _new_facility(ORG_A_ID, "West", "west")
    db_session.add(new_fac)

    acct = OrganizationMetaAdsAccount(
        id=str(uuid.uuid4()),
        organization_id=ORG_A_ID,
        account_id="act_999",
        facility_id=fac.id,
        is_active=True,
    )
    db_session.add(acct)
    db_session.commit()

    r = client_a.patch(
        "/saas/facilities/accounts/meta/act_999",
        json={"facility_id": new_fac.id},
    )
    assert r.status_code == 200, r.text
    assert r.json()["facility_id"] == new_fac.id

    db_session.refresh(acct)
    assert acct.facility_id == new_fac.id


def test_reassign_account_can_clear_facility(client_a, db_session, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    acct = OrganizationMetaAdsAccount(
        id=str(uuid.uuid4()),
        organization_id=ORG_A_ID,
        account_id="act_clear",
        facility_id=fac.id,
        is_active=True,
    )
    db_session.add(acct)
    db_session.commit()

    r = client_a.patch(
        "/saas/facilities/accounts/meta/act_clear",
        json={"facility_id": None},
    )
    assert r.status_code == 200
    db_session.refresh(acct)
    assert acct.facility_id is None


def test_reassign_unknown_platform_rejected(client_a, seed_default_facility):
    r = client_a.patch(
        "/saas/facilities/accounts/tiktok/act_1",
        json={"facility_id": None},
    )
    assert r.status_code == 400


def test_reassign_404_for_other_org_account(client_a, db_session, seed_default_facility):
    """Account belonging to Org B should not be visible from Org A."""
    other = OrganizationMetaAdsAccount(
        id=str(uuid.uuid4()),
        organization_id=ORG_B_ID,
        account_id="act_b_only",
        facility_id=None,
        is_active=True,
    )
    db_session.add(other)
    db_session.commit()

    r = client_a.patch(
        "/saas/facilities/accounts/meta/act_b_only",
        json={"facility_id": None},
    )
    assert r.status_code == 404


def test_reassign_404_for_unknown_target_facility(client_a, db_session, seed_default_facility):
    acct = OrganizationMetaAdsAccount(
        id=str(uuid.uuid4()),
        organization_id=ORG_A_ID,
        account_id="act_bad_target",
        facility_id=None,
        is_active=True,
    )
    db_session.add(acct)
    db_session.commit()

    r = client_a.patch(
        "/saas/facilities/accounts/meta/act_bad_target",
        json={"facility_id": "facility-does-not-exist"},
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# CAMPAIGN OVERRIDES
# ---------------------------------------------------------------------------


def test_create_campaign_override(client_a, db_session, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    r = client_a.post(
        "/saas/facilities/campaign-overrides",
        json={
            "facility_id": fac.id,
            "platform": "meta",
            "account_id": "act_shared",
            "campaign_id": "23890000123",
            "campaign_name": "Detox Q2",
        },
    )
    assert r.status_code == 200, r.text
    override_id = r.json()["id"]

    persisted = (
        db_session.query(FacilityCampaignOverride)
        .filter_by(id=override_id)
        .one()
    )
    assert persisted.facility_id == fac.id
    assert persisted.platform == "meta"
    assert persisted.campaign_id == "23890000123"


def test_create_campaign_override_rejects_duplicate(
    client_a, db_session, seed_default_facility
):
    fac = seed_default_facility["fac_a"]
    payload = {
        "facility_id": fac.id,
        "platform": "meta",
        "account_id": "act_dup",
        "campaign_id": "11111",
    }
    r1 = client_a.post("/saas/facilities/campaign-overrides", json=payload)
    assert r1.status_code == 200, r1.text

    r2 = client_a.post("/saas/facilities/campaign-overrides", json=payload)
    assert r2.status_code == 409


def test_delete_campaign_override(client_a, db_session, seed_default_facility):
    fac = seed_default_facility["fac_a"]
    create = client_a.post(
        "/saas/facilities/campaign-overrides",
        json={
            "facility_id": fac.id,
            "platform": "google",
            "account_id": "1234567890",
            "campaign_id": "abc",
        },
    )
    assert create.status_code == 200, create.text
    override_id = create.json()["id"]

    r = client_a.delete(f"/saas/facilities/campaign-overrides/{override_id}")
    assert r.status_code == 200
    assert (
        db_session.query(FacilityCampaignOverride).filter_by(id=override_id).first()
        is None
    )


def test_delete_unknown_override_404(client_a, seed_default_facility):
    r = client_a.delete("/saas/facilities/campaign-overrides/does-not-exist")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# AUTHORIZATION
# ---------------------------------------------------------------------------


def test_rep_user_cannot_list_facilities(client_rep, seed_default_facility):
    r = client_rep.get("/saas/facilities/")
    assert r.status_code == 403


def test_rep_user_cannot_create_facility(client_rep, seed_default_facility):
    r = client_rep.post(
        "/saas/facilities/",
        json={"name": "Sneaky"},
    )
    assert r.status_code == 403
