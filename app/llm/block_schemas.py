"""
Structured block schemas for the Analyst V3 SSE stream.

A "block" is a typed projection of an already-fetched tool-output dict into a
shape the frontend can render as a real component (chart, table, KPI grid,
recommendation card, etc.) and persist as a pinned artifact.

Blocks are ADDITIVE: they do not replace the markdown `content` stream Claude
writes. The backend emits block events alongside narration text. Clients that
don't speak the new contract continue to get the identical markdown they
always have.
"""
from __future__ import annotations

from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field


BlockType = Literal[
    "headline",
    "kpi",
    "table",
    "chart",
    "recommendations",
    "data_summary",
    "methodology_callout",
    "takeaways",
    "comparison_summary",
    "trend_summary",
    "follow_up_chips",
    # Conversational frame around the structured answer. Renders as light
    # narration so the response reads like a thought, not a dashboard.
    "conversational_opener",
    "conversational_bridge",
    "conversational_outro",
]


# Phase 2: response-template intents. Keep in lockstep with
# QueryIntent in app/llm/query_classifier.py and TS QueryIntent in
# Front_End_UI/src/types/analystBlocks.ts.
QueryIntent = Literal[
    "comparison",
    "trend",
    "diagnostic",
    "kpi_check",
    "how_to",
    # Phase 8 — user expressed a vague intuition ("I think Tuesday spend is
    # wasted because lead quality drops"). Routes to a Restate→Evidence→
    # Verdict→Caveats response template via prompts.RESPONSE_TEMPLATE_ADDENDA.
    "hypothesis",
    "unknown",
]


# Phase 5: structured grounding payload sent on a follow-up request when
# the user clicked a numeric value in a prior assistant block. Lets the
# analyst drill into a specific value with full context (entity id, time
# window, source block kind) without the user re-typing it. Compare-to
# (B2) reuses the same payload by setting `compare_to_date_range` so the
# analyst issues paired tool fetches and emits a comparison_summary
# block. Mirror in TS as `DataPointer` in
# Front_End_UI/src/types/analystBlocks.ts.
EntityType = Literal[
    "campaign",
    "keyword",
    "ad_set",
    "source_group",
    "facility",
]


class DataPointer(BaseModel):
    """The user clicked value V (e.g. "$157,045") on block B in message M
    asking to drill into that specific data point. Carries enough context
    for the analyst to ground its follow-up without re-asking the user.

    `compare_to_date_range` (Phase 5 Track B2) — when set, the user wants
    the analyst to compare the current window against this prior window
    and emit a `comparison_summary` block, not a single-period KPI."""

    block_id: str  # matches the block envelope; required
    message_id: Optional[int] = None  # the assistant message that emitted the block
    value: str  # display value clicked, e.g. "$157,045"
    label: str  # human label, e.g. "Phoenix Search · Spend"
    format: Literal["currency", "percent", "number", "duration", "text", "date"]
    date_range: Optional[dict] = None  # {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}
    compare_to_date_range: Optional[dict] = None  # set by Compare-to flow (Track B2)
    entity_type: Optional[EntityType] = None
    entity_id: Optional[str] = None  # external id (Google campaign_id, etc.)
    entity_name: Optional[str] = None  # display name distinct from opaque id
    source_block_kind: "BlockType"  # so the analyst differentiates chart vs table cell


# ---------- Shared primitives ----------

class KpiItem(BaseModel):
    label: str
    value: str  # rendered string; formatting handled upstream
    delta: Optional[str] = None
    delta_direction: Optional[Literal["up", "down", "flat"]] = None
    # "up is good" vs "up is bad": lets the frontend pick a color.
    delta_is_good: Optional[bool] = None
    format: Optional[Literal["currency", "percent", "number", "duration"]] = None
    # Phase 1 Track C — hover-tooltip reasoning rendered next to the value
    # by the ConfidenceChip frontend component. Built from sample size +
    # freshness + classify() band; None means no chip.
    confidence_reasoning: Optional[str] = None


class TableColumn(BaseModel):
    key: str
    label: str
    format: Optional[Literal["currency", "percent", "number", "duration", "text", "date"]] = None
    align: Optional[Literal["left", "right", "center"]] = None


class ChartSeriesPoint(BaseModel):
    x: Any  # usually str (date) or number
    y: float


class ChartSeries(BaseModel):
    name: str
    data: List[ChartSeriesPoint]
    color: Optional[str] = None


class RecommendationItem(BaseModel):
    # Maps to RecommendationFeedback.recommendation_type.
    type: str = Field(..., examples=["scale_budget", "reduce_budget", "pause_keyword"])
    title: str
    body: str
    severity: Literal["high", "medium", "low"] = "medium"
    campaign_name: Optional[str] = None
    campaign_id: Optional[str] = None
    estimated_impact: Optional[str] = None
    # Stashed for the frontend to POST to /recommendations/feedback.
    recommendation_data: Optional[Any] = None


