"""
Tests for Salesforce Field & Stage Mapping API endpoints.

Tests the 6 endpoints in salesforce_mapping_api.py:
- GET /saas/salesforce-mapping/fields
- PUT /saas/salesforce-mapping/field-mappings
- GET /saas/salesforce-mapping/picklist-values
- PUT /saas/salesforce-mapping/stage-mappings
- GET /saas/salesforce-mapping/status
- POST /saas/salesforce-mapping/complete
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-sf-mapping-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest
from unittest.mock import patch, MagicMock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from fastapi import FastAPI
from fastapi.testclient import TestClient

# SQLite compat
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

from sqlalchemy import BigInteger

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User,
    Organization,
    OrganizationMember,
    OrganizationSalesforceObject,
    OrganizationSalesforceField,
    OrganizationStageMapping,
    RevokedToken,
)
from app.core.security import get_password_hash
from app.core.saas_security import get_current_saas_user
from app.routes import salesforce_mapping_api

# ---------------------------------------------------------------------------
# Test app setup
# ---------------------------------------------------------------------------

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    OrganizationSalesforceObject.__table__,
    OrganizationSalesforceField.__table__,
    OrganizationStageMapping.__table__,
]

app = FastAPI()
app.include_router(salesforce_mapping_api.router)

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    return engine


@pytest.fixture
def db_session(test_engine):
    """Use a connection-level transaction that rolls back after each test."""
    connection = test_engine.connect()
    transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    _mock_user = MagicMock(spec=User)
    _mock_user.id = 1
    _mock_user.email = "admin@test.com"
    _mock_user.is_active = True

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    def override_get_current_saas_user():
        return _mock_user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_saas_user] = override_get_current_saas_user
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def setup_data(db_session):
    """Create org, user, member, SF object, and SF fields."""
    # Org
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org", status="active")
    db_session.add(org)

    # User
    user = User(
        id=1,
        email="admin@test.com",
        hashed_password=get_password_hash("testpass"),
        is_active=True,
    )
    db_session.add(user)

    # Member
    member = OrganizationMember(
        id="mem-1",
        organization_id=ORG_ID,
        user_id=1,
        role="admin",
        status="active",
    )
    db_session.add(member)

    # SF Objects — Lead and Opportunity. The wizard now requires per-object
    # stage and lead-source mappings, so the fixture covers both objects.
    sf_obj = OrganizationSalesforceObject(
        id=1,
        organization_id=ORG_ID,
        object_api_name="Lead",
        object_label="Lead",
    )
    sf_opp_obj = OrganizationSalesforceObject(
        id=2,
        organization_id=ORG_ID,
        object_api_name="Opportunity",
        object_label="Opportunity",
    )
    db_session.add(sf_obj)
    db_session.add(sf_opp_obj)
    db_session.flush()

    # SF Fields
    fields = [
        OrganizationSalesforceField(
            id=10, organization_id=ORG_ID, object_id=1,
            field_api_name="Phone", field_label="Phone",
            field_type="phone", is_custom=False,
        ),
        OrganizationSalesforceField(
            id=11, organization_id=ORG_ID, object_id=1,
            field_api_name="Patient_Phone_Number__c", field_label="Patient Phone",
            field_type="phone", is_custom=True,
        ),
        OrganizationSalesforceField(
            id=12, organization_id=ORG_ID, object_id=1,
            field_api_name="Status", field_label="Lead Status",
            field_type="picklist", is_custom=False,
            picklist_values=json.dumps([
                {"value": "New", "label": "New", "active": True},
                {"value": "Viable VOB", "label": "Viable VOB", "active": True},
                {"value": "VOB", "label": "VOB", "active": True},
                {"value": "Admitted", "label": "Admitted", "active": True},
            ]),
        ),
        OrganizationSalesforceField(
            id=13, organization_id=ORG_ID, object_id=1,
            field_api_name="Email", field_label="Email",
            field_type="email", is_custom=False,
            mapped_to_standard="email", is_auto_mapped=True, mapping_confidence=1.0,
        ),
        OrganizationSalesforceField(
            id=14, organization_id=ORG_ID, object_id=1,
            field_api_name="LeadSource", field_label="Lead Source",
            field_type="picklist", is_custom=False,
            picklist_values=json.dumps([
                {"value": "Web", "label": "Web", "active": True},
                {"value": "Phone Inquiry", "label": "Phone Inquiry", "active": True},
            ]),
        ),
        OrganizationSalesforceField(
            id=20, organization_id=ORG_ID, object_id=2,
            field_api_name="StageName", field_label="Stage",
            field_type="picklist", is_custom=False,
            picklist_values=json.dumps([
                {"value": "Prospecting", "label": "Prospecting", "active": True},
                {"value": "Closed Won", "label": "Closed Won", "active": True},
            ]),
        ),
        OrganizationSalesforceField(
            id=21, organization_id=ORG_ID, object_id=2,
            field_api_name="LeadSource", field_label="Lead Source",
            field_type="picklist", is_custom=False,
            picklist_values=json.dumps([
                {"value": "Web", "label": "Web", "active": True},
            ]),
        ),
    ]
    for f in fields:
        db_session.add(f)

    db_session.commit()
    return {"org": org, "user": user, "sf_obj": sf_obj, "sf_opp_obj": sf_opp_obj, "fields": fields}


@pytest.fixture(autouse=True)
def _mock_rls():
    """Disable RLS activation for all tests (SQLite doesn't support SET LOCAL / set_config)."""
    with patch("app.routes.salesforce_mapping_api._activate_rls_for_sf"):
        yield


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestGetFields:
    def test_returns_fields(self, client, setup_data, db_session):
        resp = client.get("/saas/salesforce-mapping/fields?object_name=Lead")
        assert resp.status_code == 200
        data = resp.json()
        assert data["object_name"] == "Lead"
        # Lead fixture has 5 fields (Phone, Patient_Phone_Number__c, Status, Email, LeadSource)
        assert len(data["fields"]) == 5
        assert len(data["standard_concepts"]) > 0
        assert "caller_phone" in data["missing_required"]

    def test_returns_fields_for_multiple_objects(self, client, setup_data):
        resp = client.get("/saas/salesforce-mapping/fields?object_name=Lead,Opportunity")
        assert resp.status_code == 200
        data = resp.json()
        # 5 Lead + 2 Opportunity = 7
        assert len(data["fields"]) == 7
        # Each field should carry its parent object name
        objs = {f["object_api_name"] for f in data["fields"]}
        assert objs == {"Lead", "Opportunity"}
        # Concepts span both objects
        keys = {c["key"] for c in data["standard_concepts"]}
        assert {"lead_status", "lead_source", "opp_stage", "opp_lead_source", "caller_phone"} <= keys

    def test_404_for_missing_object(self, client, setup_data):
        resp = client.get("/saas/salesforce-mapping/fields?object_name=Contact")
        assert resp.status_code == 404


class TestSaveFieldMappings:
    def test_save_mappings(self, client, setup_data, db_session):
        resp = client.put(
            "/saas/salesforce-mapping/field-mappings",
            json={
                "mappings": [
                    {"field_id": 11, "mapped_to_standard": "caller_phone"},
                    {"field_id": 12, "mapped_to_standard": "lead_status"},
                ],
                "same_as_phone": False,
            },
        )
        assert resp.status_code == 200
        assert resp.json()["mappings_saved"] == 2

        # Verify DB
        db_session.expire_all()
        field = db_session.query(OrganizationSalesforceField).filter_by(id=11).first()
        assert field.mapped_to_standard == "caller_phone"
        assert field.is_auto_mapped is False
        assert field.mapping_confidence == 1.0

    def test_same_as_phone(self, client, setup_data, db_session):
        resp = client.put(
            "/saas/salesforce-mapping/field-mappings",
            json={
                "mappings": [
                    {"field_id": 12, "mapped_to_standard": "lead_status"},
                ],
                "same_as_phone": True,
            },
        )
        assert resp.status_code == 200
        # Phone field should now have caller_phone
        db_session.expire_all()
        phone_field = db_session.query(OrganizationSalesforceField).filter_by(id=10).first()
        assert phone_field.mapped_to_standard == "caller_phone"

    def test_rejects_duplicate_concepts(self, client, setup_data):
        resp = client.put(
            "/saas/salesforce-mapping/field-mappings",
            json={
                "mappings": [
                    {"field_id": 10, "mapped_to_standard": "caller_phone"},
                    {"field_id": 11, "mapped_to_standard": "caller_phone"},
                ],
                "same_as_phone": False,
            },
        )
        assert resp.status_code == 400

    def test_rejects_invalid_concept(self, client, setup_data):
        resp = client.put(
            "/saas/salesforce-mapping/field-mappings",
            json={
                "mappings": [
                    {"field_id": 10, "mapped_to_standard": "invalid_concept"},
                ],
                "same_as_phone": False,
            },
        )
        assert resp.status_code == 422  # Pydantic validation


class TestGetPicklistValues:
    def test_returns_picklist(self, client, setup_data):
        resp = client.get("/saas/salesforce-mapping/picklist-values?field_id=12")
        assert resp.status_code == 200
        data = resp.json()
        assert data["field_api_name"] == "Status"
        assert len(data["values"]) == 4
        assert "new" in data["standard_stages"]

    def test_404_for_missing_field(self, client, setup_data):
        resp = client.get("/saas/salesforce-mapping/picklist-values?field_id=999")
        assert resp.status_code == 404


class TestSaveStageMappings:
    def test_save_stage_mappings(self, client, setup_data, db_session):
        resp = client.put(
            "/saas/salesforce-mapping/stage-mappings",
            json={
                "source_field_id": 12,
                "mappings": [
                    {"source_value": "New", "standard_stage": "new"},
                    {"source_value": "Viable VOB", "standard_stage": "viable_vob"},
                    {"source_value": "VOB", "standard_stage": "pending_vob"},
                    {"source_value": "Admitted", "standard_stage": "admitted"},
                ],
            },
        )
        assert resp.status_code == 200
        assert resp.json()["mappings_saved"] == 4

        # Verify DB
        db_session.expire_all()
        count = db_session.query(OrganizationStageMapping).filter_by(
            organization_id=ORG_ID, source_field_id=12
        ).count()
        assert count == 4

    def test_rejects_invalid_stage(self, client, setup_data):
        resp = client.put(
            "/saas/salesforce-mapping/stage-mappings",
            json={
                "source_field_id": 12,
                "mappings": [
                    {"source_value": "New", "standard_stage": "invalid_stage"},
                ],
            },
        )
        assert resp.status_code == 422


class TestMappingStatus:
    def test_incomplete_status(self, client, setup_data):
        resp = client.get("/saas/salesforce-mapping/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["field_mapping_complete"] is False
        assert "caller_phone" in data["missing_required_fields"]
        assert data["completed_at"] is None


class TestCompleteMapping:
    def test_rejects_if_missing_required(self, client, setup_data):
        resp = client.post("/saas/salesforce-mapping/complete")
        assert resp.status_code == 400
        assert "missing" in resp.json()["detail"].lower()

    def test_completes_when_required_mapped(self, client, setup_data, db_session):
        # All five concepts (caller_phone, lead_status, lead_source, opp_stage,
        # opp_lead_source) are required. Map them on the fixture rows.
        for fid, concept in [
            (11, "caller_phone"),
            (12, "lead_status"),
            (14, "lead_source"),
            (20, "opp_stage"),
            (21, "opp_lead_source"),
        ]:
            f = db_session.query(OrganizationSalesforceField).filter_by(id=fid).first()
            f.mapped_to_standard = concept
            f.is_auto_mapped = False
        db_session.flush()

        with patch("app.workers.celery_app.celery_app") as mock_celery:
            mock_celery.send_task = MagicMock()
            resp = client.post("/saas/salesforce-mapping/complete")

        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
        assert resp.json()["completed_at"] is not None

        # Verify org updated
        db_session.expire_all()
        org = db_session.query(Organization).filter_by(id=ORG_ID).first()
        assert org.sf_mapping_completed_at is not None
