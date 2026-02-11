"""
Tests for TenantContext dependency resolution.

Verifies that tenant context is correctly resolved based on
user organization membership and request headers.
"""
import pytest
from fastapi.testclient import TestClient

from tests.conftest import ORG_A_ID, ORG_B_ID, app
from app.db.session import get_db
from app.core.security import create_access_token, get_password_hash
from app.models.sqlalchemy_models import User, Organization, OrganizationMember


# All tests hit /conversations/ as a canary — it requires TenantContext
CANARY_ENDPOINT = "/conversations/"


class TestTenantContextResolution:
    """TenantContext resolves the correct org from user membership."""

    def test_single_membership_auto_selects(self, client_a):
        """User with one org membership gets auto-selected without header."""
        resp = client_a.get(CANARY_ENDPOINT)
        assert resp.status_code == 200

    def test_multiple_memberships_requires_header(self, db_session, seed_orgs, seed_users):
        """User in two orgs must pass X-Organization-Id header."""
        user = seed_users["user_a"]
        # Add second membership for user_a in org_b
        mem_extra = OrganizationMember(
            id="mem-extra-001",
            organization_id=ORG_B_ID,
            user_id=user.id,
            role="member",
            status="active",
        )
        db_session.add(mem_extra)
        db_session.commit()

        def _override():
            try:
                yield db_session
            finally:
                pass

        app.dependency_overrides[get_db] = _override
        token = create_access_token(data={"sub": user.id})
        try:
            with TestClient(app) as client:
                # Without header → 400
                resp = client.get(
                    CANARY_ENDPOINT,
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert resp.status_code == 400
                assert "multiple organizations" in resp.json()["detail"].lower()

                # With correct header → 200
                resp = client.get(
                    CANARY_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-Organization-Id": ORG_A_ID,
                    },
                )
                assert resp.status_code == 200
        finally:
            app.dependency_overrides.clear()

    def test_wrong_org_header_returns_403(self, db_session, seed_orgs, seed_users):
        """Passing an org the user is not a member of returns 403."""
        user = seed_users["user_a"]  # only in org_a

        def _override():
            try:
                yield db_session
            finally:
                pass

        app.dependency_overrides[get_db] = _override
        token = create_access_token(data={"sub": user.id})
        try:
            # Need to add a second membership first so the header path is triggered
            mem_extra = OrganizationMember(
                id="mem-extra-002",
                organization_id=ORG_B_ID,
                user_id=user.id,
                role="member",
                status="active",
            )
            db_session.add(mem_extra)
            db_session.commit()

            with TestClient(app) as client:
                resp = client.get(
                    CANARY_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-Organization-Id": "non-existent-org-id",
                    },
                )
                assert resp.status_code == 403
        finally:
            app.dependency_overrides.clear()

    def test_inactive_org_returns_403(self, db_session, seed_orgs, seed_users):
        """User in an inactive org gets 403."""
        org_a = seed_orgs["org_a"]
        org_a.status = "suspended"
        db_session.commit()

        def _override():
            try:
                yield db_session
            finally:
                pass

        app.dependency_overrides[get_db] = _override
        token = create_access_token(data={"sub": seed_users["user_a"].id})
        try:
            with TestClient(app) as client:
                resp = client.get(
                    CANARY_ENDPOINT,
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert resp.status_code == 403
                assert "not active" in resp.json()["detail"].lower()
        finally:
            app.dependency_overrides.clear()

    def test_no_membership_returns_403(self, db_session, seed_orgs):
        """User with no org membership gets 403."""
        orphan = User(
            email="orphan@nobody.com",
            hashed_password=get_password_hash("testpassword"),
            full_name="Orphan User",
            is_active=True,
            role="admin",
        )
        db_session.add(orphan)
        db_session.commit()

        def _override():
            try:
                yield db_session
            finally:
                pass

        app.dependency_overrides[get_db] = _override
        token = create_access_token(data={"sub": orphan.id})
        try:
            with TestClient(app) as client:
                resp = client.get(
                    CANARY_ENDPOINT,
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert resp.status_code == 403
                assert "not a member" in resp.json()["detail"].lower()
        finally:
            app.dependency_overrides.clear()
