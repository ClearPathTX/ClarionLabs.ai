"""
Shared test fixtures for tenant isolation tests.

Sets up an in-memory SQLite database with two orgs and two admin users
to verify that tenant boundaries are enforced across all endpoints.
"""
import os

# Set environment variables BEFORE any app imports
# (security.py validates SECRET_KEY at import time)
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TSVECTOR
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# PostgreSQL type compatibility for SQLite
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(TSVECTOR, "sqlite")
def _compile_tsvector_sqlite(type_, compiler, **kw):
    # Postgres-only column. Treat as plain TEXT under SQLite so model load works
    # for unit tests; the column is nullable and unused outside FTS code paths.
    return "TEXT"


# Phase 4 Track A — pgvector compatibility shim for SQLite tests. The
# Message.embedding column is `Vector(1536)` in production, but SQLite
# can't store the pgvector type. Treat it as TEXT — column is nullable
# and the conversation_budget assembler doesn't read embeddings, so
# unit tests can persist Message rows without the embedding column
# breaking schema creation.
try:
    from pgvector.sqlalchemy import Vector as _PgVector

    @compiles(_PgVector, "sqlite")
    def _compile_pgvector_sqlite(type_, compiler, **kw):
        return "TEXT"
except ImportError:
    # pgvector not installed — `sqlalchemy_models.py` already substitutes
    # a `_TextVector` fallback in that case, so no shim needed here.
    pass

import json as _json
# Monkey-patch ARRAY bind/result processors so Python lists survive SQLite.
_orig_array_bind = ARRAY.bind_processor
_orig_array_result = ARRAY.result_processor

def _array_bind_sqlite(self, dialect):
    if dialect.name == "sqlite":
        def process(value):
            if value is None:
                return None
            return _json.dumps(value)
        return process
    if _orig_array_bind:
        return _orig_array_bind(self, dialect)
    return None

def _array_result_sqlite(self, dialect, coltype):
    if dialect.name == "sqlite":
        def process(value):
            if value is None:
                return None
            return _json.loads(value)
        return process
    if _orig_array_result:
        return _orig_array_result(self, dialect, coltype)
    return None

ARRAY.bind_processor = _array_bind_sqlite
ARRAY.result_processor = _array_result_sqlite


# BigInteger PK + autoincrement requires the exact type "INTEGER" in SQLite.
# Without this, BigInteger compiles to "BIGINT" and SQLite won't autoincrement.
from sqlalchemy import BigInteger

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


# Several models use Postgres-only `sa.text("'{}'::jsonb")` style server_defaults.
# Under SQLite, the `::jsonb` cast is a parse error. Strip Postgres cast suffixes
# at compile time so the column inherits the literal default.
import re as _re
from sqlalchemy.sql.elements import TextClause as _TextClause

_PG_CAST = _re.compile(r"::\s*\w+")


@compiles(_TextClause, "sqlite")
def _compile_textclause_sqlite(element, compiler, **kw):
    text = element.text
    # Drop Postgres cast suffixes (e.g. ::jsonb, ::uuid). Defaults like 'now()'
    # stay as bare text; SQLite parses them as functions / literals just fine.
    #
    # IMPORTANT: only fire the rewrite when the text actually contains a
    # `::cast` pattern. Otherwise this shim wraps every runtime text()
    # query and SQLAlchemy 2.0 doesn't know how to thread bind parameters
    # through the rewritten string — `text('SELECT :org_id')` would lose
    # its `:org_id` placeholder and SQLite would error with
    # "Incorrect number of bindings supplied". The cast pattern is only
    # used in `server_default` strings, never in runtime queries, so
    # gating on its presence avoids the runtime-query breakage.
    if "::" not in text:
        return compiler.visit_textclause(element, **kw)
    return _PG_CAST.sub("", text)


# Now it's safe to import app modules
# NOTE: We import individual route modules instead of app.main to avoid
# importing heavy ML libraries (xgboost, lightgbm, etc.) that require
# system-level dependencies (libomp) not available in the test environment.
from fastapi import FastAPI

