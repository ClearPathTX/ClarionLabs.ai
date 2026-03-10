"""
Tests for ClickUp task 86e03kh1d:
  "Fix: Per-account data staleness not surfaced — 3 of 4 accounts stopped syncing"

Two sections:

PART 1 — _get_google_data_freshness per-account breakdown (context_builder.py):
  Verifies the new per_account dict keyed by customer_id is returned correctly.
  Core test: one fresh account masking three stale ones is now detectable.

PART 2 — generate_google_insight_smart freshness injection (google_insights.py):
  Verifies that per-account stale warnings are injected into the Claude system
  prompt and that data_freshness (with per_account) is present in data_summary.
"""

import sys
from unittest.mock import MagicMock

# Block transitive imports of unavailable packages before any app code is loaded.
# prometheus_client is pulled in by SmartQueryParser which InsightsGenerator imports at
# module level via app/llm/__init__.py.
for _mod in ("prometheus_client",):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-per-account-freshness-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime, timedelta
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
from sqlalchemy import create_engine, event, BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY

# ---------------------------------------------------------------------------
# SQLite shims for Postgres-only types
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
from app.llm.google_insights import GoogleInsightsMixin
from app.llm.smart_query_parser import ParsedQuery


# ===========================================================================
# PART 1 — DB-level per-account tests
# ===========================================================================

_TEST_TABLES = [
    Organization.__table__,
    AdGroupPerformance.__table__,
    CampaignPerformance.__table__,
    KeywordPerformance.__table__,
]

_ORG_ID = "00000000-0000-4000-a000-000000000099"


class _FreshnessTester(ContextBuilderMixin):
    def __init__(self, db):
        self.db = db


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _fk_off(dbapi_conn, _):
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
    for table in reversed(_TEST_TABLES):
        session.execute(table.delete())
    session.commit()
    session.close()


@pytest.fixture
def tester(db):
    return _FreshnessTester(db)


def _dt(hours_ago: float) -> datetime:
    return datetime.utcnow() - timedelta(hours=hours_ago)


def _cp(db, campaign_id: int, customer_id, hours_ago: float):
    row = CampaignPerformance(
        organization_id=_ORG_ID,
        campaign_id=campaign_id,
        customer_id=customer_id,
        date=_dt(hours_ago),
        updated_at=_dt(hours_ago),
    )
    db.add(row)
    db.commit()
    return row


