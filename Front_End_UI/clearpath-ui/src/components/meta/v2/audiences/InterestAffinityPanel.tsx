import { useEffect, useMemo, useState } from 'react'
import { MASelect, useDrillState } from '../primitives'
import {
  metaAdsApi,
  type DemographicPerformance,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

type SortMode = 'cpl_asc' | 'leads_desc' | 'spend_desc'

const SORT_OPTIONS = [
  { value: 'cpl_asc', label: 'Best CPL first' },
  { value: 'leads_desc', label: 'Most leads first' },
  { value: 'spend_desc', label: 'Highest spend first' },
] as const

const fmtCpl = (v: number) => (v > 0 ? `$${v.toFixed(0)}` : '—')

// `DemographicPerformance` carries `segment` for the interest name, but the
// backend may also tack `usage_count` onto each row (used here for the "Used
// in N ad sets" sub-line). We treat it as optional.
interface InterestRow extends DemographicPerformance {
  usage_count?: number
}

export const InterestAffinityPanel = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const drill = useDrillState()
  const [rows, setRows] = useState<InterestRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sort, setSort] = useState<SortMode>('cpl_asc')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const opts = {
      account_id: accountId || undefined,
      days,
      ...(placement && placement !== 'all' ? { placement } : {}),
      ...(device && device !== 'all' ? { device } : {}),
    } as Parameters<typeof metaAdsApi.getPerformanceByInterest>[0]
    metaAdsApi
      .getPerformanceByInterest(opts)
      .then(r => {
        if (!cancelled) setRows(Array.isArray(r) ? (r as InterestRow[]) : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('Interest affinity load failed', err)
        setError('Could not load interest breakdown')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, refreshNonce])

  const sorted = useMemo(() => {
    const list = rows.filter(r => r.leads > 0 || r.spend > 0)
    if (sort === 'cpl_asc') {
      // Best CPL first — exclude zero-CPL rows that could pollute the head
      list.sort((a, b) => (a.cpl > 0 ? a.cpl : Infinity) - (b.cpl > 0 ? b.cpl : Infinity))
    } else if (sort === 'leads_desc') {
      list.sort((a, b) => b.leads - a.leads)
    } else {
      list.sort((a, b) => b.spend - a.spend)
    }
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
          <h3>Interest affinity</h3>
          <p>Top 20 audience interests · {days}d</p>
        </div>
        <MASelect
          value={sort}
          onChange={v => setSort(v as SortMode)}
          options={SORT_OPTIONS}
          ariaLabel="Sort interests"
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
          No interest-level data in this window.
        </div>
      )}

      {!loading && !error && sorted.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {sorted.map((r, idx) => {
            const pct = maxLeads > 0 ? (r.leads / maxLeads) * 100 : 0
            return (
              <div
                key={`${r.segment}-${idx}`}
                role="button"
                tabIndex={0}
                onClick={() => drill.openDrawer({ kind: 'interest', id: r.segment })}
                onKeyDown={e => {
                  if (e.key === 'Enter' || e.key === ' ')
                    drill.openDrawer({ kind: 'interest', id: r.segment })
                }}
                title="Click for interest details"
                style={{
                  display: 'grid',
                  gridTemplateColumns: '20px minmax(120px, 1.6fr) 1fr 56px 56px',
                  alignItems: 'center',
                  gap: 10,
                  padding: '10px 6px',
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
                <div
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 2,
                    minWidth: 0,
                  }}
                >
                  <span
                    style={{
                      color: 'var(--ink)',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                    title={r.segment}
                  >
                    {r.segment}
                  </span>
                  {typeof r.usage_count === 'number' && r.usage_count > 0 && (
                    <span
                      style={{
                        fontSize: 10.5,
                        color: 'var(--ink-mute)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      Used in {r.usage_count} ad set
                      {r.usage_count === 1 ? '' : 's'}
                    </span>
                  )}
                </div>
                <div
                  style={{
                    height: 6,
                    background: 'var(--hairline)',
                    borderRadius: 3,
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      width: `${pct}%`,
                      height: '100%',
                      background: 'var(--accent)',
                      borderRadius: 3,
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
                    color: r.cpl > 0 && r.cpl < 50 ? 'var(--ok)' : 'var(--ink-soft)',
                    fontSize: 12,
                    textAlign: 'right',
                  }}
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