from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, RevokedToken,
    Conversation, Message, Notification, CampaignAlert,
    UserEmailPreference, MessageTemplate, LLMTokenUsage,
    AdGroupPerformance, FacilityService,
    # Project / PinnedArtifact — needed because Conversation.project_id
    # FKs to projects, and PinnedArtifact FKs to projects + messages.
    # Even nullable FKs require the target table to exist under SQLite
    # foreign-key enforcement.
    Project, PinnedArtifact,
    # Phase 4 Track B — project_memory table (1 row per project).
    ProjectMemory,
    # Audit log (used by create endpoints via log_audit)
    AuditLog,
    # CRM models
    CRMEnhancement, CallLevelData, CampaignPerformance,
    # Messenger / Power Dialer models
    PowerDialerLead, LeadMessage,
    # Chat room models
    ChatRoom, ChatRoomMember, ChatRoomMessage,
    # CRM note/follower/pre-screen models
    CRMAccount, CRMContact, CRMLeadNote, CRMLeadFollower, CRMPreScreenRecord,
    # Workflow rules — prospect intake evaluates them on create; without this
    # the create path logs a "no such table: crm_workflow_rules" warning and
    # tests get noisy stderr (and the workflow side-effects silently no-op).
    CRMWorkflowRule,
    # Invitation model
    OrganizationInvitation,
    # B.E.N. eligibility models
    BenPayer, BenPatient, BenInsurancePolicy, BenEligibilityCheck,
    # Phase 6 — anomaly detector reads UserPreferences for sensitivity
    # gating; insights tables source the daily series.
    UserPreferences, MetaAdsInsightsDaily,
    # Phase 7 — workflow multipliers (templates / schedules / runs / notes).
    Template, TemplateSchedule, TemplateRun, MessageNote,
    # B Notes — floating user notepad.
    BNote,
    # Phase 8 / Phase 10 — chart annotations + analysis share-link.
    ChartAnnotation, AnalysisShareLink,
    # Schedule module — org-scoped shifts + slots + audit log.
    ScheduleTemplate, ScheduleTemplateSlot, ScheduleShift, ScheduleSlot,
    ScheduleEventLog,
    # BAA — click-through acceptance + posture + sub-processors.
    # require_capability touches RoleCapability + UserGroupCapabilityOverride
    # unconditionally; we register them so the gate doesn't 500 in tests.
    BAAAcceptance, BAADocument, BAASignatory, BAAPostureItem, SubProcessor,
    Capability, RoleCapability,
    OrganizationUserGroup, OrganizationUserGroupMember,
    UserGroupCapabilityOverride,
    # SF mapping schema — needed for sf_transfer_bootstrap tests; INSERTs
    # under SQLite fail without these tables even when FKs are nullable.
    OrganizationSalesforceObject, OrganizationSalesforceField,
    # Meta Pages — needed for meta_leads_health_tasks tests.
    # OrganizationOAuthConnection is the target of OrganizationMetaPage's
    # nullable oauth_connection_id FK; SQLite needs the table present.
    OrganizationMetaPage, OrganizationOAuthConnection,
    # Epic 12 Phase 2b — facility admin surface. FacilityCampaignOverride
    # / UserFacilityAssignment FK into Facility; ad-account tables carry
    # facility_id FKs that the assignment endpoint flips.
    Facility, UserFacilityAssignment, FacilityCampaignOverride,
    FacilityLeadSourceOverride, FacilityGoal, KpiThresholdOverride,
    OrganizationGoogleAdsAccount, OrganizationMetaAdsAccount,
    # OutboundEmailLog — EmailService.send_email() writes a row per attempt
    # (sent | failed | suppressed). Tests that exercise the send path under
    # SQLite need the table; the model itself has no FKs so order is free.
    OutboundEmailLog,
    # CRMNotificationPrefDefault — R7 default-lookup fallback. No FK; tests
    # that hit get_user_crm_pref expect the table to exist (even empty).
    CRMNotificationPrefDefault,
    # OrganizationEmailSettings — R4 per-org sender override. No FK; the
    # send-email path calls get_org_sender() which queries this table.
    OrganizationEmailSettings,
)
from app.models.activity_models import UserActivity, SecurityEvent
from app.models.saas_models import SaaSRefreshToken
from app.core.security import create_access_token, get_password_hash

