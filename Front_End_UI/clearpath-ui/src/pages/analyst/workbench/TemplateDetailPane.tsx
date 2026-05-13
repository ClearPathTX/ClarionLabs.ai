/**
 * TemplateDetailPane — middle pane of the templates workbench.
 *
 * Refactored body of the old standalone TemplateDetail page. Mounts inside
 * <TemplatesWorkbench> when ?template_id=N is set in the URL. Responsibilities:
 *
 *   1. Load the template + a 14-row run history for the dot strip.
 *   2. Inline edit (name / description / seed) via templatesApi.updateTemplate.
 *   3. Run-now → poll → on terminal status notify the shell (which swaps the
 *      right pane to the new run via onRunSelected). Failed runs surface an
 *      inline banner and a toast; succeeded / empty runs hand off the run id
 *      and clear the local run-state.
 *   4. Duplicate → creates a copy and asks the shell to select it.
 *   5. Archive → deletes (soft) and asks the shell to clear the selection.
 *
 * Differences vs. the old TemplateDetail page:
 *   - No ToastProvider wrapper; the workbench owns one.
 *   - No GlobalNav / page chrome / "Back to templates" button — the
 *     workbench shell carries those.
 *   - On Run-now success the pane no longer navigates to /template-runs/:id;
 *     it calls onRunSelected(runId) and lets the shell update ?run_id=.
 *   - On Duplicate / Archive the pane calls callbacks instead of navigating,
 *     so the rail re-renders and the URL updates without a route change.
 *   - The recent-runs sub-section is unmounted in pane mode because the
 *     right pane is the canonical runs surface. The dot strip stays.
 */
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import {
  AlertCircle,
  Archive,
  Check,
  Copy,
  Edit2,
  Loader2,
  Play,
  X,
} from 'lucide-react'
import templatesApi, {
  type DateRangePreset,
  type Template,
  type TemplateRun,
  type TemplateRunStatus,
} from '../../../services/templatesApi'
import { useToast } from '../../../components/ui/Toast'
import { SchedulesPanel } from '../SchedulesPanel'
import { statusTone } from '../templateStatus'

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


export interface TemplateDetailPaneProps {
  templateId: number
  /** Called when the user kicks off a Run-now AND the run hits a terminal
   *  succeeded / empty status. The shell uses this to set ?run_id= and swap
   *  the right pane to the run-detail view. */
  onRunSelected: (runId: number) => void
  /** Called when the user duplicates this template. The shell uses this to
   *  re-fetch the summary (so the new template shows in the rail) and to
   *  select the new template. */
  onTemplateDuplicated: (newTemplateId: number) => void
  /** Called when the user archives this template. The shell uses this to
   *  re-fetch the summary, clear the URL selection, and return the panes
   *  to their empty state. */
  onTemplateArchived: () => void
  /** Bumped by the shell to force a re-fetch of the template body (e.g.
   *  after another pane action updates server state). */
  refreshToken?: number
}


