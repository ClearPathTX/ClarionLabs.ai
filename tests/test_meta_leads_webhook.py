"""
Tests for Meta Leads Webhook API and Celery tasks.

Covers:
- Webhook GET verification (valid/invalid token)
- Webhook POST signature validation
- Webhook dispatch → Celery task
- Page-to-org resolution
- Lead fetch and store (mocked Meta API)
- Deduplication
- Promote to dialer
- Lead management CRUD
"""

import os
import hashlib
import hmac as hmac_module
import json
import time as time_module

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-meta-leads-webhook-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("META_WEBHOOK_VERIFY_TOKEN", "test-verify-token")
os.environ.setdefault("META_APP_SECRET", "test-app-secret")

import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger

from fastapi import FastAPI
from fastapi.testclient import TestClient

# SQLite compatibility
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

import json as _json
_orig_array_bind = ARRAY.bind_processor
_orig_array_result = ARRAY.result_processor

def _array_bind_sqlite(self, dialect):
    if dialect.name == "sqlite":
        def process(value):
            return _json.dumps(value) if value is not None else None
        return process
    if _orig_array_bind:
        return _orig_array_bind(self, dialect)
    return None

def _array_result_sqlite(self, dialect, coltype):
    if dialect.name == "sqlite":
        def process(value):
            return _json.loads(value) if value is not None else None
        return process
    if _orig_array_result:
        return _orig_array_result(self, dialect, coltype)
    return None

ARRAY.bind_processor = _array_bind_sqlite
ARRAY.result_processor = _array_result_sqlite

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, OrganizationOAuthConnection,
    OrganizationMetaPage, OrganizationMetaLead, PowerDialerLead,
)
from app.core.security import create_access_token, get_password_hash
from app.routes import meta_leads_webhook_api

# Constants
ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
PAGE_RECORD_ID = "00000000-0000-4000-b000-bbbbbbbb0001"
CONNECTION_ID = "00000000-0000-4000-c000-cccccccc0001"
META_APP_SECRET = "test-app-secret"
META_VERIFY_TOKEN = "test-verify-token"

# Test tables
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    OrganizationOAuthConnection.__table__,
    OrganizationMetaPage.__table__,
    OrganizationMetaLead.__table__,
    PowerDialerLead.__table__,
]


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield engine


@pytest.fixture(scope="session")
def session_factory(test_engine):
    return sessionmaker(bind=test_engine)


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def app(db):
    test_app = FastAPI()
    test_app.include_router(meta_leads_webhook_api.router)

    def override_get_db():
        yield db

    test_app.dependency_overrides[get_db] = override_get_db
    return test_app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture(autouse=True)
def seed_data(db):
    """Create base test data."""
    # Clean up first
    db.query(OrganizationMetaLead).delete()
    db.query(OrganizationMetaPage).delete()
    db.query(PowerDialerLead).delete()
    db.query(OrganizationOAuthConnection).delete()
    db.query(OrganizationMember).delete()
    db.query(User).filter(User.id == 999).delete()
    db.query(Organization).filter(Organization.id == ORG_ID).delete()
    db.commit()

    # Create org
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org", status="active")
    db.add(org)
    db.flush()

    # Create user
    user = User(
        id=999,
        email="test@test.com",
        email_hash="testhash",
        hashed_password=get_password_hash("password"),
        is_active=True,
    )
    db.add(user)
    db.flush()

    # Create org member
    member = OrganizationMember(
        id="member-001",
        organization_id=ORG_ID,
        user_id=999,
        role="admin",
        status="active",
    )
    db.add(member)

    # Create OAuth connection
    connection = OrganizationOAuthConnection(
        id=CONNECTION_ID,
        organization_id=ORG_ID,
        service="meta_ads",
        is_connected=True,
        is_healthy=True,
        connected_at=datetime.utcnow(),
    )
    db.add(connection)
    db.flush()

    # Create a connected page
    page = OrganizationMetaPage(
        id=PAGE_RECORD_ID,
        organization_id=ORG_ID,
        oauth_connection_id=CONNECTION_ID,
        page_id="12345",
        page_name="Test Page",
        is_active=True,
        is_subscribed=True,
        leads_count=0,
    )
    # Set a fake token
    page.set_page_access_token("fake-page-token-123")
    db.add(page)
    db.commit()

    yield

    # Cleanup is handled by rollback in the db fixture


