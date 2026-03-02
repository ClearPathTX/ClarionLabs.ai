"""
Tests for ClickUp task 86e03jwwv:
  "Dead code references non-existent .cost column — will crash at runtime"

Verifies that _fetch_campaign_data() and _fetch_keyword_data() in
GoogleInsightsMixin now correctly read cost_micros (the actual DB column)
and convert it to dollars, and that the dead method
_fetch_campaign_data_by_dates() has been deleted.

Test strategy:
- No database required — DB session is mocked.
- Mock CampaignPerformance / KeywordPerformance rows using MagicMock with
  only the attributes the fetch methods actually access.
- Call the async fetch methods directly on a minimal mixin wrapper.
- Assert returned dict values are correct dollar amounts, not AttributeError.
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-cost-micros-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from unittest.mock import MagicMock
from datetime import datetime

from app.llm.google_insights import GoogleInsightsMixin


# ---------------------------------------------------------------------------
# Minimal harness — bypass InsightsGenerator.__init__ (ClaudeService, etc.)
# ---------------------------------------------------------------------------

class _FetchMixin(GoogleInsightsMixin):
    """Thin wrapper: exposes GoogleInsightsMixin methods with only self.db set."""
    def __init__(self, db):
        self.db = db


# ---------------------------------------------------------------------------
# Mock row builders
# ---------------------------------------------------------------------------

def _campaign_row(
    campaign_id=1,
    campaign_name="Forward Recovery",
    cost_micros=5_234_210_000,   # $5,234.21
    impressions=10_000,
    clicks=500,
    conversions=10.0,
    conversion_value=52_342.10,
    date=None,
):
    row = MagicMock()
    row.campaign_id = campaign_id
    row.campaign_name = campaign_name
    row.date = date or datetime(2026, 2, 1)
    row.impressions = impressions
    row.clicks = clicks
    row.conversions = conversions
    row.cost_micros = cost_micros
    row.conversion_value = conversion_value
    # Explicitly remove .cost so any accidental reference raises AttributeError
    del row.cost
    return row


def _keyword_row(
    keyword_id=101,
    keyword_text="addiction treatment near me",
    campaign_id=1,
    cost_micros=1_234_000_000,   # $1,234.00
    impressions=5_000,
    clicks=200,
    conversions=5.0,
    quality_score=7,
    date=None,
):
    row = MagicMock()
    row.keyword_id = keyword_id
    row.keyword_text = keyword_text
    row.campaign_id = campaign_id
    row.date = date or datetime(2026, 2, 1)
    row.impressions = impressions
    row.clicks = clicks
    row.conversions = conversions
    row.cost_micros = cost_micros
    row.quality_score = quality_score
    del row.cost
    return row


def _db_for_campaigns(rows):
    """
    Mock DB session for _fetch_campaign_data().
    Chain: db.query().filter()...filter().all()
    Setting filter.return_value = filter_mock makes arbitrarily many .filter()
    calls collapse to the same mock, so .all() always resolves correctly.
    """
    db = MagicMock()
    filter_mock = db.query.return_value.filter.return_value
    filter_mock.filter.return_value = filter_mock   # absorb extra filter calls
    filter_mock.all.return_value = rows
    return db


def _db_for_keywords(rows):
    """
    Mock DB session for _fetch_keyword_data().
    Chain: db.query().filter()...filter().limit().all()
    """
    db = MagicMock()
    filter_mock = db.query.return_value.filter.return_value
    filter_mock.filter.return_value = filter_mock
    filter_mock.limit.return_value.all.return_value = rows
    return db


# ---------------------------------------------------------------------------
# 1. Dead method is gone
# ---------------------------------------------------------------------------

class TestDeadMethodDeleted:
    def test_fetch_campaign_data_by_dates_does_not_exist(self):
        """_fetch_campaign_data_by_dates() must be deleted — it had zero callers."""
        mixin = _FetchMixin(db=MagicMock())
        assert not hasattr(mixin, "_fetch_campaign_data_by_dates"), (
            "_fetch_campaign_data_by_dates still exists — it should have been deleted"
        )


# ---------------------------------------------------------------------------
# 2. _fetch_campaign_data — cost conversion
# ---------------------------------------------------------------------------

class TestFetchCampaignDataCostConversion:

    @pytest.mark.asyncio
    async def test_cost_converted_from_micros_to_dollars(self):
        """5_234_210_000 micros → $5,234.21"""
        row = _campaign_row(cost_micros=5_234_210_000)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert len(result) == 1
        assert result[0]["cost"] == pytest.approx(5_234.21, rel=1e-4)

    @pytest.mark.asyncio
    async def test_cost_zero_when_cost_micros_is_zero(self):
        """cost_micros=0 → cost=0, no division errors."""
        row = _campaign_row(cost_micros=0)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert result[0]["cost"] == 0

    @pytest.mark.asyncio
    async def test_cost_zero_when_cost_micros_is_none(self):
        """
        cost_micros=None → cost=0, cpa=0, roas=0 — row is still returned.
        Previously the unguarded CPA line would call float(None) causing
        TypeError, which the try/except swallowed, returning [].
        The fix guards all derived metrics: if c.cost_micros and c.conversions.
        """
        row = _campaign_row(cost_micros=None)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert len(result) == 1, "Row with None cost_micros must still be returned"
        assert result[0]["cost"] == 0
        assert result[0]["cpa"] == 0
        assert result[0]["roas"] == 0

    @pytest.mark.asyncio
    async def test_no_cost_attribute_access(self):
        """
        The mock row has .cost explicitly deleted via del row.cost.
        If the code still references c.cost, MagicMock re-creates it silently,
        so we verify the VALUE is correct (dollars from micros), not just
        that no exception was raised.
        """
        cost_micros = 2_000_000_000   # $2,000.00
        row = _campaign_row(cost_micros=cost_micros)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        # If .cost were read instead of .cost_micros, value would be wrong
        assert result[0]["cost"] == pytest.approx(2_000.00, rel=1e-4)

    @pytest.mark.asyncio
    async def test_returns_empty_list_on_no_rows(self):
        mixin = _FetchMixin(db=_db_for_campaigns([]))
        result = await mixin._fetch_campaign_data(days=30)
        assert result == []

    @pytest.mark.asyncio
    async def test_campaign_ids_filter_respected(self):
        """Passing campaign_ids should still work (extra filter call)."""
        row = _campaign_row(campaign_id=42, cost_micros=1_000_000_000)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(campaign_ids=[42], days=30)

        assert len(result) == 1
        assert result[0]["campaign_id"] == 42
        assert result[0]["cost"] == pytest.approx(1_000.00, rel=1e-4)


# ---------------------------------------------------------------------------
# 3. _fetch_campaign_data — derived metrics (CPA, ROAS)
# ---------------------------------------------------------------------------

class TestFetchCampaignDataDerivedMetrics:

    @pytest.mark.asyncio
    async def test_cpa_calculated_in_dollars(self):
        """
        $5,234.21 spend / 10 conversions = $523.421 CPA.
        Old code: c.cost / c.conversions — would fail with AttributeError.
        """
        row = _campaign_row(cost_micros=5_234_210_000, conversions=10.0)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert result[0]["cpa"] == pytest.approx(523.421, rel=1e-3)

    @pytest.mark.asyncio
    async def test_cpa_zero_when_no_conversions(self):
        row = _campaign_row(cost_micros=5_234_210_000, conversions=0.0)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert result[0]["cpa"] == 0

    @pytest.mark.asyncio
    async def test_roas_calculated_correctly(self):
        """
        $52,342.10 conversion_value / $5,234.21 spend = 10.0 ROAS.
        Old code: c.conversion_value / c.cost — AttributeError on c.cost.
        """
        row = _campaign_row(cost_micros=5_234_210_000, conversion_value=52_342.10)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert result[0]["roas"] == pytest.approx(10.0, rel=1e-3)

    @pytest.mark.asyncio
    async def test_roas_zero_when_cost_micros_is_zero(self):
        """No spend → ROAS defaults to 0, no division error."""
        row = _campaign_row(cost_micros=0, conversion_value=1000.0)
        mixin = _FetchMixin(db=_db_for_campaigns([row]))

        result = await mixin._fetch_campaign_data(days=30)

        assert result[0]["roas"] == 0


# ---------------------------------------------------------------------------
# 4. _fetch_keyword_data — cost conversion
# ---------------------------------------------------------------------------

class TestFetchKeywordDataCostConversion:

    @pytest.mark.asyncio
    async def test_cost_converted_from_micros_to_dollars(self):
        """1_234_000_000 micros → $1,234.00"""
        row = _keyword_row(cost_micros=1_234_000_000)
        mixin = _FetchMixin(db=_db_for_keywords([row]))

        result = await mixin._fetch_keyword_data(days=30)

        assert len(result) == 1
        assert result[0]["cost"] == pytest.approx(1_234.00, rel=1e-4)

    @pytest.mark.asyncio
    async def test_cost_zero_when_cost_micros_is_zero(self):
        row = _keyword_row(cost_micros=0)
        mixin = _FetchMixin(db=_db_for_keywords([row]))

        result = await mixin._fetch_keyword_data(days=30)

        assert result[0]["cost"] == 0

    @pytest.mark.asyncio
    async def test_cost_zero_when_cost_micros_is_none(self):
        row = _keyword_row(cost_micros=None)
        mixin = _FetchMixin(db=_db_for_keywords([row]))

        result = await mixin._fetch_keyword_data(days=30)

        assert result[0]["cost"] == 0

    @pytest.mark.asyncio
    async def test_no_cost_attribute_access(self):
        """Value must come from cost_micros, not a .cost attribute."""
        cost_micros = 500_000_000   # $500.00
        row = _keyword_row(cost_micros=cost_micros)
        mixin = _FetchMixin(db=_db_for_keywords([row]))

        result = await mixin._fetch_keyword_data(days=30)

        assert result[0]["cost"] == pytest.approx(500.00, rel=1e-4)

    @pytest.mark.asyncio
    async def test_returns_empty_list_on_no_rows(self):
        mixin = _FetchMixin(db=_db_for_keywords([]))
        result = await mixin._fetch_keyword_data(days=30)
        assert result == []

    @pytest.mark.asyncio
    async def test_keyword_text_and_id_present(self):
        """Other fields are still populated correctly."""
        row = _keyword_row(keyword_id=99, keyword_text="rehab near me", cost_micros=100_000_000)
        mixin = _FetchMixin(db=_db_for_keywords([row]))

        result = await mixin._fetch_keyword_data(days=30)

        assert result[0]["keyword_id"] == 99
        assert result[0]["keyword_text"] == "rehab near me"
        assert result[0]["cost"] == pytest.approx(100.00, rel=1e-4)


# ---------------------------------------------------------------------------
# 5. Multiple rows — aggregate sanity check
# ---------------------------------------------------------------------------

class TestMultipleRows:

    @pytest.mark.asyncio
    async def test_multiple_campaign_rows_all_converted(self):
        """Each row is independently converted. 3 rows, 3 correct costs."""
        rows = [
            _campaign_row(campaign_id=1, cost_micros=1_000_000_000),   # $1,000
            _campaign_row(campaign_id=2, cost_micros=2_500_000_000),   # $2,500
            _campaign_row(campaign_id=3, cost_micros=750_000_000),     # $750
        ]
        mixin = _FetchMixin(db=_db_for_campaigns(rows))

        result = await mixin._fetch_campaign_data(days=30)

        assert len(result) == 3
        costs = {r["campaign_id"]: r["cost"] for r in result}
        assert costs[1] == pytest.approx(1_000.00, rel=1e-4)
        assert costs[2] == pytest.approx(2_500.00, rel=1e-4)
        assert costs[3] == pytest.approx(750.00, rel=1e-4)

        # Total cost in dollars — matches what context_builder.py would sum
        total = sum(r["cost"] for r in result)
        assert total == pytest.approx(4_250.00, rel=1e-4)
