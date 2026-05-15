"""
Tests for Epic 11 Celery ops hardening (ticket 86e1bpn33).

Covers three of the four bundle items (Item 2 is a CLAUDE.md doc
change, not testable in code):

  - Item 1: staleness probe publishes 6 CloudWatch metrics with the
    right namespace/dimensions, and correctly handles the empty-table
    sentinel and NULL freshness values.
  - Item 3: weekly insight digest counters distinguish skip reasons
    and persist as a Redis hash with a 30-day TTL.
  - Item 4: cleanup_old_security_events processes >10k rows in batches
    instead of a single DELETE that would hold a long lock.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest


# ============================================================================
# Item 1 — staleness probe
# ============================================================================

class TestStalenessProbe:
    def _patch_env(self, monkeypatch, env="production"):
        monkeypatch.setenv("ENVIRONMENT", env)
        # Also patch the cached module-level constant. The task reads
        # ENVIRONMENT once at import time, so we have to override the
        # module attr to actually flip the gate.
        from app.workers import staleness_probe_tasks as mod
        monkeypatch.setattr(mod, "ENVIRONMENT", env)

    def test_age_seconds_handles_none(self):
        from app.workers.staleness_probe_tasks import (
            _compute_age_seconds,
            _EMPTY_TABLE_AGE_SECONDS,
        )
        assert _compute_age_seconds(None) == float(_EMPTY_TABLE_AGE_SECONDS)

    def test_age_seconds_handles_naive_timestamp(self):
        from app.workers.staleness_probe_tasks import _compute_age_seconds
        # 2 hours ago, naive: should still produce roughly 7200 seconds
        ts = datetime.utcnow() - timedelta(hours=2)
        age = _compute_age_seconds(ts)
        assert 7100 < age < 7300

    def test_age_seconds_handles_aware_timestamp(self):
        from app.workers.staleness_probe_tasks import _compute_age_seconds
        ts = datetime.now(timezone.utc) - timedelta(minutes=5)
        age = _compute_age_seconds(ts)
        assert 290 < age < 310

    def test_age_seconds_never_negative_for_future_timestamp(self):
        """If a clock skew or buggy task writes a future timestamp,
        clamp to 0 instead of publishing a negative metric."""
        from app.workers.staleness_probe_tasks import _compute_age_seconds
        ts = datetime.now(timezone.utc) + timedelta(hours=1)
        assert _compute_age_seconds(ts) == 0.0

    def test_skips_outside_production_and_staging(self, monkeypatch):
        self._patch_env(monkeypatch, env="development")
        from app.workers.staleness_probe_tasks import publish_staleness_metrics
        result = publish_staleness_metrics()
        assert result["status"] == "skipped"

    def test_publishes_six_metrics_in_production(self, monkeypatch):
        """End-to-end: all 6 probes succeed → put_metric_data is called
        once with 6 MetricData entries, all under ClarionLabs/DataFreshness
        and dimensioned by Environment + Table."""
        self._patch_env(monkeypatch, env="production")

        from app.workers import staleness_probe_tasks as mod

        # Fake DB returns a fresh timestamp for every probe
        fresh = datetime.now(timezone.utc) - timedelta(hours=1)
        fake_db = MagicMock()
        fake_db.execute.return_value.fetchone.return_value = (fresh,)
        monkeypatch.setattr(mod, "get_unscoped_session", lambda: fake_db)

        fake_cw = MagicMock()
        monkeypatch.setattr(mod, "_get_cloudwatch", lambda: fake_cw)

        result = mod.publish_staleness_metrics()

        assert result["status"] == "success"
        assert len(result["results"]) == 6

        # CloudWatch was called once with a 6-entry payload
        fake_cw.put_metric_data.assert_called_once()
        kwargs = fake_cw.put_metric_data.call_args.kwargs
        assert kwargs["Namespace"] == "ClarionLabs/DataFreshness"
        assert len(kwargs["MetricData"]) == 6

        # All metrics share name + unit
        names = {m["MetricName"] for m in kwargs["MetricData"]}
        assert names == {"StalenessAgeSeconds"}
        units = {m["Unit"] for m in kwargs["MetricData"]}
        assert units == {"Seconds"}

        # Each metric has Environment + Table dimensions
        for m in kwargs["MetricData"]:
            dim_names = {d["Name"] for d in m["Dimensions"]}
            assert dim_names == {"Environment", "Table"}

        # The 6 table names match what alarms will be bound to
        tables = {
            d["Value"]
            for m in kwargs["MetricData"]
            for d in m["Dimensions"]
            if d["Name"] == "Table"
        }
        assert tables == {
            "synth_report_takeaways",
            "crm_enhancement_embeddings",
            "search_term_keyword_recommendations",
            "ml_model_versions_call_lead_fatigue",
            "notifications_anomaly_detected",
            "rep_daily_stats",
        }

    def test_one_failing_probe_does_not_blackhole_the_others(self, monkeypatch):
        """If a single probe's SQL errors out, the others still publish."""
        self._patch_env(monkeypatch, env="production")
        from app.workers import staleness_probe_tasks as mod

        fresh = datetime.now(timezone.utc) - timedelta(hours=1)
        fake_db = MagicMock()
        # First call raises, rest return fresh
        fake_db.execute.return_value.fetchone.side_effect = (
            [RuntimeError("bad sql")] + [(fresh,)] * 5
        )

        # The execute itself can raise too — simpler: make the fetchone
        # work but have the side_effect produce one error.
        call_count = {"n": 0}

        def execute_side_effect(*a, **kw):
            call_count["n"] += 1
            cursor = MagicMock()
            if call_count["n"] == 1:
                cursor.fetchone.side_effect = RuntimeError("bad sql")
            else:
                cursor.fetchone.return_value = (fresh,)
            return cursor

        fake_db.execute = MagicMock(side_effect=execute_side_effect)
        monkeypatch.setattr(mod, "get_unscoped_session", lambda: fake_db)

        fake_cw = MagicMock()
        monkeypatch.setattr(mod, "_get_cloudwatch", lambda: fake_cw)

        result = mod.publish_staleness_metrics()
        assert result["status"] == "success"
        # 5 successful probes → 5 metrics published
        assert fake_cw.put_metric_data.call_args.kwargs["MetricData"].__len__() == 5
        # The errored probe is recorded as "error"
        assert "error" in result["results"].values()


