"""
Tests for smart cache invalidation.

Covers:
  - app/llm/fetch_cache.py  — TTL cache with Redis dirty-flag invalidation
  - app/workers/meta_leads_sync_tasks.py — notify_data_written hook after sync

Isolation strategy:
  Each test resets all module-level state in fetch_cache so tests never leak
  into one another.  Redis is faked with fakeredis so no live Redis is needed.
"""

import time
import types
import unittest.mock as mock

import fakeredis
import pytest

import app.llm.fetch_cache as fc


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_fetch_cache():
    """Reset all module globals in fetch_cache before every test."""
    fc.cached_fetch.clear()
    fc._hits = 0
    fc._misses = 0
    fc._process_cache_epoch = 0.0
    fc._last_redis_check = 0.0
    yield
    fc.cached_fetch.clear()
    fc._hits = 0
    fc._misses = 0
    fc._process_cache_epoch = 0.0
    fc._last_redis_check = 0.0


@pytest.fixture
def fake_redis():
    """Return a fakeredis client that behaves like a real Redis client."""
    return fakeredis.FakeRedis(decode_responses=True)


# ---------------------------------------------------------------------------
# make_cache_key
# ---------------------------------------------------------------------------


class TestMakeCacheKey:
    def test_returns_tuple(self):
        key = fc.make_cache_key("google")
        assert isinstance(key, tuple)

    def test_hashable(self):
        key = fc.make_cache_key("google", campaign_ids=[1, 2], start_date="2024-01-01")
        assert hash(key) is not None

    def test_list_order_normalised(self):
        """Lists are sorted so [2, 1] and [1, 2] produce the same key."""
        key_a = fc.make_cache_key("google", campaign_ids=[1, 2])
        key_b = fc.make_cache_key("google", campaign_ids=[2, 1])
        assert key_a == key_b

    def test_different_method_names_differ(self):
        key_a = fc.make_cache_key("google")
        key_b = fc.make_cache_key("meta")
        assert key_a != key_b

    def test_different_date_ranges_differ(self):
        key_a = fc.make_cache_key("google", start_date="2024-01-01", end_date="2024-01-31")
        key_b = fc.make_cache_key("google", start_date="2024-02-01", end_date="2024-02-28")
        assert key_a != key_b

    def test_extra_kwargs_included(self):
        key_a = fc.make_cache_key("google", metrics_focus="conversions")
        key_b = fc.make_cache_key("google", metrics_focus="impressions")
        assert key_a != key_b

    def test_none_args_stable(self):
        key_a = fc.make_cache_key("google", campaign_ids=None)
        key_b = fc.make_cache_key("google")
        assert key_a == key_b


# ---------------------------------------------------------------------------
# cache_set / cache_get (no Redis)
# ---------------------------------------------------------------------------


class TestCacheSetGet:
    def _no_redis(self):
        return mock.patch("app.llm.fetch_cache._get_redis", return_value=None)

    def test_cache_miss_returns_none(self):
        with self._no_redis():
            result = fc.cache_get(("missing",))
        assert result is None

    def test_cache_hit_returns_value(self):
        with self._no_redis():
            key = ("k",)
            fc.cache_set(key, {"data": 42})
            result = fc.cache_get(key)
        assert result == {"data": 42}

    def test_miss_increments_misses(self):
        with self._no_redis():
            fc.cache_get(("x",))
        assert fc._misses == 1
        assert fc._hits == 0

    def test_hit_increments_hits(self):
        with self._no_redis():
            key = ("y",)
            fc.cache_set(key, "value")
            fc.cache_get(key)
        assert fc._hits == 1
        assert fc._misses == 0

    def test_multiple_keys_independent(self):
        with self._no_redis():
            fc.cache_set(("a",), 1)
            fc.cache_set(("b",), 2)
            assert fc.cache_get(("a",)) == 1
            assert fc.cache_get(("b",)) == 2


# ---------------------------------------------------------------------------
# clear_cache
# ---------------------------------------------------------------------------