class TestPerAccountBreakdown:
    """
    Verify the new per_account dict added to _get_google_data_freshness.
    """

    def test_no_per_account_key_without_customer_ids(self, tester, db):
        """Backward compat: per_account NOT added when customer_ids not given."""
        _cp(db, campaign_id=1, customer_id=111, hours_ago=2)
        result = tester._get_google_data_freshness()
        assert "per_account" not in result

    def test_per_account_key_present_when_customer_ids_given(self, tester, db):
        """per_account key is in the result when customer_ids provided."""
        _cp(db, campaign_id=1, customer_id=111, hours_ago=2)
        result = tester._get_google_data_freshness(customer_ids=[111])
        assert "per_account" in result

    def test_per_account_has_entry_per_customer_id(self, tester, db):
        """One dict entry per customer_id."""
        _cp(db, campaign_id=1, customer_id=111, hours_ago=2)
        _cp(db, campaign_id=2, customer_id=222, hours_ago=50)
        result = tester._get_google_data_freshness(customer_ids=[111, 222])
        assert set(result["per_account"].keys()) == {111, 222}

    def test_fresh_account_shows_fresh_in_per_account(self, tester, db):
        """Account with recent data shows freshness_status='fresh' in per_account."""
        _cp(db, campaign_id=1, customer_id=111, hours_ago=2)
        result = tester._get_google_data_freshness(customer_ids=[111])
        entry = result["per_account"][111]
        assert entry["freshness_status"] == "fresh"
        assert entry["freshness_warning"] is None

    def test_stale_account_shows_very_stale_in_per_account(self, tester, db):
        """Account with old data shows freshness_status='very_stale' in per_account."""
        _cp(db, campaign_id=2, customer_id=222, hours_ago=800)
        result = tester._get_google_data_freshness(customer_ids=[222])
        entry = result["per_account"][222]
        assert entry["freshness_status"] == "very_stale"
        assert entry["freshness_warning"] is not None

    def test_global_result_unchanged_fresh_masks_stale(self, tester, db):
        """
        THE CORE BUG FIX TEST.

        Before this fix: one fresh account masks three stale ones via max().
        Global result is still max() for backward compat — but now per_account
        exposes each account individually so callers can detect the stale ones.
        """
        _cp(db, campaign_id=1, customer_id=111, hours_ago=2)    # fresh
        _cp(db, campaign_id=2, customer_id=222, hours_ago=800)  # very stale

        result = tester._get_google_data_freshness(customer_ids=[111, 222])

        # Global still uses max() — looks fresh because account 111 is fresh
        assert result["freshness_status"] == "fresh"

        # per_account correctly exposes both
        assert result["per_account"][111]["freshness_status"] == "fresh"
        assert result["per_account"][222]["freshness_status"] == "very_stale"

    def test_per_account_unknown_when_account_has_no_data(self, tester, db):
        """Account with zero rows in DB returns freshness_status='unknown'."""
        # No data inserted for customer_id=999
        result = tester._get_google_data_freshness(customer_ids=[999])
        assert result["per_account"][999]["freshness_status"] == "unknown"

    def test_production_scenario_three_stale_one_fresh(self, tester, db):
        """
        Mirrors the exact production state from task 86e03kh1d:
          3330954191  → Jan 28 (37 days stale)
          9149218445  → Jan 28 (37 days stale)
          7525788799  → Feb 13 (20 days stale)
          3362544966  → Feb 26 (fresh) ← this one was masking the others
        """
        _cp(db, campaign_id=1, customer_id=3362544966, hours_ago=12)   # fresh
        _cp(db, campaign_id=2, customer_id=3330954191, hours_ago=900)  # 37 days stale
        _cp(db, campaign_id=3, customer_id=9149218445, hours_ago=900)  # 37 days stale
        _cp(db, campaign_id=4, customer_id=7525788799, hours_ago=500)  # 20 days stale

        customer_ids = [3362544966, 3330954191, 9149218445, 7525788799]
        result = tester._get_google_data_freshness(customer_ids=customer_ids)

        # Global fresh — Wellness Haven's Feb 26 date wins the max()
        assert result["freshness_status"] == "fresh"

        # per_account correctly identifies all four
        assert result["per_account"][3362544966]["freshness_status"] == "fresh"
        assert result["per_account"][3330954191]["freshness_status"] == "very_stale"
        assert result["per_account"][9149218445]["freshness_status"] == "very_stale"
        assert result["per_account"][7525788799]["freshness_status"] == "very_stale"

        # Exactly 3 stale accounts detectable via per_account (>48h threshold)
        stale = [
            cid for cid, info in result["per_account"].items()
            if (info.get("data_age_hours") or 0) > 48
        ]
        assert len(stale) == 3


# ===========================================================================
# PART 2 — generate_google_insight_smart warning injection tests
# ===========================================================================

class _SmartInsightTester(GoogleInsightsMixin, ContextBuilderMixin):
    """
    Minimal harness that sets up the attributes InsightsGenerator.__init__
    would normally populate, all as mocks. Only _get_google_data_freshness
    and claude_service are varied per test.
    """

    def __init__(self):
        self.db = MagicMock()
        self.claude_service = MagicMock()
        self.claude_service.generate_insight = AsyncMock(return_value="insight text")

        self.data_fetcher = MagicMock()
        self.data_fetcher.fetch_comprehensive_data = AsyncMock(return_value={
            "campaign_performance": [],
            "summary": {},
        })

        self.ga4_fetcher = MagicMock()

        # Parser returns a minimal ParsedQuery that won't trigger clarification
        _parsed = ParsedQuery(
            raw_query="test query",
            facilities=[],
            account_ids=[],
            metrics=["performance"],
            date_range=None,
            intent="performance",
            confidence=0.9,
            ambiguity=None,  # needs_clarification() → False
        )
        self.google_smart_parser = MagicMock()
        self.google_smart_parser.parse = AsyncMock(return_value=_parsed)

        # Conversation context: no prior turns
        _ctx = MagicMock()
        _ctx.has_context.return_value = False
        _ctx.turn_count = 0
        _ctx.to_dict.return_value = {}
        self.context_extractor = MagicMock()
        self.context_extractor.extract_context.return_value = _ctx


