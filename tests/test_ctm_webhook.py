"""
CTM Webhook Integration Tests

Tests for per-org HMAC-SHA1 signature verification, tracking-number enrichment,
routing-rule application, idempotency, and upsert behavior.
"""

import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-ctm-webhook-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("CTM_WEBHOOK_SECRET", "global-test-secret")

import hmac
import hashlib
import base64
import json
import time
import uuid
from datetime import datetime
from unittest.mock import patch, MagicMock

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from fastapi import FastAPI
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# SQLite compatibility
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _jsonb(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint(type_, compiler, **kw):
    return "INTEGER"

import json as _json
_orig_bind = ARRAY.bind_processor
_orig_result = ARRAY.result_processor

def _bind(self, dialect):
    if dialect.name == "sqlite":
        return lambda v: _json.dumps(v) if v is not None else None
    return _orig_bind(self, dialect) if _orig_bind else None

def _result(self, dialect, coltype):
    if dialect.name == "sqlite":
        return lambda v: _json.loads(v) if v is not None else None
    return _orig_result(self, dialect, coltype) if _orig_result else None

ARRAY.bind_processor = _bind
ARRAY.result_processor = _result

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    Organization, User, CRMEnhancement, CRMLeadNote, AuditLog,
    CTMWebhookConfig, CTMTrackingNumberMapping, CTMLeadRoutingRule,
)
from app.core.security import create_access_token, get_password_hash

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    AuditLog.__table__,
    CRMEnhancement.__table__,
    CRMLeadNote.__table__,
    CTMWebhookConfig.__table__,
    CTMTrackingNumberMapping.__table__,
    CTMLeadRoutingRule.__table__,
]

from app.routes.crm.ctm_lead_sync import router as ctm_router

app = FastAPI()
app.include_router(ctm_router, prefix="/crm")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

ORG_ID = "test-org-ctm-001"
CTM_ACCOUNT_ID = "389954"
SIGNING_SECRET = "test-signing-secret-for-hmac"

@pytest.fixture(scope="session")
def engine():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(eng, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=OFF")

    Base.metadata.create_all(bind=eng, tables=_TEST_TABLES)
    return eng


@pytest.fixture()
def db(engine):
    connection = engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection)()

    # Seed org
    session.add(Organization(id=ORG_ID, name="Test Facility", slug="test-facility"))
    session.flush()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def db_with_config(db):
    """DB session with CTM webhook config seeded."""
    from app.core.encryption import encrypt_token
    config = CTMWebhookConfig(
        id=str(uuid.uuid4()),
        organization_id=ORG_ID,
        ctm_account_id=CTM_ACCOUNT_ID,
        signing_secret_encrypted=encrypt_token(SIGNING_SECRET),
        enabled=True,
    )
    db.add(config)
    db.flush()
    return db


@pytest.fixture()
def client(db):
    def _override():
        yield db
    app.dependency_overrides[get_db] = _override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def client_with_config(db_with_config):
    def _override():
        yield db_with_config
    app.dependency_overrides[get_db] = _override
    yield TestClient(app)
    app.dependency_overrides.clear()


