"""Tests for Phase 5 Track C2 — recurring-topic deep-link UI.

Two surfaces under test:

  1. ``_build_prior_thread_section`` / ``_build_grounding_section`` extension —
     when ``thread_id`` is set, the helper pulls the prior conversation's
     message rows (org-scoped), prefers Phase 4 Track A's ``messages.summary``
     for compactness, and renders a "GROUNDING ARTIFACT (PRIOR THREAD)"
     addendum capped at PRIOR_THREAD_SECTION_MAX_CHARS. Cross-org isolation
     must hold even with a malicious thread_id.

  2. ``GET /projects/{id}/recurring-topics/{topic}/best-thread`` — returns
     ``{thread_id: int|null}``. Mocks the embedding service + similarity
     SQL since SQLite can't run pgvector cosine. Smoke that the endpoint
     plumbing is wired correctly and that the SQL is org-scoped.

External services (OpenAI embeddings, pgvector) are mocked. SQLite via
the existing conftest fixture for the cross-org isolation test.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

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

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-thread-grounding-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.routes.analyst_api import (  # noqa: E402
    AnalystChatRequest,
    _build_grounding_section,
    _build_prior_thread_section,
    PRIOR_THREAD_MESSAGE_LIMIT,
    PRIOR_THREAD_SECTION_MAX_CHARS,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_row(role: str, content: str, summary: str | None = None,
              created_at: datetime | None = None):
    """Build a row that supports both attribute access (.role) and tuple
    unpacking — mirrors how SQLAlchemy returns Row objects in production
    vs how MagicMock fakes them in tests."""
    row = MagicMock()
    row.role = role
    row.content = content
    row.summary = summary
    row.created_at = created_at or datetime.now(timezone.utc)
    # Tuple unpacking for the AttributeError fallback path
    row.__iter__ = lambda self: iter([role, content, summary, row.created_at])
    return row


def _mock_db_with_rows(*rows):
    """Return a MagicMock db whose `.execute(...).fetchall()` yields the
    given list of rows in order. None means "empty result set" (cross-org
    isolation simulation)."""
    db = MagicMock()
    result = MagicMock()
    result.fetchall.return_value = list(rows)
    result.fetchone.return_value = rows[0] if rows else None
    db.execute.return_value = result
    return db


def _mock_db_empty():
    """Return a db whose execute yields zero rows. Mirrors the cross-org
    case (the SQL's organization_id predicate filters out the malicious
    thread)."""
    db = MagicMock()
    result = MagicMock()
    result.fetchall.return_value = []
    result.fetchone.return_value = None
    db.execute.return_value = result
    return db


# ---------------------------------------------------------------------------
# _build_prior_thread_section direct tests
# ---------------------------------------------------------------------------

class TestPriorThreadSectionEmptyCases:
    """No fetch, no error — just empty string."""

    def test_thread_id_none_returns_empty(self):
        db = MagicMock()
        result = _build_prior_thread_section(db, "org-1", None)
        assert result == ""
        # Database should never be queried in the no-id path.
        db.execute.assert_not_called()

    def test_no_org_returns_empty(self):
        """Missing tenant context — never query, even if thread_id is set."""
        db = MagicMock()
        result = _build_prior_thread_section(db, None, 42)
        assert result == ""
        db.execute.assert_not_called()

    def test_no_rows_returns_empty(self):
        """SQL returned zero rows — silent skip. This is the cross-org
        isolation path: the WHERE organization_id = :org predicate filters
        out a malicious thread_id from another tenant."""
        db = _mock_db_empty()
        result = _build_prior_thread_section(db, "org-1", 999)
        assert result == ""

    def test_query_error_returns_empty(self):
        """If the database raises mid-query (RLS quirk, network blip), the
        helper swallows it and returns "" so the chat still works."""
        db = MagicMock()
        db.execute.side_effect = RuntimeError("connection lost")
        result = _build_prior_thread_section(db, "org-1", 42)
        assert result == ""


class TestPriorThreadSectionFormatting:
    """Happy-path rendering checks."""

    def test_renders_prior_thread_header(self):
        db = _mock_db_with_rows(
            _make_row("user", "What's our Meta CPL trend?"),
            _make_row(
                "assistant",
                "The 14-day Meta CPL is $42, up 12% WoW driven by Phoenix Search.",
                summary="Meta CPL up 12% WoW; Phoenix Search the main driver.",
            ),
        )
        result = _build_prior_thread_section(db, "org-1", 42)
        assert "GROUNDING ARTIFACT (PRIOR THREAD)" in result
        assert "recurring-topic chip" in result
        assert "anchor your follow-up" in result.lower() or "anchor" in result

    def test_prefers_summary_over_content_for_assistant_turns(self):
        """When messages.summary is populated (Phase 4 Track A backfill),
        we prefer it over raw content so the section stays compact even
        when the original assistant turn was long."""
        long_content = "A" * 5000  # would dominate the section if used raw
        db = _mock_db_with_rows(
            _make_row(
                "assistant",
                long_content,
                summary="Concise 1-line distillation.",
            ),
        )
        result = _build_prior_thread_section(db, "org-1", 42)
        assert "Concise 1-line distillation." in result
        # Should not include the verbose content because summary won.
        assert "A" * 600 not in result

    def test_falls_back_to_content_when_summary_missing(self):
        db = _mock_db_with_rows(
            _make_row("user", "Tell me about Phoenix Search."),
        )
        result = _build_prior_thread_section(db, "org-1", 42)
        # User turns rarely have summaries, so content must still render.
        assert "Phoenix Search" in result

    def test_skips_blank_turns(self):
        """Rows with no summary AND no content are dropped silently."""
        db = _mock_db_with_rows(
            _make_row("user", ""),
            _make_row("assistant", "Real content here.", summary=None),
        )
        result = _build_prior_thread_section(db, "org-1", 42)
        assert "Real content here." in result

    def test_role_label_translation(self):
        """User → 'User', anything else → 'Clarion'."""
        db = _mock_db_with_rows(
            _make_row("user", "Hi."),
            _make_row("assistant", "Hello."),
        )
        result = _build_prior_thread_section(db, "org-1", 42)
        assert "User: Hi." in result
        assert "Clarion: Hello." in result

    def test_section_capped_at_max_chars(self):
        """A long thread (many turns) must still respect the section cap
        so the system prompt budget isn't blown."""
        many_rows = [
            _make_row("assistant", f"Turn {i} content " * 30, summary=None)
            for i in range(PRIOR_THREAD_MESSAGE_LIMIT)
        ]
        db = _mock_db_with_rows(*many_rows)
        result = _build_prior_thread_section(db, "org-1", 42)
        assert len(result) <= PRIOR_THREAD_SECTION_MAX_CHARS

    def test_per_turn_text_truncated_at_600(self):
        """Each turn is individually capped so a single very-long row can't
        dominate the section even when the rest are short."""
        long_text = "X" * 1500
        db = _mock_db_with_rows(_make_row("assistant", long_text, summary=None))
        result = _build_prior_thread_section(db, "org-1", 42)
        # The truncation marker tells us the long row was clipped.
        assert "…" in result


