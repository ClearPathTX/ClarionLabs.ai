"""
Tests for meta_data_fetcher.py cache fixes — task 86e03knk1.

Covers three changes made in fix/meta-cache-miss-datetime-86e03knk1:

  1. include_media is now part of the cache key — media=True and media=False
     must not share a cache entry.

  2. .date() day-level truncation — two requests made seconds apart on the
     same UTC day produce the same cache key and the second gets a cache hit.

  3. UTC-aware fallback — when end_date=None, datetime.now(timezone.utc) is
     used instead of the old timezone-naive datetime.now(), so the fallback
     is consistent with every caller in meta_insights.py.

All tests are fully isolated: no real DB, no real Redis.
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-meta-cache-fix-86e03knk1-min32chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

import app.llm.fetch_cache as fc
from app.llm.fetch_cache import make_cache_key
from app.llm.meta_data_fetcher import MetaDataFetcher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_fetcher():
    """MetaDataFetcher with a fake DB and all private fetch methods stubbed."""
    fetcher = MetaDataFetcher(db=MagicMock())
    fetcher._fetch_account_summary = MagicMock(return_value=[])
    fetcher._fetch_campaign_performance = MagicMock(return_value=[])
    fetcher._fetch_adset_performance = MagicMock(return_value=[])
    fetcher._fetch_ad_performance = MagicMock(return_value=[])
    fetcher._fetch_daily_trends = MagicMock(return_value=[])
    fetcher._fetch_demographics = MagicMock(return_value=[])
    fetcher._fetch_creative_performance = MagicMock(return_value=[])
    fetcher._calculate_comprehensive_summary = MagicMock(return_value={})
    fetcher._get_data_freshness = MagicMock(return_value={})
    fetcher._get_available_sources = MagicMock(return_value={})
    return fetcher


def _call_fetcher(fetcher, **kwargs):
    """
    Call fetch_comprehensive_data with Redis disabled and DataBudget mocked.
    Returns the result dict.
    """
    with patch("app.llm.fetch_cache._get_redis", return_value=None):
        with patch("app.llm.meta_data_fetcher.DataBudget") as MockBudget:
            inst = MagicMock()
            inst.get_row_limit.return_value = 50
            inst.get_truncation_warnings.return_value = []
            MockBudget.for_query.return_value = inst
            return fetcher.fetch_comprehensive_data(**kwargs)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_fetch_cache():
    """Wipe L1 cache and reset counters before and after every test."""
    fc._l1.clear()
    fc._l1_hits = 0
    fc._l2_hits = 0
    fc._misses = 0
    yield
    fc._l1.clear()
    fc._l1_hits = 0
    fc._l2_hits = 0
    fc._misses = 0


# ---------------------------------------------------------------------------
# 1. include_media in cache key
# ---------------------------------------------------------------------------

class TestIncludeMediaCacheKey:
    """Fix: media=include_media added to make_cache_key call."""

    def test_media_true_and_false_produce_different_keys(self):
        base = dict(
            method_name="meta_comprehensive",
            account_ids=["acct1"],
            start_date=date(2026, 2, 10),
            end_date=date(2026, 3, 12),
            demographics=True,
            creatives=True,
        )
        key_no_media = make_cache_key(**base, media=False)
        key_with_media = make_cache_key(**base, media=True)
        assert key_no_media != key_with_media

    def test_media_flag_is_hashable(self):
        key = make_cache_key(
            "meta_comprehensive",
            account_ids=["acct1"],
            start_date=date(2026, 2, 10),
            end_date=date(2026, 3, 12),
            media=True,
        )
        assert hash(key) is not None  # must not raise

    def test_same_media_flag_produces_same_key(self):
        kwargs = dict(
            method_name="meta_comprehensive",
            account_ids=["acct1"],
            start_date=date(2026, 2, 10),
            end_date=date(2026, 3, 12),
            media=False,
        )
        assert make_cache_key(**kwargs) == make_cache_key(**kwargs)

    def test_media_false_does_not_hit_cache_populated_by_media_true(self):
        """
        include_media=True call populates its cache entry.
        include_media=False call must NOT get a hit from that entry.
        Both calls should reach the DB.
        """
        fetcher = _make_fetcher()
        today = datetime.now(timezone.utc)
        common = dict(
            account_ids=["acct1"],
            start_date=today - timedelta(days=30),
            end_date=today,
        )

        _call_fetcher(fetcher, **common, include_media=True)
        _call_fetcher(fetcher, **common, include_media=False)

        assert fetcher._fetch_campaign_performance.call_count == 2, (
            "include_media=False incorrectly got a cache hit from include_media=True entry"
        )

    def test_same_include_media_value_hits_cache_on_second_call(self):
        """Same include_media value → second call is a cache hit, DB not called again."""
        fetcher = _make_fetcher()
        today = datetime.now(timezone.utc)
        kwargs = dict(
            account_ids=["acct1"],
            start_date=today - timedelta(days=30),
            end_date=today,
            include_media=False,
        )

        _call_fetcher(fetcher, **kwargs)  # miss — populates cache
        _call_fetcher(fetcher, **kwargs)  # should hit

        assert fetcher._fetch_campaign_performance.call_count == 1, (
            "Cache miss on second call with identical include_media — key not stable"
        )


# ---------------------------------------------------------------------------
# 2. .date() day-level key stability
# ---------------------------------------------------------------------------

class TestIntraDayKeyStability:
    """Fix: .date() strips intra-day microseconds so same-day queries share a key."""

    def test_microsecond_difference_same_utc_day_same_key(self):
        """Two datetimes seconds apart on the same UTC day → same cache key."""
        t1 = datetime(2026, 3, 12, 14, 30, 25, 123456, tzinfo=timezone.utc)
        t2 = datetime(2026, 3, 12, 14, 30, 26, 999999, tzinfo=timezone.utc)

        k1 = make_cache_key("meta_comprehensive", start_date=t1.date(), end_date=t1.date(), media=False)
        k2 = make_cache_key("meta_comprehensive", start_date=t2.date(), end_date=t2.date(), media=False)
        assert k1 == k2

    def test_different_utc_dates_produce_different_keys(self):
        """Requests on different UTC dates must produce different cache keys."""
        d1 = date(2026, 3, 12)
        d2 = date(2026, 3, 13)
        k1 = make_cache_key("meta_comprehensive", end_date=d1, media=False)
        k2 = make_cache_key("meta_comprehensive", end_date=d2, media=False)
        assert k1 != k2

    def test_two_calls_same_day_second_is_cache_hit(self):
        """
        Simulate two requests on the same UTC day with microsecond-different
        end_date values.  The second call must be a cache hit (no extra DB query).
        """
        fetcher = _make_fetcher()
        base_date = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        t1 = base_date + timedelta(seconds=1)
        t2 = base_date + timedelta(seconds=2)

        _call_fetcher(fetcher, account_ids=["acct1"], start_date=t1 - timedelta(days=30), end_date=t1)
        _call_fetcher(fetcher, account_ids=["acct1"], start_date=t2 - timedelta(days=30), end_date=t2)

        assert fetcher._fetch_campaign_performance.call_count == 1, (
            "Second same-day call was a cache miss — .date() truncation may be broken"
        )


# ---------------------------------------------------------------------------
# 3. UTC-aware fallback (end_date=None)
# ---------------------------------------------------------------------------

class TestUTCFallback:
    """Fix: datetime.now(timezone.utc) used instead of naive datetime.now()."""

    def test_fallback_produces_stable_key_across_two_calls(self):
        """
        When end_date=None, both calls default to 'today UTC'.
        The second call must be a cache hit proving the key is day-stable.
        """
        fetcher = _make_fetcher()

        _call_fetcher(fetcher, account_ids=["acct1"])  # end_date=None → fallback
        _call_fetcher(fetcher, account_ids=["acct1"])  # same fallback → cache hit

        assert fetcher._fetch_campaign_performance.call_count == 1, (
            "Fallback with end_date=None produced different keys — UTC stabilisation broken"
        )

    def test_fallback_datetime_now_called_with_utc(self):
        """
        Patch datetime.now inside meta_data_fetcher and verify it is called
        with timezone.utc (not called with no arguments as the old code did).
        """
        fixed_utc = datetime(2026, 3, 12, 14, 0, 0, tzinfo=timezone.utc)

        with patch("app.llm.meta_data_fetcher.datetime") as mock_dt:
            # datetime(...) constructor still needs to work for other internal uses
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            mock_dt.now.return_value = fixed_utc

            fetcher = _make_fetcher()
            with patch("app.llm.fetch_cache._get_redis", return_value=None):
                with patch("app.llm.meta_data_fetcher.DataBudget") as MockBudget:
                    inst = MagicMock()
                    inst.get_row_limit.return_value = 50
                    inst.get_truncation_warnings.return_value = []
                    MockBudget.for_query.return_value = inst
                    fetcher.fetch_comprehensive_data()  # end_date=None triggers fallback

            mock_dt.now.assert_called_once_with(timezone.utc)

    def test_fallback_start_date_is_30_days_before_end(self):
        """
        When only end_date is provided, start_date defaults to 30 days earlier.
        Verify the date_range in the result reflects this.
        """
        fetcher = _make_fetcher()
        end = datetime(2026, 3, 12, 14, 0, 0, tzinfo=timezone.utc)
        result = _call_fetcher(fetcher, end_date=end)

        dr = result["date_range"]
        result_end = datetime.fromisoformat(dr["end"])
        result_start = datetime.fromisoformat(dr["start"])
        assert (result_end - result_start).days == 30
