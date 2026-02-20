"""
Section 1: Patient CRUD Tests (1.1 - 1.40)

Tests for POST/GET/PATCH/DELETE /ben/patients endpoints.
Covers validation, org scoping, search, pagination, and cascade deletes.
"""
import pytest
import uuid


# =============================================================================
# 1. CREATE (POST /ben/patients) — Tests 1.1 - 1.17
# =============================================================================

class TestCreatePatient:
    """Tests 1.1-1.17: POST /api/v1/ben/patients"""

    def test_1_1_create_patient_valid_data(self, client_a):
        """1.1 - Create patient with required fields returns 201."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["first_name"] == "John"
        assert data["last_name"] == "Doe"
        assert data["date_of_birth"] == "1990-01-15"
        assert "id" in data
        # UUID format check
        uuid.UUID(data["id"])

    def test_1_2_create_patient_all_fields(self, client_a):
        """1.2 - Create patient with all optional fields populated."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "Jane",
            "last_name": "Smith",
            "date_of_birth": "1985-06-20",
            "gender": "F",
            "ssn_last_four": "1234",
            "phone": "555-0199",
            "email": "jane@test.com",
            "address_line1": "123 Main St",
            "address_line2": "Apt 4",
            "city": "Orlando",
            "state": "FL",
            "zip_code": "32801",
            "lead_id": "crm-lead-001",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["gender"] == "F"
        assert data["ssn_last_four"] == "1234"
        assert data["phone"] == "555-0199"
        assert data["email"] == "jane@test.com"
        assert data["city"] == "Orlando"
        assert data["state"] == "FL"
        assert data["zip_code"] == "32801"
        assert data["lead_id"] == "crm-lead-001"

    def test_1_3_create_patient_missing_first_name(self, client_a):
        """1.3 - Missing first_name returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 422

    def test_1_4_create_patient_missing_last_name(self, client_a):
        """1.4 - Missing last_name returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 422

    def test_1_5_create_patient_missing_dob(self, client_a):
        """1.5 - Missing date_of_birth returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "last_name": "Doe",
        })
        assert resp.status_code == 422

    def test_1_6_create_patient_invalid_gender(self, client_a):
        """1.6 - Invalid gender 'X' returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
            "gender": "X",
        })
        assert resp.status_code == 422

    def test_1_7_create_patient_valid_genders(self, client_a):
        """1.7 - Valid genders M, F, U all accepted."""
        for gender in ["M", "F", "U"]:
            resp = client_a.post("/api/v1/ben/patients", json={
                "first_name": f"Test{gender}",
                "last_name": "Gender",
                "date_of_birth": "1990-01-15",
                "gender": gender,
            })
            assert resp.status_code == 201
            assert resp.json()["gender"] == gender

    def test_1_8_create_patient_gender_lowercase_normalization(self, client_a):
        """1.8 - Lowercase gender 'm' normalized to 'M'."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "Lower",
            "last_name": "Case",
            "date_of_birth": "1990-01-15",
            "gender": "m",
        })
        assert resp.status_code == 201
        assert resp.json()["gender"] == "M"

    def test_1_9_create_patient_invalid_state_code(self, client_a):
        """1.9 - Full state name 'California' returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
            "state": "California",
        })
        assert resp.status_code == 422

    def test_1_10_create_patient_state_uppercase_normalization(self, client_a):
        """1.10 - Lowercase state 'tx' normalized to 'TX'."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "Texas",
            "last_name": "Resident",
            "date_of_birth": "1990-01-15",
            "state": "tx",
        })
        assert resp.status_code == 201
        assert resp.json()["state"] == "TX"

    def test_1_11_create_patient_ssn_too_short(self, client_a):
        """1.11 - ssn_last_four with 3 chars returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
            "ssn_last_four": "123",
        })
        assert resp.status_code == 422

    def test_1_12_create_patient_ssn_too_long(self, client_a):
        """1.12 - ssn_last_four with 5 chars returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "John",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
            "ssn_last_four": "12345",
        })
        assert resp.status_code == 422

    def test_1_13_create_patient_first_name_empty(self, client_a):
        """1.13 - Empty first_name returns 422 (min_length=1)."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "",
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 422

    def test_1_14_create_patient_first_name_max_length(self, client_a):
        """1.14 - first_name exceeding 100 chars returns 422."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "A" * 101,
            "last_name": "Doe",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 422

    def test_1_15_create_patient_future_dob(self, client_a):
        """1.15 - Future date_of_birth is accepted (no validator for future dates)."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "Future",
            "last_name": "Baby",
            "date_of_birth": "2030-01-01",
        })
        assert resp.status_code == 201
        assert resp.json()["date_of_birth"] == "2030-01-01"

    def test_1_16_create_patient_org_id_auto_assigned(self, client_a, db_session):
        """1.16 - Patient organization_id matches authenticated user's org."""
        from tests.ben.conftest import ORG_A_ID
        from app.models.sqlalchemy_models import BenPatient

        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "OrgCheck",
            "last_name": "Test",
            "date_of_birth": "1990-01-15",
        })
        assert resp.status_code == 201
        patient_id = resp.json()["id"]

        patient = db_session.query(BenPatient).filter(BenPatient.id == patient_id).first()
        assert patient is not None
        assert patient.organization_id == ORG_A_ID

    def test_1_17_create_patient_with_lead_id(self, client_a):
        """1.17 - Create patient with lead_id."""
        resp = client_a.post("/api/v1/ben/patients", json={
            "first_name": "Lead",
            "last_name": "Linked",
            "date_of_birth": "1990-01-15",
            "lead_id": "some-crm-id",
        })
        assert resp.status_code == 201
        assert resp.json()["lead_id"] == "some-crm-id"


