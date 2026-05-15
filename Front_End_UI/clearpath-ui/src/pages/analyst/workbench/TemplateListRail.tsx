/**
 * TemplateListRail — left rail of the templates workbench.
 *
 * Always visible. Reuses `groupTemplates()` from templateStatus.ts to
 * group templates by project (uncategorized last). Each row shows the
 * template name plus a status dot pulled from the summary's `last_run`
 * (so the rail at-a-glance signals which templates failed overnight).
 *
 * Search filters by name + description, client-side, no debounce — the
 * expected row count is bounded by the user's template count (single-digit
 * dozens in practice).
 */
import { useMemo, useState } from 'react'
import { BookmarkPlus, FileText, Search } from 'lucide-react'
import type { TemplateSummary } from '../../../services/templatesApi'
import type { Project } from '../../../services/projectsApi'
import { groupTemplates, statusToneCompact } from '../templateStatus'
import { WorkbenchEmptyState } from './WorkbenchEmptyState'


export interface TemplateListRailProps {
  summaries: TemplateSummary[]
  projects: Project[]
  /** Currently selected template id from `?template_id=`. Null when no
   *  template is selected — the row chrome reflects this. */
  selectedTemplateId: number | null
  onSelect: (templateId: number) => void
  loading: boolean
  /** Path to navigate when the user hits the "Open analyst thread" CTA in
   *  the empty state (so they can save a template from scratch). */
  analystPath: string
  onOpenAnalyst: () => void
}


export function TemplateListRail({
  summaries,
  projects,
  selectedTemplateId,
  onSelect,
  loading,
  onOpenAnalyst,
}: TemplateListRailProps) {
  const [query, setQuery] = useState('')

  // Cast summaries into the `Template`-shaped objects `groupTemplates`
  // expects. The grouping helper only needs `id`, `project_id`, `name`,
  // `description` — all present on TemplateSummary — so the cast is safe.
  const templates = useMemo(
    () =>
      summaries.map((s) => ({
        id: s.template_id,
        name: s.name,
        description: s.description,
        project_id: s.project_id,
        // unused-by-grouping fields, kept for type compatibility
        seed_message: '',
        system_prompt_addendum: null,
        default_params: {},
        frozen_block_kinds: null,
        source_conversation_id: null,
        source_message_id: null,
        created_at: '',
        updated_at: '',
        archived_at: null,
      })),
    [summaries],
  )

  const summariesById = useMemo(() => {
    const m = new Map<number, TemplateSummary>()
    for (const s of summaries) m.set(s.template_id, s)
    return m
  }, [summaries])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return templates
    return templates.filter((t) =>
      `${t.name} ${t.description ?? ''}`.toLowerCase().includes(q),
    )
  }, [templates, query])

  const grouped = useMemo(
    () => groupTemplates(filtered, projects),
    [filtered, projects],
  )

  return (
    <aside
      className="cla-wb-rail"
      data-testid="workbench-rail"
      aria-label="Templates"
    >
      <div className="cla-wb-rail-head">
        <h2 className="cla-wb-rail-title">
          <BookmarkPlus size={14} aria-hidden="true" />
          Templates
        </h2>
        <span className="cla-wb-rail-count" aria-hidden="true">
          {summaries.length}
        </span>
      </div>

      {summaries.length > 0 ? (
        <div className="cla-wb-rail-search">
          <Search size={12} aria-hidden="true" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search templates…"
            aria-label="Search templates"
            data-testid="workbench-rail-search"
          />
        </div>
      ) : null}

      {loading && summaries.length === 0 ? (
        <div className="cla-wb-rail-loading">Loading…</div>
      ) : null}

      {!loading && summaries.length === 0 ? (
        <WorkbenchEmptyState
          icon={<BookmarkPlus size={24} aria-hidden="true" />}
          title="Save an analysis once. Re-run it anytime."
          body={
            <p>
              Templates are saved analyst questions. Run them on demand, or
              schedule them to fire on cadence.
            </p>
          }
          cta={{
            label: 'Open analyst thread →',
            onClick: onOpenAnalyst,
          }}
        />
      ) : null}

      {!loading && summaries.length > 0 && filtered.length === 0 ? (
        <div
          className="cla-wb-rail-empty-search"
          data-testid="workbench-rail-empty-search"
        >
          No templates match &quot;{query}&quot;.
        </div>
      ) : null}

      {grouped.groups.length > 0 ? (
        <div className="cla-wb-rail-groups" role="list">
          {grouped.groups.map((group) => (
            <div
              key={group.project ? `p-${group.project.id}` : 'uncategorized'}
              className="cla-wb-rail-group"
            >
              <div className="cla-wb-rail-group-head">
                {group.project ? group.project.name : 'Uncategorized'}
              </div>
              <ul className="cla-wb-rail-list" role="list">
                {group.templates.map((t) => {
                  const summary = summariesById.get(t.id)
                  const lastTone = summary?.last_run
                    ? statusToneCompact(summary.last_run.status)
                    : null
                  const selected = t.id === selectedTemplateId
                  return (
                    <li
                      key={t.id}
                      className="cla-wb-rail-row"
                      data-testid={`workbench-rail-row-${t.id}`}
                      data-selected={selected ? 'true' : 'false'}
                      aria-current={selected ? 'true' : undefined}
                      onClick={() => onSelect(t.id)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          onSelect(t.id)
                        }
                      }}
                      title={t.description ?? t.name}
                    >
                      <FileText
                        size={12}
                        aria-hidden="true"
                        className="cla-wb-rail-row-ic"
                      />
                      <span className="cla-wb-rail-row-name">{t.name}</span>
                      {lastTone ? (
                        <span
                          className="cla-wb-rail-row-dot"
                          data-tone={lastTone.tone}
                          aria-label={`Last run: ${lastTone.label}`}
                          title={`Last run: ${lastTone.label}`}
                        />
                      ) : null}
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </div>
      ) : null}
    </aside>
  )
}

export default TemplateListRail
