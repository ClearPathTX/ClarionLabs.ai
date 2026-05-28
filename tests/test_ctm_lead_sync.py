"""
CTM Lead Sync Webhook — Test Suite

Tests:
  1. New lead creation from CTM webhook
  2. Dedup: existing lead updated (not duplicated)
  3. CTM disposition mapping
  4. Redis idempotency (duplicate webhook ignored)
  5. Missing/invalid phone rejected
  6. Invalid org_id rejected
  7. Auth rejection (no secret)
  8. Workflow rules fire on lead create/update
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-ctm-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-for-ctm")
os.environ.setdefault("CTM_WEBHOOK_SECRET", "test-ctm-secret")
os.environ["CTM_WEBHOOK_VALIDATION_ENABLED"] = "false"

import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

# ── PostgreSQL type compat for SQLite ─────────────────────────────────────
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ── App imports ───────────────────────────────────────────────────────────
from app.db.session import Base, get_db
from app.db.crm_session import get_crm_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, AuditLog,
    CRMEnhancement, CRMLeadNote, CRMContact, CRMAccount,
)
from app.core.security import create_access_token, get_password_hash, verify_ctm_webhook
# The route now uses verify_ctm_webhook_hmac (returns org_id), not the legacy
# verify_ctm_webhook (which returns None). Override both so the test client
# bypasses auth regardless of which one the dependency points at.
from app.core.security import verify_ctm_webhook_hmac
from app.routes.crm import router as crm_router

# ── Minimal FastAPI app ──────────────────────────────────────────────────
app = FastAPI(title="CTM Lead Sync Test App")
app.include_router(crm_router)

# ── Tables ───────────────────────────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMAccount.__table__,
    CRMContact.__table__,
    CRMLeadNote.__table__,
    AuditLog.__table__,
]

ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


# ===========================================================================
# FIXTURES
# ===========================================================================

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
    yield engine


@pytest.fixture
def db_session(test_engine):
    TestSession = sessionmaker(bind=test_engine)
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seed_data(db_session):
    """Create org + admin user."""
    org = Organization(
        id=ORG_A_ID, name="Test Org", slug="test-org",
        industry="addiction_treatment", status="active",
    )
    db_session.add(org)
    db_session.commit()
    return {"org": org}


@pytest.fixture
def client(db_session, seed_data):
    """Unauthenticated TestClient (CTM webhook doesn't use JWT)."""
    def _override():
        try:
            yield db_session
        finally:
            pass

    async def _skip_ctm_auth():
        return "test-bypass"

    async def _skip_ctm_auth_hmac(request: Request):
        # The HMAC verifier's contract is to return the resolved org_id. The
        # bypass mirrors the prod legacy path: trust whatever org_id is on
        # the query string, falling back to the test org. Tests that supply
        # an arbitrary org_id (e.g. test_invalid_org_rejected) still flow
        # through the route's own "Organization not found" check.
        return request.query_params.get("org_id") or ORG_A_ID

    app.dependency_overrides[get_db] = _override
    app.dependency_overrides[get_crm_db] = _override
    app.dependency_overrides[verify_ctm_webhook] = _skip_ctm_auth
    app.dependency_overrides[verify_ctm_webhook_hmac] = _skip_ctm_auth_hmac
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ===========================================================================
# TESTS
# ===========================================================================

class TestCTMLeadCreation:
    """1. New lead creation from CTM webhook."""

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_creates_new_lead(self, mock_rules, mock_redis, client, db_session):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={
                "id": "ctm-call-001",
                "caller_number": "+15551234567",
                "caller_name": "John Doe",
                "call_status": "answered",
                "tracking_source": "Google Ads",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] == "created"
        assert data["lead_id"] is not None
        assert data["disposition"] == "contacted"

        # Verify lead in DB. lead_source is the human-readable origin
        # (defaults to "CTM Inbound Call" when no tracking_number mapping is
        # configured), while attribution_channel is the system tag ("ctm").
        # Initial status is overridden to 'pending_vob' for CTM webhooks
        # regardless of the org's skip_prospect_stage setting — CTM calls land
        # directly in the opportunities pipeline at the canonical first stage
        # so reps see them immediately. The override was changed from 'new' to
        # 'pending_vob' on 2026-05-27 per CRM_CLIENT_FEEDBACK F1. See
        # initial_status_override="pending_vob" in ctm_lead_sync.py.
        lead = db_session.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == ORG_A_ID,
        ).first()
        assert lead is not None
        assert lead.lead_source == "CTM Inbound Call"
        assert lead.attribution_channel == "ctm"
        assert lead.contact_phone == "+15551234567"
        assert lead.contact_name == "John Doe"
        assert lead.is_manual_entry is False
        assert lead.status == "pending_vob"

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_creates_lead_without_name(self, mock_rules, mock_redis, client, db_session):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={
                "id": "ctm-call-002",
                "caller_number": "3125551234",
                "call_status": "voicemail",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] == "created"
        assert data["disposition"] == "left_voicemail"


