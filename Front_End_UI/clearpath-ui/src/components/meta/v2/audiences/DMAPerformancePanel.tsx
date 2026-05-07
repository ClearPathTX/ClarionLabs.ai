import { useEffect, useMemo, useState } from 'react'
import { MASelect, useDrillState } from '../primitives'
import {
  metaAdsApi,
  type DMAPerformance,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

type SortMode = 'leads' | 'spend' | 'cpl'

const SORT_OPTIONS = [
  { value: 'leads', label: 'Sort by leads' },
  { value: 'spend', label: 'Sort by spend' },
  { value: 'cpl', label: 'Sort by CPL' },
] as const

const fmtCpl = (v: number) => (v > 0 ? `$${v.toFixed(0)}` : '—')
const fmtSpend = (v: number) =>
  v >= 10_000
    ? `$${(v / 1000).toFixed(1)}k`
    : `$${v.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

export const DMAPerformancePanel = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const [rows, setRows] = useState<DMAPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sort, setSort] = useState<SortMode>('leads')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    // placement / device are forwarded if backend accepts them. Type is widened
    // because Workstream B adds those fields to MetaApiOptions; harmless if absent.
    const opts = {
      account_id: accountId || undefined,
      days,
      ...(placement && placement !== 'all' ? { placement } : {}),
      ...(device && device !== 'all' ? { device } : {}),
    } as Parameters<typeof metaAdsApi.getDMAPerformance>[0]
    metaAdsApi
      .getDMAPerformance(opts)
      .then(r => {
        if (!cancelled) setRows(Array.isArray(r) ? r : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('DMA performance load failed', err)
        setError('Could not load DMA breakdown')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const sorted = useMemo(() => {
    const list = rows.slice()
    if (sort === 'leads') list.sort((a, b) => b.leads - a.leads)
    else if (sort === 'spend') list.sort((a, b) => b.spend - a.spend)
    else list.sort((a, b) => (a.cpl || Infinity) - (b.cpl || Infinity))
    return list.slice(0, 20)
  }, [rows, sort])

  const maxLeads = useMemo(
    () => sorted.reduce((acc, r) => Math.max(acc, r.leads), 0),
    [sorted],
  )

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>DMA performance</h3>
          <p>Top 20 designated market areas · {days}d</p>
        </div>
        <MASelect
          value={sort}
          onChange={v => setSort(v as SortMode)}
          options={SORT_OPTIONS}
          ariaLabel="Sort DMA list"
        />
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
      {!loading && !error && sorted.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
          No DMA-level data in this window.
        </div>
      )}

      {!loading && !error && sorted.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {sorted.map((r, idx) => {
            const pct = maxLeads > 0 ? (r.leads / maxLeads) * 100 : 0
            return (
              <div
                key={`${r.dma_code}-${r.dma_name}`}
                role="button"
                tabIndex={0}
                onClick={() => drill.openDrawer({ kind: 'dma', id: r.dma_name })}
                onKeyDown={e => {
                  if (e.key === 'Enter' || e.key === ' ')
                    drill.openDrawer({ kind: 'dma', id: r.dma_name })
                }}
                title="Click for DMA details"
                style={{
                  display: 'grid',
                  gridTemplateColumns: '20px minmax(140px, 1.4fr) 1fr 56px 56px',
                  alignItems: 'center',
                  gap: 10,
                  padding: '8px 6px',
                  borderRadius: 6,
                  borderBottom:
                    idx === sorted.length - 1
                      ? 'none'
                      : '1px solid var(--hairline)',
                  fontSize: 12,
                  cursor: 'pointer',
                  transition: 'background 120ms ease-out',
                }}
                onMouseEnter={e => {
                  e.currentTarget.style.background = 'var(--surface-2)'
                }}
                onMouseLeave={e => {
                  e.currentTarget.style.background = 'transparent'
                }}
              >
                <span
                  className="ma-mono"
                  style={{
                    color: 'var(--ink-mute)',
                    fontSize: 10.5,
                    textAlign: 'right',
                  }}
                >
                  {idx + 1}
                </span>
                <span
                  style={{
                    color: 'var(--ink)',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                  title={`${r.dma_name}${r.is_estimated ? ' (estimated)' : ''}`}
                >
                  {r.dma_name}
                  {r.is_estimated && (
                    <span
                      style={{
                        marginLeft: 6,
                        fontSize: 9.5,
                        color: 'var(--warn)',
                        letterSpacing: '0.06em',
                      }}
                    >
                      EST
                    </span>
                  )}
                </span>
                <div
                  style={{
                    height: 6,
                    background: 'var(--hairline)',
                    borderRadius: 3,
                    overflow: 'hidden',
                    position: 'relative',
                  }}
                >
                  <div
                    style={{
                      width: `${pct}%`,
                      height: '100%',
                      background:
                        'linear-gradient(90deg, var(--accent), var(--mod-meta))',
                      borderRadius: 3,
                      transition: 'width .25s',
                    }}
                  />
                </div>
                <span
                  className="ma-mono"
                  style={{
                    color: 'var(--ink)',
                    fontSize: 12,
                    textAlign: 'right',
                  }}
                >
                  {r.leads}
                </span>
                <span
                  className="ma-mono"
                  style={{
                    color: 'var(--ink-soft)',
                    fontSize: 12,
                    textAlign: 'right',
                  }}
                  title={`Spend ${fmtSpend(r.spend)}`}
                >
                  {fmtCpl(r.cpl)}
                </span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
