/**
 * TemplateRunDetailRedirect — back-compat shim for the old
 * /analyst/template-runs/:id route.
 *
 * The workbench is at /analyst/templates and selects a run via the
 * ?template_id= and ?run_id= URL params. To preserve existing bookmarks,
 * sidebar links, and notification deep-links that point at
 * /analyst/template-runs/:id, this component fetches the run once on
 * mount to learn its template_id, then <Navigate replace>s into the
 * workbench. On failure it silently drops the user into the empty
 * workbench — they can pick another template.
 */
import { useEffect, useState } from 'react'
import { useLocation, useParams, Navigate } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import templatesApi from '../../../services/templatesApi'


export function TemplateRunDetailRedirect() {
  const params = useParams<{ id: string }>()
  const location = useLocation()
  const runId = Number(params.id)
  const [target, setTarget] = useState<string | null>(null)

  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  useEffect(() => {
    if (!Number.isFinite(runId) || runId <= 0) {
      setTarget(`${analystPath}/templates`)
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const run = await templatesApi.getTemplateRun(runId)
        if (cancelled) return
        setTarget(
          `${analystPath}/templates?template_id=${run.template_id}&run_id=${runId}`,
        )
      } catch {
        if (!cancelled) setTarget(`${analystPath}/templates`)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [runId, analystPath])

  if (target == null) {
    return (
      <div
        className="cla-run-detail-loading"
        data-testid="run-redirect-loading"
        style={{ padding: '32px', textAlign: 'center' }}
      >
        <Loader2 size={16} className="cla-spin" aria-hidden="true" />{' '}
        Loading run…
      </div>
    )
  }

  return <Navigate replace to={target} />
}

export default TemplateRunDetailRedirect
