"""
Flagler client feedback regression tests — verifies each item from
Michelle's 2026-05-28 feedback is implemented end-to-end.

Items covered:
  1. (Frontend-only) Account/Amount columns removed from leads list view
     — not testable on backend; verified via tsc + visual inspection.
  2. Lead Owner: API stops conflating created_by_user_id with owner_user_id;
     /claim endpoint lets reps self-assign unowned leads.
  3. (Frontend-only) Source column renders lead_source text.
  4. Stage mapping: dup-key bug fixed ('missed call' → 'Needs F/U').
  5. Hotlist filter: server-side ?hotlist=true narrows to the 6 active-
     pipeline stages Michelle named.

Modeled on test_crm3_features.py (which passes cleanly under the same
SQLite-in-memory conftest pattern).
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-flagler-feedback-tests-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("API_KEY", "test-api-key-for-flagler-feedback")

import uuid
import pytest
from datetime import datetime

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI
from fastapi.testclient import TestClient


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, RevokedToken,
    CRMEnhancement, CRMVOBRecord, CRMLeadNote, CRMPicklistValue,
    CRMLeadFile,
    CallLevelData, PowerDialerLead, AuditLog, CampaignPerformance,
    BenPatient, BenInsurancePolicy, BenEligibilityCheck, BenPayer,
    CRMAccount, CRMContact, CRMLeadFollower,
    FacilityRepAssignmentDB,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.crm import router as crm_router
from app.routes.crm.opportunities import (
    HOTLIST_STAGES,
    FALLBACK_STATUS_TO_LABEL,
    CANONICAL_PIPELINE_STAGES,
    _statuses_for_stages,
    _lead_to_opp_dict,
)

BenEligibilityCheck.__table__.c.tags.default = None


app = FastAPI(title="Flagler Feedback Tests")
app.include_router(crm_router)


_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    CRMEnhancement.__table__,
    CRMVOBRecord.__table__,
    CRMLeadNote.__table__,
    CRMPicklistValue.__table__,
    CallLevelData.__table__,
    PowerDialerLead.__table__,
    AuditLog.__table__,
    CampaignPerformance.__table__,
    CRMAccount.__table__,
    CRMContact.__table__,
    CRMLeadFollower.__table__,
    CRMLeadFile.__table__,
    BenPayer.__table__,
    BenPatient.__table__,
    BenInsurancePolicy.__table__,
    BenEligibilityCheck.__table__,
    # apply_facility_filter (called by list_opportunities) queries
    # facility_rep_assignments for non-admin scoping — needs to exist
    # under SQLite even when empty.
    FacilityRepAssignmentDB.__table__,
]


ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"


# ============================================================================
# FIXTURES
# ============================================================================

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
def seed_orgs(db_session):
    org_a = Organization(
        id=ORG_A_ID, name="Flagler Test", slug="flagler-test",
        industry="addiction_treatment", status="active",
    )
    org_b = Organization(
        id=ORG_B_ID, name="Other Org", slug="other-org",
        industry="healthcare", status="active",
    )
    db_session.add_all([org_a, org_b])
    db_session.commit()
    return {"org_a": org_a, "org_b": org_b}


@pytest.fixture
def seed_users(db_session, seed_orgs):
    """
    Three users in Org A:
      - admin_a: the admin doing imports / managing the CRM
      - rep_alice: a sales rep claiming leads
      - rep_bob: another sales rep (for race-condition tests)
    """
    admin_a = User(
        email="admin@flagler.test",
        hashed_password=get_password_hash("testpassword"),
        full_name="Admin Flagler", is_active=True, role="admin",
    )
    rep_alice = User(
        email="alice@flagler.test",
        hashed_password=get_password_hash("testpassword"),
        full_name="Alice Rep", is_active=True, role="user",
    )
    rep_bob = User(
        email="bob@flagler.test",
        hashed_password=get_password_hash("testpassword"),
        full_name="Bob Rep", is_active=True, role="user",
    )
    db_session.add_all([admin_a, rep_alice, rep_bob])
    db_session.flush()

    for uid, user in enumerate([admin_a, rep_alice, rep_bob], start=1):
        member = OrganizationMember(
            id=f"mem-aaa-{uid:03d}",
            organization_id=ORG_A_ID,
            user_id=user.id,
            role="admin" if user is admin_a else "member",
            status="active",
        )
        db_session.add(member)
    db_session.commit()
    return {"admin_a": admin_a, "rep_alice": rep_alice, "rep_bob": rep_bob}


def _make_client(db_session, user):
    def _override():
        try:
            yield db_session
        finally:
            pass
    app.dependency_overrides[get_db] = _override
    token = create_access_token(data={"sub": user.id})
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


@pytest.fixture
def client_admin(db_session, seed_users):
    c = _make_client(db_session, seed_users["admin_a"])
    yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client_alice(db_session, seed_users):
    c = _make_client(db_session, seed_users["rep_alice"])
    yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client_bob(db_session, seed_users):
    c = _make_client(db_session, seed_users["rep_bob"])
    yield c
    app.dependency_overrides.clear()


def _make_lead(db_session, org_id=ORG_A_ID, **overrides):
    defaults = dict(
        organization_id=org_id,
        lead_id=f"TEST-{uuid.uuid4().hex[:12]}",
        lead_source="Google Ads",
        status="new",
        contact_name="Test Patient",
        lead_created_at=datetime.now(),
        created_at=datetime.now(),
        updated_at=datetime.now(),
        last_activity_at=datetime.now(),
        is_deleted=False,
        lead_score=0,
        lead_status_flag="none",
    )
    defaults.update(overrides)
    lead = CRMEnhancement(**defaults)
    db_session.add(lead)
    db_session.flush()
    return lead


# ============================================================================
# ITEM 2 — Lead Owner: created_by_user_id must not leak as owner_user_id
# ============================================================================

class TestLeadOwnerResolution:
    """Michelle: 'add lead owner'. After this fix, the API stops silently
    surfacing the row-creator (importer) as the owner, so unassigned leads
    correctly show as unassigned in the UI."""

    def test_created_by_alone_is_NOT_owner(self, db_session, seed_users):
        """Lead with only created_by_user_id set: owner_user_id MUST be null."""
        admin = seed_users["admin_a"]
        lead = _make_lead(
            db_session,
            created_by_user_id=admin.id,
            lead_owner_user_id=None,
            assigned_to_user_id=None,
        )
        db_session.commit()
        d = _lead_to_opp_dict(lead, status_to_label={})
        assert d["owner_user_id"] is None, (
            "owner_user_id leaked from created_by_user_id — CSV-imported leads "
            "would falsely appear owned by the importer"
        )
        # And the bookkeeping field is still present in lead_data for audit:
        assert d["created_by_user_id"] == admin.id

    def test_lead_owner_user_id_is_owner(self, db_session, seed_users):
        admin = seed_users["admin_a"]
        alice = seed_users["rep_alice"]
        lead = _make_lead(
            db_session,
            created_by_user_id=admin.id,
            lead_owner_user_id=alice.id,
        )
        db_session.commit()
        d = _lead_to_opp_dict(lead, status_to_label={})
        assert d["owner_user_id"] == alice.id

    def test_assigned_to_user_id_is_owner_when_no_lead_owner(self, db_session, seed_users):
        admin = seed_users["admin_a"]
        alice = seed_users["rep_alice"]
        lead = _make_lead(
            db_session,
            created_by_user_id=admin.id,
            lead_owner_user_id=None,
            assigned_to_user_id=alice.id,
        )
        db_session.commit()
        d = _lead_to_opp_dict(lead, status_to_label={})
        assert d["owner_user_id"] == alice.id

    def test_list_filter_owner_user_id_skips_created_by(
        self, db_session, seed_users, client_admin,
    ):
        """?owner_user_id=alice must NOT return leads alice merely
        created_by — only leads she actually owns or is assigned to."""
        admin = seed_users["admin_a"]
        alice = seed_users["rep_alice"]
        # Lead 1 — Alice ONLY created it (CSV-import-style); should NOT match
        _make_lead(db_session, created_by_user_id=alice.id, status="contacted")
        # Lead 2 — Alice owns it; SHOULD match
        owned = _make_lead(
            db_session,
            created_by_user_id=admin.id,
            lead_owner_user_id=alice.id,
            status="contacted",
        )
        db_session.commit()

        resp = client_admin.get(f"/crm/opportunities/?owner_user_id={alice.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        returned_ids = {o["id"] for o in body["opportunities"]}
        assert str(owned.id) in returned_ids
        assert len(returned_ids) == 1, (
            f"owner_user_id filter leaked created_by_user_id matches; got {returned_ids}"
        )


# ============================================================================
# ITEM 4 — Stage mapping: 'missed call' must map to 'Needs F/U'
# ============================================================================

class TestStageMapping:
    """Michelle: 'Stage is not being reflected appropriately on the leads
    (showing a lot of pending admits that aren't pending admits)'.

    The duplicate-key bug at opportunities.py:104 silently overwrote
    'missed call' → 'Needs F/U' with → 'Rebook'. Fix verified here."""

    def test_missed_call_maps_to_needs_followup(self):
        assert FALLBACK_STATUS_TO_LABEL["missed call"] == "Needs F/U", (
            "Dup-key bug at opportunities.py:104 has regressed — "
            "'missed call' must map to 'Needs F/U', not 'Rebook'"
        )

    def test_qualified_maps_to_needs_assessment(self):
        """Critical for Flagler — 39,517 leads had status='qualified' and were
        all rendering as 'Pending Admit' (Michelle's complaint). The canonical
        Salesforce 'qualified' status means 'in pipeline', not 'admit-ready'."""
        assert FALLBACK_STATUS_TO_LABEL["qualified"] == "Needs Assessment", (
            "'qualified' must map to 'Needs Assessment' (mid-pipeline), not "
            "'Pending Admit'. If you're regressing this, talk to Michelle "
            "first — her team's biggest stage-bucket depends on it."
        )

    def test_qualified_lead_renders_needs_assessment(self, db_session, seed_users):
        lead = _make_lead(db_session, status="qualified")
        db_session.commit()
        d = _lead_to_opp_dict(lead, status_to_label={})
        assert d["stage_name"] == "Needs Assessment"

    def test_missed_call_lead_renders_correct_stage(self, db_session, seed_users):
        lead = _make_lead(db_session, status="missed call")
        db_session.commit()
        d = _lead_to_opp_dict(lead, status_to_label={})
        assert d["stage_name"] == "Needs F/U", (
            f"Lead with status='missed call' rendered stage={d['stage_name']!r}"
        )

    def test_canonical_stages_unchanged(self):
        """Guard against accidental edits to the canonical pipeline.

        2026-06-01: "New" prepended as the first stage (freshly-intaken,
        unworked leads) — now 9 stages.
        """
        assert CANONICAL_PIPELINE_STAGES == [
            "New",
            "Needs F/U",
            "Needs Assessment",
            "Pending VOB",
            "Approved for Admission",
            "Rebook",
            "Pending Admit",
            "Admitted",
            "Long Term Follow Up",
        ]


# ============================================================================
# ITEM 5 — Hotlist filter: server-side, scoped to 6 active-pipeline stages
# ============================================================================

class TestHotlistFilter:
    """Michelle: 'Hotlist should reflect any status in Needs Follow Up,
    Needs Assessment, Pending VOB, Approved for Admission, Rebook, or
    Pending Admit.'"""

    def test_hotlist_stages_match_michelle_spec(self):
        """The 6 stages must match Michelle's wording exactly."""
        assert HOTLIST_STAGES == frozenset({
            "Needs F/U",
            "Needs Assessment",
            "Pending VOB",
            "Approved for Admission",
            "Rebook",
            "Pending Admit",
        })

    def test_statuses_helper_includes_all_canonical_labels(self):
        result = _statuses_for_stages(HOTLIST_STAGES, status_to_label={})
        for canonical in HOTLIST_STAGES:
            assert canonical.lower() in result, (
                f"Canonical label {canonical!r} missing from helper output"
            )

    def test_statuses_helper_merges_picklist_with_fallback(self):
        """Per-org picklist overrides must be included alongside fallback."""
        picklist = {"urgent_call": "Needs F/U", "sent_vob_form": "Pending VOB"}
        result = _statuses_for_stages(HOTLIST_STAGES, status_to_label=picklist)
        assert "urgent_call" in result
        assert "sent_vob_form" in result
        # Fallback values still present. 2026-06-01: use 'needs_followup'
        # (FALLBACK → 'Needs F/U', in HOTLIST). 'new' now maps to the 'New'
        # stage which is intentionally NOT a hotlist stage, so it's excluded.
        assert "needs_followup" in result
        assert "new" not in result

    def test_hotlist_excludes_admitted_and_ltfu(self):
        """Admitted (closed-won) and Long Term Follow Up must NOT match."""
        result = _statuses_for_stages(HOTLIST_STAGES, status_to_label={})
        # Admitted / ltfu / closed_lost should NOT be in the hotlist set
        assert "admitted" not in result
        assert "long_term_follow_up" not in result
        assert "closed_lost" not in result
        assert "disqualified" not in result

    def test_endpoint_hotlist_true_returns_only_active_stages(
        self, db_session, seed_users, client_admin,
    ):
        """End-to-end: GET /crm/opportunities/?hotlist=true returns only
        leads whose status maps to one of the 6 active-pipeline stages."""
        # Hotlist-eligible leads (one per stage). 2026-06-01: use
        # 'needs_followup' for the Needs F/U slot — 'new' now maps to the
        # 'New' stage which is intentionally NOT in the hotlist.
        _make_lead(db_session, status="needs_followup", contact_name="A_NeedsFU")
        _make_lead(db_session, status="contacted", contact_name="B_NeedsAssess")
        _make_lead(db_session, status="pending_vob", contact_name="C_PendingVOB")
        _make_lead(db_session, status="approved_for_admission", contact_name="D_Approved")
        _make_lead(db_session, status="rebook", contact_name="E_Rebook")
        _make_lead(db_session, status="pending_admit", contact_name="F_PendingAdmit")
        _make_lead(db_session, status="missed call", contact_name="G_MissedCall")
        # NON-hotlist leads: closed/done, plus a brand-new 'New'-stage lead.
        _make_lead(db_session, status="new", contact_name="N_New")
        _make_lead(db_session, status="admitted", contact_name="X_Admitted")
        _make_lead(db_session, status="long_term_follow_up", contact_name="Y_LTFU")
        db_session.commit()

        resp = client_admin.get("/crm/opportunities/?hotlist=true&dedup=false")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        names = {o["contact_name"] for o in body["opportunities"]}

        # All 7 hotlist-eligible leads present
        assert "A_NeedsFU" in names
        assert "B_NeedsAssess" in names
        assert "C_PendingVOB" in names
        assert "D_Approved" in names
        assert "E_Rebook" in names
        assert "F_PendingAdmit" in names
        assert "G_MissedCall" in names, (
            "'missed call' lead missing — the status→stage map regression "
            "would silently exclude it"
        )
        # Closed leads + brand-new 'New'-stage lead excluded from hotlist
        assert "N_New" not in names, (
            "'new' lead should NOT be in the hotlist — it maps to the 'New' "
            "stage, which is intentionally excluded (2026-06-01)"
        )
        assert "X_Admitted" not in names
        assert "Y_LTFU" not in names
        assert body["total"] == 7

    def test_endpoint_hotlist_false_returns_everything_workable(
        self, db_session, seed_users, client_admin,
    ):
        """Without ?hotlist=true, the list endpoint returns all non-excluded
        leads — admitted leads are still in the pipeline view by default."""
        _make_lead(db_session, status="new", contact_name="Hot")
        _make_lead(db_session, status="admitted", contact_name="Won")
        db_session.commit()
        resp = client_admin.get("/crm/opportunities/?dedup=false")
        assert resp.status_code == 200
        names = {o["contact_name"] for o in resp.json()["opportunities"]}
        assert "Hot" in names
        assert "Won" in names  # admitted NOT excluded when hotlist=false


# ============================================================================
# ITEM 2b — Claim endpoint: rep self-assigns an unassigned lead
# ============================================================================

class TestClaimEndpoint:
    """Backing the 'Unassigned + Claim' UI: POST /crm/opportunities/{id}/claim
    sets lead_owner_user_id = current user, but only if the lead is unowned
    (or owned by the same caller — idempotent self-claim)."""

    def test_claim_unowned_lead_succeeds(self, db_session, seed_users, client_alice):
        lead = _make_lead(
            db_session,
            lead_owner_user_id=None,
            assigned_to_user_id=None,
            created_by_user_id=seed_users["admin_a"].id,
        )
        db_session.commit()
        resp = client_alice.post(f"/crm/opportunities/{lead.id}/claim")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["owner_user_id"] == seed_users["rep_alice"].id

        # Verify persisted in DB
        db_session.refresh(lead)
        assert lead.lead_owner_user_id == seed_users["rep_alice"].id

    def test_claim_already_owned_by_other_returns_409(
        self, db_session, seed_users, client_bob,
    ):
        alice = seed_users["rep_alice"]
        lead = _make_lead(db_session, lead_owner_user_id=alice.id)
        db_session.commit()
        resp = client_bob.post(f"/crm/opportunities/{lead.id}/claim")
        assert resp.status_code == 409, resp.text
        detail = resp.json()["detail"]
        # 409 detail must surface the actual owner so the UI can update
        # without a separate refetch round-trip.
        assert detail["error"] == "already_claimed"
        assert detail["owner_user_id"] == alice.id

    def test_claim_self_owned_is_idempotent(self, db_session, seed_users, client_alice):
        alice = seed_users["rep_alice"]
        lead = _make_lead(db_session, lead_owner_user_id=alice.id)
        db_session.commit()
        resp = client_alice.post(f"/crm/opportunities/{lead.id}/claim")
        assert resp.status_code == 200, resp.text
        assert resp.json()["owner_user_id"] == alice.id

    def test_claim_updates_last_activity(self, db_session, seed_users, client_alice):
        lead = _make_lead(db_session, lead_owner_user_id=None)
        original_activity = lead.last_activity_at
        db_session.commit()

        resp = client_alice.post(f"/crm/opportunities/{lead.id}/claim")
        assert resp.status_code == 200

        db_session.refresh(lead)
        assert lead.last_activity_at >= original_activity, (
            "Claim should bump last_activity_at so the claimed lead surfaces "
            "in 'Recently touched' views"
        )

    def test_claim_writes_audit_log(self, db_session, seed_users, client_alice):
        lead = _make_lead(db_session, lead_owner_user_id=None)
        db_session.commit()
        resp = client_alice.post(f"/crm/opportunities/{lead.id}/claim")
        assert resp.status_code == 200

        audit = db_session.query(AuditLog).filter(
            AuditLog.resource_type == "crm_lead",
            AuditLog.resource_id == str(lead.id),
        ).order_by(AuditLog.created_at.desc()).first()
        assert audit is not None
        assert audit.user_id == seed_users["rep_alice"].id


# ============================================================================
# Run inventory — used by the smoke script to display which items map to
# which Michelle requirement.
# ============================================================================

def test_inventory_summary():
    """Meta-test: prints which Michelle items have backend coverage.
    Frontend-only items (1: column removal, 3: Source text) are verified
    via npm run build + the audit memo's UI walk."""
    coverage = {
        "Item 1 — Remove Account/Amount columns": "Frontend only (tsc + build)",
        "Item 2 — Lead Owner": "TestLeadOwnerResolution + TestClaimEndpoint",
        "Item 3 — Source = Lead Source": "Frontend only (tsc + build)",
        "Item 4 — Stage mapping": "TestStageMapping",
        "Item 5 — Hotlist filter": "TestHotlistFilter",
    }
    for k, v in coverage.items():
        print(f"  {k}: {v}")
    assert len(coverage) == 5
