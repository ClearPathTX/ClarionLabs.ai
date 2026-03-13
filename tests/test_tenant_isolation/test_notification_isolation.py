"""
Tests for notification endpoint tenant isolation.

Verifies that notifications are scoped to the user's organization.
"""
import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID
from tests.test_tenant_isolation.conftest import make_notification


class TestNotificationIsolation:
    """Notification endpoints enforce org isolation."""

    def test_list_returns_only_own_org(self, client_a, client_b, db_session, seed_users):
        """Each client only sees notifications from their org."""
        make_notification(db_session, organization_id=ORG_A_ID, user_id=seed_users["user_a"].id, title="Alpha Alert")
        make_notification(db_session, organization_id=ORG_B_ID, user_id=seed_users["user_b"].id, title="Beta Alert")
        db_session.commit()

        resp_a = client_a.get("/notifications/")
        assert resp_a.status_code == 200
        titles_a = [n["title"] for n in resp_a.json()]
        assert "Alpha Alert" in titles_a
        assert "Beta Alert" not in titles_a

        resp_b = client_b.get("/notifications/")
        assert resp_b.status_code == 200
        titles_b = [n["title"] for n in resp_b.json()]
        assert "Beta Alert" in titles_b
        assert "Alpha Alert" not in titles_b
