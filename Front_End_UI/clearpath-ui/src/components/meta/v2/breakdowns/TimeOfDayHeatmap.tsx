import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type DayOfWeekHeatmapRow,
} from '../../../../services/metaAdsApi'
import { formatCurrency, formatNumber } from '../../../../lib/utils'
import { MASelect } from '../primitives'

type Metric = 'spend' | 'leads' | 'cpl'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

const DOW_LABELS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'] as const

/**
 * Time-of-day heatmap.
 *
 * Backend: GET /meta/creative/day-of-week-heatmap returns DOW × creative_type
 * rows, NOT hour-level. We render a 7×1 strip aggregated across creative
 * types as a stand-in.
 *
 * TODO(backend): hourly granularity. Meta Insights API supports
 * `breakdowns=hourly_stats_aggregated_by_advertiser_time_zone` which would
 * unlock a true 7×24 grid. Until then this is a 7-cell strip.
 */
export const TimeOfDayHeatmap = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [rows, setRows] = useState<DayOfWeekHeatmapRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [metric, setMetric] = useState<Metric>('leads')

  useEffect(() => {
    let cancelled = false
    if (!accountId) {
      setRows([])
      setLoading(false)
      return
    }
    setLoading(true)
    setError(null)
    metaAdsApi
      .getHourlyHeatmap({
        account_id: accountId,
        days,
        placement,
        device,
      })
      .then(data => {
        if (!cancelled) setRows(Array.isArray(data) ? data : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('Hourly heatmap load failed', err)
        setError('Could not load time-of-day data')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  // Aggregate rows by day-of-week regardless of creative_type (since backend
  // gives a DOW × creative_type grid; we sum to a single value per day).
  const byDow = useMemo(() => {
    const out: Record<number, { spend: number; leads: number }> = {}
    for (let i = 0; i < 7; i++) out[i] = { spend: 0, leads: 0 }
    for (const r of rows) {
      const idx = DOW_LABELS.indexOf(r.day as typeof DOW_LABELS[number])
      if (idx === -1) continue
      out[idx].spend += r.spend || 0
      out[idx].leads += r.leads || 0
    }
    return out
  }, [rows])

  const cellValue = (i: number): number => {
    const c = byDow[i] || { spend: 0, leads: 0 }
    if (metric === 'spend') return c.spend
    if (metric === 'leads') return c.leads
    return c.leads ? c.spend / c.leads : 0
  }

  const max = useMemo(() => {
    const vals: number[] = []
    for (let i = 0; i < 7; i++) vals.push(cellValue(i))
    return Math.max(...vals, 0.0001)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [byDow, metric])

  const fmt = (v: number): string => {
    if (metric === 'leads') return formatNumber(Math.round(v))
    return formatCurrency(v)
  }

  return (
    <div className="meta-slab ma-panel" style={{ marginTop: 28 }}>
      <div className="meta-slab-head ma-panel-head">
        <div>
          <div className="meta-eyebrow ma-eyebrow">TIME-OF-DAY</div>
          <h3>Day-of-week performance</h3>
          <p>
            7-day strip · last {days} days
            {' · '}
            <span style={{ color: 'var(--warn, #f5c85d)' }}>
              hourly granularity pending backend
            </span>
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <MASelect
            value={metric}
            onChange={v => setMetric(v as Metric)}
            options={[
              { value: 'spend', label: 'Spend' },
              { value: 'leads', label: 'Leads' },
              { value: 'cpl', label: 'CPL' },
            ]}
            ariaLabel="Heatmap metric"
          />
        </div>
      </div>

      {!accountId && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute, #8b95a5)', fontSize: 13, textAlign: 'center' }}>
          Select an account to view time-of-day performance
        </div>
      )}

      {accountId && loading && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 6 }}>
          {DOW_LABELS.map(d => (
            <div
              key={d}
              style={{
                height: 64,
                borderRadius: 6,
                background:
                  'linear-gradient(90deg, rgba(30,58,95,0.18), rgba(30,58,95,0.32), rgba(30,58,95,0.18))',
                backgroundSize: '200% 100%',
                animation: 'maShim 1.4s linear infinite',
              }}
            />
          ))}
        </div>
      )}

      {accountId && !loading && error && (
        <div style={{ padding: '24px 0', color: 'var(--crit, #ff8a8a)', fontSize: 13 }}>
          {error}
        </div>
      )}

      {accountId && !loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute, #8b95a5)', fontSize: 13, textAlign: 'center' }}>
          No time-of-day data for this window.
        </div>
      )}

      {accountId && !loading && !error && rows.length > 0 && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 6 }}>
            {DOW_LABELS.map((day, i) => {
              const v = cellValue(i)
              const intensity = max > 0 ? v / max : 0
              const isHotForCpl = metric === 'cpl'
              // For CPL low is good (cool). For spend/leads high is good (hot).
              const opacity = 0.18 + 0.72 * intensity
              const bg = isHotForCpl
                ? `rgba(255, 107, 107, ${opacity})`
                : `rgba(0, 128, 255, ${opacity})`
              return (
                <div
                  key={day}
                  className="ma-heat-cell"
                  style={{
                    background: bg,
                    border:
                      '1px solid var(--hairline, rgba(30,58,95,0.35))',
                    minHeight: 64,
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    padding: '8px 10px',
                  }}
                >
                  <div
                    style={{
                      fontSize: 10,
                      letterSpacing: '0.08em',
                      textTransform: 'uppercase',
                      opacity: 0.85,
                    }}
                  >
                    {day}
                  </div>
                  <div
                    style={{
                      fontSize: 13,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontWeight: 600,
                    }}
                  >
                    {fmt(v)}
                  </div>
                </div>
              )
            })}
          </div>
          <div
            style={{
              marginTop: 10,
              fontSize: 10.5,
              color: 'var(--ink-mute, #8b95a5)',
              letterSpacing: '0.04em',
            }}
          >
            {metric === 'cpl'
              ? 'Lower CPL is better (lighter cells = cheaper leads).'
              : `Higher ${metric} is better (darker cells = stronger day).`}
          </div>
        </>
      )}
    </div>
  )
}
