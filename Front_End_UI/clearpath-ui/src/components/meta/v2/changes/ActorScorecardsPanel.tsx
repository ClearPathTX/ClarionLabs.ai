/**
 * ActorScorecardsPanel — per-actor activity + impact aggregate (Tier 5a).
 *
 * Rendered on the Changes tab below the hero strip. Shows who's been
 * making changes and how often those changes nudged the headline metric
 * in the helpful (wins) vs harmful (regressions) direction.
 *
 * Privacy posture: the endpoint already filters by org + facility scope.
 * No additional client-side privacy gating is applied — if a user can see
 * the Changes tab they can see who's been doing what.
 */
import { useEffect, useState } from 'react'
import { TrendingUp, TrendingDown, User as UserIcon } from 'lucide-react'
import {
  metaChangeEventsApi,
  type ActorScorecard,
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

const ScoreBar = ({ wins, regressions }: { wins: number; regressions: number }) => {
  const total = wins + regressions
  if (total === 0) {
    return (
      <div style={{ fontSize: 10, color: 'var(--color-text-muted, #6b7280)', fontStyle: 'italic' }}>
        no high-confidence outcomes
      </div>
    )
  }
  const winsPct = (wins / total) * 100
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <div
        style={{
          display: 'flex',
          width: 80,
          height: 5,
          borderRadius: 999,
          overflow: 'hidden',
          background: 'var(--surface-2)',
        }}
      >
        <div style={{ width: `${winsPct}%`, background: '#15803d' }} />
        <div style={{ width: `${100 - winsPct}%`, background: '#b91c1c' }} />
      </div>
      <span style={{ fontSize: 10.5, fontWeight: 600, color: '#15803d', fontVariantNumeric: 'tabular-nums' }}>
        {wins}
      </span>
      <span style={{ fontSize: 10, color: 'var(--color-text-muted, #6b7280)' }}>/</span>
      <span style={{ fontSize: 10.5, fontWeight: 600, color: '#b91c1c', fontVariantNumeric: 'tabular-nums' }}>
        {regressions}
      </span>
    </div>
  )
}

export const ActorScorecardsPanel = ({ scope, refreshNonce }: Props) => {
  const [actors, setActors] = useState<ActorScorecard[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaChangeEventsApi
      .actors({
        days: scope.days || 30,
        accountId: scope.account_id,
        limit: 8,
      })
      .then((r) => { if (!cancelled) setActors(r.actors) })
      .catch(() => {})
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [scope, refreshNonce])

  if (!loading && actors.length === 0) return null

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
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'baseline',
            gap: 10,
          }}
        >
          <h3 style={{ margin: 0, fontSize: 14, fontWeight: 700 }}>
            <UserIcon size={13} style={{ verticalAlign: 'middle', marginRight: 6, color: 'var(--mod-meta, #5b8def)' }} />
            Top operators
          </h3>
          <span style={{ fontSize: 11, color: 'var(--color-text-muted, #6b7280)' }}>
            Who's making changes · last {scope.days || 30} days
          </span>
        </div>
      </div>

      {loading && actors.length === 0 && (
        <div style={{ padding: 16, fontSize: 12, color: 'var(--color-text-muted, #6b7280)' }}>
          Loading…
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 1, background: 'var(--border, var(--surface-3))' }}>
        {actors.map((a) => (
          <div
            key={a.actor_name + (a.actor_id || '')}
            style={{
              background: 'var(--surface)',
              padding: '12px 14px',
              display: 'flex',
              gap: 10,
              alignItems: 'flex-start',
            }}
          >
            <div
              style={{
                width: 32,
                height: 32,
                borderRadius: 999,
                background: actorColor(a.actor_name),
                color: '#fff',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontWeight: 700,
                fontSize: 12,
                flexShrink: 0,
              }}
            >
              {actorInitials(a.actor_name)}
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--color-text, #111827)' }}>
                {a.actor_name}
              </div>
              <div style={{ display: 'flex', gap: 8, marginTop: 4, fontSize: 11, color: 'var(--color-text-muted, #6b7280)', flexWrap: 'wrap' }}>
                <span><strong style={{ color: 'var(--color-text, #111827)' }}>{a.total_changes}</strong> changes</span>
                {a.high_impact_changes > 0 && (
                  <span style={{ color: '#b45309' }}>
                    <strong>{a.high_impact_changes}</strong> high-impact
                  </span>
                )}
              </div>
              <div style={{ marginTop: 6 }}>
                <ScoreBar wins={a.wins} regressions={a.regressions} />
                {(a.wins > 0 || a.regressions > 0) && (
                  <div style={{ fontSize: 9.5, color: 'var(--color-text-muted, #6b7280)', marginTop: 3 }}>
                    <TrendingUp size={9} style={{ verticalAlign: 'middle' }} /> wins
                    {' '}/{' '}
                    <TrendingDown size={9} style={{ verticalAlign: 'middle' }} /> regressions
                  </div>
                )}
              </div>
              {a.top_event_type && (
                <div style={{ marginTop: 6, fontSize: 10.5, color: 'var(--color-text-muted, #6b7280)' }}>
                  Top: <span style={{ color: 'var(--color-text, #374151)' }}>{a.top_event_type.replace(/_/g, ' ')}</span>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
