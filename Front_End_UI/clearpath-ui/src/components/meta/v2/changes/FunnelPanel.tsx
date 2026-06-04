/**
 * FunnelPanel — multi-window admit funnel + causal baseline.
 *
 * Lives in the expanded ChangeEventCard. Replaces the single-window impact
 * panel when the user wants to see the full change → lead → admit → revenue
 * chain at 7d / 30d / 60d / 90d horizons + the org-wide baseline subtraction.
 *
 * Layout: a window-selector tab strip at top, then a 3-column grid:
 *   Leads → Admits → Revenue / CPA
 *
 * The causal baseline row is rendered below when available — shows the
 * org-wide trend over the same window and the difference-in-differences
 * "change-attributable" delta.
 */
import { useEffect, useState } from 'react'
import { Sparkles, Users, UserCheck, DollarSign, AlertCircle } from 'lucide-react'
import {
  metaChangeEventsApi,
  type MultiWindowImpactResponse,
  type WindowedImpact,
} from '../../../../services/metaChangeEventsApi'

interface Props {
  eventId: number
}

function fmtPct(v: number | null | undefined): string {
  if (v == null) return '—'
  return `${v > 0 ? '+' : ''}${v.toFixed(1)}%`
}
function fmtMoney(v: number | null | undefined): string {
  if (v == null) return '—'
  return `$${v.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
}
function fmtInt(v: number | null | undefined): string {
  if (v == null) return '—'
  return v.toLocaleString()
}

const FunnelStage = ({
  title,
  icon: Icon,
  pre,
  post,
  delta,
  tone,
  hint,
}: {
  title: string
  icon: React.ComponentType<{ size?: number }>
  pre: string
  post: string
  delta: string
  tone: 'up' | 'down' | 'flat' | 'leads'
  hint?: string
}) => {
  const toneClass = `imp-${tone === 'leads' ? 'leads' : tone}`
  return (
    <div
      style={{
        flex: 1,
        background: 'var(--surface-2)',
        borderRadius: 8,
        padding: '10px 12px',
        minWidth: 0,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 5,
          fontSize: 10,
          fontWeight: 700,
          textTransform: 'uppercase',
          letterSpacing: 0.5,
          color: 'var(--color-text-muted, #6b7280)',
          marginBottom: 6,
        }}
        title={hint}
      >
        <Icon size={11} />
        {title}
      </div>
      <div
        style={{
          fontSize: 13,
          fontWeight: 600,
          color: 'var(--color-text, #111827)',
          fontVariantNumeric: 'tabular-nums',
        }}
      >
        {pre} → {post}
      </div>
      <div
        className={`mc-impact-cell-delta ${toneClass}`}
        style={{ marginTop: 2 }}
      >
        {delta}
      </div>
    </div>
  )
}

const WindowedRow = ({ row }: { row: WindowedImpact }) => {
  if (row.confidence === 'insufficient_data') {
    return (
      <div style={{ padding: 14, fontSize: 12, color: 'var(--color-text-muted, #6b7280)', fontStyle: 'italic' }}>
        Not enough metrics data on either side of this event for the {row.window_days}-day window. Co-events: {row.co_event_count}.
      </div>
    )
  }
  const f = row.funnel
  return (
    <div>
      {/* 3-stage funnel: leads · admits · revenue/CPA */}
      <div style={{ display: 'flex', gap: 8 }}>
        <FunnelStage
          title="Leads"
          icon={Users}
          pre={f ? fmtInt(f.leads_pre) : fmtInt(row.pre?.leads)}
          post={f ? fmtInt(f.leads_post) : fmtInt(row.post?.leads)}
          delta={
            row.leads_delta_abs == null
              ? '—'
              : `${row.leads_delta_abs > 0 ? '+' : ''}${row.leads_delta_abs}`
          }
          tone={
            (row.leads_delta_abs ?? 0) > 0
              ? 'up'
              : (row.leads_delta_abs ?? 0) < 0
                ? 'down'
                : 'flat'
          }
        />
        <FunnelStage
          title="Admits"
          icon={UserCheck}
          pre={fmtInt(f?.admits_pre)}
          post={fmtInt(f?.admits_post)}
          delta={
            !f
              ? '—'
              : f.admits_delta === 0
                ? '0'
                : `${f.admits_delta > 0 ? '+' : ''}${f.admits_delta}`
          }
          tone={
            !f
              ? 'flat'
              : f.admits_delta > 0
                ? 'up'
                : f.admits_delta < 0
                  ? 'down'
                  : 'flat'
          }
          hint={
            f
              ? `Admit lookback: ${f.admit_lookback_days}d (admits typically lag lead creation by weeks)`
              : 'Admit data unavailable — CRM admit tracking required'
          }
        />
        <FunnelStage
          title="Revenue / CPA"
          icon={DollarSign}
          pre={
            f && (f.revenue_pre != null || f.cpa_pre != null)
              ? `${fmtMoney(f.revenue_pre)} · ${f.cpa_pre != null ? `$${f.cpa_pre.toFixed(0)} CPA` : 'no CPA'}`
              : '—'
          }
          post={
            f && (f.revenue_post != null || f.cpa_post != null)
              ? `${fmtMoney(f.revenue_post)} · ${f.cpa_post != null ? `$${f.cpa_post.toFixed(0)} CPA` : 'no CPA'}`
              : '—'
          }
          delta={
            f && f.revenue_delta != null
              ? `${f.revenue_delta > 0 ? '+' : ''}${fmtMoney(f.revenue_delta)}`
              : '—'
          }
          tone={
            !f || f.revenue_delta == null
              ? 'flat'
              : f.revenue_delta > 0
                ? 'up'
                : f.revenue_delta < 0
                  ? 'down'
                  : 'flat'
          }
          hint="Revenue from admits via crm_enhancement.rate"
        />
      </div>

      {/* Causal baseline — when available, show org-wide trend + adjusted delta */}
      {row.baseline?.available && (
        <div
          style={{
            marginTop: 10,
            padding: 10,
            background: 'color-mix(in srgb, var(--mod-meta, #5b8def) 6%, transparent)',
            borderRadius: 8,
            border: '1px solid color-mix(in srgb, var(--mod-meta, #5b8def) 20%, transparent)',
          }}
        >
          <div
            style={{
              fontSize: 10,
              fontWeight: 700,
              textTransform: 'uppercase',
              letterSpacing: 0.5,
              color: 'var(--mod-meta, #5b8def)',
              marginBottom: 5,
              display: 'flex',
              alignItems: 'center',
              gap: 5,
            }}
          >
            <Sparkles size={11} />
            Causal baseline (vs. org-wide trend)
          </div>
          <div
            style={{
              display: 'flex',
              gap: 16,
              fontSize: 12,
              flexWrap: 'wrap',
              alignItems: 'baseline',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            <span>
              Org-wide CPL trend: <strong>{fmtPct(row.baseline.cpl_delta_pct)}</strong>
            </span>
            <span>
              This change CPL: <strong>{fmtPct(row.cpl_delta_pct)}</strong>
            </span>
            <span style={{ color: 'var(--mod-meta, #5b8def)', fontWeight: 700 }}>
              Change-attributable: {fmtPct(row.baseline.adjusted_cpl_delta_pct)}
            </span>
          </div>
          <div style={{ fontSize: 10.5, color: 'var(--color-text-muted, #6b7280)', marginTop: 5, fontStyle: 'italic' }}>
            Difference-in-differences proxy. Subtracts the org-wide CPL trend from this event's pre/post — what remains is the effect we can plausibly attribute to the change.
          </div>
        </div>
      )}

      {row.co_event_count > 0 && (
        <div style={{ marginTop: 8, fontSize: 10.5, color: 'var(--color-text-muted, #6b7280)', fontStyle: 'italic' }}>
          {row.co_event_count} other change{row.co_event_count === 1 ? '' : 's'} on this object in the {row.window_days}-day window — attribution is correlational, not causal.
        </div>
      )}
    </div>
  )
}

export const FunnelPanel = ({ eventId }: Props) => {
  const [data, setData] = useState<MultiWindowImpactResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [activeWindow, setActiveWindow] = useState<number>(7)

  useEffect(() => {
    let cancelled = false
    metaChangeEventsApi
      .funnel(eventId)
      .then((r) => {
        if (cancelled) return
        setData(r)
        // Default to the first window with confidence != insufficient_data
        // so the user sees the most-readable horizon first.
        const usable = r.windows.find((w) => w.confidence !== 'insufficient_data')
        if (usable) setActiveWindow(usable.window_days)
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e))
      })
    return () => { cancelled = true }
  }, [eventId])

  if (error) {
    return (
      <div style={{ marginTop: 10, fontSize: 12, color: '#dc2626', display: 'flex', gap: 6, alignItems: 'center' }}>
        <AlertCircle size={14} /> Couldn't load funnel: {error}
      </div>
    )
  }
  if (!data) return null
  if (!data.applicable) {
    return (
      <div style={{ marginTop: 10, fontSize: 12, color: 'var(--color-text-muted, #6b7280)', fontStyle: 'italic' }}>
        Funnel analysis not available for {data.object_level}-level events.
      </div>
    )
  }

  const active = data.windows.find((w) => w.window_days === activeWindow) || data.windows[0]
  if (!active) return null

  return (
    <div style={{ marginTop: 14 }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'baseline',
          gap: 14,
          marginBottom: 8,
        }}
      >
        <div
          className="mc-slice-label"
          style={{ margin: 0 }}
        >
          Full funnel · change → lead → admit → revenue
        </div>
        <div className="mc-toggle-group" style={{ marginLeft: 'auto' }}>
          {data.windows.map((w) => {
            const isActive = activeWindow === w.window_days
            const isUnavailable = w.confidence === 'insufficient_data'
            return (
              <button
                key={w.window_days}
                type="button"
                className={`mc-toggle-btn ${isActive ? 'is-active' : ''}`}
                onClick={() => setActiveWindow(w.window_days)}
                disabled={isUnavailable}
                style={isUnavailable ? { opacity: 0.4 } : undefined}
                title={
                  isUnavailable
                    ? `Insufficient data for ${w.window_days}-day window`
                    : `Pre/post ${w.window_days}-day window — ${w.confidence} confidence`
                }
              >
                {w.window_days}d
                {w.confidence === 'high' && <Sparkles size={9} style={{ marginLeft: 3 }} />}
              </button>
            )
          })}
        </div>
      </div>
      <WindowedRow row={active} />
    </div>
  )
}
