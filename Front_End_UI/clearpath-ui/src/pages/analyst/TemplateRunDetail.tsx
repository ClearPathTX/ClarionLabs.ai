/**
 * TemplateRunDetail — Phase 7 Track B2.
 *
 * Page route at `/analyst/template-runs/:id`. Renders a stored template
 * run's `result_blocks` read-only and offers a hero "Continue this thread"
 * CTA via <AskClarionButton kind='template_run'/>.
 *
 * Lifecycle:
 *   - Loads the run on mount via `templatesApi.getTemplateRun(id)`.
 *   - For status `running` / `queued`: poll every 2s until terminal.
 *   - For status `succeeded` / `empty`: render `result_text` + iterate
 *     `result_blocks` through <BlockDispatcher>. The dispatcher already
 *     accepts the block JSON shape verbatim (no streaming context needed
 *     for the read-only path), so we plumb the JSON straight in. If a
 *     block fails to render (unknown shape), we fall back to a JSON-tree
 *     dump for that block only — never the whole page.
 *   - For status `failed`: red banner with the error message.
 *
 * The CTA uses the run's stored `seed_question` as the analyst seed, so
 * the follow-up always opens with the original prompt pre-populated.
 */
import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Loader2 } from 'lucide-react'
import templatesApi, {
  type Template,
  type TemplateRun,
  type TemplateRunStatus,
} from '../../services/templatesApi'
import { authApi as authService } from '../../services/authApi'
import { AskClarionButton, type AskClarionContext } from '../../components/clarion/AskClarionButton'
import { BlockDispatcher } from './blocks/BlockDispatcher'
import type { AnalystBlock } from '../../types/analystBlocks'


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


function statusTone(
  status: TemplateRunStatus,
): { label: string; tone: 'good' | 'warn' | 'crit' | 'info' | 'mute' } {
  switch (status) {
    case 'succeeded':
      return { label: 'Succeeded', tone: 'good' }
    case 'empty':
      return { label: 'No data', tone: 'mute' }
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


/**
 * Best-effort renderer for a single stored block. We try the existing
 * BlockDispatcher (it accepts block JSON via the `block` prop); if it
 * throws or returns null for an unknown shape, the surface still has a
 * legible JSON dump so users aren't staring at a blank panel.
 */
function StoredBlock({ block }: { block: unknown }) {
  // Defensive narrowing — anything without a `block_type` can't go through
  // BlockDispatcher's switch, so render the JSON fallback immediately.
  const maybeTyped = block as { block_type?: string } | null
  if (!maybeTyped || typeof maybeTyped !== 'object' || !maybeTyped.block_type) {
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
    return (
      <BlockDispatcher
        block={block as AnalystBlock}
        projectId={null}
      />
    )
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


export function TemplateRunDetail() {
  const { id: idParam } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const runId = Number(idParam)
  const [run, setRun] = useState<TemplateRun | null>(null)
  const [template, setTemplate] = useState<Template | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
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
      // Hydrate template name once.
      setTemplate((prev) => {
        if (prev && prev.id === r.template_id) return prev
        // Fire-and-forget — we re-set when it resolves.
        templatesApi
          .getTemplate(r.template_id)
          .then(setTemplate)
          .catch(() => {
            /* fall back to "Template #<id>" silently */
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

  // Poll-while-running — 2s cadence, stops as soon as the run goes
  // terminal (succeeded / empty / failed).
  useEffect(() => {
    if (!run) return
    if (run.status !== 'running' && run.status !== 'queued') return
    const id = window.setInterval(() => {
      void fetchRun()
    }, 2_000)
    return () => window.clearInterval(id)
  }, [run, fetchRun])

  const tone = run ? statusTone(run.status) : null
  const templateName = template?.name ?? (run ? `Template #${run.template_id}` : '…')

  const seedQuestion = run?.seed_question ?? ''
  const askContext: AskClarionContext | null = run
    ? {
        kind: 'template_run',
        templateRunId: run.id,
        seed: seedQuestion,
      }
    : null

  return (
    <div className="cla-run-detail" data-testid="template-run-detail">
      <header className="cla-run-detail-header">
        <button
          type="button"
          className="cla-iconbtn"
          onClick={() => navigate(-1)}
          aria-label="Back"
          title="Back"
        >
          <ArrowLeft size={14} />
        </button>
        <div className="cla-run-detail-titles">
          <h1 className="cla-run-detail-title">
            {templateName}
          </h1>
          <div className="cla-run-detail-subtitle">
            {run ? (
              <>
                <span>Scheduled {formatScheduled(run.scheduled_at, userTz)}</span>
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
              </>
            ) : (
              <span>Loading…</span>
            )}
          </div>
        </div>
        {askContext ? (
          <div className="cla-run-detail-cta">
            <AskClarionButton
              context={askContext}
              variant="primary"
              label="Continue this thread"
            />
          </div>
        ) : null}
      </header>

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
          <strong>This run failed.</strong>
          {run.error_message ? (
            <div style={{ marginTop: 4 }}>{run.error_message}</div>
          ) : null}
        </div>
      ) : null}

      {run && (run.status === 'succeeded' || run.status === 'empty') ? (
        <div className="cla-run-detail-body">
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

          {run.status === 'empty' &&
          (!run.result_blocks || run.result_blocks.length === 0) ? (
            <div className="cla-anomalies-empty">
              This run completed but produced no data — try a different
              date range.
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

export default TemplateRunDetail
