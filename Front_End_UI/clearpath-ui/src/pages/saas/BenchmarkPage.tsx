/**
 * Cross-facility benchmark dashboard (Epic 12 Phase 5.2).
 *
 * Backend: GET /benchmark/facilities (app/routes/benchmark_api.py).
 * Org-admin-only — the route gates via require_admin_role on the server,
 * and this page also redirects single-facility users to /saas/dashboard
 * so they don't see an empty page.
 *
 * Layout: table view of facilities × metrics with rank badges, delta vs.
 * org total, and an alerts panel for outliers (|z| > 2 vs peer facilities).
 * Row click switches facility context and navigates to /saas/dashboard.
 * "Ask Clarion" CTA seeds the analyst with a comparison prompt.
 */
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Loader2, AlertTriangle, Info, ExternalLink } from 'lucide-react'

import { useCurrentFacility } from '../../context/FacilityContext'
import {
  fetchFacilityBenchmark,
  type BenchmarkFacility,
  type BenchmarkMetric,
  type BenchmarkResponse,
} from '../../services/benchmarkApi'


const METRIC_LABELS: Record<BenchmarkMetric, string> = {
  spend: 'Spend',
  leads: 'Leads',
  cpl: 'CPL',
  admit_rate: 'Admit %',
  conversion_rate: 'Conv %',
}

const LOWER_IS_BETTER: Partial<Record<BenchmarkMetric, boolean>> = {
  cpl: true,
}


