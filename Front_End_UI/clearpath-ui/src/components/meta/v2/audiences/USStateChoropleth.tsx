import { useEffect, useMemo, useState } from 'react'
import { USMapChart } from '../../../../components/USMapChart'
import { MASelect, useDrillState } from '../primitives'
import {
  metaAdsApi,
  type StatePerformance,
  type CityPerformance,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

type MetricMode = 'leads' | 'cpl' | 'spend'

const METRIC_OPTIONS = [
  { value: 'leads', label: 'Color by leads' },
  { value: 'cpl', label: 'Color by CPL' },
  { value: 'spend', label: 'Color by spend' },
] as const

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

const fmtCurrency = (n: number) => `$${fmtCompact(n)}`

export const USStateChoropleth = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const [states, setStates] = useState<StatePerformance[]>([])
  const [cities, setCities] = useState<CityPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [metric, setMetric] = useState<MetricMode>('leads')
  // Selected state for the choropleth highlight; the detail drawer itself
  // is owned by AudienceDetailDrawer reading drill.drawer.
  const selectedState =
    drill.drawer?.kind === 'state' ? drill.drawer.id : null
  const setSelectedState = (s: string | null): void => {
    if (s) drill.openDrawer({ kind: 'state', id: s })
    else drill.closeDrawer()
  }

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
        setStates(Array.isArray(s) ? s : [])
        setCities(Array.isArray(c) ? c : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('State choropleth load failed', err)
        setError('Could not load state breakdown')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const summary = useMemo(() => {
    const totalLeads = states.reduce((acc, s) => acc + s.leads, 0)
    const totalSpend = states.reduce((acc, s) => acc + s.spend, 0)
    const activeStates = states.filter(s => s.leads > 0).length
    const blendedCpl = totalLeads > 0 ? totalSpend / totalLeads : 0
    const sortedByLeads = states.slice().sort((a, b) => b.leads - a.leads)
    const topState = sortedByLeads[0]
    return { totalLeads, totalSpend, activeStates, blendedCpl, topState }
  }, [states])

  const selectedStateRow = useMemo(
    () =>
      selectedState
        ? states.find(s => s.state_code === selectedState) || null
        : null,
    [selectedState, states],
  )

  return (
    <div className="ma-panel" style={{ marginBottom: 20 }}>
      <div className="ma-panel-head">
        <div>
          <p
            style={{
              margin: 0,
              fontSize: 10.5,
              color: 'var(--ink-mute)',
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              fontWeight: 500,
            }}
          >
            Geographic performance
          </p>
          <h3 style={{ marginTop: 4 }}>Performance by state</h3>
          <p>
            {summary.activeStates} active state
            {summary.activeStates === 1 ? '' : 's'} ·{' '}
            {fmtCompact(summary.totalLeads)} leads · {fmtCurrency(summary.totalSpend)}{' '}
            spend · {days}d
          </p>
        </div>
        <MASelect
          value={metric}
          onChange={v => setMetric(v as MetricMode)}
          options={METRIC_OPTIONS}
          ariaLabel="Choropleth metric"
        />
      </div>

      {loading && (
        <div style={{ padding: '40px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading map…
        </div>
      )}
      {error && !loading && (
        <div style={{ padding: '40px 0', color: 'var(--crit)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && states.length === 0 && (
        <div style={{ padding: '40px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No state-level data in this window.
        </div>
      )}

      {!loading && !error && states.length > 0 && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr) 240px',
            gap: 18,
            alignItems: 'flex-start',
          }}
        >
          <div style={{ minWidth: 0 }}>
            <USMapChart
              data={states}
              cityData={cities}
              metric={metric}
              selectedState={selectedState}
              onStateClick={setSelectedState}
            />
          </div>

          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
              padding: '4px 0',
            }}
          >
            {/* Drawer-fallback: when a state is clicked, show a vertical
                summary panel inline. (B's MADrawer would replace this once
                merged; for now this keeps the click affordance functional.) */}
            {selectedStateRow ? (
              <>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                  }}
                >
                  <div>
                    <p
                      style={{
                        margin: 0,
                        fontSize: 10.5,
                        color: 'var(--ink-mute)',
                        letterSpacing: '0.14em',
                        textTransform: 'uppercase',
                      }}
                    >
                      Selected state
                    </p>
                    <h4
                      style={{
                        margin: '4px 0 0',
                        fontSize: 16,
                        color: 'var(--ink)',
                        fontWeight: 600,
                      }}
                    >
                      {selectedStateRow.state_name}
                    </h4>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedState(null)}
                    style={{
                      background: 'transparent',
                      border: '1px solid var(--hairline-2)',
                      color: 'var(--ink-soft)',
                      borderRadius: 999,
                      padding: '2px 10px',
                      fontSize: 11,
                      cursor: 'pointer',
                    }}
                  >
                    Clear
                  </button>
                </div>
                <StatStack
                  rows={[
                    { label: 'Leads', value: fmtCompact(selectedStateRow.leads) },
                    { label: 'Spend', value: fmtCurrency(selectedStateRow.spend) },
                    {
                      label: 'CPL',
                      value:
                        selectedStateRow.cpl > 0
                          ? `$${selectedStateRow.cpl.toFixed(0)}`
                          : '—',
                    },
                    {
                      label: 'Impressions',
                      value: fmtCompact(selectedStateRow.impressions),
                    },
                    {
                      label: 'Share of leads',
                      value: `${selectedStateRow.percentage.toFixed(1)}%`,
                    },
                  ]}
                />
              </>
            ) : (
              <>
                <div>
                  <p
                    style={{
                      margin: 0,
                      fontSize: 10.5,
                      color: 'var(--ink-mute)',
                      letterSpacing: '0.14em',
                      textTransform: 'uppercase',
                    }}
                  >
                    Top state
                  </p>
                  <h4
                    style={{
                      margin: '4px 0 0',
                      fontSize: 16,
                      color: 'var(--ink)',
                      fontWeight: 600,
                    }}
                  >
                    {summary.topState?.state_name ?? '—'}
                  </h4>
                </div>
                <StatStack
                  rows={[
                    {
                      label: 'Leads',
                      value: fmtCompact(summary.topState?.leads ?? 0),
                    },
                    {
                      label: 'CPL',
                      value:
                        summary.topState && summary.topState.cpl > 0
                          ? `$${summary.topState.cpl.toFixed(0)}`
                          : '—',
                    },
                    {
                      label: 'Blended CPL',
                      value:
                        summary.blendedCpl > 0
                          ? `$${summary.blendedCpl.toFixed(0)}`
                          : '—',
                    },
                  ]}
                />
                <p
                  style={{
                    fontSize: 11,
                    color: 'var(--ink-mute)',
                    lineHeight: 1.45,
                    margin: 0,
                  }}
                >
                  Click any state to drill into its performance.
                </p>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

interface StatStackProps {
  rows: Array<{ label: string; value: string }>
}

const StatStack = ({ rows }: StatStackProps) => (
  <div
    style={{
      display: 'flex',
      flexDirection: 'column',
      gap: 8,
      padding: 12,
      background: 'var(--surface-2, var(--surface))',
      border: '1px solid var(--hairline)',
      borderRadius: 10,
    }}
  >
    {rows.map(r => (
      <div
        key={r.label}
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'baseline',
          fontSize: 12,
        }}
      >
        <span style={{ color: 'var(--ink-mute)' }}>{r.label}</span>
        <span
          className="ma-mono"
          style={{ color: 'var(--ink)', fontWeight: 500 }}
        >
          {r.value}
        </span>
      </div>
    ))}
  </div>
)