def _freshness_with_stale_accounts(stale_cids, fresh_cids=None) -> dict:
    """Build a freshness dict where given accounts are very stale (>48h)."""
    per_account = {}
    for cid in stale_cids:
        per_account[cid] = {
            "latest_data_date": "2026-01-28",
            "last_synced_at": "2026-01-28T00:00:00+00:00",
            "data_age_hours": 900.0,
            "freshness_status": "very_stale",
            "freshness_warning": "Data is 37.5 days old",
        }
    for cid in (fresh_cids or []):
        per_account[cid] = {
            "latest_data_date": "2026-03-05",
            "last_synced_at": "2026-03-05T00:00:00+00:00",
            "data_age_hours": 2.0,
            "freshness_status": "fresh",
            "freshness_warning": None,
        }
    # Global uses max() → reports fresh if any account is fresh
    return {
        "latest_data_date": "2026-03-05",
        "last_synced_at": "2026-03-05T00:00:00+00:00",
        "data_age_hours": 2.0,
        "freshness_status": "fresh",
        "freshness_warning": None,
        "per_account": per_account,
    }


def _all_fresh_freshness() -> dict:
    return {
        "latest_data_date": "2026-03-05",
        "last_synced_at": "2026-03-05T00:00:00+00:00",
        "data_age_hours": 2.0,
        "freshness_status": "fresh",
        "freshness_warning": None,
        "per_account": {
            111: {
                "latest_data_date": "2026-03-05",
                "data_age_hours": 2.0,
                "freshness_status": "fresh",
                "freshness_warning": None,
            }
        },
    }


def _hard_block_freshness() -> dict:
    """Global data >30 days old — triggers hard block."""
    return {
        "latest_data_date": "2026-01-28",
        "last_synced_at": "2026-01-28T00:00:00+00:00",
        "data_age_hours": 800.0,
        "freshness_status": "very_stale",
        "freshness_warning": "Data is 33.3 days old",
        "per_account": {},
    }


def _mock_registry_with_one_account(account_id="3362544966", name="Wellness Haven"):
    registry = MagicMock()
    registry.get_available_accounts_for_parser.return_value = [
        {"account_id": account_id, "name": name}
    ]
    registry.find_facility.return_value = None
    return registry


def _run_smart_insight(tester, customer_ids, freshness_dict):
    """
    Run generate_google_insight_smart with standard patches applied.
    Returns the result dict.
    """
    import asyncio
    tester._get_google_data_freshness = MagicMock(return_value=freshness_dict)

    with patch("app.llm.google_insights.FacilityRegistry") as mock_fr, \
         patch("app.llm.google_insights.llm_tracer"), \
         patch("app.llm.google_insights.otel_context"), \
         patch("app.llm.google_insights.otel_trace"):
        mock_fr.get_instance.return_value = _mock_registry_with_one_account()

        coro = tester.generate_google_insight_smart(
            user_message="How is performance?",
            customer_ids=[str(c) for c in customer_ids],
        )
        return asyncio.get_event_loop().run_until_complete(coro)


