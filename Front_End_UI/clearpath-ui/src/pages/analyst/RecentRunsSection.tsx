/**
 * RecentRunsSection — Phase 7 Track B2.
 *
 * Sidebar section that lists the last 20 template runs across the user's
 * templates. Slotted between B1's <TemplatesSection> and B3's
 * <WhatChangedCTA> in the analyst's ProjectSidebar.
 *
 * Behavior:
 *   - Polls `templatesApi.listTemplateRuns({limit: 20})` on mount and
 *     every 60s; re-fetches when the parent bumps `refreshToken`.
 *   - Each row: status pill, relative timestamp, template name (best
 *     effort — see `template_id` fallback note below), click navigates
 *     to `/analyst/template-runs/<run_id>`.
 *   - Empty state: "No recent runs."
 *
 * Template name lookup: the run payload only carries `template_id`; we
 * eagerly hydrate names by calling `templatesApi.listTemplates()` once
 * and caching the result. If the call fails, we fall back to
 * "Template #<id>" so the surface still renders.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import templatesApi, {
  type Template,
  type TemplateRun,
  type TemplateRunStatus,
} from '../../services/templatesApi'
import { useToast } from '../../components/ui/Toast'

const POLL_MS = 60_000

/** localStorage key for tracking which run IDs the user has already
 *  "seen" (either via opening the run-detail page or dismissing the
 *  Recent Runs section). Used to derive the unread badge count. */
const SEEN_RUNS_KEY = 'tpl.recent_runs.seen_v1'

function readSeenRunIds(): Set<number> {
  try {
    const raw = window.localStorage.getItem(SEEN_RUNS_KEY)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) return new Set(parsed.filter((n) => typeof n === 'number'))
  } catch {
    /* corrupt storage — fall through */
  }
  return new Set()
}

function writeSeenRunIds(ids: Set<number>): void {
  try {
    // Cap at the most recent 200 to keep the entry small. Order is not
    // meaningful since we're only using set membership.
    const arr = Array.from(ids).slice(-200)
    window.localStorage.setItem(SEEN_RUNS_KEY, JSON.stringify(arr))
  } catch {
    /* storage unavailable — ignore */
  }
}

const TERMINAL_STATUSES: ReadonlySet<TemplateRunStatus> = new Set([
  'succeeded',
  'empty',
  'failed',
])

interface RecentRunsSectionProps {
  /** Bump to force re-fetch (parent surface uses this after run-now). */
  refreshToken?: number
}


function statusTone(
  status: TemplateRunStatus,
): { label: string; tone: 'good' | 'warn' | 'crit' | 'info' | 'mute' } {
  switch (status) {
    case 'succeeded':
      return { label: 'Done', tone: 'good' }
    case 'empty':
      return { label: 'Empty', tone: 'mute' }
    case 'running':
      return { label: 'Running', tone: 'info' }
    case 'queued':
      return { label: 'Queued', tone: 'info' }
    case 'failed':
      return { label: 'Failed', tone: 'crit' }
    default:
      return { label: status, tone: 'info' }
  }
}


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


