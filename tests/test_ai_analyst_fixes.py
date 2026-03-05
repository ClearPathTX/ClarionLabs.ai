"""
Tests for AI Analyst performance and cache fixes.

Covers the four changes made on branch fix/ai-analyst-perf-and-cache-fixes:

  1. data_fetcher.py (86e03kcp6) — CPA metric now maps to campaign_performance
     so spend is available when answering "what's the CPA?" questions.

  2. conversation_context.py (86e03k902) — _word_boundary_match uses an
     LRU-cached pattern compiler instead of an unbounded module-level dict.

  3. google_insights.py (86e03k90h) — Insurance and funnel optional fetches
     are gathered with asyncio.gather(return_exceptions=True) instead of
     sequential awaits; _to_dt helper moved to module level.

  4. fetch_cache.py (86e03k8zu) — Two-tier L1 (in-process TTLCache) + L2
     (Redis) cache with a sentinel to prevent repeated reconnect attempts
     on Redis failure.
"""

import asyncio
import os
import pickle
import sys
import types
import unittest.mock as mock

# ---------------------------------------------------------------------------
# Stub optional packages not installed in the test environment.
# Must happen BEFORE any app imports that transitively pull them in.
# ---------------------------------------------------------------------------
_OPTIONAL_STUBS = [
    "prometheus_client",
    "opentelemetry",
    "opentelemetry.context",
    "opentelemetry.trace",
    "opentelemetry.sdk",
    "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export",
    "opentelemetry.sdk.resources",
    "opentelemetry.exporter",
    "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto",
    "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation",
    "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _stub_name in _OPTIONAL_STUBS:
    if _stub_name not in sys.modules:
        sys.modules[_stub_name] = mock.MagicMock()

# Env vars required before config is imported
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-fixes-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "test_db")

import pytest  # noqa: E402


# ===========================================================================
# Fix 1 — CPA metric maps to campaign_performance (86e03kcp6)
# ===========================================================================

class TestCPAMetricRouting:
    """_determine_tables_needed must include campaign_performance for 'cpa' queries."""

    def _tables_for(self, metrics):
        """Invoke _determine_tables_needed without a real DB session."""
        with mock.patch("app.llm.data_fetcher.EnhancedDataFetcher.__init__", return_value=None):
            from app.llm.data_fetcher import EnhancedDataFetcher
            fetcher = EnhancedDataFetcher.__new__(EnhancedDataFetcher)
            return fetcher._determine_tables_needed(metrics)

    def test_cpa_includes_campaign_performance(self):
        tables = self._tables_for(["cpa"])
        assert "campaign_performance" in tables, (
            "'campaign_performance' must be in CPA tables so Claude receives spend data"
        )

    def test_cpa_includes_admit_attribution(self):
        assert "admit_attribution" in self._tables_for(["cpa"])

    def test_cpa_includes_crm_data(self):
        assert "crm_data" in self._tables_for(["cpa"])

    def test_cpa_does_not_include_google_ads_data(self):
        """google_ads_data uses approximate spend (avg_cpc × clicks) — excluded for CPA."""
        assert "google_ads_data" not in self._tables_for(["cpa"])

    def test_ad_groups_still_includes_google_ads_data(self):
        """google_ads_data is only allowed for the ad-group drill-down metric."""
        assert "google_ads_data" in self._tables_for(["ad_groups"])

    def test_default_empty_metrics_excludes_google_ads_data(self):
        """Default (no metrics) must not include google_ads_data."""
        tables = self._tables_for([])
        assert "google_ads_data" not in tables
        assert "campaign_performance" in tables

    def test_cost_metric_uses_campaign_performance(self):
        tables = self._tables_for(["cost"])
        assert "campaign_performance" in tables
        assert "google_ads_data" not in tables

    def test_roas_metric_uses_campaign_performance(self):
        assert "campaign_performance" in self._tables_for(["roas"])


# ===========================================================================
# Fix 2 — LRU-cached word boundary pattern compiler (86e03k902)
# ===========================================================================

