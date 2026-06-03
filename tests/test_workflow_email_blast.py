"""
Workflow Engine — send_email_blast action type — Test Suite

Tests:
  1. Email blast sent to all members with matching role
  2. Email blast sent to direct email list
  3. Both recipient_role and recipient_emails merged + deduped
  4. No recipients → logs warning, no email sent
  5. Subject/body placeholders replaced
  6. System note created after blast
  7. Email service failure does not raise
  8. Rule with send_email_blast action triggers via evaluate_rules
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-workflow-blast-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import uuid
import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock, call

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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
from app.db.session import Base
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, AuditLog,
    CRMEnhancement, CRMLeadNote, CRMWorkflowRule,
)
from app.core.security import get_password_hash

# ── Tables ───────────────────────────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMLeadNote.__table__,
    CRMWorkflowRule.__table__,
    AuditLog.__table__,
]

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
    Base.metadata.create_all(bind=eng, tables=_TEST_TABLES)
    return eng


@pytest.fixture
def db(engine):
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for t in reversed(_TEST_TABLES):
        session.execute(t.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


@pytest.fixture
def seed(db):
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org", industry="healthcare", status="active")
    db.add(org)
    db.flush()

    admin = User(email="admin@test.com", hashed_password=get_password_hash("pw"), full_name="Admin User", is_active=True, role="admin")
    closer1 = User(email="closer1@test.com", hashed_password=get_password_hash("pw"), full_name="Closer One", is_active=True, role="member")
    closer2 = User(email="closer2@test.com", hashed_password=get_password_hash("pw"), full_name="Closer Two", is_active=True, role="member")
    db.add_all([admin, closer1, closer2])
    db.flush()

    db.add_all([
        OrganizationMember(id="mem-admin", organization_id=ORG_ID, user_id=admin.id, role="admin", status="active"),
        OrganizationMember(id="mem-c1", organization_id=ORG_ID, user_id=closer1.id, role="member", status="active"),
        OrganizationMember(id="mem-c2", organization_id=ORG_ID, user_id=closer2.id, role="member", status="active"),
    ])
    db.flush()

    lead = CRMEnhancement(
        organization_id=ORG_ID, status="vob_verified",
        contact_name="Jane Doe", facility_name="Maple Moon Recovery",
    )
    db.add(lead)
    db.commit()
    return {"admin": admin, "closer1": closer1, "closer2": closer2, "lead": lead}


# ── Tests ────────────────────────────────────────────────────────────────

@patch("app.services.email_service.email_service")
def test_blast_to_role_members(mock_svc, db, seed):
    """Email blast sends to all active members with the specified role."""
    from app.services.crm_workflow_engine import _action_send_email_blast
    mock_svc.send_bulk_email.return_value = {"success": 2, "failed": 0, "failed_emails": []}

    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={"recipient_role": "member", "subject": "Alert", "body": "Hello"},
        rule_name="Test Rule",
    )

    mock_svc.send_bulk_email.assert_called_once()
    recipients = mock_svc.send_bulk_email.call_args[0][0]
    assert "closer1@test.com" in recipients
    assert "closer2@test.com" in recipients
    assert len(recipients) == 2


@patch("app.services.email_service.email_service")
def test_blast_to_direct_emails(mock_svc, db, seed):
    """Email blast sends to provided email list."""
    from app.services.crm_workflow_engine import _action_send_email_blast
    mock_svc.send_bulk_email.return_value = {"success": 1, "failed": 0, "failed_emails": []}

    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={"recipient_emails": ["external@clinic.com"]},
        rule_name="Direct Blast",
    )

    mock_svc.send_bulk_email.assert_called_once()
    recipients = mock_svc.send_bulk_email.call_args[0][0]
    assert recipients == ["external@clinic.com"]


@patch("app.services.email_service.email_service")
def test_blast_deduplicates_recipients(mock_svc, db, seed):
    """Role members + direct emails are deduped."""
    from app.services.crm_workflow_engine import _action_send_email_blast
    mock_svc.send_bulk_email.return_value = {"success": 2, "failed": 0, "failed_emails": []}

    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={
            "recipient_role": "member",
            "recipient_emails": ["closer1@test.com", "new@test.com"],
        },
        rule_name="Dedup Test",
    )

    recipients = mock_svc.send_bulk_email.call_args[0][0]
    # closer1 appears once (from role) and once (direct) → deduped
    assert recipients.count("closer1@test.com") == 1
    assert "new@test.com" in recipients


@patch("app.services.email_service.email_service")
def test_blast_no_recipients_no_email(mock_svc, db, seed):
    """No recipients resolved → no email sent, no error."""
    from app.services.crm_workflow_engine import _action_send_email_blast

    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={"recipient_role": "nonexistent_role"},
        rule_name="Empty Blast",
    )

    mock_svc.send_bulk_email.assert_not_called()


@patch("app.services.email_service.email_service")
def test_blast_placeholder_substitution(mock_svc, db, seed):
    """Placeholders in subject/body are replaced with lead data."""
    from app.services.crm_workflow_engine import _action_send_email_blast
    mock_svc.send_bulk_email.return_value = {"success": 1, "failed": 0, "failed_emails": []}

    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={
            "recipient_emails": ["notify@test.com"],
            "subject": "New admit: {lead_name} at {facility}",
            "body": "Lead {lead_name} status is {status}",
        },
        rule_name="Placeholder Test",
    )

    subject = mock_svc.send_bulk_email.call_args[0][1]
    body_text = mock_svc.send_bulk_email.call_args[0][3]
    assert "Jane Doe" in subject
    assert "Maple Moon Recovery" in subject
    assert "Jane Doe" in body_text
    assert "vob_verified" in body_text


@patch("app.services.email_service.email_service")
def test_blast_creates_system_note(mock_svc, db, seed):
    """A system note is logged after email blast."""
    from app.services.crm_workflow_engine import _action_send_email_blast
    mock_svc.send_bulk_email.return_value = {"success": 1, "failed": 0, "failed_emails": []}

    note_count_before = db.query(CRMLeadNote).filter(CRMLeadNote.lead_id == seed["lead"].id).count()

    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={"recipient_emails": ["someone@test.com"]},
        rule_name="Note Test",
    )
    db.flush()

    note_count_after = db.query(CRMLeadNote).filter(CRMLeadNote.lead_id == seed["lead"].id).count()
    assert note_count_after == note_count_before + 1

    note = db.query(CRMLeadNote).filter(
        CRMLeadNote.lead_id == seed["lead"].id,
        CRMLeadNote.note_type == 'system',
    ).first()
    assert "Note Test" in note.content


@patch("app.services.email_service.email_service")
def test_blast_failure_does_not_raise(mock_svc, db, seed):
    """Email service exception is caught, not propagated."""
    from app.services.crm_workflow_engine import _action_send_email_blast
    mock_svc.send_bulk_email.side_effect = RuntimeError("SMTP down")

    # Should not raise
    _action_send_email_blast(
        db, db, ORG_ID, seed["lead"],
        config={"recipient_emails": ["fail@test.com"]},
        rule_name="Fail Test",
    )


@patch("app.services.email_service.email_service")
def test_evaluate_rules_triggers_email_blast(mock_svc, db, seed):
    """A workflow rule with action_type='send_email_blast' fires via evaluate_rules."""
    mock_svc.send_bulk_email.return_value = {"success": 1, "failed": 0, "failed_emails": []}

    rule = CRMWorkflowRule(
        id=str(uuid.uuid4()),
        organization_id=ORG_ID,
        name="Admit Blast",
        is_active=True,
        trigger_field="status",
        trigger_operator="equals",
        trigger_value="admitted",
        action_type="send_email_blast",
        action_config={
            "recipient_emails": ["team@test.com"],
            "subject": "{lead_name} admitted!",
            "body": "Lead admitted at {facility}",
        },
    )
    db.add(rule)
    db.commit()

    from app.services.crm_workflow_engine import evaluate_rules
    evaluate_rules(
        db, db, ORG_ID, seed["lead"],
        changed_fields={"status": "admitted"},
        user_id=seed["admin"].id,
    )

    mock_svc.send_bulk_email.assert_called_once()
    assert rule.execution_count == 1
