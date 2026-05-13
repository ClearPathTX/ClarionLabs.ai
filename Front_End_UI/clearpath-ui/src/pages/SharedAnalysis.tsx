/**
 * Phase 10 — Public shared-analysis viewer.
 *
 * Mounted at `/shared/analysis/:token`. PUBLIC route — no auth wrapper.
 *
 * Day 6 rewrite: renders the actual analyst response (Clarion's Read
 * slab, KPI tiles, charts, etc.) using BlockDispatcher instead of the
 * v1 JSON.stringify dump. The dispatcher is wrapped in a no-op
 * ToastProvider + DrillProvider so any descendant that calls
 * useToast() / useDrill() doesn't blow up on the anonymous route.
 * Pin/share-related callbacks pass null/no-op since this page is
 * read-only for unauthenticated viewers.
 *
 * Known limitation: the backend still returns a SINGLE message (the
 * anchor for the share link). A future iteration can extend
 * /api/shared/analysis/{token} to return all assistant messages from
 * the conversation so the public page shows the whole thread.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { AlertCircle, Loader2 } from 'lucide-react'
import analysisShareApi, {
  type SharedAnalysis as SharedAnalysisPayload,
} from '../services/analysisShareApi'
import { BlockDispatcher } from './analyst/blocks/BlockDispatcher'
import { ToastProvider } from '../components/ui/Toast'
import { DrillProvider } from './analyst/DrillContext'
import type {
  AnalystBlock,
  MessagePart,
} from '../types/analystBlocks'
import '../styles/analyst-v3.css'


type Status = 'loading' | 'ready' | 'unavailable'


function formatDate(iso?: string): string {
  if (!iso) return ''
  try {
    return new Date(iso).toLocaleString()
  } catch {
    return iso
  }
}


/** Pull `data_summary.parts` (the same shape AnalystV3 saves on every
 *  assistant message) and coerce to MessagePart[]. Defensive — if the
 *  shape is unexpected, return empty so the caller falls back to
 *  prose-only rendering. */
function extractParts(
  data_summary: Record<string, unknown> | null,
): MessagePart[] {
  if (!data_summary) return []
  const raw = (data_summary as { parts?: unknown }).parts
  if (!Array.isArray(raw)) return []
  // We trust the runtime shape because the backend serialized our own
  // type. The cast is safe in practice; the dispatcher renders nothing
  // when a part's `kind` doesn't match.
  return raw as MessagePart[]
}


function SharedAnalysisInner() {
  const { token } = useParams<{ token: string }>()
  const [status, setStatus] = useState<Status>('loading')
  const [data, setData] = useState<SharedAnalysisPayload | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  useEffect(() => {
    if (!token) {
      setStatus('unavailable')
      return
    }
    let cancelled = false
    setStatus('loading')
    setErrorMsg(null)
    void (async () => {
      try {
        const payload = await analysisShareApi.getSharedAnalysis(token)
        if (cancelled) return
        setData(payload)
        setStatus('ready')
      } catch (err) {
        if (cancelled) return
        setErrorMsg(err instanceof Error ? err.message : 'Could not load analysis.')
        setStatus('unavailable')
      }
    })()
    return () => {
      cancelled = true
    }
  }, [token])

  const parts = useMemo(
    () => (data ? extractParts(data.data_summary) : []),
    [data],
  )

  return (
    <div className="cla cla-shared-page">
      {status === 'loading' ? (
        <div className="cla-shared-loading" data-testid="shared-loading">
          <Loader2 size={20} className="cla-share-spin" aria-hidden="true" />
          <span>Loading analysis…</span>
        </div>
      ) : status === 'unavailable' ? (
        <div className="cla-shared-empty" role="alert" data-testid="shared-unavailable">
          <AlertCircle size={20} aria-hidden="true" />
          <h1>This shared analysis is no longer available</h1>
          <p>Maybe the link was revoked or expired. Try asking the sender for a new link.</p>
          {errorMsg ? (
            <p className="cla-shared-error-detail" aria-label="Error detail">
              {errorMsg}
            </p>
          ) : null}
        </div>
      ) : data ? (
        <article
          className="cla-shared-article"
          data-testid="shared-article"
        >
          <header className="cla-shared-head">
            {data.project_name ? (
              <span className="cla-shared-eyebrow">{data.project_name}</span>
            ) : null}
            <h1 className="cla-shared-title">
              {data.conversation_title || 'Shared analysis'}
            </h1>
            <p className="cla-shared-meta">{formatDate(data.created_at)}</p>
          </header>

          {/* Render each part of the persisted message in order. Text
              parts use the standard markdown renderer; block parts go
              through BlockDispatcher with null/no-op props so any
              pin/drill side-effects are inert on the anonymous route. */}
          <div className="cla-shared-message" data-testid="shared-message">
            {parts.length > 0 ? (
              parts.map((part, idx) => {
                if (part.kind === 'text') {
                  return (
                    <section
                      key={`p-${idx}`}
                      className="cla-shared-prose"
                    >
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {part.text}
                      </ReactMarkdown>
                    </section>
                  )
                }
                if (part.kind === 'block') {
                  const block = part.block as AnalystBlock
                  // Skip the follow-up chips block; the anonymous
                  // viewer can't act on chips and they read as dangling
                  // "want to ask…" prompts with no input field.
                  if (block.block_type === 'follow_up_chips') return null
                  return (
                    <section
                      key={`b-${idx}-${block.block_id}`}
                      className="cla-shared-block"
                    >
                      <BlockDispatcher
                        block={block}
                        projectId={null}
                        projectName={data.project_name ?? null}
                        sourceMessageId={data.message_id}
                        sourceConversationId={undefined}
                        onViewPinned={undefined}
                      />
                    </section>
                  )
                }
                return null
              })
            ) : data.content ? (
              <section className="cla-shared-prose">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {data.content}
                </ReactMarkdown>
              </section>
            ) : (
              <p className="cla-shared-no-prose">
                (No content for this analysis.)
              </p>
            )}
          </div>
        </article>
      ) : null}

      <footer className="cla-shared-footer">
        <span>Powered by ClarionLabs</span>
        <Link to="/saas/register" className="cla-shared-cta">
          Sign up to ask follow-ups
        </Link>
      </footer>
    </div>
  )
}


export function SharedAnalysis() {
  // Wrap the inner page in ToastProvider + DrillProvider so any
  // descendant block component (PinButton.useToast(), DrillableValue
  // via useDrill()) doesn't throw on the anonymous route. Both
  // providers accept no-op implementations safely.
  return (
    <ToastProvider>
      <DrillProvider onDrill={() => { /* no-op on shared page */ }}>
        <SharedAnalysisInner />
      </DrillProvider>
    </ToastProvider>
  )
}

export default SharedAnalysis