@pytest.fixture
def auth_headers():
    token = create_access_token(data={"user_id": 999, "org_id": ORG_ID})
    return {"Authorization": f"Bearer {token}"}


def _make_signature(body: bytes) -> str:
    """Generate valid HMAC signature for webhook payload."""
    sig = hmac_module.new(
        META_APP_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()
    return f"sha256={sig}"


# =============================================================================
# Webhook Verification Tests
# =============================================================================

class TestWebhookVerification:
    @patch("app.routes.meta_leads_webhook_api.META_WEBHOOK_VERIFY_TOKEN", META_VERIFY_TOKEN)
    def test_verify_valid_token(self, client):
        response = client.get(
            "/meta-leads-webhook/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": META_VERIFY_TOKEN,
                "hub.challenge": "test-challenge-123",
            },
        )
        assert response.status_code == 200
        assert response.text == "test-challenge-123"

    def test_verify_invalid_token(self, client):
        response = client.get(
            "/meta-leads-webhook/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong-token",
                "hub.challenge": "test-challenge",
            },
        )
        assert response.status_code == 403

    @patch("app.routes.meta_leads_webhook_api.META_WEBHOOK_VERIFY_TOKEN", META_VERIFY_TOKEN)
    def test_verify_wrong_mode(self, client):
        response = client.get(
            "/meta-leads-webhook/webhook",
            params={
                "hub.mode": "unsubscribe",
                "hub.verify_token": META_VERIFY_TOKEN,
                "hub.challenge": "test-challenge",
            },
        )
        assert response.status_code == 403


# =============================================================================
# Webhook POST Tests
# =============================================================================

class TestWebhookPost:
    def _make_leadgen_payload(self, page_id="12345", leadgen_id="lead_001", form_id="form_001", entry_time=None):
        ts = entry_time if entry_time is not None else int(time_module.time())
        return {
            "object": "page",
            "entry": [{
                "id": page_id,
                "time": ts,
                "changes": [{
                    "field": "leadgen",
                    "value": {
                        "leadgen_id": leadgen_id,
                        "page_id": page_id,
                        "form_id": form_id,
                        "created_time": ts,
                    }
                }]
            }]
        }

    @patch("app.routes.meta_leads_webhook_api.get_redis_client", return_value=None)
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_webhook_dispatches_task(self, mock_task, mock_get_session, mock_redis, client, db):
        mock_get_session.return_value = db
        mock_task.delay = MagicMock()

        payload = self._make_leadgen_payload()
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["dispatched"] == 1

        mock_task.delay.assert_called_once_with(
            leadgen_id="lead_001",
            page_id="12345",
            form_id="form_001",
            organization_id=ORG_ID,
            page_record_id=PAGE_RECORD_ID,
        )

    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    def test_webhook_invalid_signature(self, client):
        payload = self._make_leadgen_payload()
        body = json.dumps(payload).encode()

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": "sha256=invalidsignature",
            },
        )
        assert response.status_code == 403

    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    def test_webhook_missing_signature(self, client):
        payload = self._make_leadgen_payload()
        body = json.dumps(payload).encode()

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 403

    @patch("app.routes.meta_leads_webhook_api.get_redis_client", return_value=None)
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_webhook_unknown_page_ignored(self, mock_task, mock_get_session, mock_redis, client, db):
        mock_get_session.return_value = db
        mock_task.delay = MagicMock()

        payload = self._make_leadgen_payload(page_id="99999")
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )

        assert response.status_code == 200
        assert response.json()["dispatched"] == 0
        mock_task.delay.assert_not_called()

    @patch("app.routes.meta_leads_webhook_api.get_redis_client", return_value=None)
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_webhook_non_page_object_ignored(self, mock_task, mock_get_session, mock_redis, client, db):
        mock_get_session.return_value = db

        payload = {"object": "user", "entry": []}
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "ignored"


