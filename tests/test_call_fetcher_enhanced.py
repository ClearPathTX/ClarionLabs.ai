"""
Tests for CallFetcherMixin enhancements — new CTM columns in call records
and new dimension support in aggregated queries.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
import pytest
from datetime import date, datetime, timedelta

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.models.sqlalchemy_models import Base, CallLevelData
from app.llm.fetchers.call_fetcher import CallFetcherMixin

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=OFF")
    cursor.close()


TestSession = sessionmaker(bind=engine)

ORG_ID = "org-call-test-001"


class _CallFetcher(CallFetcherMixin):
    """Concrete class inheriting the mixin for testing."""

    def __init__(self, db, organization_id=None):
        self.db = db
        self.organization_id = organization_id


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    Base.metadata.create_all(bind=engine, tables=[CallLevelData.__table__])
    yield
    Base.metadata.drop_all(bind=engine, tables=[CallLevelData.__table__])


@pytest.fixture
def db():
    session = TestSession()
    yield session
    session.rollback()
    session.execute(CallLevelData.__table__.delete())
    session.commit()
    session.close()


def _make_call(db, **overrides):
    defaults = {
        "call_id": None,
        "organization_id": ORG_ID,
        "direction": "inbound",
        "call_duration_seconds": 120,
        "call_datetime": datetime(2026, 3, 1, 10, 0, 0),
        "call_outcome": "connected",
    }
    defaults.update(overrides)
    call = CallLevelData(**defaults)
    db.add(call)
    db.flush()
    return call


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ============================================================================
# New columns in call record output
# ============================================================================

class TestNewColumnsInCallRecords:

    def test_tracking_number_in_record(self, db):
        _make_call(db, call_id=1, tracking_number="+18005551234")
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        assert len(result.get('calls', [])) == 1
        assert result['calls'][0]['tracking_number'] == '+18005551234'

    def test_tracking_source_in_record(self, db):
        _make_call(db, call_id=2, tracking_source="Google Ads")
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        assert result['calls'][0]['tracking_source'] == 'Google Ads'

    def test_ctm_account_id_in_record(self, db):
        _make_call(db, call_id=3, ctm_account_id="CTM-123")
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        assert result['calls'][0]['ctm_account_id'] == 'CTM-123'

    def test_ring_talk_times_in_record(self, db):
        _make_call(db, call_id=4, ring_time=8, talk_time=95)
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        assert result['calls'][0]['ring_time'] == 8
        assert result['calls'][0]['talk_time'] == 95

    def test_is_first_call_in_record(self, db):
        _make_call(db, call_id=5, is_first_call=True)
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        assert result['calls'][0]['is_first_call'] is True

    def test_agent_name_in_record(self, db):
        _make_call(db, call_id=6, agent_name="Alice")
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        assert result['calls'][0]['agent_name'] == 'Alice'

    def test_null_ctm_fields_default_to_none(self, db):
        _make_call(db, call_id=7)  # No CTM fields set
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))

        call = result['calls'][0]
        assert call['tracking_number'] is None
        assert call['tracking_source'] is None
        assert call['ctm_account_id'] is None
        assert call['ring_time'] is None
        assert call['talk_time'] is None
        assert call['is_first_call'] is None
        assert call['agent_name'] is None


# ============================================================================
# New dimensions in aggregated queries
# ============================================================================

class TestNewDimensionsInAggregation:

    def test_tracking_source_dimension(self, db):
        _make_call(db, call_id=10, tracking_source="Google Ads", call_duration_seconds=60)
        _make_call(db, call_id=11, tracking_source="Google Ads", call_duration_seconds=120)
        _make_call(db, call_id=12, tracking_source="Direct", call_duration_seconds=90)
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(
            None, date(2026, 2, 28), date(2026, 3, 2),
            dimensions=['tracking_source'],
        ))

        assert 'aggregated_data' in result
        assert result['total_groups'] == 2
        google = next(r for r in result['aggregated_data'] if r['tracking_source'] == 'Google Ads')
        assert google['call_count'] == 2

    def test_tracking_number_dimension(self, db):
        _make_call(db, call_id=20, tracking_number="+18005551234", call_duration_seconds=60)
        _make_call(db, call_id=21, tracking_number="+18005559999", call_duration_seconds=90)
        db.commit()

        fetcher = _CallFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(
            None, date(2026, 2, 28), date(2026, 3, 2),
            dimensions=['tracking_number'],
        ))

        assert result['total_groups'] == 2
