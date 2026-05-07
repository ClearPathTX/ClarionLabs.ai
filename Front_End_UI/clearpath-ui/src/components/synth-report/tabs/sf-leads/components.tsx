// SF Leads — small shared pieces: source view switcher, filter chips,
// staleness/velocity cards, mini staleness bar, and the stage-detail drawer.
// These are used by SFLeadsTab and SourceGroupDetailLeads.
import { Fragment, type JSX } from 'react'
import { ArrowLeft, X } from 'lucide-react'
import type { SFFunnelStage, StatusBreakdownItem } from '../../../../services/synthReportApi'
import { formatNumber } from '../../../../lib/utils'

// ---------------------------------------------------------------------------
// Stage colors & labels (also used by SourceGroupDetailLeads)
// ---------------------------------------------------------------------------

// Default stage colors/labels for orgs that haven't customized their pipeline.
// When per-org stage_definitions are available (from /synth-report/stage-definitions
// or /synth-report/kpis.stage_definitions), prefer those — see resolveStageColor /
// resolveStageLabel below.
export const STAGE_COLORS: Record<string, string> = {
  new: '#00c3b4',
  pending_vob: '#f59e0b',
  viable_vob: '#34d399',
  pitched: '#a855f7',
  admitted: '#10b981',
}
export const STAGE_LABELS: Record<string, string> = {
  new: 'New',
  pending_vob: 'P. VOB',
  viable_vob: 'V. VOB',
  pitched: 'Pitched',
  admitted: 'Admitted',
}
export const FUNNEL_STAGES = ['new', 'pending_vob', 'viable_vob', 'pitched', 'admitted'] as const

/**
 * Per-org stage definition shape — matches the synth_report API
 * `stage_definitions.lead` / `stage_definitions.opp` payload.
 */
export interface StageDef {
  key: string
  label: string
  color: string
  display_order: number
  is_funnel_stage: boolean
  parent_stage_key: string | null
  is_predefined: boolean
}

/**
 * Resolve a stage's display color: prefer per-org definition, fall back to
 * predefined defaults, fall back to neutral grey.
 */
export function resolveStageColor(key: string, defs?: StageDef[] | null): string {
  if (defs) {
    const hit = defs.find(d => d.key === key)
    if (hit) return hit.color
  }
  return STAGE_COLORS[key] ?? '#6b7280'
}

/**
 * Resolve a stage's display label: prefer per-org definition, fall back to
 * abbreviated predefined labels, fall back to the raw slug.
 */
export function resolveStageLabel(key: string, defs?: StageDef[] | null): string {
  if (defs) {
    const hit = defs.find(d => d.key === key)
    if (hit) return hit.label
  }
  return STAGE_LABELS[key] ?? key
}

export const STALENESS_COLORS: Record<string, string> = {
  active: '#10b981',
  aging: '#f59e0b',
  stale: '#fb923c',
  dead: '#ef4444',
  no_activity: '#6b7280',
}

export function safeDiv(num: number, den: number): number {
  return den > 0 ? Math.round((num / den) * 100) / 100 : 0
}

// ---------------------------------------------------------------------------
// SourceViewSwitcher — segmented control (used INSIDE the main view)
// ---------------------------------------------------------------------------

export interface SourceViewSwitcherProps {
  sourceGroups: { value: string; label: string }[]
  activeGroup: string
  onSelect: (group: string) => void
}

