import { CircleCheck, CircleAlert, CircleDashed } from 'lucide-react'
import type { DataSourceHealthStatus } from '../../../services/projectsApi'

interface DataSourceHealthSectionProps {
  health: Record<string, DataSourceHealthStatus>
}

/** Stable display order + label/CSS class for each source. Same source key
 *  the backend emits (`google_ads`, `meta_ads`, `salesforce`, `ctm`).
 *  CSS classes match `.cla-know-src-logo` color tokens declared in
 *  styles/analyst-v3.css — keep in sync with that file. */
const SOURCE_META: ReadonlyArray<{
  key: string
  label: string
  pretty: string
  cssClass: string
}> = [
  { key: 'google_ads', label: 'GA', pretty: 'Google Ads', cssClass: 'g' },
  { key: 'meta_ads', label: 'FB', pretty: 'Meta Ads', cssClass: 'm' },
  { key: 'salesforce', label: 'SF', pretty: 'Salesforce', cssClass: 's' },
  { key: 'ctm', label: 'CT', pretty: 'CallTrackingMetrics', cssClass: 'c' },
]

function statusMeta(status: DataSourceHealthStatus) {
  switch (status) {
    case 'connected':
      return { Icon: CircleCheck, color: 'var(--ok)', label: 'Connected' }
    case 'stale':
      return { Icon: CircleAlert, color: 'var(--warn)', label: 'Stale' }
    case 'disconnected':
      return { Icon: CircleDashed, color: 'var(--ink-mute)', label: 'Disconnected' }
  }
}

/** Right-rail "Data source health" section. Renders one row per data source
 *  with a single status indicator from the composite knowledge-panel
 *  endpoint. Always renders all four sources so absence is explained rather
 *  than hidden. */
export function DataSourceHealthSection({ health }: DataSourceHealthSectionProps) {
  const liveCount = SOURCE_META.filter(
    (s) => health[s.key] === 'connected'
  ).length

  return (
    <div className="cla-know-section">
      <div className="cla-know-section-label">
        Data source health
        <span className="cla-know-section-count">{liveCount} live</span>
      </div>
      {SOURCE_META.map((s) => {
        const status: DataSourceHealthStatus = health[s.key] ?? 'disconnected'
        const meta = statusMeta(status)
        const StatusIcon = meta.Icon
        return (
          <div key={s.key} className="cla-know-src">
            <div className={`cla-know-src-logo ${s.cssClass}`}>{s.label}</div>
            <div className="cla-know-src-body">
              {s.pretty}
              <small>{meta.label}</small>
            </div>
            <span
              className="cla-know-src-status"
              style={{ color: meta.color }}
            >
              <StatusIcon size={11} /> {meta.label}
            </span>
          </div>
        )
      })}
    </div>
  )
}
