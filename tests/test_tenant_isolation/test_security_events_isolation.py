"""
Tests for security events endpoint tenant isolation.

Verifies that security events (in activity_api.py) are scoped
to the admin's organization through SecurityService.
"""
import pytest

from tests.conftest import ORG_A_ID, ORG_B_ID
from tests.test_tenant_isolation.conftest import make_security_event


class TestSecurityEventsIsolation:
    """Security event endpoints enforce org isolation."""

    def test_list_scoped_to_org(self, client_a, client_b, db_session, seed_users):
        """Each admin only sees security events from their org."""
        make_security_event(
            db_session,
            organization_id=ORG_A_ID,
            user_id=seed_users["user_a"].id,
            event_type="suspicious_activity",
            description="Alpha event",
        )
        make_security_event(
            db_session,
            organization_id=ORG_B_ID,
            user_id=seed_users["user_b"].id,
            event_type="suspicious_activity",
            description="Beta event",
        )
        db_session.commit()

        resp_a = client_a.get("/activity/security-events")
        assert resp_a.status_code == 200
        descs_a = [e["description"] for e in resp_a.json()]
        assert "Alpha event" in descs_a
        assert "Beta event" not in descs_a

        resp_b = client_b.get("/activity/security-events")
        assert resp_b.status_code == 200
        descs_b = [e["description"] for e in resp_b.json()]
        assert "Beta event" in descs_b
        assert "Alpha event" not in descs_b

    def test_resolve_cross_org_event_returns_404(self, client_a, db_session, seed_users):
        """Admin A cannot resolve Admin B's security event."""
        evt_b = make_security_event(
            db_session,
            organization_id=ORG_B_ID,
            user_id=seed_users["user_b"].id,
            event_type="suspicious_activity",
            description="B-only event",
        )
        db_session.commit()

        resp = client_a.post(
            f"/activity/security-events/{evt_b.id}/resolve",
            json={"resolution_notes": "Trying to resolve cross-org"},
        )
        assert resp.status_code == 404

    def test_summary_counts_only_own_org(self, client_a, client_b, db_session, seed_users):
        """Security summary aggregation is scoped to the admin's org."""
        # 3 events for org A
        for i in range(3):
            make_security_event(
                db_session,
                organization_id=ORG_A_ID,
                user_id=seed_users["user_a"].id,
                severity="medium",
            )
        # 2 events for org B
        for i in range(2):
            make_security_event(
                db_session,
                organization_id=ORG_B_ID,
                user_id=seed_users["user_b"].id,
                severity="high",
            )
        db_session.commit()

        resp_a = client_a.get("/activity/security-events/summary")
        assert resp_a.status_code == 200
        summary_a = resp_a.json()
        assert summary_a["total_events"] == 3

        resp_b = client_b.get("/activity/security-events/summary")
        assert resp_b.status_code == 200
        summary_b = resp_b.json()
        assert summary_b["total_events"] == 2

    def test_top_ips_scoped_to_org(self, client_a, client_b, db_session, seed_users):
        """Top offending IPs are scoped to the admin's org."""
        make_security_event(
            db_session,
            organization_id=ORG_A_ID,
            ip_address="192.168.1.100",
            user_id=seed_users["user_a"].id,
        )
        make_security_event(
            db_session,
            organization_id=ORG_B_ID,
            ip_address="10.0.0.200",
            user_id=seed_users["user_b"].id,
        )
        db_session.commit()

        resp_a = client_a.get("/activity/security-events/top-ips")
        assert resp_a.status_code == 200
        ips_a = [entry["ip_address"] for entry in resp_a.json()]
        assert "192.168.1.100" in ips_a
        assert "10.0.0.200" not in ips_a
