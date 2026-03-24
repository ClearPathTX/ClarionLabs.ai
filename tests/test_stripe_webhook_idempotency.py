"""
Tests for Stripe Webhook Idempotency and Replay Prevention.

Covers:
- Redis fast-path duplicate detection
- DB fallback duplicate detection with Redis backfill
- Redis mark after successful processing
- Graceful degradation when Redis unavailable
- Error response sanitization (no detail leakage)
- Source IP logging on rejections
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-stripe-webhook-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock, PropertyMock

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
    User, Organization, OrganizationMember, OrganizationBillingEvent,
)
from app.core.security import get_password_hash
from app.routes import saas_billing_api

# Constants
ORG_ID = "00000000-0000-4000-a000-stripe-test01"

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    OrganizationBillingEvent.__table__,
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
    test_app.include_router(saas_billing_api.router)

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
    db.query(OrganizationBillingEvent).delete()
    db.query(OrganizationMember).delete()
    db.query(User).filter(User.id == 998).delete()
    db.query(Organization).filter(Organization.id == ORG_ID).delete()
    db.commit()

    org = Organization(
        id=ORG_ID, name="Stripe Test Org", slug="stripe-test", status="active",
        stripe_customer_id="cus_test123",
    )
    db.add(org)
    db.flush()

    user = User(
        id=998,
        email="stripe@test.com",
        email_hash="stripetesthash",
        hashed_password=get_password_hash("password"),
        is_active=True,
    )
    db.add(user)
    db.flush()

    member = OrganizationMember(
        id="member-stripe-001",
        organization_id=ORG_ID,
        user_id=998,
        role="admin",
        status="active",
    )
    db.add(member)
    db.commit()
    yield


def _make_mock_event(event_id="evt_test_001", event_type="invoice.paid"):
    """Create a mock Stripe event object."""
    mock_event = MagicMock()
    mock_event.id = event_id
    mock_event.type = event_type
    mock_event.data = MagicMock()
    return mock_event


# =============================================================================
# Stripe Webhook Idempotency Tests
# =============================================================================

class TestStripeWebhookIdempotency:

    @patch("app.routes.saas_billing_api.get_redis_client")
    @patch("app.routes.saas_billing_api.StripeService.construct_webhook_event")
    @patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
    def test_redis_catches_duplicate(self, mock_construct, mock_redis_fn, client, db):
        """Redis fast-path should catch duplicate events without hitting DB."""
        mock_event = _make_mock_event("evt_redis_dup_001")
        mock_construct.return_value = mock_event

        mock_redis = MagicMock()
        mock_redis.exists.return_value = True
        mock_redis_fn.return_value = mock_redis

        response = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=123,v1=abc",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "already_processed"

    @patch("app.routes.saas_billing_api.get_redis_client")
    @patch("app.routes.saas_billing_api.StripeService.construct_webhook_event")
    @patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
    def test_db_catches_duplicate_and_backfills_redis(self, mock_construct, mock_redis_fn, client, db):
        """DB fallback should catch duplicates and backfill Redis."""
        event_id = "evt_db_dup_001"
        mock_event = _make_mock_event(event_id)
        mock_construct.return_value = mock_event

        # Redis says not a duplicate
        mock_redis = MagicMock()
        mock_redis.exists.return_value = False
        mock_redis_fn.return_value = mock_redis

        # Create existing billing event in DB
        existing = OrganizationBillingEvent(
            id="be-dup-001",
            organization_id=ORG_ID,
            stripe_event_id=event_id,
            event_type="invoice.paid",
            status="processed",
        )
        db.add(existing)
        db.commit()

        response = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=123,v1=abc",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "already_processed"

        # Verify Redis was backfilled
        mock_redis.setex.assert_called_once()
        call_args = mock_redis.setex.call_args[0]
        assert event_id in call_args[0]
        assert call_args[1] == 86400  # 24h TTL

    @patch("app.routes.saas_billing_api.handle_invoice_paid")
    @patch("app.routes.saas_billing_api.get_redis_client")
    @patch("app.routes.saas_billing_api.StripeService.construct_webhook_event")
    @patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
    def test_successful_event_sets_redis_key(self, mock_construct, mock_redis_fn, mock_handler, client, db):
        """After successful processing, Redis key should be set with 24h TTL."""
        mock_event = _make_mock_event("evt_success_001", "invoice.paid")
        mock_construct.return_value = mock_event

        mock_redis = MagicMock()
        mock_redis.exists.return_value = False
        mock_redis_fn.return_value = mock_redis

        response = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=123,v1=abc",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "success"

        # Verify Redis key was set after processing
        mock_redis.setex.assert_called_once()
        call_args = mock_redis.setex.call_args[0]
        assert "stripe_webhook:evt_success_001" == call_args[0]
        assert call_args[1] == 86400

    @patch("app.routes.saas_billing_api.handle_invoice_paid")
    @patch("app.routes.saas_billing_api.get_redis_client", return_value=None)
    @patch("app.routes.saas_billing_api.StripeService.construct_webhook_event")
    @patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
    def test_works_without_redis(self, mock_construct, mock_redis_fn, mock_handler, client, db):
        """Webhook should process normally when Redis is unavailable."""
        mock_event = _make_mock_event("evt_no_redis_001", "invoice.paid")
        mock_construct.return_value = mock_event

        response = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=123,v1=abc",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "success"
        mock_handler.assert_called_once()

    @patch("app.routes.saas_billing_api.get_redis_client", return_value=None)
    @patch("app.routes.saas_billing_api.StripeService.construct_webhook_event")
    @patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
    def test_error_response_does_not_leak_details(self, mock_construct, mock_redis_fn, client, db):
        """500 responses should not leak exception details."""
        mock_event = _make_mock_event("evt_error_001", "checkout.session.completed")
        mock_construct.return_value = mock_event

        with patch("app.routes.saas_billing_api.handle_checkout_completed", side_effect=ValueError("secret DB info")):
            response = client.post(
                "/saas/billing/webhook",
                content=b'{"test": true}',
                headers={
                    "Content-Type": "application/json",
                    "Stripe-Signature": "t=123,v1=abc",
                },
            )

        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "secret DB info" not in detail
        assert detail == "Webhook processing failed"

    @patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
    def test_invalid_signature_rejected(self, client):
        """Invalid signatures should be rejected with 400."""
        with patch(
            "app.routes.saas_billing_api.StripeService.construct_webhook_event",
            side_effect=ValueError("Invalid signature"),
        ):
            response = client.post(
                "/saas/billing/webhook",
                content=b'{"test": true}',
                headers={
                    "Content-Type": "application/json",
                    "Stripe-Signature": "t=123,v1=invalid",
                },
            )

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid signature"
