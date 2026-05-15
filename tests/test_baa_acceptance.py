"""
Tests for the BAA click-through acceptance flow.

Covers:
  - Happy path: admin POST /saas/baa/accept creates BAADocument +
    BAASignatory + BAAAcceptance + audit-log row.
  - Idempotent re-click: second POST does not duplicate rows.
  - Version bump: prior is_current row is demoted, fresh row inserted.
  - Capability denied: rep-role user gets 403, no rows written.
  - Tamper guard: mismatched checkbox_text returns 400, no rows written.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ORG_A_ID, app
from app.core.security import create_access_token, get_password_hash
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    AuditLog,
    BAAAcceptance,
    BAADocument,
    BAASignatory,
    OrganizationMember,
    User,
)
from app.services.baa_template import get_current_template


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def template():
    return get_current_template()


@pytest.fixture
def rep_user(db_session, seed_orgs):
    """A rep-role user in Org A — has settings.baa.view but NOT settings.baa.sign."""
    user = User(
        email="rep-a@orgalpha.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Rep Alpha",
        is_active=True,
        role="client",
    )
    db_session.add(user)
    db_session.flush()
    mem = OrganizationMember(
        id="mem-aaa-rep-001",
        organization_id=ORG_A_ID,
        user_id=user.id,
        role="rep",
        status="active",
    )
    db_session.add(mem)
    db_session.commit()
    return user


@pytest.fixture
def client_rep(db_session, rep_user):
    """TestClient authenticated as a rep-role user in Org A."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": rep_user.id})
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_accept_happy_path(client_a, db_session, template, seed_users):
    """Admin click-through creates all four rows + audit entry."""
    response = client_a.post(
        "/saas/baa/clickthrough",
        json={"title": "Chief Compliance Officer", "checkbox_text": template["checkbox_text"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["has_document"] is True
    assert body["version"] == template["version"]

    doc = db_session.query(BAADocument).filter_by(organization_id=ORG_A_ID).one()
    assert doc.is_current is True
    assert doc.version == template["version"]
    assert doc.s3_key is None  # click-through has no PDF
    assert doc.uploaded_by_user_id == seed_users["user_a"].id

    sig = db_session.query(BAASignatory).filter_by(baa_document_id=doc.id).one()
    assert sig.kind == "sign"
    assert sig.signer_email == "admin-a@orgalpha.com"
    assert sig.signer_role == "Chief Compliance Officer"
    assert sig.signed_at is not None

    legacy = db_session.query(BAAAcceptance).filter_by(organization_id=ORG_A_ID).one()
    assert legacy.baa_version == template["version"]
    assert legacy.accepted_by_user_id == seed_users["user_a"].id

    audit = db_session.query(AuditLog).filter_by(
        organization_id=ORG_A_ID,
        action="baa_accept",
    ).one()
    assert audit.resource_type == "baa_document"
    assert audit.resource_id == doc.id
    assert audit.changes["version"] == template["version"]
    assert "checkbox_text_hash" in audit.changes
    assert len(audit.changes["checkbox_text_hash"]) == 64  # sha256 hex


def test_accept_idempotent_reclick(client_a, db_session, template):
    """Re-clicking Accept for the same version does not duplicate rows."""
    payload = {
        "title": "Chief Compliance Officer",
        "checkbox_text": template["checkbox_text"],
    }

    r1 = client_a.post("/saas/baa/clickthrough", json=payload)
    assert r1.status_code == 200, r1.text
    r2 = client_a.post("/saas/baa/clickthrough", json=payload)
    assert r2.status_code == 200, r2.text

    docs = db_session.query(BAADocument).filter_by(organization_id=ORG_A_ID).all()
    assert len(docs) == 1
    sigs = db_session.query(BAASignatory).filter_by(baa_document_id=docs[0].id).all()
    assert len(sigs) == 1
    legacy = db_session.query(BAAAcceptance).filter_by(organization_id=ORG_A_ID).all()
    assert len(legacy) == 1


def test_accept_version_bump(client_a, db_session, template, seed_users):
    """A prior is_current=True doc with a different version is demoted; a
    fresh row is inserted for the current version."""
    import uuid
    from datetime import datetime, timedelta

    old = BAADocument(
        id=str(uuid.uuid4()),
        organization_id=ORG_A_ID,
        version="0.9",
        s3_key=None,
        issued_at=datetime.utcnow() - timedelta(days=400),
        effective_at=datetime.utcnow() - timedelta(days=400),
        next_review_at=datetime.utcnow() - timedelta(days=35),
        is_current=True,
        uploaded_by_user_id=seed_users["user_a"].id,
    )
    db_session.add(old)
    db_session.commit()

    r = client_a.post(
        "/saas/baa/clickthrough",
        json={"title": "VP Compliance", "checkbox_text": template["checkbox_text"]},
    )
    assert r.status_code == 200, r.text

    db_session.refresh(old)
    assert old.is_current is False

    current_docs = (
        db_session.query(BAADocument)
        .filter_by(organization_id=ORG_A_ID, is_current=True)
        .all()
    )
    assert len(current_docs) == 1
    assert current_docs[0].version == template["version"]
    assert current_docs[0].id != old.id


def test_accept_capability_denied(client_rep, db_session, template):
    """A rep-role user lacks settings.baa.sign and gets 403; no rows written."""
    response = client_rep.post(
        "/saas/baa/clickthrough",
        json={"title": "Sales Rep", "checkbox_text": template["checkbox_text"]},
    )
    assert response.status_code == 403, response.text
    body = response.json()
    assert body["detail"]["error"] == "missing_capability"
    assert body["detail"]["capability"] == "settings.baa.sign"

    assert db_session.query(BAADocument).filter_by(organization_id=ORG_A_ID).count() == 0
    assert db_session.query(BAASignatory).count() == 0
    assert db_session.query(BAAAcceptance).filter_by(organization_id=ORG_A_ID).count() == 0


def test_accept_tamper_guard(client_a, db_session):
    """Mismatched checkbox_text returns 400; no rows written."""
    response = client_a.post(
        "/saas/baa/clickthrough",
        json={"title": "CCO", "checkbox_text": "I accept whatever."},
    )
    assert response.status_code == 400, response.text
    assert "does not match" in response.json()["detail"].lower()

    assert db_session.query(BAADocument).filter_by(organization_id=ORG_A_ID).count() == 0
    assert db_session.query(BAASignatory).count() == 0
    assert db_session.query(BAAAcceptance).filter_by(organization_id=ORG_A_ID).count() == 0