# =============================================================================
# Celery Task Tests
# =============================================================================

class TestFetchAndStoreTask:
    @patch("app.workers.meta_leads_webhook_tasks._fetch_lead_from_meta")
    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_stores_lead_successfully(self, mock_get_session, mock_fetch, db):
        mock_get_session.return_value = db
        mock_fetch.return_value = {
            "id": "lead_100",
            "created_time": "2026-03-19T10:00:00+0000",
            "ad_id": "ad_1",
            "ad_name": "Test Ad",
            "campaign_id": "camp_1",
            "campaign_name": "Test Campaign",
            "form_id": "form_1",
            "form_name": "Test Form",
            "platform": "fb",
            "is_organic": False,
            "field_data": [
                {"name": "full_name", "values": ["John Doe"]},
                {"name": "phone_number", "values": ["555-123-4567"]},
                {"name": "email", "values": ["john@example.com"]},
                {"name": "state", "values": ["California"]},
                {"name": "city", "values": ["Los Angeles"]},
            ],
        }

        from app.workers.meta_leads_webhook_tasks import fetch_and_store_meta_lead

        # Call the task synchronously
        fetch_and_store_meta_lead(
            leadgen_id="lead_100",
            page_id="12345",
            form_id="form_1",
            organization_id=ORG_ID,
            page_record_id=PAGE_RECORD_ID,
        )

        # Verify lead was stored
        lead = db.query(OrganizationMetaLead).filter(
            OrganizationMetaLead.meta_lead_id == "lead_100"
        ).first()

        assert lead is not None
        assert lead.organization_id == ORG_ID
        assert lead.page_id == "12345"
        assert lead.form_id == "form_1"
        assert lead.campaign_name == "Test Campaign"
        assert lead.status == "new"
        assert lead.platform == "fb"

    @patch("app.workers.meta_leads_webhook_tasks._fetch_lead_from_meta")
    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_skips_duplicate_lead(self, mock_get_session, mock_fetch, db):
        mock_get_session.return_value = db

        # Create existing lead
        existing = OrganizationMetaLead(
            organization_id=ORG_ID,
            meta_lead_id="lead_dup",
            page_id="12345",
            status="new",
        )
        db.add(existing)
        db.commit()

        from app.workers.meta_leads_webhook_tasks import fetch_and_store_meta_lead

        fetch_and_store_meta_lead(
            leadgen_id="lead_dup",
            page_id="12345",
            form_id="form_1",
            organization_id=ORG_ID,
            page_record_id=PAGE_RECORD_ID,
        )

        # Should not have called the API
        mock_fetch.assert_not_called()


# =============================================================================
# Lead Management Tests
# =============================================================================