# Explicit list of tables needed for tenant isolation tests.
# We cannot use Base.metadata.create_all() because other models
# (e.g. change_events → recommendation_feedback) have FK refs to
# tables that aren't registered yet, causing NoReferencedTableError.
_TEST_TABLES = [
    # --- Core tables (no FKs or FK only to themselves) ---
    Organization.__table__,
    User.__table__,
    BenPayer.__table__,
    # --- FK → organizations, users ---
    RevokedToken.__table__,
    OrganizationMember.__table__,
    FacilityService.__table__,
    AdGroupPerformance.__table__,
    CampaignAlert.__table__,
    UserEmailPreference.__table__,
    # Projects must come before Conversation since Conversation.project_id
    # references it. PinnedArtifact comes after Message because it
    # references both projects and messages.
    Project.__table__,
    Conversation.__table__,
    Message.__table__,
    PinnedArtifact.__table__,
    # ProjectMemory FKs project_id -> projects and last_summarized_message_id
    # -> messages, so it must come AFTER both. Phase 4 Track B.
    ProjectMemory.__table__,
    Notification.__table__,
    MessageTemplate.__table__,
    LLMTokenUsage.__table__,
    UserActivity.__table__,
    SecurityEvent.__table__,
    # --- Audit log (FK → organizations, users) ---
    AuditLog.__table__,
    # --- CRM tables (FK → organizations) ---
    CRMEnhancement.__table__,
    CallLevelData.__table__,
    CampaignPerformance.__table__,
    # --- Messenger / Power Dialer (FK → organizations, self-ref) ---
    PowerDialerLead.__table__,
    LeadMessage.__table__,
    # --- Chat rooms (FK → organizations, users) ---
    ChatRoom.__table__,
    ChatRoomMember.__table__,
    ChatRoomMessage.__table__,
    # --- CRM detail tables (FK → crm_enhancement, organizations, users) ---
    CRMAccount.__table__,
    CRMContact.__table__,
    CRMLeadNote.__table__,
    CRMLeadFollower.__table__,
    CRMPreScreenRecord.__table__,
    CRMWorkflowRule.__table__,
    # --- Invitations (FK → organizations, users) ---
    OrganizationInvitation.__table__,
    # --- B.E.N. eligibility chain (FK order: payer → patient → policy → check) ---
    BenPatient.__table__,
    BenInsurancePolicy.__table__,
    BenEligibilityCheck.__table__,
    # --- SaaS refresh tokens (FK → users) ---
    SaaSRefreshToken.__table__,
    # --- SF mapping schema (object before field; field.object_id → object.id) ---
    OrganizationSalesforceObject.__table__,
    OrganizationSalesforceField.__table__,
    # --- Meta Pages (FK → organizations + organization_oauth_connections) ---
    OrganizationOAuthConnection.__table__,
    OrganizationMetaPage.__table__,
    # --- Phase 6 — anomaly detector deps ---
    UserPreferences.__table__,
    MetaAdsInsightsDaily.__table__,
    # --- Phase 7 — workflow multipliers. Templates FK to Project/Conversation/
    # Message (all already above). Schedules + Runs FK to Templates. MessageNote
    # FKs to Message + User (both already above). Order matters under SQLite FK
    # enforcement — register parents first.
    Template.__table__,
    TemplateSchedule.__table__,
    TemplateRun.__table__,
    MessageNote.__table__,
    BNote.__table__,
    # Phase 8 / Phase 10 — chart annotations FK to User; analysis-share-links
    # FK to Message + Conversation + User. Both register cleanly after the
    # Phase 7 set above.
    ChartAnnotation.__table__,
    AnalysisShareLink.__table__,
    # Schedule module — FK chain: templates → template_slots, shifts →
    # template (nullable) + slots, event_logs → templates+shifts+slots
    # (all nullable). Register parents first under SQLite FK enforcement.
    ScheduleTemplate.__table__,
    ScheduleTemplateSlot.__table__,
    ScheduleShift.__table__,
    ScheduleSlot.__table__,
    ScheduleEventLog.__table__,
    # --- RBAC capability tables (require_capability touches these on every
    # gated route, so they must exist under SQLite even if a test doesn't
    # seed any rows). FK chain: Capability (key) <- RoleCapability,
    # OrganizationUserGroup -> OrganizationUserGroupMember; overrides FK to
    # all three. ---
    Capability.__table__,
    RoleCapability.__table__,
    OrganizationUserGroup.__table__,
    OrganizationUserGroupMember.__table__,
    UserGroupCapabilityOverride.__table__,
    # --- BAA — click-through + posture + sub-processors. ---
    # SubProcessor and BAAPostureItem have no FKs to other tables here.
    # BAADocument FKs organizations + users; BAASignatory FKs BAADocument;
    # BAAAcceptance FKs organizations + users.
    SubProcessor.__table__,
    BAAPostureItem.__table__,
    BAADocument.__table__,
    BAASignatory.__table__,
    BAAAcceptance.__table__,
    # --- Epic 12 Phase 2b — facility admin surface. Facility must come
    # before tables that FK into facilities.id (the user-assignment and
    # campaign-override rows, plus the ad-account facility_id FKs).
    Facility.__table__,
    UserFacilityAssignment.__table__,
    FacilityCampaignOverride.__table__,
    FacilityLeadSourceOverride.__table__,
    # FacilityGoal + KpiThresholdOverride FK into facilities.id, so they
    # register after Facility. KpiThresholdOverride.facility_id is nullable
    # (NULL = org-wide benchmark override).
    FacilityGoal.__table__,
    KpiThresholdOverride.__table__,
    OrganizationGoogleAdsAccount.__table__,
    OrganizationMetaAdsAccount.__table__,
    # --- Email infrastructure (no FKs; soft pointers to org/user). ---
    # OutboundEmailLog is written by EmailService.send_email() on every attempt.
    OutboundEmailLog.__table__,
    # OrganizationEmailSettings is queried by get_org_sender() on every send.
    OrganizationEmailSettings.__table__,
    # CRMNotificationPrefDefault is queried by get_user_crm_pref() as a
    # fallback before the in-code DEFAULT_PREFS dict.
    CRMNotificationPrefDefault.__table__,
]

