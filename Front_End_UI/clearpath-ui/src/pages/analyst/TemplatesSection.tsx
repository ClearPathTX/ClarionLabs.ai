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
import templatesApi, {
  type Template,
  type TemplateSummary,
} from '../../services/templatesApi'
import { projectsApi, type Project } from '../../services/projectsApi'
import { groupTemplates, statusToneCompact } from './templateStatus'

interface TemplatesSectionProps {
  /** When true, render the rail-mode (icon only). */
  collapsed?: boolean
  /** Click handler for the rail icon — typically lifts the sidebar out of
   *  collapsed mode. No-op when not provided. */
  onExpand?: () => void
  /** Bumping this forces a re-fetch (mirrors AnomaliesSection's pattern). */
  refreshToken?: number
}

/** Returns a 3-letter weekday tag for the next run, e.g. "Mon" or "Today"
 *  if the timestamp falls within the next 24 hours. */
function formatNextWeekday(iso: string): string {
  const d = new Date(iso)
  if (!Number.isFinite(d.getTime())) return ''
  const diffMs = d.getTime() - Date.now()
  if (diffMs < 0) return 'Now'
  if (diffMs < 24 * 60 * 60 * 1000) return 'Today'
  if (diffMs < 48 * 60 * 60 * 1000) return 'Tmrw'
  try {
    return new Intl.DateTimeFormat('en-US', { weekday: 'short' }).format(d)
  } catch {
    return ''
  }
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
  const [summaries, setSummaries] = useState<TemplateSummary[]>([])
  const [loaded, setLoaded] = useState(false)

  // Mirror AnomaliesSection's path heuristic so the sidebar works on both
  // `/analyst` and `/saas/analyst`.
  const analystPath = location.pathname.startsWith('/saas/')
    ? '/saas/analyst'
    : '/analyst'

  const fetchAll = useCallback(async () => {
    try {
      const [tpls, projs, sums] = await Promise.all([
        templatesApi.listTemplates(),
        projectsApi.list(),
        // Tolerate summary failures — the sidebar still works without
        // status dots, falling back to the bare list.
        templatesApi.listTemplateSummary().catch(() => [] as TemplateSummary[]),
      ])
      setTemplates(tpls)
      setProjects(projs)
      setSummaries(sums)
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

  const summaryById = useMemo(() => {
    const map = new Map<number, TemplateSummary>()
    for (const s of summaries) map.set(s.template_id, s)
    return map
  }, [summaries])

  const totalCount = templates.length

  const handleOpenTemplate = (id: number) => {
    // Workbench shell uses ?template_id= as the selection param so the
    // user lands inside the three-pane layout with this template already
    // selected. The old /templates/:id route still redirects here for
    // bookmark / notification deep-link compatibility.
    navigate(`${analystPath}/templates?template_id=${id}`)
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
                {group.templates.map((t) => {
                  const summary = summaryById.get(t.id)
                  const lastTone = summary?.last_run
                    ? statusToneCompact(summary.last_run.status)
                    : null
                  const nextLabel = summary?.next_run_at
                    ? formatNextWeekday(summary.next_run_at)
                    : null
                  return (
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
                      {lastTone ? (
                        <span
                          className="cla-templates-row-dot"
                          data-tone={lastTone.tone}
                          aria-label={`Last run: ${lastTone.label}`}
                          title={`Last run: ${lastTone.label}`}
                        />
                      ) : null}
                      {nextLabel ? (
                        <span
                          className="cla-templates-row-next"
                          title={`Next run: ${summary?.next_run_at ?? ''}`}
                        >
                          {nextLabel}
                        </span>
                      ) : null}
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default TemplatesSection
