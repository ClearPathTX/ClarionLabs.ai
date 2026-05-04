"""
Tests for keyword fetcher pre-computed rankings (ClickUp 86e0tac6e / bug 1).

fetch_keyword_performance now returns a third tuple element `rankings`
that is a dict of five pre-sorted top-N arrays computed from the FULL
aggregation BEFORE the row limit is applied. This test exercises those
arrays with mocked SQLAlchemy rows so the analyst doesn't have to
re-rank the truncated cost-DESC list.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-here")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import asyncio
from datetime import date
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Helpers — identical shape to test_truncation_warnings.py so future readers
# don't have to grok two different fixture styles.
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
    date_val=date(2026, 2, 1),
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
    row.date = date_val
    return row


def _make_fetcher(kw_rows):
    from app.llm.fetchers.keyword_fetcher import KeywordFetcherMixin

    class _Fetcher(KeywordFetcherMixin):
        def __init__(self, d):
            self.db = d

    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.order_by.return_value = q
    q.all.return_value = kw_rows
    db.query.return_value = q
    return _Fetcher(db)


def _run(fetcher, limit=10000, include_rankings=True):
    return asyncio.run(
        fetcher.fetch_keyword_performance(
            campaign_ids=None,
            start_date=date(2026, 2, 1),
            end_date=date(2026, 2, 28),
            limit=limit,
            include_rankings=include_rankings,
        )
    )


# ---------------------------------------------------------------------------
# 1. Rankings shape + opt-out
# ---------------------------------------------------------------------------


class TestKeywordRankingsShape:
    def test_returns_3_tuple_by_default(self):
        fetcher = _make_fetcher([_make_keyword_row()])
        result = _run(fetcher)
        assert isinstance(result, tuple)
        assert len(result) == 3

    def test_opt_out_returns_2_tuple(self):
        fetcher = _make_fetcher([_make_keyword_row()])
        result = _run(fetcher, include_rankings=False)
        assert isinstance(result, tuple)
        assert len(result) == 2

    def test_rankings_dict_has_five_keys(self):
        fetcher = _make_fetcher([_make_keyword_row()])
        _, _, rankings = _run(fetcher)
        assert set(rankings.keys()) == {
            "_top_by_cost",
            "_top_by_cpc",
            "_top_by_cpa",
            "_top_by_clicks",
            "_top_by_conversions",
        }

    def test_empty_rows_returns_empty_rankings(self):
        fetcher = _make_fetcher([])
        results, total, rankings = _run(fetcher)
        assert results == []
        assert total == 0
        for arr in rankings.values():
            assert arr == []

    def test_rankings_cap_at_20_entries(self):
        rows = [
            _make_keyword_row(keyword_text=f"kw-{i}", cost_micros=(100 - i) * 1_000_000)
            for i in range(30)
        ]
        _, _, rankings = _run(fetcher=_make_fetcher(rows))
        for arr in rankings.values():
            assert len(arr) <= 20


# ---------------------------------------------------------------------------
# 2. Ranking ordering correctness
# ---------------------------------------------------------------------------


class TestKeywordRankingsOrdering:
    def test_top_by_cost_includes_high_spend_items_outside_sample(self):
        """
        When the main `results` list is truncated, _top_by_cost should still
        reflect the true cost-DESC ordering computed before truncation.
        """
        rows = [
            _make_keyword_row(keyword_text="cheap", cost_micros=5_000_000),
            _make_keyword_row(keyword_text="mid", cost_micros=50_000_000),
            _make_keyword_row(keyword_text="expensive", cost_micros=500_000_000),
        ]
        _, _, rankings = _run(_make_fetcher(rows))
        costs = [r["cost"] for r in rankings["_top_by_cost"]]
        assert costs == sorted(costs, reverse=True)
        assert rankings["_top_by_cost"][0]["keyword_text"] == "expensive"

    def test_top_by_cpc_sorted_desc(self):
        rows = [
            _make_keyword_row(keyword_text="lowcpc", clicks=100, cost_micros=10_000_000),   # $0.10 cpc
            _make_keyword_row(keyword_text="midcpc", clicks=10, cost_micros=10_000_000),    # $1.00 cpc
            _make_keyword_row(keyword_text="highcpc", clicks=2, cost_micros=20_000_000),    # $10.00 cpc
        ]
        _, _, rankings = _run(_make_fetcher(rows))
        # highcpc should be first
        assert rankings["_top_by_cpc"][0]["keyword_text"] == "highcpc"
        cpcs = [r["average_cpc"] for r in rankings["_top_by_cpc"]]
        assert cpcs == sorted(cpcs, reverse=True)

    def test_top_by_cpa_sorted_ascending_nulls_last(self):
        """Lower CPA is better. None CPA must not displace real leaders."""
        rows = [
            _make_keyword_row(keyword_text="bad_cpa", cost_micros=100_000_000, conversions=1.0),   # $100
            _make_keyword_row(keyword_text="good_cpa", cost_micros=50_000_000, conversions=5.0),   # $10
            _make_keyword_row(keyword_text="no_conv", cost_micros=25_000_000, conversions=0.0),    # CPA=None
        ]
        _, _, rankings = _run(_make_fetcher(rows))
        assert rankings["_top_by_cpa"][0]["keyword_text"] == "good_cpa"
        # The null-CPA keyword must not be first; it belongs at the tail.
        null_entry = [r for r in rankings["_top_by_cpa"] if r["keyword_text"] == "no_conv"]
        assert null_entry, "null-CPA keyword should still appear in rankings"
        assert rankings["_top_by_cpa"].index(null_entry[0]) >= 2

    def test_top_by_clicks_sorted_desc(self):
        rows = [
            _make_keyword_row(keyword_text="low", clicks=5),
            _make_keyword_row(keyword_text="mid", clicks=50),
            _make_keyword_row(keyword_text="high", clicks=500),
        ]
        _, _, rankings = _run(_make_fetcher(rows))
        assert rankings["_top_by_clicks"][0]["keyword_text"] == "high"
        clicks = [r["clicks"] for r in rankings["_top_by_clicks"]]
        assert clicks == sorted(clicks, reverse=True)

    def test_top_by_conversions_sorted_desc(self):
        rows = [
            _make_keyword_row(keyword_text="few", conversions=0.5),
            _make_keyword_row(keyword_text="many", conversions=10.0),
            _make_keyword_row(keyword_text="some", conversions=3.0),
        ]
        _, _, rankings = _run(_make_fetcher(rows))
        assert rankings["_top_by_conversions"][0]["keyword_text"] == "many"

    def test_rankings_built_before_row_limit(self):
        """
        Rankings are computed on the FULL aggregation; truncating `results`
        via `limit` must not shrink the ranking arrays.
        """
        rows = [
            _make_keyword_row(keyword_text=f"kw-{i}", cost_micros=(100 - i) * 1_000_000)
            for i in range(25)
        ]
        results, total, rankings = _run(_make_fetcher(rows), limit=3)
        assert len(results) == 3
        assert total == 25
        # Ranking should still surface 20 items, not just the top-3 by cost
        assert len(rankings["_top_by_cost"]) == 20
