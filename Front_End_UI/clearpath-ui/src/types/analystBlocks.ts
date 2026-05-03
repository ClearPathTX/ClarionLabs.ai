// Structured block schemas mirrored from app/llm/block_schemas.py.
// Keep these in lockstep with the Python pydantic models.

export type BlockType =
  | 'headline'
  | 'kpi'
  | 'table'
  | 'chart'
  | 'recommendations'
  | 'data_summary'
  | 'takeaways'
  | 'comparison_summary'
  | 'trend_summary';

// Phase 2: classifier intents — mirrored from app/llm/block_schemas.py.
export type QueryIntent =
  | 'comparison'
  | 'trend'
  | 'diagnostic'
  | 'kpi_check'
  | 'how_to'
  | 'unknown';

export type TrendDirection = 'up' | 'down' | 'flat' | 'mixed';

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

export type AnalystBlock =
  | HeadlineBlock
  | KpiBlock
  | TableBlock
  | ChartBlock
  | RecommendationsBlock
  | DataSummaryBlock
  | KeyTakeawaysBlock
  | ComparisonSummaryBlock
  | TrendSummaryBlock;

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
