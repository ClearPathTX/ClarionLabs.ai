/**
 * TemplatesPage — Phase 7 Track B1.
 *
 * Full-surface templates list. Lives at `/analyst/templates` (and
 * `/saas/analyst/templates` for the SaaS shell). Reads templates via
 * `templatesApi.listTemplates`, supports an optional project filter via the
 * `?project_id=` query string, and clicking a row navigates to the detail
 * page.
 *
 * The page is intentionally lightweight — it's reachable from the sidebar's
 * `+` button and from any "Saved as template" toast follow-through. No CRUD
 * forms render here directly; "Save as template" is the canonical creation
 * path (per the Phase 7 plan), and detail-level edits live on the per-template
 * detail surface.
 */
import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, BookmarkPlus, FileText } from 'lucide-react'
import { useNavigate, useSearchParams, useLocation } from 'react-router-dom'
import templatesApi, { type Template } from '../../services/templatesApi'
import { projectsApi, type Project } from '../../services/projectsApi'
import { GlobalNav } from '../../components/navigation/GlobalNav'
import '../../styles/analyst-v3.css'

export function TemplatesPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const [templates, setTemplates] = useState<Template[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [loaded, setLoaded] = useState(false)

  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const projectFilterParam = searchParams.get('project_id')
  const projectFilter = projectFilterParam ? Number(projectFilterParam) : null

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const [tpls, projs] = await Promise.all([
          templatesApi.listTemplates(
            projectFilter != null ? { projectId: projectFilter } : undefined
          ),
          projectsApi.list(),
        ])
        if (cancelled) return
        setTemplates(tpls)
        setProjects(projs)
      } catch (err) {
        // eslint-disable-next-line no-console
        console.error('TemplatesPage load failed:', err)
      } finally {
        if (!cancelled) setLoaded(true)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectFilter])

  const projectName = useMemo(() => {
    if (projectFilter == null) return null
    return projects.find((p) => p.id === projectFilter)?.name ?? null
  }, [projectFilter, projects])

  const handleClearFilter = () => {
    const next = new URLSearchParams(searchParams)
    next.delete('project_id')
    setSearchParams(next)
  }

  const handleOpen = (id: number) => {
    navigate(`${analystPath}/templates/${id}`)
  }

  return (
    <div className="cla cla-cp mc-shell">
      <GlobalNav module={{ title: 'AI Analyst — Templates' }} />
      <div className="cla-templates-page" data-testid="templates-page">
        <div className="cla-templates-page-head">
          <button
            type="button"
            className="cla-actbtn"
            onClick={() => navigate(analystPath)}
          >
            <ArrowLeft size={12} /> Back to Analyst
          </button>
          <h1 className="cla-templates-page-title">
            <BookmarkPlus
              size={18}
              aria-hidden="true"
              className="cla-templates-page-title-ic"
            />
            Templates
          </h1>
          {projectFilter != null ? (
            <button
              type="button"
              className="cla-actbtn"
              onClick={handleClearFilter}
              data-testid="templates-clear-filter"
            >
              {projectName
                ? `Filtered: ${projectName} — clear`
                : 'Clear filter'}
            </button>
          ) : null}
        </div>

        {!loaded ? (
          <div className="cla-templates-page-empty">Loading…</div>
        ) : templates.length === 0 ? (
          <div
            className="cla-templates-page-empty"
            data-testid="templates-page-empty"
          >
            <p className="cla-templates-page-empty-headline">
              Save an analysis once. Re-run it anytime.
            </p>
            <p className="cla-templates-page-empty-hint">
              Templates are saved analyst questions you can re-run on
              demand — or on a schedule. Run the same Meta Ads audit
              every Monday morning. Get a weekly funnel report without
              re-typing the prompt. Each run produces the same kind of
              structured response (Clarion's Read, KPI tiles, charts)
              as a live chat.
            </p>
            <p className="cla-templates-page-empty-hint">
              <strong>To create one:</strong> open any analyst thread,
              click the <BookmarkPlus size={12} aria-hidden /> bookmark
              icon next to Pin / Share in the chat header, then choose
              a cadence on the template detail page.
            </p>
          </div>
        ) : (
          <ul className="cla-templates-page-list" role="list">
            {templates.map((t) => {
              const project = projects.find((p) => p.id === t.project_id) ?? null
              return (
                <li
                  key={t.id}
                  className="cla-templates-page-row"
                  data-testid={`templates-page-row-${t.id}`}
                  onClick={() => handleOpen(t.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      handleOpen(t.id)
                    }
                  }}
                >
                  <FileText
                    size={14}
                    aria-hidden="true"
                    className="cla-templates-page-row-ic"
                  />
                  <div className="cla-templates-page-row-body">
                    <div className="cla-templates-page-row-title">{t.name}</div>
                    {t.description ? (
                      <div className="cla-templates-page-row-desc">
                        {t.description}
                      </div>
                    ) : null}
                    <div className="cla-templates-page-row-meta">
                      {project ? `Project: ${project.name}` : 'Uncategorized'}
                      {t.default_params?.date_range
                        ? ` · ${String(t.default_params.date_range)}`
                        : ''}
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}

export default TemplatesPage
