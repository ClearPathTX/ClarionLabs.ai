import { useEffect, useState } from 'react'
import {
  metaDashboardV2Api,
  type FrequencyHeatmap,
} from '../../../../services/metaDashboardV2Api'
import type { MetaScope } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

interface HeatStyle {
  bg: string
  fg: string
  br: string
}

const heat = (v: number): HeatStyle => {
  if (v <= 0) return { bg: 'rgba(30,58,95,0.18)', fg: '#5a6a80', br: 'rgba(30,58,95,0.3)' }
  if (v < 2) return { bg: 'rgba(107,157,62,0.2)', fg: '#9ccc65', br: 'rgba(107,157,62,0.35)' }
  if (v < 3) return { bg: 'rgba(0,230,230,0.15)', fg: '#7fe8e8', br: 'rgba(0,230,230,0.3)' }
  if (v < 3.8) return { bg: 'rgba(245,200,93,0.18)', fg: '#f5c85d', br: 'rgba(245,200,93,0.4)' }
  return { bg: 'rgba(255,107,107,0.2)', fg: '#ff8a8a', br: 'rgba(255,107,107,0.4)' }
}

const legend: Array<{ label: string; bg: string }> = [
  { label: '<2', bg: 'rgba(107,157,62,0.4)' },
  { label: '2-3', bg: 'rgba(0,230,230,0.3)' },
  { label: '3-3.8', bg: 'rgba(245,200,93,0.35)' },
  { label: '3.8+', bg: 'rgba(255,107,107,0.4)' },
]

const fmtDay = (iso: string): string => {
  try {
    const d = new Date(iso)
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
  } catch {
    return iso.slice(5)
  }
}

export const FrequencyHeatmapPanel = ({ scope, refreshNonce }: Props) => {
  const [data, setData] = useState<FrequencyHeatmap | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaDashboardV2Api
      .getFrequencyHeatmap({
        account_id: scope.account_id,
        top_n: 7,
        days: 10,
      })
      .then(d => {
        if (!cancelled) setData(d)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Heatmap load failed', err)
        setError('Could not load frequency heatmap')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope, refreshNonce])

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Frequency by ad set × day</h3>
          <p>Proxy for audience saturation · target &lt; 3.0</p>
        </div>
        <div
          style={{
            display: 'flex',
            gap: 10,
            alignItems: 'center',
            fontSize: 10.5,
            color: 'var(--ink-mute)',
          }}
        >
          {legend.map(l => (
            <span
              key={l.label}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
            >
              <span
                style={{
                  width: 12,
                  height: 12,
                  background: l.bg,
                  borderRadius: 3,
                }}
              />
              {l.label}
            </span>
          ))}
        </div>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && data && data.audiences.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Not enough data to build the heatmap.
        </div>
      )}

      {!loading && !error && data && data.audiences.length > 0 && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: `160px repeat(${data.days.length}, 1fr)`,
            gap: 4,
          }}
        >
          <div />
          {data.days.map(day => (
            <div
              key={day}
              style={{
                textAlign: 'center',
                color: 'var(--ink-mute)',
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 10,
              }}
            >
              {fmtDay(day)}
            </div>
          ))}
          {data.audiences.flatMap((aName, ai) => [
            <div
              key={`name-${ai}`}
              style={{
                color: '#e6edf3',
                fontSize: 12,
                paddingRight: 6,
                textAlign: 'right',
                alignSelf: 'center',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
              title={aName}
            >
              {aName}
            </div>,
            ...data.matrix[ai].map((v, di) => {
              const h = heat(v)
              return (
                <div
                  key={`cell-${ai}-${di}`}
                  className="ma-heat-cell"
                  style={{
                    background: h.bg,
                    color: h.fg,
                    border: `1px solid ${h.br}`,
                  }}
                >
                  {v > 0 ? v.toFixed(1) : '—'}
                </div>
              )
            }),
          ])}
        </div>
      )}
    </div>
  )
}
