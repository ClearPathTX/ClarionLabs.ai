/**
 * BiggestChangesPanel — OverviewTab panel ranking change events by absolute
 * impact magnitude. Backs onto /meta/dashboard/changes/ranked which scores
 * pre/post insights deltas + lead attribution + confidence.
 *
 * Click a row → deep-link to the Changes tab pre-filtered to that day so the
 * user can drill into the surrounding events.
 */
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Sparkles, TrendingDown, TrendingUp, Activity, AlertCircle } from 'lucide-react'
import {
  metaChangeEventsApi,
  type RankedImpactRow,
} from '../../../../services/metaChangeEventsApi'
import type { MetaScope } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

function formatDeltaLabel(row: RankedImpactRow): string {
  const m = row.headline_metric
  if (m === 'leads') {
    const n = row.leads_delta_abs ?? 0
    if (n === 0) return '0 lead change'
    return `${n > 0 ? '+' : ''}${n} lead${Math.abs(n) === 1 ? '' : 's'}`
  }
  const v = row.headline_delta_pct
  if (v == null) return '—'
  const label = m === 'cpl' ? 'CPL' : m === 'ctr' ? 'CTR' : 'spend'
  return `${label} ${v > 0 ? '+' : ''}${v.toFixed(0)}%`
}

function relativeDay(iso: string): string {
  const d = new Date(iso)
  d.setHours(0, 0, 0, 0)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const diff = Math.round((today.getTime() - d.getTime()) / 86_400_000)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Yesterday'
  if (diff < 7) return `${diff}d ago`
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export const BiggestChangesPanel = ({ scope, refreshNonce }: Props) => {
  const navigate = useNavigate()
  const [rows, setRows] = useState<RankedImpactRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaChangeEventsApi
      .ranked({
        // 'ranked' takes its own `days` (window of events to consider) — pull
        // from the dashboard scope when possible. Custom-range scopes that
        // span >30d are capped server-side; we just send 7d for OverviewTab.
        days: scope.days && scope.days <= 30 ? scope.days : 7,
        accountId: scope.account_id,
        limit: 5,
        minConfidence: 'medium',
      })
      .then((r) => { if (!cancelled) setRows(r.events) })
      .catch((e: unknown) => { if (!cancelled) setError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [scope, refreshNonce])

  const openInChangesTab = (row: RankedImpactRow) => {
    // Deep-link to ChangesTab pre-filtered to this event's day.
    const date = row.event_time.slice(0, 10)
    const params = new URLSearchParams()
    params.set('tab', 'changes')
    params.set('range', 'custom')
    params.set('start_date', date)
    params.set('end_date', date)
    if (scope.account_id) params.set('account_id', scope.account_id)
    navigate(`/meta-dashboard?${params.toString()}`)
  }

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>
            <Sparkles size={14} style={{ verticalAlign: 'middle', marginRight: 4, color: 'var(--mod-meta, #5b8def)' }} />
            Biggest changes this week
          </h3>
          <p>Top ad-account changes by absolute impact · pre/post 7d</p>
        </div>
      </div>

      {loading && rows.length === 0 && (
        <div style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && (
        <div style={{ padding: 16, color: '#ff8a8a', fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
          <AlertCircle size={16} /> {error}
        </div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
          No high-impact changes with sufficient data in this window.
        </div>
      )}

      {rows.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 1, background: 'var(--border, #1f2a3a)' }}>
          {rows.map((row) => {
            const tone =
              row.headline_metric === 'leads'
                ? 'imp-leads'
                : row.headline_is_improvement === true
                  ? 'imp-up'
                  : row.headline_is_improvement === false
                    ? 'imp-down'
                    : 'imp-flat'
            const ArrowIcon =
              row.headline_is_improvement === true
                ? TrendingUp
                : row.headline_is_improvement === false
                  ? TrendingDown
                  : Activity
            return (
              <button
                key={row.event_id}
                type="button"
                onClick={() => openInChangesTab(row)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  padding: '10px 14px',
                  background: 'var(--surface)',
                  border: 'none',
                  cursor: 'pointer',
                  textAlign: 'left',
                  width: '100%',
                  transition: 'background 120ms',
                }}
                onMouseEnter={(e) =>
                  (e.currentTarget.style.background = 'var(--surface-2)')
                }
                onMouseLeave={(e) =>
                  (e.currentTarget.style.background = 'var(--surface)')
                }
              >
                <span className={`mc-impact ${tone}`} style={{ minWidth: 95, justifyContent: 'center' }}>
                  <ArrowIcon size={11} />
                  {formatDeltaLabel(row)}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div
                    style={{
                      fontSize: 13,
                      fontWeight: 500,
                      color: 'var(--color-text, #111827)',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {row.headline}
                  </div>
                  <div
                    style={{
                      fontSize: 11,
                      color: 'var(--color-text-muted, #6b7280)',
                      display: 'flex',
                      gap: 6,
                      flexWrap: 'wrap',
                      marginTop: 1,
                    }}
                  >
                    <span style={{ textTransform: 'capitalize' }}>{row.object_type}</span>
                    {row.object_name && (
                      <>
                        <span style={{ opacity: 0.5 }}>•</span>
                        <span
                          style={{
                            color: 'var(--color-text, #374151)',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            maxWidth: 220,
                          }}
                        >
                          {row.object_name}
                        </span>
                      </>
                    )}
                    {row.actor_name && (
                      <>
                        <span style={{ opacity: 0.5 }}>•</span>
                        <span>{row.actor_name}</span>
                      </>
                    )}
                    <span style={{ opacity: 0.5 }}>•</span>
                    <span style={{ fontVariantNumeric: 'tabular-nums' }}>
                      {relativeDay(row.event_time)}
                    </span>
                  </div>
                </div>
                <span
                  className="mc-impact-conf"
                  style={{
                    fontSize: 9,
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    letterSpacing: 0.4,
                    color: 'var(--color-text-muted, #6b7280)',
                  }}
                  title={`${row.confidence} confidence`}
                >
                  {row.confidence === 'high' ? 'HIGH CONF' : row.confidence === 'medium' ? 'MED CONF' : row.confidence.toUpperCase()}
                </span>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
