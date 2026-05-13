/**
 * TemplatesSection — Phase 7 Track B1.
 *
 * Renders the "Templates" group in the ProjectSidebar, immediately below the
 * Phase 6 `<AnomaliesSection>` and above the project tree. Each row navigates
 * to `/analyst/templates/<id>` (the Track B1 detail page); the header `+`
 * button opens the templates list page where the user can create / browse.
 *
 * Templates are grouped by project. Project name is rendered as a muted
 * subheader so the user can read the active project's templates at a glance,
 * with uncategorized templates pinned at the bottom.
 *
 * Collapsed-rail mode: shows a single bookmark icon. Click expands the rail
 * via `onExpand` (mirrors AnomaliesSection's pattern).
 *
 * All styling resolves through Clarion design tokens — `var(--ink)`,
 * `var(--ink-soft)`, `var(--accent-2)`, `var(--surface-2)`, `var(--border)` —
 * never hard-coded colors (see Logo Polarity memory rule).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { BookmarkPlus, FileText, Plus } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import templatesApi, { type Template } from '../../services/templatesApi'
import { projectsApi, type Project } from '../../services/projectsApi'

interface TemplatesSectionProps {
  /** When true, render the rail-mode (icon only). */
  collapsed?: boolean
  /** Click handler for the rail icon — typically lifts the sidebar out of
   *  collapsed mode. No-op when not provided. */
  onExpand?: () => void
  /** Bumping this forces a re-fetch (mirrors AnomaliesSection's pattern). */
  refreshToken?: number
}

interface GroupedTemplates {
  /** Ordered groups, with uncategorized appended last. `project` is null for
   *  the uncategorized bucket. */
  groups: Array<{ project: Project | null; templates: Template[] }>
}

function groupTemplates(
  templates: Template[],
  projects: Project[]
): GroupedTemplates {
  const byProject = new Map<number, Template[]>()
  const uncategorized: Template[] = []
  for (const t of templates) {
    if (t.project_id == null) {
      uncategorized.push(t)
      continue
    }
    const arr = byProject.get(t.project_id) ?? []
    arr.push(t)
    byProject.set(t.project_id, arr)
  }
  const projectsById = new Map(projects.map((p) => [p.id, p]))
  const groups: GroupedTemplates['groups'] = []
  // Walk the projects in their stored order so the sidebar feels stable
  // across reloads.
  for (const p of projects) {
    const tpls = byProject.get(p.id)
    if (tpls && tpls.length > 0) {
      groups.push({ project: p, templates: tpls })
    }
  }
  // Templates whose project_id refers to an archived/missing project still
  // need a home — fall through into uncategorized so they're not orphaned.
  for (const [pid, tpls] of byProject.entries()) {
    if (!projectsById.has(pid)) {
      uncategorized.push(...tpls)
    }
  }
  if (uncategorized.length > 0) {
    groups.push({ project: null, templates: uncategorized })
  }
  return { groups }
}

export function TemplatesSection({
  collapsed = false,
  onExpand,
  refreshToken,
}: TemplatesSectionProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const [templates, setTemplates] = useState<Template[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [loaded, setLoaded] = useState(false)

  // Mirror AnomaliesSection's path heuristic so the sidebar works on both
  // `/analyst` and `/saas/analyst`.
  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const fetchAll = useCallback(async () => {
    try {
      const [tpls, projs] = await Promise.all([
        templatesApi.listTemplates(),
        projectsApi.list(),
      ])
      setTemplates(tpls)
      setProjects(projs)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.warn('TemplatesSection: list failed', err)
    } finally {
      setLoaded(true)
    }
  }, [])

  useEffect(() => {
    void fetchAll()
  }, [fetchAll, refreshToken])

  const grouped = useMemo(
    () => groupTemplates(templates, projects),
    [templates, projects]
  )

  const totalCount = templates.length

  const handleOpenTemplate = (id: number) => {
    navigate(`${analystPath}/templates/${id}`)
  }

  const handleOpenList = () => {
    navigate(`${analystPath}/templates`)
  }

  // ── Collapsed (rail) mode ─────────────────────────────────────────────
  if (collapsed) {
    if (totalCount === 0) return null
    return (
      <button
        type="button"
        className="cla-rail-action cla-templates-rail"
        onClick={onExpand}
        aria-label={`Templates (${totalCount})`}
        title={`Templates (${totalCount})`}
      >
        <BookmarkPlus size={16} />
      </button>
    )
  }

  // ── Expanded mode ────────────────────────────────────────────────────
  return (
    <div className="cla-templates-section" data-testid="templates-section">
      <div className="cla-templates-header">
        <span>Templates</span>
        <button
          type="button"
          className="cla-templates-add"
          onClick={handleOpenList}
          aria-label="Browse templates"
          title="Browse templates"
          data-testid="templates-add-btn"
        >
          <Plus size={11} />
        </button>
      </div>

      {loaded && totalCount === 0 ? (
        <div className="cla-templates-empty" data-testid="templates-empty">
          <div className="cla-templates-empty-line1">
            No saved analyses yet.
          </div>
          <div className="cla-templates-empty-line2">
            Save any thread to re-run it later, manually or on a schedule.
          </div>
          <button
            type="button"
            className="cla-templates-empty-cta"
            onClick={handleOpenList}
          >
            Learn how →
          </button>
        </div>
      ) : (
        <div className="cla-templates-groups" role="list">
          {grouped.groups.map((group) => (
            <div
              key={group.project ? `p-${group.project.id}` : 'uncategorized'}
              className="cla-templates-group"
              data-testid={
                group.project
                  ? `templates-group-${group.project.id}`
                  : 'templates-group-uncategorized'
              }
            >
              <div className="cla-templates-group-label">
                {group.project ? group.project.name : 'Uncategorized'}
              </div>
              <ul className="cla-templates-list" role="list">
                {group.templates.map((t) => (
                  <li
                    key={t.id}
                    className="cla-templates-row"
                    data-testid={`templates-row-${t.id}`}
                    onClick={() => handleOpenTemplate(t.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        handleOpenTemplate(t.id)
                      }
                    }}
                    title={t.description ?? t.name}
                  >
                    <FileText
                      size={11}
                      aria-hidden="true"
                      className="cla-templates-row-ic"
                    />
                    <span className="cla-templates-row-name">{t.name}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default TemplatesSection
