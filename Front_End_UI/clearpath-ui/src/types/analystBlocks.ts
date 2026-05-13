// Structured block schemas mirrored from app/llm/block_schemas.py.
// Keep these in lockstep with the Python pydantic models.

export type BlockType =
  | 'headline'
  | 'kpi'
  | 'table'
  | 'chart'
  | 'recommendations'
  | 'data_summary'
  | 'methodology_callout'
  | 'takeaways'
  | 'comparison_summary'
  | 'trend_summary'
  | 'follow_up_chips'
  | 'conversational_opener'
  | 'conversational_bridge'
  | 'conversational_outro';

export type MethodologySeverity = 'info' | 'warn' | 'critical';

// Phase 2: classifier intents — mirrored from app/llm/block_schemas.py.
// Phase 8: 'hypothesis' added — user-asserted claim ("I think X because Y").
export type QueryIntent =
  | 'comparison'
  | 'trend'
  | 'diagnostic'
  | 'kpi_check'
  | 'how_to'
  | 'hypothesis'
  | 'unknown';

export type TrendDirection = 'up' | 'down' | 'flat' | 'mixed';

// Phase 5: entity types the user can drill into via a numeric click.
// Mirror of EntityType in app/llm/block_schemas.py.
export type EntityType =
  | 'campaign'
  | 'keyword'
  | 'ad_set'
  | 'source_group'
  | 'facility';

// Phase 5: structured grounding payload sent on a follow-up request when
// the user clicked a numeric value in a prior assistant block. Carries
// enough context for the analyst to ground its follow-up without the
// user re-typing it. Compare-to (Track B2) reuses the same payload by
// setting `compare_to_date_range`. Mirror of DataPointer in
// app/llm/block_schemas.py.
export interface DataPointer {
  block_id: string;
  message_id?: number;
  value: string;                  // display value clicked, e.g. "$157,045"
  label: string;                  // human label, e.g. "Phoenix Search · Spend"
  format: CellFormat;             // currency | percent | number | duration | text | date
  date_range?: { start: string; end: string };
  compare_to_date_range?: { start: string; end: string };
  entity_type?: EntityType;
  entity_id?: string;
  entity_name?: string;
  source_block_kind: BlockType;
}

export type DeltaDirection = 'up' | 'down' | 'flat';
export type Severity = 'high' | 'medium' | 'low';
export type Sentiment = 'up' | 'down' | 'neutral';
export type Confidence = 'high' | 'medium' | 'low';
export type ValueFormat = 'currency' | 'percent' | 'number' | 'duration';
export type CellFormat = ValueFormat | 'text' | 'date';
export type Alignment = 'left' | 'right' | 'center';
export type ChartKind = 'line' | 'bar' | 'area';

export interface KpiItem {
  label: string;
  value: string;
  delta?: string;
  delta_direction?: DeltaDirection;
  delta_is_good?: boolean;
  format?: ValueFormat;
  /** Phase 1 Track C — one-line reasoning rendered by ConfidenceChip's
   *  hover tooltip next to the value. Built from sample size, freshness,
   *  and classify() band on the backend. Optional / additive. */
  confidence_reasoning?: string;
}

export interface TableColumn {
  key: string;
  label: string;
  format?: CellFormat;
  align?: Alignment;
}

export interface ChartSeriesPoint {
  x: string | number;
  y: number;
}

export interface ChartSeries {
  name: string;
  data: ChartSeriesPoint[];
  color?: string;
}

export interface RecommendationItem {
  type: string;
  title: string;
  body: string;
  severity: Severity;
  campaign_name?: string;
  campaign_id?: string;
  estimated_impact?: string;
  recommendation_data?: unknown;
}

// ---------- Block envelope ----------

interface BlockEnvelopeBase {
  block_id: string;
  title: string;
  subtitle?: string;
  provenance?: Record<string, unknown>;
}

export interface HeadlineBlock extends BlockEnvelopeBase {
  block_type: 'headline';
  highlight: string;
  body: string;
  sentiment: Sentiment;
  confidence: Confidence;
  date_range?: string;
  /** Phase 1 Track C — reasoning rendered next to the highlight by
   *  ConfidenceChip. Optional / additive. */
  confidence_reasoning?: string;
}

export interface KpiBlock extends BlockEnvelopeBase {
  block_type: 'kpi';
  items: KpiItem[];
}

export interface TableBlock extends BlockEnvelopeBase {
  block_type: 'table';
  columns: TableColumn[];
  rows: Record<string, unknown>[];
  total_rows?: number;
}

export interface ChartBlock extends BlockEnvelopeBase {
  block_type: 'chart';
  chart_type: ChartKind;
  series: ChartSeries[];
  x_label?: string;
  y_label?: string;
}

