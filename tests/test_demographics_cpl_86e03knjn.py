"""
Test Suite: Demographics CPL fix — task 86e03knjn

Bug:  _fetch_demographics() used N+1 queries (1 aggregate + 1 per age/gender
      segment) and never pulled lead counts from the actions JSONB column,
      making CPL-by-demographic always None / fabricated.

Fix:  Single query pulls all raw rows including actions JSONB, then
      aggregates spend/impressions/clicks/leads in Python using the shared
      _extract_leads_from_actions helper (preserves LEAD_ACTION_TYPES
      priority order → no double-counting).

Covers:
  1  Basic lead extraction → correct leads + CPL
  2  No lead actions → leads=0, cpl=None
  3  actions=None → leads=0, no crash
  4  Priority order → first matching action type wins, no double-counting
  5  Multi-row aggregation → same (age, gender) from multiple rows sums correctly
  6  Sort order → highest spend first
  7  account_id filter
  8  campaign_id filter
  9  Date-range filter
  10 CTR formula
  11 Empty result on no matching data
  12 Fallback to secondary action type when primary "lead" absent
"""
from datetime import datetime

import pytest
from sqlalchemy import create_engine, event, BigInteger, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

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

from app.db.session import Base
from app.models.sqlalchemy_models import (
    Organization,
    MetaAdsAd,
    MetaAdsInsightsDemographics,
)
from app.llm.meta_data_fetcher import MetaDataFetcher

# ---------------------------------------------------------------------------
# In-memory SQLite DB
# ---------------------------------------------------------------------------
SQLALCHEMY_DATABASE_URL = "sqlite://"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=OFF")
    cursor.close()

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

_TEST_TABLES = [
    Organization.__table__,
    MetaAdsAd.__table__,
    MetaAdsInsightsDemographics.__table__,
]

ORG_ID = "org-demo-0000-0000-000000000001"
ACCOUNT_A = "act_111"
ACCOUNT_B = "act_222"
CAMPAIGN_A = "camp_111"
CAMPAIGN_B = "camp_222"
AD_A = "ad_111"
AD_B = "ad_222"

START = datetime(2026, 2, 1)
END = datetime(2026, 3, 1)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session", autouse=True)
def create_tables():
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield
    Base.metadata.drop_all(bind=engine, tables=_TEST_TABLES)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    yield session
    session.rollback()
    for tbl in reversed(_TEST_TABLES):
        session.execute(tbl.delete())
    session.commit()
    session.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ad(ad_id, account_id=ACCOUNT_A, campaign_id=CAMPAIGN_A):
    return MetaAdsAd(
        ad_id=ad_id,
        organization_id=ORG_ID,
        account_id=account_id,
        campaign_id=campaign_id,
        name=f"Ad {ad_id}",
        status="ACTIVE",
    )


def _demo(
    ad_id,
    age, gender,
    spend, impressions, clicks,
    actions,
    account_id=ACCOUNT_A,
    campaign_id=CAMPAIGN_A,
    date_val=None,
):
    return MetaAdsInsightsDemographics(
        organization_id=ORG_ID,
        ad_id=ad_id,
        account_id=account_id,
        campaign_id=campaign_id,
        date=date_val or datetime(2026, 2, 15),
        age=age,
        gender=gender,
        spend=spend,
        impressions=impressions,
        clicks=clicks,
        actions=actions,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestFetchDemographicsLeadExtraction:
    """_fetch_demographics() correctly extracts leads from actions JSONB."""

    def test_leads_and_cpl_from_lead_action(self, db):
        """Basic case: lead action present → correct leads + CPL."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=300.0, impressions=10_000, clicks=200,
            actions=[{"action_type": "lead", "value": "6"}],
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 1
        r = rows[0]
        assert r["age"] == "25-34"
        assert r["gender"] == "female"
        assert r["leads"] == 6
        assert r["cpl"] == round(300.0 / 6, 2)

    def test_no_lead_action_yields_zero_leads_and_none_cpl(self, db):
        """Non-lead actions → leads=0, cpl=None."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="35-44", gender="male",
            spend=150.0, impressions=5_000, clicks=80,
            actions=[{"action_type": "link_click", "value": "80"}],
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 1
        assert rows[0]["leads"] == 0
        assert rows[0]["cpl"] is None

    def test_null_actions_zero_leads_no_crash(self, db):
        """actions=None → leads=0, no exception."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="45-54", gender="unknown",
            spend=75.0, impressions=2_000, clicks=30,
            actions=None,
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 1
        assert rows[0]["leads"] == 0
        assert rows[0]["cpl"] is None

    def test_priority_order_no_double_counting(self, db):
        """'lead' wins over secondary types — result is 3, not 3+5=8."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="18-24", gender="female",
            spend=90.0, impressions=3_000, clicks=60,
            actions=[
                {"action_type": "lead", "value": "3"},
                {"action_type": "onsite_conversion.lead_grouped", "value": "5"},
            ],
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert rows[0]["leads"] == 3  # not 8

    def test_fallback_to_secondary_action_type(self, db):
        """Falls back to 'onsite_conversion.lead_grouped' when 'lead' absent."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="35-44", gender="female",
            spend=200.0, impressions=8_000, clicks=150,
            actions=[{"action_type": "onsite_conversion.lead_grouped", "value": "7"}],
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert rows[0]["leads"] == 7
        assert rows[0]["cpl"] == round(200.0 / 7, 2)


class TestFetchDemographicsAggregation:
    """Multiple raw rows aggregate correctly into a single segment."""

    def test_same_segment_across_rows_is_summed(self, db):
        """Two rows for same (age, gender) → spend/impressions/clicks/leads summed."""
        db.add(_ad(AD_A))
        db.add(_ad(AD_B))
        db.add(_demo(
            AD_A, age="25-34", gender="male",
            spend=200.0, impressions=8_000, clicks=160,
            actions=[{"action_type": "lead", "value": "4"}],
            date_val=datetime(2026, 2, 10),
        ))
        db.add(_demo(
            AD_B, age="25-34", gender="male",
            spend=100.0, impressions=4_000, clicks=80,
            actions=[{"action_type": "lead", "value": "2"}],
            date_val=datetime(2026, 2, 20),
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 1
        r = rows[0]
        assert r["spend"] == 300.0
        assert r["impressions"] == 12_000
        assert r["clicks"] == 240
        assert r["leads"] == 6
        assert r["cpl"] == round(300.0 / 6, 2)

    def test_different_segments_produce_separate_rows(self, db):
        """Different (age, gender) combos each get their own output row."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=300.0, impressions=10_000, clicks=200,
            actions=[{"action_type": "lead", "value": "6"}],
        ))
        db.add(_demo(
            AD_A, age="35-44", gender="male",
            spend=150.0, impressions=5_000, clicks=80,
            actions=[{"action_type": "lead", "value": "3"}],
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 2
        ages = {r["age"] for r in rows}
        assert ages == {"25-34", "35-44"}

    def test_sorted_by_spend_descending(self, db):
        """Output is ordered highest spend first."""
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="35-44", gender="male",
            spend=50.0, impressions=1_000, clicks=20,
            actions=[{"action_type": "lead", "value": "1"}],
        ))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=200.0, impressions=5_000, clicks=100,
            actions=[{"action_type": "lead", "value": "5"}],
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert rows[0]["spend"] == 200.0
        assert rows[1]["spend"] == 50.0