# Import only the route modules needed for tenant isolation tests
from app.routes import (
    auth_api,
    conversation_api,
    notification_api,
    message_templates_api,
    token_usage_api,
    activity_api,
    messenger_api,
    saas_invitation_api,
    saas_api,
    saas_baa_api,
    saas_facilities_api,
    b_notes_api,
)
from app.routes.crm import router as crm_router
from app.routes.ben import router as ben_router

# Build a minimal FastAPI app with just the routers under test
app = FastAPI(title="Tenant Isolation Test App")
app.include_router(auth_api.router)
app.include_router(conversation_api.router)
app.include_router(notification_api.router)
app.include_router(message_templates_api.router)
app.include_router(token_usage_api.router)
app.include_router(activity_api.router)
app.include_router(crm_router)
app.include_router(messenger_api.router)
app.include_router(saas_invitation_api.router)
app.include_router(saas_api.router)
app.include_router(saas_baa_api.router)
app.include_router(saas_facilities_api.router)
app.include_router(ben_router)
app.include_router(b_notes_api.router)


# ---------------------------------------------------------------------------
# Plugins
# ---------------------------------------------------------------------------
# Postgres-backed fixtures (pg_db, pg_seed) for tests that need real Postgres
# features like full-text search. Auto-skips when TEST_PG_URL is unset.
pytest_plugins = ["tests.fixtures.postgres"]


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"


