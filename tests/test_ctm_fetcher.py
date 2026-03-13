"""
Tests for CTMFetcherMixin — tracking source, tracking number, CTM account,
first-call analysis, and source attribution methods.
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
from app.llm.fetchers.ctm_fetcher import CTMFetcherMixin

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

ORG_ID = "org-ctm-test-001"
OTHER_ORG = "org-ctm-test-002"


class _CTMFetcher(CTMFetcherMixin):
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
    """Helper to insert a call record with defaults."""
    defaults = {
        "call_id": None,  # auto-increment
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
    """Run an async coroutine synchronously."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ============================================================================
# Tracking Source Performance
# ============================================================================

class TestTrackingSourcePerformance:

    def test_groups_by_tracking_source(self, db):
        _make_call(db, call_id=1, tracking_source="Google Ads", call_duration_seconds=60)
        _make_call(db, call_id=2, tracking_source="Google Ads", call_duration_seconds=120)
        _make_call(db, call_id=3, tracking_source="Direct", call_duration_seconds=90)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_tracking_source_performance(date(2026, 2, 28), date(2026, 3, 2)))

        assert len(result) == 2
        google = next(r for r in result if r['tracking_source'] == 'Google Ads')
        assert google['call_count'] == 2
        assert google['avg_duration_seconds'] == 90.0

    def test_filters_by_org_id(self, db):
        _make_call(db, call_id=10, tracking_source="Google Ads", organization_id=ORG_ID)
        _make_call(db, call_id=11, tracking_source="Google Ads", organization_id=OTHER_ORG)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_tracking_source_performance(date(2026, 2, 28), date(2026, 3, 2)))
        assert len(result) == 1
        assert result[0]['call_count'] == 1

    def test_excludes_null_tracking_source(self, db):
        _make_call(db, call_id=20, tracking_source=None)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_tracking_source_performance(date(2026, 2, 28), date(2026, 3, 2)))
        assert result == []

    def test_empty_results(self, db):
        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_tracking_source_performance(date(2026, 2, 28), date(2026, 3, 2)))
        assert result == []


# ============================================================================
# Tracking Number Performance
# ============================================================================

class TestTrackingNumberPerformance:

    def test_groups_by_tracking_number(self, db):
        _make_call(db, call_id=30, tracking_number="+18005551234", call_duration_seconds=60)
        _make_call(db, call_id=31, tracking_number="+18005551234", call_duration_seconds=90)
        _make_call(db, call_id=32, tracking_number="+18005559999", call_duration_seconds=120)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_tracking_number_performance(date(2026, 2, 28), date(2026, 3, 2)))

        assert len(result) == 2
        top = result[0]
        assert top['tracking_number'] == '+18005551234'
        assert top['call_count'] == 2

    def test_filters_by_org_id(self, db):
        _make_call(db, call_id=40, tracking_number="+18005551234", organization_id=ORG_ID)
        _make_call(db, call_id=41, tracking_number="+18005551234", organization_id=OTHER_ORG)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_tracking_number_performance(date(2026, 2, 28), date(2026, 3, 2)))
        assert len(result) == 1
        assert result[0]['call_count'] == 1


# ============================================================================
# CTM Account Summary
# ============================================================================

class TestCTMAccountSummary:

    def test_groups_by_ctm_account_id(self, db):
        _make_call(db, call_id=50, ctm_account_id="CTM-001", direction="inbound")
        _make_call(db, call_id=51, ctm_account_id="CTM-001", direction="inbound")
        _make_call(db, call_id=52, ctm_account_id="CTM-002", direction="inbound")
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_ctm_account_summary(date(2026, 2, 28), date(2026, 3, 2)))

        assert result['total_accounts'] == 2
        assert len(result['accounts']) == 2
        top = result['accounts'][0]
        assert top['ctm_account_id'] == 'CTM-001'
        assert top['call_count'] == 2

    def test_empty_when_no_ctm_account_id(self, db):
        _make_call(db, call_id=60, ctm_account_id=None)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_ctm_account_summary(date(2026, 2, 28), date(2026, 3, 2)))
        assert result['total_accounts'] == 0

    def test_filters_by_org_id(self, db):
        _make_call(db, call_id=70, ctm_account_id="CTM-001", organization_id=ORG_ID)
        _make_call(db, call_id=71, ctm_account_id="CTM-001", organization_id=OTHER_ORG)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_ctm_account_summary(date(2026, 2, 28), date(2026, 3, 2)))
        assert result['total_accounts'] == 1
        assert result['accounts'][0]['call_count'] == 1


# ============================================================================
# First Call Analysis
# ============================================================================

class TestFirstCallAnalysis:

    def test_splits_first_vs_repeat(self, db):
        _make_call(db, call_id=80, is_first_call=True, call_duration_seconds=120)
        _make_call(db, call_id=81, is_first_call=True, call_duration_seconds=60)
        _make_call(db, call_id=82, is_first_call=False, call_duration_seconds=90)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_first_call_analysis(date(2026, 2, 28), date(2026, 3, 2)))

        assert result['first_call_count'] == 2
        assert result['repeat_call_count'] == 1
        assert result['total_calls'] == 3
        assert result['first_call_rate'] == pytest.approx(66.67, abs=0.01)

    def test_empty_when_no_is_first_call_data(self, db):
        _make_call(db, call_id=90, is_first_call=None)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_first_call_analysis(date(2026, 2, 28), date(2026, 3, 2)))
        assert result['total_calls'] == 0
        assert result['first_call_rate'] == 0


# ============================================================================
# Source Attribution
# ============================================================================

class TestSourceAttribution:

    def test_groups_by_ga_source_medium_campaign(self, db):
        _make_call(db, call_id=100, ga_source="google", ga_medium="cpc", ga_campaign="brand", call_duration_seconds=60)
        _make_call(db, call_id=101, ga_source="google", ga_medium="cpc", ga_campaign="brand", call_duration_seconds=90)
        _make_call(db, call_id=102, ga_source="facebook", ga_medium="social", ga_campaign="awareness", call_duration_seconds=120)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_source_attribution(date(2026, 2, 28), date(2026, 3, 2)))

        assert len(result) == 2
        top = result[0]
        assert top['ga_source'] == 'google'
        assert top['call_count'] == 2

    def test_excludes_null_ga_source(self, db):
        _make_call(db, call_id=110, ga_source=None)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_source_attribution(date(2026, 2, 28), date(2026, 3, 2)))
        assert result == []

    def test_filters_by_org_id(self, db):
        _make_call(db, call_id=120, ga_source="google", ga_medium="cpc", organization_id=ORG_ID)
        _make_call(db, call_id=121, ga_source="google", ga_medium="cpc", organization_id=OTHER_ORG)
        db.commit()

        fetcher = _CTMFetcher(db, ORG_ID)
        result = _run(fetcher.fetch_source_attribution(date(2026, 2, 28), date(2026, 3, 2)))
        assert len(result) == 1
        assert result[0]['call_count'] == 1
