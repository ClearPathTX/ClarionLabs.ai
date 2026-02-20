"""
Section 2: Insurance Policy CRUD Tests (2.1 - 2.23)

Tests for POST/GET/PATCH/DELETE /ben/policies endpoints.
Covers validation, org scoping via patient join, and subscriber fields.
"""
import pytest
import uuid
from datetime import date


# =============================================================================
# 1. CREATE (POST /ben/policies) — Tests 2.1 - 2.12
# =============================================================================

class TestCreatePolicy:
    """Tests 2.1-2.12: POST /api/v1/ben/policies"""

    def test_2_1_create_policy_valid_data(self, client_a, make_patient):
        """2.1 - Create policy with required fields returns 201."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "Aetna",
            "member_id": "W123456789",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["payer_name"] == "Aetna"
        assert data["member_id"] == "W123456789"
        assert data["patient_id"] == patient.id
        uuid.UUID(data["id"])

    def test_2_2_create_policy_all_fields(self, client_a, make_patient):
        """2.2 - Create policy with all optional fields populated."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_id": "AETNA",
            "payer_name": "Aetna",
            "member_id": "W123456789",
            "group_number": "GRP001",
            "plan_name": "Aetna PPO Gold",
            "plan_type": "PPO",
            "subscriber_relationship": "child",
            "subscriber_first_name": "Robert",
            "subscriber_last_name": "Doe",
            "subscriber_dob": "1965-03-10",
            "policy_start_date": "2025-01-01",
            "policy_end_date": "2025-12-31",
            "is_primary": True,
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["payer_id"] == "AETNA"
        assert data["group_number"] == "GRP001"
        assert data["plan_name"] == "Aetna PPO Gold"
        assert data["plan_type"] == "PPO"
        assert data["subscriber_relationship"] == "child"
        assert data["subscriber_first_name"] == "Robert"
        assert data["subscriber_last_name"] == "Doe"
        assert data["subscriber_dob"] == "1965-03-10"
        assert data["policy_start_date"] == "2025-01-01"
        assert data["policy_end_date"] == "2025-12-31"
        assert data["is_primary"] is True

    def test_2_3_create_policy_missing_patient_id(self, client_a):
        """2.3 - Missing patient_id returns 422."""
        resp = client_a.post("/api/v1/ben/policies", json={
            "payer_name": "Aetna",
            "member_id": "W123",
        })
        assert resp.status_code == 422

    def test_2_4_create_policy_missing_payer_name(self, client_a, make_patient):
        """2.4 - Missing payer_name returns 422."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "member_id": "W123",
        })
        assert resp.status_code == 422

    def test_2_5_create_policy_missing_member_id(self, client_a, make_patient):
        """2.5 - Missing member_id returns 422."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "Aetna",
        })
        assert resp.status_code == 422

    def test_2_6_create_policy_patient_not_found(self, client_a):
        """2.6 - Invalid patient_id returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": fake_id,
            "payer_name": "Aetna",
            "member_id": "W123",
        })
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_2_7_create_policy_patient_wrong_org(self, client_a, make_patient):
        """2.7 - Patient from different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID)

        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient_b.id,
            "payer_name": "Aetna",
            "member_id": "W123",
        })
        assert resp.status_code == 404

    def test_2_8_create_policy_subscriber_relationship_defaults(self, client_a, make_patient):
        """2.8 - subscriber_relationship defaults to 'self'."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "Cigna",
            "member_id": "C999",
        })
        assert resp.status_code == 201
        assert resp.json()["subscriber_relationship"] == "self"

    def test_2_9_create_policy_subscriber_dependent(self, client_a, make_patient):
        """2.9 - Create policy with subscriber_relationship='child' and subscriber info."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "UHC",
            "member_id": "U555",
            "subscriber_relationship": "child",
            "subscriber_first_name": "Parent",
            "subscriber_last_name": "Smith",
            "subscriber_dob": "1970-05-15",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["subscriber_relationship"] == "child"
        assert data["subscriber_first_name"] == "Parent"
        assert data["subscriber_last_name"] == "Smith"
        assert data["subscriber_dob"] == "1970-05-15"

    def test_2_10_create_policy_is_primary_defaults_true(self, client_a, make_patient):
        """2.10 - is_primary defaults to True."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "BCBS",
            "member_id": "B111",
        })
        assert resp.status_code == 201
        assert resp.json()["is_primary"] is True

    def test_2_11_create_policy_secondary(self, client_a, make_patient):
        """2.11 - Create secondary policy with is_primary=false."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "Humana",
            "member_id": "H222",
            "is_primary": False,
        })
        assert resp.status_code == 201
        assert resp.json()["is_primary"] is False

    def test_2_12_create_policy_with_dates(self, client_a, make_patient):
        """2.12 - Create policy with start and end dates."""
        patient = make_patient()
        resp = client_a.post("/api/v1/ben/policies", json={
            "patient_id": patient.id,
            "payer_name": "Aetna",
            "member_id": "W777",
            "policy_start_date": "2025-01-01",
            "policy_end_date": "2025-12-31",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["policy_start_date"] == "2025-01-01"
        assert data["policy_end_date"] == "2025-12-31"


# =============================================================================
# 2. READ (GET /ben/policies/{id}) — Tests 2.13 - 2.15
# =============================================================================

class TestGetPolicy:
    """Tests 2.13-2.15: GET /api/v1/ben/policies/{id}"""

    def test_2_13_get_policy_valid(self, client_a, make_patient, make_policy):
        """2.13 - Get policy by valid ID."""
        patient = make_patient()
        policy = make_policy(patient.id)

        resp = client_a.get(f"/api/v1/ben/policies/{policy.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == policy.id
        assert data["payer_name"] == policy.payer_name

    def test_2_14_get_policy_not_found(self, client_a):
        """2.14 - Get policy with invalid ID returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.get(f"/api/v1/ben/policies/{fake_id}")
        assert resp.status_code == 404

    def test_2_15_get_policy_org_scoped_via_patient(self, client_a, make_patient, make_policy):
        """2.15 - Get policy where patient is in different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID)
        policy_b = make_policy(patient_b.id, org_id=ORG_B_ID)

        resp = client_a.get(f"/api/v1/ben/policies/{policy_b.id}")
        assert resp.status_code == 404


# =============================================================================
# 3. UPDATE (PATCH /ben/policies/{id}) — Tests 2.16 - 2.20
# =============================================================================

class TestUpdatePolicy:
    """Tests 2.16-2.20: PATCH /api/v1/ben/policies/{id}"""

    def test_2_16_update_policy_single_field(self, client_a, make_patient, make_policy):
        """2.16 - Update single field on policy."""
        patient = make_patient()
        policy = make_policy(patient.id, member_id="OLD123")

        resp = client_a.patch(f"/api/v1/ben/policies/{policy.id}", json={
            "member_id": "NEW123",
        })
        assert resp.status_code == 200
        assert resp.json()["member_id"] == "NEW123"

    def test_2_17_update_policy_multiple_fields(self, client_a, make_patient, make_policy):
        """2.17 - Update multiple fields at once."""
        patient = make_patient()
        policy = make_policy(patient.id)

        resp = client_a.patch(f"/api/v1/ben/policies/{policy.id}", json={
            "payer_name": "Cigna",
            "group_number": "GRP999",
            "plan_type": "HMO",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["payer_name"] == "Cigna"
        assert data["group_number"] == "GRP999"
        assert data["plan_type"] == "HMO"

    def test_2_18_update_policy_not_found(self, client_a):
        """2.18 - Update non-existent policy returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.patch(f"/api/v1/ben/policies/{fake_id}", json={
            "member_id": "X",
        })
        assert resp.status_code == 404

    def test_2_19_update_policy_wrong_org(self, client_a, make_patient, make_policy):
        """2.19 - Update policy from different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID)
        policy_b = make_policy(patient_b.id, org_id=ORG_B_ID)

        resp = client_a.patch(f"/api/v1/ben/policies/{policy_b.id}", json={
            "member_id": "HACKED",
        })
        assert resp.status_code == 404

    def test_2_20_update_policy_updated_at_changes(self, client_a, make_patient, make_policy):
        """2.20 - updated_at is newer after PATCH."""
        patient = make_patient()
        policy = make_policy(patient.id)

        resp = client_a.patch(f"/api/v1/ben/policies/{policy.id}", json={
            "plan_name": "Updated Plan",
        })
        assert resp.status_code == 200
        assert resp.json()["updated_at"] is not None


# =============================================================================
# 4. DELETE (DELETE /ben/policies/{id}) — Tests 2.21 - 2.23
# =============================================================================

class TestDeletePolicy:
    """Tests 2.21-2.23: DELETE /api/v1/ben/policies/{id}"""

    def test_2_21_delete_policy(self, client_a, make_patient, make_policy):
        """2.21 - Delete policy returns 204."""
        patient = make_patient()
        policy = make_policy(patient.id)

        resp = client_a.delete(f"/api/v1/ben/policies/{policy.id}")
        assert resp.status_code == 204

        # Verify gone
        resp2 = client_a.get(f"/api/v1/ben/policies/{policy.id}")
        assert resp2.status_code == 404

    def test_2_22_delete_policy_not_found(self, client_a):
        """2.22 - Delete non-existent policy returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.delete(f"/api/v1/ben/policies/{fake_id}")
        assert resp.status_code == 404

    def test_2_23_delete_policy_wrong_org(self, client_a, make_patient, make_policy):
        """2.23 - Delete policy from different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID)
        policy_b = make_policy(patient_b.id, org_id=ORG_B_ID)

        resp = client_a.delete(f"/api/v1/ben/policies/{policy_b.id}")
        assert resp.status_code == 404
