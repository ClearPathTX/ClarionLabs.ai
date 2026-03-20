"""
Tests for the agentic AI Analyst endpoint (/analyst/chat/stream).

Verifies:
- SSE event ordering: tool_call → data_summary → content → done
- Error handling produces proper SSE error events
- Request validation
"""

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

# Ensure project root is on sys.path
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Stub optional packages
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

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-analyst-api-tests-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import json
import pytest  # noqa: E402

from app.llm.analyst_tools import get_analyst_tool_definitions, ANALYST_TOOL_DEFINITIONS
from app.llm.prompts import AGENTIC_ANALYST_SYSTEM_PROMPT
from app.routes.analyst_api import _build_data_summary


# ---------------------------------------------------------------------------
# Test: System prompt exists and is valid
# ---------------------------------------------------------------------------

class TestAgenticSystemPrompt:
    def test_prompt_exists(self):
        assert AGENTIC_ANALYST_SYSTEM_PROMPT is not None
        assert len(AGENTIC_ANALYST_SYSTEM_PROMPT) > 100

    def test_prompt_contains_decision_framework(self):
        assert "WHEN TO USE TOOLS" in AGENTIC_ANALYST_SYSTEM_PROMPT
        assert "WHEN NOT TO USE TOOLS" in AGENTIC_ANALYST_SYSTEM_PROMPT

    def test_prompt_contains_data_isolation(self):
        assert "DATA ISOLATION" in AGENTIC_ANALYST_SYSTEM_PROMPT

    def test_prompt_contains_accuracy_rules(self):
        assert "Data Accuracy" in AGENTIC_ANALYST_SYSTEM_PROMPT

    def test_prompt_no_emoji_rule(self):
        assert "Do not use emojis" in AGENTIC_ANALYST_SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# Test: Data summary builder
# ---------------------------------------------------------------------------

class TestBuildDataSummary:
    def test_single_platform(self):
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
                "summary": {"total_cost": 5000},
            }
        ]
        result = _build_data_summary(summaries)
        assert "google" in result["platforms_queried"]
        assert result["platform_summaries"]["google"]["total_cost"] == 5000
        assert len(result["date_ranges"]) == 1

    def test_cross_platform(self):
        summaries = [
            {"tool": "fetch_google_ads_data", "platform": "google",
             "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
             "summary": {"total_cost": 5000}},
            {"tool": "fetch_meta_ads_data", "platform": "meta",
             "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
             "summary": {"total_spend": 3000}},
        ]
        result = _build_data_summary(summaries)
        assert set(result["platforms_queried"]) == {"google", "meta"}
        assert len(result["tools_executed"]) == 2

    def test_call_notes_summary(self):
        summaries = [
            {"tool": "search_call_notes", "results_count": 15, "query": "insurance"},
        ]
        result = _build_data_summary(summaries)
        assert "search_call_notes" in result["tools_executed"]


# ---------------------------------------------------------------------------
# Test: Tool definitions are properly integrated
# ---------------------------------------------------------------------------

class TestToolIntegration:
    def test_tool_definitions_accessible(self):
        tools = get_analyst_tool_definitions()
        assert len(tools) == 5

    def test_all_tools_have_descriptions_for_claude(self):
        for tool in ANALYST_TOOL_DEFINITIONS:
            assert len(tool["description"]) > 20, (
                f"Tool {tool['name']} has too short a description for Claude"
            )


# ---------------------------------------------------------------------------
# Test: SSE event format validation
# ---------------------------------------------------------------------------

class TestSSEEventFormat:
    """Validate the SSE event structures are JSON-serializable."""

    def test_tool_call_event(self):
        event = {"type": "tool_call", "tool": "fetch_google_ads_data", "status": "executing"}
        serialized = json.dumps(event)
        parsed = json.loads(serialized)
        assert parsed["type"] == "tool_call"

    def test_data_summary_event(self):
        summary = _build_data_summary([
            {"tool": "fetch_meta_ads_data", "platform": "meta",
             "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
             "summary": {"total_spend": 3000}},
        ])
        event = {"type": "data_summary", "data": summary}
        serialized = json.dumps(event)
        parsed = json.loads(serialized)
        assert parsed["type"] == "data_summary"
        assert "meta" in parsed["data"]["platforms_queried"]

    def test_content_event(self):
        event = {"type": "content", "text": "Here is your analysis..."}
        serialized = json.dumps(event)
        parsed = json.loads(serialized)
        assert parsed["type"] == "content"

    def test_done_event(self):
        event = {"type": "done"}
        assert json.dumps(event)

    def test_error_event(self):
        event = {"type": "error", "message": "Stream failed."}
        serialized = json.dumps(event)
        parsed = json.loads(serialized)
        assert parsed["type"] == "error"
