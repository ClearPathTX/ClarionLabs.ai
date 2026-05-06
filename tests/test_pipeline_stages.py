"""Tests for organization_pipeline_stages — per-org custom funnel buckets.

Covers:
  - Lazy seeding of 5 predefined stages on first read
  - Predefined stages cannot be deleted, can be disabled
  - Linear-insert (repoint_existing_children=True) extends the chain
  - Parallel branch (repoint_existing_children=False) creates siblings
  - Cumulative roll-up: subtree sums, sibling exclusion, non-funnel passthrough
  - Single-root invariant
  - Cycle prevention
  - Per-object scope isolation
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pipeline-stages-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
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
    User,
    Organization,
    OrganizationMember,
    OrganizationLeadSourceCampaignMapping,
    OrganizationLeadSourceMapping,
    OrganizationPipelineStage,
    OrganizationSalesforceObject,
    OrganizationSalesforceField,
    OrganizationStageMapping,
    RevokedToken,
)
from app.core.security import get_password_hash
from app.core.saas_security import get_current_saas_user
from app.routes import salesforce_mapping_api
from app.services.sf_mapping_seed import (
    ensure_pipeline_stages_seeded,
    PREDEFINED_STAGE_KEYS_IN_ORDER,
)


_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    OrganizationSalesforceObject.__table__,
    OrganizationSalesforceField.__table__,
    OrganizationStageMapping.__table__,
    OrganizationLeadSourceMapping.__table__,
    OrganizationLeadSourceCampaignMapping.__table__,
    OrganizationPipelineStage.__table__,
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
def setup_org(db_session):
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org", status="active")
    db_session.add(org)
    user = User(
        id=1,
        email="admin@test.com",
        hashed_password=get_password_hash("testpass"),
        is_active=True,
    )
    db_session.add(user)
    member = OrganizationMember(
        id="mem-1",
        organization_id=ORG_ID,
        user_id=1,
        role="admin",
        status="active",
    )
    db_session.add(member)
    db_session.commit()
    return {"user": user, "member": member}


@pytest.fixture(autouse=True)
def _mock_rls():
    """SQLite doesn't have Postgres set_config / SET LOCAL — patch the two
    spots that use it so RLS activation is a no-op in tests."""
    with patch("app.routes.salesforce_mapping_api._activate_rls_for_sf"):
        # OrgSFContext directly executes set_config; intercept by replacing
        # Session.execute when given a set_config statement. Simpler: patch
        # the function inline.
        from sqlalchemy.orm import Session as _SessionCls
        _orig_execute = _SessionCls.execute

        def _patched_execute(self, clause, params=None, *a, **kw):
            try:
                # text() clauses expose .text; skip set_config calls in SQLite
                clause_text = getattr(clause, "text", "")
                if isinstance(clause_text, str) and "set_config" in clause_text:
                    class _Result:
                        def fetchone(self_inner):
                            return None
                    return _Result()
            except Exception:
                pass
            return _orig_execute(self, clause, params, *a, **kw)

        with patch.object(_SessionCls, "execute", _patched_execute):
            yield


@pytest.fixture
def client(db_session, setup_org):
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


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------


def test_seeding_creates_five_predefined_stages_in_linear_chain(db_session, setup_org):
    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    db_session.commit()

    rows = db_session.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == ORG_ID,
        OrganizationPipelineStage.object_scope == "Lead",
    ).order_by(OrganizationPipelineStage.display_order.asc()).all()

    assert len(rows) == 5
    keys = [r.stage_key for r in rows]
    assert keys == PREDEFINED_STAGE_KEYS_IN_ORDER

    # Linear-chain parent pointers: new → pending_vob → viable_vob → pitched → admitted
    parents = {r.stage_key: r.parent_stage_key for r in rows}
    assert parents["new"] is None
    assert parents["pending_vob"] == "new"
    assert parents["viable_vob"] == "pending_vob"
    assert parents["pitched"] == "viable_vob"
    assert parents["admitted"] == "pitched"

    # All predefined, all funnel, all enabled
    assert all(r.is_predefined for r in rows)
    assert all(r.is_funnel_stage for r in rows)
    assert all(r.is_enabled for r in rows)


def test_seeding_is_idempotent(db_session, setup_org):
    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    db_session.commit()
    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    db_session.commit()
    cnt = db_session.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == ORG_ID,
        OrganizationPipelineStage.object_scope == "Lead",
    ).count()
    assert cnt == 5


def test_seeding_per_object_scope_independent(db_session, setup_org):
    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Opportunity")
    db_session.commit()
    lead_count = db_session.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == ORG_ID,
        OrganizationPipelineStage.object_scope == "Lead",
    ).count()
    opp_count = db_session.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == ORG_ID,
        OrganizationPipelineStage.object_scope == "Opportunity",
    ).count()
    assert lead_count == 5
    assert opp_count == 5


# ---------------------------------------------------------------------------
# CRUD via API
# ---------------------------------------------------------------------------


def test_get_pipeline_stages_seeds_on_first_read(client):
    resp = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 5
    assert {s["stage_key"] for s in body} == set(PREDEFINED_STAGE_KEYS_IN_ORDER)


def test_create_parallel_branch_keeps_existing_children(client):
    # Seed
    client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead")
    # Add Transferred branching from pending_vob WITHOUT repointing children
    resp = client.post("/saas/salesforce-mapping/pipeline-stages", json={
        "object_scope": "Lead",
        "label": "Transferred",
        "color": "#ff0000",
        "is_funnel_stage": True,
        "parent_stage_key": "pending_vob",
        "repoint_existing_children": False,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["stage_key"] == "transferred"
    assert body["parent_stage_key"] == "pending_vob"

    # Viable VOB should STILL have parent pending_vob (sibling of transferred)
    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    by_key = {s["stage_key"]: s for s in listing}
    assert by_key["viable_vob"]["parent_stage_key"] == "pending_vob"
    assert by_key["transferred"]["parent_stage_key"] == "pending_vob"


def test_create_linear_insert_repoints_existing_children(client):
    client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead")
    # Insert "VOB Sent" between pending_vob and viable_vob
    resp = client.post("/saas/salesforce-mapping/pipeline-stages", json={
        "object_scope": "Lead",
        "label": "VOB Sent",
        "color": "#0000ff",
        "is_funnel_stage": True,
        "parent_stage_key": "pending_vob",
        "repoint_existing_children": True,
    })
    assert resp.status_code == 200, resp.text
    new_key = resp.json()["stage_key"]

    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    by_key = {s["stage_key"]: s for s in listing}
    # VOB Sent's parent is pending_vob
    assert by_key[new_key]["parent_stage_key"] == "pending_vob"
    # Viable VOB has been repointed to VOB Sent
    assert by_key["viable_vob"]["parent_stage_key"] == new_key
    # Pitched and admitted unchanged
    assert by_key["pitched"]["parent_stage_key"] == "viable_vob"
    assert by_key["admitted"]["parent_stage_key"] == "pitched"


def test_create_non_funnel_bucket(client):
    client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead")
    resp = client.post("/saas/salesforce-mapping/pipeline-stages", json={
        "object_scope": "Lead",
        "label": "Not Viable",
        "color": "#999999",
        "is_funnel_stage": False,
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_funnel_stage"] is False
    assert body["parent_stage_key"] is None


def test_cannot_delete_predefined_stage(client):
    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    pending_vob = next(s for s in listing if s["stage_key"] == "pending_vob")
    resp = client.delete(f"/saas/salesforce-mapping/pipeline-stages/{pending_vob['id']}")
    assert resp.status_code == 400
    assert "predefined" in resp.json()["detail"].lower()


def test_can_disable_predefined_stage(client):
    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    pitched = next(s for s in listing if s["stage_key"] == "pitched")
    resp = client.put(
        f"/saas/salesforce-mapping/pipeline-stages/{pitched['id']}",
        json={"is_enabled": False},
    )
    assert resp.status_code == 200
    assert resp.json()["is_enabled"] is False


def test_delete_custom_stage_reparents_children(client):
    client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead")
    # Insert VOB Sent between pending_vob and viable_vob
    insert_resp = client.post("/saas/salesforce-mapping/pipeline-stages", json={
        "object_scope": "Lead",
        "label": "VOB Sent",
        "is_funnel_stage": True,
        "parent_stage_key": "pending_vob",
        "repoint_existing_children": True,
    })
    vob_sent_id = insert_resp.json()["id"]
    vob_sent_key = insert_resp.json()["stage_key"]

    # Now delete VOB Sent — viable_vob should re-parent back to pending_vob
    resp = client.delete(f"/saas/salesforce-mapping/pipeline-stages/{vob_sent_id}")
    assert resp.status_code == 200, resp.text
    assert resp.json()["children_reparented"] >= 1

    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    by_key = {s["stage_key"]: s for s in listing}
    assert vob_sent_key not in by_key
    assert by_key["viable_vob"]["parent_stage_key"] == "pending_vob"


def test_reject_creating_second_root(client):
    client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead")
    resp = client.post("/saas/salesforce-mapping/pipeline-stages", json={
        "object_scope": "Lead",
        "label": "Alt Root",
        "is_funnel_stage": True,
        "parent_stage_key": None,
    })
    assert resp.status_code == 400
    assert "root" in resp.json()["detail"].lower()


def test_reject_cycle_via_update(client):
    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    by_key = {s["stage_key"]: s for s in listing}
    # Try to point pending_vob's parent at admitted (which descends from pending_vob).
    resp = client.put(
        f"/saas/salesforce-mapping/pipeline-stages/{by_key['pending_vob']['id']}",
        json={"parent_stage_key": "admitted"},
    )
    assert resp.status_code == 400
    assert "cycle" in resp.json()["detail"].lower()


def test_reorder_endpoint_updates_display_order(client):
    listing = client.get("/saas/salesforce-mapping/pipeline-stages?object_scope=Lead").json()
    by_key = {s["stage_key"]: s for s in listing}
    new_order_payload = [
        {"id": by_key["pending_vob"]["id"], "display_order": 1},
        {"id": by_key["new"]["id"], "display_order": 2},
        {"id": by_key["viable_vob"]["id"], "display_order": 3},
        {"id": by_key["pitched"]["id"], "display_order": 4},
        {"id": by_key["admitted"]["id"], "display_order": 5},
    ]
    resp = client.put(
        "/saas/salesforce-mapping/pipeline-stages-reorder",
        json={"object_scope": "Lead", "items": new_order_payload},
    )
    assert resp.status_code == 200, resp.text
    after = resp.json()
    assert [s["stage_key"] for s in after][:2] == ["pending_vob", "new"]


# ---------------------------------------------------------------------------
# Tree-based cumulative roll-up (exercised through OrgSFContext)
# ---------------------------------------------------------------------------


def test_cumulative_with_default_linear_chain(db_session, setup_org):
    """With the seeded linear chain, the new tree-based cumulative output
    matches the legacy CUMULATIVE_STAGE_INCLUDES exactly."""
    from app.services.sf_mapping_context import OrgSFContext, apply_cumulative_funnel_tree

    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    db_session.commit()
    ctx = OrgSFContext(db_session, ORG_ID)

    raw = {"new": 100, "pending_vob": 50, "viable_vob": 30, "pitched": 20, "admitted": 10}
    out = apply_cumulative_funnel_tree(raw, ctx, "Lead")

    # Legacy expected values (linear chain subtree sums)
    assert out["admitted"] == 10
    assert out["pitched"] == 30          # pitched + admitted
    assert out["viable_vob"] == 60       # viable + pitched + admitted
    assert out["pending_vob"] == 110     # pending + viable + pitched + admitted
    assert out["new"] == 210             # new + pending + viable + pitched + admitted


def test_cumulative_with_sibling_branch(db_session, setup_org):
    """Add 'transferred' as a sibling of 'viable_vob' under 'pending_vob'.

    Cumulative pending_vob includes both branches; cumulative viable_vob
    must NOT include transferred (siblings are mutually-exclusive)."""
    from app.services.sf_mapping_context import OrgSFContext, apply_cumulative_funnel_tree

    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    # Insert transferred as a parallel branch of pending_vob
    db_session.add(OrganizationPipelineStage(
        organization_id=ORG_ID,
        object_scope="Lead",
        stage_key="transferred",
        label="Transferred",
        color="#ff0000",
        is_predefined=False,
        is_enabled=True,
        display_order=10,
        is_funnel_stage=True,
        parent_stage_key="pending_vob",
    ))
    db_session.commit()

    ctx = OrgSFContext(db_session, ORG_ID)
    raw = {
        "new": 10,
        "pending_vob": 3,
        "transferred": 3,
        "viable_vob": 4,
        "pitched": 2,
        "admitted": 1,
    }
    out = apply_cumulative_funnel_tree(raw, ctx, "Lead")

    # Subtree sums — matches the worked example in the plan
    assert out["admitted"] == 1
    assert out["pitched"] == 3                 # pitched + admitted
    assert out["viable_vob"] == 7              # viable + pitched + admitted (no transferred!)
    assert out["transferred"] == 3             # terminal sibling
    assert out["pending_vob"] == 13            # pending + viable + pitched + admitted + transferred
    assert out["new"] == 23                    # all funnel stages


def test_cumulative_passes_through_non_funnel_bucket(db_session, setup_org):
    from app.services.sf_mapping_context import OrgSFContext, apply_cumulative_funnel_tree

    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    db_session.add(OrganizationPipelineStage(
        organization_id=ORG_ID,
        object_scope="Lead",
        stage_key="not_viable",
        label="Not Viable",
        color="#888",
        is_predefined=False,
        is_enabled=True,
        display_order=20,
        is_funnel_stage=False,
        parent_stage_key=None,
    ))
    db_session.commit()

    ctx = OrgSFContext(db_session, ORG_ID)
    raw = {"new": 10, "pending_vob": 2, "viable_vob": 0, "pitched": 0, "admitted": 0, "not_viable": 5}
    out = apply_cumulative_funnel_tree(raw, ctx, "Lead")

    # Non-funnel passthrough — never absorbed into any subtree sum
    assert out["not_viable"] == 5
    assert out["pending_vob"] == 2
    # Verify no_viable count is independent of funnel cumulative
    assert out["new"] == 12  # new + pending_vob (rest are 0)


def test_disabled_predefined_stage_is_skipped_in_subtree_walk(db_session, setup_org):
    """Disabling Pitched should re-attach Admitted to Viable VOB transparently —
    cumulative Viable VOB still includes Admitted, even though the pitched row
    still exists in the DB."""
    from app.services.sf_mapping_context import OrgSFContext, apply_cumulative_funnel_tree

    ensure_pipeline_stages_seeded(db_session, ORG_ID, "Lead")
    pitched = db_session.query(OrganizationPipelineStage).filter(
        OrganizationPipelineStage.organization_id == ORG_ID,
        OrganizationPipelineStage.object_scope == "Lead",
        OrganizationPipelineStage.stage_key == "pitched",
    ).one()
    pitched.is_enabled = False
    db_session.commit()

    ctx = OrgSFContext(db_session, ORG_ID)
    raw = {"new": 0, "pending_vob": 0, "viable_vob": 4, "pitched": 0, "admitted": 1}
    out = apply_cumulative_funnel_tree(raw, ctx, "Lead")
    # Pitched is disabled — does not appear in funnel_stages_for() output
    assert "pitched" not in out
    # Viable VOB cumulative includes Admitted via the effective-parent walk
    assert out["viable_vob"] == 5
    assert out["admitted"] == 1
