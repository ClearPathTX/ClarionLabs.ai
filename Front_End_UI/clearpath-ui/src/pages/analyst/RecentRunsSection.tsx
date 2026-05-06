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

const POLL_MS = 60_000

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
  const [runs, setRuns] = useState<TemplateRun[]>([])
  const [loaded, setLoaded] = useState(false)
  const [namesById, setNamesById] = useState<Map<number, string>>(new Map())
  const namesLoadedRef = useRef(false)

  // Mirror AnomaliesSection's heuristic — analyst lives at `/saas/analyst`
  // under SaaS surfaces and `/analyst` for the internal mission-control.
  const analystBase = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const fetchRuns = useCallback(async () => {
    try {
      const rows = await templatesApi.listTemplateRuns({ limit: 20 })
      setRuns(rows)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn('RecentRunsSection: listTemplateRuns failed', err)
    } finally {
      setLoaded(true)
    }
  }, [])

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

  const handleOpen = (run: TemplateRun) => {
    navigate(`${analystBase}/template-runs/${run.id}`)
  }

  // Derived: any unread/running indicator for the section header. Cheap
  // hint — strictly UI.
  const headerCount = useMemo(() => runs.length, [runs])

  return (
    <div
      className="cla-recent-runs-section"
      data-testid="recent-runs-section"
    >
      <div className="cla-anomalies-header">
        <span>Recent runs</span>
        {headerCount > 0 ? (
          <span
            className="cla-anomalies-count"
            data-testid="recent-runs-count"
            // The recent-runs counter is informational, not a "you have
            // unread"-style accent — render with the neutral hairline tone.
            style={{ background: 'var(--surface-3)', color: 'var(--ink)' }}
          >
            {headerCount}
          </span>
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
            return (
              <li
                key={run.id}
                className="cla-anomalies-row cla-anomalies-row--info"
                data-testid={`recent-run-${run.id}`}
                data-status={run.status}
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