# ---------------------------------------------------------------------------
# Cross-org isolation — silent denial via SQL predicate
# ---------------------------------------------------------------------------

class TestPriorThreadCrossOrgIsolation:
    """Even with a correctly-formed thread_id from another org, the helper
    must return "" without leaking content. The SQL itself enforces this
    via the WHERE organization_id = :org predicate; we mock that the row
    set comes back empty when the org filter eliminates the row."""

    def test_thread_id_from_another_org_returns_empty(self):
        """Simulate the SQL filtering out a thread that belongs to org B
        when called with org A's id."""
        db = _mock_db_empty()
        # Caller is org A but supplies a thread_id that belongs to org B.
        # The SQL's organization_id = :org predicate filters it out and
        # returns zero rows; the helper renders nothing.
        result = _build_prior_thread_section(db, "org-A", 999)
        assert result == ""

    def test_org_id_passed_as_query_param(self):
        """Paranoia test — make sure the parameterized query receives the
        org id so the WHERE clause is actually applied."""
        db = _mock_db_with_rows(
            _make_row("assistant", "Answer.", summary=None),
        )
        _build_prior_thread_section(db, "org-XYZ", 42)
        call = db.execute.call_args
        assert call is not None
        # SQLAlchemy receives params as the second positional arg.
        params = call.args[1] if len(call.args) > 1 else call.kwargs.get("params") or {}
        assert isinstance(params, dict)
        assert params.get("org") == "org-XYZ"
        assert params.get("tid") == 42