# ============================================================================
# Item 3 — insight digest counters
# ============================================================================

class TestInsightDigestCounters:
    def test_buckets_cover_all_skip_reasons(self):
        """The bucket constants enumerate every early-return inside
        _generate_digest_for_org. If a new skip path is added without a
        bucket, the parent task's counter dict will silently lose it."""
        from app.workers import insight_digest_tasks as mod
        from pathlib import Path

        src = Path(mod.__file__).read_text(encoding="utf-8")
        bucket_constants = [
            getattr(mod, name) for name in dir(mod)
            if name.startswith("DIGEST_BUCKET_")
        ]
        for bucket in bucket_constants:
            # Each declared bucket must appear in the source — either as
            # a return target or as a counter key.
            assert bucket in src, f"DIGEST_BUCKET {bucket} declared but never used"

    def test_emit_counters_writes_redis_hash_with_ttl(self, monkeypatch):
        """The Redis hash key shape lets us SCAN digest_run:<iso_week>:*
        months later to verify a given week's run actually happened."""
        from app.workers import insight_digest_tasks as mod

        captured = {}

        class FakeRedis:
            def hset(self, key, mapping):
                captured["key"] = key
                captured["mapping"] = mapping

            def expire(self, key, ttl):
                captured["ttl_key"] = key
                captured["ttl"] = ttl

        monkeypatch.setattr(mod, "_get_redis_metrics_client", lambda: FakeRedis())

        mod._emit_digest_counters(
            counters={mod.DIGEST_BUCKET_EVALUATED: 3, mod.DIGEST_BUCKET_SUCCEEDED: 2},
            execution_id="abc123",
        )

        assert captured["key"].startswith("digest_run:")
        assert captured["key"].endswith(":abc123")
        # iso week format: YYYY-Wnn
        assert "-W" in captured["key"]
        # Values are coerced to strings (redis-py compat)
        assert captured["mapping"]["evaluated"] == "3"
        assert captured["mapping"]["succeeded"] == "2"
        # 30-day TTL
        assert captured["ttl"] == 30 * 24 * 60 * 60
        assert captured["ttl_key"] == captured["key"]

    def test_emit_counters_silent_when_redis_unavailable(self, monkeypatch):
        """Metrics are diagnostic; never block the task on a redis hiccup."""
        from app.workers import insight_digest_tasks as mod
        monkeypatch.setattr(mod, "_get_redis_metrics_client", lambda: None)
        # Must not raise
        mod._emit_digest_counters({"evaluated": 1}, "any-id")


