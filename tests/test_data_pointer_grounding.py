"""Tests for app.llm.data_pointer_grounding — Phase 5 Track A.

Verifies _build_data_pointer_section() produces the right prompt addendum
across the matrix of inputs:
- None pointer → empty string (silent no-op)
- Pointer with no entity → no-entity branch
- Pointer with entity_name only / entity_id only / both
- Pointer with date_range → window line included
- Pointer with no date_range → window line skipped
- Pointer with compare_to_date_range → COMPARE-TO directive emitted
- Each source_block_kind → kind-specific drill hint

The actual drill behavior (Claude's response to the prompt) isn't unit-
tested — that lives in real-world eval, not pytest. Here we only verify
the prompt composition is deterministic and correct.
"""
from __future__ import annotations

import pytest

from app.llm.block_schemas import DataPointer
from app.llm.data_pointer_grounding import (
    _build_compare_directive,
    _build_data_pointer_section,
    _format_date_range,
)


# ---------------------------------------------------------------------------
# Empty / None handling
# ---------------------------------------------------------------------------


def test_none_pointer_returns_empty_string():
    assert _build_data_pointer_section(None) == ""


def test_format_date_range_handles_missing_input():
    assert _format_date_range(None) == ""
    assert _format_date_range({}) == ""
    assert _format_date_range({"start": "2026-01-01"}) == ""
    assert _format_date_range({"end": "2026-01-31"}) == ""


def test_format_date_range_happy_path():
    out = _format_date_range({"start": "2026-04-01", "end": "2026-05-05"})
    assert out == "2026-04-01 → 2026-05-05"


# ---------------------------------------------------------------------------
# Section composition — basic shape
# ---------------------------------------------------------------------------


