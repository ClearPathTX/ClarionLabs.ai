import type { Weather } from './data/demoData'

/* ============================================================
 * McStatusStrip — Mission Control time/state anchor
 * ------------------------------------------------------------
 * Ports StatusStrip() from mission-control/mc-app.jsx.
 *
 * Shows live day + time, the analysis window, and the
 * current alert state. Last-sync text is hardcoded for now;
 * backend wiring is a follow-up.
 * ============================================================ */

export interface McStatusStripProps {
  now: Date
  weather: Weather
  /** Default 'last 7 days vs prior 7' */
  windowLabel?: string
  /** Default 9 */
  sourceCount?: number
  /** Default 1 */
  clientCount?: number
}

export function McStatusStrip({
  now,
  weather,
  windowLabel = 'last 7 days vs prior 7',
  sourceCount = 9,
  clientCount = 1,
}: McStatusStripProps) {
  const dayLabel = now.toLocaleDateString('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  })
  const timeLabel = now.toLocaleTimeString('en-US', {
    hour: 'numeric',
    minute: '2-digit',
  })

  const stateLabel =
    weather === 'calm'
      ? 'All clear'
      : weather === 'multi'
        ? '3 active alerts'
        : '1 active alert'
  const stateTone = weather === 'calm' ? 'good' : 'bad'

  return (
    <div className="mc-status">
      <div className="mc-status-l">
        <div className="mc-status-cell">
          <span className="mc-live-dot" />
          <span>
            Live · <b>{dayLabel}</b>
          </span>
        </div>
        <div className="mc-status-cell">
          <span>
            <b>{timeLabel}</b> CT
          </span>
        </div>
        <div className="mc-status-cell">
          <span>
            Window · <b>{windowLabel}</b>
          </span>
        </div>
        <div className="mc-status-cell" data-tone={stateTone}>
          <span>
            <b>{stateLabel}</b>
          </span>
        </div>
      </div>
      <div className="mc-status-r">
        <div className="mc-status-cell">
          <span>
            <b>{sourceCount}</b> sources
          </span>
        </div>
        <div className="mc-status-cell">
          <span>
            <b>{clientCount}</b> client{clientCount === 1 ? '' : 's'}
          </span>
        </div>
        <div className="mc-status-cell">
          <span>
            Last sync · <b>14s ago</b>
          </span>
        </div>
      </div>
    </div>
  )
}

export default McStatusStrip