# ---------------------------------------------------------------------------
# Engine (session-scoped — tables created once)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Enable foreign keys
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Drop duplicate indexes that SQLite refuses but Postgres tolerates.
    # The Facility model declares `index=True` on `organization_id` AND
    # an explicit `Index("ix_facilities_organization_id", ...)` in
    # `__table_args__`. Postgres dedupes via `CREATE INDEX IF NOT EXISTS`
    # in the migration, but SQLAlchemy's `create_all` issues both DDL
    # statements with the same name and SQLite errors out. Strip the
    # duplicates here so the test schema mirrors what production sees
    # after migration 205 runs.
    _seen_index_names: set[str] = set()
    for _table in _TEST_TABLES:
        _new_indexes = []
        for _idx in list(_table.indexes):
            if _idx.name in _seen_index_names:
                continue
            _seen_index_names.add(_idx.name)
            _new_indexes.append(_idx)
        _table.indexes.clear()
        _table.indexes.update(_new_indexes)

    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)

    # The resolver queries `organization_ctm_tracking_numbers` directly via
    # `db.execute(text(...))` — no ORM model exists for that table in this
    # repo, so `create_all` can't pick it up. Create a minimal SQLite-compatible
    # version so the resolver's `_load_tracking_cache` doesn't error under
    # tenant-isolation tests. Production schema is created by alembic
    # migration 206 / 208 (Phase 2.1).
    with engine.begin() as conn:
        conn.execute(_TextClause("""
            CREATE TABLE IF NOT EXISTS organization_ctm_tracking_numbers (
                id TEXT PRIMARY KEY,
                organization_id TEXT NOT NULL,
                facility_id TEXT,
                phone_number TEXT,
                is_active BOOLEAN NOT NULL DEFAULT 1
            )
        """))
    yield engine


# ---------------------------------------------------------------------------
# Per-test session with cleanup
# ---------------------------------------------------------------------------
@pytest.fixture
def db_session(test_engine):
    """Yield a fresh DB session; clean up all rows after each test."""
    TestSession = sessionmaker(bind=test_engine)
    session = TestSession()
    yield session
    session.rollback()
    # Truncate only the test tables (disable FK checks for ordering)
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()
    session.close()


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------
@pytest.fixture
def seed_orgs(db_session):
    """Create two organizations."""
    org_a = Organization(
        id=ORG_A_ID,
        name="Org Alpha",
        slug="org-alpha",
        industry="addiction_treatment",
        status="active",
    )
    org_b = Organization(
        id=ORG_B_ID,
        name="Org Beta",
        slug="org-beta",
        industry="healthcare",
        status="active",
    )
    db_session.add_all([org_a, org_b])
    db_session.commit()
    return {"org_a": org_a, "org_b": org_b}


@pytest.fixture
def seed_users(db_session, seed_orgs):
    """Create two admin users, one per org, with memberships."""
    user_a = User(
        email="admin-a@orgalpha.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Admin Alpha",
        is_active=True,
        role="admin",
    )
    user_b = User(
        email="admin-b@orgbeta.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Admin Beta",
        is_active=True,
        role="admin",
    )
    db_session.add_all([user_a, user_b])
    db_session.flush()  # Assign auto-incremented IDs

    mem_a = OrganizationMember(
        id="mem-aaa-001",
        organization_id=ORG_A_ID,
        user_id=user_a.id,
        role="admin",
        status="active",
    )
    mem_b = OrganizationMember(
        id="mem-bbb-002",
        organization_id=ORG_B_ID,
        user_id=user_b.id,
        role="admin",
        status="active",
    )
    db_session.add_all([mem_a, mem_b])
    db_session.commit()
    return {"user_a": user_a, "user_b": user_b, "mem_a": mem_a, "mem_b": mem_b}


# ---------------------------------------------------------------------------
# Authenticated TestClient instances
# ---------------------------------------------------------------------------
@pytest.fixture
def client_a(db_session, seed_users):
    """TestClient authenticated as Org A admin."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": seed_users["user_a"].id})
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def client_b(db_session, seed_users):
    """TestClient authenticated as Org B admin."""
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    token = create_access_token(data={"sub": seed_users["user_b"].id})
    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
    app.dependency_overrides.clear()
