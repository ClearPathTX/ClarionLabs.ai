import { useEffect, useState } from 'react'
import { ChevronRight } from 'lucide-react'
import {
  metaDashboardV2Api,
  type AdSetSummary,
} from '../../../../services/metaDashboardV2Api'

interface Props {
  accountId?: string
  days: number
  refreshNonce?: number
}

const fmtCompact = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 10_000
      ? `${(n / 1000).toFixed(0)}K`
      : n.toLocaleString(undefined, { maximumFractionDigits: 0 })

export const AdSetsSummaryStrip = ({ accountId, days, refreshNonce }: Props) => {
  const [sum, setSum] = useState<AdSetSummary | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    metaDashboardV2Api
      .getAdSetSummary({ account_id: accountId || undefined, days })
      .then(s => {
        if (!cancelled) setSum(s)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Ad-set summary load failed', err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accountId, days, refreshNonce])

  if (loading && !sum) {
    return (
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '2fr 1fr 1fr 1fr',
          gap: 12,
          marginBottom: 22,
        }}
      >
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="ma-panel" style={{ padding: 16, height: 96 }} />
        ))}
      </div>
    )
  }

  if (!sum) return null

  const freqColor =
    sum.avg_frequency > 0 && sum.avg_frequency <= sum.freq_target
      ? 'var(--ok)'
      : sum.avg_frequency > sum.freq_target
        ? 'var(--warn)'
        : 'var(--ink-mute)'

  const stages = [
    { label: 'Active', count: sum.active_count, color: 'var(--ok)' },
    { label: 'Learning', count: sum.learning_count, color: 'var(--accent)' },
    { label: 'Limited', count: sum.limited_count, color: 'var(--warn)' },
  ]

  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: '2fr 1fr 1fr 1fr',
        gap: 12,
        marginBottom: 22,
      }}
    >
      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Learning pipeline</div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 10 }}>
          {stages.map((s, i) => (
            <div key={s.label} style={{ display: 'flex', alignItems: 'center', gap: 6, flex: Math.max(1, s.count) }}>
              <div
                style={{
                  flex: 1,
                  padding: '8px 12px',
                  background: 'var(--surface-2)',
                  border: '1px solid var(--hairline)',
                  borderLeft: `3px solid ${s.color}`,
                  borderRadius: 8,
                  display: 'flex',
                  justifyContent: 'space-between',
                }}
              >
                <span style={{ fontSize: 11, color: 'var(--ink)', fontWeight: 500 }}>
                  {s.label}
                </span>
                <span
                  className="ma-mono"
                  style={{ fontSize: 11, color: s.color, fontWeight: 600 }}
                >
                  {s.count}
                </span>
              </div>
              {i < stages.length - 1 && (
                <ChevronRight size={12} style={{ color: 'var(--ink-mute)' }} />
              )}
            </div>
          ))}
        </div>
      </div>

      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Ad sets</div>
        <div
          className="ma-mono"
          style={{ fontSize: 22, color: 'var(--ink)', fontWeight: 600, marginTop: 6 }}
        >
          {sum.total_ad_sets}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
          {sum.active_count} active · {sum.paused_count} paused
        </div>
      </div>

      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Avg frequency</div>
        <div
          className="ma-mono"
          style={{ fontSize: 22, color: freqColor, fontWeight: 600, marginTop: 6 }}
        >
          {sum.avg_frequency.toFixed(1)}
        </div>
        <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
          Target &lt; {sum.freq_target.toFixed(1)}
        </div>
      </div>

      {/* Budget allocation tile (replaces "Total reach") — surfaces ABO
          ad-set budgets as a first-class KPI. CBO-only accounts render
          a dimmed informational tile instead of a missing field. */}
      <div className="ma-panel" style={{ padding: 16 }}>
        <div className="ma-kpi-label">Budget allocation</div>
        {sum.is_cbo_only ? (
          <>
            <div
              className="ma-mono"
              style={{
                fontSize: 16,
                color: 'var(--ink-mute)',
                fontWeight: 600,
                marginTop: 10,
              }}
            >
              Campaign-level (CBO)
            </div>
            <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
              Budgets set on campaigns
            </div>
          </>
        ) : sum.total_daily_budget_cents != null && sum.total_daily_budget_cents > 0 ? (
          <>
            <div
              className="ma-mono"
              style={{ fontSize: 22, color: 'var(--accent)', fontWeight: 600, marginTop: 6 }}
            >
              {`$${fmtCompact(sum.total_daily_budget_cents / 100)}/d`}
            </div>
            <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
              {sum.abo_adset_count} ABO ad set{sum.abo_adset_count === 1 ? '' : 's'}
            </div>
          </>
        ) : (
          <>
            <div
              className="ma-mono"
              style={{ fontSize: 22, color: 'var(--ink-mute)', fontWeight: 600, marginTop: 6 }}
            >
              —
            </div>
            <div style={{ fontSize: 10.5, color: 'var(--ink-mute)', marginTop: 2 }}>
              No active ABO budgets
            </div>
          </>
        )}
      </div>
    </div>
  )
}
