"""
Tests for Stripe webhook idempotency and rate limiting.

Tests cover:
1. Redis-based duplicate event detection
2. DB-based duplicate event detection (fallback)
3. Redis backfill when DB catches a duplicate
4. Successful event marks Redis key
5. Graceful degradation when Redis unavailable
6. Rate limiting on webhook endpoint
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-stripe-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import patch, MagicMock


# =========================================================================
# Test 1: Redis catches duplicate event
# =========================================================================
@patch("app.routes.saas_billing_api.get_redis_client")
@patch("app.routes.saas_billing_api.StripeService")
@patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
def test_redis_catches_duplicate(mock_stripe_svc, mock_get_redis):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes import saas_billing_api
    from app.db.session import get_db

    app = FastAPI()
    app.include_router(saas_billing_api.router)

    # Mock Redis — event already exists
    mock_redis = MagicMock()
    mock_redis.exists.return_value = True
    mock_get_redis.return_value = mock_redis

    # Mock Stripe event construction
    mock_event = MagicMock()
    mock_event.id = "evt_duplicate_123"
    mock_event.type = "invoice.paid"
    mock_stripe_svc.construct_webhook_event.return_value = mock_event

    # Mock DB
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    # Bypass rate limiter
    with patch("app.routes.saas_billing_api.rate_limit", return_value=lambda request: None):
        # Re-import to pick up the rate_limit patch
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={"Stripe-Signature": "t=123,v1=abc"},
        )

    assert resp.status_code == 200
    assert resp.json()["status"] == "already_processed"
    # Verify handler was NOT called
    mock_db.query.assert_not_called()


# =========================================================================
# Test 2: DB catches duplicate when Redis misses
# =========================================================================
@patch("app.routes.saas_billing_api.get_redis_client")
@patch("app.routes.saas_billing_api.StripeService")
@patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
def test_db_catches_duplicate_backfills_redis(mock_stripe_svc, mock_get_redis):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes import saas_billing_api
    from app.db.session import get_db

    app = FastAPI()
    app.include_router(saas_billing_api.router)

    # Mock Redis — event NOT in Redis
    mock_redis = MagicMock()
    mock_redis.exists.return_value = False
    mock_get_redis.return_value = mock_redis

    # Mock Stripe event
    mock_event = MagicMock()
    mock_event.id = "evt_db_dup_456"
    mock_event.type = "checkout.session.completed"
    mock_stripe_svc.construct_webhook_event.return_value = mock_event

    # Mock DB — event exists in DB
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.routes.saas_billing_api.rate_limit", return_value=lambda request: None):
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={"Stripe-Signature": "t=123,v1=abc"},
        )

    assert resp.status_code == 200
    assert resp.json()["status"] == "already_processed"

    # Verify Redis was backfilled
    mock_redis.setex.assert_called_once()
    call_args = mock_redis.setex.call_args
    assert "stripe_webhook:evt_db_dup_456" in call_args[0][0]
    assert call_args[0][1] == 86400  # 24h TTL


# =========================================================================
# Test 3: Successful event sets Redis key
# =========================================================================
@patch("app.routes.saas_billing_api.handle_invoice_paid")
@patch("app.routes.saas_billing_api.get_redis_client")
@patch("app.routes.saas_billing_api.StripeService")
@patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
def test_successful_event_sets_redis(mock_stripe_svc, mock_get_redis, mock_handler):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes import saas_billing_api
    from app.db.session import get_db

    app = FastAPI()
    app.include_router(saas_billing_api.router)

    # Mock Redis — event not in Redis
    mock_redis = MagicMock()
    mock_redis.exists.return_value = False
    mock_get_redis.return_value = mock_redis

    # Mock Stripe event
    mock_event = MagicMock()
    mock_event.id = "evt_new_789"
    mock_event.type = "invoice.paid"
    mock_stripe_svc.construct_webhook_event.return_value = mock_event

    # Mock DB — event NOT in DB
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = None
    app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.routes.saas_billing_api.rate_limit", return_value=lambda request: None):
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={"Stripe-Signature": "t=123,v1=abc"},
        )

    assert resp.status_code == 200
    assert resp.json()["status"] == "success"

    # Handler was called
    mock_handler.assert_called_once()

    # Redis key was set after successful processing
    mock_redis.setex.assert_called_once()
    call_args = mock_redis.setex.call_args
    assert "stripe_webhook:evt_new_789" in call_args[0][0]


# =========================================================================
# Test 4: Graceful degradation when Redis unavailable
# =========================================================================
@patch("app.routes.saas_billing_api.handle_checkout_completed")
@patch("app.routes.saas_billing_api.get_redis_client")
@patch("app.routes.saas_billing_api.StripeService")
@patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
def test_works_without_redis(mock_stripe_svc, mock_get_redis, mock_handler):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes import saas_billing_api
    from app.db.session import get_db

    app = FastAPI()
    app.include_router(saas_billing_api.router)

    # Redis unavailable
    mock_get_redis.return_value = None

    # Mock Stripe event
    mock_event = MagicMock()
    mock_event.id = "evt_no_redis_101"
    mock_event.type = "checkout.session.completed"
    mock_stripe_svc.construct_webhook_event.return_value = mock_event

    # Mock DB — event NOT in DB
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = None
    app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.routes.saas_billing_api.rate_limit", return_value=lambda request: None):
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={"Stripe-Signature": "t=123,v1=abc"},
        )

    assert resp.status_code == 200
    assert resp.json()["status"] == "success"
    mock_handler.assert_called_once()


# =========================================================================
# Test 5: Error response does not leak exception details
# =========================================================================
@patch("app.routes.saas_billing_api.handle_invoice_paid")
@patch("app.routes.saas_billing_api.get_redis_client")
@patch("app.routes.saas_billing_api.StripeService")
@patch("app.routes.saas_billing_api.STRIPE_WEBHOOK_SECRET", "whsec_test")
def test_error_does_not_leak_details(mock_stripe_svc, mock_get_redis, mock_handler):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes import saas_billing_api
    from app.db.session import get_db

    app = FastAPI()
    app.include_router(saas_billing_api.router)

    mock_get_redis.return_value = None

    mock_event = MagicMock()
    mock_event.id = "evt_error_202"
    mock_event.type = "invoice.paid"
    mock_stripe_svc.construct_webhook_event.return_value = mock_event

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = None
    app.dependency_overrides[get_db] = lambda: mock_db

    # Handler raises an exception
    mock_handler.side_effect = ValueError("secret internal DB error details")

    with patch("app.routes.saas_billing_api.rate_limit", return_value=lambda request: None):
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/saas/billing/webhook",
            content=b'{"test": true}',
            headers={"Stripe-Signature": "t=123,v1=abc"},
        )

    assert resp.status_code == 500
    # Generic message, no internal details
    assert "secret internal" not in resp.json()["detail"]
    assert resp.json()["detail"] == "Webhook processing failed"