# ---------------------------------------------------------------------------
# _build_grounding_section integration with thread_id
# ---------------------------------------------------------------------------

class TestGroundingSectionWithThreadId:
    """The orchestrator-level helper now takes 4 sources: brief, takeaway,
    and thread. Verify the new signature backwards-compatibly fits old
    callers and composes the prior-thread section alongside artifact
    sections."""

    def test_thread_id_only_renders_prior_thread_section(self):
        """No brief, no takeaway — just thread_id. The combined helper
        should still emit the prior-thread block and skip the artifact
        block entirely."""
        db = _mock_db_with_rows(
            _make_row("assistant", "Settled finding.", summary=None),
        )
        result = _build_grounding_section(
            db, "org-1", brief_id=None, takeaway_id=None, thread_id=42
        )
        assert "GROUNDING ARTIFACT (PRIOR THREAD)" in result
        # The brief/takeaway header should NOT be present when there's
        # no artifact.
        assert "## GROUNDING ARTIFACT\n" not in result

    def test_no_ids_returns_empty(self):
        db = MagicMock()
        result = _build_grounding_section(
            db, "org-1", brief_id=None, takeaway_id=None, thread_id=None
        )
        assert result == ""
        db.execute.assert_not_called()

    def test_thread_id_default_arg_is_optional(self):
        """The new signature must remain a no-op when callers don't pass
        thread_id (Phase 4 callers continue to work unchanged)."""
        db = MagicMock()
        # Original signature: brief_id + takeaway_id only, no thread_id kw.
        result = _build_grounding_section(db, "org-1", None, None)
        assert result == ""


# ---------------------------------------------------------------------------
# Request schema accepts the new field
# ---------------------------------------------------------------------------

class TestRequestSchemaAcceptsContextThreadId:
    def test_schema_accepts_context_thread_id(self):
        req = AnalystChatRequest(message="Tell me more.", context_thread_id=42)
        assert req.context_thread_id == 42

    def test_schema_legacy_request_has_none_thread_id(self):
        req = AnalystChatRequest(message="Hi.")
        assert req.context_thread_id is None


# ---------------------------------------------------------------------------
# best_thread_for_recurring_topic endpoint logic
# ---------------------------------------------------------------------------