class TestWordBoundaryLRUCache:
    """_compile_word_boundary_pattern is bounded via functools.lru_cache(maxsize=512)."""

    def setup_method(self):
        from app.llm.conversation_context import _compile_word_boundary_pattern
        _compile_word_boundary_pattern.cache_clear()

    def test_same_compiled_object_returned_on_second_call(self):
        from app.llm.conversation_context import _compile_word_boundary_pattern
        pat1 = _compile_word_boundary_pattern("keyword")
        pat2 = _compile_word_boundary_pattern("keyword")
        assert pat1 is pat2, "LRU cache must return the same compiled Pattern object"

    def test_different_keywords_produce_different_pattern_objects(self):
        from app.llm.conversation_context import _compile_word_boundary_pattern
        assert _compile_word_boundary_pattern("alpha") is not _compile_word_boundary_pattern("beta")

    def test_cache_maxsize_is_512(self):
        from app.llm.conversation_context import _compile_word_boundary_pattern
        assert _compile_word_boundary_pattern.cache_info().maxsize == 512

    def test_second_call_registers_as_cache_hit(self):
        from app.llm.conversation_context import _compile_word_boundary_pattern
        _compile_word_boundary_pattern("rehab")
        _compile_word_boundary_pattern("rehab")
        assert _compile_word_boundary_pattern.cache_info().hits >= 1

    def test_no_false_positive_substring_match(self):
        """The fix prevents 'it' from matching 'Twitter', 'high' from 'highlight'."""
        from app.llm.conversation_context import _word_boundary_match
        assert not _word_boundary_match("it", "Twitter")
        assert not _word_boundary_match("high", "highlight")
        assert not _word_boundary_match("ad", "admin")
        assert not _word_boundary_match("rep", "represent")

    def test_true_word_boundary_matches(self):
        from app.llm.conversation_context import _word_boundary_match
        assert _word_boundary_match("it", "it is what it is")
        assert _word_boundary_match("ad", "the ad performed well")
        assert _word_boundary_match("rep", "the rep answered the call")

    def test_multi_word_keyword_matches_literally(self):
        """Multi-word keywords bypass \\b and use case-insensitive literal match."""
        from app.llm.conversation_context import _word_boundary_match
        assert _word_boundary_match("drug rehab", "best drug rehab near me")
        assert _word_boundary_match("Drug Rehab", "best drug rehab near me")

    def test_cache_cleared_between_test_methods(self):
        """setup_method cache_clear() ensures each test starts with zero hits."""
        from app.llm.conversation_context import _compile_word_boundary_pattern
        info = _compile_word_boundary_pattern.cache_info()
        assert info.hits == 0 and info.currsize == 0


# ===========================================================================
# Fix 3 — module-level _to_dt + asyncio.gather (86e03k90h)
# ===========================================================================

class TestToDatetimeHelper:
    """_to_dt is at module level (was previously defined inside generate_smart_insight)."""

    def test_to_dt_is_importable_at_module_level(self):
        """If _to_dt were still inside the function this import would raise NameError."""
        from app.llm.google_insights import _to_dt
        assert callable(_to_dt)

    def test_date_is_converted_to_midnight_datetime(self):
        from datetime import date, datetime
        from app.llm.google_insights import _to_dt
        d = date(2026, 3, 1)
        result = _to_dt(d)
        assert isinstance(result, datetime)
        assert result.year == 2026
        assert result.month == 3
        assert result.day == 1
        assert result.hour == 0 and result.minute == 0 and result.second == 0

    def test_none_or_non_date_is_returned_as_is(self):
        """Non-date values (e.g. None, already-datetime) are not wrapped."""
        from app.llm.google_insights import _to_dt
        # None passes through (not isinstance(None, date) → returns None)
        assert _to_dt(None) is None


class TestAsyncGatherExceptionHandling:
    """asyncio.gather(return_exceptions=True) silences individual fetch failures."""

    def test_exception_is_returned_not_raised(self):
        """A failing coroutine inside gather returns an Exception, not a crash."""
        async def fail():
            raise RuntimeError("DB error")

        async def succeed():
            return {"data": "ok"}

        async def _run():
            return await asyncio.gather(fail(), succeed(), return_exceptions=True)

        results = asyncio.get_event_loop().run_until_complete(_run())
        assert isinstance(results[0], RuntimeError)
        assert results[1] == {"data": "ok"}

    def test_all_tasks_run_even_when_one_fails(self):
        """gather(return_exceptions=True) runs all tasks to completion."""
        calls = []

        async def task_a():
            calls.append("a")
            raise ValueError("a failed")

        async def task_b():
            calls.append("b")
            return "b_result"

        async def _run():
            results = await asyncio.gather(task_a(), task_b(), return_exceptions=True)
            return results

        results = asyncio.get_event_loop().run_until_complete(_run())
        assert "a" in calls
        assert "b" in calls
        assert isinstance(results[0], ValueError)
        assert results[1] == "b_result"

    def test_gather_with_both_insurance_and_funnel_triggers(self):
        """When both insurance and funnel terms appear, both fetches are gathered."""
        insurance_called = []
        funnel_called = []

        async def fake_insurance(**kw):
            insurance_called.append(True)
            return [{"plan": "Aetna"}]

        async def fake_funnel(**kw):
            funnel_called.append(True)
            return [{"stage": "lead"}]

        async def _run():
            query_lower = "show me insurance coverage and the full funnel attribution"
            ins_terms = {"insurance", "coverage"}
            funnel_terms = {"funnel", "full funnel", "attribution"}
            tasks, labels = [], []

            if any(t in query_lower for t in ins_terms):
                tasks.append(fake_insurance(campaign_ids=[1]))
                labels.append("insurance")
            if any(t in query_lower for t in funnel_terms):
                tasks.append(fake_funnel(campaign_ids=[1]))
                labels.append("funnel")

            data = {}
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for label, result in zip(labels, results):
                if not isinstance(result, Exception) and result:
                    data[label] = result
            return data

        data = asyncio.get_event_loop().run_until_complete(_run())
        assert insurance_called, "insurance fetch was not called"
        assert funnel_called, "funnel fetch was not called"
        assert "insurance" in data
        assert "funnel" in data

    def test_exception_in_gather_leaves_data_empty(self):
        """A failed fetch inside gather doesn't raise — the data key is simply absent."""
        async def boom():
            raise RuntimeError("network error")

        async def _run():
            data = {}
            results = await asyncio.gather(boom(), return_exceptions=True)
            for label, result in zip(["insurance"], results):
                if isinstance(result, Exception):
                    pass  # swallowed — matches the pattern in google_insights.py
                elif label == "insurance" and result:
                    data["insurance_by_campaign"] = result
            return data

        data = asyncio.get_event_loop().run_until_complete(_run())
        assert "insurance_by_campaign" not in data


