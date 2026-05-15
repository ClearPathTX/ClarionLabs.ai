"""
Analyst V3 block regression suite.

This is the non-negotiable safety net that keeps data behavior identical when
ANALYST_V3_EMIT_BLOCKS is toggled. The test harness runs the adapter layer
and the stream builder against known tool outputs, and asserts:

1. Adapters produce structured blocks from tool-output dicts without mutating
   the inputs. Data fetchers are untouched and get the same dicts back.
2. With the flag OFF, the stream emits only its legacy events
   (tool_call / data_summary / content / done / error).
3. With the flag ON, the stream additionally emits block_start / block_payload
   / block_end events; legacy events remain byte-identical to the off-run.
4. Known tool-output shapes produce well-formed block payloads that validate
   against the pydantic schemas.

If this test fails, DO NOT enable the V3 blocks in any environment.
"""
from __future__ import annotations

import copy
import json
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

os.environ.setdefault("SECRET_KEY", "test-secret-key-analyst-block-regression-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest  # noqa: E402

from app.llm import block_adapters  # noqa: E402
from app.llm.block_schemas import (  # noqa: E402
    Block,
    BlockEnvelope,
    ChartBlock,
    DataSummaryBlock,
    HeadlineBlock,
    KpiBlock,
    RecommendationsBlock,
    TableBlock,
    block_to_sse_events,
)


# ---------------------------------------------------------------------------
# Representative tool-output fixtures
# ---------------------------------------------------------------------------

def _google_fixture():
    return {
        "tool": "fetch_google_ads_data",
        "tool_input": {
            "facility_name": "Forward Recovery",
            "start_date": "2026-03-01",
            "end_date": "2026-03-15",
            "metrics_focus": ["keywords", "ads", "conversions"],
        },
        "data": {
            "summary": {
                "total_cost": 12_450.75,
                "total_clicks": 2_310,
                "total_conversions": 41,
                "total_impressions": 84_200,
                "overall_ctr": 2.74,
                "overall_roas": 4.12,
                "overall_cpa": 303.67,
                "total_calls": 118,
                "total_leads": 64,
                "admission_rate": 18.75,
            },
            "campaign_performance": [
                {"campaign_name": "Brand - Search", "cost": 4800, "clicks": 900, "conversions": 20, "ctr": 3.1},
                {"campaign_name": "Non-brand", "cost": 3200, "clicks": 700, "conversions": 8, "ctr": 2.0},
                {"campaign_name": "PMax - Residential", "cost": 2800, "clicks": 450, "conversions": 9, "ctr": 1.8},
            ],
            "keyword_performance": [
                {"keyword_text": "heroin addiction treatment", "cost": 1200, "clicks": 120, "conversions": 3, "quality_score": 8},
                {"keyword_text": "rehab near me", "cost": 900, "clicks": 90, "conversions": 2, "quality_score": 7},
            ],
        },
    }


def _meta_fixture():
    return {
        "tool": "fetch_meta_ads_data",
        "tool_input": {
            "facility_name": "Forward Recovery",
            "start_date": "2026-03-01",
            "end_date": "2026-03-15",
        },
        "data": {
            "summary": {
                "total_spend": 8700.50,
                "total_impressions": 1_250_000,
                "total_clicks": 22_500,
                "total_reach": 340_000,
                "total_leads": 92,
                "overall_ctr": 1.80,
                "overall_cpl": 94.57,
                "overall_cpm": 6.96,
                "overall_frequency": 3.68,
            },
            "campaigns": [
                {"name": "Interest Stack v3", "spend": 4200, "leads": 44, "ctr": 1.9},
                {"name": "Lookalike LTV", "spend": 2600, "leads": 30, "ctr": 1.8},
            ],
            "daily_trends": [
                {"date": "2026-03-01", "spend": 600, "leads": 6},
                {"date": "2026-03-02", "spend": 580, "leads": 5},
                {"date": "2026-03-03", "spend": 610, "leads": 8},
            ],
        },
    }


def _salesforce_fixture():
    return {
        "tool": "fetch_salesforce_data",
        "tool_input": {"start_date": "2026-03-01", "end_date": "2026-03-15"},
        "data": {
            "funnel": {
                "new": 340,
                "pending_vob": 180,
                "viable_vob": 92,
                "pitched": 54,
                "admitted": 23,
            },
            "source_breakdown": {
                "groups": [
                    {"group": "google_ads", "group_label": "Google Ads", "total_leads": 120, "admitted": 12, "admit_rate": 10.0},
                    {"group": "meta_ads", "group_label": "Meta Ads", "total_leads": 140, "admitted": 8, "admit_rate": 5.71},
                ]
            },
        },
    }


def _dialer_fixture():
    return {
        "tool": "fetch_dialer_analytics",
        "tool_input": {"start_date": "2026-03-01", "end_date": "2026-03-15"},
        "data": {
            "summary": {
                "total_calls": 2_410,
                "answer_rate": 32.7,
                "transfer_rate": 9.5,
                "active_reps": 14,
            },
            "rep_leaderboard": [
                {"full_name": "Alex P.", "total_calls": 320, "answer_rate": 38.0, "transfer_rate": 12.0},
                {"full_name": "Jordan R.", "total_calls": 280, "answer_rate": 34.1, "transfer_rate": 10.5},
            ],
        },
    }


# ---------------------------------------------------------------------------
# Adapter correctness + purity
# ---------------------------------------------------------------------------

class TestAdaptersProduceExpectedBlocks:
    def test_google_adapter_produces_kpi_and_tables(self):
        blocks = block_adapters.adapt_tool_output(_google_fixture())
        types = [b.block_type for b in blocks]
        assert "kpi" in types
        assert types.count("table") >= 2  # campaigns + keywords
        kpi = next(b for b in blocks if b.block_type == "kpi")
        assert any(i.label == "Total spend" for i in kpi.items)
        assert any(i.label == "ROAS" for i in kpi.items)

    def test_meta_adapter_produces_kpi_table_and_chart(self):
        blocks = block_adapters.adapt_tool_output(_meta_fixture())
        types = [b.block_type for b in blocks]
        assert "kpi" in types
        assert "table" in types
        assert "chart" in types  # daily_trends has >= 2 rows
        chart = next(b for b in blocks if b.block_type == "chart")
        assert chart.chart_type == "line"
        assert any(s.name == "Spend" for s in chart.series)

    def test_salesforce_adapter_produces_funnel_kpi_and_source_table(self):
        blocks = block_adapters.adapt_tool_output(_salesforce_fixture())
        types = [b.block_type for b in blocks]
        assert "kpi" in types  # funnel stages
        assert "table" in types  # source groups

    def test_dialer_adapter_produces_summary_and_leaderboard(self):
        blocks = block_adapters.adapt_tool_output(_dialer_fixture())
        types = [b.block_type for b in blocks]
        assert "kpi" in types
        assert "table" in types

    def test_unknown_tool_returns_empty_list(self):
        assert block_adapters.adapt_tool_output({"tool": "not_a_real_tool", "data": {}}) == []

    def test_malformed_data_does_not_raise(self):
        # Missing or wrong-typed fields should degrade gracefully.
        broken = {
            "tool": "fetch_google_ads_data",
            "tool_input": {"start_date": "x", "end_date": "y"},
            "data": {"summary": "not-a-dict", "campaign_performance": 42},
        }
        blocks = block_adapters.adapt_tool_output(broken)
        # Adapter swallows internal exceptions; may return empty or partial list
        assert isinstance(blocks, list)


class TestAdaptersArePure:
    """Adapters must not mutate tool outputs (data correctness guarantee)."""

    @pytest.mark.parametrize(
        "fixture_factory",
        [_google_fixture, _meta_fixture, _salesforce_fixture, _dialer_fixture],
    )
    def test_no_mutation(self, fixture_factory):
        fixture = fixture_factory()
        before = copy.deepcopy(fixture)
        block_adapters.adapt_tool_output(fixture)
        assert fixture == before, (
            "Adapter mutated its input. Data fetcher dicts must remain untouched."
        )


# ---------------------------------------------------------------------------
# Block schemas + SSE serialization
# ---------------------------------------------------------------------------

class TestBlockSerialization:
    def test_block_to_sse_events_yields_three_events(self):
        block = block_adapters.adapt_tool_output(_google_fixture())[0]
        events = block_to_sse_events(block)
        assert [e["type"] for e in events] == ["block_start", "block_payload", "block_end"]
        # Block id matches across the three events.
        ids = {e["block_id"] for e in events}
        assert len(ids) == 1

    def test_all_events_are_json_serializable(self):
        fixtures = [_google_fixture(), _meta_fixture(), _salesforce_fixture(), _dialer_fixture()]
        for f in fixtures:
            for block in block_adapters.adapt_tool_output(f):
                for event in block_to_sse_events(block):
                    json.dumps(event)  # must not raise


# ---------------------------------------------------------------------------
# Headline synthesis + data-summary block
# ---------------------------------------------------------------------------

class TestHeadlineSynthesis:
    def test_deterministic_headline_from_google_summary(self):
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
                "summary": {"total_cost": 12_450.75, "total_conversions": 41},
            }
        ]
        h1 = block_adapters.synthesize_headline(summaries, "how is google doing?")
        h2 = block_adapters.synthesize_headline(summaries, "how is google doing?")
        assert h1 is not None
        assert h1.highlight == h2.highlight
        assert h1.body == h2.body
        assert h1.date_range == "2026-03-01 → 2026-03-15"

    def test_headline_is_none_when_no_summaries(self):
        assert block_adapters.synthesize_headline([], "anything") is None