export interface RecommendationsBlock extends BlockEnvelopeBase {
  block_type: 'recommendations';
  items: RecommendationItem[];
}

export interface DataSummaryBlock extends BlockEnvelopeBase {
  block_type: 'data_summary';
  platforms_queried: string[];
  date_ranges: Record<string, unknown>[];
  tools_executed: string[];
  facilities: string[];
  warnings: string[];
  freshness?: Record<string, unknown>;
}

// Auto-surfaced data-quality caveat fired by app/llm/methodology_rules.py.
// Phase 1 Track B. Field names mirror MethodologyCalloutBlock in
// app/llm/block_schemas.py.
export interface MethodologyCalloutBlock extends BlockEnvelopeBase {
  block_type: 'methodology_callout';
  severity: MethodologySeverity;
  platform: string;
  body: string;
  trigger_rule: string;
}

// ---------- Phase 2 ----------

export interface ComparisonSide {
  label: string;
  value: string;
  metrics: KpiItem[];
}

export interface TrendInflectionPoint {
  x: string | number;
  label: string;
  direction?: DeltaDirection;
}

export interface KeyTakeawaysBlock extends BlockEnvelopeBase {
  block_type: 'takeaways';
  takeaways: string[];
  verdict?: string;
  intent: QueryIntent;
}

export interface ComparisonSummaryBlock extends BlockEnvelopeBase {
  block_type: 'comparison_summary';
  sides: ComparisonSide[];
  winner_label?: string;
  verdict: string;
  metric?: string;
  date_range?: string;
}

export interface TrendSummaryBlock extends BlockEnvelopeBase {
  block_type: 'trend_summary';
  direction: TrendDirection;
  magnitude?: string;
  series: ChartSeries[];
  inflection_points: TrendInflectionPoint[];
  metric?: string;
  date_range?: string;
}

// Phase 5 Track C1 — structured backend-emitted follow-up chips. Mirror
// of FollowUpChip + FollowUpChipsBlock in app/llm/block_schemas.py.
// Replaces the frontend keyword heuristic (followUpChips.ts) as the
// PRIMARY source of chips on data turns; the heuristic remains as a
// fallback when the backend omits the block (parser failure or
// conversational turn).
export interface FollowUpChip {
  /** Button text (~40 chars max — backend truncates anything longer). */
  label: string;
  /** Full follow-up query string the next turn seeds / submits. */
  prefilled_query: string;
  /** Optional structured grounding — when present, the chip routes
   *  through the same DataPointer drill path as DrillableValue clicks. */
  context_data_pointer?: DataPointer;
  /** Backend chips default to true (immediate submit on click); the
   *  legacy heuristic chips set this to false (seed-only). */
  auto_submit: boolean;
}

export interface FollowUpChipsBlock extends BlockEnvelopeBase {
  block_type: 'follow_up_chips';
  /** 1-5 chips. The backend prompts the model for 3-5 but defensively
   *  caps at 5 and accepts at least 1 well-formed chip. */
  chips: FollowUpChip[];
}

// Three short conversational lines that frame the structured answer:
// opener above the takeaways, bridge between verdict and receipts,
// outro just above the follow-up chip row. Each carries a single line
// of `body` text — backend-templated for tone consistency.
export interface ConversationalOpenerBlock extends BlockEnvelopeBase {
  block_type: 'conversational_opener';
  body: string;
}

export interface ConversationalBridgeBlock extends BlockEnvelopeBase {
  block_type: 'conversational_bridge';
  body: string;
}

export interface ConversationalOutroBlock extends BlockEnvelopeBase {
  block_type: 'conversational_outro';
  body: string;
}

export type AnalystBlock =
  | HeadlineBlock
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
  | ConversationalOutroBlock;

// ---------- SSE event shapes ----------

export interface BlockStartEvent {
  type: 'block_start';
  block_id: string;
  block_type: BlockType;
  title: string;
  subtitle?: string;
}

export interface BlockPayloadEvent {
  type: 'block_payload';
  block_id: string;
  payload: Omit<AnalystBlock, 'block_id' | 'block_type' | 'title' | 'subtitle'>;
}

export interface BlockEndEvent {
  type: 'block_end';
  block_id: string;
}

export type BlockStreamEvent = BlockStartEvent | BlockPayloadEvent | BlockEndEvent;

// ---------- Message assembly ----------

// Assistant messages are an ordered list of text and block items. The frontend
// walks this list to render prose and structured blocks inline, in the order
// the backend emitted them.
export interface MessageTextPart {
  kind: 'text';
  text: string;
}

export interface MessageBlockPart {
  kind: 'block';
  block: AnalystBlock;
}

export type MessagePart = MessageTextPart | MessageBlockPart;
