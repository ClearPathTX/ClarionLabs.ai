"""
Batch test for org_id stamping on create endpoints.

Verifies that multiple create endpoints correctly stamp the
organization_id from the authenticated user's TenantContext.
"""
import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID
from app.models.sqlalchemy_models import Conversation, MessageTemplate


class TestCreateOrgStamp:
    """Create endpoints stamp the correct organization_id."""

    def test_conversation_create_stamps_org(self, client_a, db_session, seed_users):
        """POST /conversations/ stamps org_id from TenantContext."""
        resp = client_a.post("/conversations/", json={"title": "Stamp Test"})
        assert resp.status_code == 200

        conv = db_session.query(Conversation).filter(
            Conversation.title == "Stamp Test"
        ).first()
        assert conv is not None
        assert conv.organization_id == ORG_A_ID

    def test_message_template_create_stamps_org(self, client_a, db_session):
        """POST /message-templates stamps org_id from TenantContext."""
        resp = client_a.post(
            "/message-templates",
            json={"name": "Stamp Template", "content": "Hi {{name}}"},
        )
        assert resp.status_code in (200, 201)

        tmpl = db_session.query(MessageTemplate).filter(
            MessageTemplate.name == "Stamp Template"
        ).first()
        assert tmpl is not None
        assert tmpl.organization_id == ORG_A_ID

    def test_different_orgs_get_different_stamps(self, client_a, client_b, db_session, seed_users):
        """Two different users get their respective org_ids stamped."""
        resp_a = client_a.post("/conversations/", json={"title": "A's Conv"})
        resp_b = client_b.post("/conversations/", json={"title": "B's Conv"})
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        conv_a = db_session.query(Conversation).filter(Conversation.title == "A's Conv").first()
        conv_b = db_session.query(Conversation).filter(Conversation.title == "B's Conv").first()

        assert conv_a.organization_id == ORG_A_ID
        assert conv_b.organization_id == ORG_B_ID
