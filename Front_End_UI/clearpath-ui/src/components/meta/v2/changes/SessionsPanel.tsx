/**
 * SessionsPanel — coordinated change clusters (Tier 5c).
 *
 * "Alice's Monday optimization, 22 changes across 4 campaigns" as a single
 * collapsible card instead of 22 individual feed cards. Helps users zoom
 * out from per-event noise to "what happened?"
 *
 * Click a session → deep-link to ChangesTab pre-filtered to that time
 * window so the user can drill back into the individual events.
 */
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Layers, ChevronRight, Sparkles } from 'lucide-react'
import {
  metaChangeEventsApi,
  type ChangeSession,
} from '../../../../services/metaChangeEventsApi'
import type { MetaScope } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

function actorColor(name: string): string {
  let h = 0
  for (let i = 0; i < name.length; i++) h = ((h << 5) - h + name.charCodeAt(i)) | 0
  return `hsl(${Math.abs(h) % 360}, 55%, 48%)`
}
function actorInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

function formatDuration(start: string, end: string): string {
  const ms = new Date(end).getTime() - new Date(start).getTime()
  const mins = Math.round(ms / 60_000)
  if (mins < 60) return `${mins}m`
  const h = Math.floor(mins / 60)
  const m = mins % 60
  return m === 0 ? `${h}h` : `${h}h ${m}m`
}

function formatSessionTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export const SessionsPanel = ({ scope, refreshNonce }: Props) => {
  const navigate = useNavigate()
  const [sessions, setSessions] = useState<ChangeSession[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaChangeEventsApi
      .sessions({
        days: Math.min(scope.days || 7, 30),
        accountId: scope.account_id,
        inactivityMinutes: 30,
        minClusterSize: 4,
      })
      .then((r) => { if (!cancelled) setSessions(r.sessions) })
      .catch(() => {})
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [scope, refreshNonce])

  if (!loading && sessions.length === 0) return null

  const openSession = (s: ChangeSession) => {
    // Deep-link to ChangesTab pre-filtered to the session's time window.
    // We use date-day granularity since the URL contract uses YYYY-MM-DD.
    const startDate = s.started_at.slice(0, 10)
    const endDate = s.ended_at.slice(0, 10)
    const params = new URLSearchParams()
    params.set('tab', 'changes')
    params.set('range', 'custom')
    params.set('start_date', startDate)
    params.set('end_date', endDate)
    if (scope.account_id) params.set('account_id', scope.account_id)
    // Pass actor as a hint to pre-filter once we add actor URL support.
    if (s.actor_id) params.set('actor_id', s.actor_id)
    navigate(`/meta-dashboard?${params.toString()}`)
  }

  return (
    <div
      className="ma-card"
      style={{
        marginBottom: 16,
        background: 'var(--surface)',
        border: '1px solid var(--border, var(--surface-3))',
        borderRadius: 12,
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '12px 16px',
          background: 'color-mix(in srgb, var(--mod-meta, #5b8def) 6%, transparent)',
          borderBottom: '1px solid var(--border, var(--surface-3))',
          display: 'flex',
          alignItems: 'baseline',
          gap: 10,
        }}
      >
        <h3 style={{ margin: 0, fontSize: 14, fontWeight: 700 }}>
          <Layers size={13} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--mod-meta, #5b8def)' }} />
          Recent optimization sessions
        </h3>
        <span style={{ fontSize: 11, color: 'var(--color-text-muted, #6b7280)' }}>
          Clusters of 4+ changes from the same operator within 30 minutes
        </span>
      </div>

      {loading && sessions.length === 0 && (
        <div style={{ padding: 16, fontSize: 12, color: 'var(--color-text-muted, #6b7280)' }}>
          Loading…
        </div>
      )}

      <div>
        {sessions.slice(0, 5).map((s) => (
          <button
            key={s.session_id}
            type="button"
            onClick={() => openSession(s)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              padding: '12px 16px',
              background: 'var(--surface)',
              border: 'none',
              borderTop: '1px solid var(--border, var(--surface-3))',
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
            <div
              style={{
                width: 32,
                height: 32,
                borderRadius: 999,
                background: actorColor(s.actor_name),
                color: '#fff',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontWeight: 700,
                fontSize: 12,
                flexShrink: 0,
              }}
            >
              {actorInitials(s.actor_name)}
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text, #111827)' }}>
                {s.actor_name}'s session
                {s.account_name && (
                  <span style={{ color: 'var(--color-text-muted, #6b7280)', fontWeight: 400, marginLeft: 8 }}>
                    on {s.account_name}
                  </span>
                )}
              </div>
              <div
                style={{
                  fontSize: 11,
                  color: 'var(--color-text-muted, #6b7280)',
                  marginTop: 2,
                  display: 'flex',
                  gap: 6,
                  flexWrap: 'wrap',
                }}
              >
                <span style={{ fontVariantNumeric: 'tabular-nums', color: 'var(--color-text, #374151)', fontWeight: 600 }}>
                  {s.event_count} changes
                </span>
                <span style={{ opacity: 0.5 }}>•</span>
                <span style={{ fontVariantNumeric: 'tabular-nums' }}>
                  {s.distinct_object_count} object{s.distinct_object_count === 1 ? '' : 's'}
                </span>
                {s.high_impact_count > 0 && (
                  <>
                    <span style={{ opacity: 0.5 }}>•</span>
                    <span style={{ color: '#b45309', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                      <Sparkles size={9} /> {s.high_impact_count} high-impact
                    </span>
                  </>
                )}
                <span style={{ opacity: 0.5 }}>•</span>
                <span>{formatDuration(s.started_at, s.ended_at)}</span>
              </div>
              <div style={{ fontSize: 10.5, color: 'var(--color-text-muted, #6b7280)', marginTop: 2, fontVariantNumeric: 'tabular-nums' }}>
                {formatSessionTime(s.started_at)}
              </div>
            </div>
            <ChevronRight size={14} style={{ color: 'var(--color-text-muted, #6b7280)', flexShrink: 0 }} />
          </button>
        ))}
      </div>
    </div>
  )
}
