import { useEffect, useMemo, useRef, useState } from 'react'
import { metaAdsApi, type TimeSeriesPoint } from '../../../../services/metaAdsApi'
import { type MetaScope, scopeWindowLabel } from '../scope'

interface Props {
  scope: MetaScope
  refreshNonce?: number
}

export const PerformanceChart = ({ scope, refreshNonce }: Props) => {
  const [series, setSeries] = useState<TimeSeriesPoint[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [hover, setHover] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    metaAdsApi
      .getTimeSeries({ ...scope })
      .then(pts => {
        if (!cancelled) setSeries(pts)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta time-series load failed', err)
        setError('Could not load performance data')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [scope, refreshNonce])

  const { spend, leads, labels, maxS, maxL, peakIdx, peakVal } = useMemo(() => {
    const spend = series.map(s => Number(s.spend) || 0)
    const leads = series.map(s => Number(s.leads) || 0)
    const labels = series.map(s => s.date)
    const maxS = Math.max(1, ...spend)
    const maxL = Math.max(1, ...leads)
    const peakIdx = spend.indexOf(Math.max(...spend, 0))
    const peakVal = spend[peakIdx] ?? 0
    return { spend, leads, labels, maxS, maxL, peakIdx, peakVal }
  }, [series])

  const W = 820
  const H = 240
  const pad = 30
  const n = Math.max(series.length, 1)
  const xs = (i: number) => pad + (i * (W - pad * 2)) / Math.max(n - 1, 1)
  const ysS = (v: number) => H - pad - (v * (H - pad * 2)) / maxS
  const ysL = (v: number) => H - pad - (v * (H - pad * 2)) / maxL
  const dS = spend.map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i)},${ysS(v)}`).join(' ')
  const dL = leads.map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i)},${ysL(v)}`).join(' ')

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!svgRef.current || series.length === 0) return
    const r = svgRef.current.getBoundingClientRect()
    const x = ((e.clientX - r.left) / r.width) * W
    const i = Math.max(
      0,
      Math.min(n - 1, Math.round(((x - pad) / (W - pad * 2)) * (n - 1))),
    )
    setHover(i)
  }

  // Label positions — 4 evenly-spaced labels; skip if we have too few points.
  const labelIdxs: number[] = n <= 1 ? [0] : [0, Math.floor(n / 3), Math.floor((2 * n) / 3), n - 1]

  const fmtDate = (iso: string): string => {
    try {
      const d = new Date(iso)
      return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    } catch {
      return iso.slice(5)
    }
  }

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div>
          <h3>Performance over time</h3>
          <p>Spend vs. Leads · daily · {scopeWindowLabel(scope)}</p>
        </div>
        <div
          style={{
            display: 'flex',
            gap: 14,
            fontSize: 11,
            color: '#b8c1cc',
            alignItems: 'center',
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{ width: 10, height: 2, background: '#0080ff', borderRadius: 1 }}
            />
            Spend
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 10,
                height: 2,
                background: '#fbbf24',
                borderRadius: 1,
                borderBottom: '1px dashed #fbbf24',
              }}
            />
            Leads
          </span>
        </div>
      </div>

      {loading && series.length === 0 && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: '#8b95a5' }}>
          Loading…
        </div>
      )}
      {error && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: '#ff8a8a' }}>
          {error}
        </div>
      )}
      {!loading && !error && series.length === 0 && (
        <div style={{ height: H, display: 'grid', placeItems: 'center', color: '#8b95a5' }}>
          No performance data for this window.
        </div>
      )}

      {series.length > 0 && (
        <svg
          ref={svgRef}
          viewBox={`0 0 ${W} ${H}`}
          width="100%"
          height={H}
          onMouseMove={onMove}
          onMouseLeave={() => setHover(null)}
        >
          <defs>
            <linearGradient id="gPerfSpend" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#0080ff" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#0080ff" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="gPerfLeads" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#fbbf24" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#fbbf24" stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75, 1].map(t => (
            <line
              key={t}
              x1={pad}
              x2={W - pad}
              y1={pad + (H - pad * 2) * t}
              y2={pad + (H - pad * 2) * t}
              stroke="rgba(255,255,255,0.04)"
            />
          ))}
          <path
            d={`${dS} L${xs(n - 1)},${H - pad} L${xs(0)},${H - pad} Z`}
            fill="url(#gPerfSpend)"
          />
          <path
            d={`${dL} L${xs(n - 1)},${H - pad} L${xs(0)},${H - pad} Z`}
            fill="url(#gPerfLeads)"
          />
          <path
            d={dS}
            fill="none"
            stroke="#0080ff"
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          <path
            d={dL}
            fill="none"
            stroke="#fbbf24"
            strokeWidth="2"
            strokeDasharray="5 3"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          {/* Peak annotation */}
          {peakVal > 0 && (
            <>
              <circle
                cx={xs(peakIdx)}
                cy={ysS(peakVal)}
                r="4"
                fill="#0080ff"
                stroke="#0a0e14"
                strokeWidth="2"
              />
              <text
                x={xs(peakIdx)}
                y={ysS(peakVal) - 10}
                fill="#7fc0ff"
                fontSize="10"
                textAnchor="middle"
                fontFamily="JetBrains Mono"
              >
                Peak · ${peakVal.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </text>
            </>
          )}
          {/* Hover overlay */}
          {hover !== null && (
            <>
              <line
                x1={xs(hover)}
                x2={xs(hover)}
                y1={pad}
                y2={H - pad}
                stroke="rgba(251,191,36,0.3)"
                strokeDasharray="2 2"
              />
              <circle
                cx={xs(hover)}
                cy={ysS(spend[hover] ?? 0)}
                r="4"
                fill="#0080ff"
                stroke="#fff"
                strokeWidth="1.5"
              />
              <circle
                cx={xs(hover)}
                cy={ysL(leads[hover] ?? 0)}
                r="4"
                fill="#fbbf24"
                stroke="#fff"
                strokeWidth="1.5"
              />
              <g
                transform={`translate(${Math.min(xs(hover) + 10, W - 140)}, ${pad + 8})`}
              >
                <rect
                  width="130"
                  height="56"
                  fill="rgba(10,14,20,0.95)"
                  stroke="rgba(251,191,36,0.4)"
                  rx="6"
                />
                <text
                  x="10"
                  y="16"
                  fill="#8b95a5"
                  fontSize="9.5"
                  fontFamily="JetBrains Mono"
                  letterSpacing="0.04em"
                >
                  {fmtDate(labels[hover] ?? '').toUpperCase()}
                </text>
                <text x="10" y="32" fill="#0080ff" fontSize="11" fontFamily="JetBrains Mono">
                  Spend ${(spend[hover] ?? 0).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                </text>
                <text x="10" y="48" fill="#fbbf24" fontSize="11" fontFamily="JetBrains Mono">
                  Leads {leads[hover] ?? 0}
                </text>
              </g>
            </>
          )}
          {labelIdxs.map(i => (
            <text
              key={i}
              x={xs(i)}
              y={H - 8}
              fill="#8b95a5"
              fontSize="10"
              textAnchor="middle"
              fontFamily="JetBrains Mono"
            >
              {fmtDate(labels[i] ?? '')}
            </text>
          ))}
        </svg>
      )}
    </div>
  )
}
