import { useEffect, useMemo, useState } from 'react'
import {
  metaAdsApi,
  type CopyPerformanceRow,
} from '../../../../services/metaAdsApi'
import { formatCurrency, formatNumber } from '../../../../lib/utils'
import { MASelect } from '../primitives'

interface Props {
  accountId?: string
  days: number
  placement?: string
  device?: string
  refreshNonce?: number
}

type Significance = 'winner' | 'loser' | 'inconclusive'

/**
 * Copy / headline A/B table.
 *
 * Backend: GET /meta/creative/copy-performance?group_by=combined returns
 * unique (headline, body) bucket performance. We pick group_by=combined
 * to get both fields, sort by leads desc, and apply a lightweight
 * significance heuristic vs the median CPL.
 */
export const CopyHeadlinePerformance = ({
  accountId,
  days,
  placement,
  device,
  refreshNonce,
}: Props) => {
  const [rows, setRows] = useState<CopyPerformanceRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [groupBy, setGroupBy] = useState<'combined' | 'headline' | 'body'>(
    'combined',
  )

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
      .getCopyPerformance({
        account_id: accountId,
        days,
        placement,
        device,
        group_by: groupBy,
        limit: 50,
      })
      .then(data => {
        if (!cancelled) setRows(Array.isArray(data) ? data : [])
      })
      .catch(err => {
        if (cancelled) return
        console.error('Copy performance load failed', err)
        setError('Could not load copy performance')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, placement, device, groupBy, refreshNonce])

  const sorted = useMemo(
    () => [...rows].sort((a, b) => (b.leads || 0) - (a.leads || 0)),
    [rows],
  )

  // Median CPL among rows with meaningful lead volume — used for the
  // significance heuristic.
  const medianCpl = useMemo(() => {
    const cpls = sorted
      .filter(r => (r.leads || 0) >= 3 && r.cpl > 0)
      .map(r => r.cpl)
      .sort((a, b) => a - b)
    if (cpls.length === 0) return 0
    const mid = Math.floor(cpls.length / 2)
    return cpls.length % 2 === 0 ? (cpls[mid - 1] + cpls[mid]) / 2 : cpls[mid]
  }, [sorted])

  const significanceFor = (r: CopyPerformanceRow): Significance => {
    if ((r.leads || 0) < 5 || medianCpl === 0) return 'inconclusive'
    if (r.cpl > 0 && r.cpl <= medianCpl * 0.75) return 'winner'
    if (r.cpl >= medianCpl * 1.5) return 'loser'
    return 'inconclusive'
  }

  const renderEmpty = (msg: string) => (
    <div style={{ padding: '24px 0', color: 'var(--ink-mute, #8b95a5)', fontSize: 13, textAlign: 'center' }}>
      {msg}
    </div>
  )

  return (
    <div className="meta-slab ma-panel" style={{ marginTop: 28 }}>
      <div className="meta-slab-head ma-panel-head">
        <div>
          <div className="meta-eyebrow ma-eyebrow">COPY A/B</div>
          <h3>Headline &amp; body performance</h3>
          <p>Sorted by leads · last {days} days</p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <MASelect
            value={groupBy}
            onChange={v => setGroupBy(v as typeof groupBy)}
            options={[
              { value: 'combined', label: 'Headline + Body' },
              { value: 'headline', label: 'Headline only' },
              { value: 'body', label: 'Body only' },
            ]}
            ariaLabel="Group copy performance by"
          />
        </div>
      </div>

      {!accountId && renderEmpty('Select an account to view copy performance')}
      {accountId && loading && renderEmpty('Loading copy variants…')}
      {accountId && !loading && error && (
        <div style={{ padding: '24px 0', color: 'var(--crit, #ff8a8a)', fontSize: 13 }}>{error}</div>
      )}
      {accountId && !loading && !error && sorted.length === 0 &&
        renderEmpty('No copy variants matched this window.')}

      {accountId && !loading && !error && sorted.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="meta-table ma-table" style={{ width: '100%' }}>
            <thead>
              <tr>
                <th style={{ minWidth: 240 }}>Primary text</th>
                <th style={{ minWidth: 180 }}>Headline</th>
                <th className="r">Ads</th>
                <th className="r">Leads</th>
                <th className="r">CPL</th>
                <th className="r">CTR</th>
                <th>Significance</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((r, i) => {
                const sig = significanceFor(r)
                return (
                  <tr key={`${r.headline ?? '∅'}::${r.body ?? '∅'}::${i}`}>
                    <td>
                      <div className="ma-table-row-primary" style={{ maxWidth: 360 }}>
                        <span
                          style={{
                            display: '-webkit-box',
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                            color: 'var(--ink, #fff)',
                          }}
                          title={r.body ?? ''}
                        >
                          {r.body || <em style={{ color: 'var(--ink-mute, #8b95a5)' }}>— no body —</em>}
                        </span>
                      </div>
                    </td>
                    <td style={{ maxWidth: 240 }}>
                      <span
                        style={{
                          display: 'block',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                        title={r.headline ?? ''}
                      >
                        {r.headline || <em style={{ color: 'var(--ink-mute, #8b95a5)' }}>— no headline —</em>}
                      </span>
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {r.ad_count}
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {formatNumber(Math.round(r.leads))}
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {r.cpl > 0 ? formatCurrency(r.cpl) : '—'}
                    </td>
                    <td className="r" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
                      {r.ctr ? `${r.ctr.toFixed(2)}%` : '—'}
                    </td>
                    <td>
                      <SignificancePill kind={sig} />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

const SignificancePill = ({ kind }: { kind: Significance }) => {
  const palette: Record<Significance, { cls: string; label: string; color: string; bg: string; border: string }> = {
    winner: {
      cls: 'meta-pill ma-pill ma-pill-ok',
      label: 'Significant winner',
      color: '#9ccc65',
      bg: 'rgba(107,157,62,0.18)',
      border: 'rgba(107,157,62,0.45)',
    },
    loser: {
      cls: 'meta-pill ma-pill ma-pill-err',
      label: 'Significant loser',
      color: '#ff8a8a',
      bg: 'rgba(255,107,107,0.15)',
      border: 'rgba(255,107,107,0.45)',
    },
    inconclusive: {
      cls: 'meta-pill ma-pill ma-pill-mute',
      label: 'Inconclusive',
      color: 'var(--ink-soft, #b8c1cc)',
      bg: 'rgba(30,58,95,0.4)',
      border: 'rgba(30,58,95,0.55)',
    },
  }
  const p = palette[kind]
  return (
    <span
      className={p.cls}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        padding: '3px 9px',
        borderRadius: 999,
        fontSize: 10.5,
        fontWeight: 500,
        letterSpacing: '0.02em',
        color: p.color,
        background: p.bg,
        border: `1px solid ${p.border}`,
      }}
    >
      {p.label}
    </span>
  )
}