export function RecentRunsSection({ refreshToken }: RecentRunsSectionProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const toast = useToast()
  const [runs, setRuns] = useState<TemplateRun[]>([])
  const [loaded, setLoaded] = useState(false)
  const [namesById, setNamesById] = useState<Map<number, string>>(new Map())
  const [seenRuns, setSeenRuns] = useState<Set<number>>(readSeenRunIds)
  const namesLoadedRef = useRef(false)
  // Last-seen status per run id. Used to detect transitions (running →
  // succeeded, etc.) so we fire exactly one toast per completion event
  // even though the poll re-fetches the same rows every 60s.
  const lastStatusRef = useRef<Map<number, TemplateRunStatus>>(new Map())
  // Skip toasts on the very first fetch — those runs already completed
  // before the user opened the surface and shouldn't pop up as
  // "just-finished" notifications.
  const firstFetchRef = useRef(true)

  // Mirror AnomaliesSection's heuristic — analyst lives at `/saas/analyst`
  // under SaaS surfaces and `/analyst` for the internal mission-control.
  const analystBase = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const fetchRuns = useCallback(async () => {
    try {
      const rows = await templatesApi.listTemplateRuns({ limit: 20 })
      setRuns(rows)
      // Transition detection: anything that flipped to a terminal
      // status since the previous poll fires a toast. Reads the
      // template name from the lookup map if available, falling back to
      // the id otherwise. First fetch is silent (see firstFetchRef
      // comment above).
      if (!firstFetchRef.current) {
        for (const r of rows) {
          const prev = lastStatusRef.current.get(r.id)
          if (
            prev !== undefined &&
            prev !== r.status &&
            TERMINAL_STATUSES.has(r.status)
          ) {
            const name = namesById.get(r.template_id) ?? `Template #${r.template_id}`
            const action = {
              label: 'View',
              onClick: () =>
                navigate(`${analystBase}/template-runs/${r.id}`),
            }
            if (r.status === 'succeeded') {
              toast.success(`"${name}" finished.`, { action })
            } else if (r.status === 'empty') {
              toast.info(`"${name}" ran but produced no data.`, { action })
            } else if (r.status === 'failed') {
              toast.error(`"${name}" failed. Click for details.`, { action })
            }
          }
        }
      } else {
        firstFetchRef.current = false
      }
      // Always refresh the last-status map after processing.
      const next = new Map<number, TemplateRunStatus>()
      for (const r of rows) next.set(r.id, r.status)
      lastStatusRef.current = next
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn('RecentRunsSection: listTemplateRuns failed', err)
    } finally {
      setLoaded(true)
    }
  }, [toast, navigate, analystBase, namesById])

  // Hydrate the template-name lookup once. Failure is non-fatal — the
  // row falls back to "Template #<id>".
  const fetchNames = useCallback(async () => {
    if (namesLoadedRef.current) return
    namesLoadedRef.current = true
    try {
      const list: Template[] = await templatesApi.listTemplates({ includeArchived: true })
      const next = new Map<number, string>()
      for (const t of list) {
        next.set(t.id, t.name)
      }
      setNamesById(next)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn('RecentRunsSection: listTemplates (for names) failed', err)
      // Allow a retry on the next refreshToken bump.
      namesLoadedRef.current = false
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await Promise.all([fetchRuns(), fetchNames()])
      if (cancelled) return
    })()
    const id = window.setInterval(() => {
      void fetchRuns()
    }, POLL_MS)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [fetchRuns, fetchNames, refreshToken])

  const markSeen = useCallback(
    (runId: number) => {
      setSeenRuns((prev) => {
        if (prev.has(runId)) return prev
        const next = new Set(prev)
        next.add(runId)
        writeSeenRunIds(next)
        return next
      })
    },
    [],
  )

  const handleOpen = (run: TemplateRun) => {
    markSeen(run.id)
    navigate(`${analystBase}/template-runs/${run.id}`)
  }

  /** Mark every currently-visible run as seen. Wired to a "Mark all
   *  read" action in the section header when there's at least one
   *  unread terminal run. */
  const markAllSeen = useCallback(() => {
    setSeenRuns((prev) => {
      const next = new Set(prev)
      for (const r of runs) next.add(r.id)
      writeSeenRunIds(next)
      return next
    })
  }, [runs])

  // Unread = terminal runs (succeeded / empty / failed) the user hasn't
  // opened yet. Excludes queued/running because those aren't actionable
  // results yet.
  const unreadCount = useMemo(
    () =>
      runs.reduce(
        (n, r) =>
          n +
          (TERMINAL_STATUSES.has(r.status) && !seenRuns.has(r.id) ? 1 : 0),
        0,
      ),
    [runs, seenRuns],
  )

  return (
    <div
      className="cla-recent-runs-section"
      data-testid="recent-runs-section"
    >
      <div className="cla-anomalies-header">
        <span>Recent runs</span>
        {unreadCount > 0 ? (
          <span
            className="cla-anomalies-count"
            data-testid="recent-runs-unread-count"
            // Unread terminal runs use the accent tone (same as the
            // anomaly inbox before the Phase 6 fold-in) so the user
            // notices new results without ambiguity.
            style={{ background: 'var(--accent)', color: 'var(--surface)' }}
            title={`${unreadCount} unread`}
          >
            {unreadCount}
          </span>
        ) : runs.length > 0 ? (
          <span
            className="cla-anomalies-count"
            data-testid="recent-runs-count"
            // Total count fallback when nothing's unread — neutral tone.
            style={{ background: 'var(--surface-3)', color: 'var(--ink)' }}
          >
            {runs.length}
          </span>
        ) : null}
        {unreadCount > 0 ? (
          <button
            type="button"
            className="cla-iconbtn"
            onClick={markAllSeen}
            style={{ marginLeft: 'auto', fontSize: 10 }}
            title="Mark all as read"
            aria-label="Mark all as read"
          >
            Mark read
          </button>
        ) : null}
      </div>

      {loaded && runs.length === 0 ? (
        <div className="cla-anomalies-empty">No recent runs.</div>
      ) : (
        <ul className="cla-anomalies-list" role="list">
          {runs.map((run) => {
            const tone = statusTone(run.status)
            const templateName =
              namesById.get(run.template_id) ?? `Template #${run.template_id}`
            const isSpinning = run.status === 'running' || run.status === 'queued'
            const isUnread =
              TERMINAL_STATUSES.has(run.status) && !seenRuns.has(run.id)
            return (
              <li
                key={run.id}
                className={
                  'cla-anomalies-row cla-anomalies-row--info' +
                  (isUnread ? ' cla-recent-runs-row--unread' : '')
                }
                data-testid={`recent-run-${run.id}`}
                data-status={run.status}
                data-unread={isUnread ? 'true' : 'false'}
                onClick={() => handleOpen(run)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    handleOpen(run)
                  }
                }}
              >
                <span className="cla-anomalies-dot" aria-hidden="true" />
                <div className="cla-anomalies-body">
                  <div className="cla-anomalies-title">{templateName}</div>
                  <div
                    className="cla-anomalies-investigation"
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                    }}
                  >
                    {isSpinning ? (
                      <Loader2
                        size={11}
                        aria-hidden="true"
                        className="cla-spin"
                      />
                    ) : null}
                    <span
                      className="cla-pill-status"
                      data-tone={tone.tone}
                      data-testid={`recent-run-status-${run.id}`}
                    >
                      {tone.label}
                    </span>
                  </div>
                </div>
                <span className="cla-anomalies-time">
                  {formatRelative(run.scheduled_at || run.created_at)}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export default RecentRunsSection