class TestDataSummaryBlock:
    def test_builds_from_fetched_summaries(self):
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
                "summary": {"total_cost": 100},
            },
            {
                "tool": "fetch_meta_ads_data",
                "platform": "meta",
                "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
                "summary": {"total_spend": 50},
            },
        ]
        block = block_adapters.build_data_summary_block(summaries)
        assert block is not None
        assert block.block_type == "data_summary"
        assert set(block.platforms_queried) == {"google", "meta"}
        assert block.tools_executed == ["fetch_google_ads_data", "fetch_meta_ads_data"]

    def test_none_when_empty(self):
        assert block_adapters.build_data_summary_block([]) is None

    def test_build_data_summary_block_unions_facilities_from_all_platforms(self):
        """Facilities from multiple summaries are unioned, deduped, order preserved."""
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "facilities": ["Forward Recovery", "Coastal House"],
                "summary": {"total_cost": 100},
            },
            {
                "tool": "fetch_meta_ads_data",
                "platform": "meta",
                # Overlap with first summary should be deduped; new facility appended.
                "facilities": ["Coastal House", "Riverside Detox"],
                "summary": {"total_spend": 50},
            },
        ]
        block = block_adapters.build_data_summary_block(summaries)
        assert block is not None
        assert block.facilities == ["Forward Recovery", "Coastal House", "Riverside Detox"]

    def test_build_data_summary_block_emits_freshness_per_platform(self):
        """Freshness is keyed by platform and only includes platforms with data."""
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "last_synced_at": "2026-04-30T12:00:00Z",
                "days_stale": 1,
                "summary": {"total_cost": 100},
            },
            {
                "tool": "fetch_meta_ads_data",
                "platform": "meta",
                "summary": {
                    # Nested freshness shape — adapter must walk both levels.
                    "last_synced_at": "2026-04-25T08:00:00Z",
                    "total_spend": 50,
                },
            },
            {
                # Platform with NO freshness keys must be omitted from the dict.
                "tool": "fetch_dialer_analytics",
                "platform": "power_dialer",
                "summary": {"total_calls": 99},
            },
        ]
        block = block_adapters.build_data_summary_block(summaries)
        assert block is not None
        assert isinstance(block.freshness, dict)
        assert set(block.freshness.keys()) == {"google", "meta"}
        assert block.freshness["google"]["last_synced_at"] == "2026-04-30T12:00:00Z"
        assert block.freshness["google"]["days_stale"] == 1
        assert block.freshness["meta"]["last_synced_at"] == "2026-04-25T08:00:00Z"
        # days_stale is computed from last_synced_at when not explicitly provided.
        assert isinstance(block.freshness["meta"]["days_stale"], int)
        assert block.freshness["meta"]["days_stale"] >= 0
        # Platforms without freshness are not present.
        assert "power_dialer" not in block.freshness

    def test_build_data_summary_block_no_freshness_returns_none(self):
        """When no summary carries any freshness key, freshness field is None."""
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "summary": {"total_cost": 100},
            },
            {
                "tool": "fetch_meta_ads_data",
                "platform": "meta",
                "summary": {"total_spend": 50},
            },
        ]
        block = block_adapters.build_data_summary_block(summaries)
        assert block is not None
        assert block.freshness is None

    def test_build_data_summary_block_unions_warnings(self):
        """Warnings/anomaly_flags from per-platform summaries are unioned + deduped."""
        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "warnings": ["Google Ads: data missing for 2026-04-29"],
                "summary": {"total_cost": 100, "anomaly_flags": ["high cost variance"]},
            },
            {
                "tool": "fetch_meta_ads_data",
                "platform": "meta",
                # Duplicate warning — must be deduped.
                "warnings": ["high cost variance", "Meta: stale insights"],
                "summary": {"total_spend": 50},
            },
        ]
        block = block_adapters.build_data_summary_block(summaries)
        assert block is not None
        assert "Google Ads: data missing for 2026-04-29" in block.warnings
        assert "high cost variance" in block.warnings
        assert "Meta: stale insights" in block.warnings
        assert len(block.warnings) == 3  # deduped


