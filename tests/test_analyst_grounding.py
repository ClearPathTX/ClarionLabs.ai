"""
Tests for the analyst grounding context.

When the user reaches the analyst by clicking on a Clarion brief or synth
takeaway, the calling surface passes the row id as `context_brief_id` /
`context_takeaway_id`. The backend prepends a "GROUNDING ARTIFACT" block
to the system prompt so the analyst expands on the original artifact
instead of re-deriving from raw data.

These tests cover `_build_grounding_section` directly — no FastAPI
streaming machinery needed. The function's output is what gets appended
to the system prompt.
"""

import os
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

# Ensure project root is on sys.path
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Stub optional packages (mirrors the convention in test_analyst_api.py)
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

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-analyst-grounding-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.routes.analyst_api import _build_grounding_section
from app.llm.prompts import (
    CLARION_PERSONA_PREAMBLE,
    AGENTIC_ANALYST_SYSTEM_PROMPT,
    MARKETING_ANALYST_SYSTEM_PROMPT,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_db_with_rows(*rows_per_call):
    """Return a MagicMock db whose `.execute(...).fetchone()` yields each
    row in turn across successive calls. None means "row not found"."""
    db = MagicMock()
    fetchone_calls = list(rows_per_call)

    def execute(_sql, _params=None):
        result = MagicMock()
        result.fetchone.return_value = (
            fetchone_calls.pop(0) if fetchone_calls else None
        )
        return result

    db.execute.side_effect = execute
    return db


_BRIEF_ROW = (
    "meta",                        # module
    "urgent",                      # severity
    "Meta CPM up 32% week-over-week",  # headline
    "Last 7 days CPM averaged $28.40 vs $21.50 prior week.",  # body
    "Why is Meta CPM up so sharply this week?",  # seed_question
    {"value": 28.40, "label": "CPM", "prefix": "$"},  # headline_metric
    datetime(2026, 4, 29, 4, 30, 0),  # generated_at
)

_TAKEAWAY_ROW = (
    "merged",                      # report_type
    datetime(2026, 4, 28, 6, 0, 0),  # generated_at
    "2026-03-29",                  # period_start
    "2026-04-28",                  # period_end
    [
        {"category": "CRITICAL", "title": "Lead-to-VOB collapse",
         "body": "Only 1.4% of leads reach Pending VOB.", "severity": "urgent"},
    ],
    [
        {"priority": "HIGH",
         "action": "Audit the CPTS lead owner bucket",
         "impact": "Activating 5% recovers ~115 contacts.",
         "timeline": "Immediate"},
    ],
)


# ---------------------------------------------------------------------------
# Persona unification
# ---------------------------------------------------------------------------

class TestClarionPersonaPreamble:
    """The preamble must be present in every analyst-side prompt."""

    def test_preamble_exists_and_names_clarion(self):
        assert CLARION_PERSONA_PREAMBLE.strip()
        assert "You are Clarion" in CLARION_PERSONA_PREAMBLE

    def test_marketing_analyst_prompt_starts_with_preamble(self):
        assert MARKETING_ANALYST_SYSTEM_PROMPT.startswith(CLARION_PERSONA_PREAMBLE)

    def test_agentic_analyst_prompt_starts_with_preamble(self):
        assert AGENTIC_ANALYST_SYSTEM_PROMPT.startswith(CLARION_PERSONA_PREAMBLE)


# ---------------------------------------------------------------------------
# Grounding section behavior
# ---------------------------------------------------------------------------

class TestGroundingLegacyPath:
    """When no ids are provided, the function is a no-op (empty string).
    This preserves the legacy free-text seed flow used by every caller
    that doesn't have a brief/takeaway id to forward."""

    def test_both_ids_none_returns_empty(self):
        db = MagicMock()
        result = _build_grounding_section(db, "org-1", None, None)
        assert result == ""
        # Database should never be queried in the no-id path.
        db.execute.assert_not_called()

    def test_no_org_returns_empty(self):
        """A request without a tenant context should never try to grab
        artifact rows, even if ids were forwarded by mistake."""
        db = MagicMock()
        result = _build_grounding_section(db, None, 123, 456)
        assert result == ""
        db.execute.assert_not_called()


class TestGroundingBriefId:
    def test_valid_brief_id_returns_formatted_section(self):
        db = _mock_db_with_rows(_BRIEF_ROW)
        result = _build_grounding_section(db, "org-1", brief_id=42, takeaway_id=None)
        # Header sentence pins the analyst into expand-on-existing mode
        assert "GROUNDING ARTIFACT" in result
        assert "Build on it directly" in result
        # The brief content is reproduced verbatim
        assert "Meta CPM up 32%" in result
        assert "Last 7 days CPM averaged $28.40" in result
        assert "Why is Meta CPM up so sharply this week?" in result
        # Severity + module appear so Clarion knows what surface this came from
        assert "meta" in result
        assert "urgent" in result
        # Headline metric collapsed into a key=value line
        assert "CPM" in result and "28.4" in result

    def test_brief_id_not_found_returns_empty(self):
        """RLS-scoped query found nothing — silent skip, no exception, no
        partial context. Better to lose grounding than break the chat."""
        db = _mock_db_with_rows(None)
        result = _build_grounding_section(db, "org-1", brief_id=999, takeaway_id=None)
        assert result == ""

    def test_brief_id_query_error_returns_empty(self):
        """If the database raises mid-query (unrelated outage etc.), the
        helper swallows it and returns "" so the analyst chat still works."""
        db = MagicMock()
        db.execute.side_effect = RuntimeError("connection lost")
        result = _build_grounding_section(db, "org-1", brief_id=42, takeaway_id=None)
        assert result == ""


class TestGroundingTakeawayId:
    def test_valid_takeaway_id_returns_formatted_section(self):
        db = _mock_db_with_rows(_TAKEAWAY_ROW)
        result = _build_grounding_section(db, "org-1", brief_id=None, takeaway_id=7)
        assert "GROUNDING ARTIFACT" in result
        assert "Clarion Synth Takeaway" in result
        assert "merged" in result
        # Insights reproduced
        assert "Lead-to-VOB collapse" in result
        assert "Only 1.4% of leads reach Pending VOB" in result
        # Recommended actions reproduced
        assert "Audit the CPTS lead owner bucket" in result
        assert "HIGH" in result

    def test_takeaway_id_not_found_returns_empty(self):
        db = _mock_db_with_rows(None)
        result = _build_grounding_section(db, "org-1", brief_id=None, takeaway_id=999)
        assert result == ""


class TestGroundingBothIds:
    def test_both_ids_emit_two_sections(self):
        # First fetchone() → brief, second → takeaway
        db = _mock_db_with_rows(_BRIEF_ROW, _TAKEAWAY_ROW)
        result = _build_grounding_section(db, "org-1", brief_id=42, takeaway_id=7)
        assert "Meta CPM up 32%" in result        # from brief
        assert "Lead-to-VOB collapse" in result   # from takeaway
        # Sections are separated by the helper's divider so the model can
        # tell them apart in the system prompt.
        assert "---" in result


# ---------------------------------------------------------------------------
# Tenant scoping — the SQL itself enforces it; this is a paranoia test
# making sure the parameterized queries pass `:org` so RLS / WHERE filters
# work as intended.
# ---------------------------------------------------------------------------

class TestGroundingTenantScoping:
    def test_org_id_is_passed_as_query_param(self):
        db = _mock_db_with_rows(_BRIEF_ROW)
        _build_grounding_section(db, "org-XYZ", brief_id=42, takeaway_id=None)
        # The execute call should have received org="org-XYZ" in the params.
        # We rebuild the call signature: db.execute(sql, params)
        call = db.execute.call_args
        assert call is not None
        params = call.args[1] if len(call.args) > 1 else call.kwargs.get("params") or {}
        # Newer SQLAlchemy passes params as the second positional arg.
        # Either way, the value of "org" should match what we passed.
        if isinstance(params, dict):
            assert params.get("org") == "org-XYZ"


# ---------------------------------------------------------------------------
# Smoke: AnalystChatRequest schema accepts the new fields
# ---------------------------------------------------------------------------

class TestRequestSchema:
    def test_schema_accepts_optional_context_ids(self):
        from app.routes.analyst_api import AnalystChatRequest
        req = AnalystChatRequest(
            message="What's driving CPM this week?",
            context_brief_id=42,
            context_takeaway_id=7,
        )
        assert req.context_brief_id == 42
        assert req.context_takeaway_id == 7

    def test_schema_legacy_request_has_none_ids(self):
        from app.routes.analyst_api import AnalystChatRequest
        req = AnalystChatRequest(message="Hello")
        assert req.context_brief_id is None
        assert req.context_takeaway_id is None


if __name__ == "__main__":  # pragma: no cover
    pytest.main([__file__, "-v"])
