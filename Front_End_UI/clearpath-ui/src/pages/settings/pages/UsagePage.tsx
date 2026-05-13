import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import {
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Area,
  AreaChart,
} from 'recharts'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import * as tokenUsageApi from '../../../services/tokenUsageApi'
import type { TokenUsageSummary, EndpointUsage, DailyUsage } from '../../../services/tokenUsageApi'

const PERIODS = [7, 14, 30, 90] as const
type Period = (typeof PERIODS)[number]

export function UsagePage() {
  const [days, setDays] = useState<Period>(30)
  const [loading, setLoading] = useState(false)
  const [summary, setSummary] = useState<TokenUsageSummary | null>(null)
  const [byEndpoint, setByEndpoint] = useState<EndpointUsage[]>([])
  const [trend, setTrend] = useState<DailyUsage[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    Promise.all([
      tokenUsageApi.getUsageSummary(days),
      tokenUsageApi.getUsageByEndpoint(days),
      tokenUsageApi.getDailyTrend(days),
    ])
      .then(([s, e, t]) => {
        if (cancelled) return
        setSummary(s)
        setByEndpoint(e)
        setTrend(t)
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Failed to load token usage')
      })
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [days])

  const totalCostUsd = summary?.total_cost_usd || '$0.00'
  const totalTokensStr = summary ? tokenUsageApi.formatTokens(summary.total_tokens) : '—'

  // Top endpoint share for the per-feature breakdown bars
  const topCost = byEndpoint.reduce((m, e) => Math.max(m, e.total_cost_cents), 0)

  return (
    <>
      <PageBar
        eyebrow="04 · Telemetry"
        title="Usage"
        tag="Token consumption, API throughput, and per-feature cost. The numbers behind Clarion's signals."
        right={
          <div style={{ display: 'flex', gap: 4 }}>
            {PERIODS.map((p) => (
              <button
                key={p}
                className={`btn btn-sm ${p === days ? 'btn-primary' : 'btn-ghost'}`}
                onClick={() => setDays(p)}
              >
                {p}d
              </button>
            ))}
          </div>
        }
      />

      {error && (
        <div className="msg error">
          <Icon name="alert" size={14} /> {error}
        </div>
      )}

      {/* KPI grid */}
      <div className="usage-grid">
        <UsageCell
          eyebrow={<><Icon name="bolt" size={12} />Total tokens · {days}d</>}
          value={totalTokensStr}
          loading={loading}
          accent="accent"
        />
        <UsageCell
          eyebrow={<><Icon name="card" size={12} />Total cost · {days}d</>}
          value={totalCostUsd}
          loading={loading}
          accent="rose"
        />
        <UsageCell
          eyebrow={<><Icon name="activity" size={12} />API calls</>}
          value={summary ? summary.total_api_calls.toLocaleString() : '—'}
          loading={loading}
          accent="accent"
        />
        <UsageCell
          eyebrow={<><Icon name="alert" size={12} />Avg cost / call</>}
          value={
            summary ? tokenUsageApi.formatCost(summary.avg_cost_per_call_cents) : '—'
          }
          loading={loading}
          accent="mute"
        />
      </div>

      {/* Daily series chart */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="activity" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">Daily series</div>
            <h3 className="card-title">Token usage · last {days} days</h3>
            <p className="card-sub">Tokens consumed per day. Hover for the daily breakdown.</p>
          </div>
        </div>
        <div className="usage-chart-wrap" style={{ height: 240 }}>
          {loading ? (
            <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', color: 'var(--ink-mute)' }}>
              <Loader2 className="animate-spin" />
            </div>
          ) : trend.length === 0 ? (
            <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', color: 'var(--ink-mute)', fontSize: 13 }}>
              No usage data in this window yet.
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trend} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="usageFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.30} />
                    <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis
                  dataKey="date"
                  stroke="var(--ink-mute)"
                  tick={{ fill: 'var(--ink-mute)', fontSize: 11 }}
                  tickFormatter={(v: string) =>
                    new Date(v).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
                  }
                />
                <YAxis
                  stroke="var(--ink-mute)"
                  tick={{ fill: 'var(--ink-mute)', fontSize: 11 }}
                  tickFormatter={(v: number) => tokenUsageApi.formatTokens(v)}
                />
                <Tooltip
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--hairline)',
                    borderRadius: 8,
                  }}
                  labelStyle={{ color: 'var(--ink-mute)' }}
                  formatter={(v: number) => [tokenUsageApi.formatTokens(v), 'Tokens']}
                />
                <Area
                  type="monotone"
                  dataKey="total_tokens"
                  stroke="var(--accent)"
                  strokeWidth={2}
                  fill="url(#usageFill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>

      {/* Per-endpoint breakdown */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon rose"><Icon name="sparkle" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">Cost attribution</div>
            <h3 className="card-title">Usage by feature</h3>
            <p className="card-sub">Where your tokens go. Sorted by spend.</p>
          </div>
        </div>
        {loading ? (
          <div style={{ padding: 24, color: 'var(--ink-mute)' }}>
            <Loader2 className="animate-spin" />
          </div>
        ) : byEndpoint.length === 0 ? (
          <div style={{ padding: 24, textAlign: 'center', color: 'var(--ink-mute)' }}>
            No endpoint activity in this window.
          </div>
        ) : (
          <>
            <div className="usage-feat-head">
              <span>Endpoint</span>
              <span>Calls</span>
              <span>Tokens</span>
              <span>Avg / call</span>
              <span>Spend</span>
              <span>Share</span>
            </div>
            {byEndpoint.map((f, i) => {
              const tone: 'accent' | 'rose' | 'warm' = i === 0 ? 'accent' : i === 1 ? 'rose' : 'warm'
              const pct = topCost > 0 ? Math.round((f.total_cost_cents / topCost) * 100) : 0
              return (
                <div key={f.endpoint} className="usage-feat-row">
                  <div className="usage-feat-name">
                    <span className={`usage-feat-dot ${tone}`} />
                    <span style={{ fontFamily: 'var(--f-mono)', fontSize: 12.5 }}>
                      {tokenUsageApi.getEndpointName(f.endpoint)}
                    </span>
                  </div>
                  <div className="usage-feat-num">{f.total_calls.toLocaleString()}</div>
                  <div className="usage-feat-num">{tokenUsageApi.formatTokens(f.total_tokens)}</div>
                  <div className="usage-feat-num">{Math.round(f.avg_tokens_per_call).toLocaleString()}</div>
                  <div className="usage-feat-num" style={{ fontWeight: 700, color: 'var(--ink)' }}>
                    {f.total_cost_usd}
                  </div>
                  <div className="usage-feat-bar">
                    <div className={`usage-feat-bar-fill ${tone}`} style={{ width: pct + '%' }} />
                  </div>
                </div>
              )
            })}
          </>
        )}
      </div>
    </>
  )
}

interface UsageCellProps {
  eyebrow: React.ReactNode
  value: string
  loading: boolean
  accent: 'accent' | 'rose' | 'mute'
}

function UsageCell({ eyebrow, value, loading }: UsageCellProps) {
  return (
    <div className="usage-cell">
      <div className="usage-cell-eye">{eyebrow}</div>
      <div className="usage-cell-val">{loading ? '…' : value}</div>
    </div>
  )
}
