"""
Tests for B.E.N. policy_ranking feature.

Covers PATCH /api/v1/ben/eligibility/checks/{check_id}/ranking:
- rep_admin role can set/clear the ranking; history row is written.
- admin, rep, client, and unauthenticated users get 403/401.
- Invalid tier values return 422.
- Cross-org access returns 404.
"""
import uuid
from datetime import datetime, date

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    BenEligibilityCheck,
    BenCheckHistory,
    OrganizationMember,
    User,
)

from tests.ben.conftest import app, ORG_A_ID, ORG_B_ID


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _make_user(db_session, *, email: str, role: str, org_id: str = ORG_A_ID) -> User:
    user = User(
        email=email,
        hashed_password=get_password_hash("testpassword"),
        full_name=f"User {role}",
        is_active=True,
        role=role,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(OrganizationMember(
        id=f"mem-{uuid.uuid4()}",
        organization_id=org_id,
        user_id=user.id,
        role=role,
        status="active",
    ))
    db_session.commit()
    return user


def _client_for(db_session, user: User) -> TestClient:
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": user.id})
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def _make_check(db_session, *, patient, policy, org_id: str = ORG_A_ID) -> BenEligibilityCheck:
    check = BenEligibilityCheck(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        patient_id=patient.id,
        policy_id=policy.id,
        status="success",
        is_active=True,
        coverage_status="Active",
        plan_type="PPO",
        created_at=datetime.utcnow(),
    )
    db_session.add(check)
    db_session.commit()
    db_session.refresh(check)
    return check


# ---------------------------------------------------------------------------
# Happy path — rep_admin can set, change, and clear
# ---------------------------------------------------------------------------
class TestRepAdminRanking:
    def test_rep_admin_sets_ranking_and_history_logged(self, db_session, seed_orgs, make_patient, make_policy):
        rep_admin = _make_user(db_session, email="ra@orgalpha.com", role="rep_admin")
        patient = make_patient()
        policy = make_policy(patient_id=patient.id)
        check = _make_check(db_session, patient=patient, policy=policy)

        client = _client_for(db_session, rep_admin)
        try:
            resp = client.patch(
                f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
                json={"policy_ranking": "tier_1"},
            )
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["policy_ranking"] == "tier_1"

        db_session.expire_all()
        refreshed = db_session.query(BenEligibilityCheck).filter_by(id=check.id).one()
        assert refreshed.policy_ranking == "tier_1"

        history = db_session.query(BenCheckHistory).filter_by(
            check_id=check.id, action="policy_ranking_changed"
        ).all()
        assert len(history) == 1
        assert history[0].performed_by == str(rep_admin.id)
        assert history[0].details == {"from": None, "to": "tier_1"}

    def test_rep_admin_changes_ranking_logs_diff(self, db_session, seed_orgs, make_patient, make_policy):
        rep_admin = _make_user(db_session, email="ra2@orgalpha.com", role="rep_admin")
        patient = make_patient()
        policy = make_policy(patient_id=patient.id)
        check = _make_check(db_session, patient=patient, policy=policy)
        check.policy_ranking = "tier_2"
        db_session.commit()

        client = _client_for(db_session, rep_admin)
        try:
            resp = client.patch(
                f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
                json={"policy_ranking": "tier_4"},
            )
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 200
        history = db_session.query(BenCheckHistory).filter_by(
            check_id=check.id, action="policy_ranking_changed"
        ).one()
        assert history.details == {"from": "tier_2", "to": "tier_4"}

    def test_rep_admin_clears_ranking(self, db_session, seed_orgs, make_patient, make_policy):
        rep_admin = _make_user(db_session, email="ra3@orgalpha.com", role="rep_admin")
        patient = make_patient()
        policy = make_policy(patient_id=patient.id)
        check = _make_check(db_session, patient=patient, policy=policy)
        check.policy_ranking = "tier_3"
        db_session.commit()

        client = _client_for(db_session, rep_admin)
        try:
            resp = client.patch(
                f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
                json={"policy_ranking": None},
            )
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert resp.json()["policy_ranking"] is None
        db_session.expire_all()
        assert db_session.query(BenEligibilityCheck).filter_by(id=check.id).one().policy_ranking is None

    def test_no_change_no_duplicate_history(self, db_session, seed_orgs, make_patient, make_policy):
        rep_admin = _make_user(db_session, email="ra4@orgalpha.com", role="rep_admin")
        patient = make_patient()
        policy = make_policy(patient_id=patient.id)
        check = _make_check(db_session, patient=patient, policy=policy)
        check.policy_ranking = "tier_2"
        db_session.commit()

        client = _client_for(db_session, rep_admin)
        try:
            resp = client.patch(
                f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
                json={"policy_ranking": "tier_2"},
            )
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert db_session.query(BenCheckHistory).filter_by(
            check_id=check.id, action="policy_ranking_changed"
        ).count() == 0


# ---------------------------------------------------------------------------
# Auth — only rep_admin can write
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["admin", "rep", "client", "clearpath_employee"])
def test_other_roles_forbidden(role, db_session, seed_orgs, make_patient, make_policy):
    user = _make_user(db_session, email=f"{role}@orgalpha.com", role=role)
    patient = make_patient()
    policy = make_policy(patient_id=patient.id)
    check = _make_check(db_session, patient=patient, policy=policy)

    client = _client_for(db_session, user)
    try:
        resp = client.patch(
            f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
            json={"policy_ranking": "tier_1"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 403
    db_session.expire_all()
    assert db_session.query(BenEligibilityCheck).filter_by(id=check.id).one().policy_ranking is None


# ---------------------------------------------------------------------------
# Validation — invalid tier values rejected
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad_value", ["tier_0", "tier_6", "TIER_1", "premium", ""])
def test_invalid_tier_value_rejected(bad_value, db_session, seed_orgs, make_patient, make_policy):
    rep_admin = _make_user(db_session, email=f"ra-bad-{bad_value or 'empty'}@orgalpha.com", role="rep_admin")
    patient = make_patient()
    policy = make_policy(patient_id=patient.id)
    check = _make_check(db_session, patient=patient, policy=policy)

    client = _client_for(db_session, rep_admin)
    try:
        resp = client.patch(
            f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
            json={"policy_ranking": bad_value},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Multi-tenancy — cross-org check returns 404
# ---------------------------------------------------------------------------
def test_cross_org_check_returns_404(db_session, seed_orgs, make_patient, make_policy):
    # Check belongs to Org A
    patient = make_patient(org_id=ORG_A_ID)
    policy = make_policy(patient_id=patient.id, org_id=ORG_A_ID)
    check = _make_check(db_session, patient=patient, policy=policy, org_id=ORG_A_ID)

    # rep_admin in Org B tries to update it
    rep_admin_b = _make_user(db_session, email="rab@orgbeta.com", role="rep_admin", org_id=ORG_B_ID)
    client = _client_for(db_session, rep_admin_b)
    try:
        resp = client.patch(
            f"/api/v1/ben/eligibility/checks/{check.id}/ranking",
            json={"policy_ranking": "tier_1"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 404


def test_invalid_uuid_returns_404(db_session, seed_orgs):
    rep_admin = _make_user(db_session, email="rauuid@orgalpha.com", role="rep_admin")
    client = _client_for(db_session, rep_admin)
    try:
        resp = client.patch(
            "/api/v1/ben/eligibility/checks/not-a-uuid/ranking",
            json={"policy_ranking": "tier_1"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Read path — ranking surfaces in list and detail responses
# ---------------------------------------------------------------------------
def test_ranking_in_list_response(db_session, seed_orgs, seed_users, make_patient, make_policy, client_a):
    patient = make_patient()
    policy = make_policy(patient_id=patient.id)
    check = _make_check(db_session, patient=patient, policy=policy)
    check.policy_ranking = "tier_3"
    db_session.commit()

    resp = client_a.get("/api/v1/ben/eligibility/checks")
    assert resp.status_code == 200
    items = resp.json()["checks"]
    assert any(item.get("policy_ranking") == "tier_3" for item in items)


def test_ranking_in_detail_response(db_session, seed_orgs, seed_users, make_patient, make_policy, client_a):
    patient = make_patient()
    policy = make_policy(patient_id=patient.id)
    check = _make_check(db_session, patient=patient, policy=policy)
    check.policy_ranking = "tier_5"
    db_session.commit()

    resp = client_a.get(f"/api/v1/ben/eligibility/checks/{check.id}")
    assert resp.status_code == 200
    assert resp.json().get("policy_ranking") == "tier_5"
