"""
Tests for the knowledge-panel composite endpoint helpers.

Phase 4 Track C surfaces three sections in the analyst right rail via
`GET /api/v1/projects/{id}/knowledge-panel`. These tests exercise the
pure helper logic (status bucketing + recurring-topic JSON parsing) so
the endpoint behaves predictably even when:

- Track B's `project_memory` table doesn't exist yet
- A connection has never synced
- Multiple accounts exist for one source and a subset are healthy
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

# Ensure project root is on sys.path
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Stub optional packages — mirrors test_analyst_grounding.py
_STUBS = [
    "prometheus_client",
    "opentelemetry", "opentelemetry.context", "opentelemetry.trace",
    "opentelemetry.sdk", "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export", "opentelemetry.sdk.resources",
    "opentelemetry.exporter", "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto", "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation", "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _s in _STUBS:
    if _s not in sys.modules:
        sys.modules[_s] = MagicMock()

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-knowledge-panel-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.routes.projects_api import (
    _aggregate_source_status,
    _bucket_account_health,
    _bucket_oauth_health,
    _load_recurring_topics,
    KNOWLEDGE_PANEL_SOURCES,
)


class TestBucketAccountHealth:
    """Mirrors the connection_health_tasks rubric, collapsed to 3 buckets."""

    def test_inactive_account_is_disconnected(self):
        assert (
            _bucket_account_health(
                is_active=False,
                sync_enabled=True,
                consecutive_failures=0,
                last_sync_at=datetime.utcnow(),
            )
            == "disconnected"
        )

    def test_sync_disabled_is_disconnected(self):
        assert (
            _bucket_account_health(
                is_active=True,
                sync_enabled=False,
                consecutive_failures=0,
                last_sync_at=datetime.utcnow(),
            )
            == "disconnected"
        )

    def test_three_failures_is_disconnected(self):
        assert (
            _bucket_account_health(
                is_active=True,
                sync_enabled=True,
                consecutive_failures=3,
                last_sync_at=datetime.utcnow(),
            )
            == "disconnected"
        )

    def test_no_last_sync_is_stale(self):
        assert (
            _bucket_account_health(
                is_active=True,
                sync_enabled=True,
                consecutive_failures=0,
                last_sync_at=None,
            )
            == "stale"
        )

    def test_old_last_sync_is_stale(self):
        old = datetime.utcnow() - timedelta(hours=72)
        assert (
            _bucket_account_health(
                is_active=True,
                sync_enabled=True,
                consecutive_failures=0,
                last_sync_at=old,
            )
            == "stale"
        )

    def test_recent_sync_is_connected(self):
        recent = datetime.utcnow() - timedelta(hours=2)
        assert (
            _bucket_account_health(
                is_active=True,
                sync_enabled=True,
                consecutive_failures=0,
                last_sync_at=recent,
            )
            == "connected"
        )

    def test_one_or_two_failures_with_recent_sync_still_connected(self):
        """The frontend rail collapses 'warning' into 'connected' — the old
        rail's warning state was about 1-2 failures with healthy data, which
        we treat as still functional. Aligns with the simple 3-bucket UX."""
        recent = datetime.utcnow() - timedelta(hours=2)
        assert (
            _bucket_account_health(
                is_active=True,
                sync_enabled=True,
                consecutive_failures=2,
                last_sync_at=recent,
            )
            == "connected"
        )


class TestBucketOAuthHealth:
    """OAuth-only services (CTM, Salesforce) — no per-account sync timestamps."""

    def _conn(self, **kwargs) -> MagicMock:
        defaults = {
            "is_connected": True,
            "is_healthy": True,
            "last_health_check": datetime.utcnow(),
        }
        defaults.update(kwargs)
        return MagicMock(**defaults)

    def test_not_connected_is_disconnected(self):
        assert _bucket_oauth_health(self._conn(is_connected=False)) == "disconnected"

    def test_unhealthy_is_disconnected(self):
        assert _bucket_oauth_health(self._conn(is_healthy=False)) == "disconnected"

    def test_no_health_check_is_stale(self):
        assert _bucket_oauth_health(self._conn(last_health_check=None)) == "stale"

    def test_old_health_check_is_stale(self):
        old = datetime.utcnow() - timedelta(hours=72)
        assert _bucket_oauth_health(self._conn(last_health_check=old)) == "stale"

    def test_recent_check_is_connected(self):
        recent = datetime.utcnow() - timedelta(hours=2)
        assert _bucket_oauth_health(self._conn(last_health_check=recent)) == "connected"


class TestAggregateSourceStatus:
    """Multi-account orgs surface the healthiest status per source — if any
    account is connected, the source is connected."""

    def test_no_accounts_is_disconnected(self):
        assert _aggregate_source_status([], any_present=False) == "disconnected"

    def test_any_connected_wins(self):
        assert (
            _aggregate_source_status(
                ["disconnected", "stale", "connected"], any_present=True
            )
            == "connected"
        )

    def test_stale_beats_disconnected(self):
        assert (
            _aggregate_source_status(
                ["disconnected", "stale"], any_present=True
            )
            == "stale"
        )

    def test_all_disconnected(self):
        assert (
            _aggregate_source_status(
                ["disconnected", "disconnected"], any_present=True
            )
            == "disconnected"
        )


class TestKnowledgePanelSources:
    """The frontend depends on a stable order of source keys."""

    def test_expected_sources_present(self):
        assert "google_ads" in KNOWLEDGE_PANEL_SOURCES
        assert "meta_ads" in KNOWLEDGE_PANEL_SOURCES
        assert "salesforce" in KNOWLEDGE_PANEL_SOURCES
        assert "ctm" in KNOWLEDGE_PANEL_SOURCES
        assert len(KNOWLEDGE_PANEL_SOURCES) == 4


class TestLoadRecurringTopicsDefensive:
    """Track B's project_memory table may not exist yet on Track C's branch.
    The endpoint must return [] gracefully in that case."""

    def test_missing_table_returns_empty_list(self):
        """When the inspector reports the table doesn't exist, we never try
        to query it."""
        db = MagicMock()
        bind = MagicMock()
        db.get_bind.return_value = bind

        # Make sa_inspect(bind).has_table("project_memory") -> False
        with pytest.MonkeyPatch.context() as mp:
            fake_inspector = MagicMock()
            fake_inspector.has_table.return_value = False
            mp.setattr(
                "app.routes.projects_api.sa_inspect",
                lambda _b: fake_inspector,
            )
            result = _load_recurring_topics(db, project_id=42)
            assert result == []
            db.execute.assert_not_called()

    def test_empty_row_returns_empty_list(self):
        """When the table exists but has no row for this project, return []."""
        db = MagicMock()
        db.get_bind.return_value = MagicMock()
        with pytest.MonkeyPatch.context() as mp:
            fake_inspector = MagicMock()
            fake_inspector.has_table.return_value = True
            mp.setattr(
                "app.routes.projects_api.sa_inspect",
                lambda _b: fake_inspector,
            )
            db.execute.return_value.first.return_value = None
            result = _load_recurring_topics(db, project_id=42)
            assert result == []

    def test_introspection_failure_returns_empty_list(self):
        """If the inspector itself raises, fall back to empty rather than
        500ing the whole knowledge-panel response."""
        db = MagicMock()
        db.get_bind.return_value = MagicMock()
        with pytest.MonkeyPatch.context() as mp:

            def _boom(_b):
                raise RuntimeError("introspection failed")

            mp.setattr("app.routes.projects_api.sa_inspect", _boom)
            assert _load_recurring_topics(db, project_id=42) == []

    def test_parses_well_formed_topics(self):
        """The happy path: a JSONB list of topic dicts comes back and we
        coerce it into RecurringTopic models."""
        db = MagicMock()
        db.get_bind.return_value = MagicMock()
        topics_payload = [
            {
                "topic": "CPL trends",
                "last_seen": "2026-05-01T12:00:00Z",
                "mention_count": 5,
                "thread_ids": [101, 102],
            },
            {
                "topic": "Salesforce funnel",
                "last_seen": None,
                "mention_count": 2,
                "thread_ids": [],
            },
        ]
        with pytest.MonkeyPatch.context() as mp:
            fake_inspector = MagicMock()
            fake_inspector.has_table.return_value = True
            mp.setattr(
                "app.routes.projects_api.sa_inspect",
                lambda _b: fake_inspector,
            )
            db.execute.return_value.first.return_value = (topics_payload,)

            topics = _load_recurring_topics(db, project_id=42)
            assert len(topics) == 2
            assert topics[0].topic == "CPL trends"
            assert topics[0].mention_count == 5
            assert topics[0].thread_ids == [101, 102]
            assert topics[1].topic == "Salesforce funnel"
            assert topics[1].thread_ids == []

    def test_parses_string_jsonb(self):
        """If a row was inserted by an older driver path that stored JSON as
        a string rather than a parsed list, we still tolerate it."""
        db = MagicMock()
        db.get_bind.return_value = MagicMock()
        with pytest.MonkeyPatch.context() as mp:
            fake_inspector = MagicMock()
            fake_inspector.has_table.return_value = True
            mp.setattr(
                "app.routes.projects_api.sa_inspect",
                lambda _b: fake_inspector,
            )
            db.execute.return_value.first.return_value = (
                '[{"topic": "ABC", "mention_count": 1, "thread_ids": [1]}]',
            )
            topics = _load_recurring_topics(db, project_id=1)
            assert len(topics) == 1
            assert topics[0].topic == "ABC"

    def test_skips_malformed_entries(self):
        """Defense in depth: skip dicts without a topic, non-dict entries,
        and non-numeric mention_counts."""
        db = MagicMock()
        db.get_bind.return_value = MagicMock()
        payload = [
            {"topic": "valid", "mention_count": 3, "thread_ids": [1]},
            {"mention_count": 99},  # missing topic
            "string-entry",  # not a dict
            {"topic": "", "mention_count": 1},  # empty topic
            {
                "topic": "bad-counts",
                "mention_count": "not a number",
                "thread_ids": ["abc", 5],
            },
        ]
        with pytest.MonkeyPatch.context() as mp:
            fake_inspector = MagicMock()
            fake_inspector.has_table.return_value = True
            mp.setattr(
                "app.routes.projects_api.sa_inspect",
                lambda _b: fake_inspector,
            )
            db.execute.return_value.first.return_value = (payload,)
            topics = _load_recurring_topics(db, project_id=1)
            assert len(topics) == 2
            assert topics[0].topic == "valid"
            # The 'bad-counts' row recovers gracefully — count clamps to 0,
            # thread_ids drops the unparseable string.
            assert topics[1].topic == "bad-counts"
            assert topics[1].mention_count == 0
            assert topics[1].thread_ids == [5]

    def test_query_exception_returns_empty(self):
        """SQL errors shouldn't propagate up to the endpoint — a quietly
        empty topics list is much better than a 500."""
        db = MagicMock()
        db.get_bind.return_value = MagicMock()
        with pytest.MonkeyPatch.context() as mp:
            fake_inspector = MagicMock()
            fake_inspector.has_table.return_value = True
            mp.setattr(
                "app.routes.projects_api.sa_inspect",
                lambda _b: fake_inspector,
            )
            db.execute.side_effect = RuntimeError("query failed")
            assert _load_recurring_topics(db, project_id=1) == []
