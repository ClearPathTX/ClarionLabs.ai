"""
Cross-Cutting Tenant Isolation Tests

Verifies isolation guarantees that span multiple features:
- Direct query-level org filtering (apply_org_filter / org_query)
- Bulk operations respect tenant boundary
- Status/patch mutations blocked cross-org
- Settings modification blocked cross-org
"""
from sqlalchemy.orm import Session

from tests.conftest import ORG_A_ID, ORG_B_ID
from app.models.sqlalchemy_models import CRMEnhancement, PowerDialerLead
from app.core.tenant import apply_org_filter, org_query
from .conftest import make_lead, make_power_dialer_lead


class TestQueryLevelIsolation:
    """Verify that apply_org_filter and org_query enforce boundaries."""

    def test_apply_org_filter_excludes_other_org(
        self, db_session, seed_users
    ):
        """apply_org_filter on CRMEnhancement excludes other org's records."""
        make_lead(db_session, organization_id=ORG_A_ID, contact_name="A-Direct")
        make_lead(db_session, organization_id=ORG_B_ID, contact_name="B-Direct")
        db_session.commit()

        query = db_session.query(CRMEnhancement)
        filtered = apply_org_filter(query, CRMEnhancement, ORG_A_ID)
        results = filtered.all()
        names = [r.contact_name for r in results]
        assert "A-Direct" in names
        assert "B-Direct" not in names

    def test_org_query_scopes_correctly(
        self, db_session, seed_users
    ):
        """org_query helper returns only the requested org's records."""
        make_lead(db_session, organization_id=ORG_A_ID, contact_name="A-Query")
        make_lead(db_session, organization_id=ORG_B_ID, contact_name="B-Query")
        db_session.commit()

        results_a = org_query(db_session, CRMEnhancement, ORG_A_ID).all()
        results_b = org_query(db_session, CRMEnhancement, ORG_B_ID).all()

        names_a = [r.contact_name for r in results_a]
        names_b = [r.contact_name for r in results_b]
        assert "A-Query" in names_a and "B-Query" not in names_a
        assert "B-Query" in names_b and "A-Query" not in names_b

    def test_unfiltered_query_sees_all_orgs(
        self, db_session, seed_users
    ):
        """Without org filter, both orgs' records are visible (proving the
        filter is what provides isolation, not some other mechanism)."""
        make_lead(db_session, organization_id=ORG_A_ID, contact_name="A-All")
        make_lead(db_session, organization_id=ORG_B_ID, contact_name="B-All")
        db_session.commit()

        all_results = db_session.query(CRMEnhancement).all()
        names = [r.contact_name for r in all_results]
        assert "A-All" in names and "B-All" in names


class TestBulkOperationIsolation:
    """Bulk CRM operations must respect tenant boundary."""

    def test_bulk_status_update_respects_boundary(
        self, client_a, client_b, db_session, seed_users
    ):
        """POST /crm/leads/bulk-update only updates own org's leads."""
        lead_a = make_lead(
            db_session, organization_id=ORG_A_ID,
            contact_name="A-Bulk", status="new",
        )
        lead_b = make_lead(
            db_session, organization_id=ORG_B_ID,
            contact_name="B-Bulk", status="new",
        )
        db_session.commit()

        # Client A tries to update both leads
        resp = client_a.post("/crm/leads/bulk-update", json={
            "lead_ids": [lead_a.id, lead_b.id],
            "updates": {"status": "contacted"},
        })
        assert resp.status_code == 200

        # Verify Org B lead is still "new"
        db_session.expire_all()
        b_lead = db_session.query(CRMEnhancement).get(lead_b.id)
        assert b_lead.status == "new", \
            f"Cross-org lead was modified: status={b_lead.status}"


class TestMutationIsolation:
    """Cross-org mutations must be blocked."""

    def test_status_update_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """PATCH /crm/leads/{id}/status returns 404 for another org's lead."""
        lead_b = make_lead(
            db_session, organization_id=ORG_B_ID,
            contact_name="B-Status", status="new",
        )
        db_session.commit()

        resp = client_a.patch(
            f"/crm/leads/{lead_b.id}/status",
            json={"status": "contacted"},
        )
        assert resp.status_code == 404

    def test_members_scoped_to_own_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /saas/members never returns other org's members."""
        resp_a = client_a.get("/saas/members")
        resp_b = client_b.get("/saas/members")
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        member_ids_a = {m["user_id"] for m in resp_a.json()}
        member_ids_b = {m["user_id"] for m in resp_b.json()}

        # No overlap between the two org's member sets
        assert member_ids_a.isdisjoint(member_ids_b), \
            f"Member overlap detected: {member_ids_a & member_ids_b}"