"""
Tests for message template endpoint tenant isolation.

Verifies that message templates are scoped to the user's organization.
"""
import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID
from tests.test_tenant_isolation.conftest import make_message_template
from app.models.sqlalchemy_models import MessageTemplate


class TestMessageTemplateIsolation:
    """Message template endpoints enforce org isolation."""

    def test_list_returns_only_own_org(self, client_a, client_b, db_session):
        """Each client only sees templates from their org."""
        make_message_template(db_session, organization_id=ORG_A_ID, name="Alpha Welcome")
        make_message_template(db_session, organization_id=ORG_B_ID, name="Beta Welcome")
        db_session.commit()

        resp_a = client_a.get("/message-templates")
        assert resp_a.status_code == 200
        names_a = [t["name"] for t in resp_a.json()["templates"]]
        assert "Alpha Welcome" in names_a
        assert "Beta Welcome" not in names_a

        resp_b = client_b.get("/message-templates")
        assert resp_b.status_code == 200
        names_b = [t["name"] for t in resp_b.json()["templates"]]
        assert "Beta Welcome" in names_b
        assert "Alpha Welcome" not in names_b

    def test_create_stamps_correct_org_id(self, client_a, db_session):
        """Creating a template stamps the authenticated user's org_id."""
        resp = client_a.post(
            "/message-templates",
            json={
                "name": "Test Template",
                "content": "Hello {{first_name}}, welcome!",
            },
        )
        assert resp.status_code in (200, 201)

        tmpl = db_session.query(MessageTemplate).filter(
            MessageTemplate.name == "Test Template"
        ).first()
        assert tmpl is not None
        assert tmpl.organization_id == ORG_A_ID
