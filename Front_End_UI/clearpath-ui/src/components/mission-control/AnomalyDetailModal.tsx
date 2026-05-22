import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import { AlertOctagon, AlertTriangle, Info, X } from 'lucide-react'

import { AskClarionButton } from '../clarion/AskClarionButton'
import type { AnomalySeverity, LiveAnomaly } from '../../services/commandCenterApi'

const SEV_LABEL: Record<AnomalySeverity, string> = {
  critical: 'Critical',
  warning:  'Warning',
  info:     'Info',
}

function SevIcon({ severity }: { severity: AnomalySeverity }) {
  if (severity === 'critical') return <AlertOctagon size={16} aria-hidden />
  if (severity === 'warning')  return <AlertTriangle size={16} aria-hidden />
  return <Info size={16} aria-hidden />
}

function formatValue(metric: string | null, v: number | null): string {
  if (v == null) return '—'
  if (metric === 'cpm' || metric === 'cpc' || metric === 'cpa' || metric === 'cpl' || metric === 'spend') {
    return `$${v.toFixed(2)}`
  }
  if (metric === 'ctr' || metric === 'cvr') {
    return `${(v * 100).toFixed(2)}%`
  }
  return v.toLocaleString(undefined, { maximumFractionDigits: 2 })
}

function formatTimestamp(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString(undefined, {
    month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit',
  })
}

export interface AnomalyDetailModalProps {
  anomaly: LiveAnomaly
  analystPath: string
  onClose: () => void
}

export function AnomalyDetailModal({ anomaly, analystPath, onClose }: AnomalyDetailModalProps) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [onClose])

  const entityName = anomaly.entity?.name || anomaly.entity?.id || '—'
  const directionWord = (anomaly.delta_pct ?? 0) >= 0 ? 'up' : 'down'
  const deltaText = anomaly.delta_pct == null
    ? '—'
    : `${anomaly.delta_pct >= 0 ? '+' : ''}${anomaly.delta_pct.toFixed(1)}%`

  const seedPrompt = anomaly.seed_prompt
    || `Why did ${anomaly.platform ?? ''} ${anomaly.metric_label ?? anomaly.metric ?? ''} on ${entityName} change ${directionWord} ${Math.abs(anomaly.delta_pct ?? 0).toFixed(0)}% overnight?`.replace(/\s+/g, ' ').trim()

  return createPortal(
    <div
      className="pulse-anomaly-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={anomaly.title}
      onClick={onClose}
    >
      <div className="pulse-anomaly-modal" onClick={(e) => e.stopPropagation()}>
        <header className="pulse-anomaly-modal-head" data-severity={anomaly.severity}>
          <span className="pulse-anomaly-modal-sev">
            <SevIcon severity={anomaly.severity} />
            <span>{SEV_LABEL[anomaly.severity]}</span>
          </span>
          <h3 className="pulse-anomaly-modal-title">{anomaly.title}</h3>
          <button
            type="button"
            className="pulse-anomaly-modal-close"
            onClick={onClose}
            aria-label="Close"
          >
            <X size={16} aria-hidden />
          </button>
        </header>

        <div className="pulse-anomaly-modal-body">
          <p className="pulse-anomaly-modal-message">{anomaly.message}</p>

          <dl className="pulse-anomaly-modal-grid">
            <div className="pulse-anomaly-modal-cell">
              <dt>Current</dt>
              <dd>{formatValue(anomaly.metric, anomaly.current_value)}</dd>
            </div>
            <div className="pulse-anomaly-modal-cell">
              <dt>14-day baseline</dt>
              <dd>{formatValue(anomaly.metric, anomaly.baseline_mean)}</dd>
            </div>
            <div className="pulse-anomaly-modal-cell">
              <dt>Δ vs baseline</dt>
              <dd className={`pulse-anomaly-delta ${anomaly.delta_pct != null && anomaly.delta_pct >= 0 ? 'up' : 'down'}`}>
                {deltaText}
              </dd>
            </div>
            <div className="pulse-anomaly-modal-cell">
              <dt>z-score</dt>
              <dd>{anomaly.z_score == null ? '—' : anomaly.z_score.toFixed(2)}</dd>
            </div>
            <div className="pulse-anomaly-modal-cell">
              <dt>Band shift</dt>
              <dd>
                {anomaly.band_before && anomaly.band_after
                  ? `${anomaly.band_before} → ${anomaly.band_after}`
                  : '—'}
              </dd>
            </div>
            <div className="pulse-anomaly-modal-cell">
              <dt>Confidence</dt>
              <dd>{anomaly.confidence == null ? '—' : `${Math.round(anomaly.confidence * 100)}%`}</dd>
            </div>
          </dl>

          <dl className="pulse-anomaly-modal-meta">
            <div>
              <dt>Entity</dt>
              <dd>{entityName}{anomaly.entity?.type ? ` · ${anomaly.entity.type}` : ''}</dd>
            </div>
            <div>
              <dt>Platform · metric</dt>
              <dd>{[anomaly.platform, anomaly.metric_label || anomaly.metric].filter(Boolean).join(' · ') || '—'}</dd>
            </div>
            <div>
              <dt>Detected</dt>
              <dd>{formatTimestamp(anomaly.created_at)}</dd>
            </div>
          </dl>

          {anomaly.suggested_investigation && (
            <section className="pulse-anomaly-modal-suggest">
              <h4>Where to look</h4>
              <p>{anomaly.suggested_investigation}</p>
            </section>
          )}
        </div>

        <footer className="pulse-anomaly-modal-foot">
          <AskClarionButton
            context={{ kind: 'notification', notificationId: anomaly.id, seed: seedPrompt }}
            analystPath={analystPath}
            label="Ask Clarion about this"
            onAfterClick={onClose}
          />
        </footer>
      </div>
    </div>,
    document.body,
  )
}

export default AnomalyDetailModal