def _sign_payload(payload: dict, secret: str = SIGNING_SECRET) -> tuple[str, str, str]:
    """Build a signed CTM-style request. Returns (body_str, signature, timestamp)."""
    body = json.dumps(payload)
    ts = str(int(time.time()))
    sig = base64.b64encode(
        hmac.new(
            secret.encode("utf-8"),
            (ts + body).encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("utf-8")
    return body, sig, ts


def _ctm_payload(**overrides) -> dict:
    """Build a standard CTM-like call payload."""
    base = {
        "id": f"call-{uuid.uuid4().hex[:8]}",
        "account_id": CTM_ACCOUNT_ID,
        "caller_number": "+15551234567",
        "caller_name": "John Doe",
        "call_status": "completed",
        "tracking_source": "Google Ads",
        "duration": 120,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.audit_service.log_audit")
def test_hmac_signature_valid(mock_audit, mock_wf, mock_redis, client_with_config, db_with_config):
    """Valid HMAC payload is accepted and creates a prospect."""
    payload = _ctm_payload()
    body, sig, ts = _sign_payload(payload)

    resp = client_with_config.post(
        "/crm/ctm-lead-sync/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CTM-Signature": sig,
            "X-CTM-Time": ts,
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["action"] in ("created", "deduped")

    # Verify lead was created in DB
    lead = db_with_config.query(CRMEnhancement).filter(
        CRMEnhancement.organization_id == ORG_ID
    ).first()
    assert lead is not None
    assert lead.lead_source == "CTM Inbound Call"


@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
def test_hmac_signature_invalid(mock_redis, client_with_config):
    """Bad HMAC signature returns 403."""
    payload = _ctm_payload()
    body, _, ts = _sign_payload(payload)

    resp = client_with_config.post(
        "/crm/ctm-lead-sync/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CTM-Signature": "bad-signature",
            "X-CTM-Time": ts,
        },
    )

    assert resp.status_code == 403


@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
def test_replay_attack_rejected(mock_redis, client_with_config):
    """Timestamp > 5 minutes old returns 403."""
    payload = _ctm_payload()
    old_ts = str(int(time.time()) - 600)  # 10 minutes ago
    body = json.dumps(payload)
    sig = base64.b64encode(
        hmac.new(
            SIGNING_SECRET.encode("utf-8"),
            (old_ts + body).encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("utf-8")

    resp = client_with_config.post(
        "/crm/ctm-lead-sync/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CTM-Signature": sig,
            "X-CTM-Time": old_ts,
        },
    )

    assert resp.status_code == 403
    assert "replay" in resp.json()["detail"].lower() or "timestamp" in resp.json()["detail"].lower()


@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
def test_unknown_account_id(mock_redis, client_with_config):
    """Payload with unconfigured account_id returns 403."""
    payload = _ctm_payload(account_id="999999")
    body, sig, ts = _sign_payload(payload, SIGNING_SECRET)

    # Re-sign with the correct secret but wrong account_id — verifier won't find config
    body = json.dumps(payload)
    ts = str(int(time.time()))
    sig = base64.b64encode(
        hmac.new(
            SIGNING_SECRET.encode("utf-8"),
            (ts + body).encode("utf-8"),
            hashlib.sha1,
        ).digest()
    ).decode("utf-8")

    resp = client_with_config.post(
        "/crm/ctm-lead-sync/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CTM-Signature": sig,
            "X-CTM-Time": ts,
        },
    )

    assert resp.status_code == 403


@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.audit_service.log_audit")
def test_tracking_number_enrichment(mock_audit, mock_wf, mock_redis, client_with_config, db_with_config):
    """Incoming call with mapped tracking number sets source_label on lead."""
    # Seed a tracking number mapping
    db_with_config.add(CTMTrackingNumberMapping(
        id=str(uuid.uuid4()),
        organization_id=ORG_ID,
        ctm_tracking_number_id="tn-12345",
        phone_number="+15559998888",
        source_label="Google Ads - Brand",
        campaign_label="Brand Campaign 2026",
        is_active=True,
    ))
    db_with_config.flush()

    payload = _ctm_payload(
        tracking_number_id="tn-12345",
        caller_number="+15553334444",
    )
    body, sig, ts = _sign_payload(payload)

    resp = client_with_config.post(
        "/crm/ctm-lead-sync/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CTM-Signature": sig,
            "X-CTM-Time": ts,
        },
    )

    assert resp.status_code == 200
    assert resp.json()["action"] in ("created", "deduped")

    lead = db_with_config.query(CRMEnhancement).filter(
        CRMEnhancement.organization_id == ORG_ID,
        CRMEnhancement.lead_source == "Google Ads - Brand",
    ).first()
    assert lead is not None
    assert lead.campaign_name == "Brand Campaign 2026"


@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.audit_service.log_audit")
@patch("app.services.ctm_routing_service._get_redis_client", return_value=None)
def test_routing_rule_application(mock_rr_redis, mock_audit, mock_wf, mock_redis, client_with_config, db_with_config):
    """Incoming call matches routing rule and lead is assigned."""
    # Seed a routing rule
    db_with_config.add(CTMLeadRoutingRule(
        id=str(uuid.uuid4()),
        organization_id=ORG_ID,
        priority=1,
        name="All to Rep A",
        match_type="any",
        assignment_type="specific_user",
        assignment_target="user-rep-a",
        is_active=True,
    ))
    db_with_config.flush()

    payload = _ctm_payload(caller_number="+15552223333")
    body, sig, ts = _sign_payload(payload)

    resp = client_with_config.post(
        "/crm/ctm-lead-sync/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-CTM-Signature": sig,
            "X-CTM-Time": ts,
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["action"] in ("created", "deduped")

    lead = db_with_config.query(CRMEnhancement).filter(
        CRMEnhancement.organization_id == ORG_ID,
    ).order_by(CRMEnhancement.id.desc()).first()
    assert lead is not None
    assert lead.assigned_to_user_id == "user-rep-a"


@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.audit_service.log_audit")
def test_idempotency_on_callid(mock_audit, mock_wf, client_with_config, db_with_config):
    """Same callid twice within the dedup window is skipped."""
    # Mock Redis with working set NX
    mock_redis = MagicMock()
    call_count = {"nx": 0}

    def fake_set(key, val, ex=None, nx=False):
        call_count["nx"] += 1
        # First call: NX succeeds. Second call: NX fails.
        return call_count["nx"] == 1

    mock_redis.set = fake_set

    call_id = "call-idempotent-123"
    # Use "answered" status (not "completed") so the follow-up path doesn't trigger
    payload = _ctm_payload(id=call_id, caller_number="+15556667777", call_status="answered")
    body, sig, ts = _sign_payload(payload)

    with patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=mock_redis):
        # First call — should create
        resp1 = client_with_config.post(
            "/crm/ctm-lead-sync/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-CTM-Signature": sig,
                "X-CTM-Time": ts,
            },
        )

        # Second call (same callid) — should skip
        # Need fresh timestamp/sig
        body2, sig2, ts2 = _sign_payload(payload)
        resp2 = client_with_config.post(
            "/crm/ctm-lead-sync/webhook",
            content=body2,
            headers={
                "Content-Type": "application/json",
                "X-CTM-Signature": sig2,
                "X-CTM-Time": ts2,
            },
        )

    assert resp1.status_code == 200
    assert resp1.json()["action"] in ("created", "deduped")

    assert resp2.status_code == 200
    assert resp2.json()["action"] == "skipped"
    assert resp2.json()["reason"] == "duplicate"


@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.audit_service.log_audit")
def test_late_arriving_transcript_upserts(mock_audit, mock_wf, client_with_config, db_with_config):
    """Second webhook with same callid + transcript field updates the existing lead."""
    # Mock Redis that allows first call through, then allows follow-up (transcript)
    mock_redis = MagicMock()
    call_count = {"nx": 0}

    def fake_set(key, val, ex=None, nx=False):
        call_count["nx"] += 1
        return call_count["nx"] == 1  # First NX succeeds, second fails

    mock_redis.set = fake_set

    call_id = "call-transcript-upsert-001"

    # First webhook: Call Started (no transcript)
    payload1 = _ctm_payload(id=call_id, caller_number="+15558881111", call_status="answered")
    body1, sig1, ts1 = _sign_payload(payload1)

    # Second webhook: Post-Processing Complete (with transcript)
    payload2 = _ctm_payload(
        id=call_id,
        caller_number="+15558881111",
        call_status="post_processing",
        transcript="Patient: I'm looking for help with addiction. Rep: We can help.",
    )
    body2, sig2, ts2 = _sign_payload(payload2)

    with patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=mock_redis):
        # First webhook — creates the lead
        resp1 = client_with_config.post(
            "/crm/ctm-lead-sync/webhook",
            content=body1,
            headers={
                "Content-Type": "application/json",
                "X-CTM-Signature": sig1,
                "X-CTM-Time": ts1,
            },
        )
        assert resp1.status_code == 200
        assert resp1.json()["action"] in ("created", "deduped")
        lead_id = resp1.json().get("lead_id")

        # Second webhook (same callid, has transcript) — should upsert, NOT skip
        resp2 = client_with_config.post(
            "/crm/ctm-lead-sync/webhook",
            content=body2,
            headers={
                "Content-Type": "application/json",
                "X-CTM-Signature": sig2,
                "X-CTM-Time": ts2,
            },
        )
        assert resp2.status_code == 200
        # Should be "updated" (upserted), not "skipped"
        assert resp2.json()["action"] == "updated"
        assert resp2.json().get("is_followup") is True


@patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
@patch("app.services.crm_workflow_engine.evaluate_rules")
@patch("app.services.audit_service.log_audit")
def test_legacy_auth_still_works(mock_audit, mock_wf, mock_redis, client, db):
    """Legacy ?secret=&org_id= auth path still works for unmigrated orgs."""
    from app.core.config import settings
    # Ensure legacy validation is enabled and secret matches
    orig_enabled = getattr(settings, 'CTM_WEBHOOK_VALIDATION_ENABLED', True)
    orig_secret = getattr(settings, 'CTM_WEBHOOK_SECRET', '')
    settings.CTM_WEBHOOK_VALIDATION_ENABLED = True
    settings.CTM_WEBHOOK_SECRET = "global-test-secret"
    try:
        resp = client.post(
            f"/crm/ctm-lead-sync/webhook?secret=global-test-secret&org_id={ORG_ID}",
            json={
                "id": "legacy-call-001",
                "caller_number": "+15559990000",
                "caller_name": "Legacy Caller",
                "call_status": "answered",
                "tracking_source": "Website",
            },
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["action"] in ("created", "deduped")
    finally:
        settings.CTM_WEBHOOK_VALIDATION_ENABLED = orig_enabled
        settings.CTM_WEBHOOK_SECRET = orig_secret