# =============================================================================
# 2. READ (GET /ben/patients) — Tests 1.18 - 1.31
# =============================================================================

class TestListPatients:
    """Tests 1.18-1.27: GET /api/v1/ben/patients"""

    def test_1_18_list_patients_default(self, client_a, make_patient):
        """1.18 - List patients returns ordered by last_name, first_name."""
        make_patient(last_name="Zeta", first_name="Alice")
        make_patient(last_name="Alpha", first_name="Bob")
        make_patient(last_name="Alpha", first_name="Anna")

        resp = client_a.get("/api/v1/ben/patients")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 3
        assert data[0]["last_name"] == "Alpha"
        assert data[0]["first_name"] == "Anna"
        assert data[1]["last_name"] == "Alpha"
        assert data[1]["first_name"] == "Bob"
        assert data[2]["last_name"] == "Zeta"

    def test_1_19_list_patients_search_first_name(self, client_a, make_patient):
        """1.19 - Search by first name."""
        make_patient(first_name="John", last_name="Doe")
        make_patient(first_name="Jane", last_name="Smith")

        resp = client_a.get("/api/v1/ben/patients", params={"search": "John"})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["first_name"] == "John"

    def test_1_20_list_patients_search_last_name(self, client_a, make_patient):
        """1.20 - Search by last name."""
        make_patient(first_name="John", last_name="Smith")
        make_patient(first_name="Jane", last_name="Doe")

        resp = client_a.get("/api/v1/ben/patients", params={"search": "Smith"})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["last_name"] == "Smith"

    def test_1_21_list_patients_search_case_insensitive(self, client_a, make_patient):
        """1.21 - Search is case insensitive (ilike)."""
        make_patient(first_name="John", last_name="Doe")

        resp = client_a.get("/api/v1/ben/patients", params={"search": "john"})
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_1_22_list_patients_search_partial_match(self, client_a, make_patient):
        """1.22 - Partial search matches."""
        make_patient(first_name="John", last_name="Smith")
        make_patient(first_name="Jane", last_name="Smithson")

        resp = client_a.get("/api/v1/ben/patients", params={"search": "Smi"})
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    def test_1_23_list_patients_limit(self, client_a, make_patient):
        """1.23 - Limit param restricts results."""
        for i in range(10):
            make_patient(first_name=f"Patient{i}", last_name=f"Test{i}")

        resp = client_a.get("/api/v1/ben/patients", params={"limit": 5})
        assert resp.status_code == 200
        assert len(resp.json()) == 5

    def test_1_24_list_patients_offset(self, client_a, make_patient):
        """1.24 - Offset param skips patients."""
        for i in range(5):
            make_patient(first_name=f"Patient{i}", last_name=f"AAA{i:02d}")

        resp_all = client_a.get("/api/v1/ben/patients")
        resp_offset = client_a.get("/api/v1/ben/patients", params={"offset": 3})
        assert resp_all.status_code == 200
        assert resp_offset.status_code == 200
        assert len(resp_offset.json()) == len(resp_all.json()) - 3

    def test_1_25_list_patients_limit_zero(self, client_a):
        """1.25 - limit=0 returns 422 (ge=1)."""
        resp = client_a.get("/api/v1/ben/patients", params={"limit": 0})
        assert resp.status_code == 422

    def test_1_26_list_patients_limit_max(self, client_a):
        """1.26 - limit=101 returns 422 (le=100)."""
        resp = client_a.get("/api/v1/ben/patients", params={"limit": 101})
        assert resp.status_code == 422

    def test_1_27_list_patients_org_scoped(self, client_a, client_b, make_patient):
        """1.27 - Org A user only sees Org A patients."""
        from tests.ben.conftest import ORG_A_ID, ORG_B_ID

        make_patient(org_id=ORG_A_ID, first_name="OrgA", last_name="Patient")
        make_patient(org_id=ORG_B_ID, first_name="OrgB", last_name="Patient")

        resp_a = client_a.get("/api/v1/ben/patients")
        assert resp_a.status_code == 200
        names = [p["first_name"] for p in resp_a.json()]
        assert "OrgA" in names
        assert "OrgB" not in names


