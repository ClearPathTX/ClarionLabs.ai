"""
Tests for Meta ad-set lead extraction (ClickUp 86e0va88c / bug 3).

_fetch_adset_performance was ignoring the ``actions`` JSONB on
MetaAdsInsightsDaily, so ad-set output never surfaced lead counts or
cost-per-lead. The fix adds _batch_fetch_leads_by_adset() mirroring the
campaign-level pattern.

These tests use MagicMocks for DB + query chain so we don't need a
running Postgres. They verify:
  1. _batch_fetch_leads_by_adset() exists and aggregates across rows.
  2. _fetch_adset_performance() calls the batcher exactly once.
  3. The returned ad-set dict contains `leads` and `cpl`.
  4. Rows with NULL adset_id are skipped (won't break the map).
  5. Errors are swallowed → empty dict returned.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# _batch_fetch_leads_by_adset — unit tests (mocked DB)
# ---------------------------------------------------------------------------


class TestBatchFetchLeadsByAdset:
    def test_method_exists_on_mixin(self):
        from app.llm.fetchers.meta_campaign_fetcher import MetaCampaignFetcherMixin

        assert callable(
            getattr(MetaCampaignFetcherMixin, "_batch_fetch_leads_by_adset", None)
        )

    def test_aggregates_leads_across_rows(self):
        from app.llm.fetchers.meta_campaign_fetcher import MetaCampaignFetcherMixin

        mixin = object.__new__(MetaCampaignFetcherMixin)
        mixin.organization_id = None

        row1 = MagicMock(); row1.adset_id = "as-1"; row1.actions = None
        row2 = MagicMock(); row2.adset_id = "as-1"; row2.actions = None
        row3 = MagicMock(); row3.adset_id = "as-2"; row3.actions = None

        mock_q = MagicMock()
        mock_q.join.return_value = mock_q
        mock_q.filter.return_value = mock_q
        mock_q.all.return_value = [row1, row2, row3]
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        with patch.object(mixin, "_extract_leads_from_actions", side_effect=[5, 3, 2], create=True):
            result = mixin._batch_fetch_leads_by_adset(
                None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
            )

        assert result["as-1"] == 8
        assert result["as-2"] == 2

    def test_skips_rows_with_null_adset_id(self):
        from app.llm.fetchers.meta_campaign_fetcher import MetaCampaignFetcherMixin

        mixin = object.__new__(MetaCampaignFetcherMixin)
        mixin.organization_id = None

        row1 = MagicMock(); row1.adset_id = None; row1.actions = None       # skipped
        row2 = MagicMock(); row2.adset_id = "as-real"; row2.actions = None

        mock_q = MagicMock()
        mock_q.join.return_value = mock_q
        mock_q.filter.return_value = mock_q
        mock_q.all.return_value = [row1, row2]
        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        # Only the non-null row calls _extract_leads_from_actions.
        with patch.object(mixin, "_extract_leads_from_actions", return_value=7, create=True):
            result = mixin._batch_fetch_leads_by_adset(
                None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
            )

        assert result == {"as-real": 7}
        assert None not in result

    def test_returns_empty_dict_on_db_error(self):
        from app.llm.fetchers.meta_campaign_fetcher import MetaCampaignFetcherMixin

        mixin = object.__new__(MetaCampaignFetcherMixin)
        mixin.organization_id = None
        mixin.db = MagicMock()
        mixin.db.query.side_effect = RuntimeError("DB connection lost")

        result = mixin._batch_fetch_leads_by_adset(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )
        assert result == {}


# ---------------------------------------------------------------------------
# _fetch_adset_performance — integration with the batcher
# ---------------------------------------------------------------------------


def _make_adset_row(adset_id, spend=100.0, impressions=1000, clicks=50, reach=800):
    row = MagicMock()
    row.adset_id = adset_id
    row.name = f"adset-{adset_id}"
    row.campaign_id = "c-1"
    row.targeting = None
    row.optimization_goal = "CONVERSIONS"
    row.billing_event = "IMPRESSIONS"
    row.status = "ACTIVE"
    row.spend = spend
    row.impressions = impressions
    row.clicks = clicks
    row.reach = reach
    return row


class TestFetchAdsetPerformance:
    def _make_mixin(self, adset_rows, leads_map):
        from app.llm.fetchers.meta_campaign_fetcher import MetaCampaignFetcherMixin

        mixin = object.__new__(MetaCampaignFetcherMixin)
        mixin.organization_id = None
        mixin._summarize_targeting = MagicMock(return_value={})

        # Mock the query chain: db.query(...).join(...).join(...).filter(...)
        #   .group_by(...).filter(...).order_by(...).limit(...).all()
        mock_q = MagicMock()
        for attr in ("join", "filter", "group_by", "order_by", "limit"):
            getattr(mock_q, attr).return_value = mock_q
        mock_q.all.return_value = adset_rows

        mixin.db = MagicMock()
        mixin.db.query.return_value = mock_q

        mixin._batch_fetch_leads_by_adset = MagicMock(return_value=leads_map)
        return mixin

    def test_leads_and_cpl_included(self):
        rows = [_make_adset_row("as-1", spend=200.0)]
        leads_map = {"as-1": 4}
        mixin = self._make_mixin(rows, leads_map)

        result = mixin._fetch_adset_performance(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )

        assert len(result) == 1
        assert result[0]["adset_id"] == "as-1"
        assert result[0]["leads"] == 4
        assert result[0]["cpl"] == 50.0  # 200 / 4

    def test_cpl_none_when_no_leads(self):
        rows = [_make_adset_row("as-zero", spend=100.0)]
        mixin = self._make_mixin(rows, {})
        result = mixin._fetch_adset_performance(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )
        assert result[0]["leads"] == 0
        assert result[0]["cpl"] is None

    def test_batch_helper_called_once_with_same_args(self):
        rows = [_make_adset_row("as-1")]
        mixin = self._make_mixin(rows, {"as-1": 1})

        start = datetime(2026, 2, 1)
        end = datetime(2026, 3, 1)
        mixin._fetch_adset_performance(["acct-1"], ["c-1"], start, end)

        mixin._batch_fetch_leads_by_adset.assert_called_once_with(
            ["acct-1"], ["c-1"], start, end
        )

    def test_multiple_adsets_independent_lead_counts(self):
        rows = [
            _make_adset_row("as-a", spend=50.0),
            _make_adset_row("as-b", spend=100.0),
            _make_adset_row("as-c", spend=300.0),
        ]
        leads_map = {"as-a": 5, "as-b": 0, "as-c": 10}
        mixin = self._make_mixin(rows, leads_map)

        result = mixin._fetch_adset_performance(
            None, None, datetime(2026, 2, 1), datetime(2026, 3, 1)
        )

        as_a = next(r for r in result if r["adset_id"] == "as-a")
        as_b = next(r for r in result if r["adset_id"] == "as-b")
        as_c = next(r for r in result if r["adset_id"] == "as-c")

        assert as_a["leads"] == 5
        assert as_a["cpl"] == 10.0
        assert as_b["leads"] == 0
        assert as_b["cpl"] is None
        assert as_c["leads"] == 10
        assert as_c["cpl"] == 30.0