class TestClearCache:
    def test_clears_all_entries(self):
        fc.cache_set(("k1",), "v1")
        fc.cache_set(("k2",), "v2")
        fc.clear_cache()
        assert len(fc.cached_fetch) == 0

    def test_resets_counters(self):
        fc._hits = 5
        fc._misses = 3
        fc.clear_cache()
        assert fc._hits == 0
        assert fc._misses == 0

    def test_stamps_process_cache_epoch(self):
        before = time.time()
        fc.clear_cache()
        after = time.time()
        assert before <= fc._process_cache_epoch <= after


# ---------------------------------------------------------------------------
# notify_data_written
# ---------------------------------------------------------------------------


class TestNotifyDataWritten:
    def test_writes_timestamp_to_redis(self, fake_redis):
        before = time.time()
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc.notify_data_written()
        after = time.time()

        raw = fake_redis.get(fc._REDIS_WRITE_KEY)
        assert raw is not None
        ts = float(raw)
        assert before <= ts <= after

    def test_silent_when_redis_unavailable(self):
        """Should not raise even when Redis is None."""
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            fc.notify_data_written()  # no exception

    def test_silent_when_redis_set_raises(self, fake_redis):
        fake_redis.set = mock.Mock(side_effect=Exception("boom"))
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc.notify_data_written()  # no exception


# ---------------------------------------------------------------------------
# _check_redis_invalidation
# ---------------------------------------------------------------------------


class TestCheckRedisInvalidation:
    def test_clears_cache_when_redis_timestamp_is_newer(self, fake_redis):
        fc.cache_set(("populated",), "data")
        fc._process_cache_epoch = 0.0  # cache is "old"

        # Write a timestamp in the future relative to epoch
        fake_redis.set(fc._REDIS_WRITE_KEY, str(time.time()))

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc._check_redis_invalidation()

        assert len(fc.cached_fetch) == 0

    def test_does_not_clear_when_timestamp_is_older(self, fake_redis):
        fc.cache_set(("populated",), "data")
        fc._process_cache_epoch = time.time() + 100  # far in the future

        fake_redis.set(fc._REDIS_WRITE_KEY, str(time.time()))

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc._check_redis_invalidation()

        assert len(fc.cached_fetch) == 1

    def test_rate_limited_within_interval(self, fake_redis):
        """Second call within _REDIS_CHECK_INTERVAL must skip Redis entirely."""
        fc._last_redis_check = time.time()  # just checked

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis) as mock_get:
            fc._check_redis_invalidation()
            mock_get.assert_not_called()

    def test_redis_called_after_interval_expires(self, fake_redis):
        fc._last_redis_check = 0.0  # force stale

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis) as mock_get:
            fc._check_redis_invalidation()
            mock_get.assert_called_once()

    def test_fail_open_when_redis_unavailable(self):
        fc.cache_set(("k",), "v")
        fc._process_cache_epoch = 0.0

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            fc._check_redis_invalidation()  # no exception

        # Cache must NOT be cleared — Redis unavailability is fail-open
        assert len(fc.cached_fetch) == 1

    def test_fail_open_when_redis_get_raises(self, fake_redis):
        fake_redis.get = mock.Mock(side_effect=Exception("network error"))
        fc.cache_set(("k",), "v")
        fc._process_cache_epoch = 0.0

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc._check_redis_invalidation()  # no exception

        assert len(fc.cached_fetch) == 1

    def test_no_key_in_redis_leaves_cache_intact(self, fake_redis):
        fc.cache_set(("k",), "v")
        # No key written to Redis

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc._check_redis_invalidation()

        assert len(fc.cached_fetch) == 1


# ---------------------------------------------------------------------------
# End-to-end: notify → cache_get detects signal and flushes
# ---------------------------------------------------------------------------


