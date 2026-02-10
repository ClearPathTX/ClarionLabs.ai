"""
Tests for token usage admin endpoint tenant isolation.

Verifies that admin token usage endpoints only return data
for the admin's organization.
"""
import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID
from tests.test_tenant_isolation.conftest import make_token_usage


class TestTokenUsageIsolation:
    """Token usage admin endpoints enforce org isolation."""

    def test_admin_summary_scoped_to_org(self, client_a, client_b, db_session, seed_users):
        """Admin summary only includes own org's token usage."""
        # 3 usages for org A
        for _ in range(3):
            make_token_usage(
                db_session,
                organization_id=ORG_A_ID,
                user_id=seed_users["user_a"].id,
                input_tokens=100,
                output_tokens=50,
            )
        # 2 usages for org B
        for _ in range(2):
            make_token_usage(
                db_session,
                organization_id=ORG_B_ID,
                user_id=seed_users["user_b"].id,
                input_tokens=200,
                output_tokens=100,
            )
        db_session.commit()

        resp_a = client_a.get("/token-usage/admin/summary")
        assert resp_a.status_code == 200
        assert resp_a.json()["total_api_calls"] == 3

        resp_b = client_b.get("/token-usage/admin/summary")
        assert resp_b.status_code == 200
        assert resp_b.json()["total_api_calls"] == 2

    def test_admin_by_user_excludes_other_org(self, client_a, db_session, seed_users):
        """Admin by-user breakdown only shows users from own org."""
        make_token_usage(
            db_session,
            organization_id=ORG_A_ID,
            user_id=seed_users["user_a"].id,
        )
        make_token_usage(
            db_session,
            organization_id=ORG_B_ID,
            user_id=seed_users["user_b"].id,
        )
        db_session.commit()

        resp = client_a.get("/token-usage/admin/by-user")
        assert resp.status_code == 200
        user_ids = [u["user_id"] for u in resp.json()]
        assert seed_users["user_a"].id in user_ids
        assert seed_users["user_b"].id not in user_ids

    def test_user_summary_scoped_to_org(self, client_a, db_session, seed_users):
        """User-level summary only includes own org's data."""
        make_token_usage(
            db_session,
            organization_id=ORG_A_ID,
            user_id=seed_users["user_a"].id,
        )
        # Rogue record: same user_id but different org (should be filtered)
        make_token_usage(
            db_session,
            organization_id=ORG_B_ID,
            user_id=seed_users["user_a"].id,
        )
        db_session.commit()

        resp = client_a.get("/token-usage/summary")
        assert resp.status_code == 200
        assert resp.json()["total_api_calls"] == 1