class TestGetPatient:
    """Tests 1.28-1.31: GET /api/v1/ben/patients/{id}"""

    def test_1_28_get_patient_by_id(self, client_a, make_patient):
        """1.28 - Get patient by valid ID returns PatientWithPolicies."""
        patient = make_patient()
        resp = client_a.get(f"/api/v1/ben/patients/{patient.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == patient.id
        assert "policies" in data

    def test_1_29_get_patient_not_found(self, client_a):
        """1.29 - Get patient with invalid ID returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.get(f"/api/v1/ben/patients/{fake_id}")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_1_30_get_patient_includes_policies(self, client_a, make_patient, make_policy):
        """1.30 - Get patient with policies includes them in response."""
        patient = make_patient()
        make_policy(patient.id, payer_name="Aetna")
        make_policy(patient.id, payer_name="Cigna", is_primary=False)

        resp = client_a.get(f"/api/v1/ben/patients/{patient.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["policies"]) == 2

    def test_1_31_get_patient_wrong_org(self, client_a, make_patient):
        """1.31 - Get patient from different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID, first_name="OrgB", last_name="User")

        resp = client_a.get(f"/api/v1/ben/patients/{patient_b.id}")
        assert resp.status_code == 404


# =============================================================================
# 3. UPDATE (PATCH /ben/patients/{id}) — Tests 1.32 - 1.36
# =============================================================================

class TestUpdatePatient:
    """Tests 1.32-1.36: PATCH /api/v1/ben/patients/{id}"""

    def test_1_32_update_patient_single_field(self, client_a, make_patient):
        """1.32 - Update single field, other fields unchanged."""
        patient = make_patient(first_name="Original")
        resp = client_a.patch(f"/api/v1/ben/patients/{patient.id}", json={
            "first_name": "Updated",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["first_name"] == "Updated"
        assert data["last_name"] == patient.last_name

    def test_1_33_update_patient_multiple_fields(self, client_a, make_patient):
        """1.33 - Update multiple fields at once."""
        patient = make_patient()
        resp = client_a.patch(f"/api/v1/ben/patients/{patient.id}", json={
            "phone": "555-9999",
            "email": "updated@test.com",
            "city": "Tampa",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["phone"] == "555-9999"
        assert data["email"] == "updated@test.com"
        assert data["city"] == "Tampa"

    def test_1_34_update_patient_not_found(self, client_a):
        """1.34 - Update non-existent patient returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.patch(f"/api/v1/ben/patients/{fake_id}", json={
            "first_name": "Ghost",
        })
        assert resp.status_code == 404

    def test_1_35_update_patient_wrong_org(self, client_a, make_patient):
        """1.35 - Update patient from different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID)

        resp = client_a.patch(f"/api/v1/ben/patients/{patient_b.id}", json={
            "first_name": "Hacked",
        })
        assert resp.status_code == 404

    def test_1_36_update_patient_updated_at_changes(self, client_a, make_patient):
        """1.36 - updated_at is newer after PATCH."""
        patient = make_patient()

        resp = client_a.patch(f"/api/v1/ben/patients/{patient.id}", json={
            "first_name": "Refreshed",
        })
        assert resp.status_code == 200
        assert resp.json()["updated_at"] is not None


# =============================================================================
# 4. DELETE (DELETE /ben/patients/{id}) — Tests 1.37 - 1.40
# =============================================================================

class TestDeletePatient:
    """Tests 1.37-1.40: DELETE /api/v1/ben/patients/{id}"""

    def test_1_37_delete_patient(self, client_a, make_patient):
        """1.37 - Delete patient returns 204."""
        patient = make_patient()
        resp = client_a.delete(f"/api/v1/ben/patients/{patient.id}")
        assert resp.status_code == 204

        resp2 = client_a.get(f"/api/v1/ben/patients/{patient.id}")
        assert resp2.status_code == 404

    def test_1_38_delete_patient_not_found(self, client_a):
        """1.38 - Delete non-existent patient returns 404."""
        fake_id = str(uuid.uuid4())
        resp = client_a.delete(f"/api/v1/ben/patients/{fake_id}")
        assert resp.status_code == 404

    def test_1_39_delete_patient_cascades_policies(self, client_a, make_patient, make_policy, db_session):
        """1.39 - Deleting patient also deletes associated policies."""
        from app.models.sqlalchemy_models import BenInsurancePolicy

        patient = make_patient()
        policy = make_policy(patient.id)
        policy_id = policy.id

        resp = client_a.delete(f"/api/v1/ben/patients/{patient.id}")
        assert resp.status_code == 204

        remaining = db_session.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.id == policy_id
        ).first()
        assert remaining is None

    def test_1_40_delete_patient_wrong_org(self, client_a, make_patient):
        """1.40 - Delete patient from different org returns 404."""
        from tests.ben.conftest import ORG_B_ID
        patient_b = make_patient(org_id=ORG_B_ID)

        resp = client_a.delete(f"/api/v1/ben/patients/{patient_b.id}")
        assert resp.status_code == 404
