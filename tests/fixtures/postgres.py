"""
Postgres fixture for tests that need real Postgres features (FTS, trigram, etc.).

Activation:
- If `TEST_PG_URL` env var is set (e.g. ``postgresql+psycopg2://user:pw@localhost:5432/clarion_test``),
  a session-scoped engine is created against it and migration 157's tsvector
  scaffolding is installed.
- If unset, tests requesting `pg_db` are skipped automatically.
- If ``testcontainers[postgresql]`` is importable AND ``TEST_PG_USE_CONTAINER=1``,
  a `postgres:14` container is spun up for the session. Falls back to skip if
  the import or container start fails.

The fixture creates only the conversations + messages + minimal user/org tables
needed by the FTS tests. It runs the same SQL the migration runs (idempotent
trigger + GIN index) so the tests do not depend on alembic running locally.
"""
from __future__ import annotations

import os
import uuid
from typing import Iterator

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

# Reuse the test app's metadata-aware imports.
from app.db.session import Base
from app.models.sqlalchemy_models import (
    Conversation,
    Message,
    Organization,
    OrganizationMember,
    User,
)


_TSVECTOR_SQL = """
ALTER TABLE messages ADD COLUMN IF NOT EXISTS search_vector tsvector;

CREATE OR REPLACE FUNCTION messages_search_vector_update()
RETURNS trigger AS $$
BEGIN
    NEW.search_vector := to_tsvector('english', coalesce(NEW.content, ''));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS messages_search_vector_trigger ON messages;
CREATE TRIGGER messages_search_vector_trigger
BEFORE INSERT OR UPDATE OF content ON messages
FOR EACH ROW EXECUTE FUNCTION messages_search_vector_update();

UPDATE messages
   SET search_vector = to_tsvector('english', coalesce(content, ''))
 WHERE search_vector IS NULL;

CREATE INDEX IF NOT EXISTS ix_message_search_vector
ON messages USING gin(search_vector);
"""


# Tables we create in the FTS test DB. Keep this minimal — anything we add here
# is also a maintenance burden if its FK graph grows.
_FTS_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    Conversation.__table__,
    Message.__table__,
]


def _resolve_pg_url() -> str | None:
    """Return a Postgres URL, optionally starting a testcontainer."""
    url = os.environ.get("TEST_PG_URL")
    if url:
        return url

    if os.environ.get("TEST_PG_USE_CONTAINER") == "1":
        try:
            from testcontainers.postgres import PostgresContainer  # type: ignore

            container = PostgresContainer("postgres:14")
            container.start()
            # Stash on a module-level set so we can stop it later.
            _ACTIVE_CONTAINERS.append(container)
            return container.get_connection_url()
        except Exception:  # noqa: BLE001 — best-effort fallback
            return None

    return None


_ACTIVE_CONTAINERS: list = []


@pytest.fixture(scope="session")
def pg_engine():
    url = _resolve_pg_url()
    if not url:
        pytest.skip(
            "TEST_PG_URL not set and no Postgres container available; "
            "skipping FTS tests. Set TEST_PG_URL to a Postgres DSN to enable."
        )

    engine = create_engine(url, future=True)

    # Best-effort sanity check before spending time on schema setup.
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres at TEST_PG_URL is unreachable: {exc}")

    # Create only the tables we need. Drop-then-create so a stale schema
    # from a previous run can't poison this one.
    Base.metadata.drop_all(bind=engine, tables=list(reversed(_FTS_TEST_TABLES)))
    Base.metadata.create_all(bind=engine, tables=_FTS_TEST_TABLES)

    # Install tsvector + trigger + GIN index (mirrors migration 157).
    with engine.begin() as conn:
        for stmt in _TSVECTOR_SQL.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(text(stmt))

    try:
        yield engine
    finally:
        # Tear down in reverse so FK ordering is happy.
        Base.metadata.drop_all(bind=engine, tables=list(reversed(_FTS_TEST_TABLES)))
        engine.dispose()
        for c in _ACTIVE_CONTAINERS:
            try:
                c.stop()
            except Exception:  # noqa: BLE001
                pass
        _ACTIVE_CONTAINERS.clear()


@pytest.fixture
def pg_db(pg_engine) -> Iterator[Session]:
    """Per-test Postgres session; truncates the FTS-relevant tables on teardown."""
    SessionLocal = sessionmaker(bind=pg_engine, future=True, expire_on_commit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        # Truncate everything we created. CASCADE handles FK ordering for us.
        with pg_engine.begin() as conn:
            tbls = ", ".join(t.name for t in _FTS_TEST_TABLES)
            conn.execute(text(f"TRUNCATE {tbls} RESTART IDENTITY CASCADE"))
        session.close()


@pytest.fixture
def pg_seed(pg_db: Session):
    """Two orgs + two users + memberships for FTS isolation tests."""
    org_a = Organization(
        id="00000000-0000-4000-a000-aaaaaaaa0001",
        name="FTS Org Alpha",
        slug="fts-org-alpha",
        industry="addiction_treatment",
        status="active",
    )
    org_b = Organization(
        id="00000000-0000-4000-a000-bbbbbbbb0002",
        name="FTS Org Beta",
        slug="fts-org-beta",
        industry="addiction_treatment",
        status="active",
    )
    pg_db.add_all([org_a, org_b])
    pg_db.flush()

    user_a = User(
        email=f"fts-a-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="x",
        full_name="FTS User A",
        is_active=True,
        role="client",
    )
    user_b = User(
        email=f"fts-b-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="x",
        full_name="FTS User B",
        is_active=True,
        role="client",
    )
    pg_db.add_all([user_a, user_b])
    pg_db.flush()

    pg_db.add_all([
        OrganizationMember(
            id=f"mem-{uuid.uuid4().hex[:8]}",
            organization_id=org_a.id,
            user_id=user_a.id,
            role="admin",
            status="active",
        ),
        OrganizationMember(
            id=f"mem-{uuid.uuid4().hex[:8]}",
            organization_id=org_b.id,
            user_id=user_b.id,
            role="admin",
            status="active",
        ),
    ])
    pg_db.commit()

    return {
        "org_a": org_a,
        "org_b": org_b,
        "user_a": user_a,
        "user_b": user_b,
    }
