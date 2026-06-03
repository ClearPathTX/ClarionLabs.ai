"""
Tests for multi-account CTM support in the Meta -> CTM module.

Covers the substrate that does NOT require the full FastAPI app:
  - resolve_ctm_credentials: default row -> env creds; connected row -> decrypt.
  - validate_and_list_reactors: returns (False, []) on auth failure.
  - Sync worker account scoping: the deactivation loop must be scoped to the
    account so syncing account A never deactivates account B's reactors
    (the cross-account churn regression).

External CTM HTTP is mocked — these tests never hit the real API.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import base64
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, TSVECTOR
from sqlalchemy import BigInteger
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(TSVECTOR, "sqlite")
def _compile_tsvector_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.models.sqlalchemy_models import (
    Base,
    CtmFormReactor,
    OrganizationCtmAccount,
)
from app.services import ctm_service
from app.services.ctm_service import (
    CtmCredentials,
    resolve_ctm_credentials,
    validate_and_list_reactors,
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def _pragma(dbapi_conn, _rec):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=OFF")  # we don't seed the full FK chain
    cur.close()


TestSession = sessionmaker(bind=engine)

ORG = "00000000-0000-4000-a000-000000000001"


@pytest.fixture(scope="module", autouse=True)
def _tables():
    tables = [OrganizationCtmAccount.__table__, CtmFormReactor.__table__]
    Base.metadata.create_all(bind=engine, tables=tables)
    yield
    Base.metadata.drop_all(bind=engine, tables=tables)


@pytest.fixture
def db():
    s = TestSession()
    yield s
    s.rollback()
    s.execute(CtmFormReactor.__table__.delete())
    s.execute(OrganizationCtmAccount.__table__.delete())
    s.commit()
    s.close()


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _account(db, *, is_default=False, ctm_account_id="ACCT", access=None, secret=None, selected=None):
    acct = OrganizationCtmAccount(
        organization_id=ORG,
        ctm_account_id=ctm_account_id,
        account_name=f"acct-{ctm_account_id}",
        encrypted_access_key=access,
        encrypted_secret_key=secret,
        selected_ctm_reactor_ids=selected,
        is_default=is_default,
        sync_enabled=False,   # forwarding-only: CPTS must not sync it
        status="active",
    )
    db.add(acct)
    db.flush()
    return acct


# ---------------------------------------------------------------------------
# resolve_ctm_credentials
# ---------------------------------------------------------------------------


def test_default_account_resolves_to_env_creds(db):
    acct = _account(db, is_default=True, ctm_account_id="ENV_ACCT")
    with patch.object(ctm_service.settings, "CTM_ACCESS_KEY", "envaccess"), \
         patch.object(ctm_service.settings, "CTM_SECRET_KEY", "envsecret"), \
         patch.object(ctm_service.settings, "CTM_ACCOUNT_ID", "ENV_ACCT"), \
         patch.object(ctm_service.settings, "CTM_BASIC_AUTH_TOKEN", ""):
        creds = resolve_ctm_credentials(acct)
    assert creds is not None
    assert creds.account_id == "ENV_ACCT"
    expected = base64.b64encode(b"envaccess:envsecret").decode()
    assert creds.auth_token == expected


def test_connected_account_decrypts_keys(db):
    # encrypt_token is a graceful pass-through when no ENCRYPTION_KEY is set,
    # so the stored "encrypted" value round-trips to the same plaintext.
    from app.core.encryption import encrypt_token

    acct = _account(
        db,
        ctm_account_id="CONNECTED",
        access=encrypt_token("liveaccess"),
        secret=encrypt_token("livesecret"),
        selected=["FRT1"],
    )
    creds = resolve_ctm_credentials(acct)
    assert creds is not None
    assert creds.account_id == "CONNECTED"
    assert creds.auth_token == base64.b64encode(b"liveaccess:livesecret").decode()


def test_forwarding_account_is_active_but_not_cpts_synced(db):
    # A forwarding-only connected account: sync_enabled=False so CPTS's CTM
    # dispatchers skip it, but it's still "active" for our feature.
    acct = _account(db, ctm_account_id="FWD", access="x", secret="y")
    assert acct.sync_enabled is False, "must be False so CPTS does not pull call data"
    assert acct.is_active is True, "still active for Meta->CTM forwarding"

    # A soft-deleted account is not active.
    acct.status = "deleted"
    assert acct.is_active is False


# ---------------------------------------------------------------------------
# validate_and_list_reactors
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, status_code, json_data, text="x"):
        self.status_code = status_code
        self._json = json_data
        self.text = text

    def json(self):
        return self._json


def test_validate_returns_false_on_auth_failure():
    creds = CtmCredentials(account_id="A", auth_token="tok")

    class _Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, *a, **k): return _Resp(401, {}, "unauthorized")

    with patch.object(ctm_service.httpx, "AsyncClient", lambda *a, **k: _Client()):
        valid, reactors = _run(validate_and_list_reactors(creds))
    assert valid is False
    assert reactors == []


def test_validate_returns_reactors_on_success():
    creds = CtmCredentials(account_id="A", auth_token="tok")

    class _Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, *a, **k):
            return _Resp(200, {"forms": [{"id": "FRT1"}, {"id": "FRT2"}]})

    with patch.object(ctm_service.httpx, "AsyncClient", lambda *a, **k: _Client()):
        valid, reactors = _run(validate_and_list_reactors(creds))
    assert valid is True
    assert {r["id"] for r in reactors} == {"FRT1", "FRT2"}


# ---------------------------------------------------------------------------
# Sync worker — account-scoped deactivation (cross-account churn regression)
# ---------------------------------------------------------------------------


def test_sync_does_not_deactivate_other_accounts_reactors(db):
    from app.workers import ctm_form_reactors_sync_tasks as worker

    acct_a = _account(db, ctm_account_id="A", selected=["FR_A1"], access="x", secret="y")
    acct_b = _account(db, ctm_account_id="B", selected=["FR_B1"], access="x", secret="y")
    # Pre-existing active reactors, one per account.
    db.add(CtmFormReactor(
        organization_id=ORG, organization_ctm_account_id=acct_a.id,
        ctm_reactor_id="FR_A1", name="A1", is_active=True,
    ))
    db.add(CtmFormReactor(
        organization_id=ORG, organization_ctm_account_id=acct_b.id,
        ctm_reactor_id="FR_B1", name="B1", is_active=True,
    ))
    db.commit()

    # Sync account A: CTM still returns FR_A1. Account B's FR_B1 must stay active.
    fake_creds = CtmCredentials(account_id="A", auth_token="tok")

    async def _list_a(_creds=None):
        return [{"id": "FR_A1", "name": "A1"}]

    with patch.object(worker, "resolve_ctm_credentials", return_value=fake_creds), \
         patch.object(worker, "list_ctm_form_reactors", _list_a):
        worker._sync_account(db, acct_a)

    b_row = (
        db.query(CtmFormReactor)
        .filter(CtmFormReactor.organization_ctm_account_id == acct_b.id)
        .first()
    )
    assert b_row.is_active is True, "account B's reactor was wrongly deactivated by account A's sync"


def test_sync_respects_selected_subset_for_connected_account(db):
    from app.workers import ctm_form_reactors_sync_tasks as worker

    acct = _account(db, ctm_account_id="A", selected=["FR_KEEP"], access="x", secret="y")
    db.commit()

    fake_creds = CtmCredentials(account_id="A", auth_token="tok")

    async def _list_two(_creds=None):
        # CTM returns two reactors; only FR_KEEP is selected.
        return [{"id": "FR_KEEP", "name": "keep"}, {"id": "FR_SKIP", "name": "skip"}]

    with patch.object(worker, "resolve_ctm_credentials", return_value=fake_creds), \
         patch.object(worker, "list_ctm_form_reactors", _list_two):
        worker._sync_account(db, acct)

    rows = (
        db.query(CtmFormReactor)
        .filter(CtmFormReactor.organization_ctm_account_id == acct.id)
        .all()
    )
    ids = {r.ctm_reactor_id for r in rows}
    assert ids == {"FR_KEEP"}, f"non-selected reactor was synced: {ids}"


# ---------------------------------------------------------------------------
# Route query shape — single-column id unpacking (regression for the prod 500)
# ---------------------------------------------------------------------------


def test_single_column_reactor_id_query_unpacks_to_values(db):
    """db.query(CtmFormReactor.id) yields 1-tuples of the id VALUE, not ORM
    objects. list_meta_forms / delete_ctm_account unpack `(rid,)` and use rid
    directly; using rid.id would AttributeError -> unhandled 500 (the prod
    'CORS' error was actually this 500)."""
    acct = _account(db, ctm_account_id="ROUTEQ", access="x", secret="y")
    db.add(CtmFormReactor(
        organization_id=ORG, organization_ctm_account_id=acct.id,
        ctm_reactor_id="FR_Q1", name="q1", is_active=True,
    ))
    db.commit()

    rows = (
        db.query(CtmFormReactor.id)
        .filter(CtmFormReactor.organization_ctm_account_id == acct.id)
        .all()
    )
    # This is exactly the comprehension the routes use.
    ids = [rid for (rid,) in rows]
    assert len(ids) == 1
    # Each element is the scalar id (a uuid string), NOT an ORM row.
    assert isinstance(ids[0], str)
    assert not hasattr(ids[0], "id")
