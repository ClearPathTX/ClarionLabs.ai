"""Phase 8 Track A1 — chart_annotations_grounding tests.

Pure-function tests against the renderer + window-extraction helper +
silent-on-failure contract. End-to-end DB integration is exercised by the
route tests; here we verify the deterministic units.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.llm.chart_annotations_grounding import (
    _build_chart_annotations_section,
    _coerce_datetime,
    _extract_windows,
    _parse_range_entry,
    _render,
)


def _utc(*args, **kwargs):
    return datetime(*args, **kwargs, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# _coerce_datetime
# ---------------------------------------------------------------------------

def test_coerce_iso_string():
    assert _coerce_datetime("2026-05-06T12:00:00+00:00") == _utc(2026, 5, 6, 12)


def test_coerce_z_suffix():
    assert _coerce_datetime("2026-05-06T12:00:00Z") == _utc(2026, 5, 6, 12)


def test_coerce_date_only():
    assert _coerce_datetime("2026-05-06") == _utc(2026, 5, 6)


def test_coerce_datetime_passthrough():
    assert _coerce_datetime(_utc(2026, 5, 6)) == _utc(2026, 5, 6)


def test_coerce_naive_datetime_becomes_utc():
    naive = datetime(2026, 5, 6, 10)
    out = _coerce_datetime(naive)
    assert out == _utc(2026, 5, 6, 10)


def test_coerce_garbage_returns_none():
    assert _coerce_datetime("not-a-date") is None
    assert _coerce_datetime(None) is None
    assert _coerce_datetime(12345) is None
    assert _coerce_datetime("") is None


# ---------------------------------------------------------------------------
# _parse_range_entry
# ---------------------------------------------------------------------------

def test_parse_range_with_start_end():
    pair = _parse_range_entry({"start": "2026-05-01", "end": "2026-05-07"})
    assert pair == (_utc(2026, 5, 1), _utc(2026, 5, 7))


def test_parse_range_with_from_to():
    pair = _parse_range_entry({"from": "2026-05-01", "to": "2026-05-07"})
    assert pair == (_utc(2026, 5, 1), _utc(2026, 5, 7))


def test_parse_range_rejects_inverted_window():
    assert _parse_range_entry({"start": "2026-05-07", "end": "2026-05-01"}) is None


def test_parse_range_rejects_missing_keys():
    assert _parse_range_entry({"start": "2026-05-01"}) is None
    assert _parse_range_entry({}) is None
    assert _parse_range_entry("not-a-dict") is None


# ---------------------------------------------------------------------------
# _extract_windows
# ---------------------------------------------------------------------------

def test_extract_from_data_summary_date_ranges():
    data_summary = {
        "date_ranges": [
            {"start": "2026-05-01", "end": "2026-05-07"},
            {"start": "2026-05-15", "end": "2026-05-22"},
        ]
    }
    windows = _extract_windows(data_summary, None)
    assert len(windows) == 2
    assert windows[0] == (_utc(2026, 5, 1), _utc(2026, 5, 7))


def test_extract_from_data_summary_string_json():
    data_summary = json.dumps({"date_ranges": [{"start": "2026-05-01", "end": "2026-05-07"}]})
    windows = _extract_windows(data_summary, None)
    assert len(windows) == 1


def test_extract_from_time_window_only():
    windows = _extract_windows(None, {"start": "2026-05-01", "end": "2026-05-07"})
    assert len(windows) == 1


def test_extract_combines_both_sources():
    data_summary = {"date_ranges": [{"start": "2026-05-01", "end": "2026-05-07"}]}
    time_window = {"start": "2026-06-01", "end": "2026-06-07"}
    windows = _extract_windows(data_summary, time_window)
    assert len(windows) == 2


def test_extract_silent_on_no_sources():
    assert _extract_windows(None, None) == []
    assert _extract_windows({}, None) == []
    assert _extract_windows({"date_ranges": "not-a-list"}, None) == []


def test_extract_skips_bad_entries_in_list():
    data_summary = {
        "date_ranges": [
            {"start": "2026-05-01", "end": "2026-05-07"},
            {"start": "garbage"},
            "not-a-dict",
            {"start": "2026-06-01", "end": "2026-06-07"},
        ]
    }
    windows = _extract_windows(data_summary, None)
    # 2 valid entries kept; 2 garbage silently skipped.
    assert len(windows) == 2


# ---------------------------------------------------------------------------
# _render
# ---------------------------------------------------------------------------

def _ann(**kwargs):
    """Build a SimpleNamespace mimicking a SQLAlchemy row."""
    defaults = {
        "id": 1,
        "label": "Budget paused",
        "description": "Pulled the Phoenix Search budget while we restock landing pages.",
        "starts_at": _utc(2026, 5, 15, 14),
        "ends_at": None,
        "platform": "google",
        "entity_type": "campaign",
        "entity_id": "Phoenix Search",
        "category": "pause",
        "author_user_id": 7,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_render_includes_marker_header():
    out = _render([_ann()])
    assert "OPERATIONAL CONTEXT" in out
    assert "USER-FLAGGED EVENTS" in out


def test_render_single_point_uses_starts_at_only():
    out = _render([_ann(ends_at=None)])
    # No arrow `→` since there's no end timestamp.
    assert "→" not in out


def test_render_range_includes_arrow():
    out = _render([_ann(ends_at=_utc(2026, 5, 17, 9))])
    assert "→" in out


def test_render_includes_category_label_not_raw_enum():
    out = _render([_ann(category="budget_change")])
    assert "Budget change" in out
    assert "[Budget change]" in out


def test_render_falls_back_to_raw_category_for_unknown():
    out = _render([_ann(category="custom_category")])
    assert "custom_category" in out


def test_render_includes_scope_when_entity_set():
    out = _render([_ann(platform="meta", entity_type="campaign", entity_id="abc")])
    assert "platform=meta" in out
    assert "campaign=abc" in out


def test_render_omits_scope_when_cross_org():
    out = _render([_ann(platform=None, entity_type=None, entity_id=None)])
    assert "platform=" not in out
    assert "campaign=" not in out


def test_render_truncates_long_description():
    long_desc = "x" * 1000
    out = _render([_ann(description=long_desc)])
    # 280-char cap + ellipsis; full 1000 must NOT appear.
    assert "x" * 1000 not in out
    assert "…" in out


def test_render_omits_description_block_when_empty():
    out = _render([_ann(description=None)])
    assert "Pulled the Phoenix" not in out


def test_render_truncation_notice_only_when_flagged():
    out_clean = _render([_ann()], truncated=False)
    out_truncated = _render([_ann()], truncated=True)
    assert "More than" not in out_clean
    assert "More than" in out_truncated


# ---------------------------------------------------------------------------
# _build_chart_annotations_section — silent failure contract
# ---------------------------------------------------------------------------

def _stub_db_returning(message_row, annotation_rows=()):
    """Return a MagicMock Session whose two `execute()` calls return the
    message lookup row, then the annotation list."""
    db = MagicMock()
    msg_result = MagicMock()
    msg_result.first.return_value = message_row
    ann_result = MagicMock()
    ann_result.fetchall.return_value = list(annotation_rows)
    db.execute.side_effect = [msg_result, ann_result]
    return db


def test_grounding_silent_when_org_id_none():
    db = MagicMock()
    out = _build_chart_annotations_section(db, None, 42)
    assert out == ""
    db.execute.assert_not_called()


def test_grounding_silent_when_conversation_id_none():
    db = MagicMock()
    out = _build_chart_annotations_section(db, "org", None)
    assert out == ""
    db.execute.assert_not_called()


def test_grounding_silent_when_no_message_found():
    db = _stub_db_returning(message_row=None)
    out = _build_chart_annotations_section(db, "org", 42)
    assert out == ""


def test_grounding_silent_when_no_windows_extractable():
    msg = SimpleNamespace(id=1, data_summary=None, time_window=None)
    db = _stub_db_returning(message_row=msg)
    out = _build_chart_annotations_section(db, "org", 42)
    assert out == ""


def test_grounding_silent_when_no_annotations_overlap():
    msg = SimpleNamespace(
        id=1,
        data_summary={"date_ranges": [{"start": "2026-05-01", "end": "2026-05-07"}]},
        time_window=None,
    )
    db = _stub_db_returning(message_row=msg, annotation_rows=())
    out = _build_chart_annotations_section(db, "org", 42)
    assert out == ""


def test_grounding_renders_when_annotations_present():
    msg = SimpleNamespace(
        id=1,
        data_summary={"date_ranges": [{"start": "2026-05-01", "end": "2026-05-31"}]},
        time_window=None,
    )
    db = _stub_db_returning(message_row=msg, annotation_rows=[_ann()])
    out = _build_chart_annotations_section(db, "org", 42)
    assert "OPERATIONAL CONTEXT" in out
    assert "Phoenix Search" in out


def test_grounding_silent_on_db_exception_in_message_lookup():
    db = MagicMock()
    db.execute.side_effect = RuntimeError("boom")
    out = _build_chart_annotations_section(db, "org", 42)
    assert out == ""
