/**
 * TemplateRunDetailPane — right pane variant of the templates workbench
 * when ?run_id=N is set.
 *
 * Refactored body of the old standalone TemplateRunDetail page. Keeps:
 *   - Poll-while-running (2s cadence).
 *   - Prev/next navigation through siblings + ← / → keyboard shortcuts.
 *   - "Triggered by: <schedule>" line resolved from listSchedules.
 *   - Compare-to-previous toggle → 2-col grid + <RunDeltaBanner>.
 *   - BlockDispatcher rendering of stored result_blocks.
 *   - Retry button on failed runs, "Edit template" CTA on empty runs.
 *   - "Continue this thread" AskClarionButton (kind='template_run').
 *
 * Differences vs. the old page:
 *   - No ToastProvider wrapper; the workbench owns one.
 *   - No back-arrow header button; the rail is always visible.
 *   - Prev/next + retry + run-again call onSelectRun(id) callbacks so the
 *     workbench shell can update ?run_id= in the URL — no navigate(...) to a
 *     separate route.
 *   - "Edit template / Tune seed" still navigates (workbench owns selection
 *     but the user is already on this template; we just clear ?run_id and
 *     scroll to the middle pane via onClearRun).
 */
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Edit2,
  GitCompare,
  Loader2,
  RefreshCw,
  RotateCcw,
} from 'lucide-react'
import templatesApi, {
  type Template,
  type TemplateRun,
  type TemplateSchedule,
} from '../../../services/templatesApi'
import { authApi as authService } from '../../../services/authApi'
import {
  AskClarionButton,
  type AskClarionContext,
} from '../../../components/clarion/AskClarionButton'
import { BlockDispatcher } from '../blocks/BlockDispatcher'
import type { AnalystBlock } from '../../../types/analystBlocks'
import { useToast } from '../../../components/ui/Toast'
import { describeSchedule, statusTone } from '../templateStatus'
import { RunDeltaBanner } from '../RunDeltaBanner'


function resolveUserTz(): string {
  try {
    const user = authService.getUser()
    return user?.timezone || 'America/New_York'
  } catch {
    return 'America/New_York'
  }
}


function formatScheduled(iso: string, tz: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (!Number.isFinite(d.getTime())) return iso
  try {
    const fmt = new Intl.DateTimeFormat('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
      timeZone: tz,
    })
    return `${fmt.format(d)} (${tz})`
  } catch {
    return `${d.toLocaleString()} (${tz})`
  }
}


/**
 * Best-effort renderer for a single stored block. Falls back to a JSON
 * dump when BlockDispatcher can't recognize the shape, so a block with an
 * unknown type never blanks the pane.
 */
function StoredBlock({ block }: { block: unknown }) {
  const maybeTyped = block as { block_type?: string } | null
  if (
    !maybeTyped
    || typeof maybeTyped !== 'object'
    || !maybeTyped.block_type
  ) {
    return (
      <pre
        className="cla-run-detail-json"
        data-testid="stored-block-json"
      >
        {JSON.stringify(block, null, 2)}
      </pre>
    )
  }
  try {
    return <BlockDispatcher block={block as AnalystBlock} projectId={null} />
  } catch {
    return (
      <pre
        className="cla-run-detail-json"
        data-testid="stored-block-json"
      >
        {JSON.stringify(block, null, 2)}
      </pre>
    )
  }
}


/** Render a run's result body — prose + blocks. Reused by both the
 *  single-column default and the 2-column compare view. */
function RunBody({ run }: { run: TemplateRun }) {
  return (
    <>
      {run.result_text ? (
        <div
          className="cla-run-detail-prose"
          data-testid="run-detail-prose"
        >
          {run.result_text}
        </div>
      ) : null}

      {Array.isArray(run.result_blocks) && run.result_blocks.length > 0 ? (
        <div
          className="cla-run-detail-blocks"
          data-testid="run-detail-blocks"
        >
          {run.result_blocks.map((b, idx) => (
            <StoredBlock key={idx} block={b} />
          ))}
        </div>
      ) : null}

      {run.status === 'empty'
        && (!run.result_blocks || run.result_blocks.length === 0) ? (
        <div className="cla-anomalies-empty">
          This run completed but produced no data — try a different
          date range.
        </div>
      ) : null}
    </>
  )
}