class TestSmartInsightPerAccountWarning:

    @pytest.mark.asyncio
    async def test_stale_accounts_warning_injected_into_system_prompt(self):
        """
        When per_account has accounts >48h stale, the PER-ACCOUNT DATA STALENESS
        WARNING section must be injected into the Claude system_prompt with
        account IDs and last sync dates named explicitly.
        """
        tester = _SmartInsightTester()
        stale_cids = [3330954191, 9149218445]
        fresh_cids = [3362544966]
        freshness = _freshness_with_stale_accounts(stale_cids, fresh_cids)
        tester._get_google_data_freshness = MagicMock(return_value=freshness)

        with patch("app.llm.google_insights.FacilityRegistry") as mock_fr, \
             patch("app.llm.google_insights.llm_tracer"), \
             patch("app.llm.google_insights.otel_context"), \
             patch("app.llm.google_insights.otel_trace"):
            mock_fr.get_instance.return_value = _mock_registry_with_one_account()

            await tester.generate_google_insight_smart(
                user_message="How is Flagler performing?",
                customer_ids=[str(c) for c in stale_cids + fresh_cids],
            )

        system_prompt = tester.claude_service.generate_insight.call_args.kwargs.get(
            "system_prompt", ""
        )
        assert "PER-ACCOUNT DATA STALENESS WARNING" in system_prompt
        assert "3330954191" in system_prompt
        assert "9149218445" in system_prompt
        # The fresh account should NOT appear in the warning
        assert "3362544966" not in system_prompt

    @pytest.mark.asyncio
    async def test_no_per_account_warning_when_all_accounts_fresh(self):
        """When all per_account entries are fresh, no staleness warning injected."""
        tester = _SmartInsightTester()
        tester._get_google_data_freshness = MagicMock(return_value=_all_fresh_freshness())

        with patch("app.llm.google_insights.FacilityRegistry") as mock_fr, \
             patch("app.llm.google_insights.llm_tracer"), \
             patch("app.llm.google_insights.otel_context"), \
             patch("app.llm.google_insights.otel_trace"):
            mock_fr.get_instance.return_value = _mock_registry_with_one_account()

            await tester.generate_google_insight_smart(
                user_message="Show performance",
                customer_ids=["111"],
            )

        system_prompt = tester.claude_service.generate_insight.call_args.kwargs.get(
            "system_prompt", ""
        )
        assert "PER-ACCOUNT DATA STALENESS WARNING" not in system_prompt

    @pytest.mark.asyncio
    async def test_hard_block_returns_without_calling_claude(self):
        """Global data >30 days old: Claude NOT called, data_blocked=True returned."""
        tester = _SmartInsightTester()
        tester._get_google_data_freshness = MagicMock(return_value=_hard_block_freshness())

        with patch("app.llm.google_insights.FacilityRegistry") as mock_fr, \
             patch("app.llm.google_insights.llm_tracer"), \
             patch("app.llm.google_insights.otel_context"), \
             patch("app.llm.google_insights.otel_trace"):
            mock_fr.get_instance.return_value = _mock_registry_with_one_account()

            result = await tester.generate_google_insight_smart(
                user_message="Show performance",
                customer_ids=["111"],
            )

        tester.claude_service.generate_insight.assert_not_called()
        assert result["data_summary"]["data_blocked"] is True
        assert "Too Stale" in result["response"]

    @pytest.mark.asyncio
    async def test_data_freshness_with_per_account_in_data_summary(self):
        """
        data_freshness (including per_account) must be present in data_summary
        so the frontend and API consumers can surface account-level staleness.
        """
        tester = _SmartInsightTester()
        freshness = _freshness_with_stale_accounts(
            stale_cids=[3330954191],
            fresh_cids=[3362544966],
        )
        tester._get_google_data_freshness = MagicMock(return_value=freshness)

        with patch("app.llm.google_insights.FacilityRegistry") as mock_fr, \
             patch("app.llm.google_insights.llm_tracer"), \
             patch("app.llm.google_insights.otel_context"), \
             patch("app.llm.google_insights.otel_trace"):
            mock_fr.get_instance.return_value = _mock_registry_with_one_account()

            result = await tester.generate_google_insight_smart(
                user_message="Show performance",
                customer_ids=["3330954191", "3362544966"],
            )

        assert "data_freshness" in result["data_summary"]
        returned_freshness = result["data_summary"]["data_freshness"]
        assert "per_account" in returned_freshness
        # Stale account is visible
        assert 3330954191 in returned_freshness["per_account"]
        assert returned_freshness["per_account"][3330954191]["freshness_status"] == "very_stale"
