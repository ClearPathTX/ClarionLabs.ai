"""
Tests for ClickUp task 86e03jx4q:
  "🟡 MEDIUM: 26,602 zero-duration calls inflate call volume counts"

Validates that:
  1. CallLevelData.direction is properly mapped on the ORM model
  2. fetch_call_data() total_calls counts only inbound + >30s calls
  3. raw_total_calls captures all event types (outbound, forms, SMS, etc.)
  4. state_metrics, city_metrics, and outcome counts are all scoped to qualified
  5. Campaign filter scopes both qualified and raw counts correctly
  6. The >30s boundary is exclusive (exactly 30s is NOT qualified)
  7. Date range exclusion works correctly
  8. FunnelFetcherMixin call stage uses the qualified filter
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-qualified-calls-min-32-chars-here")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# ---------------------------------------------------------------------------
# SQLite type compatibility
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


# ---------------------------------------------------------------------------
# App imports (after env vars are set)
# ---------------------------------------------------------------------------

from app.db.session import Base
from app.models.sqlalchemy_models import (
    CallLevelData,
    Organization,
    CampaignPerformance,
    CRMEnhancement,
)
from app.llm.fetchers.call_fetcher import CallFetcherMixin
from app.llm.fetchers.funnel_fetcher import FunnelFetcherMixin


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ORG_ID = "00000000-0000-4000-a000-000000000001"
CAMPAIGN_A = 1001
CAMPAIGN_B = 1002
IN_RANGE_DT = datetime(2026, 2, 15, 12, 0, 0)
START = date(2026, 2, 1)
END = date(2026, 2, 28)
OUT_OF_RANGE_DT = datetime(2026, 3, 10, 12, 0, 0)


# ---------------------------------------------------------------------------
# Test DB fixture
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _disable_fk(conn, rec):
        conn.execute("PRAGMA foreign_keys=OFF")

    # Only the tables our tests need
    for table in [
        Organization.__table__,
        CallLevelData.__table__,
        CampaignPerformance.__table__,
        CRMEnhancement.__table__,
    ]:
        table.create(bind=engine, checkfirst=True)

    Session = sessionmaker(bind=engine)
    session = Session()

    session.add(Organization(id=ORG_ID, name="Test Org", slug="test-org"))
    session.flush()

    def _call(call_id, direction, duration, campaign_id=CAMPAIGN_A,
              state="CA", city="Los Angeles", outcome="answered", dt=IN_RANGE_DT):
        return CallLevelData(
            call_id=call_id,
            organization_id=ORG_ID,
            campaign_id=campaign_id,
            call_datetime=dt,
            direction=direction,
            call_duration_seconds=duration,
            call_outcome=outcome,
            state=state,
            city=city,
        )

    session.bulk_save_objects([
        # ── QUALIFIED: inbound + >30s ──────────────────────────────────────
        _call(1,  "inbound",  45),                                    # CA, campaign A
        _call(2,  "inbound", 120),                                    # CA, campaign A
        _call(3,  "inbound",  60, state="TX", city="Dallas"),         # TX, campaign A
        _call(4,  "inbound",  90, campaign_id=CAMPAIGN_B),            # CA, campaign B

        # ── DISQUALIFIED: inbound but too short ────────────────────────────
        _call(5,  "inbound",   0),   # zero duration
        _call(6,  "inbound",  15),   # under 30s
        _call(7,  "inbound",  30),   # exactly 30 — threshold is >30, not >=

        # ── DISQUALIFIED: outbound (any duration) ──────────────────────────
        _call(8,  "outbound", 120),  # long but outbound
        _call(9,  "outbound",   0),

        # ── DISQUALIFIED: non-call event types ─────────────────────────────
        _call(10, "form",         0),
        _call(11, "msg_outbound", 0),
        _call(12, "msg_inbound",  0),

        # ── OUT-OF-DATE-RANGE: should never appear ─────────────────────────
        _call(13, "inbound",  60, dt=OUT_OF_RANGE_DT),
    ])
    session.commit()

    yield session
    session.close()


# ---------------------------------------------------------------------------
# Test harness classes
# ---------------------------------------------------------------------------

class _CallFetcher(CallFetcherMixin):
    def __init__(self, db):
        self.db = db


class _FunnelFetcher(FunnelFetcherMixin):
    def __init__(self, db):
        self.db = db


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


# ===========================================================================
# 1. Model — direction column is mapped
# ===========================================================================

class TestDirectionColumnMapped:

    def test_direction_attribute_on_model(self):
        assert hasattr(CallLevelData, "direction"), \
            "CallLevelData.direction is not defined on the model"

    def test_direction_in_table_columns(self):
        col = CallLevelData.__table__.columns.get("direction")
        assert col is not None, \
            "direction not found in CallLevelData.__table__.columns"


# ===========================================================================
# 2. fetch_call_data — qualified filtering
# ===========================================================================

class TestFetchCallDataQualifiedFilter:

    @pytest.fixture(autouse=True)
    def _setup(self, db_session):
        self.fetcher = _CallFetcher(db_session)
        self.result = _run(
            self.fetcher.fetch_call_data(
                campaign_ids=None, start_date=START, end_date=END
            )
        )

    # --- core counts ---

    def test_total_calls_is_qualified_only(self):
        """Records 1–4 are the only inbound + >30s calls in range."""
        assert self.result["total_calls"] == 4, \
            f"Expected 4 qualified calls, got {self.result['total_calls']}"

    def test_raw_total_calls_includes_all_in_range(self):
        """All 12 in-range records (1–12) should appear in raw_total."""
        assert self.result["raw_total_calls"] == 12, \
            f"Expected 12 raw events, got {self.result['raw_total_calls']}"

    def test_raw_greater_than_qualified(self):
        assert self.result["raw_total_calls"] > self.result["total_calls"]

    def test_qualified_threshold_key_present(self):
        assert self.result["qualified_call_threshold_seconds"] == 30

    # --- boundary condition ---

    def test_exactly_30_seconds_not_qualified(self):
        """Threshold is strictly >30 — a 30s call (record 7) must be excluded."""
        # If record 7 were included, total would be 5
        assert self.result["total_calls"] == 4

    # --- out-of-range exclusion ---

    def test_out_of_range_call_excluded_from_raw(self):
        """Record 13 (March) must not appear even in raw count."""
        assert self.result["raw_total_calls"] == 12

    # --- state_metrics scoped to qualified ---

    def test_state_metrics_qualified_only(self):
        states = {s["state"]: s["call_count"] for s in self.result.get("state_metrics", [])}
        # CA: records 1, 2, 4 = 3  (record 8 outbound excluded)
        assert states.get("CA", 0) == 3, \
            f"CA should have 3 qualified calls, got {states.get('CA', 0)}"
        # TX: record 3 only
        assert states.get("TX", 0) == 1, \
            f"TX should have 1 qualified call, got {states.get('TX', 0)}"

    def test_state_metrics_sum_matches_total_calls(self):
        states = {s["state"]: s["call_count"] for s in self.result.get("state_metrics", [])}
        total_from_states = sum(states.values())
        assert total_from_states == self.result["total_calls"], \
            f"State metrics sum {total_from_states} != total_calls {self.result['total_calls']}"

    # --- city_metrics scoped to qualified ---

    def test_city_metrics_qualified_only(self):
        cities = {c["city"]: c["call_count"] for c in self.result.get("city_metrics", [])}
        # Los Angeles: records 1, 2, 4 = 3  (record 8 outbound excluded)
        assert cities.get("Los Angeles", 0) == 3, \
            f"Los Angeles should have 3 qualified calls, got {cities.get('Los Angeles', 0)}"
        # Dallas: record 3 only
        assert cities.get("Dallas", 0) == 1

    # --- outcome_query scoped to qualified ---

    def test_outcomes_sum_matches_qualified_count(self):
        outcomes = self.result.get("call_outcomes", {})
        total_from_outcomes = sum(outcomes.values())
        assert total_from_outcomes == self.result["total_calls"], \
            f"Outcome sum {total_from_outcomes} != qualified count {self.result['total_calls']}"


# ===========================================================================
# 3. Campaign filter — scopes both qualified and raw
# ===========================================================================

class TestFetchCallDataCampaignFilter:

    @pytest.fixture(autouse=True)
    def _setup(self, db_session):
        self.fetcher = _CallFetcher(db_session)

    def test_campaign_a_qualified_count(self):
        """CAMPAIGN_A has records 1, 2, 3 qualified (record 4 is campaign B)."""
        result = _run(
            self.fetcher.fetch_call_data(
                campaign_ids=[CAMPAIGN_A], start_date=START, end_date=END
            )
        )
        assert result["total_calls"] == 3, \
            f"Campaign A: expected 3 qualified calls, got {result['total_calls']}"

    def test_campaign_b_qualified_count(self):
        """CAMPAIGN_B has only record 4 as qualified."""
        result = _run(
            self.fetcher.fetch_call_data(
                campaign_ids=[CAMPAIGN_B], start_date=START, end_date=END
            )
        )
        assert result["total_calls"] == 1, \
            f"Campaign B: expected 1 qualified call, got {result['total_calls']}"

    def test_campaign_raw_is_scoped(self):
        """Raw total for campaign B should only include its own records."""
        result = _run(
            self.fetcher.fetch_call_data(
                campaign_ids=[CAMPAIGN_B], start_date=START, end_date=END
            )
        )
        # Campaign B has record 4 (qualified) only
        assert result["raw_total_calls"] == 1


# ===========================================================================
# 4. Date range boundary
# ===========================================================================

class TestDateRangeBoundary:

    @pytest.fixture(autouse=True)
    def _setup(self, db_session):
        self.fetcher = _CallFetcher(db_session)

    def test_future_date_range_returns_zero(self):
        # Record 13 is in March — use April which has no seeded records
        result = _run(
            self.fetcher.fetch_call_data(
                campaign_ids=None,
                start_date=date(2026, 4, 1),
                end_date=date(2026, 4, 30),
            )
        )
        assert result["total_calls"] == 0
        assert result["raw_total_calls"] == 0


# ===========================================================================
# 5. FunnelFetcherMixin — call stage uses qualified count
# ===========================================================================

class TestFunnelQualifiedCalls:

    def test_funnel_call_stage_counts_qualified_only(self, db_session):
        """
        fetch_full_funnel() call stage should return 4 (qualified inbound >30s)
        not 12 (all events) or 7 (all inbound).
        CampaignPerformance and CRMEnhancement tables are empty — funnel
        returns zeros for spend/leads, but the call count must still be correct.
        """
        fetcher = _FunnelFetcher(db_session)
        result = _run(
            fetcher.fetch_full_funnel(
                campaign_ids=None,
                start_date=START,
                end_date=END,
            )
        )
        assert result.get("calls") == 4, \
            f"Funnel call stage: expected 4 qualified calls, got {result.get('calls')}"

    def test_funnel_call_stage_not_inflated_by_outbound(self, db_session):
        """Outbound calls (104k in prod) must not appear in funnel call count."""
        fetcher = _FunnelFetcher(db_session)
        result = _run(
            fetcher.fetch_full_funnel(
                campaign_ids=None,
                start_date=START,
                end_date=END,
            )
        )
        # All 12 unqualified records must be excluded; only 4 remain
        assert result.get("calls") < 12, \
            "Funnel is counting unqualified events — outbound/forms/SMS not filtered"
