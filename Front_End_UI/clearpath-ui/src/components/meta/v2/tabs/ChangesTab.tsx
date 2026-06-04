import { useCallback, useEffect, useMemo, useState } from 'react'
import { ChangesTabErrorBoundary } from '../changes/ChangesTabErrorBoundary'
import {
  Activity,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Calendar,
  ChevronRight,
  DollarSign,
  History,
  Image as ImageIcon,
  Info,
  Plus,
  Power,
  Search,
  Sparkles,
  Target,
  Trash2,
  User,
  X,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip as RechartsTooltip,
  ReferenceLine,
  Area,
  AreaChart,
} from 'recharts'
import {
  metaChangeEventsApi,
  type ChangeEventContextResponse,
  type ChangeEventDetailResponse,
  type ChangeEventFeedResponse,
  type ChangeEventRow,
  type ChangeEventSummaryResponse,
  type ChangeEventsHealthResponse,
  type ChangeEventsQueryOptions,
  type ContextField,
  type CreativeAsset,
  type CreativeDiffResponse,
  type ImpactResponse,
} from '../../../../services/metaChangeEventsApi'
import type { MetaScope } from '../scope'
import { ActorScorecardsPanel } from '../changes/ActorScorecardsPanel'
import { SessionsPanel } from '../changes/SessionsPanel'
import { CohortInsightsPanel } from '../changes/CohortInsightsPanel'
import { FunnelPanel } from '../changes/FunnelPanel'
import '../../../../styles/meta-changes-tab.css'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

// ---------------------------------------------------------------------------
// Event-type → icon family map. Family classes (.fam-budget, .fam-status, …)
// are defined in meta-changes-tab.css with their tinted backgrounds, so the
// renderer only has to return the right family token + lucide icon.
// ---------------------------------------------------------------------------
type IconFamily = 'budget' | 'status' | 'target' | 'creative' | 'schedule' | 'create' | 'delete' | 'other'

const ICON_BY_HINT: Record<string, { icon: LucideIcon; family: IconFamily }> = {
  'dollar-sign': { icon: DollarSign, family: 'budget' },
  power: { icon: Power, family: 'status' },
  target: { icon: Target, family: 'target' },
  image: { icon: ImageIcon, family: 'creative' },
  calendar: { icon: Calendar, family: 'schedule' },
  'plus-circle': { icon: Plus, family: 'create' },
  'trash-2': { icon: Trash2, family: 'delete' },
  activity: { icon: Activity, family: 'other' },
  sparkles: { icon: Sparkles, family: 'other' },
}
function iconFor(name: string): { icon: LucideIcon; family: IconFamily } {
  return ICON_BY_HINT[name] || ICON_BY_HINT.activity
}

// ---------------------------------------------------------------------------
// Day grouping + time helpers
// ---------------------------------------------------------------------------
function startOfLocalDay(iso: string): number {
  const d = new Date(iso)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}
function relativeDayLabel(dayStartMs: number): string {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const diffDays = Math.round((today.getTime() - dayStartMs) / 86_400_000)
  if (diffDays === 0) return 'Today'
  if (diffDays === 1) return 'Yesterday'
  if (diffDays < 7) return 'This week'
  if (diffDays < 30) return 'Earlier this month'
  return 'Older'
}
function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
}
// Full timestamp used as the title= hover so the user can recover the date
// when only the in-card "6:29 AM" is visible (e.g. when the sticky day-group
// header has scrolled off-screen).
function formatTimeTitle(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}
function formatDateHeader(dayStartMs: number): string {
  return new Date(dayStartMs).toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  })
}

// Deterministic actor avatar color from name — keeps the same person colored
// the same across reloads. HSL hue from a 16-bit string hash, fixed S/L so
// every color works against the surface palette.
function actorColor(name: string): string {
  let h = 0
  for (let i = 0; i < name.length; i++) h = ((h << 5) - h + name.charCodeAt(i)) | 0
  const hue = Math.abs(h) % 360
  return `hsl(${hue}, 55%, 48%)`
}
function actorInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

