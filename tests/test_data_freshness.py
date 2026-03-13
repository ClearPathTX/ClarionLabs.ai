"""
Tests for ContextBuilderMixin._get_google_data_freshness()

Verifies:
  - Correct freshness_status thresholds (fresh / stale / very_stale / unknown)
  - freshness_warning is None when fresh, populated when stale
  - campaign_ids filter scopes query to matching campaigns only
  - customer_ids filter scopes CampaignPerformance + KeywordPerformance
    when no campaign_ids are provided (Fix #2)
  - CampaignPerformance is evaluated via max(date), NOT max(updated_at),
    because updated_at has no onupdate trigger (Fix #1)
  - Returns 'unknown' shape when tables are empty
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-freshness-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, BigInteger, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# ---------------------------------------------------------------------------
# PostgreSQL type shims for SQLite
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base
from app.models.sqlalchemy_models import (
    Organization,
    AdGroupPerformance,
    CampaignPerformance,
    KeywordPerformance,
)
from app.llm.context_builder import ContextBuilderMixin

# ---------------------------------------------------------------------------
# Tables needed (FK deps first)
# ---------------------------------------------------------------------------
_TEST_TABLES = [
    Organization.__table__,
    AdGroupPerformance.__table__,
    CampaignPerformance.__table__,
    KeywordPerformance.__table__,
]

ORG_ID = "00000000-0000-4000-a000-000000000001"


# ---------------------------------------------------------------------------
# Concrete class that wires ContextBuilderMixin to a real DB session
# ---------------------------------------------------------------------------
class _FreshnessTester(ContextBuilderMixin):
    def __init__(self, db):
        self.db = db


# ---------------------------------------------------------------------------
# Session-scoped engine + per-test session fixture
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _fk_on(dbapi_conn, _):
        # Disable FK enforcement so we can insert without a real org row
        dbapi_conn.execute("PRAGMA foreign_keys=OFF")

    Base.metadata.create_all(bind=eng, tables=_TEST_TABLES)
    yield eng
    Base.metadata.drop_all(bind=eng, tables=_TEST_TABLES)


@pytest.fixture
def db(engine):
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.rollback()
    # Clear all rows between tests
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.commit()
    session.close()


@pytest.fixture
def tester(db):
    return _FreshnessTester(db)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _dt(hours_ago: float) -> datetime:
    """Return a naive UTC datetime N hours in the past."""
    return datetime.utcnow() - timedelta(hours=hours_ago)


def _agp(db, campaign_id: int, hours_ago: float):
    row = AdGroupPerformance(
        organization_id=ORG_ID,
        campaign_id=campaign_id,
        date=_dt(hours_ago),
    )
    db.add(row)
    db.commit()
    return row


def _cp(db, campaign_id: int, customer_id, hours_ago: float, updated_hours_ago: float = None):
    """Insert a CampaignPerformance row.

    updated_hours_ago lets us set updated_at independently from date so we
    can verify Fix #1 (freshness reads from date, not updated_at).
    """
    row = CampaignPerformance(
        organization_id=ORG_ID,
        campaign_id=campaign_id,
        customer_id=customer_id,
        date=_dt(hours_ago),
        updated_at=_dt(updated_hours_ago if updated_hours_ago is not None else hours_ago),
    )
    db.add(row)
    db.commit()
    return row


def _kp(db, campaign_id: int, customer_id, updated_hours_ago: float):
    row = KeywordPerformance(
        organization_id=ORG_ID,
        campaign_id=campaign_id,
        customer_id=str(customer_id),
        date=_dt(updated_hours_ago),
        updated_at=_dt(updated_hours_ago),
    )
    db.add(row)
    db.commit()
    return row


# ===========================================================================
# Tests
# ===========================================================================

class TestFreshnessThresholds:
    """Verify the three status buckets and warning text."""

    def test_fresh_under_24h(self, tester, db):
        _agp(db, campaign_id=1, hours_ago=2)
        result = tester._get_google_data_freshness()

        assert result["freshness_status"] == "fresh"
        assert result["freshness_warning"] is None
        assert result["data_age_hours"] < 24
        assert result["latest_data_date"] is not None
        assert result["last_synced_at"] is not None

    def test_stale_between_24_and_72h(self, tester, db):
        _agp(db, campaign_id=1, hours_ago=48)
        result = tester._get_google_data_freshness()

        assert result["freshness_status"] == "stale"
        assert result["freshness_warning"] is not None
        assert "days old" in result["freshness_warning"]
        assert 24 <= result["data_age_hours"] < 72

    def test_very_stale_over_72h(self, tester, db):
        _agp(db, campaign_id=1, hours_ago=100)
        result = tester._get_google_data_freshness()

        assert result["freshness_status"] == "very_stale"
        assert result["freshness_warning"] is not None
        assert result["data_age_hours"] >= 72

    def test_unknown_when_tables_empty(self, tester):
        result = tester._get_google_data_freshness()

        assert result["freshness_status"] == "unknown"
        assert result["freshness_warning"] is not None
        assert result["latest_data_date"] is None
        assert result["last_synced_at"] is None
        assert result["data_age_hours"] is None


class TestCampaignIdsFilter:
    """Verify campaign_ids scopes the query correctly."""

    def test_filtered_campaign_is_fresh(self, tester, db):
        _agp(db, campaign_id=10, hours_ago=1)   # fresh
        _agp(db, campaign_id=20, hours_ago=96)  # very stale

        # Filtering to only campaign 10 → should be fresh
        result = tester._get_google_data_freshness(campaign_ids=[10])
        assert result["freshness_status"] == "fresh"

    def test_filtered_campaign_is_stale(self, tester, db):
        _agp(db, campaign_id=10, hours_ago=1)   # fresh
        _agp(db, campaign_id=20, hours_ago=96)  # very stale

        # Filtering to only campaign 20 → should be very_stale
        result = tester._get_google_data_freshness(campaign_ids=[20])
        assert result["freshness_status"] == "very_stale"

    def test_unfiltered_takes_most_recent_across_campaigns(self, tester, db):
        _agp(db, campaign_id=10, hours_ago=1)   # fresh
        _agp(db, campaign_id=20, hours_ago=96)  # very stale

        # No filter → takes max across all → should reflect fresh data
        result = tester._get_google_data_freshness()
        assert result["freshness_status"] == "fresh"


class TestCustomerIdsFilter:
    """
    Fix #2: customer_ids should scope CampaignPerformance and KeywordPerformance
    when campaign_ids is None.
    """

    def test_customer_filter_isolates_fresh_customer(self, tester, db):
        _cp(db, campaign_id=100, customer_id=999, hours_ago=2)    # customer 999 — fresh
        _cp(db, campaign_id=200, customer_id=888, hours_ago=100)  # customer 888 — very stale

        # Scoping to customer 999 only — should be fresh
        result = tester._get_google_data_freshness(customer_ids=[999])
        assert result["freshness_status"] == "fresh"

    def test_customer_filter_isolates_stale_customer(self, tester, db):
        _cp(db, campaign_id=100, customer_id=999, hours_ago=2)    # customer 999 — fresh
        _cp(db, campaign_id=200, customer_id=888, hours_ago=100)  # customer 888 — very stale

        # Scoping to customer 888 only — should be very_stale
        result = tester._get_google_data_freshness(customer_ids=[888])
        assert result["freshness_status"] == "very_stale"

    def test_campaign_ids_takes_precedence_over_customer_ids(self, tester, db):
        # campaign 100 belongs to customer 999 (fresh)
        # campaign 200 belongs to customer 888 (stale)
        _cp(db, campaign_id=100, customer_id=999, hours_ago=2)
        _cp(db, campaign_id=200, customer_id=888, hours_ago=100)

        # Pass both — campaign_ids should win
        result = tester._get_google_data_freshness(
            campaign_ids=[200],   # stale campaign
            customer_ids=[999],   # fresh customer — should be ignored
        )
        assert result["freshness_status"] == "very_stale"


class TestFix1CampaignPerformanceUsesDate:
    """
    Fix #1: CampaignPerformance.updated_at has no onupdate trigger, so it only
    reflects insert time — not sync time.  We must query max(date), not max(updated_at).

    Proof: insert a row where date is 4 days old but updated_at is 1 hour ago.
    If we were using updated_at we'd get "fresh".  Using date we must get "very_stale".
    """

    def test_uses_date_not_updated_at(self, tester, db):
        # date is 4 days old, updated_at is recent (simulating a row that was
        # touched by a backfill but the underlying data is old)
        _cp(
            db,
            campaign_id=300,
            customer_id=777,
            hours_ago=96,          # date = 4 days ago → very_stale
            updated_hours_ago=1,   # updated_at = 1 hour ago → would be "fresh" if used
        )

        result = tester._get_google_data_freshness(campaign_ids=[300])

        # Must be very_stale (driven by date) not fresh (driven by updated_at)
        assert result["freshness_status"] == "very_stale", (
            "CampaignPerformance freshness must reflect max(date), not max(updated_at). "
            "updated_at has no onupdate trigger and only captures insert time."
        )
        assert result["data_age_hours"] >= 72


class TestReturnShape:
    """Verify the returned dict always has the expected keys regardless of scenario."""

    EXPECTED_KEYS = {
        "latest_data_date",
        "last_synced_at",
        "data_age_hours",
        "freshness_status",
        "freshness_warning",
    }

    def test_shape_when_data_present(self, tester, db):
        _agp(db, campaign_id=1, hours_ago=5)
        result = tester._get_google_data_freshness()
        assert set(result.keys()) == self.EXPECTED_KEYS

    def test_shape_when_empty(self, tester):
        result = tester._get_google_data_freshness()
        assert set(result.keys()) == self.EXPECTED_KEYS

    def test_takes_most_recent_across_all_three_tables(self, tester, db):
        # AdGroupPerformance: 50h old (was GoogleAdsData)
        _agp(db, campaign_id=1, hours_ago=50)
        # CampaignPerformance: 1h old (most recent)
        _cp(db, campaign_id=1, customer_id=1, hours_ago=1)
        # KeywordPerformance: 30h old
        _kp(db, campaign_id=1, customer_id=1, updated_hours_ago=30)

        result = tester._get_google_data_freshness()

        # The most recent across all tables is 1h → fresh
        assert result["freshness_status"] == "fresh"
        assert result["data_age_hours"] < 24