export function SourceViewSwitcher({
  sourceGroups,
  activeGroup,
  onSelect,
}: SourceViewSwitcherProps): JSX.Element {
  return (
    <div className="syn-srcfilter">
      <span className="syn-srcfilter-label">Source View</span>
      <div className="syn-srcfilter-segs">
        <button
          type="button"
          onClick={() => onSelect('')}
          className={`syn-srcfilter-seg${!activeGroup ? ' on' : ''}`}
        >
          All Sources
        </button>
        {sourceGroups.map((g) => (
          <button
            key={g.value}
            type="button"
            onClick={() => onSelect(g.value)}
            className={`syn-srcfilter-seg${activeGroup === g.value ? ' on' : ''}`}
          >
            {g.label}
          </button>
        ))}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// FilterChips — active "filtered by" pills with clear-buttons
// ---------------------------------------------------------------------------

export interface FilterChipsProps {
  owner: string
  stage: string
  onClearOwner: () => void
  onClearStage: () => void
}

export function FilterChips({
  owner,
  stage,
  onClearOwner,
  onClearStage,
}: FilterChipsProps): JSX.Element | null {
  if (!owner && !stage) return null
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
      <span
        style={{
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 9.5,
          fontWeight: 700,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
          color: 'var(--ink-mute)',
        }}
      >
        Filtered by
      </span>
      {owner && (
        <span className="syn-chip">
          Owner: {owner}
          <button type="button" className="syn-chip-clear" onClick={onClearOwner} aria-label="Clear owner filter">
            <X />
          </button>
        </span>
      )}
      {stage && (
        <span className="syn-chip">
          Stage: {STAGE_LABELS[stage] || stage}
          <button type="button" className="syn-chip-clear" onClick={onClearStage} aria-label="Clear stage filter">
            <X />
          </button>
        </span>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// StalenessCards — 5 tinted cards (active / aging / stale / dead / no_activity)
// ---------------------------------------------------------------------------

export interface StalenessCardsProps {
  data: { active: number; aging: number; stale: number; dead: number; no_activity: number }
}

type StaleTone = 'good' | 'warn' | 'bad' | 'dead' | 'mute'
interface StaleItem {
  key: 'active' | 'aging' | 'stale' | 'dead' | 'no_activity'
  label: string
  sub: string
  tone: StaleTone
}

const STALE_ITEMS: StaleItem[] = [
  { key: 'active', label: 'Active', sub: '< 7 days', tone: 'good' },
  { key: 'aging', label: 'Aging', sub: '7–14 days', tone: 'warn' },
  { key: 'stale', label: 'Stale', sub: '14–30 days', tone: 'bad' },
  { key: 'dead', label: 'Dead', sub: '30+ days', tone: 'dead' },
  { key: 'no_activity', label: 'No Activity', sub: 'Not tracked', tone: 'mute' },
]

export function StalenessCards({ data }: StalenessCardsProps): JSX.Element | null {
  const total = data.active + data.aging + data.stale + data.dead + data.no_activity
  if (total === 0) return null
  return (
    <div className="syn-staleness">
      {STALE_ITEMS.map((i) => {
        const count = data[i.key] || 0
        const pct = (count / total) * 100
        return (
          <div key={i.key} className="syn-stale" data-tone={i.tone}>
            <span className="syn-stale-eyebrow">{i.label}</span>
            <span className="syn-stale-sub">{i.sub}</span>
            <span className="syn-stale-value">{formatNumber(count)}</span>
            <span className="syn-stale-pct">{pct.toFixed(0)}% of book</span>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// VelocityCards — 4 stage-transition velocity cards
// ---------------------------------------------------------------------------

export interface VelocityCardsProps {
  data: {
    pending_vob: number | null
    viable_vob: number | null
    pitched: number | null
    admitted: number | null
  }
}

type VelocityKey = keyof VelocityCardsProps['data']

interface VelocityRow {
  key: VelocityKey
  label: string
}

const VELOCITY_ROWS: VelocityRow[] = [
  { key: 'pending_vob', label: 'New → P. VOB' },
  { key: 'viable_vob', label: 'P. VOB → V. VOB' },
  { key: 'pitched', label: 'V. VOB → Pitched' },
  { key: 'admitted', label: 'Pitched → Admitted' },
]

function velocityTone(days: number | null): StaleTone {
  if (days == null) return 'mute'
  if (days <= 3) return 'good'
  if (days <= 7) return 'warn'
  return 'bad'
}

export function VelocityCards({ data }: VelocityCardsProps): JSX.Element {
  return (
    <div className="syn-conv-grid">
      {VELOCITY_ROWS.map((r) => {
        const days = data[r.key]
        const tone = velocityTone(days)
        const valueClass =
          tone === 'good'
            ? 'syn-conv-value syn-tone-good'
            : tone === 'warn'
              ? 'syn-conv-value syn-tone-warn'
              : tone === 'bad'
                ? 'syn-conv-value syn-tone-bad'
                : 'syn-conv-value syn-tone-mute'
        return (
          <div key={r.key} className="syn-conv-cell">
            <span className="syn-conv-label">{r.label}</span>
            <span className={valueClass}>{days != null ? `${days}d` : '—'}</span>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// StalenessBar — small horizontal stacked bar (used in drill-down)
// ---------------------------------------------------------------------------

export interface StalenessBarProps {
  data: { active: number; aging: number; stale: number; dead: number; no_activity: number }
  total: number
}

export function StalenessBar({ data, total }: StalenessBarProps): JSX.Element {
  if (!total) {
    return (
      <span style={{ color: 'var(--ink-mute)', fontSize: 11 }} className="syn-tag-mute">
        —
      </span>
    )
  }
  return (
    <div
      style={{
        display: 'flex',
        height: 8,
        borderRadius: 999,
        overflow: 'hidden',
        width: '100%',
        minWidth: 80,
        background: 'var(--canvas-2)',
      }}
      title={`Active: ${data.active}, Aging: ${data.aging}, Stale: ${data.stale}, Dead: ${data.dead}, No Activity: ${data.no_activity}`}
    >
      {(['active', 'aging', 'stale', 'dead', 'no_activity'] as const).map((k) => {
        const pct = ((data[k] || 0) / total) * 100
        if (pct <= 0) return null
        return (
          <div
            key={k}
            style={{ width: `${pct}%`, backgroundColor: STALENESS_COLORS[k] }}
          />
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Stage-to-Stage Conversion Grid (4 cells)
// ---------------------------------------------------------------------------

export interface ConversionGridStep {
  from: string
  to: string
  rate: number
}

export interface StageConversionGridProps {
  steps: ConversionGridStep[]
}

export function StageConversionGrid({ steps }: StageConversionGridProps): JSX.Element {
  return (
    <div className="syn-conv-grid">
      {steps.map((s) => {
        const tone =
          s.rate >= 50 ? 'good' : s.rate >= 25 ? 'warn' : 'bad'
        const valueClass = `syn-conv-value syn-tone-${tone}`
        return (
          <div key={`${s.from}->${s.to}`} className="syn-conv-cell">
            <span className="syn-conv-label">
              {s.from} → {s.to}
            </span>
            <span className={valueClass}>{s.rate.toFixed(1)}%</span>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Stage Detail Drawer — slides in from right when a funnel bar is clicked
// ---------------------------------------------------------------------------

export interface StageDetailDrawerProps {
  stage: SFFunnelStage | null
  onClose: () => void
}

export function StageDetailDrawer({ stage, onClose }: StageDetailDrawerProps): JSX.Element | null {
  if (!stage) return null
  const breakdown: StatusBreakdownItem[] = stage.status_breakdown || []
  const stageColor = STAGE_COLORS[stage.stage] || '#6b7280'

  // Group statuses by the BUCKET the user mapped them to (bucket_key/label).
  // Falls back to legacy funnel_stage when bucket info isn't supplied.
  type GroupedItem = { items: StatusBreakdownItem[]; label: string; key: string }
  const grouped = new Map<string, GroupedItem>()
  for (const item of breakdown) {
    const key = item.bucket_key || item.funnel_stage || '_unmapped'
    const label =
      item.bucket_label ||
      STAGE_LABELS[item.funnel_stage || ''] ||
      (key === '_unmapped' ? 'Unmapped' : key)
    if (!grouped.has(key)) grouped.set(key, { items: [], label, key })
    grouped.get(key)!.items.push(item)
  }
  const maxCount = Math.max(...breakdown.map((b) => b.count), 1)

  return (
    <Fragment>
      {/* Backdrop */}
      <div
        style={{
          position: 'fixed',
          inset: 0,
          background: 'rgba(0,0,0,0.45)',
          zIndex: 40,
        }}
        onClick={onClose}
      />
      {/* Drawer */}
      <div
        style={{
          position: 'fixed',
          top: 0,
          right: 0,
          height: '100%',
          width: 420,
          maxWidth: '90vw',
          background: 'var(--surface)',
          borderLeft: '1px solid var(--border-card)',
          zIndex: 50,
          display: 'flex',
          flexDirection: 'column',
          boxShadow: '-12px 0 30px rgba(0,0,0,0.18)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '14px 18px',
            borderBottom: '1px solid var(--border-card)',
            gap: 12,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div
              style={{
                width: 10,
                height: 10,
                borderRadius: 999,
                backgroundColor: stageColor,
              }}
            />
            <div>
              <div style={{ color: 'var(--ink)', fontWeight: 600, fontSize: 14 }}>
                {stage.label}
              </div>
              <div style={{ color: 'var(--ink-mute)', fontSize: 11 }}>
                {formatNumber(stage.count)} leads · {stage.rate.toFixed(1)}% of total
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close stage detail"
            style={{
              background: 'transparent',
              border: '1px solid var(--border-card)',
              borderRadius: 6,
              color: 'var(--ink-mute)',
              padding: 6,
              cursor: 'pointer',
              display: 'inline-flex',
            }}
          >
            <X size={14} />
          </button>
        </div>

        <div style={{ flex: 1, overflowY: 'auto', padding: '14px 18px' }}>
          {breakdown.length === 0 ? (
            <p
              className="syn-empty"
              style={{ paddingTop: 32 }}
            >
              No status data available
            </p>
          ) : (
            <Fragment>
              <div
                style={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 9.5,
                  fontWeight: 700,
                  letterSpacing: '0.18em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                  marginBottom: 10,
                }}
              >
                Current Status Distribution
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {Array.from(grouped.values()).map(({ items, label: sectionLabel, key: fs }) => {
                  // Section color: prefer the predefined stage color when
                  // the bucket is one of the 5 standard stages, otherwise
                  // derive from the first item's funnel_stage (legacy
                  // fallback), otherwise neutral grey.
                  const sectionColor =
                    STAGE_COLORS[fs] ||
                    STAGE_COLORS[items[0]?.funnel_stage || ''] ||
                    '#6b7280'
                  const sectionTotal = items.reduce((s, i) => s + i.count, 0)
                  return (
                    <div key={fs} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <div
                          style={{
                            width: 8,
                            height: 8,
                            borderRadius: 999,
                            backgroundColor: sectionColor,
                          }}
                        />
                        <span
                          style={{
                            fontSize: 11,
                            fontWeight: 600,
                            color: sectionColor,
                            letterSpacing: '0.04em',
                          }}
                        >
                          {sectionLabel}
                        </span>
                        <span
                          style={{
                            marginLeft: 'auto',
                            fontSize: 10,
                            color: 'var(--ink-mute)',
                            fontVariantNumeric: 'tabular-nums',
                          }}
                        >
                          {formatNumber(sectionTotal)}
                        </span>
                      </div>
                      <div style={{ paddingLeft: 14, display: 'flex', flexDirection: 'column', gap: 6 }}>
                        {items.map((item) => {
                          const pct =
                            stage.count > 0 ? (item.count / stage.count) * 100 : 0
                          return (
                            <div key={`${item.status}-${item.funnel_stage}`}>
                              <div
                                style={{
                                  display: 'flex',
                                  alignItems: 'center',
                                  justifyContent: 'space-between',
                                  fontSize: 11.5,
                                  marginBottom: 3,
                                }}
                              >
                                <span
                                  style={{
                                    color: 'var(--ink-soft)',
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                    maxWidth: 220,
                                  }}
                                >
                                  {item.status}
                                </span>
                                <span
                                  style={{
                                    color: 'var(--ink-mute)',
                                    fontVariantNumeric: 'tabular-nums',
                                    marginLeft: 8,
                                  }}
                                >
                                  {formatNumber(item.count)}{' '}
                                  <span style={{ color: 'var(--ink-faint, var(--ink-mute))' }}>
                                    ({pct.toFixed(1)}%)
                                  </span>
                                </span>
                              </div>
                              <div
                                style={{
                                  height: 5,
                                  borderRadius: 999,
                                  background: 'var(--canvas-2)',
                                  overflow: 'hidden',
                                }}
                              >
                                <div
                                  style={{
                                    height: '100%',
                                    width: `${Math.max((item.count / maxCount) * 100, 1)}%`,
                                    backgroundColor: `${sectionColor}cc`,
                                  }}
                                />
                              </div>
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  )
                })}
              </div>
            </Fragment>
          )}
        </div>
      </div>
    </Fragment>
  )
}

// ---------------------------------------------------------------------------
// BackRow — drill-down "back to ..." nav row
// ---------------------------------------------------------------------------

export interface BackRowProps {
  label: string
  onBack: () => void
  right?: JSX.Element
}

export function BackRow({ label, onBack, right }: BackRowProps): JSX.Element {
  return (
    <div className="syn-back-row">
      <button type="button" className="syn-back-btn" onClick={onBack}>
        <ArrowLeft />
        {label}
      </button>
      <div style={{ flex: 1 }} />
      {right}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Pagination — used for paginated lead/opp lists
// ---------------------------------------------------------------------------

export interface PaginationProps {
  page: number
  pageSize: number
  total: number
  onPage: (p: number) => void
}

export function Pagination({ page, pageSize, total, onPage }: PaginationProps): JSX.Element | null {
  const totalPages = Math.ceil(total / pageSize)
  if (totalPages <= 1) return null
  return (
    <div className="syn-pagination">
      <span>{formatNumber(total)} total</span>
      <div className="syn-pagination-controls">
        <button
          type="button"
          className="syn-page-btn"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
        >
          ‹ Prev
        </button>
        <span style={{ fontVariantNumeric: 'tabular-nums' }}>
          {page} / {totalPages}
        </span>
        <button
          type="button"
          className="syn-page-btn"
          disabled={page >= totalPages}
          onClick={() => onPage(page + 1)}
        >
          Next ›
        </button>
      </div>
    </div>
  )
}
