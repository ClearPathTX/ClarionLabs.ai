"""
Tests for call_fetcher state sort + source filter (ClickUp 86e0tmned / bugs 2b, 2c).

Uses SQLite in-memory to verify:
  - state_metrics is sorted by call_count DESC by default (bug 2c)
  - state_sort_by="avg_duration" falls back to legacy behaviour
  - source_filter="google_ads" filters to gclid/utm_source/tracking_source
  - source_filter="meta" filters to facebook/meta/instagram variants
  - source_filter=None keeps all calls (default)
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
from datetime import date, datetime

import pytest
from sqlalchemy import BigInteger, create_engine, event
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.llm.fetchers.call_fetcher import CallFetcherMixin
from app.models.sqlalchemy_models import Base, CallLevelData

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

ORG_ID = "org-state-test-001"


class _Fetcher(CallFetcherMixin):
    def __init__(self, db, organization_id=None):
        self.db = db
        self.organization_id = organization_id


@pytest.fixture(scope="module", autouse=True)
def _create_tables():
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
# Bug 2c — state_metrics sort default
# ============================================================================


class TestStateSortByCallCountDefault:
    def test_default_sort_is_call_count_desc(self, db):
        # NY: 3 calls of 60s → avg 60s, count 3
        for cid in range(1, 4):
            _make_call(db, call_id=cid, state="NY", call_duration_seconds=60)
        # CA: 1 call of 600s → avg 600s, count 1. Under OLD behaviour (avg
        # duration sort), CA would be first. Under new behaviour (count),
        # NY leads.
        _make_call(db, call_id=10, state="CA", call_duration_seconds=600)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))
        state_metrics = result.get("state_metrics", [])
        assert state_metrics, "state_metrics should not be empty"
        assert state_metrics[0]["state"] == "NY"
        assert state_metrics[0]["call_count"] == 3
        counts = [s["call_count"] for s in state_metrics]
        assert counts == sorted(counts, reverse=True)

    def test_explicit_avg_duration_sort(self, db):
        for cid in range(1, 4):
            _make_call(db, call_id=cid, state="NY", call_duration_seconds=60)
        _make_call(db, call_id=10, state="CA", call_duration_seconds=600)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                state_sort_by="avg_duration",
            )
        )
        state_metrics = result.get("state_metrics", [])
        assert state_metrics[0]["state"] == "CA", (
            "avg_duration sort should put CA (600s avg) above NY (60s avg)"
        )

    def test_unknown_sort_falls_back_to_call_count(self, db):
        for cid in range(1, 4):
            _make_call(db, call_id=cid, state="NY", call_duration_seconds=60)
        _make_call(db, call_id=10, state="CA", call_duration_seconds=600)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                state_sort_by="nonsense",
            )
        )
        state_metrics = result.get("state_metrics", [])
        assert state_metrics[0]["state"] == "NY"


# ============================================================================
# Bug 2b — source_filter kwarg
# ============================================================================


class TestSourceFilter:
    def test_none_keeps_all_calls(self, db):
        _make_call(db, call_id=1, state="NY", gclid="abc", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", utm_source="facebook", call_duration_seconds=60)
        _make_call(db, call_id=3, state="NY", tracking_source="Direct", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(fetcher.fetch_call_data(None, date(2026, 2, 28), date(2026, 3, 2)))
        assert result["total_calls"] == 3

    def test_google_ads_filter_matches_gclid(self, db):
        _make_call(db, call_id=1, state="NY", gclid="xyz-click", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", utm_source="facebook", call_duration_seconds=60)
        _make_call(db, call_id=3, state="NY", tracking_source="Direct", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                source_filter="google_ads",
            )
        )
        assert result["total_calls"] == 1

    def test_google_ads_filter_matches_utm_source(self, db):
        _make_call(db, call_id=1, state="NY", utm_source="google_cpc", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", utm_source="facebook", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                source_filter="google_ads",
            )
        )
        assert result["total_calls"] == 1

    def test_google_ads_filter_matches_tracking_source(self, db):
        _make_call(db, call_id=1, state="NY", tracking_source="Google Ads - Search", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", tracking_source="Direct", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                source_filter="google_ads",
            )
        )
        assert result["total_calls"] == 1

    def test_meta_filter_matches_facebook_meta_instagram(self, db):
        _make_call(db, call_id=1, state="NY", utm_source="facebook_cpc", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", utm_source="meta_ads", call_duration_seconds=60)
        _make_call(db, call_id=3, state="NY", utm_source="instagram", call_duration_seconds=60)
        _make_call(db, call_id=4, state="NY", utm_source="google_cpc", call_duration_seconds=60)
        _make_call(db, call_id=5, state="NY", tracking_source="Facebook Ads", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                source_filter="meta",
            )
        )
        assert result["total_calls"] == 4

    def test_unknown_filter_falls_back_to_none(self, db):
        _make_call(db, call_id=1, state="NY", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                source_filter="bogus",
            )
        )
        assert result["total_calls"] == 2

    def test_source_filter_applied_to_state_metrics(self, db):
        # 2 Google calls in NY, 1 Meta call in CA. With google_ads filter,
        # only NY should appear in state_metrics.
        _make_call(db, call_id=1, state="NY", gclid="g1", call_duration_seconds=60)
        _make_call(db, call_id=2, state="NY", gclid="g2", call_duration_seconds=60)
        _make_call(db, call_id=3, state="CA", utm_source="facebook", call_duration_seconds=60)
        db.commit()

        fetcher = _Fetcher(db, ORG_ID)
        result = _run(
            fetcher.fetch_call_data(
                None, date(2026, 2, 28), date(2026, 3, 2),
                source_filter="google_ads",
            )
        )
        states = {s["state"] for s in result.get("state_metrics", [])}
        assert states == {"NY"}
