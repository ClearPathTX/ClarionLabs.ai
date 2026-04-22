import { useEffect, useMemo, useState } from 'react'
import { Check, Sparkles } from 'lucide-react'
import {
  metaAdsApi,
  type DemographicPerformance,
} from '../../../../services/metaAdsApi'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

type PerfTier = 'good' | 'ok' | 'low'

const tierColor = (tier: PerfTier): string =>
  tier === 'good' ? '#6B9D3E' : tier === 'ok' ? '#f5c85d' : '#ff6b6b'

export const AudienceBreakdownPanel = ({ accountId, days, refreshNonce }: Props) => {
  const [ageRows, setAgeRows] = useState<DemographicPerformance[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getPerformanceByAge({ account_id: accountId || undefined, days })
      .then(rows => {
        if (!cancelled) setAgeRows(rows)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta age-perf load failed', err)
        setError('Could not load audience performance')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  const { rows, median, winner } = useMemo(() => {
    if (ageRows.length === 0) {
      return { rows: [], median: 0, winner: null as DemographicPerformance | null }
    }
    const cpls = ageRows.filter(r => r.cpl > 0).map(r => r.cpl).sort((a, b) => a - b)
    const medianIdx = Math.floor(cpls.length / 2)
    const median = cpls.length ? cpls[medianIdx] : 0
    const total = ageRows.reduce((acc, r) => acc + r.leads, 0)
    const rows = ageRows.map(r => {
      let tier: PerfTier = 'ok'
      if (r.cpl > 0 && median > 0) {
        if (r.cpl < median * 0.9) tier = 'good'
        else if (r.cpl > median * 1.3) tier = 'low'
      }
      const share = total > 0 ? (r.leads / total) * 100 : 0
      return { ...r, tier, share }
    })
    // Winner = lowest CPL with at least 5 leads
    const winnerCandidate =
      rows
        .filter(r => r.leads >= 5 && r.cpl > 0)
        .slice()
        .sort((a, b) => a.cpl - b.cpl)[0] ?? null
    return { rows, median, winner: winnerCandidate }
  }, [ageRows])

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Audience performance</h3>
          <p>By age · Leads delivered</p>
        </div>
        <span className="ma-pill ma-pill-ok">
          <Check size={10} />
          Healthy
        </span>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: '#ff8a8a', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: '#8b95a5', fontSize: 13 }}>
          No demographic data for this window.
        </div>
      )}

      {!loading && rows.length > 0 && (
        <>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {rows.map(r => (
              <div
                key={r.segment}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '110px 1fr auto',
                  alignItems: 'center',
                  gap: 12,
                }}
              >
                <span style={{ fontSize: 12, color: '#e6edf3' }}>Age {r.segment}</span>
                <div
                  style={{
                    height: 18,
                    background: 'rgba(30,58,95,0.3)',
                    borderRadius: 4,
                    position: 'relative',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      width: `${Math.min(100, r.share)}%`,
                      height: '100%',
                      background: `linear-gradient(90deg, ${tierColor(r.tier)}66, ${tierColor(r.tier)})`,
                      borderRadius: 4,
                    }}
                  />
                  <span
                    className="ma-mono"
                    style={{
                      position: 'absolute',
                      right: 8,
                      top: 1,
                      fontSize: 10.5,
                      color: '#fff',
                    }}
                  >
                    {r.share.toFixed(0)}%
                  </span>
                </div>
                <span
                  className="ma-mono"
                  style={{
                    fontSize: 12,
                    color: '#fff',
                    minWidth: 68,
                    textAlign: 'right',
                  }}
                >
                  {r.leads}{' '}
                  <span style={{ color: '#8b95a5', fontSize: 10 }}>leads</span>
                </span>
              </div>
            ))}
          </div>

          {winner && median > 0 && (
            <div className="ma-ai-note">
              <Sparkles size={13} color="#00e6e6" />
              <div>
                <b style={{ color: '#fff' }}>Age {winner.segment}</b> drives{' '}
                {((winner.leads / rows.reduce((a, r) => a + r.leads, 0)) * 100).toFixed(0)}%
                of leads at{' '}
                <b style={{ color: '#9ccc65' }}>${winner.cpl.toFixed(0)} CPL</b>
                {median > 0 && winner.cpl < median
                  ? ` — ${(((median - winner.cpl) / median) * 100).toFixed(0)}% below median.`
                  : '.'}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
