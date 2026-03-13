"""
B.E.N. (Benefits Eligibility Navigator) Test Fixtures

Sets up an in-memory SQLite database with two orgs, two admin users,
and the B.E.N. tables (patients, policies, eligibility checks, etc.)
for comprehensive CRUD and multi-tenancy testing.
"""
import os

# Set environment variables BEFORE any app imports
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-ben-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("DEFAULT_FACILITY_NPI", "1184384786")
os.environ.setdefault("DEFAULT_FACILITY_NAME", "Test Facility")
os.environ.setdefault("DEFAULT_FACILITY_TAXONOMY", "324500000X")
os.environ.setdefault("DEFAULT_FACILITY_EIN", "872084062")
os.environ.setdefault("STEDI_API_KEY", "test-stedi-key")

import pytest
from datetime import date, datetime
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from fastapi import FastAPI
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


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


# Now safe to import app modules
from app.db.session import Base, get_db
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember, RevokedToken, AuditLog,
    BenPayer, BenPatient, BenInsurancePolicy,
    BenEligibilityCheck, BenBenefit, BenCheckHistory, BenCheckNote,
)
from app.core.security import create_access_token, get_password_hash
from app.routes.ben import router as ben_router

# ---------------------------------------------------------------------------
# Tables needed for B.E.N. tests
# ---------------------------------------------------------------------------
_BEN_TABLES = [
    Organization.__table__,
    User.__table__,
    RevokedToken.__table__,
    OrganizationMember.__table__,
    AuditLog.__table__,
    BenPayer.__table__,
    BenPatient.__table__,
    BenInsurancePolicy.__table__,
    BenEligibilityCheck.__table__,
    BenBenefit.__table__,
    BenCheckHistory.__table__,
    BenCheckNote.__table__,
]

# Build a minimal FastAPI app with just the B.E.N. router
app = FastAPI(title="B.E.N. Test App")
app.include_router(ben_router, prefix="/api/v1")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"


# ---------------------------------------------------------------------------
# Engine (session-scoped — tables created once)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def ben_engine():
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

    Base.metadata.create_all(bind=engine, tables=_BEN_TABLES)
    yield engine


# ---------------------------------------------------------------------------
# Per-test session with cleanup
# ---------------------------------------------------------------------------
@pytest.fixture
def db_session(ben_engine):
    """Yield a fresh DB session; clean up all rows after each test."""
    TestSession = sessionmaker(bind=ben_engine)
    session = TestSession()
    yield session
    session.rollback()
    session.execute(text("PRAGMA foreign_keys=OFF"))
    for table in reversed(_BEN_TABLES):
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
        email="ben-admin-a@orgalpha.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Admin Alpha",
        is_active=True,
        role="admin",
    )
    user_b = User(
        email="ben-admin-b@orgbeta.com",
        hashed_password=get_password_hash("testpassword"),
        full_name="Admin Beta",
        is_active=True,
        role="admin",
    )
    db_session.add_all([user_a, user_b])
    db_session.flush()

    mem_a = OrganizationMember(
        id="ben-mem-aaa-001",
        organization_id=ORG_A_ID,
        user_id=user_a.id,
        role="admin",
        status="active",
    )
    mem_b = OrganizationMember(
        id="ben-mem-bbb-002",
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


# ---------------------------------------------------------------------------
# Helper: create a patient directly in DB
# ---------------------------------------------------------------------------
@pytest.fixture
def make_patient(db_session):
    """Factory fixture to create a BenPatient directly in the DB."""
    import uuid

    def _make(org_id=ORG_A_ID, **overrides):
        defaults = dict(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            first_name="John",
            last_name="Doe",
            date_of_birth=date(1990, 1, 15),
            gender="M",
            phone="555-0100",
            email="john.doe@test.com",
            city="Miami",
            state="FL",
            zip_code="33101",
        )
        defaults.update(overrides)
        patient = BenPatient(**defaults)
        db_session.add(patient)
        db_session.commit()
        db_session.refresh(patient)
        return patient

    return _make


# ---------------------------------------------------------------------------
# Helper: create a policy directly in DB
# ---------------------------------------------------------------------------
@pytest.fixture
def make_policy(db_session):
    """Factory fixture to create a BenInsurancePolicy directly in the DB."""
    import uuid

    def _make(patient_id, org_id=ORG_A_ID, **overrides):
        defaults = dict(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            patient_id=patient_id,
            payer_name="Aetna",
            member_id="W123456789",
            group_number="GRP001",
            plan_name="Aetna PPO",
            plan_type="PPO",
            subscriber_relationship="self",
            is_primary=True,
        )
        defaults.update(overrides)
        policy = BenInsurancePolicy(**defaults)
        db_session.add(policy)
        db_session.commit()
        db_session.refresh(policy)
        return policy

    return _make
