"""
Export Tenant Isolation Tests

Verifies that export endpoints only return data belonging to the requesting
user's organization. Org A cannot export Org B's eligibility check data.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID
from .conftest import make_ben_patient, make_ben_policy, make_ben_eligibility_check


class TestExportIsolation:
    """Org A must never export Org B data."""

    def test_json_export_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /ben/eligibility/checks/{id}/export/json returns 404 for other org's check."""
        pat_b = make_ben_patient(
            db_session,
            organization_id=ORG_B_ID,
            first_name="Export",
            last_name="Secret",
        )
        pol_b = make_ben_policy(
            db_session,
            organization_id=ORG_B_ID,
            patient_id=pat_b.id,
        )
        check_b = make_ben_eligibility_check(
            db_session,
            organization_id=ORG_B_ID,
            patient_id=pat_b.id,
            policy_id=pol_b.id,
        )
        db_session.commit()

        resp = client_a.get(f"/ben/eligibility/checks/{check_b.id}/export/json")
        assert resp.status_code == 404, \
            f"Org A exported Org B's check; got status {resp.status_code}"

    def test_json_export_works_for_own_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /ben/eligibility/checks/{id}/export/json succeeds for own org's check."""
        pat_a = make_ben_patient(
            db_session,
            organization_id=ORG_A_ID,
            first_name="Own",
            last_name="Patient",
        )
        pol_a = make_ben_policy(
            db_session,
            organization_id=ORG_A_ID,
            patient_id=pat_a.id,
        )
        check_a = make_ben_eligibility_check(
            db_session,
            organization_id=ORG_A_ID,
            patient_id=pat_a.id,
            policy_id=pol_a.id,
        )
        db_session.commit()

        resp = client_a.get(f"/ben/eligibility/checks/{check_a.id}/export/json")
        assert resp.status_code == 200
        data = resp.json()
        assert data["check_id"] == check_a.id
        assert "Patient" in data["patient"]["name"]