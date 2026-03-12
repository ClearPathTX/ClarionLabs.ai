"""
Messenger (SMS/iMessage) Tenant Isolation Tests

Verifies that messenger conversations and messages (PowerDialerLead +
LeadMessage) are scoped to the requesting user's organization.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID
from .conftest import make_power_dialer_lead, make_lead_message


class TestMessengerIsolation:
    """Org A must never see Org B messenger conversations."""

    def test_conversations_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /messenger/conversations returns only own org's conversations."""
        lead_a = make_power_dialer_lead(
            db_session,
            organization_id=ORG_A_ID,
            phone_number="555-ALPHA-01",
            full_name="Alpha SMS Lead",
        )
        make_lead_message(
            db_session,
            organization_id=ORG_A_ID,
            lead_id=lead_a.id,
            content="Hello Alpha",
        )
        lead_b = make_power_dialer_lead(
            db_session,
            organization_id=ORG_B_ID,
            phone_number="555-BETA-01",
            full_name="Beta SMS Lead",
        )
        make_lead_message(
            db_session,
            organization_id=ORG_B_ID,
            lead_id=lead_b.id,
            content="Hello Beta",
        )
        db_session.commit()

        resp_a = client_a.get("/messenger/conversations")
        assert resp_a.status_code == 200
        data_a = resp_a.json()
        phones_a = [c["lead"]["phone_number"] for c in data_a["conversations"]]
        assert "555-ALPHA-01" in phones_a
        assert "555-BETA-01" not in phones_a

    def test_messages_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /messenger/conversations/{lead_id}/messages returns 404 for other org."""
        lead_b = make_power_dialer_lead(
            db_session,
            organization_id=ORG_B_ID,
            phone_number="555-BETA-SECRET",
        )
        make_lead_message(
            db_session,
            organization_id=ORG_B_ID,
            lead_id=lead_b.id,
            content="Private message",
        )
        db_session.commit()

        resp = client_a.get(f"/messenger/conversations/{lead_b.id}/messages")
        # Should return 404 or empty — never Org B's messages
        if resp.status_code == 200:
            data = resp.json()
            messages = data.get("messages", [])
            assert len(messages) == 0, \
                f"Client A saw Org B messages: {messages}"
        else:
            assert resp.status_code in (404, 403)

    def test_stats_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /messenger/stats only counts own org's conversations."""
        for i in range(3):
            lead = make_power_dialer_lead(
                db_session,
                organization_id=ORG_A_ID,
                phone_number=f"555-A-{i:04d}",
                sheet_name=f"Sheet-A-{i}",
            )
            make_lead_message(
                db_session,
                organization_id=ORG_A_ID,
                lead_id=lead.id,
            )
        lead_b = make_power_dialer_lead(
            db_session,
            organization_id=ORG_B_ID,
            phone_number="555-B-0000",
        )
        make_lead_message(
            db_session,
            organization_id=ORG_B_ID,
            lead_id=lead_b.id,
        )
        db_session.commit()

        resp_a = client_a.get("/messenger/stats")
        resp_b = client_b.get("/messenger/stats")
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200
        # Org A should have more active conversations than Org B
        assert resp_a.json()["active_conversations"] >= 3
        assert resp_b.json()["active_conversations"] >= 1
        assert resp_a.json()["active_conversations"] != resp_b.json()["active_conversations"]