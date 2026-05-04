import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type CityPerformance,
  type StatePerformance,
} from '../../../../services/metaAdsApi'
import { useDrillState } from '../primitives'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

type GeoMode = 'states' | 'cities'

export const TopGeographies = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const [mode, setMode] = useState<GeoMode>('states')
  const [states, setStates] = useState<StatePerformance[]>([])
  const [cities, setCities] = useState<CityPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const opts = {
      account_id: accountId || undefined,
      days,
      ...(placement && placement !== 'all' ? { placement } : {}),
      ...(device && device !== 'all' ? { device } : {}),
    } as Parameters<typeof metaAdsApi.getStatePerformance>[0]
    Promise.all([
      metaAdsApi.getStatePerformance(opts),
      metaAdsApi.getCityPerformance(opts),
    ])
      .then(([s, c]) => {
        if (cancelled) return
        setStates(s)
        setCities(c)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Geographies load failed', err)
        setError('Could not load geography breakdown')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const rows = useMemo(() => {
    if (mode === 'states') {
      return states.slice(0, 8).map(s => ({
        name: s.state_name,
        spend: s.spend,
        cpl: s.cpl,
        leads: s.leads,
        // Carry state_code so the row can open the AudienceDetailDrawer.
        // Cities don't drill (no per-city detail in the drawer today).
        drillId: s.state_code as string | null,
      }))
    }
    return cities.slice(0, 8).map(c => ({
      name: `${c.city_name}, ${c.state_code}`,
      spend: c.spend,
      cpl: c.cpl,
      leads: c.leads,
      drillId: null,
    }))
  }, [mode, states, cities])

  const maxSpend = rows.reduce((acc, r) => Math.max(acc, r.spend), 0)

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Top geographies</h3>
          <p>Spend share · last {days} days</p>
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          {(
            [
              ['states', 'States'],
              ['cities', 'Cities'],
            ] as Array<[GeoMode, string]>
          ).map(([v, l]) => (
            <button
              key={v}
              type="button"
              className={`ma-chipbtn ${mode === v ? 'on' : ''}`}
              onClick={() => setMode(v)}
            >
              {l}
            </button>
          ))}
        </div>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading…
        </div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: 'var(--crit)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No geographic data for this window.
        </div>
      )}

      {!loading && rows.length > 0 && rows.map(r => {
        const pct = maxSpend > 0 ? (r.spend / maxSpend) * 100 : 0
        const clickable = r.drillId !== null
        return (
          <div
            key={r.name}
            className="ma-geobar"
            role={clickable ? 'button' : undefined}
            tabIndex={clickable ? 0 : undefined}
            onClick={
              clickable
                ? () => drill.openDrawer({ kind: 'state', id: r.drillId as string })
                : undefined
            }
            onKeyDown={
              clickable
                ? e => {
                    if (e.key === 'Enter' || e.key === ' ')
                      drill.openDrawer({ kind: 'state', id: r.drillId as string })
                  }
                : undefined
            }
            title={clickable ? `Click for ${r.name} detail` : r.name}
            style={clickable ? { cursor: 'pointer', borderRadius: 4 } : undefined}
            onMouseEnter={
              clickable
                ? e => {
                    e.currentTarget.style.background = 'var(--surface-2)'
                  }
                : undefined
            }
            onMouseLeave={
              clickable
                ? e => {
                    e.currentTarget.style.background = 'transparent'
                  }
                : undefined
            }
          >
            <span
              style={{
                color: 'var(--ink)',
                fontSize: 12,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
              title={r.name}
            >
              {r.name}
            </span>
            <div className="ma-geobar-fill">
              <div style={{ width: `${pct}%` }} />
            </div>
            <span
              className="ma-mono"
              style={{ color: 'var(--ink)', fontSize: 12, textAlign: 'right' }}
            >
              {r.cpl > 0 ? `$${r.cpl.toFixed(0)}` : '—'}
            </span>
          </div>
        )
      })}
    </div>
  )
}
