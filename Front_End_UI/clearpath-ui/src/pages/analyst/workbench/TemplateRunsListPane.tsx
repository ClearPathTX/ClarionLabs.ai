/**
 * TemplateRunsListPane — right pane variant of the workbench when no
 * ?run_id= is set. Shows the full run history for the selected template.
 *
 * Refactored body of the old standalone TemplateRunsPage. Differences:
 *   - No page chrome (GlobalNav, back button); the workbench shell carries
 *     navigation.
 *   - Row click + Enter/Space calls onSelectRun(id) instead of navigating
 *     to /template-runs/:id, so the right pane swaps in-place via ?run_id=.
 *   - `bumpToken` from the shell forces a re-fetch when an action on
 *     another pane updates server state (e.g. a Run-now success bumps it
 *     so the new run appears at the top of the list).
 */
import { useEffect, useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import templatesApi, {
  type Template,
  type TemplateRun,
  type TemplateSchedule,
} from '../../../services/templatesApi'
import { authApi } from '../../../services/authApi'
import {
  describeSchedule,
  formatRelativeAgo,
  statusTone,
} from '../templateStatus'


function resolveUserTz(): string {
  try {
    return authApi.getUser()?.timezone || 'America/New_York'
  } catch {
    return 'America/New_York'
  }
}


function formatScheduled(iso: string, tz: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (!Number.isFinite(d.getTime())) return iso
  try {
    return new Intl.DateTimeFormat('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
      timeZone: tz,
    }).format(d)
  } catch {
    return d.toLocaleString()
  }
}


export interface TemplateRunsListPaneProps {
  templateId: number
  onSelectRun: (runId: number) => void
  /** Bumped by the shell on Run-now success so the new run appears at the
   *  top of the list without a manual refresh. */
  refreshToken?: number
}


export function TemplateRunsListPane({
  templateId,
  onSelectRun,
  refreshToken,
}: TemplateRunsListPaneProps) {
  const [template, setTemplate] = useState<Template | null>(null)
  const [runs, setRuns] = useState<TemplateRun[]>([])
  const [schedules, setSchedules] = useState<TemplateSchedule[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pageLimit, setPageLimit] = useState(50)
  const userTz = resolveUserTz()

  useEffect(() => {
    if (!Number.isFinite(templateId)) {
      setError('Invalid template id')
      setLoaded(true)
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const [tpl, rs, sch] = await Promise.all([
          templatesApi.getTemplate(templateId),
          templatesApi.listTemplateRuns({ templateId, limit: pageLimit }),
          templatesApi
            .listSchedules(templateId)
            .catch(() => [] as TemplateSchedule[]),
        ])
        if (cancelled) return
        setTemplate(tpl)
        setRuns(rs)
        setSchedules(sch)
        setError(null)
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : 'Failed to load runs.',
          )
        }
      } finally {
        if (!cancelled) setLoaded(true)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [templateId, pageLimit, refreshToken])

  const scheduleById = useMemo(() => {
    const m = new Map<number, TemplateSchedule>()
    for (const s of schedules) m.set(s.id, s)
    return m
  }, [schedules])

  if (!Number.isFinite(templateId)) {
    return (
      <div className="cla-tpl-runs-page" data-testid="template-runs-list-pane">
        <div className="cla-templates-detail-error" role="alert">
          Invalid template id
        </div>
      </div>
    )
  }

  return (
    <div className="cla-tpl-runs-page" data-testid="template-runs-list-pane">
      <div className="cla-tpl-runs-page-head">
        <h2 className="cla-tpl-runs-page-title">
          Run history{template ? ` — ${template.name}` : ''}
        </h2>
      </div>

      {!loaded ? (
        <div className="cla-tpl-runs-page-loading">
          <Loader2 size={14} className="cla-spin" aria-hidden="true" />{' '}
          Loading runs…
        </div>
      ) : error ? (
        <div role="alert" className="cla-templates-detail-error">
          {error}
        </div>
      ) : runs.length === 0 ? (
        <div
          className="cla-tpl-runs-page-empty"
          data-testid="template-runs-page-empty"
        >
          <p className="cla-tpl-runs-page-empty-headline">
            This template hasn&apos;t run yet.
          </p>
          <p className="cla-tpl-runs-page-empty-hint">
            Add a schedule or hit <strong>Run now</strong> on the template
            details to the left.
          </p>
        </div>
      ) : (
        <>
          <ul className="cla-tpl-runs-page-list" role="list">
            {runs.map((r) => {
              const tone = statusTone(r.status)
              const sched
                = r.schedule_id != null
                  ? scheduleById.get(r.schedule_id) ?? null
                  : null
              const triggeredBy = sched
                ? describeSchedule(sched)
                : r.schedule_id != null
                  ? `Schedule #${r.schedule_id}`
                  : 'Manual run'
              return (
                <li
                  key={r.id}
                  className="cla-tpl-runs-page-row"
                  role="button"
                  tabIndex={0}
                  onClick={() => onSelectRun(r.id)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      onSelectRun(r.id)
                    }
                  }}
                  data-testid={`template-runs-page-row-${r.id}`}
                >
                  <span
                    className="cla-pill-status cla-tpl-runs-page-row-pill"
                    data-tone={tone.tone}
                  >
                    {tone.label}
                  </span>
                  <div className="cla-tpl-runs-page-row-body">
                    <div className="cla-tpl-runs-page-row-time">
                      {formatScheduled(r.scheduled_at, userTz)}
                    </div>
                    <div className="cla-tpl-runs-page-row-meta">
                      Triggered by: {triggeredBy}
                      {r.finished_at ? (
                        <>
                          {' · '}
                          Finished {formatRelativeAgo(r.finished_at)}
                        </>
                      ) : null}
                    </div>
                    {r.error_message ? (
                      <div
                        className="cla-tpl-runs-page-row-err"
                        title={r.error_message}
                      >
                        {r.error_message}
                      </div>
                    ) : null}
                  </div>
                </li>
              )
            })}
          </ul>
          {runs.length >= pageLimit && pageLimit < 100 ? (
            <div className="cla-tpl-runs-page-loadmore">
              <button
                type="button"
                className="cla-actbtn"
                onClick={() => setPageLimit(100)}
                data-testid="template-runs-page-loadmore"
              >
                Load more
              </button>
            </div>
          ) : null}
        </>
      )}
    </div>
  )
}

export default TemplateRunsListPane