function formatValue(metric: BenchmarkMetric, value: number | null): string {
  if (value == null) return '—'
  if (metric === 'spend' || metric === 'cpl') {
    return `$${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
  }
  if (metric === 'admit_rate' || metric === 'conversion_rate') {
    return `${(value * 100).toFixed(1)}%`
  }
  return value.toLocaleString()
}


function formatDelta(metric: BenchmarkMetric, delta: number | null): string {
  if (delta == null) return ''
  const sign = delta >= 0 ? '+' : ''
  if (metric === 'spend' || metric === 'cpl') {
    return `${sign}$${delta.toFixed(2)}`
  }
  if (metric === 'admit_rate' || metric === 'conversion_rate') {
    return `${sign}${(delta * 100).toFixed(1)}pp`
  }
  return `${sign}${delta.toFixed(0)}`
}


function todayIso(): string {
  return new Date().toISOString().slice(0, 10)
}


function daysAgoIso(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().slice(0, 10)
}


function BenchmarkPage() {
  const navigate = useNavigate()
  const { isOrgAdmin, availableFacilities, isLoaded, setCurrentFacility } =
    useCurrentFacility()

  const [startDate, setStartDate] = useState(daysAgoIso(30))
  const [endDate, setEndDate] = useState(todayIso())
  const [data, setData] = useState<BenchmarkResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [sortMetric, setSortMetric] = useState<BenchmarkMetric>('cpl')

  // Single-facility orgs redirect — benchmark is meaningless for them.
  useEffect(() => {
    if (isLoaded && availableFacilities.length <= 1) {
      navigate('/saas/dashboard', { replace: true })
    }
  }, [isLoaded, availableFacilities, navigate])

  const refresh = async () => {
    setLoading(true)
    setErr(null)
    try {
      const out = await fetchFacilityBenchmark({
        start_date: startDate,
        end_date: endDate,
      })
      setData(out)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to load benchmark')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const sortedFacilities: BenchmarkFacility[] = useMemo(() => {
    if (!data) return []
    const lowerBetter = LOWER_IS_BETTER[sortMetric] ?? false
    return [...data.facilities].sort((a, b) => {
      const va = a.metrics[sortMetric]?.value
      const vb = b.metrics[sortMetric]?.value
      if (va == null && vb == null) return 0
      if (va == null) return 1
      if (vb == null) return -1
      return lowerBetter ? va - vb : vb - va
    })
  }, [data, sortMetric])

  const handleRowClick = (f: BenchmarkFacility) => {
    setCurrentFacility(f.id)
    navigate('/saas/dashboard')
  }

  const handleAskClarion = () => {
    const worstCpl = sortedFacilities.find(
      (f) => f.metrics.cpl?.value != null && f.metrics.cpl?.rank,
    )
    const seed = worstCpl
      ? `Why is ${worstCpl.name}'s CPL ${worstCpl.metrics.cpl.value} this period — what's driving it vs peer facilities?`
      : `Rank my facilities by CPL between ${startDate} and ${endDate}.`
    navigate(`/saas/analyst?seed=${encodeURIComponent(seed)}`)
  }

  if (!isOrgAdmin) {
    return (
      <div style={{ padding: 24, textAlign: 'center' }}>
        <h2>Admin access required</h2>
        <p style={{ color: 'var(--ink-mute)' }}>
          Cross-facility benchmarking is available to organization admins
          and owners.
        </p>
      </div>
    )
  }

  if (!isLoaded || availableFacilities.length <= 1) {
    return (
      <div style={{ padding: 24, textAlign: 'center' }}>
        <Loader2 className="spin" />
      </div>
    )
  }

  const metrics = data?.metrics_returned ?? []

  return (
    <div style={{ padding: 24, maxWidth: 1400, margin: '0 auto' }}>
      <header
        style={{
          display: 'flex',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          marginBottom: 20,
          gap: 16,
          flexWrap: 'wrap',
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 22 }}>Cross-facility benchmark</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--ink-mute)', fontSize: 13 }}>
            Rank your facilities side-by-side. Click any row to scope the
            rest of Clarion to that facility.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
          <label style={{ display: 'grid', gap: 4, fontSize: 11 }}>
            From
            <input
              type="date"
              className="input input-sm"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </label>
          <label style={{ display: 'grid', gap: 4, fontSize: 11 }}>
            To
            <input
              type="date"
              className="input input-sm"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void refresh()}
            disabled={loading}
          >
            {loading ? 'Loading…' : 'Refresh'}
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={handleAskClarion}
          >
            <ExternalLink size={14} /> Ask Clarion
          </button>
        </div>
      </header>

      {err && (
        <div
          style={{
            background: 'var(--danger-soft)',
            color: 'var(--danger)',
            padding: 12,
            borderRadius: 'var(--r-md)',
            marginBottom: 16,
            fontSize: 13,
          }}
        >
          {err}
        </div>
      )}

      {loading && !data && (
        <div style={{ padding: 48, textAlign: 'center' }}>
          <Loader2 className="spin" />
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 320px', gap: 16 }}>
        {/* Table */}
        <div className="card" style={{ overflowX: 'auto' }}>
          <table className="benchmark-table" style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={thStyle}>Facility</th>
                {metrics.map((m) => (
                  <th
                    key={m}
                    style={{ ...thStyle, cursor: 'pointer' }}
                    onClick={() => setSortMetric(m)}
                  >
                    {METRIC_LABELS[m]}
                    {sortMetric === m && (
                      <span style={{ marginLeft: 4, fontSize: 10 }}>
                        ▼
                      </span>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sortedFacilities.map((f) => (
                <tr
                  key={f.id}
                  onClick={() => handleRowClick(f)}
                  style={{
                    cursor: 'pointer',
                    borderTop: '1px solid var(--hairline)',
                  }}
                  className="benchmark-row"
                >
                  <td style={tdStyle}>
                    <div style={{ fontWeight: 600 }}>{f.name}</div>
                    {f.is_default && (
                      <span style={{ fontSize: 10, color: 'var(--ink-mute)' }}>
                        default
                      </span>
                    )}
                  </td>
                  {metrics.map((m) => {
                    const cell = f.metrics[m]
                    const delta = f.delta_vs_org_total[m]
                    return (
                      <td key={m} style={tdStyle}>
                        <div style={{ fontWeight: 600 }}>
                          {formatValue(m, cell?.value ?? null)}
                          {cell?.winner && (
                            <span style={{ marginLeft: 6, fontSize: 10, color: 'var(--ok)' }}>
                              ★
                            </span>
                          )}
                        </div>
                        {cell?.rank && (
                          <div style={{ fontSize: 11, color: 'var(--ink-mute)' }}>
                            #{cell.rank} · {formatDelta(m, delta)} vs org total
                          </div>
                        )}
                      </td>
                    )
                  })}
                </tr>
              ))}
              {data && sortedFacilities.length === 0 && (
                <tr>
                  <td colSpan={metrics.length + 1} style={{ padding: 24, textAlign: 'center', color: 'var(--ink-mute)' }}>
                    No facilities to compare.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Alerts panel */}
        <aside className="card" style={{ padding: 16 }}>
          <h3 style={{ margin: '0 0 12px', fontSize: 14 }}>Outliers</h3>
          {!data || data.alerts.length === 0 ? (
            <p style={{ fontSize: 12, color: 'var(--ink-mute)' }}>
              No outliers detected for this window. Every facility is
              within 2σ of its peers across the tracked metrics.
            </p>
          ) : (
            <div style={{ display: 'grid', gap: 10 }}>
              {data.alerts.map((a, i) => (
                <div
                  key={`${a.facility_id}-${a.metric}-${i}`}
                  style={{
                    border: '1px solid var(--hairline)',
                    borderLeft: `3px solid ${a.severity === 'warn' ? 'var(--warn)' : 'var(--accent)'}`,
                    padding: 10,
                    borderRadius: 'var(--r-sm)',
                    fontSize: 12,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                    {a.severity === 'warn' ? (
                      <AlertTriangle size={14} style={{ color: 'var(--warn)' }} />
                    ) : (
                      <Info size={14} style={{ color: 'var(--accent)' }} />
                    )}
                    <strong>{a.facility_name}</strong>
                  </div>
                  <div>{a.message}</div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ marginTop: 6, fontSize: 11 }}
                    onClick={(e) => {
                      e.stopPropagation()
                      const seed = `Why is ${a.facility_name}'s ${a.metric} ${a.z_score > 0 ? 'above' : 'below'} peer facilities by ${Math.abs(a.z_score).toFixed(1)}σ this period?`
                      navigate(`/saas/analyst?seed=${encodeURIComponent(seed)}`)
                    }}
                  >
                    Ask Clarion →
                  </button>
                </div>
              ))}
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}

const thStyle: React.CSSProperties = {
  padding: '10px 12px',
  textAlign: 'left',
  fontSize: 11,
  textTransform: 'uppercase',
  letterSpacing: '0.05em',
  color: 'var(--ink-mute)',
  borderBottom: '1px solid var(--hairline)',
}

const tdStyle: React.CSSProperties = {
  padding: '10px 12px',
  fontSize: 13,
}

export default BenchmarkPage
