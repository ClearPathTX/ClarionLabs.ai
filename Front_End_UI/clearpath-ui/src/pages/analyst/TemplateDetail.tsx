/**
 * TemplateDetail — back-compat redirect.
 *
 * The Phase D workbench is the canonical surface for template detail
 * views. This component preserves the /analyst/templates/:id URL (used by
 * notifications, bookmarks, sidebar links from before Phase D) by
 * navigating into ?template_id=:id on mount.
 *
 * The original detail body lives in `./workbench/TemplateDetailPane`.
 */
import { useLocation, useParams, Navigate } from 'react-router-dom'

export function TemplateDetail() {
  const params = useParams()
  const location = useLocation()
  const idStr = params.id ?? params.templateId ?? ''
  const id = Number(idStr)

  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  if (!Number.isFinite(id) || id <= 0) {
    return <Navigate replace to={`${analystPath}/templates`} />
  }

  return (
    <Navigate
      replace
      to={`${analystPath}/templates?template_id=${id}`}
    />
  )
}

export default TemplateDetail
