"""
Tests for the Universal Prospect Intake Service.

Covers:
  1. CTM source → creates prospect with correct attribution
  2. Google Ads source → creates prospect with GCLID + attribution
  3. Meta source → creates prospect with facebook_lead_id + attribution
  4. Phone dedup → same phone returns existing lead + system note
  5. GCLID dedup → same GCLID returns existing lead + system note
  6. Cross-source dedup → CTM then Meta with same phone → single prospect
  7. Org isolation → same phone in different orgs → two separate prospects
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-prospect-intake-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("PII_HASH_KEY", "test-pii-hash-key-for-intake-tests")

import pytest
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# ── PostgreSQL type compat for SQLite ────────────────────────────────────
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

# ── App imports ──────────────────────────────────────────────────────────
from app.db.session import Base
from app.models.sqlalchemy_models import (
    Organization, User, OrganizationMember, AuditLog,
    CRMEnhancement, CRMLeadNote, CRMContact,
)
from app.core.security import get_password_hash

# ── Tables ───────────────────────────────────────────────────────────────
_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    AuditLog.__table__,
    CRMContact.__table__,  # create_prospect_from_source flushes against crm_contacts
    CRMEnhancement.__table__,
    CRMLeadNote.__table__,
]

ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"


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
def db(test_engine):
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
def seed(db):
    org_a = Organization(id=ORG_A_ID, name="Org Alpha", slug="org-alpha",
                         industry="addiction_treatment", status="active")
    org_b = Organization(id=ORG_B_ID, name="Org Beta", slug="org-beta",
                         industry="healthcare", status="active")
    db.add_all([org_a, org_b])
    db.commit()
    return {"org_a": org_a, "org_b": org_b}


# ===========================================================================
# HELPERS
# ===========================================================================

def _call_intake(db, org_id, **kwargs):
    """Convenience wrapper around create_prospect_from_source."""
    from app.services.crm_prospect_intake import create_prospect_from_source
    return create_prospect_from_source(db=db, org_id=org_id, **kwargs)


# ===========================================================================
# 1. CTM SOURCE
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_ctm_creates_prospect(mock_rules, db, seed):
    lead, action = _call_intake(
        db, ORG_A_ID,
        contact_name="John Doe",
        contact_phone="5551234567",
        lead_source="CTM Inbound Call",
        attribution_channel="ctm",
        match_method="phone",
        ctm_call_id="CTM-999",
    )
    db.commit()

    assert action == "created"
    assert lead.status == "new"  # 2026-06-01: intake default (was 'prospect'→'open'→'new')
    assert lead.lead_source == "CTM Inbound Call"
    assert lead.attribution_channel == "ctm"
    assert lead.match_method == "phone"
    assert lead.ctm_call_id == "CTM-999"
    assert lead.is_manual_entry is False
    assert lead.contact_phone_hash is not None
    assert lead.lead_id.startswith("PROSPECT-")


# ===========================================================================
# 2. GOOGLE ADS SOURCE
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_google_ads_creates_prospect(mock_rules, db, seed):
    lead, action = _call_intake(
        db, ORG_A_ID,
        contact_phone="5559876543",
        lead_source="Google Ads",
        attribution_channel="google_ads",
        match_method="gclid",
        gclid="CjwKCAtest123",
        campaign_id="12345",
        campaign_name="Competitor Campaign",
    )
    db.commit()

    assert action == "created"
    assert lead.status == "new"  # 2026-06-01: intake default (was 'prospect'→'open'→'new')
    assert lead.lead_source == "Google Ads"
    assert lead.attribution_channel == "google_ads"
    assert lead.match_method == "gclid"
    assert lead.gclid == "CjwKCAtest123"
    assert lead.campaign_name == "Competitor Campaign"


# ===========================================================================
# 3. META SOURCE
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_meta_creates_prospect(mock_rules, db, seed):
    lead, action = _call_intake(
        db, ORG_A_ID,
        contact_name="Jane Smith",
        contact_phone="5551112222",
        contact_email="jane@example.com",
        contact_city="Los Angeles",
        contact_state="CA",
        lead_source="Meta Ads",
        attribution_channel="meta",
        match_method="phone",
        facebook_lead_id="META-LEAD-456",
        campaign_name="Lead Gen Campaign",
    )
    db.commit()

    assert action == "created"
    assert lead.status == "new"  # 2026-06-01: intake default (was 'prospect'→'open'→'new')
    assert lead.lead_source == "Meta Ads"
    assert lead.attribution_channel == "meta"
    assert lead.facebook_lead_id == "META-LEAD-456"
    assert lead.contact_email_hash is not None
    assert lead.contact_name_hash is not None


# ===========================================================================
# 4. PHONE DEDUP — same phone returns existing
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_phone_dedup_returns_existing(mock_rules, db, seed):
    # First call creates
    lead1, action1 = _call_intake(
        db, ORG_A_ID,
        contact_phone="5553334444",
        lead_source="CTM Inbound Call",
        attribution_channel="ctm",
        match_method="phone",
    )
    db.commit()
    assert action1 == "created"

    # Second call with same phone dedupes
    lead2, action2 = _call_intake(
        db, ORG_A_ID,
        contact_phone="5553334444",
        lead_source="Meta Ads",
        attribution_channel="meta",
        match_method="phone",
    )
    db.commit()
    assert action2 == "deduped"
    assert lead2.id == lead1.id

    # System note was created
    notes = db.query(CRMLeadNote).filter(
        CRMLeadNote.lead_id == lead1.id,
        CRMLeadNote.note_type == "system",
    ).all()
    assert len(notes) == 1
    assert "Duplicate contact from Meta Ads" in notes[0].content


# ===========================================================================
# 5. GCLID DEDUP
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_gclid_dedup_returns_existing(mock_rules, db, seed):
    lead1, action1 = _call_intake(
        db, ORG_A_ID,
        contact_phone="5556667777",
        lead_source="Google Ads",
        attribution_channel="google_ads",
        match_method="gclid",
        gclid="CjwKCA-DEDUP-TEST",
    )
    db.commit()
    assert action1 == "created"

    # Same GCLID, different phone
    lead2, action2 = _call_intake(
        db, ORG_A_ID,
        contact_phone="5559990000",
        lead_source="Google Ads",
        attribution_channel="google_ads",
        match_method="gclid",
        gclid="CjwKCA-DEDUP-TEST",
    )
    db.commit()
    assert action2 == "deduped"
    assert lead2.id == lead1.id


# ===========================================================================
# 6. CROSS-SOURCE DEDUP — CTM then Meta same phone
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_cross_source_dedup(mock_rules, db, seed):
    # CTM creates first
    lead1, _ = _call_intake(
        db, ORG_A_ID,
        contact_phone="5550001111",
        lead_source="CTM Inbound Call",
        attribution_channel="ctm",
        match_method="phone",
    )
    db.commit()

    # Meta with same phone dedupes
    lead2, action2 = _call_intake(
        db, ORG_A_ID,
        contact_phone="5550001111",
        contact_name="From Meta",
        lead_source="Meta Ads",
        attribution_channel="meta",
        match_method="phone",
    )
    db.commit()

    assert action2 == "deduped"
    assert lead2.id == lead1.id
    # Original source preserved (first-touch attribution)
    assert lead2.lead_source == "CTM Inbound Call"
    assert lead2.attribution_channel == "ctm"


# ===========================================================================
# 7. ORG ISOLATION — same phone in different orgs → two prospects
# ===========================================================================

@patch("app.services.crm_workflow_engine.evaluate_rules")
def test_org_isolation_no_cross_dedup(mock_rules, db, seed):
    lead_a, action_a = _call_intake(
        db, ORG_A_ID,
        contact_phone="5552223333",
        lead_source="CTM Inbound Call",
        attribution_channel="ctm",
        match_method="phone",
    )
    db.commit()

    lead_b, action_b = _call_intake(
        db, ORG_B_ID,
        contact_phone="5552223333",
        lead_source="CTM Inbound Call",
        attribution_channel="ctm",
        match_method="phone",
    )
    db.commit()

    assert action_a == "created"
    assert action_b == "created"
    assert lead_a.id != lead_b.id
    assert lead_a.organization_id == ORG_A_ID
    assert lead_b.organization_id == ORG_B_ID