# ===========================================================================
# Fix 4 — L1 + L2 Redis cache with sentinel (86e03k8zu)
# ===========================================================================

@pytest.fixture()
def reset_fetch_cache_state():
    """Reset all module-level state in fetch_cache before and after each test."""
    import app.llm.fetch_cache as fc
    original_pool = fc._redis_pool
    fc._l1.clear()
    fc._l1_hits = 0
    fc._l2_hits = 0
    fc._misses = 0
    fc._process_cache_epoch = 0.0
    fc._last_redis_check = 0.0
    fc._redis_pool = None
    yield
    fc._l1.clear()
    fc._l1_hits = 0
    fc._l2_hits = 0
    fc._misses = 0
    fc._redis_pool = original_pool


class TestFetchCacheL1:
    """L1 in-process TTLCache hit/miss behaviour (Redis disabled)."""

    def test_l1_cache_hit_returns_stored_value(self, reset_fetch_cache_state):
        import app.llm.fetch_cache as fc
        key = fc.make_cache_key("google", campaign_ids=[1])
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            fc.cache_set(key, {"spend": 100.0})
            result = fc.cache_get(key)
        assert result == {"spend": 100.0}
        assert fc._l1_hits == 1
        assert fc._misses == 0

    def test_l1_cache_miss_returns_none(self, reset_fetch_cache_state):
        import app.llm.fetch_cache as fc
        key = fc.make_cache_key("google", campaign_ids=[99])
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            result = fc.cache_get(key)
        assert result is None
        assert fc._misses == 1
        assert fc._l1_hits == 0

    def test_clear_cache_flushes_l1(self, reset_fetch_cache_state):
        import app.llm.fetch_cache as fc
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            fc.cache_set(("a",), 1)
            fc.cache_set(("b",), 2)
        assert len(fc._l1) == 2
        fc.clear_cache()
        assert len(fc._l1) == 0

    def test_cache_stats_includes_l1_and_l2_keys(self, reset_fetch_cache_state):
        import app.llm.fetch_cache as fc
        with mock.patch("app.llm.fetch_cache._get_redis_pool", return_value=None):
            stats = fc.cache_stats()
        assert "l1_hits" in stats
        assert "l2_hits" in stats
        assert "misses" in stats
        assert "l1_size" in stats
        assert stats["redis_available"] is False


