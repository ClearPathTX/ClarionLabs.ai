"""
CRM Calls & Analytics Tenant Isolation Tests

Verifies that call records and campaign analytics are scoped to the
requesting user's organization.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID
from .conftest import make_call, make_campaign_performance, make_lead


class TestCRMCallsIsolation:
    """Org A must never see Org B calls via /crm/calls."""

    def test_list_returns_only_own_org_calls(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/calls returns only the requesting org's calls."""
        make_call(
            db_session,
            organization_id=ORG_A_ID,
            caller_phone="555-AAA-0001",
            call_outcome="answered",
        )
        make_call(
            db_session,
            organization_id=ORG_B_ID,
            caller_phone="555-BBB-0002",
            call_outcome="voicemail",
        )
        db_session.commit()

        resp_a = client_a.get("/crm/calls")
        assert resp_a.status_code == 200
        phones_a = [c["caller_phone"] for c in resp_a.json()]
        assert "555-AAA-0001" in phones_a
        assert "555-BBB-0002" not in phones_a

        resp_b = client_b.get("/crm/calls")
        assert resp_b.status_code == 200
        phones_b = [c["caller_phone"] for c in resp_b.json()]
        assert "555-BBB-0002" in phones_b
        assert "555-AAA-0001" not in phones_b

    def test_get_call_by_id_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/calls/{call_id} returns 404 for another org's call."""
        call_b = make_call(
            db_session,
            organization_id=ORG_B_ID,
            caller_phone="555-BBB-SECRET",
        )
        db_session.commit()

        resp = client_a.get(f"/crm/calls/{call_b.call_id}")
        assert resp.status_code == 404


class TestCRMAnalyticsIsolation:
    """Org A must never see Org B campaign analytics."""

    def test_campaigns_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/analytics/campaigns only returns own org's campaigns."""
        make_campaign_performance(
            db_session,
            organization_id=ORG_A_ID,
            campaign_name="Alpha Summer Campaign",
            campaign_id=90001,
        )
        make_campaign_performance(
            db_session,
            organization_id=ORG_B_ID,
            campaign_name="Beta Winter Campaign",
            campaign_id=90002,
        )
        db_session.commit()

        resp_a = client_a.get("/crm/analytics/campaigns")
        assert resp_a.status_code == 200
        names_a = [c["campaign_name"] for c in resp_a.json()]
        assert "Alpha Summer Campaign" in names_a
        assert "Beta Winter Campaign" not in names_a

    def test_overview_kpis_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/analytics/overview only counts own org's leads."""
        # Overview counts CRMEnhancement (leads), so seed leads — not campaigns
        for i in range(3):
            make_lead(
                db_session,
                organization_id=ORG_A_ID,
                contact_name=f"A-Overview-{i}",
                status="new",
            )
        make_lead(
            db_session,
            organization_id=ORG_B_ID,
            contact_name="B-Overview-0",
            status="new",
        )
        db_session.commit()

        resp_a = client_a.get("/crm/analytics/overview")
        resp_b = client_b.get("/crm/analytics/overview")
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        data_a = resp_a.json()
        data_b = resp_b.json()
        # Org A created 3 leads, Org B created 1 — counts must reflect that
        assert data_a["total_leads"] >= 3
        assert data_b["total_leads"] >= 1
        assert data_a["total_leads"] != data_b["total_leads"], \
            f"Both orgs report same total_leads={data_a['total_leads']}; isolation not proven"