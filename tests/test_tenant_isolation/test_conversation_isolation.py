"""
Tests for conversation endpoint tenant isolation.

Verifies that conversations are scoped to the user's organization.
"""
import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID
from tests.test_tenant_isolation.conftest import make_conversation
from app.models.sqlalchemy_models import Conversation


class TestConversationIsolation:
    """Conversation endpoints enforce org + user isolation."""

    def test_list_returns_only_own_org(self, client_a, client_b, db_session, seed_users):
        """Each client only sees conversations from their org."""
        make_conversation(db_session, organization_id=ORG_A_ID, user_id=seed_users["user_a"].id, title="Alpha Conv")
        make_conversation(db_session, organization_id=ORG_B_ID, user_id=seed_users["user_b"].id, title="Beta Conv")
        db_session.commit()

        resp_a = client_a.get("/conversations/")
        assert resp_a.status_code == 200
        titles_a = [c["title"] for c in resp_a.json()]
        assert "Alpha Conv" in titles_a
        assert "Beta Conv" not in titles_a

        resp_b = client_b.get("/conversations/")
        assert resp_b.status_code == 200
        titles_b = [c["title"] for c in resp_b.json()]
        assert "Beta Conv" in titles_b
        assert "Alpha Conv" not in titles_b

    def test_get_by_id_blocked_cross_org(self, client_a, client_b, db_session, seed_users):
        """User A cannot access User B's conversation by ID."""
        conv_b = make_conversation(
            db_session, organization_id=ORG_B_ID, user_id=seed_users["user_b"].id, title="Secret"
        )
        db_session.commit()

        # User A tries to fetch B's conversation
        resp = client_a.get(f"/conversations/{conv_b.id}")
        assert resp.status_code == 404

    def test_create_stamps_correct_org_id(self, client_a, db_session, seed_users):
        """Creating a conversation stamps the authenticated user's org_id."""
        resp = client_a.post("/conversations/", json={"title": "My Conversation"})
        assert resp.status_code == 200

        conv_id = resp.json()["id"]
        conv = db_session.query(Conversation).filter(Conversation.id == conv_id).first()
        assert conv is not None
        assert conv.organization_id == ORG_A_ID
        assert conv.user_id == seed_users["user_a"].id
