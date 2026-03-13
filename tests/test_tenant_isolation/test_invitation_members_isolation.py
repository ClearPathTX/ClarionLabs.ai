"""
Invitation & Member Management Tenant Isolation Tests

Verifies that invitations and member lists are scoped to the requesting
user's organization. Org A cannot see or manage Org B's team.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID
from .conftest import make_invitation


class TestInvitationIsolation:
    """Org A must never see or manage Org B invitations."""

    def test_invitations_list_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /saas/invitations returns only own org's invitations."""
        make_invitation(
            db_session,
            organization_id=ORG_A_ID,
            invited_by_user_id=seed_users["user_a"].id,
            email="alpha-invite@example.com",
        )
        make_invitation(
            db_session,
            organization_id=ORG_B_ID,
            invited_by_user_id=seed_users["user_b"].id,
            email="beta-invite@example.com",
        )
        db_session.commit()

        resp_a = client_a.get("/saas/invitations")
        assert resp_a.status_code == 200
        emails_a = [inv["email"] for inv in resp_a.json()]
        assert "alpha-invite@example.com" in emails_a
        assert "beta-invite@example.com" not in emails_a

        resp_b = client_b.get("/saas/invitations")
        assert resp_b.status_code == 200
        emails_b = [inv["email"] for inv in resp_b.json()]
        assert "beta-invite@example.com" in emails_b
        assert "alpha-invite@example.com" not in emails_b

    def test_revoke_invitation_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """DELETE /saas/invitations/{id} returns 404 for another org's invitation."""
        inv_b = make_invitation(
            db_session,
            organization_id=ORG_B_ID,
            invited_by_user_id=seed_users["user_b"].id,
            email="protected@example.com",
        )
        db_session.commit()

        resp = client_a.delete(f"/saas/invitations/{inv_b.id}")
        # Service raises ValueError → route returns 400; either 400 or 404 is acceptable
        assert resp.status_code in (400, 404), \
            f"Expected 400/404, got {resp.status_code}: {resp.text}"


class TestMemberIsolation:
    """Org A must never see Org B members."""

    def test_members_list_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /saas/members returns only own org's members."""
        resp_a = client_a.get("/saas/members")
        assert resp_a.status_code == 200
        emails_a = [m["email"] for m in resp_a.json()]
        assert "admin-a@orgalpha.com" in emails_a
        assert "admin-b@orgbeta.com" not in emails_a

        resp_b = client_b.get("/saas/members")
        assert resp_b.status_code == 200
        emails_b = [m["email"] for m in resp_b.json()]
        assert "admin-b@orgbeta.com" in emails_b
        assert "admin-a@orgalpha.com" not in emails_b