class TestBestThreadForRecurringTopicLogic:
    """The endpoint composes 3 steps: project ownership check, embed
    topic, similarity SQL. Mock the embed + SQL so the test runs without
    pgvector or OpenAI."""

    def test_empty_topic_returns_null(self):
        """Topic strings that are blank or whitespace-only never embed
        — return null and let the frontend fall back to the seed-composer
        click."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
        )

        # Patch the helpers so we don't have to spin up FastAPI deps.
        # The endpoint is `async def`; we'll just call its wrapped logic
        # by skipping the project check via a mock _load_project_or_404.
        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader:
            mock_loader.return_value = MagicMock()
            db = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-1")

            import asyncio
            res = asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="   ",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            assert res.thread_id is None

    def test_similarity_above_floor_returns_thread_id(self):
        """The endpoint returns the conversation_id of the top match when
        its cosine similarity clears RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
            RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR,
        )
        import asyncio

        # Mock the SQL row — the endpoint accesses .conversation_id and .similarity.
        row = MagicMock()
        row.conversation_id = 7
        row.similarity = RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR + 0.10

        db = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = row
        db.execute.return_value = result

        # Mock embedding service to avoid OpenAI dep.
        embed_service = MagicMock()

        async def _embed(_t):
            return [0.1] * 1536

        embed_service.embed_text = _embed

        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader, patch(
            "app.llm.embedding_service.EmbeddingService",
            return_value=embed_service,
        ):
            mock_loader.return_value = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-1")
            res = asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="phoenix search performance",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            assert res.thread_id == 7

    def test_similarity_below_floor_returns_null(self):
        """A weak match (below the floor) collapses to null — frontend
        falls back to seed-composer behavior rather than opening a
        tangentially-related thread."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
            RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR,
        )
        import asyncio

        row = MagicMock()
        row.conversation_id = 7
        row.similarity = RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR - 0.20

        db = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = row
        db.execute.return_value = result

        embed_service = MagicMock()

        async def _embed(_t):
            return [0.1] * 1536

        embed_service.embed_text = _embed

        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader, patch(
            "app.llm.embedding_service.EmbeddingService",
            return_value=embed_service,
        ):
            mock_loader.return_value = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-1")
            res = asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="phoenix search performance",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            assert res.thread_id is None

    def test_no_matching_threads_returns_null(self):
        """Project has no embedded assistant messages at all — fetchone
        returns None and the endpoint collapses to null."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
        )
        import asyncio

        db = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = None
        db.execute.return_value = result

        embed_service = MagicMock()

        async def _embed(_t):
            return [0.1] * 1536

        embed_service.embed_text = _embed

        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader, patch(
            "app.llm.embedding_service.EmbeddingService",
            return_value=embed_service,
        ):
            mock_loader.return_value = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-1")
            res = asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="phoenix search performance",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            assert res.thread_id is None

    def test_org_id_passed_to_similarity_sql(self):
        """Paranoia — make sure the org_id from the tenant context lands
        in the SQL parameters so the WHERE clause filters properly."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
            RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR,
        )
        import asyncio

        row = MagicMock()
        row.conversation_id = 7
        row.similarity = RECURRING_TOPIC_BEST_THREAD_SIM_FLOOR + 0.05

        db = MagicMock()
        result = MagicMock()
        result.fetchone.return_value = row
        db.execute.return_value = result

        embed_service = MagicMock()

        async def _embed(_t):
            return [0.1] * 1536

        embed_service.embed_text = _embed

        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader, patch(
            "app.llm.embedding_service.EmbeddingService",
            return_value=embed_service,
        ):
            mock_loader.return_value = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-Z")
            asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="topic",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            call = db.execute.call_args
            params = call.args[1] if len(call.args) > 1 else call.kwargs.get("params") or {}
            assert params.get("org") == "org-Z"
            assert params.get("pid") == 1

    def test_embedding_failure_returns_null(self):
        """If the embedding service raises (no API key, network blip), we
        collapse to null instead of 500 — the frontend's fallback path is
        functional."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
        )
        import asyncio

        embed_service = MagicMock()

        async def _embed(_t):
            raise RuntimeError("embed failed")

        embed_service.embed_text = _embed

        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader, patch(
            "app.llm.embedding_service.EmbeddingService",
            return_value=embed_service,
        ):
            mock_loader.return_value = MagicMock()
            db = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-1")
            res = asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="topic",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            assert res.thread_id is None

    def test_similarity_sql_failure_returns_null(self):
        """pgvector not installed in dev DB — execute raises, endpoint
        falls through to null instead of 500."""
        from app.routes.projects_api import (
            best_thread_for_recurring_topic,
        )
        import asyncio

        db = MagicMock()
        db.execute.side_effect = RuntimeError("operator <=> does not exist")

        embed_service = MagicMock()

        async def _embed(_t):
            return [0.1] * 1536

        embed_service.embed_text = _embed

        with patch(
            "app.routes.projects_api._load_project_or_404"
        ) as mock_loader, patch(
            "app.llm.embedding_service.EmbeddingService",
            return_value=embed_service,
        ):
            mock_loader.return_value = MagicMock()
            current_user = MagicMock(id=1)
            ctx = MagicMock(org_id="org-1")
            res = asyncio.run(
                best_thread_for_recurring_topic(
                    project_id=1,
                    topic="topic",
                    db=db,
                    current_user=current_user,
                    ctx=ctx,
                )
            )
            assert res.thread_id is None


if __name__ == "__main__":  # pragma: no cover
    pytest.main([__file__, "-v"])