def test_minimal_pointer_includes_value_label_kind_and_format():
    """A pointer with only the required fields still produces a useful
    section: the click value, label, source block kind, and format
    must always appear."""
    pointer = DataPointer(
        block_id="blk_abc",
        value="$157,045",
        label="Phoenix Search · Spend",
        format="currency",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "DATA POINTER (DRILL-DOWN)" in out
    assert "$157,045" in out
    assert "Phoenix Search · Spend" in out
    assert "`kpi`" in out
    assert "currency" in out


def test_pointer_with_date_range_includes_window_line():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$157,045",
        label="Phoenix Search · Spend",
        format="currency",
        date_range={"start": "2026-04-01", "end": "2026-05-05"},
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "2026-04-01 → 2026-05-05" in out
    assert "Time window" in out


def test_pointer_without_date_range_skips_window_line():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$157,045",
        label="Spend",
        format="currency",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "Time window" not in out


# ---------------------------------------------------------------------------
# Entity rendering
# ---------------------------------------------------------------------------


def test_pointer_with_entity_name_only():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$157,045",
        label="Spend",
        format="currency",
        entity_type="campaign",
        entity_name="Phoenix Search",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "campaign" in out
    assert '"Phoenix Search"' in out
    assert "id:" not in out


def test_pointer_with_entity_id_only():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$157,045",
        label="Spend",
        format="currency",
        entity_type="campaign",
        entity_id="12345",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "campaign" in out
    assert "id: 12345" in out


def test_pointer_with_both_entity_name_and_id():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$157,045",
        label="Spend",
        format="currency",
        entity_type="campaign",
        entity_id="12345",
        entity_name="Phoenix Search",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert '"Phoenix Search"' in out
    assert "id: 12345" in out


def test_pointer_with_no_entity_skips_entity_line():
    pointer = DataPointer(
        block_id="blk_abc",
        value="34%",
        label="CPL change WoW",
        format="percent",
        source_block_kind="headline",
    )
    out = _build_data_pointer_section(pointer)
    assert "campaign" not in out
    assert "keyword" not in out
    assert "facility" not in out


@pytest.mark.parametrize(
    "entity_type,expected_label",
    [
        ("campaign", "campaign"),
        ("keyword", "keyword"),
        ("ad_set", "ad set"),
        ("source_group", "lead source group"),
        ("facility", "facility"),
    ],
)
def test_entity_type_label_translation(entity_type, expected_label):
    pointer = DataPointer(
        block_id="blk_abc",
        value="100",
        label="X",
        format="number",
        entity_type=entity_type,  # type: ignore[arg-type]
        entity_name="Test",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert expected_label in out


# ---------------------------------------------------------------------------
# Source-block-kind drill hints
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind",
    [
        "kpi",
        "table",
        "chart",
        "headline",
        "comparison_summary",
        "trend_summary",
        "recommendations",
        "takeaways",
    ],
)
def test_each_source_block_kind_emits_drill_hint(kind):
    pointer = DataPointer(
        block_id="blk_abc",
        value="X",
        label="X",
        format="number",
        source_block_kind=kind,  # type: ignore[arg-type]
    )
    out = _build_data_pointer_section(pointer)
    assert "Drill hint:" in out


def test_unknown_source_block_kind_skips_drill_hint():
    """data_summary / methodology_callout don't have drill hints in the
    map — the section should still compose without them, just without
    a Drill hint line."""
    pointer = DataPointer(
        block_id="blk_abc",
        value="X",
        label="X",
        format="number",
        source_block_kind="data_summary",
    )
    out = _build_data_pointer_section(pointer)
    # Section still emits the basic shape
    assert "DATA POINTER" in out
    # But no drill hint
    assert "Drill hint:" not in out


# ---------------------------------------------------------------------------
# Compare-to directive (Track B2 reuse)
# ---------------------------------------------------------------------------


def test_compare_to_directive_when_compare_range_set():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$42",
        label="Meta CPL",
        format="currency",
        date_range={"start": "2026-04-01", "end": "2026-04-30"},
        compare_to_date_range={"start": "2026-03-01", "end": "2026-03-31"},
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "COMPARE-TO directive" in out
    assert "2026-04-01 → 2026-04-30" in out
    assert "2026-03-01 → 2026-03-31" in out
    assert "comparison_summary" in out
    assert "PAIRED tool fetches" in out


def test_compare_to_directive_silent_when_compare_range_missing():
    pointer = DataPointer(
        block_id="blk_abc",
        value="$42",
        label="Meta CPL",
        format="currency",
        date_range={"start": "2026-04-01", "end": "2026-04-30"},
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert "COMPARE-TO directive" not in out


def test_compare_directive_helper_returns_empty_for_no_range():
    pointer = DataPointer(
        block_id="blk_abc",
        value="X",
        label="X",
        format="number",
        source_block_kind="kpi",
    )
    assert _build_compare_directive(pointer) == ""


def test_compare_directive_uses_fallback_label_when_base_missing():
    """If only compare_to_date_range is set, the directive still works
    by referring to 'the current window' in place of the base range."""
    pointer = DataPointer(
        block_id="blk_abc",
        value="X",
        label="X",
        format="number",
        compare_to_date_range={"start": "2026-03-01", "end": "2026-03-31"},
        source_block_kind="kpi",
    )
    out = _build_compare_directive(pointer)
    assert "the current window" in out
    assert "2026-03-01 → 2026-03-31" in out


# ---------------------------------------------------------------------------
# Defensive close
# ---------------------------------------------------------------------------


def test_section_always_ends_with_focus_directive():
    """The 'keep the answer tight' instruction should always be the
    closing line of the section so Claude's drill response stays
    focused."""
    pointer = DataPointer(
        block_id="blk_abc",
        value="X",
        label="X",
        format="number",
        source_block_kind="kpi",
    )
    out = _build_data_pointer_section(pointer)
    assert out.rstrip().endswith(
        "Do not re-summarize the broader "
        "context unless required to explain the drill-down."
    )