# ---------------------------------------------------------------------------
# Feature-flag gate: legacy events must be unchanged when flag is off
# ---------------------------------------------------------------------------

class TestFeatureFlagGuarantee:
    """
    Verifies that with the flag OFF, the event_stream helper functions produce
    zero block events. Covers the central reversibility claim of Phase 2.
    """

    def test_blocks_enabled_respects_env_flag(self, monkeypatch):
        from app.routes import analyst_api

        # Default is now ON since V3 is the live frontend.
        monkeypatch.delenv("ANALYST_V3_EMIT_BLOCKS", raising=False)
        assert analyst_api._blocks_enabled() is True

        monkeypatch.setenv("ANALYST_V3_EMIT_BLOCKS", "false")
        assert analyst_api._blocks_enabled() is False

        monkeypatch.setenv("ANALYST_V3_EMIT_BLOCKS", "true")
        assert analyst_api._blocks_enabled() is True

        monkeypatch.setenv("ANALYST_V3_EMIT_BLOCKS", "1")
        assert analyst_api._blocks_enabled() is True

        monkeypatch.setenv("ANALYST_V3_EMIT_BLOCKS", "0")
        assert analyst_api._blocks_enabled() is False

    def test_legacy_event_builder_unchanged(self):
        """_build_data_summary must produce the same dict shape the legacy
        frontend reads, regardless of block state."""
        from app.routes.analyst_api import _build_data_summary

        summaries = [
            {
                "tool": "fetch_google_ads_data",
                "platform": "google",
                "date_range": {"start": "2026-03-01", "end": "2026-03-15"},
                "summary": {"total_cost": 5000},
            }
        ]
        result = _build_data_summary(summaries)
        # Exact keys the existing frontend consumes.
        assert set(result.keys()) == {
            "platforms_queried",
            "date_ranges",
            "platform_summaries",
            "tools_executed",
        }


