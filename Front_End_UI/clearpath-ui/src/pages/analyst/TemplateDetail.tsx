/**
 * TemplateDetail — Phase 7 Track B1.
 *
 * Per-template surface at `/analyst/templates/:id` (and the SaaS twin). Reads
 * the stored seed message, default params, and source pointers; the user's
 * primary actions are:
 *
 *   1. **Run now** — POSTs `templatesApi.runTemplateNow(id)` to enqueue a
 *      template-run, then polls `templatesApi.getTemplateRun(runId)` every
 *      `RUN_POLL_INTERVAL_MS` until the worker reports a terminal state. On
 *      success / `empty`, navigate the user into AnalystV3 with the
 *      `context_template_run_id` query param so the Phase 7 Track A2 substrate
 *      grounds the seeded turn in the stored result blocks. On `failed`, we
 *      surface the worker's `error_message` inline (red banner) — no toast,
 *      because the user is staring at the page and we don't want to lose the
 *      detail.
 *   2. **Edit name / description / seed** — patch via
 *      `templatesApi.updateTemplate`. Implemented as inline editable fields
 *      to keep the surface composed; no separate modal.
 *   3. **Archive** — `templatesApi.archiveTemplate`. Hard remove from sidebar.
 *
 * The schedule list that lives below "Run now" is intentionally a **slot
 * placeholder** in this PR — Track B2 owns the `<ScheduleList>` component and
 * its CRUD modal. We render a labeled `<section>` with a TODO marker so B2's
 * patch is a single import + replacement (zero-conflict merge).
 *
 * Run-now polling cadence:
 *   - 2000ms (matches the `RUN_POLL_INTERVAL_MS` constant the plan calls
 *     out). The backend worker typically lands inside one cycle for cached
 *     runs; for cold runs the user sees a "Running…" spinner with the
 *     elapsed seconds counter so the surface never feels stuck.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  Loader2,
  Play,
  AlertCircle,
  Edit2,
  Check,
  X,
  Archive,
} from 'lucide-react'
import { useNavigate, useParams, useLocation } from 'react-router-dom'
import templatesApi, {
  type Template,
  type TemplateRun,
  type TemplateRunStatus,
  type DateRangePreset,
} from '../../services/templatesApi'
import { GlobalNav } from '../../components/navigation/GlobalNav'
import { useToast, ToastProvider } from '../../components/ui/Toast'
import '../../styles/analyst-v3.css'

const RUN_POLL_INTERVAL_MS = 2000

const DATE_RANGE_LABELS: Record<DateRangePreset, string> = {
  last_7_days: 'Last 7 days',
  last_14_days: 'Last 14 days',
  last_30_days: 'Last 30 days',
  this_month: 'This month',
  last_month: 'Last month',
  this_quarter: 'This quarter',
  custom: 'Custom range',
}

interface RunState {
  status: TemplateRunStatus | 'idle'
  runId?: number
  error?: string
  startedAt?: number
}

function TemplateDetailSurface() {
  const navigate = useNavigate()
  const location = useLocation()
  const params = useParams()
  const toast = useToast()
  const idStr = params.id ?? params.templateId ?? ''
  const id = Number(idStr)

  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const [template, setTemplate] = useState<Template | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [run, setRun] = useState<RunState>({ status: 'idle' })

  // Inline edit state — driven from the loaded template, but only persists
  // on Save click.
  const [editing, setEditing] = useState(false)
  const [editName, setEditName] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editSeed, setEditSeed] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)

  const pollHandle = useRef<number | null>(null)

  // ── Load the template ───────────────────────────────────────────────
  useEffect(() => {
    if (!Number.isFinite(id)) {
      setLoadError('Invalid template id')
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const t = await templatesApi.getTemplate(id)
        if (cancelled) return
        setTemplate(t)
        setEditName(t.name)
        setEditDescription(t.description ?? '')
        setEditSeed(t.seed_message)
      } catch (err) {
        if (!cancelled) {
          setLoadError(
            err instanceof Error ? err.message : 'Failed to load template'
          )
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [id])

  // ── Cleanup any in-flight poll on unmount / template change ────────
  useEffect(() => {
    return () => {
      if (pollHandle.current != null) {
        window.clearTimeout(pollHandle.current)
        pollHandle.current = null
      }
    }
  }, [id])

  const stopPolling = useCallback(() => {
    if (pollHandle.current != null) {
      window.clearTimeout(pollHandle.current)
      pollHandle.current = null
    }
  }, [])

  const pollRun = useCallback(
    async (runId: number) => {
      try {
        const tr: TemplateRun = await templatesApi.getTemplateRun(runId)
        if (tr.status === 'queued' || tr.status === 'running') {
          setRun((prev) => ({
            ...prev,
            status: tr.status,
            runId,
          }))
          pollHandle.current = window.setTimeout(() => {
            void pollRun(runId)
          }, RUN_POLL_INTERVAL_MS)
          return
        }
        // Terminal state — clear the poller and react to the result.
        stopPolling()
        setRun({ status: tr.status, runId })
        if (tr.status === 'succeeded' || tr.status === 'empty') {
          navigate(`${analystPath}?context_template_run_id=${runId}`)
        } else if (tr.status === 'failed') {
          // Inline banner stays mounted on the detail surface; the toast is
          // a secondary nudge for users who navigated away and back.
          toast.error(
            tr.error_message ?? 'Template run failed. Try again or edit the seed.'
          )
        }
      } catch (err) {
        stopPolling()
        setRun({
          status: 'failed',
          runId,
          error:
            err instanceof Error
              ? err.message
              : 'Lost connection to the template-run worker.',
        })
      }
    },
    [analystPath, navigate, stopPolling, toast]
  )

  const handleRunNow = useCallback(async () => {
    if (template == null) return
    setRun({ status: 'queued', startedAt: Date.now() })
    try {
      const resp = await templatesApi.runTemplateNow(template.id)
      setRun({
        status: resp.status,
        runId: resp.run_id,
        startedAt: Date.now(),
      })
      // Kick off the poll loop. We re-use the same handle so any prior poll
      // is replaced cleanly.
      stopPolling()
      pollHandle.current = window.setTimeout(() => {
        void pollRun(resp.run_id)
      }, RUN_POLL_INTERVAL_MS)
    } catch (err) {
      setRun({
        status: 'failed',
        error: err instanceof Error ? err.message : 'Failed to enqueue run.',
      })
    }
  }, [template, pollRun, stopPolling])

  const handleSaveEdit = useCallback(async () => {
    if (template == null) return
    setSavingEdit(true)
    try {
      const updated = await templatesApi.updateTemplate(template.id, {
        name: editName.trim() || template.name,
        description: editDescription.trim() ? editDescription.trim() : null,
        seed_message: editSeed.trim() || template.seed_message,
      })
      setTemplate(updated)
      setEditing(false)
      toast.success('Template updated.')
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Failed to save template changes.'
      )
    } finally {
      setSavingEdit(false)
    }
  }, [template, editName, editDescription, editSeed, toast])

  const handleArchive = useCallback(async () => {
    if (template == null) return
    if (!window.confirm('Archive this template? It will disappear from the sidebar.')) {
      return
    }
    try {
      await templatesApi.archiveTemplate(template.id)
      toast.success('Template archived.')
      navigate(`${analystPath}/templates`)
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Failed to archive template.'
      )
    }
  }, [template, navigate, analystPath, toast])

  const isRunning = run.status === 'queued' || run.status === 'running'

  const elapsedLabel = useMemo(() => {
    if (!isRunning || run.startedAt == null) return null
    const seconds = Math.max(0, Math.round((Date.now() - run.startedAt) / 1000))
    return `${seconds}s`
  }, [isRunning, run.startedAt])

  // Re-render every second while a run is in-flight so the elapsed timer
  // stays fresh. Cheap — only mounts during a run.
  const [, forceTick] = useState(0)
  useEffect(() => {
    if (!isRunning) return
    const id = window.setInterval(() => forceTick((n) => n + 1), 1000)
    return () => window.clearInterval(id)
  }, [isRunning])

  if (loadError) {
    return (
      <div className="cla cla-cp mc-shell">
        <GlobalNav module={{ title: 'AI Analyst — Template' }} />
        <div className="cla-templates-detail" data-testid="template-detail">
          <div className="cla-templates-detail-error">
            <AlertCircle size={14} aria-hidden="true" />
            <span>{loadError}</span>
            <button
              type="button"
              className="cla-actbtn"
              onClick={() => navigate(`${analystPath}/templates`)}
            >
              Back to templates
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (template == null) {
    return (
      <div className="cla cla-cp mc-shell">
        <GlobalNav module={{ title: 'AI Analyst — Template' }} />
        <div className="cla-templates-detail" data-testid="template-detail-loading">
          <div className="cla-templates-detail-loading">
            <Loader2 size={14} className="cla-templates-spin" /> Loading template…
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="cla cla-cp mc-shell">
      <GlobalNav module={{ title: 'AI Analyst — Template' }} />
      <div className="cla-templates-detail" data-testid="template-detail">
        <div className="cla-templates-detail-head">
          <button
            type="button"
            className="cla-actbtn"
            onClick={() => navigate(`${analystPath}/templates`)}
          >
            <ArrowLeft size={12} /> Templates
          </button>
          <div style={{ flex: 1 }} />
          {!editing ? (
            <>
              <button
                type="button"
                className="cla-actbtn"
                onClick={() => setEditing(true)}
                data-testid="template-edit-btn"
              >
                <Edit2 size={12} /> Edit
              </button>
              <button
                type="button"
                className="cla-actbtn"
                onClick={handleArchive}
                data-testid="template-archive-btn"
              >
                <Archive size={12} /> Archive
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="cla-actbtn"
                onClick={() => {
                  setEditing(false)
                  setEditName(template.name)
                  setEditDescription(template.description ?? '')
                  setEditSeed(template.seed_message)
                }}
                disabled={savingEdit}
              >
                <X size={12} /> Cancel
              </button>
              <button
                type="button"
                className="cla-actbtn cla-actbtn-primary"
                onClick={handleSaveEdit}
                disabled={savingEdit || !editName.trim() || !editSeed.trim()}
                data-testid="template-save-btn"
              >
                <Check size={12} /> {savingEdit ? 'Saving…' : 'Save'}
              </button>
            </>
          )}
        </div>

        <div className="cla-templates-detail-body">
          <div className="cla-templates-detail-name">
            {editing ? (
              <input
                type="text"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                className="cla-templates-detail-name-input"
                aria-label="Template name"
                data-testid="template-name-input"
              />
            ) : (
              <h1 data-testid="template-name">{template.name}</h1>
            )}
          </div>

          <div className="cla-templates-detail-section">
            <div className="cla-templates-detail-label">Description</div>
            {editing ? (
              <textarea
                value={editDescription}
                onChange={(e) => setEditDescription(e.target.value)}
                rows={2}
                className="cla-templates-detail-textarea"
                placeholder="Optional description"
                aria-label="Template description"
                data-testid="template-description-input"
              />
            ) : template.description ? (
              <p data-testid="template-description">{template.description}</p>
            ) : (
              <p className="cla-templates-detail-muted">No description</p>
            )}
          </div>

          <div className="cla-templates-detail-section">
            <div className="cla-templates-detail-label">Seed message</div>
            {editing ? (
              <textarea
                value={editSeed}
                onChange={(e) => setEditSeed(e.target.value)}
                rows={4}
                className="cla-templates-detail-textarea"
                aria-label="Template seed message"
                data-testid="template-seed-input"
              />
            ) : (
              <pre
                className="cla-templates-detail-seed"
                data-testid="template-seed"
              >
                {template.seed_message}
              </pre>
            )}
          </div>

          <div className="cla-templates-detail-section cla-templates-detail-meta">
            <div>
              <div className="cla-templates-detail-label">Date range</div>
              <p data-testid="template-date-range">
                {template.default_params?.date_range
                  ? DATE_RANGE_LABELS[
                      template.default_params.date_range as DateRangePreset
                    ] ?? String(template.default_params.date_range)
                  : DATE_RANGE_LABELS.last_7_days}
              </p>
            </div>
            <div>
              <div className="cla-templates-detail-label">Project</div>
              <p>
                {template.project_id != null
                  ? `Project #${template.project_id}`
                  : 'Uncategorized'}
              </p>
            </div>
          </div>

          <div className="cla-templates-detail-runrow">
            <button
              type="button"
              className="cla-actbtn cla-actbtn-primary"
              onClick={handleRunNow}
              disabled={isRunning}
              data-testid="template-run-now-btn"
            >
              {isRunning ? (
                <>
                  <Loader2 size={12} className="cla-templates-spin" /> Running
                  {elapsedLabel ? `… ${elapsedLabel}` : '…'}
                </>
              ) : (
                <>
                  <Play size={12} /> Run now
                </>
              )}
            </button>
            {run.status === 'failed' ? (
              <div
                className="cla-templates-detail-error"
                role="alert"
                data-testid="template-run-error"
              >
                <AlertCircle size={14} aria-hidden="true" />
                <span>{run.error ?? 'Template run failed.'}</span>
              </div>
            ) : null}
          </div>
        </div>

        {/* ===================================================================
            SCHEDULES SLOT — Phase 7 Track B2 owns this section.
            B2's PR replaces the placeholder below with:
                <ScheduleList templateId={template.id} />
            Until then we render a labeled placeholder so users see what's
            coming + the merge surface stays a single import + section
            replacement (no conflict with B1).
            =================================================================== */}
        <section
          className="cla-templates-detail-schedules-slot"
          data-testid="template-schedules-slot"
          aria-label="Schedules"
        >
          {/* TODO(phase7-b2): replace with <ScheduleList templateId={template.id} /> */}
          <div className="cla-templates-detail-label">Schedules</div>
          <p className="cla-templates-detail-muted">
            Schedules — loaded by B2.
          </p>
        </section>
      </div>
    </div>
  )
}

/** Top-level surface — wraps the detail in a ToastProvider so the inline
 *  Save / Archive / Run-error toasts have a host. */
export function TemplateDetail() {
  return (
    <ToastProvider>
      <TemplateDetailSurface />
    </ToastProvider>
  )
}

export default TemplateDetail
