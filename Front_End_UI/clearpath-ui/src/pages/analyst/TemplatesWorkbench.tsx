/**
 * TemplatesWorkbench — Phase D shell.
 *
 * Three-pane workbench at /analyst/templates (and /saas/analyst/templates).
 * State drives off URL params:
 *
 *   ?template_id=N  → middle pane shows that template, right pane shows
 *                     its runs list
 *   ?template_id=N&run_id=M  → right pane shows single-run detail
 *
 * Old standalone routes /analyst/templates/:id and /analyst/template-runs/:id
 * redirect into this shell so existing bookmarks / sidebar links /
 * notification deep-links keep working.
 *
 * Mounts a single ToastProvider; the pane components consume `useToast`.
 *
 * Pane state (editing, compareOn, in-flight polls) lives inside each pane.
 * Keying the panes by their primary id (`<TemplateDetailPane key={templateId}/>`,
 * `<TemplateRunDetailPane key={runId}/>`) gets free reset on selection
 * change.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  ClipboardList,
  History,
  Sparkles,
} from 'lucide-react'
import {
  useLocation,
  useNavigate,
  useSearchParams,
} from 'react-router-dom'
import templatesApi, {
  type TemplateSummary,
} from '../../services/templatesApi'
import { projectsApi, type Project } from '../../services/projectsApi'
import { GlobalNav } from '../../components/navigation/GlobalNav'
import { ToastProvider } from '../../components/ui/Toast'
import { TemplateListRail } from './workbench/TemplateListRail'
import { TemplateDetailPane } from './workbench/TemplateDetailPane'
import { TemplateRunDetailPane } from './workbench/TemplateRunDetailPane'
import { TemplateRunsListPane } from './workbench/TemplateRunsListPane'
import { WorkbenchEmptyState } from './workbench/WorkbenchEmptyState'
import '../../styles/analyst-v3.css'


function TemplatesWorkbenchSurface() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()

  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const templateIdParam = searchParams.get('template_id')
  const runIdParam = searchParams.get('run_id')
  const templateId
    = templateIdParam != null && templateIdParam !== ''
      ? Number(templateIdParam)
      : null
  const runId
    = runIdParam != null && runIdParam !== '' ? Number(runIdParam) : null

  const [summaries, setSummaries] = useState<TemplateSummary[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [loaded, setLoaded] = useState(false)
  /** Bumped after pane actions that change server state so the rail (and
   *  the runs list pane, when mounted) re-fetches. */
  const [summaryToken, setSummaryToken] = useState(0)
  /** True once we've validated the URL-borne template_id against the
   *  initial summary load. After that, the URL is the source of truth
   *  and we don't drop template_ids on every re-fetch (which would race
   *  with optimistic updates like Duplicate selecting a freshly-created
   *  template before the next summary fetch resolves). */
  const [stalenessChecked, setStalenessChecked] = useState(false)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const [sums, projs] = await Promise.all([
          templatesApi.listTemplateSummary(),
          projectsApi.list(),
        ])
        if (cancelled) return
        setSummaries(sums)
        setProjects(projs)
      } catch {
        /* rail surfaces the empty state if the summary call fails. */
      } finally {
        if (!cancelled) setLoaded(true)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [summaryToken])

  const bumpSummary = useCallback(() => {
    setSummaryToken((n) => n + 1)
  }, [])

  // One-shot sanity check on the *initial* summary load. If the URL holds
  // a template_id that doesn't exist (e.g. archived in another tab,
  // typo'd URL), drop the params silently — the panes' empty states
  // cover it. We deliberately don't re-run this on subsequent summary
  // refreshes because optimistic flows (Duplicate, Run-now → new run)
  // set the URL *before* the next summary fetch resolves; running the
  // check then would race the new id out of the URL.
  useEffect(() => {
    if (!loaded || stalenessChecked) return
    setStalenessChecked(true)
    if (templateId == null) return
    const known = summaries.some((s) => s.template_id === templateId)
    if (!known) {
      const next = new URLSearchParams(searchParams)
      next.delete('template_id')
      next.delete('run_id')
      setSearchParams(next, { replace: true })
    }
  }, [
    loaded,
    stalenessChecked,
    summaries,
    templateId,
    searchParams,
    setSearchParams,
  ])

  const handleSelectTemplate = useCallback(
    (id: number) => {
      const next = new URLSearchParams(searchParams)
      next.set('template_id', String(id))
      next.delete('run_id')
      setSearchParams(next)
    },
    [searchParams, setSearchParams],
  )

  const handleSelectRun = useCallback(
    (id: number) => {
      const next = new URLSearchParams(searchParams)
      if (templateId != null) {
        next.set('template_id', String(templateId))
      }
      next.set('run_id', String(id))
      setSearchParams(next)
    },
    [searchParams, setSearchParams, templateId],
  )

  const handleClearRun = useCallback(() => {
    const next = new URLSearchParams(searchParams)
    next.delete('run_id')
    setSearchParams(next)
  }, [searchParams, setSearchParams])

  const handleTemplateArchived = useCallback(() => {
    const next = new URLSearchParams(searchParams)
    next.delete('template_id')
    next.delete('run_id')
    setSearchParams(next)
    bumpSummary()
  }, [searchParams, setSearchParams, bumpSummary])

  const handleTemplateDuplicated = useCallback(
    (newId: number) => {
      const next = new URLSearchParams(searchParams)
      next.set('template_id', String(newId))
      next.delete('run_id')
      setSearchParams(next)
      bumpSummary()
    },
    [searchParams, setSearchParams, bumpSummary],
  )

  const handleRunCompleted = useCallback(
    (newRunId: number) => {
      // Detail pane just finished a run-now; swap the right pane to the
      // new run and refresh the rail so "Last run" pills update.
      const next = new URLSearchParams(searchParams)
      next.set('run_id', String(newRunId))
      setSearchParams(next)
      bumpSummary()
    },
    [searchParams, setSearchParams, bumpSummary],
  )

  const selectedSummary = useMemo(() => {
    if (templateId == null) return null
    return summaries.find((s) => s.template_id === templateId) ?? null
  }, [summaries, templateId])

  return (
    <div className="cla cla-cp mc-shell">
      <GlobalNav module={{ title: 'AI Analyst — Templates' }} />
      <div className="cla-workbench" data-testid="templates-workbench">
        <div className="cla-workbench-head">
          <button
            type="button"
            className="cla-actbtn"
            onClick={() => navigate(analystPath)}
            data-testid="workbench-back"
          >
            <ArrowLeft size={12} /> Back to Analyst
          </button>
          <h1 className="cla-workbench-title">Templates</h1>
          {selectedSummary ? (
            <span
              className="cla-workbench-subtitle"
              data-testid="workbench-subtitle"
            >
              · {selectedSummary.name}
            </span>
          ) : null}
        </div>

        <div className="cla-workbench-grid">
          <TemplateListRail
            summaries={summaries}
            projects={projects}
            selectedTemplateId={templateId}
            onSelect={handleSelectTemplate}
            loading={!loaded}
            analystPath={analystPath}
            onOpenAnalyst={() => navigate(analystPath)}
          />

          <section
            className="cla-wb-pane"
            data-testid="workbench-detail-pane"
            aria-label="Template detail"
          >
            {templateId == null ? (
              <WorkbenchEmptyState
                icon={<ClipboardList size={24} aria-hidden="true" />}
                title="Pick a template to get started."
                body={
                  <p>
                    Saved analyses live in the left rail. Select one to
                    edit its seed message, manage schedules, or trigger a
                    run on demand.
                  </p>
                }
              />
            ) : (
              <TemplateDetailPane
                key={templateId}
                templateId={templateId}
                onRunSelected={handleRunCompleted}
                onTemplateDuplicated={handleTemplateDuplicated}
                onTemplateArchived={handleTemplateArchived}
                refreshToken={summaryToken}
              />
            )}
          </section>

          <section
            className="cla-wb-pane"
            data-testid="workbench-right-pane"
            aria-label={runId != null ? 'Run detail' : 'Run history'}
          >
            {templateId == null ? (
              <WorkbenchEmptyState
                muted
                icon={<History size={24} aria-hidden="true" />}
                title="Run history will appear here."
                body={
                  <p>
                    Once you pick a template, this pane fills with the
                    runs it has produced — succeeded, empty, and failed.
                  </p>
                }
              />
            ) : runId != null ? (
              <TemplateRunDetailPane
                key={runId}
                runId={runId}
                onSelectRun={handleSelectRun}
                onEditTemplate={handleClearRun}
              />
            ) : (
              <TemplateRunsListPane
                key={templateId}
                templateId={templateId}
                onSelectRun={handleSelectRun}
                refreshToken={summaryToken}
              />
            )}
          </section>
        </div>

        {loaded && summaries.length === 0 ? (
          // Fallback: when the rail collapses to a <details> on narrow
          // viewports AND the user has zero templates, the middle pane's
          // empty state already covers onboarding. Suppress the
          // "Pick a template" copy in that case by hinting via a wrapper
          // class — handled in CSS via :has() where supported.
          <div
            data-testid="workbench-zero-templates-hint"
            style={{ display: 'none' }}
          >
            <Sparkles aria-hidden="true" />
          </div>
        ) : null}
      </div>
    </div>
  )
}


/** Top-level export. Wraps the surface in a ToastProvider so every pane
 *  shares one toast host. */
export function TemplatesWorkbench() {
  return (
    <ToastProvider>
      <TemplatesWorkbenchSurface />
    </ToastProvider>
  )
}

export default TemplatesWorkbench