class TestFetchCacheL2Redis:
    """L2 Redis tier: L2 hit warms L1, cache_set writes to both tiers."""

    def test_l2_hit_is_returned_and_warms_l1(self, reset_fetch_cache_state):
        """A value in Redis must be returned on L1 miss and then cached in L1."""
        import app.llm.fetch_cache as fc
        import fakeredis

        fake_r = fakeredis.FakeRedis(decode_responses=False)
        key = fc.make_cache_key("google", campaign_ids=[42])
        payload = {"spend": 999.99, "conversions": 3}

        # Simulate another ECS worker writing to Redis (L1 is empty)
        fake_r.set(fc._redis_key(key), pickle.dumps(payload))

        # First call: L1 miss → L2 hit
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_r):
            result = fc.cache_get(key)

        assert result == payload
        assert fc._l2_hits == 1
        assert fc._l1_hits == 0

        # Second call: L1 is now warm
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_r):
            result2 = fc.cache_get(key)

        assert result2 == payload
        assert fc._l1_hits == 1

    def test_cache_set_calls_redis_setex_with_pickled_value(self, reset_fetch_cache_state):
        """cache_set must serialise the value and call Redis setex with correct TTL."""
        import app.llm.fetch_cache as fc
        mock_redis = mock.MagicMock()
        key = fc.make_cache_key("google", campaign_ids=[7])
        value = {"total": 42, "conversions": 3}

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=mock_redis):
            fc.cache_set(key, value)

        mock_redis.setex.assert_called_once()
        _rkey, ttl, raw = mock_redis.setex.call_args[0]
        assert ttl == fc._CACHE_TTL, "setex TTL must match _CACHE_TTL"
        assert pickle.loads(raw) == value, "stored bytes must deserialise back to original value"

    def test_l2_failure_is_non_fatal_on_get(self, reset_fetch_cache_state):
        """If Redis raises during get, cache_get must return None, not raise."""
        import app.llm.fetch_cache as fc
        broken_redis = mock.MagicMock()
        broken_redis.get.side_effect = Exception("connection reset")
        key = fc.make_cache_key("google", campaign_ids=[5])

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=broken_redis):
            result = fc.cache_get(key)  # must not raise

        assert result is None

    def test_l2_failure_is_non_fatal_on_set(self, reset_fetch_cache_state):
        """If Redis raises during set, cache_set must not raise."""
        import app.llm.fetch_cache as fc
        broken_redis = mock.MagicMock()
        broken_redis.setex.side_effect = Exception("write timeout")
        key = fc.make_cache_key("google", campaign_ids=[6])

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=broken_redis):
            fc.cache_set(key, {"data": "x"})  # must not raise

        # L1 must still be written even though L2 failed
        assert fc._l1.get(key) == {"data": "x"}


class TestFetchCacheSentinel:
    """_REDIS_UNAVAILABLE sentinel must prevent repeated ConnectionPool creation on failure."""

    def test_sentinel_value_is_distinct_from_none(self):
        """_REDIS_UNAVAILABLE must be a non-None sentinel object."""
        import app.llm.fetch_cache as fc
        assert fc._REDIS_UNAVAILABLE is not None

    def test_sentinel_stops_reconnect_after_first_failure(self, reset_fetch_cache_state):
        """After a failed Redis connection attempt, _redis_pool is set to the sentinel
        so subsequent calls return None immediately without retrying."""
        import app.llm.fetch_cache as fc
        create_count = 0

        def fail(*args, **kwargs):
            nonlocal create_count
            create_count += 1
            raise ConnectionError("Redis unreachable")

        # _redis_pool is None (fixture reset it)
        with mock.patch("redis.ConnectionPool.from_url", side_effect=fail):
            pool1 = fc._get_redis_pool()   # tries → fails → sets sentinel
            pool2 = fc._get_redis_pool()   # fast path: sentinel → None
            pool3 = fc._get_redis_pool()   # fast path: sentinel → None

        assert pool1 is None
        assert pool2 is None
        assert pool3 is None
        assert create_count == 1, (
            f"ConnectionPool.from_url called {create_count} times — "
            "sentinel must prevent retries after the first failure"
        )

    def test_pool_is_set_to_sentinel_after_failure(self, reset_fetch_cache_state):
        """Verify _redis_pool is the sentinel object after a failed connect."""
        import app.llm.fetch_cache as fc

        with mock.patch("redis.ConnectionPool.from_url", side_effect=ConnectionError("down")):
            fc._get_redis_pool()

        assert fc._redis_pool is fc._REDIS_UNAVAILABLE

    def test_cache_get_with_sentinel_pool_returns_none_not_raises(self, reset_fetch_cache_state):
        """cache_get must never raise even when Redis pool is the unavailable sentinel."""
        import app.llm.fetch_cache as fc
        fc._redis_pool = fc._REDIS_UNAVAILABLE  # simulate prior connection failure
        key = fc.make_cache_key("google", campaign_ids=[1])

        result = fc.cache_get(key)
        assert result is None  # miss, but no exception raised

    def test_cache_set_with_sentinel_pool_still_writes_l1(self, reset_fetch_cache_state):
        """Even with Redis unavailable, L1 must still be populated."""
        import app.llm.fetch_cache as fc
        fc._redis_pool = fc._REDIS_UNAVAILABLE
        key = fc.make_cache_key("google", campaign_ids=[2])

        fc.cache_set(key, {"result": "data"})  # must not raise
        assert fc._l1.get(key) == {"result": "data"}