# ---------- Block envelope ----------

class BlockEnvelope(BaseModel):
    """Common shell shared by every block type."""
    block_id: str
    block_type: BlockType
    title: str
    subtitle: Optional[str] = None
    # Provenance — lets a pinned artifact re-run the same tool call on refresh.
    provenance: Optional[dict] = None


# ---------- Typed payloads ----------

class HeadlineBlock(BlockEnvelope):
    block_type: Literal["headline"] = "headline"
    # The eye-grabbing phrase (e.g. "+34%" or "iOS attribution shift").
    highlight: str
    # One- or two-sentence framing beneath the headline.
    body: str
    sentiment: Literal["up", "down", "neutral"] = "neutral"
    confidence: Literal["high", "medium", "low"] = "medium"
    date_range: Optional[str] = None
    # Phase 1 Track C — hover-tooltip reasoning rendered next to the
    # highlight by the ConfidenceChip component. None means no chip.
    confidence_reasoning: Optional[str] = None


class KpiBlock(BlockEnvelope):
    block_type: Literal["kpi"] = "kpi"
    items: List[KpiItem]


class TableBlock(BlockEnvelope):
    block_type: Literal["table"] = "table"
    columns: List[TableColumn]
    rows: List[dict]
    total_rows: Optional[int] = None  # may exceed len(rows) when truncated


class ChartBlock(BlockEnvelope):
    block_type: Literal["chart"] = "chart"
    chart_type: Literal["line", "bar", "area"]
    series: List[ChartSeries]
    x_label: Optional[str] = None
    y_label: Optional[str] = None


class RecommendationsBlock(BlockEnvelope):
    block_type: Literal["recommendations"] = "recommendations"
    items: List[RecommendationItem]


class DataSummaryBlock(BlockEnvelope):
    block_type: Literal["data_summary"] = "data_summary"
    platforms_queried: List[str] = Field(default_factory=list)
    date_ranges: List[dict] = Field(default_factory=list)
    tools_executed: List[str] = Field(default_factory=list)
    facilities: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    freshness: Optional[dict] = None


class MethodologyCalloutBlock(BlockEnvelope):
    """Auto-surfaced data-quality caveat fired by app.llm.methodology_rules.

    Phase 1 Track B. Lives in the same SSE pipeline as every other block —
    no special-case handling in analyst_api.py. Field names mirror
    `MethodologyCallout` in methodology_rules.py so emission is a one-liner.
    """
    block_type: Literal["methodology_callout"] = "methodology_callout"
    severity: Literal["info", "warn", "critical"]
    platform: str
    body: str
    trigger_rule: str  # rule id for telemetry — never shown to users


# ---------- Phase 2 blocks ----------

class ComparisonSide(BaseModel):
    """One side of a head-to-head comparison (e.g. Google vs Meta)."""
    label: str
    value: str  # rendered string; the comparison's headline number
    metrics: List[KpiItem] = Field(default_factory=list)  # supporting numbers


class TrendInflectionPoint(BaseModel):
    """A notable shift the analyst flagged on the trend line."""
    x: Any  # date string typically
    label: str  # short callout, e.g. "spend cut"
    direction: Optional[Literal["up", "down", "flat"]] = None


class KeyTakeawaysBlock(BlockEnvelope):
    """Inverted-pyramid lead block. Rendered above narration in the UI.

    Always populated by the `emit_takeaways` tool the model calls after data
    fetches. The companion comparison/trend blocks are emitted as separate
    blocks (not nested) so each can be hoisted to the hero independently.
    """
    block_type: Literal["takeaways"] = "takeaways"
    takeaways: List[str] = Field(..., min_length=1, max_length=6)
    # Optional one-line verdict shown above the bullets (used by comparison /
    # diagnostic intents). Empty when the takeaways stand on their own.
    verdict: Optional[str] = None
    # Echoes the classifier intent so the frontend can pick the right hero
    # without re-classifying. Defaults to "unknown" when caller didn't supply.
    intent: QueryIntent = "unknown"


class ComparisonSummaryBlock(BlockEnvelope):
    """Side-by-side comparison shown in the hero slot for comparison queries."""
    block_type: Literal["comparison_summary"] = "comparison_summary"
    sides: List[ComparisonSide] = Field(..., min_length=2, max_length=4)
    winner_label: Optional[str] = None  # label of the winning side, or None for "tie"
    verdict: str  # one-line headline, e.g. "Meta CPL beats Google by $48"
    metric: Optional[str] = None  # the metric being compared (e.g. "CPL")
    date_range: Optional[str] = None


