/**
 * AnomaliesSection — Phase 6 Track B1.
 *
 * Renders the proactive "Anomaly inbox" at the top of the ProjectSidebar.
 * Track A1 (backend) already writes a `Notification` row with
 * `notification_type='anomaly_detected'` whenever the per-org detector flags
 * a metric. This component:
 *
 *   - Polls `notificationApi.listAnomalies(20)` on mount and every 60s.
 *   - Re-fetches when `refreshToken` bumps (lets the parent surface force a
 *     reload after dismiss/click without lifting state up).
 *   - Filters to unread rows; the dismiss `×` calls `markNotificationRead`
 *     and optimistically removes the row from local state.
 *   - Click on the row navigates to
 *     `${analystPath}?q=<seed>&context_notification_id=<id>` so AnalystV3's
 *     URL-seed effect picks it up. We deliberately bypass `<AskClarionButton>`
 *     here because we want the optimistic local-state update for the read
 *     flag (and the severity-tinted row chrome that the shared button
 *     wouldn't carry).
 *
 * When `collapsed`, only the inbox icon + unread badge renders (or nothing
 * if there are zero unread). Click expands the rail via `onExpand`.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Inbox, X } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import notificationApi, { type Notification } from '../../services/notificationApi'

const POLL_MS = 60_000

interface AnomaliesSectionProps {
  /** When true, render the rail-mode (icon + badge only). */
  collapsed?: boolean
  /** Click handler for the rail icon — typically lifts the sidebar out of
   *  collapsed mode. No-op when not provided. */
  onExpand?: () => void
  /** Bumping this forces a re-fetch (mirrors ProjectSidebar's pattern). */
  refreshToken?: number
}

export function AnomaliesSection({
  collapsed = false,
  onExpand,
  refreshToken,
}: AnomaliesSectionProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const [items, setItems] = useState<Notification[]>([])
  const [loaded, setLoaded] = useState(false)

  // Path detection mirrors McPulseView's heuristic — if we're under
  // `/saas/...` the analyst lives at `/saas/analyst`, otherwise `/analyst`.
  // The sidebar doesn't currently take an analystPath prop, so deriving
  // from useLocation keeps the API surface unchanged.
  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const fetchAnomalies = useCallback(async () => {
    try {
      const rows = await notificationApi.listAnomalies(20)
      setItems(rows)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn('AnomaliesSection: listAnomalies failed', err)
    } finally {
      setLoaded(true)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await fetchAnomalies()
      if (cancelled) return
    })()
    const id = window.setInterval(() => {
      void fetchAnomalies()
    }, POLL_MS)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [fetchAnomalies, refreshToken])

  const unread = useMemo(() => items.filter((n) => !n.is_read), [items])

  const handleDismiss = async (e: React.MouseEvent, n: Notification) => {
    e.stopPropagation()
    // Optimistic remove — re-add on failure is unnecessary; the next poll
    // will reconcile if the API rejects.
    setItems((prev) => prev.filter((row) => row.id !== n.id))
    try {
      await notificationApi.markNotificationRead(n.id)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn('AnomaliesSection: markNotificationRead failed', err)
    }
  }

  const handleOpen = (n: Notification) => {
    const seed = (n.extra_data?.seed_prompt as string | undefined) ?? n.title ?? ''
    const params = new URLSearchParams({ q: seed })
    params.set('context_notification_id', String(n.id))
    // Optimistically mark this row read in local state so it disappears
    // from the inbox the moment we navigate. The backend will be marked
    // read by AnalystV3's URL-seed handler when it consumes the param.
    setItems((prev) =>
      prev.map((row) => (row.id === n.id ? { ...row, is_read: true } : row))
    )
    navigate(`${analystPath}?${params.toString()}`)
  }

  // ── Collapsed (rail) mode ─────────────────────────────────────────────
  if (collapsed) {
    if (unread.length === 0) return null
    return (
      <button
        type="button"
        className="cla-rail-action cla-anomalies-rail"
        onClick={onExpand}
        aria-label={`Anomalies (${unread.length} unread)`}
        title={`Anomalies (${unread.length} unread)`}
      >
        <Inbox size={16} />
        <span className="cla-anomalies-rail-badge">{unread.length}</span>
      </button>
    )
  }

  // ── Expanded mode ────────────────────────────────────────────────────
  return (
    <div className="cla-anomalies-section" data-testid="anomalies-section">
      <div className="cla-anomalies-header">
        <span>Anomalies</span>
        {unread.length > 0 ? (
          <span
            className="cla-anomalies-count"
            data-testid="anomalies-count"
          >
            {unread.length}
          </span>
        ) : null}
      </div>

      {loaded && unread.length === 0 ? (
        <div className="cla-anomalies-empty">
          No anomalies — Clarion's quiet right now.
        </div>
      ) : (
        <ul className="cla-anomalies-list" role="list">
          {unread.map((n) => {
            const sev = severityClass(n.severity)
            const investigation =
              (n.extra_data?.suggested_investigation as string | undefined) ??
              n.message ??
              ''
            return (
              <li
                key={n.id}
                className={`cla-anomalies-row ${sev}`}
                data-testid={`anomalies-row-${n.id}`}
                data-severity={n.severity}
                onClick={() => handleOpen(n)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    handleOpen(n)
                  }
                }}
              >
                <span className="cla-anomalies-dot" aria-hidden="true" />
                <div className="cla-anomalies-body">
                  <div className="cla-anomalies-title">{n.title}</div>
                  {investigation ? (
                    <div className="cla-anomalies-investigation">
                      {investigation}
                    </div>
                  ) : null}
                </div>
                <span className="cla-anomalies-time">
                  {formatRelative(n.created_at)}
                </span>
                <button
                  type="button"
                  className="cla-anomalies-dismiss"
                  aria-label="Dismiss"
                  title="Dismiss"
                  onClick={(e) => handleDismiss(e, n)}
                >
                  <X size={12} />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/**
 * Map the notification's severity ("info" | "warning" | "critical") onto a
 * row modifier class. Falls back to the neutral info treatment.
 */
function severityClass(severity: string | undefined): string {
  switch ((severity ?? '').toLowerCase()) {
    case 'critical':
      return 'cla-anomalies-row--critical'
    case 'warning':
      return 'cla-anomalies-row--warning'
    case 'info':
    default:
      return 'cla-anomalies-row--info'
  }
}

/**
 * Tiny relative-time helper. Avoids pulling in date-fns (not a project dep)
 * for one badge string. Returns "just now" / "5m" / "3h" / "2d".
 */
function formatRelative(iso: string): string {
  if (!iso) return ''
  const then = new Date(iso).getTime()
  if (!Number.isFinite(then)) return ''
  const diffSec = Math.max(0, Math.round((Date.now() - then) / 1000))
  if (diffSec < 60) return 'just now'
  const diffMin = Math.round(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m`
  const diffHr = Math.round(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h`
  const diffDay = Math.round(diffHr / 24)
  return `${diffDay}d`
}

export default AnomaliesSection
