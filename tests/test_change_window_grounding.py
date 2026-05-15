"""Phase 7 Track A1 — change-window grounding tests.

Pure-function tests against the addendum renderer + the silent-on-failure
contract. No DB involved — this whole grounding source is pure prompt text.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.llm.change_window_grounding import (
    _build_change_window_grounding_section,
    _render,
)


def _utc(*args, **kwargs):
    return datetime(*args, **kwargs, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Silent no-op contract
# ---------------------------------------------------------------------------

def test_silent_when_start_none():
    assert _build_change_window_grounding_section(None, _utc(2026, 5, 6)) == ""


def test_silent_when_end_none():
    assert _build_change_window_grounding_section(_utc(2026, 5, 6), None) == ""


def test_silent_when_both_none():
    assert _build_change_window_grounding_section(None, None) == ""


def test_silent_when_end_before_start():
    assert _build_change_window_grounding_section(
        _utc(2026, 5, 6), _utc(2026, 5, 1)
    ) == ""


def test_silent_when_end_equals_start():
    t = _utc(2026, 5, 6)
    assert _build_change_window_grounding_section(t, t) == ""


def test_silent_when_non_datetime_passed():
    assert _build_change_window_grounding_section("2026-05-01", "2026-05-06") == ""


# ---------------------------------------------------------------------------
# Renderer output
# ---------------------------------------------------------------------------

def test_render_includes_what_changed_marker():
    out = _render(_utc(2026, 4, 1), _utc(2026, 5, 1))
    assert "WHAT-CHANGED ARTIFACT" in out


def test_render_includes_both_iso_timestamps():
    out = _render(_utc(2026, 4, 1, 10), _utc(2026, 5, 1, 10))
    assert "2026-04-01T10:00:00" in out
    assert "2026-05-01T10:00:00" in out


def test_render_includes_threshold_directive():
    out = _render(_utc(2026, 4, 1), _utc(2026, 5, 1))
    # 10% threshold should be visible to the model.
    assert "10" in out
    assert "%" in out


def test_render_includes_required_block_types():
    out = _render(_utc(2026, 4, 1), _utc(2026, 5, 1))
    # Phase 5 block kinds the analyst should emit, per D4.
    assert "comparison_summary" in out
    assert "trend_summary" in out


def test_render_silent_window_phrase_for_no_change():
    out = _render(_utc(2026, 4, 1), _utc(2026, 5, 1))
    # The directive that handles "nothing moved" should be present so the
    # analyst doesn't fabricate findings.
    assert "Quiet window" in out or "nothing material moved" in out


# ---------------------------------------------------------------------------
# Span phrasing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("delta_days,expected_substring", [
    (1, "hours"),
    (3, "3 days"),
    (14, "14 days"),
    (45, "45 days"),
    (180, "180 days"),
])
def test_render_picks_appropriate_span_phrase(delta_days, expected_substring):
    start = _utc(2026, 1, 1)
    end = start + timedelta(days=delta_days)
    out = _render(start, end)
    assert expected_substring in out


def test_render_normalizes_naive_datetimes():
    """Naive datetimes are treated as UTC for display so the prompt section
    never says `2026-05-06T10:00:00` without a tz suffix."""
    naive = datetime(2026, 5, 6, 10)
    out = _render(naive, naive + timedelta(days=1))
    assert "2026-05-06T10:00:00+00:00" in out
