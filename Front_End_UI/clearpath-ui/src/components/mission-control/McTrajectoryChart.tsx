import { useEffect, useState } from 'react'
import { TRAJECTORIES } from './data/demoData'

export interface McTrajectoryChartProps {
  /** Which trajectory definition to render. */
  trajectoryKey: 'meta' | 'pipeline' | 'multi'
}

export function McTrajectoryChart({ trajectoryKey }: McTrajectoryChartProps) {
  const t = TRAJECTORIES[trajectoryKey]
  const W = 640
  const H = 220
  const padL = 36
  const padR = 24
  const padT = 12
  const padB = 28
  const innerW = W - padL - padR
  const innerH = H - padT - padB

  const xAt = (i: number) => padL + (i / (t.actual.length - 1)) * innerW
  const yAt = (v: number) => padT + (1 - (v - t.yMin) / (t.yMax - t.yMin)) * innerH

  const linePath = (arr: number[]) =>
    arr.map((v, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`).join(' ')
  const areaPath = (arr: number[]) =>
    `${linePath(arr)} L ${xAt(arr.length - 1).toFixed(1)} ${(padT + innerH).toFixed(1)} L ${padL} ${(padT + innerH).toFixed(1)} Z`

  const hasSpike = t.spikeIndex >= 0 && !!t.spike
  const spikeX = hasSpike ? xAt(t.spikeIndex) : 0
  const spikeY = hasSpike ? yAt(t.actual[t.spikeIndex]) : 0
  const nowX = xAt(t.nowIndex)
  const nowY = yAt(t.actual[t.nowIndex])

  const [tab, setTab] = useState<string>(t.rangeOptions[0])
  useEffect(() => {
    setTab(t.rangeOptions[0])
  }, [trajectoryKey])

  /* color: rose for anomaly trajectories, teal for forward-looking */
  const isPositive = !hasSpike
  const actualStroke = isPositive ? 'var(--accent)' : 'var(--accent-2)'
  const actualGradId = isPositive ? 'mc-pos-grad' : 'mc-actual-grad'

  return (
    <div className="mc-trajectory" data-mode={isPositive ? 'positive' : 'anomaly'}>
      <div className="mc-traj-head">
        <div className="mc-traj-title">
          <h3>{t.title}</h3>
          <p>{t.sub}</p>
        </div>
        <div className="mc-traj-tabs">
          {t.rangeOptions.map((r) => (
            <button
              key={r}
              className={`mc-traj-tab ${tab === r ? 'on' : ''}`}
              onClick={() => setTab(r)}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      <div className="mc-traj-stage">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
          <defs>
            <linearGradient id="mc-actual-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--accent-2)" stopOpacity="0.55" />
              <stop offset="100%" stopColor="var(--accent-2)" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="mc-pos-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.55" />
              <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="mc-base-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--ink-soft)" stopOpacity="0.18" />
              <stop offset="100%" stopColor="var(--ink-soft)" stopOpacity="0" />
            </linearGradient>
          </defs>

          {/* Horizontal grid lines */}
          <g className="mc-traj-grid">
            {[0, 1, 2, 3, 4].map((i) => {
              const y = padT + (i / 4) * innerH
              return <line key={i} x1={padL} x2={W - padR} y1={y} y2={y} />
            })}
          </g>
          {/* Y axis labels */}
          {t.yLabels.map((lbl, i) => {
            const y = padT + ((4 - i) / 4) * innerH
            return (
              <text
                key={i}
                className="mc-traj-axis"
                x={padL - 8}
                y={y + 3}
                textAnchor="end"
              >
                {lbl}
              </text>
            )
          })}
          {/* X axis labels */}
          {[0, 6, 12, 18, 23].map((i) => (
            <text
              key={i}
              className="mc-traj-axis"
              x={xAt(i)}
              y={H - 8}
              textAnchor="middle"
            >
              {i === 23 ? 'NOW' : `${i.toString().padStart(2, '0')}:00`}
            </text>
          ))}

          {/* Baseline */}
          <path d={areaPath(t.baseline)} className="mc-traj-area" fill="url(#mc-base-grad)" />
          <path
            d={linePath(t.baseline)}
            className="mc-traj-line"
            stroke="var(--ink-soft)"
            strokeOpacity="0.55"
            strokeDasharray="4 4"
          />

          {/* Actual */}
          <path d={areaPath(t.actual)} className="mc-traj-area" fill={`url(#${actualGradId})`} />
          <path
            d={linePath(t.actual)}
            className={`mc-traj-line ${isPositive ? '' : 'mc-traj-line-anom'}`}
            stroke={actualStroke}
          />

          {/* Now marker */}
          <line className="mc-traj-now" x1={nowX} x2={nowX} y1={padT} y2={padT + innerH} />
          <circle className="mc-traj-anchor-ring" cx={nowX} cy={nowY} r="9" />
          <circle className="mc-traj-anchor" cx={nowX} cy={nowY} r="3.5" fill={actualStroke} />

          {/* Spike marker */}
          {hasSpike && (
            <>
              <circle className="mc-traj-spike-ring" cx={spikeX} cy={spikeY} r="5" />
              <circle className="mc-traj-spike" cx={spikeX} cy={spikeY} r="5" />
            </>
          )}
        </svg>

        {hasSpike && t.spike && (
          <div
            className="mc-traj-callout"
            style={{
              left: `${((spikeX - 12) / W) * 100}%`,
              top: `${((spikeY + 14) / H) * 100}%`,
              transform: 'translate(-100%, 0)',
            }}
          >
            <div className="mc-traj-callout-tag">{t.spike.tag}</div>
            <div
              className="mc-traj-callout-msg"
              dangerouslySetInnerHTML={{ __html: t.spike.msg }}
            />
          </div>
        )}

        {!hasSpike && t.foretell && (
          <div
            className="mc-traj-foretell"
            style={{
              right: `${((W - nowX + 12) / W) * 100}%`,
              top: `${((nowY - 10) / H) * 100}%`,
              transform: 'translateY(-100%)',
            }}
          >
            <div className="mc-traj-foretell-tag">↗ Forecast</div>
            <div
              className="mc-traj-foretell-msg"
              dangerouslySetInnerHTML={{ __html: t.foretell }}
            />
          </div>
        )}
      </div>

      <div className="mc-traj-foot">
        <div className="mc-traj-legend">
          <div className="mc-traj-legend-item">
            <span
              className="mc-traj-legend-swatch"
              style={{ background: 'var(--ink-soft)', opacity: 0.55 }}
            />
            Baseline · 7d avg
          </div>
          <div className="mc-traj-legend-item">
            <span className="mc-traj-legend-swatch" style={{ background: actualStroke }} />
            {isPositive ? 'Actual · 14d' : 'Last 24h'}
          </div>
        </div>
        <div className="mc-traj-foot-meta">
          {isPositive ? (
            <>
              Trend · <b className="mc-traj-foot-good">{t.deltaPct}</b> · forecast holding
            </>
          ) : (
            <>
              Variance · <b className="mc-traj-foot-bad">{t.deltaPct}</b>
              {t.overspend ? (
                <>
                  {' '}
                  · projected overspend <b>{t.overspend}</b>
                </>
              ) : null}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