export function TemplateDetailPane({
  templateId,
  onRunSelected,
  onTemplateDuplicated,
  onTemplateArchived,
  refreshToken,
}: TemplateDetailPaneProps) {
  const toast = useToast()

  const [template, setTemplate] = useState<Template | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [run, setRun] = useState<RunState>({ status: 'idle' })

  const [editing, setEditing] = useState(false)
  const [editName, setEditName] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editSeed, setEditSeed] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)
  const [duplicating, setDuplicating] = useState(false)
  // Bumped when a run completes so the dot strip re-fetches.
  const [runsToken, setRunsToken] = useState(0)
  const [recentRuns, setRecentRuns] = useState<TemplateRun[]>([])

  const pollHandle = useRef<number | null>(null)

  useEffect(() => {
    if (!Number.isFinite(templateId)) {
      setLoadError('Invalid template id')
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const t = await templatesApi.getTemplate(templateId)
        if (cancelled) return
        setTemplate(t)
        setEditName(t.name)
        setEditDescription(t.description ?? '')
        setEditSeed(t.seed_message)
        setLoadError(null)
      } catch (err) {
        if (!cancelled) {
          setLoadError(
            err instanceof Error ? err.message : 'Failed to load template',
          )
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [templateId, refreshToken])

  // Cleanup any in-flight poll on unmount / template change.
  useEffect(() => {
    return () => {
      if (pollHandle.current != null) {
        window.clearTimeout(pollHandle.current)
        pollHandle.current = null
      }
    }
  }, [templateId])

  // Recent runs for the 14-cell dot strip above Run Now.
  useEffect(() => {
    if (!Number.isFinite(templateId)) return
    let cancelled = false
    void (async () => {
      try {
        const rows = await templatesApi.listTemplateRuns({
          templateId,
          limit: 14,
        })
        if (!cancelled) setRecentRuns(rows)
      } catch {
        /* dot strip stays empty on failure */
      }
    })()
    return () => {
      cancelled = true
    }
  }, [templateId, runsToken, refreshToken])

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
          setRun((prev) => ({ ...prev, status: tr.status, runId }))
          pollHandle.current = window.setTimeout(() => {
            void pollRun(runId)
          }, RUN_POLL_INTERVAL_MS)
          return
        }
        // Terminal — clear the poll, refresh dot strip, and hand off.
        stopPolling()
        setRun({ status: tr.status, runId })
        setRunsToken((n) => n + 1)
        if (tr.status === 'succeeded' || tr.status === 'empty') {
          // Let the shell swap the right pane to show the new run.
          onRunSelected(runId)
        } else if (tr.status === 'failed') {
          toast.error(
            tr.error_message
              ?? 'Template run failed. Try again or edit the seed.',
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
    [onRunSelected, stopPolling, toast],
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
      stopPolling()
      pollHandle.current = window.setTimeout(() => {
        void pollRun(resp.run_id)
      }, RUN_POLL_INTERVAL_MS)
    } catch (err) {
      setRun({
        status: 'failed',
        error:
          err instanceof Error ? err.message : 'Failed to enqueue run.',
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
        err instanceof Error
          ? err.message
          : 'Failed to save template changes.',
      )
    } finally {
      setSavingEdit(false)
    }
  }, [template, editName, editDescription, editSeed, toast])

  const handleArchive = useCallback(async () => {
    if (template == null) return
    if (
      !window.confirm(
        'Archive this template? It will disappear from the sidebar.',
      )
    ) {
      return
    }
    try {
      await templatesApi.archiveTemplate(template.id)
      toast.success('Template archived.')
      onTemplateArchived()
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Failed to archive template.',
      )
    }
  }, [template, onTemplateArchived, toast])

  const handleDuplicate = useCallback(async () => {
    if (template == null) return
    setDuplicating(true)
    try {
      const copy = await templatesApi.createTemplate({
        name: `${template.name} (copy)`,
        description: template.description,
        seed_message: template.seed_message,
        system_prompt_addendum: template.system_prompt_addendum,
        default_params: template.default_params,
        frozen_block_kinds: template.frozen_block_kinds,
        project_id: template.project_id,
      })
      toast.success('Template duplicated.')
      onTemplateDuplicated(copy.id)
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Failed to duplicate template.',
      )
    } finally {
      setDuplicating(false)
    }
  }, [template, onTemplateDuplicated, toast])

  const isRunning = run.status === 'queued' || run.status === 'running'

  const elapsedLabel = useMemo(() => {
    if (!isRunning || run.startedAt == null) return null
    const seconds = Math.max(
      0,
      Math.round((Date.now() - run.startedAt) / 1000),
    )
    return `${seconds}s`
  }, [isRunning, run.startedAt])

  // Re-render every second while a run is in-flight so the elapsed timer
  // stays fresh.
  const [, forceTick] = useState(0)
  useEffect(() => {
    if (!isRunning) return
    const tickId = window.setInterval(() => forceTick((n) => n + 1), 1000)
    return () => window.clearInterval(tickId)
  }, [isRunning])

  if (loadError) {
    return (
      <div
        className="cla-templates-detail-error"
        data-testid="template-detail-error"
        role="alert"
      >
        <AlertCircle size={14} aria-hidden="true" />
        <span>{loadError}</span>
      </div>
    )
  }

  if (template == null) {
    return (
      <div
        className="cla-templates-detail-loading"
        data-testid="template-detail-loading"
      >
        <Loader2 size={14} className="cla-templates-spin" /> Loading template…
      </div>
    )
  }

  return (
    <div className="cla-templates-detail" data-testid="template-detail">
      <div className="cla-templates-detail-head">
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
              onClick={handleDuplicate}
              disabled={duplicating}
              data-testid="template-duplicate-btn"
            >
              <Copy size={12} /> {duplicating ? 'Duplicating…' : 'Duplicate'}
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
              disabled={
                savingEdit || !editName.trim() || !editSeed.trim()
              }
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

        {recentRuns.length > 0 ? (
          <div
            className="cla-tpl-dotstrip"
            role="presentation"
            aria-label="Recent run statuses"
            data-testid="template-run-dotstrip"
          >
            {[...recentRuns].reverse().map((r) => {
              const tone = statusTone(r.status)
              return (
                <span
                  key={r.id}
                  className="cla-tpl-dotstrip-dot"
                  data-tone={tone.tone}
                  title={`${new Date(r.scheduled_at).toLocaleString()} — ${tone.label}`}
                />
              )
            })}
            <span className="cla-tpl-dotstrip-label">
              Last {recentRuns.length} runs
            </span>
          </div>
        ) : null}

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
                <Loader2
                  size={12}
                  className="cla-templates-spin"
                />{' '}
                Running{elapsedLabel ? `… ${elapsedLabel}` : '…'}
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

      <section
        className="cla-templates-detail-schedules-slot"
        data-testid="template-schedules-slot"
        aria-label="Schedules"
      >
        <SchedulesPanel templateId={template.id} />
      </section>
    </div>
  )
}

export default TemplateDetailPane
