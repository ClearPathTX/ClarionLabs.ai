/**
 * Shared helpers for the Phase 7 templates surface. Consolidates the
 * `statusTone()` mapping (previously inlined in RecentRunsSection,
 * TemplateRunDetail, etc.) and re-exports `describeSchedule` from
 * SchedulesPanel so consumers don't need to know which file owns it.
 */
import type { Template, TemplateRunStatus } from '../../services/templatesApi'
import type { Project } from '../../services/projectsApi'

/** Pill tones supported by `.cla-pill-status[data-tone="..."]`. Note: the
 *  CSS defines `bad` rather than `crit`, so this is the canonical set. */
export type StatusTone = 'good' | 'warn' | 'bad' | 'info' | 'mute'

export interface StatusToneEntry {
  label: string
  tone: StatusTone
}

/** Map a run status to a display label + pill tone.
 *
 * The label intentionally differs from RecentRunsSection's pre-extraction
 * variant (which used "Done" for compactness in the sidebar). When the
 * sidebar wants compact labels, callers can override the label after
 * calling this helper. The defaults here are tuned for full-text use
 * (dashboard chips, run-detail header). */
export function statusTone(status: TemplateRunStatus): StatusToneEntry {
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
      return { label: 'Failed', tone: 'bad' }
    default:
      return { label: status, tone: 'info' }
  }
}

/** Short compact label for sidebar/dot-strip uses. */
export function statusToneCompact(status: TemplateRunStatus): StatusToneEntry {
  const base = statusTone(status)
  if (status === 'succeeded') return { ...base, label: 'Done' }
  if (status === 'empty') return { ...base, label: 'Empty' }
  return base
}

/** Relative time-ago formatter shared across all template surfaces. */
export function formatRelativeAgo(iso: string | null | undefined): string {
  if (!iso) return ''
  const then = new Date(iso).getTime()
  if (!Number.isFinite(then)) return ''
  const diffSec = Math.max(0, Math.round((Date.now() - then) / 1000))
  if (diffSec < 60) return 'just now'
  const diffMin = Math.round(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHour = Math.round(diffMin / 60)
  if (diffHour < 24) return `${diffHour}h ago`
  const diffDay = Math.round(diffHour / 24)
  if (diffDay < 30) return `${diffDay}d ago`
  // Older — show date.
  try {
    return new Date(iso).toLocaleDateString()
  } catch {
    return ''
  }
}

/** Relative time formatter for the *future* (next-run timestamps). Returns
 *  things like "in 2h" / "tomorrow" / "Mon 9am". */
export function formatRelativeUntil(iso: string | null | undefined, tz?: string): string {
  if (!iso) return ''
  const then = new Date(iso).getTime()
  if (!Number.isFinite(then)) return ''
  const diffSec = Math.round((then - Date.now()) / 1000)
  if (diffSec < 0) return 'now'
  if (diffSec < 60) return 'in <1m'
  const diffMin = Math.round(diffSec / 60)
  if (diffMin < 60) return `in ${diffMin}m`
  const diffHour = Math.round(diffMin / 60)
  if (diffHour < 24) return `in ${diffHour}h`
  // 24h+ — show absolute weekday + time so users can plan.
  try {
    const d = new Date(iso)
    const opts: Intl.DateTimeFormatOptions = {
      weekday: 'short',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }
    if (tz) opts.timeZone = tz
    return new Intl.DateTimeFormat('en-US', opts).format(d)
  } catch {
    return ''
  }
}

export { describeSchedule } from './SchedulesPanel'


export interface GroupedTemplates {
  /** Ordered groups, with uncategorized appended last. `project` is null for
   *  the uncategorized bucket. */
  groups: Array<{ project: Project | null; templates: Template[] }>
}


/** Group templates by their owning project. Templates whose project_id
 *  points at an archived / missing project fall into the Uncategorized
 *  bucket so they're never orphaned. Walks `projects` in their stored
 *  order so consumers can rely on stable group ordering across reloads. */
export function groupTemplates(
  templates: Template[],
  projects: Project[],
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
  for (const p of projects) {
    const tpls = byProject.get(p.id)
    if (tpls && tpls.length > 0) {
      groups.push({ project: p, templates: tpls })
    }
  }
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