export interface TemplateRunDetailPaneProps {
  runId: number
  /** Called when the user navigates to a sibling run (prev / next, retry,
   *  re-run). The shell updates ?run_id= which re-keys this pane. */
  onSelectRun: (runId: number) => void
  /** Called when the user hits "Edit template / Tune seed" on an empty run
   *  — clears ?run_id= so the middle pane is visible (esp. on narrow). */
  onEditTemplate: () => void
}


export function TemplateRunDetailPane({
  runId,
  onSelectRun,
  onEditTemplate,
}: TemplateRunDetailPaneProps) {
  const toast = useToast()
  const [run, setRun] = useState<TemplateRun | null>(null)
  const [template, setTemplate] = useState<Template | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [siblings, setSiblings] = useState<TemplateRun[]>([])
  const [schedules, setSchedules] = useState<TemplateSchedule[]>([])
  const [compareOn, setCompareOn] = useState(false)
  const [previousRun, setPreviousRun] = useState<TemplateRun | null>(null)
  const [previousRunLoading, setPreviousRunLoading] = useState(false)
  const [rerunning, setRerunning] = useState(false)
  const pollHandle = useRef<number | null>(null)
  const userTz = resolveUserTz()

  const fetchRun = useCallback(async () => {
    if (!Number.isFinite(runId) || runId <= 0) {
      setError('Invalid run id.')
      setLoading(false)
      return
    }
    try {
      const r = await templatesApi.getTemplateRun(runId)
      setRun(r)
      setError(null)
      setTemplate((prev) => {
        if (prev && prev.id === r.template_id) return prev
        templatesApi
          .getTemplate(r.template_id)
          .then(setTemplate)
          .catch(() => {
            /* fall back to "Template #<id>" silently */
          })
        templatesApi
          .listSchedules(r.template_id)
          .then(setSchedules)
          .catch(() => {
            /* "Triggered by" gracefully falls back to "Schedule #<id>" */
          })
        templatesApi
          .listTemplateRuns({ templateId: r.template_id, limit: 50 })
          .then(setSiblings)
          .catch(() => {
            /* prev/next arrows stay disabled */
          })
        return prev
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load run.')
    } finally {
      setLoading(false)
    }
  }, [runId])

  useEffect(() => {
    void fetchRun()
  }, [fetchRun])

  useEffect(() => {
    if (!run) return
    if (run.status !== 'running' && run.status !== 'queued') return
    pollHandle.current = window.setInterval(() => {
      void fetchRun()
    }, 2_000)
    return () => {
      if (pollHandle.current != null) {
        window.clearInterval(pollHandle.current)
        pollHandle.current = null
      }
    }
  }, [run, fetchRun])

  useEffect(() => {
    return () => {
      if (pollHandle.current != null) {
        window.clearInterval(pollHandle.current)
        pollHandle.current = null
      }
    }
  }, [])

  const { prevRun, nextRun } = useMemo(() => {
    if (run == null || siblings.length === 0) {
      return {
        prevRun: null as TemplateRun | null,
        nextRun: null as TemplateRun | null,
      }
    }
    const idx = siblings.findIndex((s) => s.id === run.id)
    if (idx === -1) return { prevRun: null, nextRun: null }
    return {
      nextRun: idx > 0 ? siblings[idx - 1] : null,
      prevRun: idx + 1 < siblings.length ? siblings[idx + 1] : null,
    }
  }, [run, siblings])

  const triggeredByLabel = useMemo(() => {
    if (!run) return ''
    if (run.schedule_id == null) return 'Manual run'
    const s = schedules.find((sch) => sch.id === run.schedule_id)
    if (s) return describeSchedule(s)
    return `Schedule #${run.schedule_id}`
  }, [run, schedules])

  // Load the previous run's payload when the compare toggle is enabled.
  useEffect(() => {
    if (!compareOn || !prevRun) {
      setPreviousRun(null)
      return
    }
    let cancelled = false
    setPreviousRunLoading(true)
    void (async () => {
      try {
        const full = await templatesApi.getTemplateRun(prevRun.id)
        if (!cancelled) setPreviousRun(full)
      } catch {
        if (!cancelled) setPreviousRun(null)
      } finally {
        if (!cancelled) setPreviousRunLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [compareOn, prevRun])

  // Keyboard shortcuts: ← / → cycle siblings.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const tag = target?.tagName?.toUpperCase()
      if (
        tag === 'INPUT'
        || tag === 'TEXTAREA'
        || target?.isContentEditable
      ) {
        return
      }
      if (e.key === 'ArrowLeft' && prevRun) {
        onSelectRun(prevRun.id)
      } else if (e.key === 'ArrowRight' && nextRun) {
        onSelectRun(nextRun.id)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [prevRun, nextRun, onSelectRun])

  const handleRunAgain = useCallback(async () => {
    if (!run) return
    setRerunning(true)
    try {
      const resp = await templatesApi.runTemplateNow(run.template_id)
      toast.success('Re-running…')
      onSelectRun(resp.run_id)
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Failed to enqueue run.',
      )
    } finally {
      setRerunning(false)
    }
  }, [run, onSelectRun, toast])

  const tone = run ? statusTone(run.status) : null
  const templateName
    = template?.name ?? (run ? `Template #${run.template_id}` : '…')

  const seedQuestion = run?.seed_question ?? ''
  const askContext: AskClarionContext | null = run
    ? {
        kind: 'template_run',
        templateRunId: run.id,
        seed: seedQuestion,
      }
    : null

  const compareDisabled = prevRun == null

  return (
    <div className="cla-run-detail" data-testid="template-run-detail">
      <header className="cla-run-detail-header">
        <div className="cla-run-detail-prevnext">
          <button
            type="button"
            className="cla-iconbtn"
            onClick={() => prevRun && onSelectRun(prevRun.id)}
            disabled={!prevRun}
            aria-label="Previous run"
            title={prevRun ? 'Previous run (←)' : 'No older run'}
            data-testid="run-detail-prev"
          >
            <ChevronLeft size={14} />
          </button>
          <button
            type="button"
            className="cla-iconbtn"
            onClick={() => nextRun && onSelectRun(nextRun.id)}
            disabled={!nextRun}
            aria-label="Next run"
            title={nextRun ? 'Next run (→)' : 'No newer run'}
            data-testid="run-detail-next"
          >
            <ChevronRight size={14} />
          </button>
        </div>
        <div className="cla-run-detail-titles">
          <h1 className="cla-run-detail-title">{templateName}</h1>
          <div className="cla-run-detail-subtitle">
            {run ? (
              <>
                <span>
                  Scheduled {formatScheduled(run.scheduled_at, userTz)}
                </span>
                {tone ? (
                  <span
                    className="cla-pill-status"
                    data-tone={tone.tone}
                    data-testid="run-detail-status"
                    style={{ marginLeft: 8 }}
                  >
                    {tone.label}
                  </span>
                ) : null}
                <span className="cla-run-detail-trigger">
                  · Triggered by: {triggeredByLabel}
                </span>
              </>
            ) : (
              <span>Loading…</span>
            )}
          </div>
        </div>
        {run ? (
          <div className="cla-run-detail-cta">
            <button
              type="button"
              className="cla-actbtn"
              onClick={() => setCompareOn((v) => !v)}
              disabled={compareDisabled}
              title={
                compareDisabled
                  ? 'No previous run to compare'
                  : compareOn
                    ? 'Hide comparison'
                    : 'Compare to previous run'
              }
              data-testid="run-detail-compare-toggle"
              aria-pressed={compareOn}
            >
              <GitCompare size={12} />{' '}
              {compareOn ? 'Hide compare' : 'Compare to previous'}
            </button>
            <button
              type="button"
              className="cla-actbtn"
              onClick={handleRunAgain}
              disabled={rerunning}
              data-testid="run-detail-run-again"
            >
              <RefreshCw size={12} />{' '}
              {rerunning ? 'Running…' : 'Run again'}
            </button>
            {askContext ? (
              <AskClarionButton
                context={askContext}
                variant="primary"
                label="Continue this thread"
              />
            ) : null}
          </div>
        ) : null}
      </header>

      {run ? (
        <details
          className="cla-run-detail-seed"
          data-testid="run-detail-seed-disclosure"
        >
          <summary>Seed question</summary>
          <p className="cla-run-detail-seed-body">{run.seed_question}</p>
        </details>
      ) : null}

      {loading && !run ? (
        <div
          className="cla-run-detail-loading"
          data-testid="run-detail-loading"
        >
          <Loader2 size={16} className="cla-spin" aria-hidden="true" />
          <span>Loading run…</span>
        </div>
      ) : null}

      {error ? (
        <div
          role="alert"
          className="cla-run-detail-error"
          data-testid="run-detail-error"
        >
          {error}
        </div>
      ) : null}

      {run && (run.status === 'running' || run.status === 'queued') ? (
        <div
          className="cla-run-detail-running"
          data-testid="run-detail-running"
        >
          <Loader2 size={14} className="cla-spin" aria-hidden="true" />
          <span>Run in progress…</span>
        </div>
      ) : null}

      {run && run.status === 'failed' ? (
        <div
          role="alert"
          className="cla-run-detail-failed"
          data-testid="run-detail-failed"
        >
          <div className="cla-run-detail-failed-head">
            <strong>This run failed.</strong>
            <button
              type="button"
              className="cla-actbtn"
              onClick={handleRunAgain}
              disabled={rerunning}
              data-testid="run-detail-retry"
            >
              <RotateCcw size={12} />{' '}
              {rerunning ? 'Retrying…' : 'Retry'}
            </button>
          </div>
          {run.error_message ? (
            <pre
              className="cla-run-detail-failed-msg"
              data-testid="run-detail-failed-msg"
            >
              {run.error_message}
            </pre>
          ) : null}
        </div>
      ) : null}

      {run
        && run.status === 'empty'
        && (!run.result_blocks || run.result_blocks.length === 0) ? (
        <div className="cla-run-detail-empty-cta">
          <button
            type="button"
            className="cla-actbtn"
            onClick={onEditTemplate}
            data-testid="run-detail-tune-seed"
          >
            <Edit2 size={12} /> Edit template / Tune seed
          </button>
        </div>
      ) : null}

      {run && (run.status === 'succeeded' || run.status === 'empty') ? (
        <div className="cla-run-detail-body">
          {compareOn && previousRun ? (
            <RunDeltaBanner
              currentRun={run}
              previousRun={previousRun}
            />
          ) : null}

          {compareOn ? (
            <div
              className="cla-run-detail-compare"
              data-testid="run-detail-compare-grid"
            >
              <div className="cla-run-detail-compare-col">
                <div className="cla-run-detail-compare-head">
                  Current — {formatScheduled(run.scheduled_at, userTz)}
                </div>
                <RunBody run={run} />
              </div>
              <div className="cla-run-detail-compare-col">
                <div className="cla-run-detail-compare-head">
                  Previous —{' '}
                  {previousRun
                    ? formatScheduled(previousRun.scheduled_at, userTz)
                    : '—'}
                </div>
                {previousRunLoading ? (
                  <div className="cla-run-detail-loading">
                    <Loader2 size={14} className="cla-spin" /> Loading previous…
                  </div>
                ) : previousRun ? (
                  <RunBody run={previousRun} />
                ) : (
                  <div className="cla-anomalies-empty">
                    Previous run unavailable.
                  </div>
                )}
              </div>
            </div>
          ) : (
            <RunBody run={run} />
          )}
        </div>
      ) : null}
    </div>
  )
}

export default TemplateRunDetailPane
