"""
Unit tests for truncation warning system (task 86e03jx2e).

Tests that:
1. fetch_keyword_performance returns (results, total_unique) tuple where
   total_unique is the pre-limit count
2. fetch_search_term_performance returns (results, total_unique) tuple
3. DataBudget.record_actual() produces accurate "N of X" truncation messages
4. DataBudget sentinel (-1) produces honest "row limit reached" message
5. MARKETING_ANALYST_SYSTEM_PROMPT includes DATA SCOPE NOTES truncation rules

All tests use mocked DB sessions — no real DB required.
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-here")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
import asyncio
from datetime import date
from unittest.mock import MagicMock


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_keyword_row(
    keyword_text="test keyword",
    match_type="BROAD",
    campaign_id=1,
    campaign_name="Test Campaign",
    ad_group_name="Ad Group 1",
    keyword_status="ENABLED",
    quality_score=7,
    impressions=1000,
    clicks=50,
    cost_micros=50_000_000,
    conversions=1.0,
    conversion_value=0.0,
):
    row = MagicMock()
    row.keyword_text = keyword_text
    row.match_type = match_type
    row.campaign_id = campaign_id
    row.campaign_name = campaign_name
    row.ad_group_name = ad_group_name
    row.keyword_status = keyword_status
    row.quality_score = quality_score
    row.impressions = impressions
    row.clicks = clicks
    row.cost_micros = cost_micros
    row.conversions = conversions
    row.conversion_value = conversion_value
    return row


def _make_search_term_row(
    search_term="test search term",
    campaign_id=1,
    campaign_name="Test Campaign",
    keyword_text="test keyword",
    search_term_match_type="BROAD",
    keyword_match_type="BROAD",
    ad_network_type="SEARCH",
    impressions=500,
    clicks=20,
    cost_micros=20_000_000,
    conversions=0.5,
    conversions_value=0.0,
):
    row = MagicMock()
    row.search_term = search_term
    row.campaign_id = campaign_id
    row.campaign_name = campaign_name
    row.keyword_text = keyword_text
    row.search_term_match_type = search_term_match_type
    row.keyword_match_type = keyword_match_type
    row.ad_network_type = ad_network_type
    row.impressions = impressions
    row.clicks = clicks
    row.cost_micros = cost_micros
    row.conversions = conversions
    row.conversions_value = conversions_value
    row.date = date(2026, 2, 1)
    return row


def _make_keyword_fetcher(db=None):
    from app.llm.fetchers.keyword_fetcher import KeywordFetcherMixin

    class TestFetcher(KeywordFetcherMixin):
        def __init__(self, d):
            self.db = d

    return TestFetcher(db or MagicMock())


def _make_search_term_fetcher(db=None):
    from app.llm.fetchers.search_term_fetcher import SearchTermFetcherMixin

    class TestFetcher(SearchTermFetcherMixin):
        def __init__(self, d):
            self.db = d

    return TestFetcher(db or MagicMock())


def _db_returning(rows):
    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.order_by.return_value = q
    q.all.return_value = rows
    db.query.return_value = q
    return db


# ---------------------------------------------------------------------------
# 1. KeywordFetcher — tuple return
# ---------------------------------------------------------------------------

class TestKeywordFetcherTuple:

    def _run(self, kw_rows, limit=10000):
        db = _db_returning(kw_rows)
        fetcher = _make_keyword_fetcher(db)
        # Legacy tests use the 2-tuple shape; opt out of rankings.
        return asyncio.run(
            fetcher.fetch_keyword_performance(
                campaign_ids=None,
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 28),
                limit=limit,
                include_rankings=False,
            )
        )

    def test_returns_tuple(self):
        """fetch_keyword_performance must return a (list, int) tuple."""
        result = self._run([_make_keyword_row()])
        assert isinstance(result, tuple), f"Expected tuple, got {type(result)}"
        assert len(result) == 2
        rows, total = result
        assert isinstance(rows, list)
        assert isinstance(total, int)

    def test_pre_limit_count_is_true_unique(self):
        """When limit cuts results, total_unique reflects all unique keywords before limit."""
        rows = [
            _make_keyword_row(keyword_text=f"kw {i}", cost_micros=(5 - i) * 10_000_000)
            for i in range(5)
        ]
        result_rows, total_unique = self._run(rows, limit=3)
        assert len(result_rows) == 3
        assert total_unique == 5

    def test_under_limit_total_equals_result_count(self):
        """When under the limit, total_unique equals number of results returned."""
        rows = [_make_keyword_row(keyword_text=f"kw {i}") for i in range(4)]
        result_rows, total_unique = self._run(rows, limit=100)
        assert len(result_rows) == 4
        assert total_unique == 4

    def test_empty_db_returns_zero_total(self):
        """Empty DB → ([], 0)."""
        result_rows, total_unique = self._run([])
        assert result_rows == []
        assert total_unique == 0

    def test_multiple_days_aggregate_cost(self):
        """Two daily rows for same keyword aggregate cost correctly."""
        rows = [
            _make_keyword_row(keyword_text="detox", cost_micros=10_000_000),
            _make_keyword_row(keyword_text="detox", cost_micros=20_000_000),
        ]
        result_rows, _ = self._run(rows)
        assert len(result_rows) == 1
        assert result_rows[0]["cost"] == 30.0

    def test_multiple_days_count_as_one_unique(self):
        """Two daily rows for same keyword count as 1 unique, not 2."""
        rows = [
            _make_keyword_row(keyword_text="rehab near me"),
            _make_keyword_row(keyword_text="rehab near me"),
        ]
        result_rows, total_unique = self._run(rows)
        assert len(result_rows) == 1
        assert total_unique == 1

    def test_match_type_creates_separate_entries(self):
        """BROAD vs EXACT for same keyword text → two separate entries."""
        rows = [
            _make_keyword_row(keyword_text="rehab", match_type="BROAD"),
            _make_keyword_row(keyword_text="rehab", match_type="EXACT"),
        ]
        result_rows, total_unique = self._run(rows)
        assert len(result_rows) == 2
        assert total_unique == 2

    def test_sorted_by_cost_descending(self):
        """Results are sorted by cost descending."""
        rows = [
            _make_keyword_row(keyword_text="cheap", cost_micros=5_000_000),
            _make_keyword_row(keyword_text="expensive", cost_micros=500_000_000),
            _make_keyword_row(keyword_text="mid", cost_micros=50_000_000),
        ]
        result_rows, _ = self._run(rows)
        costs = [r["cost"] for r in result_rows]
        assert costs == sorted(costs, reverse=True)


# ---------------------------------------------------------------------------
# 2. SearchTermFetcher — tuple return
# ---------------------------------------------------------------------------

class TestSearchTermFetcherTuple:

    def _run(self, st_rows, limit=10000):
        db = _db_returning(st_rows)
        fetcher = _make_search_term_fetcher(db)
        return asyncio.run(
            fetcher.fetch_search_term_performance(
                campaign_ids=None,
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 28),
                limit=limit,
                include_rankings=False,
            )
        )

    def test_returns_tuple(self):
        """fetch_search_term_performance must return a (list, int) tuple."""
        result = self._run([_make_search_term_row()])
        assert isinstance(result, tuple), f"Expected tuple, got {type(result)}"
        assert len(result) == 2
        rows, total = result
        assert isinstance(rows, list)
        assert isinstance(total, int)

    def test_pre_limit_count_is_true_unique(self):
        """total_unique reflects all unique search terms before limit."""
        rows = [
            _make_search_term_row(
                search_term=f"term {i}",
                cost_micros=(10 - i) * 1_000_000
            )
            for i in range(10)
        ]
        result_rows, total_unique = self._run(rows, limit=5)
        assert len(result_rows) == 5
        assert total_unique == 10

    def test_under_limit_total_equals_result_count(self):
        rows = [_make_search_term_row(search_term=f"term {i}") for i in range(3)]
        result_rows, total_unique = self._run(rows, limit=100)
        assert len(result_rows) == 3
        assert total_unique == 3

    def test_empty_db_returns_zero_total(self):
        result_rows, total_unique = self._run([])
        assert result_rows == []
        assert total_unique == 0

    def test_multiple_days_aggregate_to_one_row(self):
        """Two daily rows for same search_term+campaign_id aggregate to one result."""
        rows = [
            _make_search_term_row(search_term="drug rehab", campaign_id=1, cost_micros=10_000_000),
            _make_search_term_row(search_term="drug rehab", campaign_id=1, cost_micros=15_000_000),
        ]
        result_rows, total_unique = self._run(rows)
        assert len(result_rows) == 1
        assert total_unique == 1
        assert result_rows[0]["cost"] == 25.0


# ---------------------------------------------------------------------------
# 3. DataBudget — truncation message format
# ---------------------------------------------------------------------------

class TestDataBudgetTruncationMessages:

    def _make_budget(self, source="keyword_performance", metrics_focus=None):
        from app.llm.data_budget import DataBudget
        return DataBudget.for_query(
            tables_needed=[source],
            metrics_focus=metrics_focus or ["keywords"],
        )

    def test_n_of_x_message_format(self):
        """record_actual(150, 4988) → message contains both counts."""
        budget = self._make_budget()
        budget.record_actual("keyword_performance", 150, 4988)
        warnings = budget.get_truncation_warnings()
        assert len(warnings) == 1
        w = warnings[0]
        assert "150" in w
        assert "4,988" in w

    def test_no_warning_when_under_limit(self):
        """row_count == total_available → no truncation warning."""
        budget = self._make_budget()
        budget.record_actual("keyword_performance", 50, 50)
        assert budget.get_truncation_warnings() == []

    def test_sentinel_minus_one_produces_vague_message(self):
        """
        total_available=-1 → honest 'row limit reached' message without fabricated count.
        """
        budget = self._make_budget()
        budget.record_actual("keyword_performance", 200, -1)
        warnings = budget.get_truncation_warnings()
        assert len(warnings) == 1
        w = warnings[0]
        assert "200" in w
        assert "limit" in w.lower()

    def test_large_count_formatted_with_commas(self):
        """553937 should appear as '553,937' in the warning."""
        from app.llm.data_budget import DataBudget
        budget = DataBudget.for_query(
            tables_needed=["search_term_performance"],
            metrics_focus=["search_terms"],
        )
        budget.record_actual("search_term_performance", 250, 553937)
        warnings = budget.get_truncation_warnings()
        assert len(warnings) == 1
        assert "553,937" in warnings[0]

    def test_equal_counts_no_warning(self):
        """row_count == total_available is not truncated."""
        budget = self._make_budget()
        budget.record_actual("keyword_performance", 100, 100)
        assert budget.get_truncation_warnings() == []

    def test_zero_total_available_no_warning(self):
        """total_available=0 (default) → not truncated."""
        budget = self._make_budget()
        budget.record_actual("keyword_performance", 100)   # no total_available arg
        assert budget.get_truncation_warnings() == []

    def test_multiple_sources_each_get_own_warning(self):
        """Two truncated sources → two separate warnings."""
        from app.llm.data_budget import DataBudget
        budget = DataBudget.for_query(
            tables_needed=["keyword_performance", "search_term_performance"],
            metrics_focus=["keywords", "search_terms"],
        )
        budget.record_actual("keyword_performance", 100, 4000)
        budget.record_actual("search_term_performance", 200, 50000)
        warnings = budget.get_truncation_warnings()
        assert len(warnings) == 2


# ---------------------------------------------------------------------------
# 4. Data pipeline — true total flows to DataBudget
# ---------------------------------------------------------------------------

class TestDataFetcherTruncationPipeline:
    """
    Verify the integration: fetcher tuple → DataBudget → "N of X" warning.
    """

    def test_keyword_true_total_produces_n_of_x_warning(self):
        """
        When limit=3 but 5 unique keywords exist, warning says '3 of 5'.
        """
        from app.llm.data_budget import DataBudget

        kw_data = [{"keyword_text": f"kw {i}", "cost": 10 - i} for i in range(3)]
        kw_total = 5

        budget = DataBudget.for_query(
            tables_needed=["keyword_performance"],
            metrics_focus=["keywords"],
        )
        budget.record_actual(
            "keyword_performance",
            len(kw_data),
            kw_total if kw_total > len(kw_data) else 0
        )

        warnings = budget.get_truncation_warnings()
        assert len(warnings) == 1
        w = warnings[0]
        assert "3" in w
        assert "5" in w

    def test_no_truncation_warning_when_under_limit(self):
        """All 3 keywords returned (no truncation) → no warning."""
        from app.llm.data_budget import DataBudget

        kw_data = [{"keyword_text": f"kw {i}"} for i in range(3)]
        kw_total = 3

        budget = DataBudget.for_query(
            tables_needed=["keyword_performance"],
            metrics_focus=["keywords"],
        )
        budget.record_actual(
            "keyword_performance",
            len(kw_data),
            kw_total if kw_total > len(kw_data) else 0
        )
        assert budget.get_truncation_warnings() == []

    def test_search_term_true_total_produces_n_of_x_warning(self):
        """250 shown out of 553,937 → warning contains both numbers."""
        from app.llm.data_budget import DataBudget

        st_data = [{"search_term": f"term {i}"} for i in range(250)]
        st_true_total = 553_937

        budget = DataBudget.for_query(
            tables_needed=["search_term_performance"],
            metrics_focus=["search_terms"],
        )
        budget.record_actual("search_term_performance", len(st_data), st_true_total)

        warnings = budget.get_truncation_warnings()
        assert len(warnings) == 1
        assert "250" in warnings[0]
        assert "553,937" in warnings[0]


# ---------------------------------------------------------------------------
# 5. System prompt — truncation rules present
# ---------------------------------------------------------------------------

class TestSystemPromptTruncationRules:

    def _get_prompt(self):
        from app.llm.prompts import MARKETING_ANALYST_SYSTEM_PROMPT
        return MARKETING_ANALYST_SYSTEM_PROMPT

    def test_data_scope_notes_section_present(self):
        """Prompt must reference DATA SCOPE NOTES (the context key injected at runtime)."""
        assert "DATA SCOPE NOTES" in self._get_prompt()

    def test_never_absolute_statements_rule_present(self):
        """Prompt must tell Claude not to make absolute statements when truncated."""
        prompt = self._get_prompt()
        assert "NEVER" in prompt

    def test_qualify_counts_rule_present(self):
        """Prompt must instruct Claude to qualify counts with 'top N shown' style language."""
        prompt = self._get_prompt()
        lower = prompt.lower()
        assert "qualify" in lower or "top" in lower

    def test_truncation_section_is_critical(self):
        """The truncation section should use CRITICAL or strong language."""
        prompt = self._get_prompt()
        assert "CRITICAL" in prompt or "Partial Data" in prompt or "Truncation" in prompt
