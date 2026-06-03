import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  RefreshCw,
  Check,
  X,
  AlertCircle,
  Zap,
  Copy,
  ChevronDown,
  ChevronRight,
  PlayCircle,
  Link2,
  Plus,
  Search,
  Unlink,
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { metaFormsApi, type MetaForm, type CtmReactor, type CtmTrackingSource } from '../services/metaFormsApi'
import { MetaLeadsAccessBanner } from '../components/saas/MetaLeadsAccessBanner'

interface TestState {
  formId: string
  ok: boolean
  statusCode: number | null
  error: string | null
  body: string | null
}

// Reactor list sorting + filtering. CTM's FormReactor API does not return a
// creation timestamp (verified against both list and detail endpoints), so we
// don't offer a "newest first" sort here — there's no truthful field to drive
// it. Sort is health-first by default; date-driven grouping lives on the Meta
// forms list instead, where Meta's Graph API exposes a real created_time.
type ReactorSortKey =
  | 'health'         // active+URL → active no URL → inactive, alpha within (default)
  | 'name'           // A → Z
  | 'synced_desc'    // most recently re-synced from CTM
  | 'most_linked'    // most linked Meta forms first
  | 'least_linked'   // fewest linked first (find unused reactors)

type ReactorFilterKey =
  | 'all'
  | 'active'        // is_active === true
  | 'with_url'      // is_active && receiver_url
  | 'no_url'        // missing receiver_url (orphaned)
  | 'has_forms'     // linked_forms_count > 0
  | 'unused'        // linked_forms_count === 0

const REACTOR_SORT_OPTIONS: { id: ReactorSortKey; label: string }[] = [
  { id: 'health', label: 'Health (default)' },
  { id: 'name', label: 'Name (A → Z)' },
  { id: 'synced_desc', label: 'Recently synced' },
  { id: 'most_linked', label: 'Most linked forms' },
  { id: 'least_linked', label: 'Fewest linked forms' },
]

const REACTOR_FILTER_OPTIONS: { id: ReactorFilterKey; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'active', label: 'Active' },
  { id: 'with_url', label: 'With URL' },
  { id: 'no_url', label: 'No URL set' },
  { id: 'has_forms', label: 'Has forms' },
  { id: 'unused', label: 'Unused' },
]

const formatTimestamp = (value: string | null | undefined): string => {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return value
  }
}

