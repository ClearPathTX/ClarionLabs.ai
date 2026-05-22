/**
 * Schedule templates page — admin-only.
 *
 * List of recurring shift templates with create / expand / archive
 * actions. Phase 2 scope: open_claim + assigned modes, weekly / monthly /
 * daily presets. Editing an existing template is deferred to Phase 4
 * (a delete + recreate is fine for now since `archive_template` cancels
 * unmaterialized future shifts).
 */
import { useCallback, useEffect, useState } from 'react'
import { Archive, ChevronLeft, ListTree, Plus, Sparkles } from 'lucide-react'

import { GlobalNav } from '../components/navigation/GlobalNav'
import { TemplateBuilderModal } from '../components/schedule/TemplateBuilderModal'
import { useToast } from '../components/ui/Toast'
import { authApi } from '../services/authApi'
import { scheduleApi } from '../services/scheduleApi'
import type { TemplateRead } from '../types/schedule'

function describeRule(rule: string): string {
  // Lightweight summarizer — covers the four presets the builder emits.
  if (rule === 'FREQ=DAILY') return 'Every day'
  if (rule === 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR') return 'Weekdays (Mon–Fri)'
  if (rule.startsWith('FREQ=WEEKLY;BYDAY=')) {
    const days = rule.slice('FREQ=WEEKLY;BYDAY='.length)
    return `Weekly on ${days}`
  }
  if (rule.startsWith('FREQ=MONTHLY;BYMONTHDAY=')) {
    const dom = rule.slice('FREQ=MONTHLY;BYMONTHDAY='.length)
    return `Monthly on day ${dom}`
  }
  return rule
}

function isoPlusWeeks(weeks: number): string {
  const d = new Date()
  d.setDate(d.getDate() + weeks * 7)
  return d.toISOString().slice(0, 10)
}

export function ScheduleTemplates() {
  const toast = useToast()
  // Derive from user type, not URL — keeps the "Back to schedule" link aimed
  // at the same side the rest of the app uses for this user (prevents the
  // ProtectedRoute bounce-loop when a SaaS user reaches this page via a
  // stale /schedule/templates link).
  const isSaas = authApi.isSaaS()
  const scheduleHomePath = isSaas ? '/saas/schedule' : '/schedule'

  const [templates, setTemplates] = useState<TemplateRead[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [builderOpen, setBuilderOpen] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await scheduleApi.listTemplates()
      setTemplates(res)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load templates')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function handleExpand(template: TemplateRead, weeks: number) {
    try {
      setBusyId(template.id)
      const resp = await scheduleApi.expandTemplate(template.id, {
        until: isoPlusWeeks(weeks),
      })
      if (resp.generated_shifts === 0) {
        toast.info(`Already expanded through ${resp.horizon_end}`)
      } else {
        toast.success(`Generated ${resp.generated_shifts} draft shift(s) through ${resp.horizon_end}`)
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to expand')
    } finally {
      setBusyId(null)
    }
  }

  async function handleArchive(template: TemplateRead) {
    if (
      !window.confirm(
        `Archive "${template.name}"? Future draft/published shifts from this template will be cancelled.`,
      )
    ) {
      return
    }
    try {
      setBusyId(template.id)
      const updated = await scheduleApi.archiveTemplate(template.id)
      setTemplates((prev) => prev.map((t) => (t.id === template.id ? updated : t)))
      toast.warning(`Archived "${updated.name}"`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to archive')
    } finally {
      setBusyId(null)
    }
  }

  function handleCreated(template: TemplateRead) {
    setTemplates((prev) => [template, ...prev])
    toast.success(`Created "${template.name}"`)
  }

  return (
    <div className="min-h-screen hexagon-bg">
      <GlobalNav
        actions={
          <button
            type="button"
            onClick={() => setBuilderOpen(true)}
            className="flex items-center gap-2 px-3 py-2 bg-(--accent-soft) text-(--accent) text-sm rounded-lg border border-(--accent-line) hover:bg-(--accent-soft)"
          >
            <Plus className="w-4 h-4" />
            New template
          </button>
        }
      />

      <main className="mx-auto px-6 py-8 max-w-6xl">
        {/* Hard navigation back to Schedule — same reason as the Templates
            entry button: avoids any in-memory router redirect quirks. */}
        <a
          href={scheduleHomePath}
          className="flex items-center gap-1 text-sm text-(--text-2) hover:text-(--text-1) mb-3 no-underline"
        >
          <ChevronLeft className="w-4 h-4" />
          Back to schedule
        </a>

        <header className="flex items-center gap-3 mb-6">
          <ListTree className="w-6 h-6 text-(--accent)" />
          <div>
            <h1 className="text-2xl font-semibold text-(--text-1)">Templates</h1>
            <p className="text-sm text-(--text-2) mt-0.5">
              Recurring patterns that expand into individual shifts on demand.
            </p>
          </div>
        </header>

        {loading && (
          <div className="rounded-lg border border-(--hairline) bg-(--surface-2) p-8 text-center text-(--text-2)">
            Loading templates…
          </div>
        )}

        {!loading && error && (
          <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 p-4">
            {error}
          </div>
        )}

        {!loading && !error && templates.length === 0 && (
          <div className="rounded-lg border border-(--hairline) bg-(--surface-2) p-12 text-center">
            <ListTree className="w-10 h-10 mx-auto text-(--text-3) mb-3" />
            <h3 className="text-base font-semibold text-(--text-1)">No templates yet</h3>
            <p className="text-sm text-(--text-2) mt-1">
              Create one for recurring shifts (e.g. weekly intake). Each template
              generates draft shifts you can review before publishing.
            </p>
          </div>
        )}

        {!loading && !error && templates.length > 0 && (
          <ul className="space-y-3">
            {templates.map((t) => (
              <li
                key={t.id}
                className={`rounded-lg border bg-(--surface-2) p-4 ${
                  t.status === 'archived' ? 'border-(--hairline-2) opacity-70' : 'border-(--hairline)'
                }`}
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-semibold text-(--text-1)">{t.name}</h3>
                      <span
                        className={`px-2 py-0.5 rounded-full text-xs font-medium uppercase tracking-wide border ${
                          t.status === 'active'
                            ? 'bg-(--accent-soft) border-(--accent-line) text-(--accent)'
                            : 'bg-(--surface-3) border-(--hairline-2) text-(--text-3)'
                        }`}
                      >
                        {t.status}
                      </span>
                    </div>
                    <p className="text-sm text-(--text-2) mt-1">
                      {describeRule(t.recurrence_rule)} ·{' '}
                      {t.start_time.slice(0, 5)}–{t.end_time.slice(0, 5)}
                      {t.end_date ? ` · until ${t.end_date}` : ''}
                    </p>
                    {t.description && (
                      <p className="text-sm text-(--text-2) mt-2">{t.description}</p>
                    )}
                    <p className="text-xs text-(--text-3) mt-2">
                      {t.slots.reduce((sum, s) => sum + s.count, 0)} slot
                      {t.slots.length === 1 ? '' : 's'} per instance ·{' '}
                      {t.pick_mode === 'open_claim' ? 'Open claim' : 'Admin-assigned'}
                    </p>
                  </div>
                  {t.status === 'active' && (
                    <div className="flex flex-col gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => handleExpand(t, 4)}
                        disabled={busyId === t.id}
                        className="flex items-center gap-1 px-2 py-1 text-xs font-medium bg-(--accent-soft) text-(--accent) border border-(--accent-line) rounded-md hover:bg-(--accent-soft) disabled:opacity-50"
                      >
                        <Sparkles className="w-3 h-3" />
                        Expand 4 wk
                      </button>
                      <button
                        type="button"
                        onClick={() => handleArchive(t)}
                        disabled={busyId === t.id}
                        className="flex items-center gap-1 px-2 py-1 text-xs font-medium text-(--text-3) border border-(--hairline-2) rounded-md hover:bg-(--surface-3) disabled:opacity-50"
                      >
                        <Archive className="w-3 h-3" />
                        Archive
                      </button>
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </main>

      <TemplateBuilderModal
        isOpen={builderOpen}
        onClose={() => setBuilderOpen(false)}
        onCreated={handleCreated}
      />
    </div>
  )
}

export default ScheduleTemplates