class TestEndToEnd:
    def test_notify_then_cache_get_flushes_stale_cache(self, fake_redis):
        """
        Simulate: Celery writes new data → notify_data_written() stamps Redis.
        FastAPI worker has stale cache → cache_get() detects signal → flushes.
        """
        # Prime the cache and set epoch to "before" the write
        fc.cache_set(("stale_key",), "stale_value")
        fc._process_cache_epoch = 0.0
        fc._last_redis_check = 0.0  # force immediate Redis check

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            # Celery side: new data arrived
            fc.notify_data_written()

            # FastAPI side: next cache_get triggers Redis check
            result = fc.cache_get(("stale_key",))

        # Cache was flushed — key is gone
        assert result is None
        assert len(fc.cached_fetch) == 0

    def test_second_notify_does_not_double_clear(self, fake_redis):
        """After clearing once, a second notify within 5s should not re-clear."""
        fc.cache_set(("k",), "v")
        fc._process_cache_epoch = 0.0
        fc._last_redis_check = 0.0

        with mock.patch("app.llm.fetch_cache._get_redis", return_value=fake_redis):
            fc.notify_data_written()
            fc.cache_get(("k",))  # triggers first clear, stamps _process_cache_epoch

            # Load fresh data into cache
            fc.cache_set(("k",), "fresh")
            fc._last_redis_check = 0.0  # force another Redis check

            # notify again — but now _process_cache_epoch >= last_write_ts, so no clear
            # (the write_ts is the same value from the first notify, epoch was bumped)
            result = fc.cache_get(("k",))

        # Fresh entry survives because the epoch is now newer than last write_ts
        assert result == "fresh"


# ---------------------------------------------------------------------------
# meta_leads_sync_tasks — notify_data_written hook
# ---------------------------------------------------------------------------


class TestMetaLeadsSyncTasks:
    """
    Unit tests for the sync_meta_leads Celery task.

    Uses task.apply() (Celery eager execution) to run the task in-process
    without needing a broker or worker.  apply() returns an EagerResult whose
    .result holds the return value on success and re-raises on failure.
    """

    def _patch_requests_post(self, status_code=200, json_data=None):
        json_data = json_data or {"total_synced": 5, "total_duplicates_skipped": 2, "total_errors": 0}
        response = mock.Mock()
        response.status_code = status_code
        response.json.return_value = json_data
        response.text = ""
        return mock.patch("app.workers.meta_leads_sync_tasks.requests.post", return_value=response)

    def test_notify_called_when_synced_gt_zero(self):
        with self._patch_requests_post(json_data={"total_synced": 3, "total_duplicates_skipped": 0, "total_errors": 0}):
            with mock.patch("app.workers.meta_leads_sync_tasks._get_redis", return_value=None):
                with mock.patch("app.llm.fetch_cache.notify_data_written") as mock_notify:
                    from app.workers.meta_leads_sync_tasks import sync_meta_leads
                    sync_meta_leads.apply(kwargs={"days_back": 3})

        mock_notify.assert_called_once()

    def test_notify_not_called_when_synced_is_zero(self):
        with self._patch_requests_post(json_data={"total_synced": 0, "total_duplicates_skipped": 10, "total_errors": 0}):
            with mock.patch("app.workers.meta_leads_sync_tasks._get_redis", return_value=None):
                with mock.patch("app.llm.fetch_cache.notify_data_written") as mock_notify:
                    from app.workers.meta_leads_sync_tasks import sync_meta_leads
                    sync_meta_leads.apply(kwargs={"days_back": 3})

        mock_notify.assert_not_called()

    def test_task_succeeds_even_if_notify_raises(self):
        """notify_data_written failure must be non-fatal — task returns success."""
        with self._patch_requests_post(json_data={"total_synced": 5, "total_duplicates_skipped": 0, "total_errors": 0}):
            with mock.patch("app.workers.meta_leads_sync_tasks._get_redis", return_value=None):
                with mock.patch(
                    "app.llm.fetch_cache.notify_data_written",
                    side_effect=RuntimeError("Redis is down"),
                ):
                    from app.workers.meta_leads_sync_tasks import sync_meta_leads
                    eager = sync_meta_leads.apply(kwargs={"days_back": 3})

        assert eager.successful()
        assert eager.result["status"] == "success"
        assert eager.result["synced"] == 5

    def test_task_returns_correct_counts(self):
        with self._patch_requests_post(
            json_data={"total_synced": 7, "total_duplicates_skipped": 3, "total_errors": 1}
        ):
            with mock.patch("app.workers.meta_leads_sync_tasks._get_redis", return_value=None):
                with mock.patch("app.llm.fetch_cache.notify_data_written"):
                    from app.workers.meta_leads_sync_tasks import sync_meta_leads
                    eager = sync_meta_leads.apply(kwargs={"days_back": 3})

        assert eager.result == {"status": "success", "synced": 7, "duplicates": 3, "errors": 1}

    def test_http_error_triggers_retry_and_ultimately_fails(self):
        """
        A non-200 HTTP response causes task.retry(); after max_retries the task
        fails.  With eager execution, apply() returns a failed EagerResult.
        """
        with self._patch_requests_post(status_code=502):
            with mock.patch("app.workers.meta_leads_sync_tasks._get_redis", return_value=None):
                from app.workers.meta_leads_sync_tasks import sync_meta_leads
                eager = sync_meta_leads.apply(kwargs={"days_back": 3})

        assert eager.failed()


