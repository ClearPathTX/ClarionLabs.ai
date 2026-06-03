"""
CRM Leads Tenant Isolation Tests

Verifies that leads (CRMEnhancement) are scoped to the requesting user's
organization. Covers list, detail, search, bulk operations, and delete.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID
from .conftest import make_lead


class TestCRMLeadsIsolation:
    """Org A must never see Org B leads via /crm/leads."""

    def test_list_returns_only_own_org_leads(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/leads returns only the requesting org's leads."""
        make_lead(db_session, organization_id=ORG_A_ID, contact_name="Alpha Lead")
        make_lead(db_session, organization_id=ORG_B_ID, contact_name="Beta Lead")
        db_session.commit()

        resp_a = client_a.get("/crm/leads")
        assert resp_a.status_code == 200
        names_a = [l["contact_name"] for l in resp_a.json()["leads"]]
        assert "Alpha Lead" in names_a
        assert "Beta Lead" not in names_a

        resp_b = client_b.get("/crm/leads")
        assert resp_b.status_code == 200
        names_b = [l["contact_name"] for l in resp_b.json()["leads"]]
        assert "Beta Lead" in names_b
        assert "Alpha Lead" not in names_b

    def test_get_by_id_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/leads/{id} returns 404 for another org's lead."""
        lead_b = make_lead(
            db_session, organization_id=ORG_B_ID, contact_name="Secret Lead"
        )
        db_session.commit()

        resp = client_a.get(f"/crm/leads/{lead_b.id}")
        assert resp.status_code == 404

    def test_search_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /crm/leads?search= only searches within the requesting org."""
        make_lead(
            db_session,
            organization_id=ORG_A_ID,
            contact_name="Unique Alpha Person",
        )
        make_lead(
            db_session,
            organization_id=ORG_B_ID,
            contact_name="Unique Beta Person",
        )
        db_session.commit()

        resp_a = client_a.get("/crm/leads", params={"search": "Unique"})
        assert resp_a.status_code == 200
        names = [l["contact_name"] for l in resp_a.json()["leads"]]
        assert "Unique Alpha Person" in names
        assert "Unique Beta Person" not in names

    def test_delete_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """DELETE /crm/leads/{id} returns 404 for another org's lead."""
        lead_b = make_lead(
            db_session, organization_id=ORG_B_ID, contact_name="Protected Lead"
        )
        db_session.commit()

        resp = client_a.delete(f"/crm/leads/{lead_b.id}")
        assert resp.status_code == 404

    def test_bulk_delete_respects_tenant_boundary(
        self, client_a, client_b, db_session, seed_users
    ):
        """DELETE /crm/leads/bulk only deletes leads within own org."""
        lead_a = make_lead(
            db_session, organization_id=ORG_A_ID, contact_name="A Bulk Target"
        )
        lead_b = make_lead(
            db_session, organization_id=ORG_B_ID, contact_name="B Protected"
        )
        db_session.commit()

        # Client A tries to bulk-delete both IDs — should only affect own org
        # TestClient.delete() doesn't accept json=, use request() instead
        resp = client_a.request(
            "DELETE", "/crm/leads/bulk",
            json={"lead_ids": [lead_a.id, lead_b.id]},
        )
        assert resp.status_code == 200

        # Org B lead must still exist
        resp_b = client_b.get(f"/crm/leads/{lead_b.id}")
        assert resp_b.status_code == 200
        assert resp_b.json()["contact_name"] == "B Protected"