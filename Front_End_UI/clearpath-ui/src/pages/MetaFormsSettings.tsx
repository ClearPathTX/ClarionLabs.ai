import { useEffect, useMemo, useState } from 'react'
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
import { metaFormsApi, type MetaForm, type CtmReactor } from '../services/metaFormsApi'

interface TestState {
  formId: string
  ok: boolean
  statusCode: number | null
  error: string | null
  body: string | null
}

const formatTimestamp = (value: string | null | undefined): string => {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return value
  }
}

// ============================================================================
// Multi-select "Add forms to reactor" modal
// ============================================================================
interface AddFormsModalProps {
  reactor: CtmReactor
  allForms: MetaForm[]
  allReactors: CtmReactor[]
  onClose: () => void
  onConfirm: (formIds: string[]) => Promise<void>
}

const AddFormsModal = ({
  reactor,
  allForms,
  allReactors,
  onClose,
  onConfirm,
}: AddFormsModalProps) => {
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [saving, setSaving] = useState(false)

  const reactorNameById = useMemo(() => {
    const m = new Map<string, string>()
    for (const r of allReactors) {
      m.set(r.id, r.name || r.ctm_reactor_id)
    }
    return m
  }, [allReactors])

  const candidates = useMemo(() => {
    // Show every form NOT already linked to this reactor.
    // Includes forms currently linked elsewhere — selecting them re-assigns.
    const pool = allForms.filter((f) => f.ctm_form_reactor_id !== reactor.id)
    if (!query.trim()) return pool
    const q = query.trim().toLowerCase()
    return pool.filter(
      (f) =>
        (f.form_name || '').toLowerCase().includes(q) ||
        (f.page_name || '').toLowerCase().includes(q) ||
        f.form_id.toLowerCase().includes(q),
    )
  }, [allForms, reactor.id, query])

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

  return (
    <div
      className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-navy-900 border border-navy-700/60 rounded-2xl shadow-2xl w-full max-w-2xl max-h-[80vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-5 border-b border-navy-700/40">
          <h3 className="text-lg font-semibold text-white">
            Add Meta forms to "{reactor.name || reactor.ctm_reactor_id}"
          </h3>
          <p className="text-xs text-gray-400 mt-1">
            Selected forms will be linked to this reactor and use its URL.
          </p>
        </div>

        <div className="p-4 border-b border-navy-700/40">
          <div className="relative">
            <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by form name, page, or form ID…"
              className="w-full pl-9 pr-3 py-2 bg-navy-800/80 border border-navy-600/40 rounded-xl text-sm text-gray-200 placeholder:text-gray-500 focus:outline-none focus:border-cyan-500/50"
              autoFocus
            />
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2">
          {candidates.length === 0 ? (
            <p className="text-sm text-gray-400 text-center py-8">
              {query ? 'No forms match your search.' : 'All forms are already linked to this reactor.'}
            </p>
          ) : (
            <ul className="space-y-1">
              {candidates.map((form) => {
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
                          ? 'bg-cyan-500/10 border border-cyan-500/40'
                          : 'border border-transparent hover:bg-navy-800/60'
                      }`}
                    >
                      <div
                        className={`w-4 h-4 mt-0.5 rounded border shrink-0 flex items-center justify-center ${
                          isChecked
                            ? 'bg-cyan-500 border-cyan-500'
                            : 'border-gray-500'
                        }`}
                      >
                        {isChecked && <Check className="w-3 h-3 text-white" />}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="text-sm text-white truncate">
                          {form.form_name || form.form_id}
                        </div>
                        <div className="text-[11px] text-gray-500 mt-0.5">
                          {form.page_name || form.page_id || '—'}
                          {currentReactor && (
                            <span className="text-amber-400">
                              {' · currently on '}
                              {currentReactor}
                            </span>
                          )}
                          {hasCustomUrl && (
                            <span className="text-amber-400"> · has custom URL override</span>
                          )}
                        </div>
                      </div>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>

        <div className="p-4 border-t border-navy-700/40 flex items-center justify-between">
          <span className="text-xs text-gray-400">
            {selected.size} selected
            {selected.size > 0 && ` of ${candidates.length} visible`}
          </span>
          <div className="flex items-center gap-2">
            <Button onClick={onClose} variant="secondary" size="sm" disabled={saving}>
              Cancel
            </Button>
            <Button
              onClick={handleConfirm}
              disabled={selected.size === 0 || saving}
              size="sm"
            >
              {saving
                ? 'Adding…'
                : `Add ${selected.size || ''} form${selected.size === 1 ? '' : 's'}`.trim()}
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ============================================================================
// Main component
// ============================================================================
export const MetaFormsSettings = ({
  onFlash,
}: {
  onFlash?: (kind: 'success' | 'error', text: string) => void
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

  const [unassignedOpen, setUnassignedOpen] = useState(true)
  const [customOpen, setCustomOpen] = useState(false)
  const [addFormsReactor, setAddFormsReactor] = useState<CtmReactor | null>(null)
  const [editingCustomUrlFor, setEditingCustomUrlFor] = useState<string | null>(null)
  const [customUrlDraft, setCustomUrlDraft] = useState('')

  const flash = (kind: 'success' | 'error', text: string) => {
    if (onFlash) onFlash(kind, text)
  }

  const loadForms = async () => {
    setLoading(true)
    try {
      const list = await metaFormsApi.listForms()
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
      const list = await metaFormsApi.listCtmReactors()
      setReactors(list)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Failed to load CTM reactors')
    } finally {
      setReactorsLoading(false)
    }
  }

  useEffect(() => {
    loadForms()
    loadReactors()
  }, [])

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
      await metaFormsApi.refreshCtmReactors()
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

  const unassignedForms = useMemo(
    () => forms.filter((f) => !f.ctm_form_reactor_id && !f.ctm_receiver_url),
    [forms],
  )

  const customUrlForms = useMemo(
    () => forms.filter((f) => !f.ctm_form_reactor_id && !!f.ctm_receiver_url),
    [forms],
  )

  const stats = useMemo(() => {
    const reactorsWithUrl = reactors.filter((r) => !!r.receiver_url).length
    const formsLinked = forms.filter((f) => !!f.ctm_form_reactor_id).length
    const forwardingOn = forms.filter((f) => f.forwarding_enabled).length
    return {
      reactorsTotal: reactors.length,
      reactorsWithUrl,
      formsLinked,
      formsUnassigned: unassignedForms.length,
      forwardingOn,
    }
  }, [reactors, forms, unassignedForms])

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
        className="rounded-xl bg-navy-800/40 border border-navy-700/30 p-3"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex items-center flex-wrap gap-2">
              <span className="text-sm text-white truncate">
                {form.form_name || form.form_id}
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] ${
                  form.forwarding_enabled
                    ? 'bg-emerald-500/20 text-emerald-400'
                    : 'bg-gray-500/20 text-gray-400'
                }`}
              >
                {form.forwarding_enabled ? 'Forwarding ON' : 'Off'}
              </span>
              {hasError && (
                <span className="px-2 py-0.5 rounded-full text-[10px] bg-red-500/20 text-red-400 flex items-center gap-1">
                  <AlertCircle className="w-2.5 h-2.5" />
                  {form.forward_error_count} err
                </span>
              )}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-gray-500">
              <span>{form.page_name || form.page_id || '—'}</span>
              <button
                onClick={() => copyToClipboard(form.form_id)}
                className="font-mono hover:text-gray-200 flex items-center gap-1"
                title="Copy form_id"
              >
                {form.form_id}
                <Copy className="w-3 h-3" />
              </button>
              {form.last_forwarded_at && (
                <span>Last: {formatTimestamp(form.last_forwarded_at)}</span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              onClick={() => toggleForwarding(form)}
              disabled={isSaving}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-all disabled:opacity-50 ${
                form.forwarding_enabled
                  ? 'bg-emerald-500/20 text-emerald-400 hover:bg-emerald-500/30'
                  : 'bg-navy-700/60 text-gray-300 hover:bg-navy-700'
              }`}
            >
              {form.forwarding_enabled ? 'Disable' : 'Enable'}
            </button>
            <button
              onClick={() => runTest(form)}
              disabled={isTesting || !form.ctm_receiver_url}
              className="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-cyan-500/15 text-cyan-300 hover:bg-cyan-500/25 transition-all disabled:opacity-50 flex items-center gap-1"
            >
              <PlayCircle className="w-3 h-3" />
              {isTesting ? '…' : 'Test'}
            </button>
            {opts.showUnlinkButton && (
              <button
                onClick={() => unlinkForm(form)}
                disabled={isSaving}
                className="p-1 rounded-lg text-gray-500 hover:text-red-400 hover:bg-red-500/10 disabled:opacity-50"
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
              className="w-full text-xs bg-navy-900/60 border border-navy-600/40 rounded-lg px-2 py-1.5 text-gray-200 focus:outline-none focus:border-cyan-500/50 disabled:opacity-50"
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
                <code className="flex-1 text-[11px] text-gray-400 bg-navy-900/40 rounded-lg px-2 py-1 truncate">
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
          <div className="mt-2 rounded-lg bg-red-500/10 border border-red-500/20 px-2.5 py-1.5 text-[11px] text-red-300 flex items-start gap-2">
            <AlertCircle className="w-3 h-3 mt-0.5 shrink-0" />
            <div className="min-w-0">
              <span className="font-medium">
                Last forward failed
                {form.last_forward_status_code
                  ? ` (HTTP ${form.last_forward_status_code})`
                  : ''}
                {': '}
              </span>
              <span className="text-red-200/80 break-words">
                {form.last_forward_error}
              </span>
            </div>
          </div>
        )}

        {lastResult && (
          <div
            className={`mt-2 rounded-lg px-2.5 py-1.5 text-[11px] border ${
              lastResult.ok
                ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-300'
                : 'bg-red-500/10 border-red-500/20 text-red-300'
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
    <div className="bg-gradient-to-br from-navy-800/80 to-navy-900/50 rounded-3xl p-6 backdrop-blur-sm">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
            <Zap className="w-6 h-6 text-white" />
          </div>
          <div>
            <h3 className="text-lg font-semibold text-white">Meta Forms → CTM</h3>
            <p className="text-sm text-gray-400">
              Map Meta lead forms to CTM FormReactors. Replaces the old Zapier automation.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="px-3 py-2 rounded-xl text-xs text-gray-300 hover:text-white hover:bg-white/5 transition-all flex items-center gap-2 disabled:opacity-50"
            title="Re-scan Meta for new forms"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh Meta
          </button>
          <button
            onClick={handleReactorsSync}
            disabled={reactorsSyncing}
            className="px-3 py-2 rounded-xl text-xs text-gray-300 hover:text-white hover:bg-white/5 transition-all flex items-center gap-2 disabled:opacity-50"
            title="Pull the latest FormReactor list from CTM"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${reactorsSyncing ? 'animate-spin' : ''}`}
            />
            Sync from CTM
          </button>
        </div>
      </div>

      {/* Stat strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-[11px] uppercase tracking-wider text-gray-400">Reactors</p>
          <p className="mt-1 text-2xl font-semibold text-white">
            {stats.reactorsTotal}
          </p>
          <p className="text-[11px] text-gray-500">
            {stats.reactorsWithUrl} with URL
          </p>
        </div>
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-[11px] uppercase tracking-wider text-gray-400">
            Meta forms linked
          </p>
          <p className="mt-1 text-2xl font-semibold text-cyan-400">
            {stats.formsLinked}
          </p>
          <p className="text-[11px] text-gray-500">of {forms.length} total</p>
        </div>
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-[11px] uppercase tracking-wider text-gray-400">
            Unassigned
          </p>
          <p className="mt-1 text-2xl font-semibold text-amber-400">
            {stats.formsUnassigned}
          </p>
        </div>
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-[11px] uppercase tracking-wider text-gray-400">
            Forwarding on
          </p>
          <p className="mt-1 text-2xl font-semibold text-emerald-400">
            {stats.forwardingOn}
          </p>
        </div>
      </div>

      {/* Unassigned forms */}
      {unassignedForms.length > 0 && (
        <div className="mb-6 rounded-2xl border border-amber-500/30 bg-amber-500/5">
          <button
            onClick={() => setUnassignedOpen((v) => !v)}
            className="w-full flex items-center justify-between px-4 py-3 text-left"
          >
            <div className="flex items-center gap-2">
              {unassignedOpen ? (
                <ChevronDown className="w-4 h-4 text-amber-300" />
              ) : (
                <ChevronRight className="w-4 h-4 text-amber-300" />
              )}
              <AlertCircle className="w-4 h-4 text-amber-300" />
              <span className="font-medium text-amber-200">
                Unassigned Meta forms ({unassignedForms.length})
              </span>
            </div>
            <span className="text-[11px] text-amber-200/60">
              Pick a reactor to link each form below
            </span>
          </button>

          {unassignedOpen && (
            <div className="border-t border-amber-500/20 p-3 space-y-2">
              {unassignedForms.map((f) =>
                renderFormRow(f, { showReactorPicker: true }),
              )}
            </div>
          )}
        </div>
      )}

      {/* Reactors list */}
      {reactorsLoading || loading ? (
        <div className="py-12 text-center text-gray-400">
          <div className="animate-spin w-8 h-8 border-2 border-cyan-500 border-t-transparent rounded-full mx-auto"></div>
          <p className="mt-3 text-sm">Loading…</p>
        </div>
      ) : reactors.length === 0 ? (
        <div className="py-12 text-center text-gray-400 rounded-2xl border border-navy-700/40">
          <Link2 className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p className="text-sm">No CTM FormReactors synced yet</p>
          <p className="text-xs mt-1">Click "Sync from CTM" to pull the list.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {reactors.map((r) => {
            const isEditing = editingReactorId === r.id
            const isReactorSaving = savingReactorId === r.id
            const linkedForms = formsByReactor.get(r.id) || []

            return (
              <div
                key={r.id}
                className={`rounded-2xl border overflow-hidden ${
                  r.is_active
                    ? 'bg-navy-800/40 border-navy-700/40'
                    : 'bg-navy-800/20 border-navy-700/20 opacity-60'
                }`}
              >
                {/* Reactor header */}
                <div className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <div className="w-8 h-8 rounded-lg bg-cyan-500/10 border border-cyan-500/20 flex items-center justify-center shrink-0">
                          <Link2 className="w-4 h-4 text-cyan-400" />
                        </div>
                        <h4 className="text-base font-semibold text-white truncate">
                          {r.name || r.ctm_reactor_id}
                        </h4>
                        {!r.is_active && (
                          <span className="text-[10px] uppercase tracking-wider text-gray-500 bg-gray-500/10 px-1.5 py-0.5 rounded-full">
                            inactive
                          </span>
                        )}
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-500/10 text-cyan-300 border border-cyan-500/20">
                          {linkedForms.length} form{linkedForms.length === 1 ? '' : 's'}
                        </span>
                        {!r.receiver_url && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-300 border border-amber-500/20">
                            URL not set
                          </span>
                        )}
                      </div>
                      <div className="mt-1 ml-10 text-[11px] text-gray-500 font-mono truncate">
                        {r.ctm_reactor_id}
                        {r.tracking_source && (
                          <span className="text-gray-600">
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
                        <code className="flex-1 text-[11px] text-gray-400 bg-navy-900/60 rounded-lg px-2 py-1.5 truncate">
                          {r.receiver_url || (
                            <span className="text-gray-500">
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
                            className="p-1.5 rounded-lg text-gray-400 hover:text-red-400 hover:bg-red-500/10 transition-all disabled:opacity-50"
                            title="Remove URL"
                          >
                            <X className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {/* Linked forms list */}
                {linkedForms.length > 0 && (
                  <div className="px-4 pb-3 space-y-2">
                    {linkedForms.map((f) =>
                      renderFormRow(f, { showUnlinkButton: true }),
                    )}
                  </div>
                )}

                {/* Add forms footer */}
                <div className="px-4 py-3 border-t border-navy-700/30 bg-navy-900/20">
                  <button
                    onClick={() => setAddFormsReactor(r)}
                    disabled={!r.receiver_url}
                    className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs text-cyan-300 hover:text-cyan-200 hover:bg-cyan-500/5 transition-all disabled:opacity-50 disabled:cursor-not-allowed border border-dashed border-navy-600/40 hover:border-cyan-500/30"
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
      {customUrlForms.length > 0 && (
        <div className="mt-6 rounded-2xl border border-navy-700/40 bg-navy-800/30">
          <button
            onClick={() => setCustomOpen((v) => !v)}
            className="w-full flex items-center justify-between px-4 py-3 text-left"
          >
            <div className="flex items-center gap-2">
              {customOpen ? (
                <ChevronDown className="w-4 h-4 text-gray-400" />
              ) : (
                <ChevronRight className="w-4 h-4 text-gray-400" />
              )}
              <span className="font-medium text-gray-200">
                Custom URL overrides ({customUrlForms.length})
              </span>
            </div>
            <span className="text-[11px] text-gray-500">
              Forms using a pasted URL outside the reactor picker
            </span>
          </button>

          {customOpen && (
            <div className="border-t border-navy-700/40 p-3 space-y-2">
              {customUrlForms.map((f) =>
                renderFormRow(f, {
                  showReactorPicker: true,
                  showCustomUrlEditor: true,
                }),
              )}
            </div>
          )}
        </div>
      )}

      {/* Add-forms modal */}
      {addFormsReactor && (
        <AddFormsModal
          reactor={addFormsReactor}
          allForms={forms}
          allReactors={reactors}
          onClose={() => setAddFormsReactor(null)}
          onConfirm={(ids) => bulkAssignForms(addFormsReactor, ids)}
        />
      )}
    </div>
  )
}
