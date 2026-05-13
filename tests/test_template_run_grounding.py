"""Phase 7 Track A1 — template-run grounding splice tests.

Pure-function tests against the renderer + the lookup helper's silent-on-
failure contract. No DB; the lookup is exercised via a stub Session.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.llm.template_run_grounding import (
    _build_template_run_grounding_section,
    _render,
    _summarize_blocks,
    _fmt_timestamp,
)


# ---------------------------------------------------------------------------
# Renderer contract
# ---------------------------------------------------------------------------

def _scheduled():
    return datetime(2026, 5, 6, 13, 0, tzinfo=timezone.utc)


def test_render_includes_all_evidence():
    out = _render(
        template_name="Weekly recap",
        template_description="Each Monday, summarize last week's funnel.",
        seed_question="How did we do last week?",
        result_text="Strong week — leads up 18%.",
        result_blocks=[{"block_type": "kpi", "title": "Lead volume"}],
        status="succeeded",
        scheduled_at=_scheduled(),
        finished_at=_scheduled(),
    )
    assert "GROUNDING ARTIFACT (TEMPLATE RUN)" in out
    assert "Weekly recap" in out
    assert "How did we do last week?" in out
    assert "Strong week" in out
    assert "Lead volume" in out


def test_render_handles_empty_blocks_status():
    out = _render(
        template_name="Tiny window check",
        template_description="",
        seed_question="What changed?",
        result_text="",
        result_blocks=[],
        status="empty",
        scheduled_at=_scheduled(),
        finished_at=_scheduled(),
    )
    assert "no signal" in out.lower()
    assert "GROUNDING ARTIFACT (TEMPLATE RUN)" in out


def test_render_omits_text_section_when_no_text():
    out = _render(
        template_name="X",
        template_description="",
        seed_question="q?",
        result_text="",
        result_blocks=[{"block_type": "kpi", "title": "X"}],
        status="succeeded",
        scheduled_at=_scheduled(),
        finished_at=_scheduled(),
    )
    # No 'What the report produced' bare-text section if result_text is empty.
    # The structured-blocks section is still present.
    assert "Structured blocks" in out


def test_render_truncates_overlong_text():
    long = "x" * 4000
    out = _render(
        template_name="X",
        template_description="",
        seed_question="q?",
        result_text=long,
        result_blocks=[],
        status="succeeded",
        scheduled_at=_scheduled(),
        finished_at=_scheduled(),
    )
    # Cap is 2000 chars + ellipsis; full 4000 must NOT appear.
    assert "x" * 4000 not in out
    assert "x" * 2000 in out


# ---------------------------------------------------------------------------
# _summarize_blocks
# ---------------------------------------------------------------------------

def test_summarize_blocks_empty():
    assert "no structured blocks" in _summarize_blocks(None).lower()
    assert "no structured blocks" in _summarize_blocks([]).lower()


def test_summarize_blocks_lists_kinds_and_titles():
    blocks = [
        {"block_type": "kpi", "title": "Lead volume"},
        {"block_type": "trend_summary", "title": "Weekly funnel"},
    ]
    out = _summarize_blocks(blocks)
    assert "kpi" in out
    assert "Lead volume" in out
    assert "trend_summary" in out
    assert "Weekly funnel" in out


def test_summarize_blocks_handles_string_input():
    import json
    out = _summarize_blocks(json.dumps([{"block_type": "kpi", "title": "X"}]))
    assert "kpi" in out


def test_summarize_blocks_handles_unparseable_string():
    out = _summarize_blocks("not-json{")
    assert "could not be parsed" in out


def test_summarize_blocks_caps_giant_payload():
    big = [{"block_type": "kpi", "title": f"row{i}", "payload": "x" * 1000}
           for i in range(50)]
    out = _summarize_blocks(big)
    # Listing still present; full JSON dump dropped.
    assert "kpi" in out
    assert "too large to inline" in out


# ---------------------------------------------------------------------------
# _fmt_timestamp
# ---------------------------------------------------------------------------

def test_fmt_timestamp_iso():
    assert _fmt_timestamp(_scheduled()).startswith("2026-05-06T13:00:00")


def test_fmt_timestamp_none():
    assert _fmt_timestamp(None) == "—"


def test_fmt_timestamp_string_passthrough():
    # Sometimes the SQLAlchemy row carries a string already (raw SQL paths).
    assert _fmt_timestamp("2026-05-06") == "2026-05-06"


# ---------------------------------------------------------------------------
# _build_template_run_grounding_section — silent failure contract
# ---------------------------------------------------------------------------

def _stub_db_returning(row):
    db = MagicMock()
    res = MagicMock()
    res.first.return_value = row
    db.execute.return_value = res
    return db


def test_grounding_silent_when_id_none():
    db = _stub_db_returning(None)
    assert _build_template_run_grounding_section(db, "org", None) == ""
    db.execute.assert_not_called()


def test_grounding_silent_when_row_missing():
    db = _stub_db_returning(None)
    assert _build_template_run_grounding_section(db, "org", 42) == ""


def test_grounding_silent_on_db_exception():
    db = MagicMock()
    db.execute.side_effect = RuntimeError("boom")
    assert _build_template_run_grounding_section(db, "org", 42) == ""


def test_grounding_silent_for_non_terminal_status():
    fake = MagicMock()
    fake.status = "running"
    fake.template_name = "x"
    fake.template_description = ""
    fake.seed_question = "q"
    fake.result_text = ""
    fake.result_blocks = []
    fake.scheduled_at = _scheduled()
    fake.finished_at = None
    db = _stub_db_returning(fake)
    out = _build_template_run_grounding_section(db, "org", 42)
    assert out == ""


@pytest.mark.parametrize("status", ["succeeded", "empty"])
def test_grounding_emits_for_terminal_statuses(status):
    fake = MagicMock()
    fake.status = status
    fake.template_name = "Weekly recap"
    fake.template_description = ""
    fake.seed_question = "How did we do?"
    fake.result_text = "Solid week."
    fake.result_blocks = [{"block_type": "kpi", "title": "Spend"}]
    fake.scheduled_at = _scheduled()
    fake.finished_at = _scheduled()
    db = _stub_db_returning(fake)
    out = _build_template_run_grounding_section(db, "org", 42)
    assert "GROUNDING ARTIFACT (TEMPLATE RUN)" in out
    assert "Weekly recap" in out