class TestLeadManagement:
    def _create_test_lead(self, db, meta_lead_id="lead_mgmt_1", status="new"):
        lead = OrganizationMetaLead(
            organization_id=ORG_ID,
            meta_lead_id=meta_lead_id,
            page_id="12345",
            form_id="form_1",
            full_name="Test Lead",
            phone_number="5551234567",
            email="test@lead.com",
            status=status,
            platform="fb",
            created_time=datetime.utcnow(),
        )
        db.add(lead)
        db.commit()
        db.refresh(lead)
        return lead

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_list_leads(self, mock_tenant, client, db, auth_headers):
        mock_tenant.return_value = MagicMock(org_id=ORG_ID)
        self._create_test_lead(db, "lead_list_1")
        self._create_test_lead(db, "lead_list_2", status="contacted")

        # Override tenant context dependency
        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.get("/meta-leads-webhook/leads/", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 2

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_get_lead(self, mock_tenant, client, db, auth_headers):
        lead = self._create_test_lead(db, "lead_get_1")

        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.get(f"/meta-leads-webhook/leads/{lead.id}", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["meta_lead_id"] == "lead_get_1"

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_update_lead_status(self, mock_tenant, client, db, auth_headers):
        lead = self._create_test_lead(db, "lead_update_1")

        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.patch(
            f"/meta-leads-webhook/leads/{lead.id}",
            json={"status": "contacted"},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert response.json()["status"] == "contacted"

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_promote_to_dialer(self, mock_tenant, client, db, auth_headers):
        lead = self._create_test_lead(db, "lead_promote_1")

        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.post(
            f"/meta-leads-webhook/leads/{lead.id}/promote",
            json={"facility_name": "Test Facility"},
            headers=auth_headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "promoted"
        assert data["dialer_lead_id"] > 0

        # Verify meta lead was updated
        db.refresh(lead)
        assert lead.status == "promoted"
        assert lead.promoted_lead_id == data["dialer_lead_id"]

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_promote_already_promoted(self, mock_tenant, client, db, auth_headers):
        lead = self._create_test_lead(db, "lead_promote_dup")
        lead.promoted_lead_id = 1
        db.commit()

        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.post(
            f"/meta-leads-webhook/leads/{lead.id}/promote",
            json={},
            headers=auth_headers,
        )
        assert response.status_code == 409

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_lead_not_found(self, mock_tenant, client, auth_headers):
        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.get("/meta-leads-webhook/leads/99999", headers=auth_headers)
        assert response.status_code == 404


# =============================================================================
# Backfill Task Tests
# =============================================================================

MOCK_FORMS_RESPONSE = {
    "data": [
        {"id": "form_bf_1", "name": "Contact Form"},
        {"id": "form_bf_2", "name": "Quote Request"},
    ],
    "paging": {},
}

MOCK_LEADS_RESPONSE = {
    "data": [
        {
            "id": "lead_bf_1",
            "created_time": "2026-01-15T10:00:00+0000",
            "form_id": "form_bf_1",
            "form_name": "Contact Form",
            "platform": "fb",
            "is_organic": False,
            "field_data": [
                {"name": "full_name", "values": ["Alice Smith"]},
                {"name": "phone_number", "values": ["555-111-2222"]},
                {"name": "email", "values": ["alice@example.com"]},
            ],
        },
        {
            "id": "lead_bf_2",
            "created_time": "2026-02-20T14:30:00+0000",
            "form_id": "form_bf_1",
            "form_name": "Contact Form",
            "platform": "fb",
            "is_organic": False,
            "field_data": [
                {"name": "full_name", "values": ["Bob Jones"]},
                {"name": "phone_number", "values": ["555-333-4444"]},
            ],
        },
    ],
    "paging": {},
}


class TestBackfillTask:
    @patch("app.workers.meta_leads_webhook_tasks._fetch_page_lead_forms")
    @patch("app.workers.meta_leads_webhook_tasks._fetch_form_leads_for_org")
    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_backfill_stores_leads(self, mock_get_session, mock_fetch_leads, mock_fetch_forms, db):
        mock_get_session.return_value = db
        mock_fetch_forms.return_value = MOCK_FORMS_RESPONSE["data"]
        # First form returns leads, second returns empty
        mock_fetch_leads.side_effect = [MOCK_LEADS_RESPONSE["data"], []]

        from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page

        result = backfill_meta_leads_for_page(
            page_record_id=PAGE_RECORD_ID,
            organization_id=ORG_ID,
            since_timestamp=None,
            until_timestamp=None,
        )

        assert result["synced"] == 2
        assert result["skipped"] == 0
        assert result["forms_processed"] == 2

        # Verify leads in DB
        leads = db.query(OrganizationMetaLead).filter(
            OrganizationMetaLead.organization_id == ORG_ID,
            OrganizationMetaLead.meta_lead_id.in_(["lead_bf_1", "lead_bf_2"]),
        ).all()
        assert len(leads) == 2

    @patch("app.workers.meta_leads_webhook_tasks._fetch_page_lead_forms")
    @patch("app.workers.meta_leads_webhook_tasks._fetch_form_leads_for_org")
    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_backfill_deduplicates(self, mock_get_session, mock_fetch_leads, mock_fetch_forms, db):
        mock_get_session.return_value = db
        mock_fetch_forms.return_value = [{"id": "form_dup_1", "name": "Form"}]
        mock_fetch_leads.return_value = MOCK_LEADS_RESPONSE["data"]

        from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page

        # First run
        result1 = backfill_meta_leads_for_page(
            page_record_id=PAGE_RECORD_ID,
            organization_id=ORG_ID,
        )
        assert result1["synced"] == 2

        # Second run — same leads should be skipped
        mock_fetch_leads.return_value = MOCK_LEADS_RESPONSE["data"]
        result2 = backfill_meta_leads_for_page(
            page_record_id=PAGE_RECORD_ID,
            organization_id=ORG_ID,
        )
        assert result2["synced"] == 0
        assert result2["skipped"] == 2

    @patch("app.workers.meta_leads_webhook_tasks._fetch_form_leads_for_org")
    @patch("app.workers.meta_leads_webhook_tasks._fetch_page_lead_forms")
    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_backfill_with_since_timestamp(self, mock_get_session, mock_fetch_forms, mock_fetch_leads, db):
        mock_get_session.return_value = db
        mock_fetch_forms.return_value = [{"id": "form_ts_1", "name": "Form"}]
        mock_fetch_leads.return_value = []

        from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page

        since_ts = 1704067200  # 2024-01-01

        backfill_meta_leads_for_page(
            page_record_id=PAGE_RECORD_ID,
            organization_id=ORG_ID,
            since_timestamp=since_ts,
        )

        # Verify since_timestamp was passed to the fetch function
        mock_fetch_leads.assert_called_once_with("form_ts_1", mock_fetch_leads.call_args[0][1], since_ts, None)

    @patch("app.workers.meta_leads_webhook_tasks._fetch_page_lead_forms")
    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_backfill_no_forms(self, mock_get_session, mock_fetch_forms, db):
        mock_get_session.return_value = db
        mock_fetch_forms.return_value = []

        from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page

        result = backfill_meta_leads_for_page(
            page_record_id=PAGE_RECORD_ID,
            organization_id=ORG_ID,
        )

        assert result["forms_processed"] == 0
        assert result["synced"] == 0

    @patch("app.workers.meta_leads_webhook_tasks.get_unscoped_session")
    def test_backfill_missing_page_record(self, mock_get_session, db):
        mock_get_session.return_value = db

        from app.workers.meta_leads_webhook_tasks import backfill_meta_leads_for_page

        result = backfill_meta_leads_for_page(
            page_record_id="nonexistent-id",
            organization_id=ORG_ID,
        )

        assert result["error"] == "page_record_not_found"


# =============================================================================
# Backfill Endpoint Tests
# =============================================================================

class TestBackfillEndpoint:
    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    @patch("app.workers.meta_leads_webhook_tasks.backfill_meta_leads_for_page")
    def test_backfill_endpoint_starts_task(self, mock_task, mock_tenant, client, db, auth_headers):
        mock_tenant.return_value = MagicMock(org_id=ORG_ID)
        mock_task.delay = MagicMock(return_value=MagicMock(id="task-123"))

        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        with patch("app.routes.meta_leads_webhook_api.redis_lib") as mock_redis_mod:
            mock_redis = MagicMock()
            mock_redis.get.return_value = None
            mock_redis_mod.from_url.return_value = mock_redis

            response = client.post(
                "/meta-leads-webhook/pages/12345/backfill",
                json={"since_date": "2025-06-01"},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["task_id"] == "task-123"
        assert data["status"] == "started"
        assert data["since_date"] == "2025-06-01"
        mock_task.delay.assert_called_once()

    @patch("app.routes.meta_leads_webhook_api.get_tenant_context")
    def test_backfill_endpoint_page_not_found(self, mock_tenant, client, auth_headers):
        from app.core.tenant import get_tenant_context
        client.app.dependency_overrides[get_tenant_context] = lambda: MagicMock(org_id=ORG_ID)

        response = client.post(
            "/meta-leads-webhook/pages/99999/backfill",
            json={},
            headers=auth_headers,
        )
        assert response.status_code == 404


# =============================================================================
# Replay Attack Prevention Tests
# =============================================================================

class TestWebhookReplayPrevention(TestWebhookPost):
    """Tests for timestamp validation, Redis idempotency, and rate limiting."""

    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    def test_old_timestamp_rejected(self, client):
        """Requests older than tolerance (5 min) should be rejected with 403."""
        ten_minutes_ago = int(time_module.time()) - 600
        payload = self._make_leadgen_payload(entry_time=ten_minutes_ago)
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )
        assert response.status_code == 403
        assert "too old" in response.json()["detail"].lower()

    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    def test_future_timestamp_rejected(self, client):
        """Requests with timestamps >60s in the future should be rejected."""
        five_minutes_ahead = int(time_module.time()) + 300
        payload = self._make_leadgen_payload(entry_time=five_minutes_ahead)
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )
        assert response.status_code == 403
        assert "timestamp" in response.json()["detail"].lower()

    @patch("app.routes.meta_leads_webhook_api.get_redis_client", return_value=None)
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_recent_timestamp_accepted(self, mock_task, mock_get_session, mock_redis, client, db):
        """Requests with current timestamps should be accepted."""
        mock_get_session.return_value = db
        mock_task.delay = MagicMock()

        payload = self._make_leadgen_payload()  # uses time.time() by default
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )
        assert response.status_code == 200
        assert response.json()["dispatched"] == 1

    @patch("app.routes.meta_leads_webhook_api.get_redis_client")
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_redis_catches_duplicate_leadgen_id(self, mock_task, mock_get_session, mock_redis_fn, client, db):
        """Duplicate leadgen_id in Redis should be skipped (dispatched=0)."""
        mock_get_session.return_value = db
        mock_task.delay = MagicMock()

        mock_redis = MagicMock()
        mock_redis.exists.return_value = True
        mock_redis_fn.return_value = mock_redis

        payload = self._make_leadgen_payload()
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )
        assert response.status_code == 200
        assert response.json()["dispatched"] == 0
        mock_task.delay.assert_not_called()

    @patch("app.routes.meta_leads_webhook_api.get_redis_client")
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_redis_marks_after_dispatch(self, mock_task, mock_get_session, mock_redis_fn, client, db):
        """After successful dispatch, Redis key should be set with TTL."""
        mock_get_session.return_value = db
        mock_task.delay = MagicMock()

        mock_redis = MagicMock()
        mock_redis.exists.return_value = False
        mock_redis_fn.return_value = mock_redis

        payload = self._make_leadgen_payload()
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )
        assert response.status_code == 200
        assert response.json()["dispatched"] == 1

        # Verify Redis setex was called with the leadgen_id key
        mock_redis.setex.assert_called_once()
        call_args = mock_redis.setex.call_args
        assert "meta_webhook:lead_001" in call_args[0][0]
        assert call_args[0][1] == 3600  # 1 hour TTL

    @patch("app.routes.meta_leads_webhook_api.get_redis_client", return_value=None)
    @patch("app.routes.meta_leads_webhook_api.get_unscoped_session")
    @patch("app.routes.meta_leads_webhook_api.META_APP_SECRET", META_APP_SECRET)
    @patch("app.workers.meta_leads_webhook_tasks.fetch_and_store_meta_lead")
    def test_works_without_redis(self, mock_task, mock_get_session, mock_redis, client, db):
        """Webhook should still process when Redis is unavailable (graceful degradation)."""
        mock_get_session.return_value = db
        mock_task.delay = MagicMock()

        payload = self._make_leadgen_payload()
        body = json.dumps(payload).encode()
        signature = _make_signature(body)

        response = client.post(
            "/meta-leads-webhook/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": signature,
            },
        )
        assert response.status_code == 200
        assert response.json()["dispatched"] == 1
        mock_task.delay.assert_called_once()
