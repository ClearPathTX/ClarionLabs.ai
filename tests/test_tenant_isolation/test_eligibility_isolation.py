"""
B.E.N. Eligibility Tenant Isolation Tests

Verifies that patients and eligibility checks are scoped to the requesting
user's organization. Org A cannot access Org B's patient or VOB data.
"""
from tests.conftest import ORG_A_ID, ORG_B_ID
from .conftest import (
    make_ben_patient,
    make_ben_policy,
    make_ben_eligibility_check,
)


class TestEligibilityIsolation:
    """Org A must never see Org B eligibility data."""

    def test_checks_list_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /ben/eligibility/checks returns only own org's checks."""
        # Org A patient + policy + check
        pat_a = make_ben_patient(
            db_session,
            organization_id=ORG_A_ID,
            first_name="Alice",
            last_name="Alpha",
        )
        pol_a = make_ben_policy(
            db_session,
            organization_id=ORG_A_ID,
            patient_id=pat_a.id,
            payer_name="Alpha Insurance",
        )
        make_ben_eligibility_check(
            db_session,
            organization_id=ORG_A_ID,
            patient_id=pat_a.id,
            policy_id=pol_a.id,
        )

        # Org B patient + policy + check
        pat_b = make_ben_patient(
            db_session,
            organization_id=ORG_B_ID,
            first_name="Bob",
            last_name="Beta",
        )
        pol_b = make_ben_policy(
            db_session,
            organization_id=ORG_B_ID,
            patient_id=pat_b.id,
            payer_name="Beta Insurance",
        )
        make_ben_eligibility_check(
            db_session,
            organization_id=ORG_B_ID,
            patient_id=pat_b.id,
            policy_id=pol_b.id,
        )
        db_session.commit()

        resp_a = client_a.get("/ben/eligibility/checks")
        assert resp_a.status_code == 200
        data_a = resp_a.json()
        # Response may be paginated with "checks" key or a flat list
        checks_a = data_a.get("checks", data_a) if isinstance(data_a, dict) else data_a
        patient_names_a = [c.get("patient_name", "") for c in checks_a]
        # Alpha patient should be visible, Beta should not
        assert any("Alpha" in name for name in patient_names_a), \
            f"Own org's check not found. Got: {patient_names_a}"
        assert not any("Beta" in name for name in patient_names_a), \
            f"Cross-org check leaked. Got: {patient_names_a}"

    def test_check_by_id_blocked_cross_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /ben/eligibility/checks/{id} returns 404 for another org's check."""
        pat_b = make_ben_patient(
            db_session,
            organization_id=ORG_B_ID,
            first_name="Secret",
            last_name="Patient",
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

        resp = client_a.get(f"/ben/eligibility/checks/{check_b.id}")
        assert resp.status_code == 404

    def test_patient_list_scoped_to_org(
        self, client_a, client_b, db_session, seed_users
    ):
        """GET /ben/patients returns only own org's patients."""
        make_ben_patient(
            db_session,
            organization_id=ORG_A_ID,
            first_name="AlphaPatient",
            last_name="One",
        )
        make_ben_patient(
            db_session,
            organization_id=ORG_B_ID,
            first_name="BetaPatient",
            last_name="Two",
        )
        db_session.commit()

        resp_a = client_a.get("/ben/patients")
        assert resp_a.status_code == 200
        data_a = resp_a.json()
        patients = data_a.get("patients", data_a) if isinstance(data_a, dict) else data_a
        names = [f"{p.get('first_name', '')} {p.get('last_name', '')}" for p in patients]
        assert any("AlphaPatient" in n for n in names)
        assert not any("BetaPatient" in n for n in names)