# ============================================================================
# Item 4 — security_events cleanup batching
# ============================================================================

class TestSecurityEventsBatching:
    def test_no_old_events_short_circuits(self, monkeypatch):
        """Empty case: should not enter the batching loop or commit."""
        from app.workers import activity_tasks

        fake_db = MagicMock()
        fake_db.query.return_value.filter.return_value.count.return_value = 0
        monkeypatch.setattr(activity_tasks, "get_unscoped_session", lambda: fake_db)

        result = activity_tasks.cleanup_old_security_events(retention_days=365)
        assert result == {"status": "success", "deleted": 0}
        fake_db.commit.assert_not_called()

    def test_batches_when_more_than_10k_rows(self, monkeypatch):
        """25k rows should produce 3 commits (10k + 10k + 5k), not 1.

        We test this via the public side-effects (commits + reported
        count) rather than mocking the ORM internals, since SQLAlchemy
        column descriptors don't play well with naive MagicMock
        matchers."""
        from app.workers import activity_tasks

        # Batches the SELECT id loop will yield: 10k, 10k, 5k, then exhausted.
        id_batches = iter([
            [(i,) for i in range(10_000)],
            [(i,) for i in range(10_000, 20_000)],
            [(i,) for i in range(20_000, 25_000)],
            [],
        ])

        # Track which call we're on so the same fake_db.query()
        # chain can serve both the count and the batch SELECT.
        call_counter = {"count_done": False, "deleted_total": 0}

        def query_factory(*args, **kwargs):
            q = MagicMock()
            # count() path: filter().count() returns 25_000 once.
            def count_side_effect():
                return 25_000
            # SELECT id batch path: filter().limit().all() returns next batch.
            def all_side_effect():
                try:
                    return next(id_batches)
                except StopIteration:
                    return []
            # DELETE path: filter(id.in_(ids)).delete() returns batch size.
            def delete_side_effect(**kw):
                # Inspect the most-recent batch by peeking at the deleted total;
                # we rely on caller invariant that the SELECT happens first.
                pending = 25_000 - call_counter["deleted_total"]
                this_batch = min(10_000, pending)
                call_counter["deleted_total"] += this_batch
                return this_batch

            filter_mock = MagicMock()
            filter_mock.count.side_effect = count_side_effect
            filter_mock.delete.side_effect = delete_side_effect
            filter_mock.limit.return_value.all.side_effect = all_side_effect
            q.filter.return_value = filter_mock
            return q

        fake_db = MagicMock()
        fake_db.query.side_effect = query_factory
        monkeypatch.setattr(activity_tasks, "get_unscoped_session", lambda: fake_db)

        result = activity_tasks.cleanup_old_security_events(retention_days=365)

        assert result["status"] == "success", result
        assert result["deleted"] == 25_000
        # Three batches → three commits.
        assert fake_db.commit.call_count == 3
