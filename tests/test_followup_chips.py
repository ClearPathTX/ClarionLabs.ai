"""
Phase 5 Track C1 — backend follow-up chips adapter tests.

Covers:
  - JSON parsing of Claude's `<follow_up_chips>...</follow_up_chips>` tail block
  - Gating on `fetched_summaries` (skip on conversational turns)
  - Graceful degradation on malformed JSON / missing tag (returns None, no raise)
  - DataPointer coercion + fallback for malformed pointers
  - auto_submit defaulting + label truncation
  - Streaming-filter tag stripping (no raw `<follow_up_chips>` in user text)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Stub optional observability packages before any app imports.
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

os.environ.setdefault("SECRET_KEY", "test-secret-key-followup-chips-min-32-chars-padding")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.llm.block_adapters import (  # noqa: E402
    build_follow_up_chips_block,
    extract_follow_up_chips_json,
    strip_follow_up_chips_tag,
)
from app.llm.block_schemas import (  # noqa: E402
    FollowUpChipsBlock,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _summary_with_data():
    """Non-empty fetched_summaries — represents a data turn."""
    return [
        {
            "tool": "fetch_google_ads_data",
            "platform": "google",
            "summary": {"total_cost": 12_450.75, "total_clicks": 2_310},
            "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
        }
    ]


_VALID_TAIL = (
    "<follow_up_chips>"
    '{"chips": ['
    '{"label": "Compare to last month", '
    '"prefilled_query": "Compare these results against the prior 30-day window.", '
    '"auto_submit": true},'
    '{"label": "Drill into Brand - Search", '
    '"prefilled_query": "Show keyword-level performance for Brand - Search.", '
    '"context_data_pointer": {"block_id": "blk_abc", "value": "$4,800", '
    '"label": "Brand - Search · Spend", "format": "currency", '
    '"source_block_kind": "table", "entity_type": "campaign", '
    '"entity_name": "Brand - Search", '
    '"date_range": {"start": "2026-03-01", "end": "2026-03-15"}}, '
    '"auto_submit": true},'
    '{"label": "Which keywords waste spend?", '
    '"prefilled_query": "Which keywords have spend with zero conversions?"}'
    "]}"
    "</follow_up_chips>"
)


_RESPONSE_WITH_VALID_TAIL = (
    "Here is the breakdown for Google Ads in March:\n\n"
    "* Spend: $12,450\n"
    "* Clicks: 2,310\n\n"
    + _VALID_TAIL
)


# ---------------------------------------------------------------------------
# extract_follow_up_chips_json — tag detection
# ---------------------------------------------------------------------------

class TestExtractFollowUpChipsJson:
    def test_extracts_inner_json_from_well_formed_tag(self):
        raw = extract_follow_up_chips_json(_RESPONSE_WITH_VALID_TAIL)
        assert raw is not None
        assert raw.startswith("{")
        assert '"chips"' in raw

    def test_returns_none_when_tag_absent(self):
        assert extract_follow_up_chips_json("Plain narrative response.") is None

    def test_returns_none_for_empty_input(self):
        assert extract_follow_up_chips_json("") is None
        assert extract_follow_up_chips_json(None) is None  # type: ignore[arg-type]

    def test_handles_multiline_tag(self):
        text = (
            "Some narration.\n"
            "<follow_up_chips>\n"
            '{\n  "chips": [\n    {"label": "Hi",\n     "prefilled_query": "Hi?"}\n  ]\n}\n'
            "</follow_up_chips>\n"
        )
        raw = extract_follow_up_chips_json(text)
        assert raw is not None
        assert '"chips"' in raw


# ---------------------------------------------------------------------------
# strip_follow_up_chips_tag — make sure raw tag never bleeds into UI text
# ---------------------------------------------------------------------------

class TestStripFollowUpChipsTag:
    def test_removes_complete_tag(self):
        out = strip_follow_up_chips_tag(_RESPONSE_WITH_VALID_TAIL)
        assert "<follow_up_chips>" not in out
        assert "</follow_up_chips>" not in out
        assert "Here is the breakdown" in out  # narration preserved

    def test_no_op_when_tag_absent(self):
        text = "Just markdown content."
        assert strip_follow_up_chips_tag(text) == text

    def test_handles_none_input_gracefully(self):
        assert strip_follow_up_chips_tag("") == ""


# ---------------------------------------------------------------------------
# build_follow_up_chips_block — full happy path + parser failure modes
# ---------------------------------------------------------------------------

class TestBuildFollowUpChipsBlock:
    def test_well_formed_json_returns_typed_block(self):
        block = build_follow_up_chips_block(
            _RESPONSE_WITH_VALID_TAIL, _summary_with_data()
        )
        assert isinstance(block, FollowUpChipsBlock)
        assert block.block_type == "follow_up_chips"
        assert 1 <= len(block.chips) <= 5
        # Pointer-carrying chip preserved.
        pointer_chips = [c for c in block.chips if c.context_data_pointer is not None]
        assert len(pointer_chips) == 1
        assert pointer_chips[0].context_data_pointer.entity_name == "Brand - Search"
        # auto_submit defaults to True when omitted.
        last_chip = block.chips[-1]
        assert last_chip.auto_submit is True

    def test_malformed_json_returns_none_no_exception(self):
        bad = (
            "Narration.\n"
            "<follow_up_chips>{this is not, valid json,}</follow_up_chips>"
        )
        block = build_follow_up_chips_block(bad, _summary_with_data())
        assert block is None

    def test_missing_tag_returns_none(self):
        block = build_follow_up_chips_block(
            "Just narration with no chips tag.", _summary_with_data()
        )
        assert block is None

    def test_gating_empty_fetched_summaries_returns_none(self):
        # Even with valid JSON, no fetched data → no chips block.
        block = build_follow_up_chips_block(_RESPONSE_WITH_VALID_TAIL, [])
        assert block is None

    def test_gating_data_turn_with_valid_json_returns_block(self):
        block = build_follow_up_chips_block(
            _RESPONSE_WITH_VALID_TAIL, _summary_with_data()
        )
        assert block is not None
        assert isinstance(block, FollowUpChipsBlock)

    def test_chips_field_not_list_returns_none(self):
        text = '<follow_up_chips>{"chips": "not-a-list"}</follow_up_chips>'
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is None

    def test_zero_well_formed_chips_returns_none(self):
        # All chips are missing label or prefilled_query.
        text = (
            "<follow_up_chips>"
            '{"chips": [{"label": "ok"}, {"prefilled_query": "missing label"}, '
            '{"label": "", "prefilled_query": "empty label"}]}'
            "</follow_up_chips>"
        )
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is None

    def test_caps_at_five_chips(self):
        # Build 8 valid chips and assert the block contains at most 5.
        chip_entries = ", ".join(
            f'{{"label": "Chip {i}", "prefilled_query": "Q {i}?"}}' for i in range(8)
        )
        text = f'<follow_up_chips>{{"chips": [{chip_entries}]}}</follow_up_chips>'
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is not None
        assert len(block.chips) == 5

    def test_auto_submit_defaults_to_true_when_omitted(self):
        text = (
            "<follow_up_chips>"
            '{"chips": [{"label": "X", "prefilled_query": "Q?"}]}'
            "</follow_up_chips>"
        )
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is not None
        assert block.chips[0].auto_submit is True

    def test_auto_submit_false_is_respected(self):
        text = (
            "<follow_up_chips>"
            '{"chips": [{"label": "X", "prefilled_query": "Q?", "auto_submit": false}]}'
            "</follow_up_chips>"
        )
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is not None
        assert block.chips[0].auto_submit is False

    def test_label_longer_than_40_chars_is_truncated(self):
        long_label = "A" * 80
        text = (
            "<follow_up_chips>"
            '{"chips": [{"label": "' + long_label + '", "prefilled_query": "Q?"}]}'
            "</follow_up_chips>"
        )
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is not None
        assert len(block.chips[0].label) <= 40

    def test_malformed_data_pointer_falls_back_to_no_pointer(self):
        # Pointer is missing required fields (block_id, source_block_kind);
        # the chip should still survive, just without the pointer.
        text = (
            "<follow_up_chips>"
            '{"chips": [{"label": "X", "prefilled_query": "Q?", '
            '"context_data_pointer": {"value": "$1", "label": "x"}}]}'
            "</follow_up_chips>"
        )
        block = build_follow_up_chips_block(text, _summary_with_data())
        assert block is not None
        assert block.chips[0].context_data_pointer is None

    @pytest.mark.parametrize(
        "response_text,fetched,expected_block",
        [
            (_RESPONSE_WITH_VALID_TAIL, [], False),  # gating
            ("", _summary_with_data(), False),  # empty text
            ("no tag here", _summary_with_data(), False),  # no tag
            (
                "<follow_up_chips>not json</follow_up_chips>",
                _summary_with_data(),
                False,
            ),  # malformed
            (_RESPONSE_WITH_VALID_TAIL, _summary_with_data(), True),  # happy path
        ],
    )
    def test_emission_gating_matrix(self, response_text, fetched, expected_block):
        block = build_follow_up_chips_block(response_text, fetched)
        if expected_block:
            assert isinstance(block, FollowUpChipsBlock)
        else:
            assert block is None