// Humanize Meta's snake_case event_type codes for the metadata grid:
// `campaign_status_updated` → `Campaign status updated`. The raw code is
// preserved on the hover title so power users filtering or debugging can
// still copy it.
function humanizeEventType(eventType: string): string {
  if (!eventType) return ''
  const spaced = eventType.replace(/_/g, ' ').trim()
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

// ---------------------------------------------------------------------------
// Quick-filter presets — set multiple filter dimensions in one tap.
// ---------------------------------------------------------------------------
interface PresetSpec {
  id: string
  label: string
  icon: LucideIcon
  apply: {
    significance?: 'high' | null
    eventTypeKeyword?: string | null
    objectType?: string | null
    daysOverride?: number | null
  }
}
const PRESETS: PresetSpec[] = [
  { id: 'all', label: 'All changes', icon: Activity, apply: {} },
  { id: 'high', label: 'High-impact', icon: Sparkles, apply: { significance: 'high' } },
  { id: 'budget', label: 'Budget', icon: DollarSign, apply: { eventTypeKeyword: 'budget' } },
  { id: 'status', label: 'Status', icon: Power, apply: { eventTypeKeyword: 'status' } },
  { id: 'targeting', label: 'Targeting', icon: Target, apply: { eventTypeKeyword: 'targeting' } },
  { id: 'creative', label: 'Creative', icon: ImageIcon, apply: { eventTypeKeyword: 'creative' } },
  { id: 'today', label: 'Today only', icon: Zap, apply: { daysOverride: 1 } },
]

// ---------------------------------------------------------------------------
// Pipeline freshness banner
// ---------------------------------------------------------------------------
const PipelineHealthBanner = ({ health }: { health: ChangeEventsHealthResponse | null }) => {
  if (!health) return null
  if (!health.is_stale && health.rows_total > 0) return null
  const isEmpty = health.rows_total === 0 && health.accounts_connected > 0
  const hasNoAccounts = health.accounts_connected === 0
  return (
    <div className="mc-banner">
      <AlertTriangle size={18} className="mc-banner-icon" />
      <div>
        {hasNoAccounts ? (
          <>
            <strong>No Meta accounts connected.</strong> Change history streams in once
            an account is linked under the Meta integration settings.
          </>
        ) : isEmpty ? (
          <>
            <strong>Waiting for the Meta Ads Pipeline.</strong> The first sync pulls up
            to 180 days of history; subsequent runs are hourly.
          </>
        ) : (
          <>
            <strong>Pipeline is stale.</strong> Last sync was{' '}
            {health.sync_lag_minutes != null
              ? `${Math.floor(health.sync_lag_minutes / 60)}h ${health.sync_lag_minutes % 60}m`
              : 'unknown'}{' '}
            ago — over the {health.stale_threshold_hours}h threshold. Recent changes may be missing.
          </>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Hero strip: 4 KPI tiles + 14-day sparkline
// ---------------------------------------------------------------------------
const HeroStrip = ({
  summary,
  health,
}: {
  summary: ChangeEventSummaryResponse | null
  health: ChangeEventsHealthResponse | null
}) => {
  const total = summary?.total ?? 0
  const highCount =
    summary?.by_day.reduce((acc, d) => acc + d.high_count, 0) ?? 0
  const topActor = summary?.top_actors?.[0]
  const topEvent = summary?.by_event_type?.[0]

  let syncSub = '—'
  if (health) {
    if (health.sync_lag_minutes == null) syncSub = 'No sync yet'
    else if (health.sync_lag_minutes < 60) syncSub = `${health.sync_lag_minutes}m ago`
    else syncSub = `${Math.floor(health.sync_lag_minutes / 60)}h ago`
  }

  // Sparkline data: pad missing days so the rendering is continuous.
  const sparkData = useMemo(() => {
    if (!summary?.by_day) return []
    const map = new Map(summary.by_day.map((d) => [d.date, d]))
    const out: { date: string; count: number; high: number }[] = []
    const days = 14
    const today = new Date()
    today.setHours(0, 0, 0, 0)
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(today.getTime() - i * 86_400_000)
      const k = d.toISOString().slice(0, 10)
      const row = map.get(k)
      out.push({
        date: k.slice(5),
        count: row?.count ?? 0,
        high: row?.high_count ?? 0,
      })
    }
    return out
  }, [summary])

  return (
    <div className="mc-hero">
      <div className="mc-hero-cell">
        <div className="mc-hero-label">Total changes</div>
        <div className="mc-hero-value">{total.toLocaleString()}</div>
        <div className="mc-hero-sub">
          <span className="mc-hero-sub-strong">{highCount.toLocaleString()}</span> high-impact
        </div>
      </div>
      <div className="mc-hero-cell">
        <div className="mc-hero-label">Top event type</div>
        <div className="mc-hero-value" title={topEvent?.label || ''}>
          {topEvent ? topEvent.label.replace(/_/g, ' ') : '—'}
        </div>
        <div className="mc-hero-sub">
          {topEvent ? `${topEvent.count.toLocaleString()} this window` : 'no data'}
        </div>
      </div>
      <div className="mc-hero-cell">
        <div className="mc-hero-label">Top actor</div>
        <div className="mc-hero-value" title={topActor?.label || ''}>
          {topActor?.label || '—'}
        </div>
        <div className="mc-hero-sub">
          {topActor ? `${topActor.count.toLocaleString()} changes` : 'no data'}
        </div>
      </div>
      <div className="mc-hero-cell">
        <div className="mc-hero-label">Pipeline sync</div>
        <div className="mc-hero-value">{syncSub}</div>
        <div className="mc-hero-sub">
          {health ? `${health.rows_total.toLocaleString()} rows total` : '—'}
        </div>
      </div>
      <div className="mc-hero-cell mc-hero-spark">
        <div className="mc-hero-label">Last 14 days</div>
        <div style={{ width: '100%', height: 60, marginTop: 6 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={sparkData}
              margin={{ top: 4, right: 0, bottom: 0, left: 0 }}
            >
              <defs>
                <linearGradient id="mcSpark" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--mod-meta, #5b8def)" stopOpacity={0.5} />
                  <stop offset="100%" stopColor="var(--mod-meta, #5b8def)" stopOpacity={0} />
                </linearGradient>
              </defs>
              <XAxis dataKey="date" hide />
              <YAxis hide />
              <RechartsTooltip
                contentStyle={{
                  fontSize: 11,
                  borderRadius: 6,
                  border: '1px solid var(--border, #e5e7eb)',
                  padding: '4px 8px',
                }}
                formatter={(v: number, name: string) => [
                  v,
                  name === 'count' ? 'events' : 'high',
                ]}
              />
              <Area
                type="monotone"
                dataKey="count"
                stroke="var(--mod-meta, #5b8def)"
                strokeWidth={2}
                fill="url(#mcSpark)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Chip primitives
// ---------------------------------------------------------------------------
const Chip = ({
  active,
  onClick,
  children,
  count,
  icon: Icon,
}: {
  active?: boolean
  onClick: () => void
  children: React.ReactNode
  count?: number
  icon?: LucideIcon
}) => (
  <button
    type="button"
    className={`mc-chip ${active ? 'is-active' : ''}`}
    onClick={onClick}
  >
    {Icon && <Icon size={12} />}
    {children}
    {count !== undefined && count !== null && (
      <span className="mc-chip-count">{count.toLocaleString()}</span>
    )}
  </button>
)

const RemovableChip = ({ label, onRemove }: { label: string; onRemove: () => void }) => (
  <button
    type="button"
    className="mc-chip is-active"
    onClick={onRemove}
    title="Remove filter"
  >
    {label}
    <span className="mc-chip-x"><X size={10} /></span>
  </button>
)

// ---------------------------------------------------------------------------
// Significance pill
// ---------------------------------------------------------------------------
const SignificancePill = ({ s }: { s: ChangeEventRow['significance'] }) => (
  <span className={`mc-sig sig-${s}`}>{s}</span>
)

// ---------------------------------------------------------------------------
// Diff renderer
// ---------------------------------------------------------------------------
/**
 * Human-format a diff value.
 * - null / undefined / empty string → em dash.
 * - boolean / number / string → as-is.
 * - array of primitives → comma-joined ("Miami, Tampa, Orlando").
 * - object with a few primitive keys → "k: v · k: v" (e.g. `{lat, lon}`).
 * - anything more complex (nested objects, arrays of objects) → indented JSON
 *   that's still legible (one key per line).
 *
 * The backend's targeting renderer flattens nested objects to leaves, so by
 * the time we reach the frontend a value should be one of: primitive,
 * array of primitives, or a small flat object. The deep-JSON branch exists
 * for unknown event types whose payloads we haven't profiled yet.
 */
function formatDiffValue(v: unknown): string {
  if (v == null || v === '') return '—'
  if (typeof v === 'boolean') return v ? 'true' : 'false'
  if (typeof v === 'number' || typeof v === 'string') return String(v)
  if (Array.isArray(v)) {
    if (v.length === 0) return '(empty)'
    // Array of primitives → comma-join. Bail to JSON only if the elements
    // are themselves objects.
    if (v.every((x) => x == null || ['string', 'number', 'boolean'].includes(typeof x))) {
      return v.map((x) => (x == null ? '—' : String(x))).join(', ')
    }
    return JSON.stringify(v, null, 2)
  }
  if (typeof v === 'object') {
    const entries = Object.entries(v as Record<string, unknown>)
    const allPrimitive = entries.every(
      ([, val]) => val == null || ['string', 'number', 'boolean'].includes(typeof val),
    )
    if (allPrimitive && entries.length <= 4) {
      return entries
        .map(([k, val]) => `${k}: ${val == null ? '—' : String(val)}`)
        .join(' · ')
    }
    // Pretty-print nested objects on multiple lines (legible in a flex box
    // with white-space: pre-wrap from the CSS class).
    return JSON.stringify(v, null, 2)
  }
  return String(v)
}

const DiffRow = ({ label, before, after }: { label: string; before: unknown; after: unknown }) => {
  // Strip the implicit "targeting." path prefix the backend emits — the user
  // already sees the event headline ("Targeting updated"), so the leaf name
  // alone reads cleaner ("geo_locations.cities" → "geo_locations.cities").
  const prettyLabel = label.replace(/_/g, ' ')
  return (
    <div className="mc-diff-row">
      <div className="mc-diff-label" title={label}>{prettyLabel}</div>
      <div className="mc-diff-before">{formatDiffValue(before)}</div>
      <div className="mc-diff-arrow">→</div>
      <div className="mc-diff-after">{formatDiffValue(after)}</div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Metric slice mini-chart (±N day spend + leads around the event)
// ---------------------------------------------------------------------------
const MetricSliceChart = ({ detail }: { detail: ChangeEventDetailResponse }) => {
  if (detail.metric_slice_object_level === 'unavailable') {
    return (
      <div style={{ fontSize: 12, color: 'var(--color-text-muted, #6b7280)', padding: 4, fontStyle: 'italic' }}>
        Metric slice not shown for account-level events — too noisy to interpret.
      </div>
    )
  }
  if (detail.metric_slice.length === 0) {
    return (
      <div style={{ fontSize: 12, color: 'var(--color-text-muted, #6b7280)', padding: 4, fontStyle: 'italic' }}>
        No spend or lead data in this window for this {detail.metric_slice_object_level}.
      </div>
    )
  }
  const eventDate = detail.event.event_time.slice(0, 10)
  return (
    <div style={{ width: '100%', height: 150, marginTop: 4 }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={detail.metric_slice} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: 'var(--color-text-muted, #6b7280)' }}
            tickFormatter={(v: string) => v.slice(5)}
          />
          <YAxis tick={{ fontSize: 10, fill: 'var(--color-text-muted, #6b7280)' }} width={32} />
          <RechartsTooltip contentStyle={{ fontSize: 12, borderRadius: 6 }} />
          <ReferenceLine
            x={eventDate}
            stroke="var(--mod-meta, #5b8def)"
            strokeDasharray="3 3"
            label={{ value: 'change', fontSize: 10, fill: 'var(--mod-meta, #5b8def)', position: 'top' }}
          />
          <Line type="monotone" dataKey="spend" stroke="var(--mod-meta, #5b8def)" strokeWidth={2} dot={false} name="Spend" />
          <Line type="monotone" dataKey="leads" stroke="#059669" strokeWidth={2} dot={false} name="Leads" />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Event card — one entry in the feed
// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// Object-context strip — shows the current state of the campaign/ad set/ad
// the event modified. Fetched lazily on card expand so the feed render stays
// cheap.
// ---------------------------------------------------------------------------

function statusClassSuffix(value: string | null): string {
  if (!value) return ''
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '-')
}

const ContextFieldCell = ({ field }: { field: ContextField }) => {
  const kindClass = `kind-${field.kind}`
  const statusClass =
    field.kind === 'status' && field.value
      ? `status-${statusClassSuffix(field.value)}`
      : ''
  // Last-sync field renders the ISO date as relative time. Detected via label
  // because the backend doesn't have a dedicated "relative time" kind yet —
  // cheap pragmatic check, no protocol surface needed.
  let display = field.value || '—'
  if (field.label === 'Last sync' && field.value) {
    display = formatSyncRelative(field.value)
  }
  return (
    <div className="mc-ctx-field">
      <span className="mc-ctx-k">{field.label}</span>
      <span
        className={`mc-ctx-v ${kindClass} ${statusClass}`}
        title={field.hint || undefined}
      >
        {display}
      </span>
    </div>
  )
}

const ContextPanel = ({ ctx }: { ctx: ChangeEventContextResponse | null }) => {
  if (!ctx) return null
  const breadcrumb: string[] = []
  if (ctx.parent_campaign_name) breadcrumb.push(ctx.parent_campaign_name)
  if (ctx.parent_adset_name) breadcrumb.push(ctx.parent_adset_name)
  // When the object isn't in our local mirror we still know its name from the
  // event row, but rendering it next to "Current state" implies we HAVE the
  // current state — contradicting the empty-state copy below. Show a muted
  // "unavailable" label instead so the panel reads consistently.
  return (
    <div className={`mc-ctx ${ctx.found ? '' : 'is-missing'}`}>
      <div className="mc-ctx-head">
        <span>{ctx.found ? 'Current state' : 'Snapshot unavailable'}</span>
        {ctx.found && (
          <span className="mc-ctx-title">
            {ctx.object_name || `${ctx.object_type} ${ctx.object_id}`}
          </span>
        )}
      </div>
      {ctx.found && breadcrumb.length > 0 && (
        <div className="mc-ctx-crumb">
          In <strong>{breadcrumb.join(' › ')}</strong>
        </div>
      )}
      {ctx.found && ctx.fields.length > 0 ? (
        <div className="mc-ctx-fields">
          {ctx.fields.map((f, i) => (
            <ContextFieldCell key={i} field={f} />
          ))}
        </div>
      ) : (
        <div className="mc-ctx-empty">
          {ctx.not_found_reason || 'No additional context available for this object.'}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Impact rendering helpers (Tier 2 + 3)
// ---------------------------------------------------------------------------

/** Format the headline delta as a short chip label.
 *  CPL/CTR/spend → percentage with sign; leads → absolute count with sign. */
function formatImpactLabel(impact: ImpactResponse): string | null {
  const m = impact.headline_metric
  const v = impact.headline_delta_pct
  if (m === 'leads') {
    const n = impact.leads_delta_abs ?? 0
    if (n === 0) return null
    return `${n > 0 ? '+' : ''}${n} lead${Math.abs(n) === 1 ? '' : 's'}`
  }
  if (v == null) return null
  const sign = v > 0 ? '+' : ''
  const metricLabel = m === 'cpl' ? 'CPL' : m === 'ctr' ? 'CTR' : 'spend'
  return `${metricLabel} ${sign}${v.toFixed(0)}%`
}

/** Map (headline_is_improvement, metric) → tint class for the chip.
 *  Leads gets its own blue tint regardless of direction (more leads = positive
 *  but +0 = neutral). Spend has no improvement notion (more or less can both be
 *  intentional) — render neutral. */
function impactToneClass(impact: ImpactResponse): string {
  const m = impact.headline_metric
  if (m === 'leads') return 'imp-leads'
  if (impact.headline_is_improvement === true) return 'imp-up'
  if (impact.headline_is_improvement === false) return 'imp-down'
  return 'imp-flat'
}

function formatPct(v: number | null | undefined): string {
  if (v == null) return '—'
  const sign = v > 0 ? '+' : ''
  return `${sign}${v.toFixed(1)}%`
}

function formatMoney(v: number | null | undefined): string {
  if (v == null) return '—'
  return `$${v.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
}

const ImpactChip = ({ impact }: { impact: ImpactResponse | null }) => {
  if (!impact || !impact.applicable) return null
  if (impact.confidence === 'insufficient_data' || impact.confidence === 'unavailable') {
    return null
  }
  const label = formatImpactLabel(impact)
  if (!label) return null
  const tone = impactToneClass(impact)
  return (
    <span
      className={`mc-impact ${tone}`}
      title={`Pre/post ${impact.window_days}-day window — ${impact.confidence} confidence, ${impact.co_event_count} co-events`}
    >
      {impact.headline_is_improvement === true && '↗ '}
      {impact.headline_is_improvement === false && '↘ '}
      {label}
      <span className="mc-impact-conf">{impact.confidence.slice(0, 1)}</span>
    </span>
  )
}

const ImpactDetailPanel = ({
  impact,
}: {
  impact: ImpactResponse | null
}) => {
  if (!impact) return null
  if (!impact.applicable) {
    return (
      <div className="mc-impact-panel" style={{ fontSize: 12, color: 'var(--color-text-muted, #6b7280)', fontStyle: 'italic' }}>
        Impact analysis not available for {impact.object_level}-level events.
      </div>
    )
  }
  if (impact.confidence === 'insufficient_data') {
    return (
      <div className="mc-impact-panel" style={{ fontSize: 12, color: 'var(--color-text-muted, #6b7280)' }}>
        Not enough metrics data on either side of this event to compute an impact
        delta with confidence. Need ≥3 days of insights both before and after.
        {impact.co_event_count > 5 && (
          <>
            {' '}({impact.co_event_count} other changes hit this object in the
            same window — we can't isolate the effect.)
          </>
        )}
      </div>
    )
  }
  return (
    <div className="mc-impact-panel">
      <div className="mc-slice-label" style={{ margin: 0 }}>
        Impact · {impact.window_days}-day window · {impact.confidence} confidence
      </div>
      <div className="mc-impact-row-grid">
        <div className="mc-impact-cell">
          <span className="mc-impact-cell-k">Spend</span>
          <span className="mc-impact-cell-v">
            {formatMoney(impact.pre?.spend ?? null)} → {formatMoney(impact.post?.spend ?? null)}
          </span>
          <span
            className={`mc-impact-cell-delta ${
              impact.spend_delta_pct == null
                ? 'imp-flat'
                : impact.spend_delta_pct > 0
                  ? 'imp-up'
                  : impact.spend_delta_pct < 0
                    ? 'imp-down'
                    : 'imp-flat'
            }`}
          >
            {formatPct(impact.spend_delta_pct)}
          </span>
        </div>
        <div className="mc-impact-cell">
          <span className="mc-impact-cell-k">Leads</span>
          <span className="mc-impact-cell-v">
            {impact.pre?.leads ?? 0} → {impact.post?.leads ?? 0}
          </span>
          <span
            className={`mc-impact-cell-delta ${
              impact.leads_delta_abs == null || impact.leads_delta_abs === 0
                ? 'imp-flat'
                : impact.leads_delta_abs > 0
                  ? 'imp-up'
                  : 'imp-down'
            }`}
          >
            {impact.leads_delta_abs == null
              ? '—'
              : `${impact.leads_delta_abs > 0 ? '+' : ''}${impact.leads_delta_abs}`}
          </span>
        </div>
        <div className="mc-impact-cell">
          <span className="mc-impact-cell-k">CPL</span>
          <span className="mc-impact-cell-v">
            {impact.pre?.cpl != null ? `$${impact.pre.cpl.toFixed(0)}` : '—'} →{' '}
            {impact.post?.cpl != null ? `$${impact.post.cpl.toFixed(0)}` : '—'}
          </span>
          <span
            className={`mc-impact-cell-delta ${
              impact.cpl_delta_pct == null
                ? 'imp-flat'
                : impact.cpl_delta_pct < 0
                  ? 'imp-up'
                  : 'imp-down'
            }`}
          >
            {formatPct(impact.cpl_delta_pct)}
          </span>
        </div>
        <div className="mc-impact-cell">
          <span className="mc-impact-cell-k">CTR</span>
          <span className="mc-impact-cell-v">
            {impact.pre?.ctr != null ? `${impact.pre.ctr.toFixed(2)}%` : '—'} →{' '}
            {impact.post?.ctr != null ? `${impact.post.ctr.toFixed(2)}%` : '—'}
          </span>
          <span
            className={`mc-impact-cell-delta ${
              impact.ctr_delta_pct == null
                ? 'imp-flat'
                : impact.ctr_delta_pct > 0
                  ? 'imp-up'
                  : 'imp-down'
            }`}
          >
            {formatPct(impact.ctr_delta_pct)}
          </span>
        </div>
      </div>

      {impact.leads_attributed.length > 0 && (
        <div className="mc-impact-leads">
          <div className="mc-impact-leads-head">
            Leads attributed in {impact.window_days / 2}-day post-event window
            {impact.leads_post_count > impact.leads_attributed.length && (
              <> · showing {impact.leads_attributed.length} of {impact.leads_post_count}</>
            )}
          </div>
          {impact.leads_attributed.map((l) => (
            <div key={l.lead_id} className="mc-impact-lead">
              <span className="mc-impact-lead-dot" />
              <span>{l.name}</span>
              <span className="mc-impact-lead-time">
                {l.created_at
                  ? new Date(l.created_at).toLocaleDateString(undefined, {
                      month: 'short',
                      day: 'numeric',
                    })
                  : ''}
              </span>
            </div>
          ))}
        </div>
      )}

      {impact.co_event_count > 0 && (
        <div className="mc-impact-disclaimer">
          {impact.co_event_count === 1
            ? '1 other change hit this object in the same window — attribution is correlational.'
            : `${impact.co_event_count} other changes hit this object in the same window — attribution is correlational.`}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Creative diff (Tier 4) — old vs new for creative_updated events
// ---------------------------------------------------------------------------

const CreativeCard = ({ side, asset }: { side: 'old' | 'new'; asset: CreativeAsset | null }) => {
  if (!asset || !asset.available) {
    return (
      <div
        style={{
          flex: 1,
          minWidth: 0,
          padding: 12,
          border: '1px dashed var(--border, var(--surface-3))',
          borderRadius: 8,
          background: 'var(--surface-2)',
          fontSize: 11.5,
          color: 'var(--color-text-muted, #6b7280)',
          textAlign: 'center',
        }}
      >
        <div style={{ fontWeight: 600, marginBottom: 4, textTransform: 'uppercase', letterSpacing: 0.5, fontSize: 10 }}>
          {side === 'old' ? 'Previous creative' : 'New creative'}
        </div>
        <div style={{ fontStyle: 'italic' }}>
          {asset?.not_available_reason || 'Not available.'}
        </div>
      </div>
    )
  }
  return (
    <div
      style={{
        flex: 1,
        minWidth: 0,
        padding: 12,
        border: '1px solid var(--border, var(--surface-3))',
        borderRadius: 8,
        background: 'var(--surface)',
      }}
    >
      <div style={{ fontWeight: 700, fontSize: 10, textTransform: 'uppercase', letterSpacing: 0.5, color: side === 'old' ? '#b91c1c' : '#15803d', marginBottom: 6 }}>
        {side === 'old' ? 'Previous' : 'New'}
      </div>
      {asset.thumbnail_url && (
        <div
          style={{
            aspectRatio: '1 / 1',
            background: 'var(--surface-2)',
            borderRadius: 6,
            overflow: 'hidden',
            marginBottom: 8,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {asset.thumbnail_url.startsWith('http') ? (
            <img
              src={asset.thumbnail_url}
              alt=""
              style={{ width: '100%', height: '100%', objectFit: 'cover' }}
              onError={(e) => {
                (e.target as HTMLImageElement).style.display = 'none'
              }}
            />
          ) : (
            <ImageIcon size={20} style={{ color: 'var(--color-text-muted, #6b7280)' }} />
          )}
        </div>
      )}
      {asset.headline && (
        <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-text, #111827)', marginBottom: 3, overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
          {asset.headline}
        </div>
      )}
      {asset.body && (
        <div style={{ fontSize: 11, color: 'var(--color-text-muted, #6b7280)', overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical' }}>
          {asset.body}
        </div>
      )}
      {asset.cta_type && (
        <div
          style={{
            display: 'inline-block',
            marginTop: 6,
            padding: '2px 7px',
            fontSize: 10,
            fontWeight: 700,
            letterSpacing: 0.4,
            textTransform: 'uppercase',
            background: 'color-mix(in srgb, var(--mod-meta, #5b8def) 12%, transparent)',
            color: 'var(--mod-meta, #5b8def)',
            borderRadius: 4,
          }}
        >
          {asset.cta_type}
        </div>
      )}
    </div>
  )
}

const CreativeDiffPanel = ({ diff }: { diff: CreativeDiffResponse | null }) => {
  if (!diff) return null
  if (!diff.applicable) return null  // hidden for non-creative events
  return (
    <div style={{ marginTop: 12 }}>
      <div className="mc-slice-label" style={{ margin: '0 0 6px 0' }}>
        Creative diff
      </div>
      <div style={{ display: 'flex', gap: 10, alignItems: 'stretch' }}>
        <CreativeCard side="old" asset={diff.old} />
        <div style={{ display: 'flex', alignItems: 'center', color: 'var(--color-text-muted, #6b7280)', fontSize: 16 }}>
          →
        </div>
        <CreativeCard side="new" asset={diff.new} />
      </div>
    </div>
  )
}

function formatSyncRelative(syncedAt: string | null | undefined): string {
  if (!syncedAt) return 'unknown'
  const ms = Date.now() - new Date(syncedAt).getTime()
  const m = Math.floor(ms / 60_000)
  if (m < 1) return 'just now'
  if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ago`
  const d = Math.floor(h / 24)
  return `${d}d ago`
}

const ChangeEventCard = ({ event }: { event: ChangeEventRow }) => {
  const [expanded, setExpanded] = useState(false)
  const [showRaw, setShowRaw] = useState(false)
  const [detail, setDetail] = useState<ChangeEventDetailResponse | null>(null)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [ctx, setCtx] = useState<ChangeEventContextResponse | null>(null)
  const [ctxError, setCtxError] = useState<string | null>(null)
  const [impact, setImpact] = useState<ImpactResponse | null>(null)
  const [impactError, setImpactError] = useState<string | null>(null)
  const [creativeDiff, setCreativeDiff] = useState<CreativeDiffResponse | null>(null)
  const [creativeDiffError, setCreativeDiffError] = useState<string | null>(null)
  // Bumped to force the useEffect to re-run when the user retries a failed fetch.
  const [retryNonce, setRetryNonce] = useState(0)
  const { icon: Icon, family } = iconFor(event.icon)
  const isCreativeEvent = family === 'creative'

  // Pre-fetch impact eagerly (without expanding) so the headline chip can
  // render right away. Skip for ACCOUNT-level events (no row-level join).
  // Cache the result inside this card; never re-fetch unless the event id
  // changes — or the user clicks retry on a prior failure.
  useEffect(() => {
    if (impact !== null) return
    if (event.object_type_raw === 'ACCOUNT') return
    let cancelled = false
    setImpactError(null)
    metaChangeEventsApi
      .impact(event.id, 14)
      .then((r) => { if (!cancelled) setImpact(r) })
      .catch((e: unknown) => {
        if (cancelled) return
        // Surface the error instead of swallowing — the user sees a one-line
        // notice + Retry button inside the expanded card. The headline chip
        // stays blank but the rest of the card still renders.
        setImpactError(e instanceof Error ? e.message : String(e))
      })
    return () => { cancelled = true }
  }, [event.id, event.object_type_raw, impact, retryNonce])

  // Show the translated_event_type sub-line only when it differs from the
  // rendered headline — otherwise it's redundant noise. The renderer often
  // builds a richer headline than Meta's raw label (e.g. "$100.00 → $150.00"
  // vs "Daily budget changed"), so this is genuinely additive when shown.
  // Suppress when either string is a substring of the other ("Creative
  // updated" vs "Ad creative updated") — same info, only longer.
  const showTranslated = (() => {
    if (!event.translated_event_type) return false
    const t = event.translated_event_type.toLowerCase().trim()
    const h = event.headline.toLowerCase().split(':')[0].trim()
    if (!t || t === h) return false
    return !t.includes(h) && !h.includes(t)
  })()

  useEffect(() => {
    if (!expanded || detail) return
    let cancelled = false
    metaChangeEventsApi
      .detail(event.id, 14)
      .then((d) => { if (!cancelled) setDetail(d) })
      .catch((e: unknown) => { if (!cancelled) setDetailError(e instanceof Error ? e.message : String(e)) })
    return () => { cancelled = true }
  }, [expanded, detail, event.id])

  // Object-context strip — fetched lazily on first expand. Failure used to
  // be silent (the strip just didn't render); now we capture the message so
  // the user sees what went wrong and can retry. The strip itself is
  // additive (not load-blocking), so a failure here still leaves the rest
  // of the card usable.
  useEffect(() => {
    if (!expanded || ctx) return
    let cancelled = false
    setCtxError(null)
    metaChangeEventsApi
      .context(event.id)
      .then((c) => { if (!cancelled) setCtx(c) })
      .catch((e: unknown) => {
        if (cancelled) return
        setCtxError(e instanceof Error ? e.message : String(e))
      })
    return () => { cancelled = true }
  }, [expanded, ctx, event.id, retryNonce])

  // Creative diff — only fetched when the event is in the creative family.
  // Same lazy-on-expand pattern; backend returns applicable=false for
  // non-creative events so the panel hides itself even if we did fetch.
  useEffect(() => {
    if (!expanded || creativeDiff || !isCreativeEvent) return
    let cancelled = false
    setCreativeDiffError(null)
    metaChangeEventsApi
      .creativeDiff(event.id)
      .then((d) => { if (!cancelled) setCreativeDiff(d) })
      .catch((e: unknown) => {
        if (cancelled) return
        setCreativeDiffError(e instanceof Error ? e.message : String(e))
      })
    return () => { cancelled = true }
  }, [expanded, creativeDiff, isCreativeEvent, event.id, retryNonce])

  const hasAnyDetailError = Boolean(impactError || ctxError || creativeDiffError || detailError)
  const retryFailedFetches = useCallback(() => {
    // Reset only the panels that failed; leave successful results intact.
    // Bumping `retryNonce` re-runs the useEffects whose deps include it.
    if (detailError) {
      setDetail(null)
      setDetailError(null)
    }
    if (impactError) {
      setImpact(null)
      setImpactError(null)
    }
    if (ctxError) {
      setCtx(null)
      setCtxError(null)
    }
    if (creativeDiffError) {
      setCreativeDiff(null)
      setCreativeDiffError(null)
    }
    setRetryNonce((n) => n + 1)
  }, [detailError, impactError, ctxError, creativeDiffError])

  return (
    <div
      className={`mc-card sig-${event.significance} ${expanded ? 'is-expanded' : ''}`}
      onClick={() => setExpanded((v) => !v)}
    >
      <div className="mc-card-row">
        <div className={`mc-icon fam-${family}`}>
          <Icon size={16} />
        </div>
        <div className="mc-body">
          <div className="mc-headline-row">
            <span className="mc-headline">{event.headline}</span>
            <SignificancePill s={event.significance} />
            <ImpactChip impact={impact} />
          </div>
          <div className="mc-meta-row">
            <span className="mc-object-type">{event.object_type}</span>
            {event.object_name && (
              <>
                <span className="mc-meta-dot">•</span>
                <span className="mc-object-name" title={event.object_name}>
                  {event.object_name}
                </span>
              </>
            )}
            {event.account_name && (
              <>
                <span className="mc-meta-dot">•</span>
                <span
                  className="mc-account-chip"
                  title={`Account ${event.account_id}`}
                >
                  {event.account_name}
                </span>
              </>
            )}
            {event.actor_name && (
              <>
                <span className="mc-meta-dot">•</span>
                <span className="mc-actor-inline">
                  <span
                    className="mc-avatar"
                    style={{ background: actorColor(event.actor_name) }}
                    title={event.actor_id ? `Actor ID: ${event.actor_id}` : undefined}
                    aria-hidden="true"
                  >
                    {actorInitials(event.actor_name)}
                  </span>
                  <span className="mc-actor-name">{event.actor_name}</span>
                </span>
              </>
            )}
            <span className="mc-meta-dot">•</span>
            <span className="mc-time" title={formatTimeTitle(event.event_time)}>
              {formatTime(event.event_time)}
            </span>
          </div>
        </div>
        <ChevronRight size={14} className="mc-chevron" />
      </div>

      {expanded && (() => {
        // Collapse the three "we don't have data for this" panels into one
        // compact notice when ALL of them came back empty. Three stacked
        // "unavailable / insufficient / no data" messages read as "the
        // product knows nothing" even though the headline + diff already
        // answered what/when/who. We only collapse once every panel has
        // actually loaded its empty verdict — never on the loading flash.
        const ctxLoadedEmpty = ctx !== null && !ctx.found
        const impactLoadedEmpty =
          impact !== null &&
          (!impact.applicable ||
            impact.confidence === 'insufficient_data' ||
            impact.confidence === 'unavailable')
        const sliceLoadedEmpty =
          detail !== null &&
          detail.metric_slice.length === 0 &&
          detail.metric_slice_object_level !== 'unavailable'
        const allEvidenceEmpty =
          ctxLoadedEmpty && impactLoadedEmpty && sliceLoadedEmpty

        return (
        <div className="mc-expanded" onClick={(e) => e.stopPropagation()}>
          {hasAnyDetailError && (
            <div
              className="mc-detail-error"
              role="alert"
              style={{
                display: 'flex',
                gap: 8,
                alignItems: 'flex-start',
                padding: '8px 10px',
                marginBottom: 8,
                borderRadius: 6,
                border: '1px solid #fca5a5',
                background: '#fef2f2',
                fontSize: 12,
                color: '#7f1d1d',
              }}
            >
              <Info size={14} style={{ marginTop: 1, flexShrink: 0 }} />
              <div style={{ flex: 1 }}>
                <strong>Couldn't load some detail panels.</strong>{' '}
                {[
                  impactError && `Impact: ${impactError}`,
                  ctxError && `Context: ${ctxError}`,
                  creativeDiffError && `Creative: ${creativeDiffError}`,
                  detailError && `Metric slice: ${detailError}`,
                ].filter(Boolean).join(' · ')}
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  retryFailedFetches()
                }}
                style={{
                  border: '1px solid #7f1d1d',
                  background: 'transparent',
                  color: '#7f1d1d',
                  padding: '2px 8px',
                  borderRadius: 4,
                  fontSize: 11,
                  cursor: 'pointer',
                }}
              >
                Retry
              </button>
            </div>
          )}
          {allEvidenceEmpty ? (
            <div className="mc-limited" role="note">
              <Info size={16} className="mc-limited-icon" />
              <div>
                <span className="mc-limited-title">Limited context for this event.</span>
                The {event.object_type} isn't in our local mirror, and we
                don't have enough surrounding metrics to compute an impact
                delta or render a metric slice. The headline above and the
                diff below are the full record of this change.
              </div>
            </div>
          ) : (
            <>
              {/* Object-context strip — current state of the campaign/ad set/ad
                  this event modified. Sits above the diff so the user can see
                  whether the change still matters (paused vs active, current
                  budget vs the changed value, etc.). */}
              <ContextPanel ctx={ctx} />

              {/* Impact detail (Tier 2+3) — pre/post grid + attributed leads. */}
              <ImpactDetailPanel impact={impact} />

              {/* Full funnel (Deep tier) — multi-window + admit + revenue +
                  causal baseline. Lives below the single-window impact summary
                  so the user can drill from 7d CPL → 60d admit cycle without
                  leaving the card. ACCOUNT-level events have no row-level
                  metric join, so we skip the funnel for them. */}
              {event.object_type_raw !== 'ACCOUNT' && (
                <FunnelPanel eventId={event.id} />
              )}
            </>
          )}

          {/* Creative diff (Tier 4) — old vs new creative for creative events. */}
          {isCreativeEvent && <CreativeDiffPanel diff={creativeDiff} />}

          {/* Metadata strip — the fields the compact card omits. Power users
              need these for filtering, deep-linking, and debugging odd events. */}
          <div className="mc-detail-meta">
            <div className="mc-detail-kv">
              <span className="mc-detail-k">Event</span>
              <span className="mc-detail-v" title={event.event_type}>
                {humanizeEventType(event.event_type)}
              </span>
            </div>
            <div className="mc-detail-kv">
              <span className="mc-detail-k">Object ID</span>
              <span className="mc-detail-v" title={event.object_id}>
                {event.object_id}
              </span>
            </div>
            {showTranslated && event.translated_event_type && (
              <div className="mc-detail-kv">
                <span className="mc-detail-k">Meta label</span>
                <span className="mc-detail-v" title={event.translated_event_type}>
                  {event.translated_event_type}
                </span>
              </div>
            )}
            <div className="mc-detail-kv">
              <span className="mc-detail-k">Account</span>
              <span className="mc-detail-v" title={event.account_id}>
                {event.account_name || event.account_id}
              </span>
            </div>
            {event.actor_id && (
              <div className="mc-detail-kv">
                <span className="mc-detail-k">Actor ID</span>
                <span className="mc-detail-v">{event.actor_id}</span>
              </div>
            )}
            <div className="mc-detail-kv">
              <span className="mc-detail-k">Synced</span>
              <span className="mc-detail-v">
                {formatSyncRelative(event.synced_at)}
              </span>
            </div>
          </div>

          {event.diff.length > 0 ? (
            event.diff.map((d, i) => (
              <DiffRow key={i} label={d.field} before={d.before} after={d.after} />
            ))
          ) : (
            <div style={{ fontSize: 12, color: 'var(--color-text-muted, #6b7280)' }}>
              No structured diff for this event type.
            </div>
          )}
          {detailError && (
            <div style={{ fontSize: 12, color: '#dc2626', marginTop: 8 }}>
              Couldn't load metric slice: {detailError}
            </div>
          )}
          {/* Metric slice — suppressed when allEvidenceEmpty since the
              consolidated "Limited context" notice above already covers it. */}
          {detail && !allEvidenceEmpty && (
            <>
              <div className="mc-slice-label">±14-day metric slice</div>
              <MetricSliceChart detail={detail} />
            </>
          )}

          {/* Raw extra_data — disclosure, hidden by default. Stops the feed
              looking like a JSON debugger while still giving power users an
              escape hatch for unknown event types whose payload shape we
              don't yet have a bespoke renderer for. */}
          {event.extra_data != null && (
            <>
              <button
                type="button"
                className="mc-raw-toggle"
                onClick={() => setShowRaw((v) => !v)}
              >
                {showRaw ? 'Hide' : 'View'} raw payload
              </button>
              {showRaw && (
                <pre className="mc-raw-payload">
                  {JSON.stringify(event.extra_data, null, 2)}
                </pre>
              )}
            </>
          )}
        </div>
        )
      })()}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Feed — day-grouped with timeline spine, or flat for non-day groupings
// ---------------------------------------------------------------------------
type SortMode = 'newest' | 'oldest' | 'impact'

// Soft cap on rendered cards. Each card mounts its own eager-impact fetch +
// expandable detail useEffects, so an unbounded feed (after many "Load more"
// clicks) can spike memory and per-card listeners. Pagination is 50/page →
// this is 5 pages worth, plenty for a normal browsing session. When the cap
// kicks in we render a notice + keep "Load more" disabled so the user can't
// pile on more invisible state.
const FEED_RENDER_CAP = 250

function sortEvents(events: ChangeEventRow[], mode: SortMode): ChangeEventRow[] {
  const arr = [...events]
  if (mode === 'oldest') {
    arr.sort((a, b) => new Date(a.event_time).getTime() - new Date(b.event_time).getTime())
  } else if (mode === 'impact') {
    const rank = { high: 0, medium: 1, low: 2 } as const
    arr.sort((a, b) => {
      const d = rank[a.significance] - rank[b.significance]
      if (d !== 0) return d
      return new Date(b.event_time).getTime() - new Date(a.event_time).getTime()
    })
  } else {
    arr.sort((a, b) => new Date(b.event_time).getTime() - new Date(a.event_time).getTime())
  }
  return arr
}

const ChangesFeed = ({
  events,
  loading,
  hasMore,
  onLoadMore,
  loadingMore,
  sort,
}: {
  events: ChangeEventRow[]
  loading: boolean
  hasMore: boolean
  onLoadMore: () => void
  loadingMore: boolean
  sort: SortMode
}) => {
  const isTruncated = events.length > FEED_RENDER_CAP
  const renderedEvents = useMemo(
    () => (isTruncated ? events.slice(0, FEED_RENDER_CAP) : events),
    [events, isTruncated],
  )

  const grouped = useMemo(() => {
    const sorted = sortEvents(renderedEvents, sort)
    const buckets = new Map<number, { label: string; date: string; events: ChangeEventRow[] }>()
    for (const ev of sorted) {
      const dayStart = startOfLocalDay(ev.event_time)
      const existing = buckets.get(dayStart)
      if (existing) existing.events.push(ev)
      else
        buckets.set(dayStart, {
          label: relativeDayLabel(dayStart),
          date: formatDateHeader(dayStart),
          events: [ev],
        })
    }
    const entries = Array.from(buckets.entries())
    entries.sort((a, b) => (sort === 'oldest' ? a[0] - b[0] : b[0] - a[0]))
    return entries
  }, [renderedEvents, sort])

  if (loading && events.length === 0) {
    return (
      <div>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="mc-skeleton">
            <div className="mc-skeleton-pulse" style={{ width: 34, height: 34 }} />
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div className="mc-skeleton-pulse" style={{ width: '40%', height: 14 }} />
              <div className="mc-skeleton-pulse" style={{ width: '70%', height: 11 }} />
            </div>
          </div>
        ))}
      </div>
    )
  }

  if (events.length === 0) {
    return (
      <div className="mc-empty">
        <History size={32} className="mc-empty-icon" />
        <div className="mc-empty-title">No changes match your filters</div>
        <div className="mc-empty-sub">Try widening the date range or clearing the filters above.</div>
      </div>
    )
  }

  return (
    <div className="mc-feed">
      {grouped.map(([dayStart, group]) => {
        const high = group.events.filter((e) => e.significance === 'high').length
        return (
          <div key={dayStart} className="mc-day-group">
            <div className="mc-day-header">
              <span className="mc-day-label">{group.label}</span>
              <span className="mc-day-date">{group.date}</span>
              <span className="mc-day-count">
                · {group.events.length} change{group.events.length === 1 ? '' : 's'}
              </span>
              {high > 0 && <span className="mc-day-high">{high} high-impact</span>}
            </div>
            <div className="mc-day-body">
              {group.events.map((ev) => (
                <ChangeEventCard key={ev.id} event={ev} />
              ))}
            </div>
          </div>
        )
      })}

      {isTruncated && (
        <div
          role="note"
          style={{
            margin: '8px 0',
            padding: '8px 12px',
            borderRadius: 6,
            border: '1px dashed var(--border, #d1d5db)',
            background: 'var(--surface, #f9fafb)',
            color: 'var(--color-text-muted, #6b7280)',
            fontSize: 12,
            textAlign: 'center',
          }}
        >
          Showing first {FEED_RENDER_CAP} of {events.length} loaded changes —
          narrow the filters or shorten the date range to see older entries.
        </div>
      )}

      {hasMore && (
        <div className="mc-load-more">
          <button
            type="button"
            className="ma-btn ma-btn-ghost"
            onClick={onLoadMore}
            disabled={loadingMore || isTruncated}
            title={isTruncated ? 'Render cap reached — filter the feed to load more' : undefined}
          >
            {loadingMore ? 'Loading…' : 'Load more'}
          </button>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Top-level tab
// ---------------------------------------------------------------------------
//
// The exported `ChangesTab` wraps the inner `ChangesTabInner` in an
// ErrorBoundary so a synchronous throw from anywhere inside (one of the
// sub-panels, a JSON-shape surprise, an API-client refactor that breaks
// runtime types) only blows up THIS tab, not the surrounding dashboard.
// All callers (MetaDashboard, integration tests) get the wrapped version.
export const ChangesTab = (props: Props) => (
  <ChangesTabErrorBoundary>
    <ChangesTabInner {...props} />
  </ChangesTabErrorBoundary>
)

const ChangesTabInner = ({ scope, refreshNonce }: Props) => {
  // Feed state
  const [feed, setFeed] = useState<ChangeEventRow[]>([])
  const [facets, setFacets] = useState<ChangeEventFeedResponse['facets'] | null>(null)
  const [nextCursor, setNextCursor] = useState<number | null>(null)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [summary, setSummary] = useState<ChangeEventSummaryResponse | null>(null)
  const [health, setHealth] = useState<ChangeEventsHealthResponse | null>(null)

  // Filter state
  const [activePreset, setActivePreset] = useState<string>('all')
  const [significance, setSignificance] = useState<'all' | 'high'>('all')
  const [objectType, setObjectType] = useState<string | null>(null)
  const [eventType, setEventType] = useState<string | null>(null)
  const [actor, setActor] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [daysOverride, setDaysOverride] = useState<number | null>(null)

  // Sort
  const [sort, setSort] = useState<SortMode>('newest')

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 250)
    return () => clearTimeout(t)
  }, [search])

  const applyPreset = (id: string) => {
    setActivePreset(id)
    const preset = PRESETS.find((p) => p.id === id)
    if (!preset) return
    // Reset all preset-controlled axes to defaults, then layer the preset on.
    setSignificance(preset.apply.significance === 'high' ? 'high' : 'all')
    setEventType(preset.apply.eventTypeKeyword ?? null)
    setObjectType(preset.apply.objectType ?? null)
    setDaysOverride(preset.apply.daysOverride ?? null)
  }

  const clearAllFilters = () => {
    setActivePreset('all')
    setSignificance('all')
    setObjectType(null)
    setEventType(null)
    setActor(null)
    setSearch('')
    setDaysOverride(null)
  }

  // Compose query options. `daysOverride` (from "Today only" preset) wins over
  // scope.days; otherwise spread the dashboard scope as-is.
  const baseOptions = useMemo<ChangeEventsQueryOptions>(() => {
    const o: ChangeEventsQueryOptions = { ...scope }
    if (daysOverride != null) {
      o.days = daysOverride
      delete o.start_date
      delete o.end_date
    }
    if (significance === 'high') o.significance = 'high'
    if (objectType) o.object_type = objectType
    if (eventType) o.event_type = eventType
    if (actor) o.actor_id = actor
    if (debouncedSearch) o.search = debouncedSearch
    return o
  }, [scope, daysOverride, significance, objectType, eventType, actor, debouncedSearch])

  // Page 1 (and refetch on filter / refresh change)
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    setFeed([])
    setNextCursor(null)
    setHasMore(false)
    metaChangeEventsApi
      .list({ ...baseOptions, limit: 50 })
      .then((r) => {
        if (cancelled) return
        setFeed(r.events)
        setFacets(r.facets)
        setNextCursor(r.next_cursor)
        setHasMore(r.has_more)
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e))
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [baseOptions, refreshNonce])

  // Summary + health — refetch only on refresh / scope change (not per filter).
  // Failures are non-fatal (the hero strip and pipeline banner just don't
  // render); log to the console so they're visible during debugging instead
  // of vanishing entirely.
  useEffect(() => {
    let cancelled = false
    metaChangeEventsApi
      .summary({ ...scope })
      .then((s) => { if (!cancelled) setSummary(s) })
      .catch((e: unknown) => {
        if (!cancelled) console.warn('[meta-changes] summary fetch failed:', e)
      })
    metaChangeEventsApi
      .health()
      .then((h) => { if (!cancelled) setHealth(h) })
      .catch((e: unknown) => {
        if (!cancelled) console.warn('[meta-changes] health fetch failed:', e)
      })
    return () => { cancelled = true }
  }, [scope, refreshNonce])

  const loadMore = () => {
    if (!nextCursor || loadingMore) return
    setLoadingMore(true)
    metaChangeEventsApi
      .list({ ...baseOptions, limit: 50, cursor: nextCursor })
      .then((r) => {
        setFeed((prev) => [...prev, ...r.events])
        setNextCursor(r.next_cursor)
        setHasMore(r.has_more)
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoadingMore(false))
  }

  const actorLabel = useMemo(() => {
    if (!actor) return null
    return facets?.actors.find((a) => a.value === actor)?.label || actor
  }, [actor, facets])

  const hasAnyFilter =
    significance !== 'all' ||
    objectType !== null ||
    eventType !== null ||
    actor !== null ||
    debouncedSearch !== '' ||
    daysOverride !== null

  return (
    <div>
      <PipelineHealthBanner health={health} />
      <HeroStrip summary={summary} health={health} />
      <CohortInsightsPanel
        scope={scope}
        refreshNonce={refreshNonce}
        onSelectCohort={(et) => {
          // Click a cohort row → filter the feed to that event_type.
          setEventType(et)
          setActivePreset('all')
        }}
      />
      <SessionsPanel scope={scope} refreshNonce={refreshNonce} />
      <ActorScorecardsPanel scope={scope} refreshNonce={refreshNonce} />

      <div className="mc-controls">
        {/* Quick-filter presets */}
        <div className="mc-controls-row">
          <span className="mc-toggle-label">Quick filter</span>
          {PRESETS.map((p) => (
            <Chip
              key={p.id}
              active={activePreset === p.id}
              icon={p.icon}
              onClick={() => applyPreset(p.id)}
            >
              {p.label}
            </Chip>
          ))}

          <div className="mc-controls-spacer" />

          <span className="mc-toggle-label">Sort</span>
          <div className="mc-toggle-group">
            <button
              type="button"
              className={`mc-toggle-btn ${sort === 'newest' ? 'is-active' : ''}`}
              onClick={() => setSort('newest')}
            >
              <ArrowDown size={11} style={{ verticalAlign: 'middle' }} /> Newest
            </button>
            <button
              type="button"
              className={`mc-toggle-btn ${sort === 'oldest' ? 'is-active' : ''}`}
              onClick={() => setSort('oldest')}
            >
              <ArrowUp size={11} style={{ verticalAlign: 'middle' }} /> Oldest
            </button>
            <button
              type="button"
              className={`mc-toggle-btn ${sort === 'impact' ? 'is-active' : ''}`}
              onClick={() => setSort('impact')}
            >
              <Sparkles size={11} style={{ verticalAlign: 'middle' }} /> Impact
            </button>
          </div>
        </div>

        {/* Object-type facet row (only shown if facets loaded with >0 buckets) */}
        {facets && facets.object_types.length > 0 && (
          <div className="mc-controls-row">
            <span className="mc-toggle-label">Object</span>
            {facets.object_types.map((b) => (
              <Chip
                key={b.value}
                active={objectType === b.label}
                count={b.count}
                onClick={() => setObjectType(objectType === b.label ? null : b.label)}
              >
                {b.label}
              </Chip>
            ))}
          </div>
        )}

        {/* Actor facet row */}
        {facets && facets.actors.length > 0 && (
          <div className="mc-controls-row">
            <span className="mc-toggle-label">Actor</span>
            {facets.actors.slice(0, 8).map((b) => (
              <Chip
                key={b.value}
                active={actor === b.value}
                count={b.count}
                onClick={() => setActor(actor === b.value ? null : b.value)}
                icon={User}
              >
                {b.label}
              </Chip>
            ))}
          </div>
        )}

        {/* Search */}
        <div className="mc-search">
          <Search size={14} style={{ color: 'var(--color-text-muted, #6b7280)' }} />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by object name, actor, or event type…"
          />
          {search && (
            <button
              type="button"
              className="mc-chip-x"
              onClick={() => setSearch('')}
              style={{ background: 'var(--surface-3)' }}
              aria-label="Clear search"
            >
              <X size={10} />
            </button>
          )}
        </div>

        {/* Active filter chip rail */}
        {hasAnyFilter && (
          <div className="mc-active-filters">
            <span className="mc-active-label">Active</span>
            {significance === 'high' && (
              <RemovableChip label="High-impact" onRemove={() => setSignificance('all')} />
            )}
            {objectType && (
              <RemovableChip label={`Type: ${objectType}`} onRemove={() => setObjectType(null)} />
            )}
            {eventType && (
              <RemovableChip
                label={`Event: ${eventType.replace(/_/g, ' ')}`}
                onRemove={() => setEventType(null)}
              />
            )}
            {actor && actorLabel && (
              <RemovableChip label={`Actor: ${actorLabel}`} onRemove={() => setActor(null)} />
            )}
            {debouncedSearch && (
              <RemovableChip label={`Search: "${debouncedSearch}"`} onRemove={() => setSearch('')} />
            )}
            {daysOverride !== null && (
              <RemovableChip
                label={daysOverride === 1 ? 'Today only' : `Last ${daysOverride} days`}
                onRemove={() => {
                  setDaysOverride(null)
                  setActivePreset('all')
                }}
              />
            )}
            <button type="button" className="mc-active-clear" onClick={clearAllFilters}>
              Clear all
            </button>
          </div>
        )}
      </div>

      {error && (
        <div
          className="mc-banner"
          style={{
            background: 'rgba(220, 38, 38, 0.06)',
            borderColor: 'rgba(220, 38, 38, 0.25)',
            color: '#dc2626',
          }}
        >
          <AlertTriangle size={18} className="mc-banner-icon" style={{ color: '#dc2626' }} />
          <div>{error}</div>
        </div>
      )}

      <ChangesFeed
        events={feed}
        loading={loading}
        hasMore={hasMore}
        onLoadMore={loadMore}
        loadingMore={loadingMore}
        sort={sort}
      />
    </div>
  )
}
