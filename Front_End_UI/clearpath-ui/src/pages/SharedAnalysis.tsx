/**
 * Phase 10 Track B2 — Public shared-analysis viewer.
 *
 * Mounted at `/shared/analysis/:token`. PUBLIC route — no auth wrapper.
 *
 * Hits `analysisShareApi.getSharedAnalysis(token)` (which omits the
 * Authorization header by design — see Track A2). On 4xx/expired/revoked
 * we render a "no longer available" empty state. On success we surface
 * the assistant message read-only with a "Powered by ClarionLabs" footer.
 *
 * Block rendering decision (v1):
 *   We do NOT mount the authenticated `<BlockDispatcher>` here. That
 *   tree depends on PinButton / projectsApi / DrillContext which all
 *   require auth context. For an anonymous viewer that's a regression
 *   risk. Instead we surface the data_summary + recommendations +
 *   methodology in a simple read-only key-value list and let the prose
 *   carry the analysis. v2 can add a read-only block tree once the
 *   anonymous-safe block components exist.
 */
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { AlertCircle, Loader2 } from 'lucide-react'
import analysisShareApi, {
  type SharedAnalysis as SharedAnalysisPayload,
} from '../services/analysisShareApi'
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


export function SharedAnalysis() {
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

  return (
    <div className="cla-shared-page">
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
        <article className="cla-shared-article" data-testid="shared-article">
          <header className="cla-shared-head">
            {data.project_name ? (
              <span className="cla-shared-eyebrow">{data.project_name}</span>
            ) : null}
            <h1 className="cla-shared-title">{data.conversation_title || 'Shared analysis'}</h1>
            <p className="cla-shared-meta">{formatDate(data.created_at)}</p>
          </header>

          <section className="cla-shared-prose">
            {data.content ? (
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{data.content}</ReactMarkdown>
            ) : (
              <p className="cla-shared-no-prose">(No prose for this analysis.)</p>
            )}
          </section>

          {data.data_summary && Object.keys(data.data_summary).length > 0 ? (
            <section className="cla-shared-section">
              <h2>Data summary</h2>
              <dl className="cla-shared-kv">
                {Object.entries(data.data_summary).map(([key, value]) => (
                  <div key={key} className="cla-shared-kv-row">
                    <dt>{key}</dt>
                    <dd>
                      {typeof value === 'object'
                        ? JSON.stringify(value)
                        : String(value)}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ) : null}

          {Array.isArray(data.recommendations) && data.recommendations.length > 0 ? (
            <section className="cla-shared-section">
              <h2>Recommendations</h2>
              <ul className="cla-shared-list">
                {data.recommendations.map((rec, idx) => {
                  if (rec && typeof rec === 'object' && 'title' in rec) {
                    const r = rec as { title: string; rationale?: string }
                    return (
                      <li key={idx}>
                        <strong>{r.title}</strong>
                        {r.rationale ? <span> — {r.rationale}</span> : null}
                      </li>
                    )
                  }
                  return <li key={idx}>{String(rec)}</li>
                })}
              </ul>
            </section>
          ) : null}

          {Array.isArray(data.methodology_callouts) && data.methodology_callouts.length > 0 ? (
            <section className="cla-shared-section">
              <h2>Methodology notes</h2>
              <ul className="cla-shared-list">
                {data.methodology_callouts.map((m, idx) => {
                  if (m && typeof m === 'object' && 'message' in m) {
                    return <li key={idx}>{String((m as { message: string }).message)}</li>
                  }
                  return <li key={idx}>{String(m)}</li>
                })}
              </ul>
            </section>
          ) : null}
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

export default SharedAnalysis