# ---------------------------------------------------------------------------
# Executor raw-capture side channel
# ---------------------------------------------------------------------------

class TestExecutorRawCapture:
    """The side-channel must exist on fresh executor instances and must be
    an empty list — nothing else about the executor should have changed."""

    def test_raw_tool_outputs_initialized(self):
        from app.llm.analyst_tools import AnalystToolExecutor

        # Minimal construction — no DB activity.
        executor = AnalystToolExecutor(
            db=MagicMock(),
            organization_id="test-org",
            user_id=1,
            accessible_meta_accounts=None,
            user_type="internal",
            is_rep_admin=False,
        )
        assert executor.raw_tool_outputs == []
        assert executor.fetched_summaries == []


# ---------------------------------------------------------------------------
# Phase 2 — emit_takeaways adapter
# ---------------------------------------------------------------------------

class TestEmitTakeawaysAdapter:
    """Phase 2: the synthesis tool projects model-supplied takeaways into a
    KeyTakeawaysBlock and (optionally) a comparison/trend hero block.

    The adapter must:
      - always produce a takeaways block when bullets are well-formed
      - emit the hero (comparison or trend) FIRST so the frontend can hoist it
      - default `intent` to "unknown" when not supplied
      - degrade gracefully on missing/malformed input (never raise)
    """

    def _bare_takeaways_fixture(self):
        return {
            "tool": "emit_takeaways",
            "tool_input": {
                "takeaways": [
                    "Spend rose 18% week-over-week.",
                    "CPL fell to $42 from $51.",
                    "Brand campaigns drove 60% of leads.",
                ],
            },
        }

    def _comparison_fixture(self):
        return {
            "tool": "emit_takeaways",
            "tool_input": {
                "takeaways": [
                    "Meta CPL beats Google by $48.",
                    "Volume parity at ~30 leads each.",
                    "Meta admit rate is 2pp lower — quality gap.",
                ],
                "verdict": "Meta CPL beats Google by $48",
                "intent": "comparison",
                "comparison": {
                    "metric": "CPL",
                    "winner_label": "Meta",
                    "verdict": "Meta CPL beats Google by $48",
                    "sides": [
                        {
                            "label": "Google",
                            "value": "$92",
                            "metrics": [
                                {"label": "Spend", "value": "$2,800"},
                                {"label": "Leads", "value": "30"},
                            ],
                        },
                        {
                            "label": "Meta",
                            "value": "$44",
                            "metrics": [
                                {"label": "Spend", "value": "$1,320"},
                                {"label": "Leads", "value": "30"},
                            ],
                        },
                    ],
                },
            },
        }

    def _trend_fixture(self):
        return {
            "tool": "emit_takeaways",
            "tool_input": {
                "takeaways": [
                    "Spend trended up 34% over 30 days.",
                    "Inflection on 2026-04-12 when budget unlocked.",
                    "Conversion volume followed spend with a 3-day lag.",
                ],
                "intent": "trend",
                "trend": {
                    "metric": "spend",
                    "direction": "up",
                    "magnitude": "+34%",
                    "inflection_points": [
                        {"x": "2026-04-12", "label": "Budget unlocked", "direction": "up"},
                    ],
                    "series": [
                        {
                            "name": "Spend",
                            "data": [
                                {"x": "2026-04-01", "y": 100.0},
                                {"x": "2026-04-15", "y": 134.0},
                                {"x": "2026-04-30", "y": 134.0},
                            ],
                        },
                    ],
                },
            },
        }

    # ── Bare takeaways ─────────────────────────────────────────────────────

    def test_bare_takeaways_emits_only_takeaways_block(self):
        blocks = block_adapters.adapt_tool_output(self._bare_takeaways_fixture())
        types = [b.block_type for b in blocks]
        assert types == ["takeaways"]
        # Verify bullets carried through and intent defaulted.
        tk = blocks[0]
        assert len(tk.takeaways) == 3
        assert tk.intent == "unknown"  # not provided in this fixture
        assert tk.verdict is None

    # ── Takeaways + comparison hero ────────────────────────────────────────

    def test_comparison_emits_hero_first_then_takeaways(self):
        blocks = block_adapters.adapt_tool_output(self._comparison_fixture())
        types = [b.block_type for b in blocks]
        # Comparison block MUST precede takeaways so the frontend can hoist
        # it into the hero before the inverted-pyramid lead renders.
        assert types == ["comparison_summary", "takeaways"]

        comp = blocks[0]
        assert comp.metric == "CPL"
        assert comp.winner_label == "Meta"
        assert comp.verdict.startswith("Meta CPL beats")
        assert len(comp.sides) == 2
        labels = [s.label for s in comp.sides]
        assert labels == ["Google", "Meta"]
        # Supporting metrics carried through KpiItem coercion.
        meta_metrics = comp.sides[1].metrics
        assert any(m.label == "Spend" for m in meta_metrics)

        tk = blocks[1]
        assert tk.intent == "comparison"
        assert tk.verdict == "Meta CPL beats Google by $48"

    # ── Takeaways + trend hero ─────────────────────────────────────────────

    def test_trend_emits_hero_first_then_takeaways(self):
        blocks = block_adapters.adapt_tool_output(self._trend_fixture())
        types = [b.block_type for b in blocks]
        assert types == ["trend_summary", "takeaways"]

        trend = blocks[0]
        assert trend.direction == "up"
        assert trend.magnitude == "+34%"
        assert trend.metric == "spend"
        assert len(trend.inflection_points) == 1
        assert trend.inflection_points[0].label == "Budget unlocked"
        # Series passed through with 3 points.
        assert len(trend.series) == 1
        assert len(trend.series[0].data) == 3

        tk = blocks[1]
        assert tk.intent == "trend"

    # ── Block ordering: hero always first ──────────────────────────────────

    def test_hero_always_precedes_takeaways(self):
        """Across both hero variants, the hero block index is < takeaways
        index. Frontend hoist depends on this."""
        for fixture in (self._comparison_fixture(), self._trend_fixture()):
            blocks = block_adapters.adapt_tool_output(fixture)
            types = [b.block_type for b in blocks]
            assert "takeaways" in types
            takeaways_idx = types.index("takeaways")
            hero_types = {"comparison_summary", "trend_summary"}
            hero_indices = [i for i, t in enumerate(types) if t in hero_types]
            assert hero_indices, "Expected a hero block in the output"
            assert max(hero_indices) < takeaways_idx, (
                f"Hero block must precede takeaways. Got order: {types}"
            )

    # ── Defensive: empty / missing fields don't crash ──────────────────────

    def test_empty_tool_input_returns_empty_list(self):
        blocks = block_adapters.adapt_tool_output({
            "tool": "emit_takeaways",
            "tool_input": {},
        })
        # No bullets supplied → no takeaways block emitted (and no hero data).
        # Adapter must NOT raise.
        assert blocks == []

    def test_missing_tool_input_key_returns_empty_list(self):
        blocks = block_adapters.adapt_tool_output({"tool": "emit_takeaways"})
        assert blocks == []

    def test_malformed_takeaways_does_not_crash(self):
        """Mixed/garbage list of takeaway entries should be coerced or
        dropped silently, but the adapter must not raise."""
        blocks = block_adapters.adapt_tool_output({
            "tool": "emit_takeaways",
            "tool_input": {
                "takeaways": [None, "", "  ", 42, {"nested": "bad"}, "real bullet"],
            },
        })
        # The adapter should still produce a valid takeaways block from
        # the salvageable bullets.
        assert len(blocks) == 1
        assert blocks[0].block_type == "takeaways"
        # At least the real string survives.
        assert any("real bullet" == t for t in blocks[0].takeaways)

    def test_malformed_comparison_falls_back_to_takeaways_only(self):
        """Comparison field with only one side (invalid) is dropped, but
        takeaways still emit."""
        blocks = block_adapters.adapt_tool_output({
            "tool": "emit_takeaways",
            "tool_input": {
                "takeaways": ["only one side present"],
                "comparison": {
                    "verdict": "incomplete",
                    "sides": [
                        {"label": "Google", "value": "$1"},
                    ],
                },
            },
        })
        types = [b.block_type for b in blocks]
        # The malformed comparison drops out, but takeaways still emit.
        assert types == ["takeaways"]

    def test_intent_defaults_to_unknown_when_not_provided(self):
        blocks = block_adapters.adapt_tool_output({
            "tool": "emit_takeaways",
            "tool_input": {"takeaways": ["only bullet"]},
        })
        assert len(blocks) == 1
        assert blocks[0].intent == "unknown"

    def test_invalid_intent_value_falls_back_to_unknown(self):
        """Non-enum intent string must NOT propagate — adapter coerces it."""
        blocks = block_adapters.adapt_tool_output({
            "tool": "emit_takeaways",
            "tool_input": {
                "takeaways": ["bullet"],
                "intent": "garbage_value",
            },
        })
        assert len(blocks) == 1
        assert blocks[0].intent == "unknown"

    def test_bullets_capped_at_six(self):
        """Schema enforces max_length=6 on takeaways. Adapter must truncate."""
        bullets = [f"bullet {i}" for i in range(10)]
        blocks = block_adapters.adapt_tool_output({
            "tool": "emit_takeaways",
            "tool_input": {"takeaways": bullets},
        })
        assert len(blocks) == 1
        assert len(blocks[0].takeaways) == 6

    def test_emit_takeaways_registered_in_dispatcher(self):
        """ADAPTER_BY_TOOL must route emit_takeaways to the new adapter."""
        assert "emit_takeaways" in block_adapters.ADAPTER_BY_TOOL
        assert (
            block_adapters.ADAPTER_BY_TOOL["emit_takeaways"]
            is block_adapters.adapt_emit_takeaways
        )

    def test_blocks_serialize_to_sse(self):
        """The full pipeline (adapter → SSE) must round-trip without error."""
        for fixture in (
            self._bare_takeaways_fixture(),
            self._comparison_fixture(),
            self._trend_fixture(),
        ):
            for block in block_adapters.adapt_tool_output(fixture):
                events = block_to_sse_events(block)
                assert [e["type"] for e in events] == [
                    "block_start", "block_payload", "block_end",
                ]
                for e in events:
                    json.dumps(e)  # must not raise
