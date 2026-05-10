import type { ReactNode } from 'react'
import { AlertCircle, Inbox } from 'lucide-react'

interface PanelLoadingProps {
  height?: number
  rows?: number
}

export const PanelLoading = ({ height = 120, rows = 1 }: PanelLoadingProps) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="gads-skeleton" style={{ height }} />
    ))}
  </div>
)

interface PanelErrorProps {
  message: string
  onRetry?: () => void
}

export const PanelError = ({ message, onRetry }: PanelErrorProps) => (
  <div className="gads-empty">
    <div className="gads-empty-icon" style={{ background: 'var(--crit-soft)', color: 'var(--crit)' }}>
      <AlertCircle size={20} />
    </div>
    <div>{message}</div>
    {onRetry && (
      <button className="gads-linkbtn" type="button" onClick={onRetry}>
        Try again
      </button>
    )}
  </div>
)

interface PanelEmptyProps {
  message?: string
  hint?: ReactNode
}

export const PanelEmpty = ({ message = 'No data for this window.', hint }: PanelEmptyProps) => (
  <div className="gads-empty">
    <div className="gads-empty-icon">
      <Inbox size={20} />
    </div>
    <div>{message}</div>
    {hint && <div style={{ fontSize: 11.5, marginTop: 4 }}>{hint}</div>}
  </div>
)