# ---------------------------------------------------------------------------
# Thread-safety: counter correctness under concurrency (task 86e03kyry)
# ---------------------------------------------------------------------------


class TestCounterThreadSafety:
    """
    Verify that _hits and _misses are accurate under concurrent access.

    Strategy: spawn N threads each calling cache_get() CALLS_PER_THREAD times.
    Half the threads look up a key that exists (hits), half look up a key that
    doesn't (misses).  After all threads join, the counters must sum exactly
    to N * CALLS_PER_THREAD with zero lost increments.
    """

    THREADS = 20
    CALLS_PER_THREAD = 500

    def _run_threads(self, target, n=None):
        import threading as _threading
        n = n or self.THREADS
        threads = [_threading.Thread(target=target) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    def test_total_counts_exact_under_concurrent_hits(self):
        """All threads hit the same cached key — _hits must equal total calls."""
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            key = ("thread_hit_key",)
            fc.cache_set(key, {"result": "data"})

            def worker():
                for _ in range(self.CALLS_PER_THREAD):
                    fc.cache_get(key)

            self._run_threads(worker)

        expected = self.THREADS * self.CALLS_PER_THREAD
        assert fc._hits == expected, f"Expected {expected} hits, got {fc._hits} (lost {expected - fc._hits})"
        assert fc._misses == 0

    def test_total_counts_exact_under_concurrent_misses(self):
        """All threads miss — _misses must equal total calls."""
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            def worker():
                for _ in range(self.CALLS_PER_THREAD):
                    fc.cache_get(("nonexistent",))

            self._run_threads(worker)

        expected = self.THREADS * self.CALLS_PER_THREAD
        assert fc._misses == expected, f"Expected {expected} misses, got {fc._misses} (lost {expected - fc._misses})"
        assert fc._hits == 0

    def test_hits_plus_misses_equals_total_calls_mixed(self):
        """Half threads hit, half miss — hits + misses must equal total calls."""
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            hit_key = ("exists",)
            miss_key = ("missing",)
            fc.cache_set(hit_key, "value")

            def hit_worker():
                for _ in range(self.CALLS_PER_THREAD):
                    fc.cache_get(hit_key)

            def miss_worker():
                for _ in range(self.CALLS_PER_THREAD):
                    fc.cache_get(miss_key)

            import threading as _threading
            half = self.THREADS // 2
            threads = (
                [_threading.Thread(target=hit_worker) for _ in range(half)] +
                [_threading.Thread(target=miss_worker) for _ in range(half)]
            )
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        total_calls = self.THREADS * self.CALLS_PER_THREAD
        actual_total = fc._hits + fc._misses
        assert actual_total == total_calls, (
            f"hits({fc._hits}) + misses({fc._misses}) = {actual_total}, "
            f"expected {total_calls} — lost {total_calls - actual_total} increments"
        )

    def test_clear_cache_resets_counters_atomically(self):
        """
        Threads increment counters while another thread calls clear_cache().
        After everything settles, counters must be >= 0 and internally consistent
        (never negative, never corrupted to a non-integer).
        """
        with mock.patch("app.llm.fetch_cache._get_redis", return_value=None):
            key = ("k",)
            fc.cache_set(key, "v")

            import threading as _threading

            def reader():
                for _ in range(self.CALLS_PER_THREAD):
                    fc.cache_get(key)

            def clearer():
                for _ in range(10):
                    fc.clear_cache()
                    fc.cache_set(key, "v")  # repopulate so readers keep hitting

            threads = [_threading.Thread(target=reader) for _ in range(self.THREADS)]
            threads.append(_threading.Thread(target=clearer))
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        # Counters must be valid non-negative integers — no corruption
        assert isinstance(fc._hits, int) and fc._hits >= 0
        assert isinstance(fc._misses, int) and fc._misses >= 0