class TestFetchDemographicsFilters:
    """account_id, campaign_id, and date filters are applied correctly."""

    def test_account_id_filter_excludes_other_accounts(self, db):
        db.add(_ad(AD_A, account_id=ACCOUNT_A, campaign_id=CAMPAIGN_A))
        db.add(_ad(AD_B, account_id=ACCOUNT_B, campaign_id=CAMPAIGN_B))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=300.0, impressions=10_000, clicks=200,
            actions=[{"action_type": "lead", "value": "6"}],
            account_id=ACCOUNT_A, campaign_id=CAMPAIGN_A,
        ))
        db.add(_demo(
            AD_B, age="45-54", gender="male",
            spend=500.0, impressions=20_000, clicks=400,
            actions=[{"action_type": "lead", "value": "10"}],
            account_id=ACCOUNT_B, campaign_id=CAMPAIGN_B,
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 1
        assert rows[0]["age"] == "25-34"
        assert rows[0]["leads"] == 6

    def test_campaign_id_filter_excludes_other_campaigns(self, db):
        db.add(_ad(AD_A, account_id=ACCOUNT_A, campaign_id=CAMPAIGN_A))
        db.add(_ad(AD_B, account_id=ACCOUNT_A, campaign_id=CAMPAIGN_B))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=300.0, impressions=10_000, clicks=200,
            actions=[{"action_type": "lead", "value": "6"}],
            account_id=ACCOUNT_A, campaign_id=CAMPAIGN_A,
        ))
        db.add(_demo(
            AD_B, age="55-64", gender="male",
            spend=400.0, impressions=12_000, clicks=250,
            actions=[{"action_type": "lead", "value": "8"}],
            account_id=ACCOUNT_A, campaign_id=CAMPAIGN_B,
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics(None, [CAMPAIGN_A], START, END)

        assert len(rows) == 1
        assert rows[0]["leads"] == 6

    def test_date_range_excludes_out_of_range_rows(self, db):
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=300.0, impressions=10_000, clicks=200,
            actions=[{"action_type": "lead", "value": "6"}],
            date_val=datetime(2026, 2, 15),   # inside range
        ))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=999.0, impressions=50_000, clicks=1_000,
            actions=[{"action_type": "lead", "value": "99"}],
            date_val=datetime(2025, 12, 1),   # outside range
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert len(rows) == 1
        assert rows[0]["leads"] == 6   # only in-range row

    def test_empty_result_when_no_matching_data(self, db):
        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)
        assert rows == []


class TestFetchDemographicsMetrics:
    """CTR and CPL formulas are correct."""

    def test_ctr_formula(self, db):
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=100.0, impressions=1_000, clicks=47,
            actions=None,
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert rows[0]["ctr"] == round(47 / 1_000 * 100, 2)

    def test_zero_impressions_gives_zero_ctr(self, db):
        db.add(_ad(AD_A))
        db.add(_demo(
            AD_A, age="25-34", gender="female",
            spend=10.0, impressions=0, clicks=0,
            actions=None,
        ))
        db.commit()

        rows = MetaDataFetcher(db)._fetch_demographics([ACCOUNT_A], None, START, END)

        assert rows[0]["ctr"] == 0