const formatDay = (value: string | null | undefined): string => {
  if (!value) return 'Unknown date'
  const d = new Date(value)
  if (isNaN(d.getTime())) return 'Unknown date'
  return d.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

/**
 * Sort Meta forms by Meta's own created_time (newest first) and group by day.
 * Forms missing meta_created_time bucket into "Unknown date" at the end.
 *
 * Used by every form list in this page — the AddFormsModal picker, the
 * unassigned-forms section, the linked-forms-in-reactor list, and the
 * custom-URL overrides list. The grouping makes it obvious when the user
 * is looking at a recently-added form vs a legacy one.
 */
function sortAndGroupFormsByCreated(
  forms: MetaForm[],
): { label: string; items: MetaForm[] }[] {
  const ts = (s: string | null) => (s ? new Date(s).getTime() : 0)
  const sorted = [...forms].sort((a, b) => {
    const diff = ts(b.meta_created_time) - ts(a.meta_created_time)
    if (diff !== 0) return diff
    // Stable secondary: name ascending so within-day order is predictable
    return (a.form_name || a.form_id).localeCompare(b.form_name || b.form_id)
  })
  const groups: { label: string; items: MetaForm[] }[] = []
  let current: { label: string; items: MetaForm[] } | null = null
  for (const f of sorted) {
    const label = formatDay(f.meta_created_time)
    if (!current || current.label !== label) {
      current = { label, items: [] }
      groups.push(current)
    }
    current.items.push(f)
  }
  return groups
}

// ============================================================================
// Multi-select "Add forms to reactor" modal
// ============================================================================
interface AddFormsModalProps {
  reactor: CtmReactor
  allReactors: CtmReactor[]
  onClose: () => void
  onConfirm: (formIds: string[]) => Promise<void>
}

const AddFormsModal = ({
  reactor,
  allReactors,
  onClose,
  onConfirm,
}: AddFormsModalProps) => {
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [saving, setSaving] = useState(false)
  // Meta forms are org-wide, not owned by a CTM account. The page's `forms`
  // state is scoped to the selected account, so for a non-default account it
  // only contains forms already linked there — which would make this picker
  // look empty. Fetch the full, account-agnostic pool when the modal opens.
  const [allForms, setAllForms] = useState<MetaForm[]>([])
  const [formsLoading, setFormsLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setFormsLoading(true)
    metaFormsApi
      .listAllForms()
      .then((list) => {
        if (!cancelled) setAllForms(list)
      })
      .catch(() => {
        if (!cancelled) setAllForms([])
      })
      .finally(() => {
        if (!cancelled) setFormsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const reactorNameById = useMemo(() => {
    const m = new Map<string, string>()
    for (const r of allReactors) {
      m.set(r.id, r.name || r.ctm_reactor_id)
    }
    return m
  }, [allReactors])

  const candidateGroups = useMemo(() => {
    // Show every form NOT already linked to this reactor.
    // Includes forms currently linked elsewhere — selecting them re-assigns.
    let pool = allForms.filter((f) => f.ctm_form_reactor_id !== reactor.id)
    const q = query.trim().toLowerCase()
    if (q) {
      pool = pool.filter(
        (f) =>
          (f.form_name || '').toLowerCase().includes(q) ||
          (f.page_name || '').toLowerCase().includes(q) ||
          f.form_id.toLowerCase().includes(q),
      )
    }
    return sortAndGroupFormsByCreated(pool)
  }, [allForms, reactor.id, query])

  const candidateCount = useMemo(
    () => candidateGroups.reduce((acc, g) => acc + g.items.length, 0),
    [candidateGroups],
  )

  const toggle = (formId: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(formId)) next.delete(formId)
      else next.add(formId)
      return next
    })
  }

  const handleConfirm = async () => {
    if (selected.size === 0) return
    setSaving(true)
    try {
      await onConfirm(Array.from(selected))
    } finally {
      setSaving(false)
    }
  }

  return createPortal(
    <div
      className="fixed inset-0 bg-black/60 backdrop-blur-sm z-1000 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-(--surface) border border-(--hairline-2) rounded-2xl shadow-2xl w-full max-w-2xl max-h-[80vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-5 border-b border-(--hairline)">
          <h3 className="text-lg font-semibold text-(--ink)">
            Add Meta forms to "{reactor.name || reactor.ctm_reactor_id}"
          </h3>
          <p className="text-xs text-(--ink-mute) mt-1">
            Selected forms will be linked to this reactor and use its URL.
          </p>
        </div>

        <div className="p-4 border-b border-(--hairline)">
          <div className="relative">
            <Search className="w-4 h-4 text-(--ink-mute) absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by form name, page, or form ID…"
              className="w-full pl-9 pr-3 py-2 bg-(--surface-2) border border-(--hairline) rounded-xl text-sm text-(--ink-soft) placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent)"
              autoFocus
            />
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2">
          {formsLoading ? (
            <p className="text-sm text-(--ink-mute) text-center py-8">
              Loading Meta forms…
            </p>
          ) : candidateCount === 0 ? (
            <p className="text-sm text-(--ink-mute) text-center py-8">
              {query ? 'No forms match your search.' : 'All forms are already linked to this reactor.'}
            </p>
          ) : (
            <div className="space-y-3">
              {candidateGroups.map((group) => (
                <div key={group.label}>
                  <div className="px-2 mb-1 flex items-baseline gap-2">
                    <span className="text-[11px] uppercase tracking-wide text-(--ink-mute)">
                      Created {group.label}
                    </span>
                    <span className="text-[10px] text-(--ink-mute) opacity-70">
                      · {group.items.length} form{group.items.length === 1 ? '' : 's'}
                    </span>
                  </div>
                  <ul className="space-y-1">
                    {group.items.map((form) => {
                      const isChecked = selected.has(form.form_id)
                      const currentReactor = form.ctm_form_reactor_id
                        ? reactorNameById.get(form.ctm_form_reactor_id)
                        : null
                      const hasCustomUrl =
                        !form.ctm_form_reactor_id && !!form.ctm_receiver_url

                      return (
                        <li key={form.id}>
                    <button
                      onClick={() => toggle(form.form_id)}
                      className={`w-full flex items-start gap-3 px-3 py-2 rounded-xl text-left transition-all ${
                        isChecked
                          ? 'bg-(--accent-soft) border border-(--accent-line)'
                          : 'border border-transparent hover:bg-(--surface-2)'
                      }`}
                    >
                      <div
                        className={`w-4 h-4 mt-0.5 rounded border shrink-0 flex items-center justify-center ${
                          isChecked
                            ? 'bg-(--accent) border-(--accent)'
                            : 'border-(--hairline-2)'
                        }`}
                      >
                        {isChecked && <Check className="w-3 h-3 text-(--ink)" />}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="text-sm text-(--ink) truncate">
                          {form.form_name || form.form_id}
                        </div>
                        <div className="text-[11px] text-(--ink-mute) mt-0.5">
                          {form.page_name || form.page_id || '—'}
                          {currentReactor && (
                            <span className="text-(--warn)">
                              {' · currently on '}
                              {currentReactor}
                            </span>
                          )}
                          {hasCustomUrl && (
                            <span className="text-(--warn)"> · has custom URL override</span>
                          )}
                        </div>
                      </div>
                    </button>
                  </li>
                )
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="p-4 border-t border-(--hairline) flex items-center justify-between">
          <span className="text-xs text-(--ink-mute)">
            {selected.size} selected
            {selected.size > 0 && ` of ${candidateCount} visible`}
          </span>
          <div className="flex items-center gap-2">
            <button
              onClick={onClose}
              disabled={saving}
              className="px-4 py-2 rounded-xl text-sm font-medium text-(--ink-soft) bg-(--surface-2) border border-(--hairline) hover:bg-(--surface-3) hover:text-(--ink) transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              Cancel
            </button>
            <button
              onClick={handleConfirm}
              disabled={selected.size === 0 || saving}
              className="px-4 py-2 rounded-xl text-sm font-semibold text-(--accent-ink) bg-(--accent) border border-(--accent) hover:brightness-110 active:scale-[0.98] transition-all disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:brightness-100"
            >
              {saving
                ? 'Adding…'
                : `Add ${selected.size || ''} form${selected.size === 1 ? '' : 's'}`.trim()}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}

// ============================================================================
// Main component
// ============================================================================
export const MetaFormsSettings = ({
  onFlash,
  ctmAccountId,
}: {
  onFlash?: (kind: 'success' | 'error', text: string) => void
  // Which connected CTM account the view is scoped to (undefined = default).
  ctmAccountId?: string
}) => {
  const [forms, setForms] = useState<MetaForm[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [reactorsSyncing, setReactorsSyncing] = useState(false)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [testing, setTesting] = useState<string | null>(null)
  const [testResult, setTestResult] = useState<TestState | null>(null)

  const [reactors, setReactors] = useState<CtmReactor[]>([])
  const [reactorsLoading, setReactorsLoading] = useState(true)
  const [editingReactorId, setEditingReactorId] = useState<string | null>(null)
  const [reactorUrlDraft, setReactorUrlDraft] = useState('')
  const [savingReactorId, setSavingReactorId] = useState<string | null>(null)
  // Tracking-source picker state. Sources are loaded once on first picker open
  // (a single CTM API call per session) and reused across reactor cards.
  const [trackingSources, setTrackingSources] = useState<CtmTrackingSource[] | null>(null)
  const [trackingSourcesLoading, setTrackingSourcesLoading] = useState(false)
  const [pickerReactorId, setPickerReactorId] = useState<string | null>(null)
  const [pickerSearch, setPickerSearch] = useState('')
  const [savingTrackingForReactor, setSavingTrackingForReactor] = useState<string | null>(null)
  const [autoDiscovering, setAutoDiscovering] = useState(false)

  const [customOpen, setCustomOpen] = useState(false)
  const [addFormsReactor, setAddFormsReactor] = useState<CtmReactor | null>(null)
  const [editingCustomUrlFor, setEditingCustomUrlFor] = useState<string | null>(null)
  const [customUrlDraft, setCustomUrlDraft] = useState('')
  const [search, setSearch] = useState('')
  const [reactorSort, setReactorSort] = useState<ReactorSortKey>('health')
  const [reactorFilter, setReactorFilter] = useState<ReactorFilterKey>('all')

  const flash = (kind: 'success' | 'error', text: string) => {
    if (onFlash) onFlash(kind, text)
  }

  const loadForms = async () => {
    setLoading(true)
    try {
      const list = await metaFormsApi.listForms(ctmAccountId)
      setForms(list)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to load forms')
    } finally {
      setLoading(false)
    }
  }

  const loadReactors = async () => {
    setReactorsLoading(true)
    try {
      const list = await metaFormsApi.listCtmReactors(ctmAccountId)
      setReactors(list)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to load CTM reactors')
    } finally {
      setReactorsLoading(false)
    }
  }

  // Reload when the selected CTM account changes. Tracking sources are
  // per-account, so drop the cached list too.
  useEffect(() => {
    setTrackingSources(null)
    loadForms()
    loadReactors()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctmAccountId])

  // ==========================================================================
  // Meta form discovery (refresh Meta)
  // ==========================================================================
  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      await metaFormsApi.refresh()
      flash('success', 'Meta discovery queued — list will update shortly')
      setTimeout(loadForms, 1500)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Refresh failed')
    } finally {
      setRefreshing(false)
    }
  }

  // ==========================================================================
  // CTM sync
  // ==========================================================================
  const handleReactorsSync = async () => {
    setReactorsSyncing(true)
    try {
      await metaFormsApi.refreshCtmReactors(ctmAccountId)
      flash('success', 'CTM sync queued — reactors will refresh shortly')
      setTimeout(() => {
        loadReactors()
        loadForms()
      }, 2500)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'CTM sync failed')
    } finally {
      setReactorsSyncing(false)
    }
  }

  // ==========================================================================
  // Reactor URL editing
  // ==========================================================================
  const startEditReactor = (r: CtmReactor) => {
    setEditingReactorId(r.id)
    setReactorUrlDraft(r.receiver_url || '')
  }
  const cancelEditReactor = () => {
    setEditingReactorId(null)
    setReactorUrlDraft('')
  }
  const saveReactorUrl = async (r: CtmReactor) => {
    setSavingReactorId(r.id)
    try {
      const updated = await metaFormsApi.updateCtmReactor(r.id, {
        receiver_url: reactorUrlDraft.trim(),
      })
      setReactors((prev) => prev.map((x) => (x.id === r.id ? updated : x)))
      setEditingReactorId(null)
      setReactorUrlDraft('')
      loadForms() // URLs may have cascaded
      const linked = updated.linked_forms_count
      flash(
        'success',
        linked > 0
          ? `Updated URL — ${linked} Meta form${linked === 1 ? '' : 's'} updated`
          : 'Updated URL',
      )
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSavingReactorId(null)
    }
  }
  const clearReactorUrl = async (r: CtmReactor) => {
    const count = r.linked_forms_count
    if (
      !confirm(
        `Remove URL from "${r.name || r.ctm_reactor_id}"?` +
          (count > 0
            ? ` ${count} linked Meta form${count === 1 ? '' : 's'} will have forwarding disabled.`
            : ''),
      )
    )
      return
    setSavingReactorId(r.id)
    try {
      const updated = await metaFormsApi.updateCtmReactor(r.id, { receiver_url: '' })
      setReactors((prev) => prev.map((x) => (x.id === r.id ? updated : x)))
      loadForms()
      flash('success', 'URL cleared')
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Clear failed')
    } finally {
      setSavingReactorId(null)
    }
  }

  // Open the tracking-source picker for a specific reactor. Lazy-loads the
  // source list on first open (one CTM API hit per session — cached afterwards).
  const openTrackingPicker = async (reactorId: string) => {
    setPickerReactorId(reactorId)
    setPickerSearch('')
    if (trackingSources !== null) return
    setTrackingSourcesLoading(true)
    try {
      const list = await metaFormsApi.listCtmTrackingSources(ctmAccountId)
      setTrackingSources(list)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to load tracking sources')
    } finally {
      setTrackingSourcesLoading(false)
    }
  }

  const runAutoDiscover = async () => {
    setAutoDiscovering(true)
    try {
      const resp = await metaFormsApi.autoDiscoverTrackingSources({ apply: true, ctmAccountId })
      // Refresh reactors so the picker chips flip from "Not linked" to "linked".
      await loadReactors()
      const unresolvedNote =
        resp.unresolved > 0
          ? ` ${resp.unresolved} couldn't be inferred — link those manually below.`
          : ''
      flash(
        'success',
        `Linked ${resp.applied} reactor${resp.applied === 1 ? '' : 's'} from forwarded-lead activity.${unresolvedNote}`,
      )
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Auto-discover failed')
    } finally {
      setAutoDiscovering(false)
    }
  }

  const saveTrackingSource = async (
    reactor: CtmReactor,
    source: CtmTrackingSource | null,
  ) => {
    setSavingTrackingForReactor(reactor.id)
    try {
      const updated = await metaFormsApi.linkReactorTrackingSource(reactor.id, {
        ctm_tracking_source_id: source ? source.filter_id : null,
        ctm_tracking_source_sid: source ? source.sid : null,
      })
      setReactors((prev) => prev.map((x) => (x.id === reactor.id ? updated : x)))
      setPickerReactorId(null)
      flash(
        'success',
        source
          ? `Linked tracking source "${source.name}"`
          : 'Cleared tracking-source link',
      )
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSavingTrackingForReactor(null)
    }
  }

  // ==========================================================================
  // Form ↔ reactor linking
  // ==========================================================================
  const linkFormToReactor = async (form: MetaForm, reactorId: string) => {
    setSavingId(form.form_id)
    try {
      const updated = await metaFormsApi.updateForm(form.form_id, {
        ctm_form_reactor_id: reactorId,
      })
      setForms((prev) => prev.map((f) => (f.form_id === form.form_id ? updated : f)))
      loadReactors()
      flash('success', 'Linked to CTM FormReactor')
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Link failed')
    } finally {
      setSavingId(null)
    }
  }

  const unlinkForm = async (form: MetaForm) => {
    if (
      !confirm(
        `Unlink "${form.form_name || form.form_id}" from this reactor? Forwarding will be disabled.`,
      )
    )
      return
    setSavingId(form.form_id)
    try {
      const updated = await metaFormsApi.updateForm(form.form_id, {
        ctm_receiver_url: '', // clears URL + FK + disables forwarding
      })
      setForms((prev) => prev.map((f) => (f.form_id === form.form_id ? updated : f)))
      loadReactors()
      flash('success', 'Form unlinked')
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Unlink failed')
    } finally {
      setSavingId(null)
    }
  }

  const bulkAssignForms = async (reactor: CtmReactor, formIds: string[]) => {
    try {
      await Promise.all(
        formIds.map((id) =>
          metaFormsApi.updateForm(id, { ctm_form_reactor_id: reactor.id }),
        ),
      )
      await Promise.all([loadForms(), loadReactors()])
      setAddFormsReactor(null)
      flash(
        'success',
        `Added ${formIds.length} form${formIds.length === 1 ? '' : 's'} to ${
          reactor.name || reactor.ctm_reactor_id
        }`,
      )
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Bulk assign failed')
    }
  }

  // ==========================================================================
  // Forwarding toggle + test
  // ==========================================================================
  const toggleForwarding = async (form: MetaForm) => {
    const next = !form.forwarding_enabled
    if (next && !form.ctm_receiver_url) {
      flash('error', 'Form has no URL yet — set the reactor URL first')
      return
    }
    setSavingId(form.form_id)
    try {
      const updated = await metaFormsApi.updateForm(form.form_id, {
        forwarding_enabled: next,
      })
      setForms((prev) => prev.map((f) => (f.form_id === form.form_id ? updated : f)))
      flash('success', next ? 'Forwarding enabled' : 'Forwarding disabled')
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Toggle failed')
    } finally {
      setSavingId(null)
    }
  }

  const runTest = async (form: MetaForm) => {
    setTesting(form.form_id)
    setTestResult(null)
    try {
      const result = await metaFormsApi.testForwarding(form.form_id)
      setTestResult({
        formId: form.form_id,
        ok: result.ok,
        statusCode: result.status_code,
        error: result.error,
        body: result.response_body,
      })
      flash(
        result.ok ? 'success' : 'error',
        result.ok ? 'Test succeeded' : `Test failed: ${result.error || result.status_code}`,
      )
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Test failed')
    } finally {
      setTesting(null)
    }
  }

  // ==========================================================================
  // Custom URL editing (on the custom URLs section)
  // ==========================================================================
  const startEditCustomUrl = (form: MetaForm) => {
    setEditingCustomUrlFor(form.form_id)
    setCustomUrlDraft(form.ctm_receiver_url || '')
  }
  const cancelEditCustomUrl = () => {
    setEditingCustomUrlFor(null)
    setCustomUrlDraft('')
  }
  const saveCustomUrl = async (form: MetaForm) => {
    setSavingId(form.form_id)
    try {
      const updated = await metaFormsApi.updateForm(form.form_id, {
        ctm_receiver_url: customUrlDraft.trim(),
      })
      setForms((prev) => prev.map((f) => (f.form_id === form.form_id ? updated : f)))
      setEditingCustomUrlFor(null)
      setCustomUrlDraft('')
      flash('success', 'Custom URL saved')
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSavingId(null)
    }
  }

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text).catch(() => {})
  }

  // ==========================================================================
  // Derived data
  // ==========================================================================
  const formsByReactor = useMemo(() => {
    const m = new Map<string, MetaForm[]>()
    for (const f of forms) {
      if (f.ctm_form_reactor_id) {
        const arr = m.get(f.ctm_form_reactor_id) || []
        arr.push(f)
        m.set(f.ctm_form_reactor_id, arr)
      }
    }
    return m
  }, [forms])

  const customUrlForms = useMemo(
    () => forms.filter((f) => !f.ctm_form_reactor_id && !!f.ctm_receiver_url),
    [forms],
  )

  // Search-aware filtering: case-insensitive match on form name, page name, or
  // form_id. When search is empty, returns the full list unchanged.
  const matchesSearch = (q: string) => (f: MetaForm) => {
    if (!q) return true
    return (
      (f.form_name || '').toLowerCase().includes(q) ||
      (f.page_name || '').toLowerCase().includes(q) ||
      f.form_id.toLowerCase().includes(q)
    )
  }

  const reactorMatchesSearch = (q: string) => (r: CtmReactor) => {
    if (!q) return true
    return (
      (r.name || '').toLowerCase().includes(q) ||
      r.ctm_reactor_id.toLowerCase().includes(q)
    )
  }

  const filteredCustomUrlForms = useMemo(() => {
    const q = search.trim().toLowerCase()
    return customUrlForms.filter(matchesSearch(q))
  }, [customUrlForms, search])

  // Reactors are visible if their name matches OR they have any linked form
  // that matches. With no search, every reactor is visible. Filter chips +
  // sort dropdown apply on top of the search-filtered set.
  const visibleReactors = useMemo(() => {
    const q = search.trim().toLowerCase()
    const formMatch = matchesSearch(q)
    const reactorMatch = reactorMatchesSearch(q)

    // 1. Search filter
    let list = !q
      ? reactors
      : reactors.filter((r) => {
          if (reactorMatch(r)) return true
          const linked = formsByReactor.get(r.id) || []
          return linked.some(formMatch)
        })

    // 2. Status filter
    list = list.filter((r) => {
      switch (reactorFilter) {
        case 'all':       return true
        case 'active':    return !!r.is_active
        case 'with_url':  return !!r.is_active && !!r.receiver_url
        case 'no_url':    return !r.receiver_url
        case 'has_forms': return r.linked_forms_count > 0
        case 'unused':    return r.linked_forms_count === 0
      }
    })

    // 3. Sort. Use a fresh array since the parent passes a frozen state ref.
    const ts = (s: string | null): number => (s ? new Date(s).getTime() : 0)
    const cmpName = (a: CtmReactor, b: CtmReactor) =>
      (a.name || a.ctm_reactor_id).localeCompare(b.name || b.ctm_reactor_id)

    const sorted = [...list]
    switch (reactorSort) {
      case 'health':
        // Active+URL first → active-no-URL → inactive, alpha within each band.
        sorted.sort((a, b) => {
          const score = (r: CtmReactor) => (r.is_active ? (r.receiver_url ? 0 : 1) : 2)
          return score(a) - score(b) || cmpName(a, b)
        })
        break
      case 'name':
        sorted.sort(cmpName)
        break
      case 'synced_desc':
        sorted.sort((a, b) => ts(b.last_synced_at) - ts(a.last_synced_at) || cmpName(a, b))
        break
      case 'most_linked':
        sorted.sort((a, b) => b.linked_forms_count - a.linked_forms_count || cmpName(a, b))
        break
      case 'least_linked':
        sorted.sort((a, b) => a.linked_forms_count - b.linked_forms_count || cmpName(a, b))
        break
    }
    return sorted
  }, [reactors, formsByReactor, search, reactorFilter, reactorSort])


  // Per-reactor linked-form filter: when search is active, show only the
  // matching linked forms inside each reactor card. When the reactor itself
  // matches but no forms do, show all linked forms (so admin can still act).
  const linkedFormsForReactor = (r: CtmReactor): MetaForm[] => {
    const all = formsByReactor.get(r.id) || []
    const q = search.trim().toLowerCase()
    if (!q) return all
    if (reactorMatchesSearch(q)(r)) return all
    return all.filter(matchesSearch(q))
  }

  const searchActive = search.trim().length > 0

  const stats = useMemo(() => {
    const reactorsWithUrl = reactors.filter((r) => !!r.receiver_url).length
    const formsLinked = forms.filter((f) => !!f.ctm_form_reactor_id).length
    const forwardingOn = forms.filter((f) => f.forwarding_enabled).length
    return {
      reactorsTotal: reactors.length,
      reactorsWithUrl,
      formsLinked,
      forwardingOn,
    }
  }, [reactors, forms])

  // ==========================================================================
  // Shared row rendering
  // ==========================================================================
  const renderFormRow = (
    form: MetaForm,
    opts: {
      showReactorPicker?: boolean
      showUnlinkButton?: boolean
      showCustomUrlEditor?: boolean
    },
  ) => {
    const isSaving = savingId === form.form_id
    const isTesting = testing === form.form_id
    const lastResult: TestState | null =
      testResult && testResult.formId === form.form_id ? testResult : null
    const hasError =
      (form.forward_error_count || 0) > 0 && !form.last_forwarded_at

    return (
      <div
        key={form.id}
        className="rounded-xl bg-(--surface-2) border border-(--hairline) p-3"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex items-center flex-wrap gap-2">
              <span className="text-sm text-(--ink) truncate">
                {form.form_name || form.form_id}
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] ${
                  form.forwarding_enabled
                    ? 'bg-(--ok-soft) text-(--ok)'
                    : 'bg-(--surface-3) text-(--ink-mute)'
                }`}
              >
                {form.forwarding_enabled ? 'Forwarding ON' : 'Off'}
              </span>
              {hasError && (
                <span className="px-2 py-0.5 rounded-full text-[10px] bg-(--crit-soft) text-(--crit) flex items-center gap-1">
                  <AlertCircle className="w-2.5 h-2.5" />
                  {form.forward_error_count} err
                </span>
              )}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-(--ink-mute)">
              <span>{form.page_name || form.page_id || '—'}</span>
              <button
                onClick={() => copyToClipboard(form.form_id)}
                className="font-mono hover:text-(--ink-soft) flex items-center gap-1"
                title="Copy form_id"
              >
                {form.form_id}
                <Copy className="w-3 h-3" />
              </button>
              {form.meta_created_time && (
                <span title={`Form created in Meta on ${new Date(form.meta_created_time).toLocaleString()}`}>
                  Created {formatDay(form.meta_created_time)}
                </span>
              )}
              {form.last_forwarded_at && (
                <span>Last forward: {formatTimestamp(form.last_forwarded_at)}</span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              onClick={() => toggleForwarding(form)}
              disabled={isSaving}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-all disabled:opacity-50 ${
                form.forwarding_enabled
                  ? 'bg-(--ok-soft) text-(--ok) hover:bg-(--ok-soft)'
                  : 'bg-(--surface-3) text-(--ink-soft) hover:bg-(--surface-3)'
              }`}
            >
              {form.forwarding_enabled ? 'Disable' : 'Enable'}
            </button>
            <button
              onClick={() => runTest(form)}
              disabled={isTesting || !form.ctm_receiver_url}
              className="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-(--accent-soft) text-(--accent) hover:bg-(--accent-soft) transition-all disabled:opacity-50 flex items-center gap-1"
            >
              <PlayCircle className="w-3 h-3" />
              {isTesting ? '…' : 'Test'}
            </button>
            {opts.showUnlinkButton && (
              <button
                onClick={() => unlinkForm(form)}
                disabled={isSaving}
                className="p-1 rounded-lg text-(--ink-mute) hover:text-(--crit) hover:bg-(--crit-soft) disabled:opacity-50"
                title="Unlink from reactor"
              >
                <Unlink className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        {opts.showReactorPicker && (
          <div className="mt-2">
            <select
              value=""
              onChange={(e) => {
                if (e.target.value) linkFormToReactor(form, e.target.value)
              }}
              disabled={isSaving}
              className="w-full text-xs bg-(--surface) border border-(--hairline) rounded-lg px-2 py-1.5 text-(--ink-soft) focus:outline-none focus:border-(--accent) disabled:opacity-50"
            >
              <option value="">Assign to reactor…</option>
              {reactors
                .filter((r) => r.is_active && !!r.receiver_url)
                .map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name || r.ctm_reactor_id}
                    {r.linked_forms_count > 0
                      ? ` · ${r.linked_forms_count} linked`
                      : ''}
                  </option>
                ))}
            </select>
          </div>
        )}

        {opts.showCustomUrlEditor && (
          <div className="mt-2">
            {editingCustomUrlFor === form.form_id ? (
              <div className="flex items-center gap-2">
                <Input
                  value={customUrlDraft}
                  onChange={(e) => setCustomUrlDraft(e.target.value)}
                  placeholder="https://api.calltrackingmetrics.com/api/v1/formreactor/FRT...?key=..."
                  className="flex-1 text-xs"
                />
                <Button
                  onClick={() => saveCustomUrl(form)}
                  disabled={isSaving}
                  size="sm"
                >
                  {isSaving ? '…' : 'Save'}
                </Button>
                <Button
                  onClick={cancelEditCustomUrl}
                  disabled={isSaving}
                  size="sm"
                  variant="secondary"
                >
                  Cancel
                </Button>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <code className="flex-1 text-[11px] text-(--ink-mute) bg-(--surface) rounded-lg px-2 py-1 truncate">
                  {form.ctm_receiver_url}
                </code>
                <Button
                  onClick={() => startEditCustomUrl(form)}
                  size="sm"
                  variant="secondary"
                >
                  Edit
                </Button>
              </div>
            )}
          </div>
        )}

        {form.last_forward_error && (
          <div className="mt-2 rounded-lg bg-(--crit-soft) border border-(--crit-line) px-2.5 py-1.5 text-[11px] text-(--crit) flex items-start gap-2">
            <AlertCircle className="w-3 h-3 mt-0.5 shrink-0" />
            <div className="min-w-0">
              <span className="font-medium">
                Last forward failed
                {form.last_forward_status_code
                  ? ` (HTTP ${form.last_forward_status_code})`
                  : ''}
                {': '}
              </span>
              <span className="text-(--crit)/80 break-words">
                {form.last_forward_error}
              </span>
            </div>
          </div>
        )}

        {lastResult && (
          <div
            className={`mt-2 rounded-lg px-2.5 py-1.5 text-[11px] border ${
              lastResult.ok
                ? 'bg-(--ok-soft) border-(--ok-line) text-(--ok)'
                : 'bg-(--crit-soft) border-(--crit-line) text-(--crit)'
            }`}
          >
            <div className="flex items-center gap-2 font-medium">
              {lastResult.ok ? (
                <Check className="w-3 h-3" />
              ) : (
                <AlertCircle className="w-3 h-3" />
              )}
              Test {lastResult.ok ? 'succeeded' : 'failed'}
              {lastResult.statusCode ? ` (HTTP ${lastResult.statusCode})` : ''}
            </div>
            {lastResult.body && (
              <pre className="mt-1 whitespace-pre-wrap break-words opacity-80 max-h-24 overflow-auto">
                {lastResult.body.slice(0, 400)}
              </pre>
            )}
          </div>
        )}
      </div>
    )
  }

  // ==========================================================================
  // Render
  // ==========================================================================
  return (
    <div className="bg-(--surface) rounded-3xl p-6 backdrop-blur-sm">
      <MetaLeadsAccessBanner />
      <div className="flex items-center justify-between mb-4 gap-3 flex-wrap">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-2xl bg-(--accent) flex items-center justify-center shadow-(--shadow-md)">
            <Zap className="w-6 h-6 text-(--ink)" />
          </div>
          <div>
            <h3 className="text-lg font-semibold text-(--ink)">Meta Forms → CTM</h3>
            <p className="text-sm text-(--ink-mute)">
              Map Meta lead forms to CTM FormReactors. Replaces the old Zapier automation.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="px-3 py-2 rounded-xl text-xs text-(--ink-soft) hover:text-(--ink) hover:bg-white/5 transition-all flex items-center gap-2 disabled:opacity-50"
            title="Re-scan Meta for new forms"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh Meta
          </button>
          <button
            onClick={handleReactorsSync}
            disabled={reactorsSyncing}
            className="px-3 py-2 rounded-xl text-xs text-(--ink-soft) hover:text-(--ink) hover:bg-white/5 transition-all flex items-center gap-2 disabled:opacity-50"
            title="Pull the latest FormReactor list from CTM"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${reactorsSyncing ? 'animate-spin' : ''}`}
            />
            Sync from CTM
          </button>
        </div>
      </div>

      {/* Search across forms (name, page, form_id) and reactors (name, id). */}
      <div className="mb-5 relative">
        <Search className="w-4 h-4 text-(--ink-mute) absolute left-3 top-1/2 -translate-y-1/2" />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by form name, page, form_id, or reactor name…"
          className="w-full pl-9 pr-9 py-2 bg-(--surface-2) border border-(--hairline) rounded-xl text-sm text-(--ink) placeholder:text-(--ink-mute) focus:outline-none focus:border-(--accent)"
        />
        {search && (
          <button
            onClick={() => setSearch('')}
            className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded-md text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3)"
            title="Clear search"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {/* Warning banner: reactors that are wired up to forms but haven't been
          linked to a CTM tracking source. The In-CTM column on the Leads tab
          can't accurately attribute activities to such reactors. */}
      {(() => {
        const needs = reactors.filter(
          (r) => r.is_active && r.linked_forms_count > 0 && !r.ctm_tracking_source_id,
        )
        if (needs.length === 0) return null
        return (
          <div className="mb-4 rounded-2xl border border-(--warn-line) bg-(--warn-soft) p-3 flex items-start gap-3 text-[12px]">
            <AlertCircle className="w-4 h-4 text-(--warn) mt-0.5 shrink-0" />
            <div className="flex-1">
              <div className="font-medium text-(--warn)">
                {needs.length} reactor{needs.length === 1 ? '' : 's'} {needs.length === 1 ? "isn't" : "aren't"} linked to a CTM tracking source.
              </div>
              <div className="text-(--warn)/80 mb-2">
                The Leads tab can't tell whether incoming leads on{' '}
                {needs.length === 1 ? 'this reactor' : 'these reactors'} have
                landed in CTM until each is linked. Use{' '}
                <strong>Auto-discover</strong> to infer links from real
                forwarded leads, or click <strong>Link source</strong> on a
                reactor card to do it manually.
              </div>
              <Button
                onClick={runAutoDiscover}
                disabled={autoDiscovering}
                size="sm"
              >
                {autoDiscovering ? 'Discovering…' : 'Auto-discover from forwarded leads'}
              </Button>
            </div>
          </div>
        )
      })()}

      {/* Stat strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mb-6">
        <div className="rounded-2xl bg-(--surface-3) p-4">
          <p className="text-[11px] uppercase tracking-wider text-(--ink-mute)">Reactors</p>
          <p className="mt-1 text-2xl font-semibold text-(--ink)">
            {stats.reactorsTotal}
          </p>
          <p className="text-[11px] text-(--ink-mute)">
            {stats.reactorsWithUrl} with URL
          </p>
        </div>
        <div className="rounded-2xl bg-(--surface-3) p-4">
          <p className="text-[11px] uppercase tracking-wider text-(--ink-mute)">
            Meta forms linked
          </p>
          <p className="mt-1 text-2xl font-semibold text-(--accent)">
            {stats.formsLinked}
          </p>
          <p className="text-[11px] text-(--ink-mute)">of {forms.length} total</p>
        </div>
        <div className="rounded-2xl bg-(--surface-3) p-4">
          <p className="text-[11px] uppercase tracking-wider text-(--ink-mute)">
            Forwarding on
          </p>
          <p className="mt-1 text-2xl font-semibold text-(--ok)">
            {stats.forwardingOn}
          </p>
        </div>
      </div>

      {/* Reactor list filter chips + sort */}
      {!reactorsLoading && !loading && reactors.length > 0 && (
        <div className="mb-3 flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-1 flex-wrap">
            {REACTOR_FILTER_OPTIONS.map((opt) => {
              const active = reactorFilter === opt.id
              return (
                <button
                  key={opt.id}
                  onClick={() => setReactorFilter(opt.id)}
                  className={`px-3 py-1 rounded-full text-xs ${
                    active
                      ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                      : 'text-(--ink-mute) hover:text-(--ink) border border-transparent hover:bg-(--surface-2)'
                  }`}
                >
                  {opt.label}
                </button>
              )
            })}
          </div>
          <div className="ml-auto flex items-center gap-2">
            <label className="text-[11px] text-(--ink-mute)">Sort</label>
            <select
              value={reactorSort}
              onChange={(e) => setReactorSort(e.target.value as ReactorSortKey)}
              className="px-2 py-1 bg-(--surface-2) border border-(--hairline) rounded-lg text-xs text-(--ink) focus:outline-none focus:border-(--accent)"
            >
              {REACTOR_SORT_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>{opt.label}</option>
              ))}
            </select>
          </div>
        </div>
      )}


      {/* Reactors list */}
      {reactorsLoading || loading ? (
        <div className="py-12 text-center text-(--ink-mute)">
          <div className="animate-spin w-8 h-8 border-2 border-(--accent) border-t-transparent rounded-full mx-auto"></div>
          <p className="mt-3 text-sm">Loading…</p>
        </div>
      ) : reactors.length === 0 ? (
        <div className="py-12 text-center text-(--ink-mute) rounded-2xl border border-(--hairline)">
          <Link2 className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p className="text-sm">No CTM FormReactors synced yet</p>
          <p className="text-xs mt-1">Click "Sync from CTM" to pull the list.</p>
        </div>
      ) : visibleReactors.length === 0 ? (
        <div className="py-12 text-center text-(--ink-mute) rounded-2xl border border-(--hairline)">
          <Search className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p className="text-sm">
            {searchActive
              ? `No reactors or forms match "${search}"`
              : `No reactors match the "${REACTOR_FILTER_OPTIONS.find((o) => o.id === reactorFilter)?.label || reactorFilter}" filter`}
          </p>
          <button
            onClick={() => {
              setSearch('')
              setReactorFilter('all')
            }}
            className="text-xs text-(--accent) hover:underline mt-1"
          >
            Clear filters
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {visibleReactors.map((r) => {
            const isEditing = editingReactorId === r.id
            const isReactorSaving = savingReactorId === r.id
            const linkedForms = linkedFormsForReactor(r)

            return (
              <div
                key={r.id}
                className={`rounded-2xl border overflow-hidden ${
                  r.is_active
                    ? 'bg-(--surface-2) border-(--hairline)'
                    : 'bg-(--surface-2) border-(--hairline) opacity-60'
                }`}
              >
                {/* Reactor header */}
                <div className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <div className="w-8 h-8 rounded-lg bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center shrink-0">
                          <Link2 className="w-4 h-4 text-(--accent)" />
                        </div>
                        <h4 className="text-base font-semibold text-(--ink) truncate">
                          {r.name || r.ctm_reactor_id}
                        </h4>
                        {!r.is_active && (
                          <span className="text-[10px] uppercase tracking-wider text-(--ink-mute) bg-(--surface-3) px-1.5 py-0.5 rounded-full">
                            inactive
                          </span>
                        )}
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-(--accent-soft) text-(--accent) border border-(--accent-line)">
                          {linkedForms.length} form{linkedForms.length === 1 ? '' : 's'}
                        </span>
                        {!r.receiver_url && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-(--warn-soft) text-(--warn) border border-(--warn-line)">
                            URL not set
                          </span>
                        )}
                      </div>
                      <div className="mt-1 ml-10 text-[11px] text-(--ink-mute) font-mono truncate">
                        {r.ctm_reactor_id}
                        {r.tracking_source && (
                          <span className="text-(--ink-mute)">
                            {' · '}
                            {r.tracking_source}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* URL row */}
                  <div className="mt-3 ml-10">
                    {isEditing ? (
                      <div className="flex items-center gap-2">
                        <Input
                          value={reactorUrlDraft}
                          onChange={(e) => setReactorUrlDraft(e.target.value)}
                          placeholder="https://api.calltrackingmetrics.com/api/v1/formreactor/FRT...?key=..."
                          className="flex-1 text-xs"
                        />
                        <Button
                          onClick={() => saveReactorUrl(r)}
                          disabled={isReactorSaving}
                          size="sm"
                        >
                          {isReactorSaving ? 'Saving…' : 'Save'}
                        </Button>
                        <Button
                          onClick={cancelEditReactor}
                          disabled={isReactorSaving}
                          size="sm"
                          variant="secondary"
                        >
                          Cancel
                        </Button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-2">
                        <code className="flex-1 text-[11px] text-(--ink-mute) bg-(--surface) rounded-lg px-2 py-1.5 truncate">
                          {r.receiver_url || (
                            <span className="text-(--ink-mute)">
                              Not set — paste URL to activate this reactor
                            </span>
                          )}
                        </code>
                        <Button
                          onClick={() => startEditReactor(r)}
                          size="sm"
                          variant="secondary"
                        >
                          {r.receiver_url ? 'Edit URL' : 'Set URL'}
                        </Button>
                        {r.receiver_url && (
                          <button
                            onClick={() => clearReactorUrl(r)}
                            disabled={isReactorSaving}
                            className="p-1.5 rounded-lg text-(--ink-mute) hover:text-(--crit) hover:bg-(--crit-soft) transition-all disabled:opacity-50"
                            title="Remove URL"
                          >
                            <X className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Tracking source row — required for the Leads-tab "In CTM"
                      column to accurately attribute activities back to this
                      reactor. CTM tags activities with the *source* ID, not the
                      FormReactor ID, so we need an explicit link. */}
                  <div className="mt-2 ml-10">
                    {pickerReactorId === r.id ? (
                      <div className="rounded-lg border border-(--accent-line) bg-(--accent-soft)/30 p-3">
                        <div className="flex items-center justify-between mb-2 gap-2">
                          <span className="text-[11px] uppercase tracking-wide text-(--ink-mute)">
                            Pick a CTM tracking source
                          </span>
                          <button
                            onClick={() => setPickerReactorId(null)}
                            className="text-[11px] text-(--ink-mute) hover:text-(--ink)"
                          >
                            Cancel
                          </button>
                        </div>
                        {trackingSourcesLoading && (
                          <div className="text-[11px] text-(--ink-mute) py-2">
                            Loading sources from CTM…
                          </div>
                        )}
                        {!trackingSourcesLoading && trackingSources && (
                          <>
                            <Input
                              value={pickerSearch}
                              onChange={(e) => setPickerSearch(e.target.value)}
                              placeholder="Search by source name…"
                              className="text-xs mb-2"
                              autoFocus
                            />
                            <div className="max-h-56 overflow-y-auto space-y-1 bg-(--surface) rounded-md p-1">
                              {trackingSources
                                .filter((s) =>
                                  pickerSearch.trim()
                                    ? s.name.toLowerCase().includes(pickerSearch.trim().toLowerCase())
                                    : true,
                                )
                                .slice(0, 100)
                                .map((s) => {
                                  const isCurrent = r.ctm_tracking_source_id === s.filter_id
                                  return (
                                    <button
                                      key={s.sid}
                                      onClick={() => saveTrackingSource(r, s)}
                                      disabled={savingTrackingForReactor === r.id}
                                      className={`w-full text-left px-2 py-1.5 rounded-md text-xs flex items-center justify-between gap-2 hover:bg-(--accent-soft) disabled:opacity-50 ${
                                        isCurrent
                                          ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                                          : 'text-(--ink)'
                                      }`}
                                    >
                                      <span className="truncate">{s.name}</span>
                                      <span className="text-[10px] text-(--ink-mute) font-mono shrink-0">
                                        id: {s.filter_id}
                                      </span>
                                    </button>
                                  )
                                })}
                              {trackingSources.filter((s) =>
                                pickerSearch.trim()
                                  ? s.name.toLowerCase().includes(pickerSearch.trim().toLowerCase())
                                  : true,
                              ).length === 0 && (
                                <div className="text-[11px] text-(--ink-mute) py-2 text-center">
                                  No sources match.
                                </div>
                              )}
                            </div>
                            {r.ctm_tracking_source_id && (
                              <button
                                onClick={() => saveTrackingSource(r, null)}
                                disabled={savingTrackingForReactor === r.id}
                                className="mt-2 text-[11px] text-(--crit) hover:underline disabled:opacity-50"
                              >
                                Clear tracking-source link
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    ) : (
                      <div className="flex items-center gap-2 text-[11px]">
                        <span className="text-(--ink-mute)">Tracking source:</span>
                        {r.ctm_tracking_source_id ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-(--ok-soft) text-(--ok) border border-(--ok-line) font-mono">
                            id {r.ctm_tracking_source_id}
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-(--warn-soft) text-(--warn) border border-(--warn-line)">
                            Not linked
                          </span>
                        )}
                        <button
                          onClick={() => openTrackingPicker(r.id)}
                          className="text-(--accent) hover:underline"
                        >
                          {r.ctm_tracking_source_id ? 'Change' : 'Link source'}
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                {/* Linked forms list — grouped by Meta-side created_time */}
                {linkedForms.length > 0 && (
                  <div className="px-4 pb-3 space-y-3">
                    {sortAndGroupFormsByCreated(linkedForms).map((group) => (
                      <div key={group.label} className="space-y-2">
                        <div className="px-1 flex items-baseline gap-2">
                          <span className="text-[11px] uppercase tracking-wide text-(--ink-mute)">
                            Created {group.label}
                          </span>
                          <span className="text-[10px] text-(--ink-mute) opacity-70">
                            · {group.items.length} form{group.items.length === 1 ? '' : 's'}
                          </span>
                        </div>
                        {group.items.map((f) => renderFormRow(f, { showUnlinkButton: true }))}
                      </div>
                    ))}
                  </div>
                )}

                {/* Add forms footer */}
                <div className="px-4 py-3 border-t border-(--hairline) bg-(--surface)">
                  <button
                    onClick={() => setAddFormsReactor(r)}
                    disabled={!r.receiver_url}
                    className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs text-(--accent) hover:text-(--accent) hover:bg-(--accent-soft) transition-all disabled:opacity-50 disabled:cursor-not-allowed border border-dashed border-(--hairline) hover:border-(--accent-line)"
                    title={!r.receiver_url ? 'Set the reactor URL first' : 'Link Meta forms to this reactor'}
                  >
                    <Plus className="w-3.5 h-3.5" />
                    Add Meta forms
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Custom URL overrides (rare) */}
      {customUrlForms.length > 0 && filteredCustomUrlForms.length > 0 && (
        <div className="mt-6 rounded-2xl border border-(--hairline) bg-(--surface-2)">
          <button
            onClick={() => setCustomOpen((v) => !v)}
            className="w-full flex items-center justify-between px-4 py-3 text-left"
          >
            <div className="flex items-center gap-2">
              {(customOpen || searchActive) ? (
                <ChevronDown className="w-4 h-4 text-(--ink-mute)" />
              ) : (
                <ChevronRight className="w-4 h-4 text-(--ink-mute)" />
              )}
              <span className="font-medium text-(--ink-soft)">
                Custom URL overrides (
                {searchActive
                  ? `${filteredCustomUrlForms.length} of ${customUrlForms.length}`
                  : customUrlForms.length}
                )
              </span>
            </div>
            <span className="text-[11px] text-(--ink-mute)">
              Forms using a pasted URL outside the reactor picker
            </span>
          </button>

          {(customOpen || searchActive) && (
            <div className="border-t border-(--hairline) p-3 space-y-3">
              {sortAndGroupFormsByCreated(filteredCustomUrlForms).map((group) => (
                <div key={group.label} className="space-y-2">
                  <div className="px-1 flex items-baseline gap-2">
                    <span className="text-[11px] uppercase tracking-wide text-(--ink-mute)">
                      Created {group.label}
                    </span>
                    <span className="text-[10px] text-(--ink-mute) opacity-70">
                      · {group.items.length} form{group.items.length === 1 ? '' : 's'}
                    </span>
                  </div>
                  {group.items.map((f) =>
                    renderFormRow(f, {
                      showReactorPicker: true,
                      showCustomUrlEditor: true,
                    }),
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Add-forms modal */}
      {addFormsReactor && (
        <AddFormsModal
          reactor={addFormsReactor}
          allReactors={reactors}
          onClose={() => setAddFormsReactor(null)}
          onConfirm={(ids) => bulkAssignForms(addFormsReactor, ids)}
        />
      )}
    </div>
  )
}