class TestCTMDedup:
    """2. Existing lead updated, not duplicated."""

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_updates_existing_lead(self, mock_rules, mock_redis, client, db_session):
        from app.core.pii_encryption import compute_pii_hash

        # Pre-create a lead with matching phone hash
        phone_hash = compute_pii_hash("5551234567", "phone")
        existing = CRMEnhancement(
            organization_id=ORG_A_ID,
            lead_id="EXISTING-001",
            lead_source="manual",
            status="contacted",
            contact_phone="+15551234567",
            contact_phone_hash=phone_hash,
            is_deleted=False,
            lead_created_at=datetime.now(),
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        db_session.add(existing)
        db_session.commit()
        existing_id = existing.id

        # Send CTM webhook with same phone
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={
                "id": "ctm-call-003",
                "caller_number": "+15551234567",
                "call_status": "completed",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] == "updated"
        assert data["lead_id"] == existing_id

        # Verify no duplicate created
        count = db_session.query(CRMEnhancement).filter(
            CRMEnhancement.organization_id == ORG_A_ID,
        ).count()
        assert count == 1


class TestCTMDisposition:
    """3. CTM disposition mapping."""

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_voicemail_maps_to_left_voicemail(self, mock_rules, mock_redis, client):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-d1", "caller_number": "5559990001", "call_status": "voicemail"},
        )
        assert resp.json()["disposition"] == "left_voicemail"

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_missed_maps_to_no_answer(self, mock_rules, mock_redis, client):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-d2", "caller_number": "5559990002", "call_status": "missed"},
        )
        assert resp.json()["disposition"] == "no_answer"

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_unknown_status_maps_to_none(self, mock_rules, mock_redis, client):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-d3", "caller_number": "5559990003", "call_status": "some_unknown"},
        )
        assert resp.json()["disposition"] is None


class TestCTMIdempotency:
    """4. Redis idempotency — duplicate webhook ignored."""

    def test_duplicate_skipped(self, client):
        mock_redis = MagicMock()
        # First call: set returns True (new key)
        # Second call: set returns False (key exists)
        mock_redis.set.side_effect = [True, False]

        with patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=mock_redis):
            with patch("app.services.crm_workflow_engine.evaluate_rules"):
                # First webhook — creates lead
                resp1 = client.post(
                    "/crm/ctm-lead-sync/webhook",
                    params={"org_id": ORG_A_ID},
                    json={"id": "ctm-dup-001", "caller_number": "5558887777"},
                )
                assert resp1.json()["action"] == "created"

                # Second webhook with same ctm_call_id — skipped
                resp2 = client.post(
                    "/crm/ctm-lead-sync/webhook",
                    params={"org_id": ORG_A_ID},
                    json={"id": "ctm-dup-001", "caller_number": "5558887777"},
                )
                assert resp2.json()["action"] == "skipped"
                assert resp2.json()["reason"] == "duplicate"


class TestCTMValidation:
    """5-6. Invalid phone and org_id rejection."""

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    def test_missing_phone_skipped(self, mock_redis, client):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-v1", "caller_number": ""},
        )
        assert resp.json()["action"] == "skipped"
        assert resp.json()["reason"] == "no_caller_number"

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    def test_short_phone_skipped(self, mock_redis, client):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-v2", "caller_number": "12345"},
        )
        assert resp.json()["action"] == "skipped"
        assert resp.json()["reason"] == "invalid_phone"

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    def test_invalid_org_rejected(self, mock_redis, client):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": "nonexistent-org"},
            json={"id": "ctm-v3", "caller_number": "5551112222"},
        )
        assert resp.status_code == 400


class TestCTMWorkflowIntegration:
    """8. Workflow rules fire on lead create/update."""

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_workflow_called_on_create(self, mock_rules, mock_redis, client):
        client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-wf1", "caller_number": "5551112233", "call_status": "answered"},
        )
        mock_rules.assert_called_once()
        args = mock_rules.call_args
        changed_fields = args[0][4] if len(args[0]) > 4 else args[1].get("changed_fields", {})
        assert "status" in changed_fields or "lead_source" in changed_fields

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_workflow_called_on_update(self, mock_rules, mock_redis, client, db_session):
        from app.core.pii_encryption import compute_pii_hash

        phone_hash = compute_pii_hash("5554443322", "phone")
        existing = CRMEnhancement(
            organization_id=ORG_A_ID,
            lead_id="WF-EXISTING-001",
            lead_source="manual",
            status="new",
            contact_phone="5554443322",
            contact_phone_hash=phone_hash,
            is_deleted=False,
            lead_created_at=datetime.now(),
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        db_session.add(existing)
        db_session.commit()

        client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={"id": "ctm-wf2", "caller_number": "5554443322", "call_status": "answered"},
        )
        mock_rules.assert_called_once()


