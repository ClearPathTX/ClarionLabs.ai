import { useEffect, useState } from 'react'
import {
  metaDashboardV2Api,
  type AdSetRow,
  type LearningLabel,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  /** Placement filter — passed through to API calls when present. */
  placement?: string
  /** Device filter — passed through to API calls when present. */
  device?: string
  refreshNonce?: number
}

const LEARNING_PILL: Record<LearningLabel, { label: string; cls: string }> = {
  done: { label: 'Active', cls: 'ma-pill-ok' },
  active: { label: 'Learning', cls: 'ma-pill-info' },
  limited: { label: 'Limited', cls: 'ma-pill-warn' },
  paused: { label: 'Paused', cls: 'ma-pill-mute' },
}

const fmtCurrency = (n: number): string =>
  n >= 10_000
    ? `$${(n / 1000).toFixed(1)}K`
    : `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`

const fmtCompact = (n: number | null): string => {
  if (n === null || n === undefined) return '—'
  return n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })
}

export const AdSetsManagerTable = ({ accountId, days, refreshNonce }: Props) => {
  const [rows, setRows] = useState<AdSetRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaDashboardV2Api
      .getAdSets({ account_id: accountId || undefined, days, limit: 100 })
      .then(r => {
        if (!cancelled) setRows(r)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Ad sets load failed', err)
        setError('Could not load ad sets')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  return (
    <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
      {loading && (
        <div style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: 24, color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
          No ad sets for this window.
        </div>
      )}

      {!loading && !error && rows.length > 0 && (
        <table className="ma-table">
          <thead>
            <tr>
              <th>Ad set</th>
              <th>Campaign</th>
              <th>Learning</th>
              <th className="r">Audience</th>
              <th className="r">Freq</th>
              <th className="r">Reach</th>
              <th className="r">Spend</th>
              <th className="r">CTR</th>
              <th className="r">Leads</th>
              <th className="r">CPL</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(a => {
              const pill = LEARNING_PILL[a.learning_label]
              const freqColor =
                a.frequency > 4 ? '#ff8a8a' : a.frequency > 3 ? '#f5c85d' : '#9ccc65'
              return (
                <tr key={a.adset_id}>
                  <td style={{ color: '#fff', fontWeight: 500 }}>{a.adset_name}</td>
                  <td style={{ color: '#b8c1cc', fontSize: 12 }}>
                    {a.campaign_name ?? '—'}
                  </td>
                  <td>
                    <span className={`ma-pill ${pill.cls}`}>
                      <span className="ma-chip-dot" />
                      {pill.label}
                    </span>
                  </td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                    {fmtCompact(a.audience_size)}
                  </td>
                  <td
                    className="r ma-mono"
                    style={{ color: freqColor, fontWeight: 600 }}
                  >
                    {a.frequency > 0 ? a.frequency.toFixed(1) : '—'}
                  </td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                    {fmtCompact(a.reach)}
                  </td>
                  <td className="r ma-mono" style={{ color: '#fff' }}>
                    {fmtCurrency(a.spend)}
                  </td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>
                    {a.ctr.toFixed(2)}%
                  </td>
                  <td
                    className="r ma-mono"
                    style={{ color: '#fff', fontWeight: 600 }}
                  >
                    {a.leads || '—'}
                  </td>
                  <td className="r ma-mono" style={{ color: '#00e6e6' }}>
                    {a.cpl > 0 ? fmtCurrency(a.cpl) : '—'}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