class TrendSummaryBlock(BlockEnvelope):
    """Trend hero: chart-led summary with inflection points and direction."""
    block_type: Literal["trend_summary"] = "trend_summary"
    direction: Literal["up", "down", "flat", "mixed"]
    magnitude: Optional[str] = None  # rendered, e.g. "+34%" or "-$2,400"
    series: List[ChartSeries] = Field(..., min_length=1)
    inflection_points: List[TrendInflectionPoint] = Field(default_factory=list)
    metric: Optional[str] = None  # what's being trended
    date_range: Optional[str] = None


# ---------- Phase 5 Track C1: structured follow-up chips ----------

class FollowUpChip(BaseModel):
    """One actionable follow-up the analyst suggests after a data turn.

    `label` is the button copy (~40 chars max — backend prompt + adapter
    are responsible for keeping it short). `prefilled_query` is the full
    follow-up question text that the next turn submits / seeds. When the
    chip drills into a specific value/entity from the answer, the model
    emits a `context_data_pointer`; clicking that chip routes through the
    same DataPointer-grounded path as DrillableValue clicks (Track A).

    `auto_submit` defaults to True for backend-emitted chips (the model
    already knows enough about the user's intent to launch the follow-up
    immediately); the legacy frontend heuristic chips set this to False
    to preserve the prior seed-only UX."""

    label: str  # button text (~40 chars max)
    prefilled_query: str  # full query string to seed/submit
    context_data_pointer: Optional[DataPointer] = None
    auto_submit: bool = True


class FollowUpChipsBlock(BlockEnvelope):
    """Per-message strip of 3-5 actionable follow-ups, surfaced below the
    assistant bubble. Emitted only on data turns (skipped on conversational
    turns). Frontend prefers this block over the heuristic generator when
    present; falls back when absent (parser failure / non-data turn)."""

    block_type: Literal["follow_up_chips"] = "follow_up_chips"
    chips: List[FollowUpChip] = Field(..., min_length=1, max_length=5)


# ---------- Conversational frame blocks ----------
# Three short narrative beats wrap the structured answer so it reads like
# a thought rather than a dashboard. Opener sits above the takeaways,
# bridge sits between takeaways and supporting evidence, outro sits at
# the very end above the follow-up chips. Each carries a single line of
# text — kept deterministic in code rather than left to LLM generation
# so the tone is predictable across responses.


class ConversationalOpenerBlock(BlockEnvelope):
    """Opening narrative line, e.g. "Here are my thoughts on how your
    Google Ads are performing this month." Renders immediately under
    the assistant header, above the takeaways block."""

    block_type: Literal["conversational_opener"] = "conversational_opener"
    body: str


class ConversationalBridgeBlock(BlockEnvelope):
    """Bridge line between the verdict and the receipts, e.g. "To support
    my read, here's a breakdown of your data." Renders between
    takeaways/headline and KPI/chart/table blocks."""

    block_type: Literal["conversational_bridge"] = "conversational_bridge"
    body: str


class ConversationalOutroBlock(BlockEnvelope):
    """Closing prompt that invites the user to keep the conversation
    going, e.g. "What would you like to dig into next?". Renders above
    the follow-up chip row at the bottom of the message."""

    block_type: Literal["conversational_outro"] = "conversational_outro"
    body: str


Block = (
    HeadlineBlock
    | KpiBlock
    | TableBlock
    | ChartBlock
    | RecommendationsBlock
    | DataSummaryBlock
    | MethodologyCalloutBlock
    | KeyTakeawaysBlock
    | ComparisonSummaryBlock
    | TrendSummaryBlock
    | FollowUpChipsBlock
    | ConversationalOpenerBlock
    | ConversationalBridgeBlock
    | ConversationalOutroBlock
)


def block_to_sse_events(block: Block) -> List[dict]:
    """
    Serialize a block into the 3-event SSE sequence the frontend expects:
        block_start   → small header
        block_payload → the structured body
        block_end     → flush marker

    Emitting in three events lets the frontend render the header immediately
    while the payload is still being assembled (useful for large tables), and
    keeps the contract extensible — extra payload events can be interleaved
    without breaking older clients.
    """
    base = block.model_dump()
    block_id = base["block_id"]
    block_type = base["block_type"]
    title = base.get("title")
    subtitle = base.get("subtitle")

    # Strip envelope fields so payload contains only type-specific data.
    payload = {
        k: v
        for k, v in base.items()
        if k not in {"block_id", "block_type", "title", "subtitle"}
    }

    return [
        {
            "type": "block_start",
            "block_id": block_id,
            "block_type": block_type,
            "title": title,
            "subtitle": subtitle,
        },
        {
            "type": "block_payload",
            "block_id": block_id,
            "payload": payload,
        },
        {
            "type": "block_end",
            "block_id": block_id,
        },
    ]
