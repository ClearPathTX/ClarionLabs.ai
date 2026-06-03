import { AlertOctagon, AlertTriangle, Info } from 'lucide-react'

import type { AnomalySeverity, LiveAnomaly } from '../../services/commandCenterApi'
import { FacilityPill } from './FacilityPill'

const SEV_LABEL: Record<AnomalySeverity, string> = {
  critical: 'Critical',
  warning:  'Warning',
  info:     'Info',
}

function SevIcon({ severity }: { severity: AnomalySeverity }) {
  if (severity === 'critical') return <AlertOctagon size={14} aria-hidden />
  if (severity === 'warning')  return <AlertTriangle size={14} aria-hidden />
  return <Info size={14} aria-hidden />
}

function formatAgo(iso: string | null): string {
  if (!iso) return ''
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return ''
  const mins = Math.max(1, Math.round((Date.now() - t) / 60_000))
  if (mins < 60) return `${mins}m ago`
  const hours = Math.round(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  return `${days}d ago`
}

export interface LiveAnomaliesBandProps {
  anomalies: LiveAnomaly[]
  onSelect: (anomaly: LiveAnomaly) => void
}

export function LiveAnomaliesBand({ anomalies, onSelect }: LiveAnomaliesBandProps) {
  if (anomalies.length === 0) return null

  return (
    <section className="pulse-anomalies" aria-labelledby="pulse-anomalies-title">
      <div className="pulse-anomalies-head">
        <div className="pulse-anomalies-head-l">
          <span className="pulse-section-eyebrow" style={{ marginBottom: 0 }}>
            Live anomalies · last 48h
          </span>
          <h2 id="pulse-anomalies-title" className="pulse-anomalies-title">
            {anomalies.length} flagged
          </h2>
        </div>
      </div>
      <ul className="pulse-anomalies-list" role="list">
        {anomalies.map((a) => (
          <li key={a.id} className="pulse-anomalies-row" data-severity={a.severity}>
            <button
              type="button"
              className="pulse-anomalies-rowbtn"
              onClick={() => onSelect(a)}
              aria-label={`Open anomaly: ${a.title}`}
            >
              <span className="pulse-anomalies-sev">
                <SevIcon severity={a.severity} />
                <span className="pulse-anomalies-sev-label">{SEV_LABEL[a.severity]}</span>
              </span>
              <span className="pulse-anomalies-title-text">{a.title}</span>
              <span className="pulse-anomalies-meta">
                <FacilityPill facility={a.facility} />
                <span className="pulse-anomalies-ago">{formatAgo(a.created_at)}</span>
                <span className="pulse-anomalies-arrow" aria-hidden>→</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default LiveAnomaliesBand
