import { useEffect, useMemo, useState } from 'react'
import { Check, AlertTriangle, Sparkles } from 'lucide-react'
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

// Token-driven so the bars flip with the theme. Previously hardcoded hex
// values that read fine on the old dark surface but were near-invisible on
// the new light surface.
const tierColor = (tier: PerfTier): string =>
  tier === 'good' ? 'var(--ok)' : tier === 'ok' ? 'var(--warn)' : 'var(--crit)'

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

  const { rows, median, winner, healthLabel } = useMemo(() => {
    if (ageRows.length === 0) {
      return {
        rows: [],
        median: 0,
        winner: null as DemographicPerformance | null,
        healthLabel: 'No data' as const,
      }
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
    // Health badge — count high-CPL outlier segments.
    const lowCount = rows.filter(r => r.tier === 'low').length
    const healthLabel: 'Healthy' | 'Mixed' | 'At risk' =
      lowCount === 0 ? 'Healthy' : lowCount <= 1 ? 'Mixed' : 'At risk'
    return { rows, median, winner: winnerCandidate, healthLabel }
  }, [ageRows])

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Audience performance</h3>
          <p>By age · Leads delivered</p>
        </div>
        <span
          className={`ma-pill ${
            healthLabel === 'Healthy'
              ? 'ma-pill-ok'
              : healthLabel === 'Mixed'
                ? 'ma-pill-warn'
                : 'ma-pill-err'
          }`}
        >
          {healthLabel === 'Healthy' ? <Check size={10} /> : <AlertTriangle size={10} />}
          {healthLabel}
        </span>
      </div>

      {loading && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>Loading…</div>
      )}
      {error && !loading && (
        <div style={{ padding: '24px 0', color: 'var(--crit)', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && rows.length === 0 && (
        <div style={{ padding: '24px 0', color: 'var(--ink-mute)', fontSize: 13 }}>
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
                <span style={{ fontSize: 12, color: 'var(--ink)', fontWeight: 500 }}>
                  Age {r.segment}
                </span>
                <div
                  style={{
                    height: 18,
                    background: 'var(--surface-2)',
                    border: '1px solid var(--hairline)',
                    borderRadius: 4,
                    position: 'relative',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      width: `${Math.min(100, r.share)}%`,
                      height: '100%',
                      background: tierColor(r.tier),
                      borderRadius: 4,
                      opacity: 0.85,
                    }}
                  />
                  <span
                    className="ma-mono"
                    style={{
                      position: 'absolute',
                      right: 8,
                      top: '50%',
                      transform: 'translateY(-50%)',
                      fontSize: 10.5,
                      color: 'var(--ink)',
                      fontWeight: 600,
                    }}
                  >
                    {r.share.toFixed(0)}%
                  </span>
                </div>
                <span
                  className="ma-mono"
                  style={{
                    fontSize: 12,
                    color: 'var(--ink)',
                    minWidth: 68,
                    textAlign: 'right',
                    fontWeight: 600,
                  }}
                >
                  {r.leads}{' '}
                  <span style={{ color: 'var(--ink-mute)', fontSize: 10, fontWeight: 400 }}>
                    leads
                  </span>
                </span>
              </div>
            ))}
          </div>

          {winner && median > 0 && (
            <div className="ma-ai-note">
              <Sparkles size={13} style={{ color: 'var(--accent)' }} />
              <div style={{ color: 'var(--ink)' }}>
                <b>Age {winner.segment}</b> drives{' '}
                {((winner.leads / rows.reduce((a, r) => a + r.leads, 0)) * 100).toFixed(0)}%
                of leads at{' '}
                <b style={{ color: 'var(--ok)' }}>${winner.cpl.toFixed(0)} CPL</b>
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