class TestCTMCallNoteSymmetry:
    """9. New-lead path stamps a `📞 CTM call received` note tagged with the
    ctm_call_id, matching the upsert path so the activity timeline is
    consistent and follow-up webhooks can dedupe against it.
    """

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client", return_value=None)
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_create_stamps_call_note_with_call_id(self, mock_rules, mock_redis, client, db_session):
        resp = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={
                "id": "ctm-note-sym-001",
                "caller_number": "5557778881",
                "caller_name": "Jane New",
                "call_status": "answered",
                "duration": 120,
            },
        )
        assert resp.json()["action"] == "created"
        lead_id = resp.json()["lead_id"]

        notes = db_session.query(CRMLeadNote).filter(
            CRMLeadNote.lead_id == lead_id,
            CRMLeadNote.note_type == "system",
        ).all()
        # Exactly one CTM call note on the freshly created lead.
        call_notes = [n for n in notes if n.content.startswith("📞 CTM call received")]
        assert len(call_notes) == 1, f"expected one CTM call note, got {len(call_notes)}: {[n.content for n in call_notes]}"

        md = call_notes[0].metadata_json or {}
        # SQLite's JSON column stores as TEXT; SQLAlchemy auto-decodes via
        # the JSON type. The actual value may be a dict (Postgres) or a
        # JSON-encoded string (depending on driver). Normalize.
        if isinstance(md, str):
            import json as _json
            md = _json.loads(md)
        assert md.get("ctm_call_id") == "ctm-note-sym-001"


class TestCTMFollowUpDedup:
    """10. Follow-up webhooks for the same ctm_call_id collapse into a single
    timeline entry instead of creating duplicate notes (the bug: today's prod
    data showed 3 notes per call when CTM fired in_progress → completed →
    post_processing within seconds).
    """

    @patch("app.routes.crm.ctm_lead_sync._get_redis_client")
    @patch("app.services.crm_workflow_engine.evaluate_rules")
    def test_followup_updates_existing_note_no_duplicate(
        self, mock_rules, mock_redis_factory, client, db_session
    ):
        # First webhook: Redis NX succeeds (returns True). Second webhook
        # (same call_id, follow-up with completed status + transcript)
        # finds the key (returns False) and is_followup is detected.
        mock_redis = MagicMock()
        mock_redis.set.side_effect = [True, False]
        mock_redis_factory.return_value = mock_redis

        from app.core.pii_encryption import compute_pii_hash
        phone_hash = compute_pii_hash("5552223333", "phone")
        existing = CRMEnhancement(
            organization_id=ORG_A_ID,
            lead_id="FU-EXISTING-001",
            lead_source="manual",
            status="contacted",
            contact_phone="5552223333",
            contact_phone_hash=phone_hash,
            is_deleted=False,
            lead_created_at=datetime.now(),
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        db_session.add(existing)
        db_session.commit()
        existing_id = existing.id

        # Webhook 1: in progress
        resp1 = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={
                "id": "ctm-fu-001",
                "caller_number": "5552223333",
                "call_status": "in progress",
            },
        )
        assert resp1.json()["action"] == "updated"

        # Webhook 2: same call, now completed with duration + transcript
        # (transcript triggers is_followup=True even with Redis NX hit)
        resp2 = client.post(
            "/crm/ctm-lead-sync/webhook",
            params={"org_id": ORG_A_ID},
            json={
                "id": "ctm-fu-001",
                "caller_number": "5552223333",
                "call_status": "completed",
                "duration": 142,
                "transcript": "Lead asked about pricing.",
            },
        )
        assert resp2.json()["action"] == "updated"

        # Exactly ONE call note should exist for this lead, with the latest
        # webhook's payload (status=completed, duration=142s).
        call_notes = (
            db_session.query(CRMLeadNote)
            .filter(
                CRMLeadNote.lead_id == existing_id,
                CRMLeadNote.note_type == "system",
            )
            .all()
        )
        call_notes = [n for n in call_notes if n.content.startswith("📞 CTM call received")]
        assert len(call_notes) == 1, (
            f"follow-up webhook should have updated the existing note, not created a new one. "
            f"got {len(call_notes)} notes: {[n.content for n in call_notes]}"
        )
        # Content reflects the LATEST webhook (completed + duration), not the
        # initial "in progress" event.
        assert "completed" in call_notes[0].content
        assert "142s" in call_notes[0].content
