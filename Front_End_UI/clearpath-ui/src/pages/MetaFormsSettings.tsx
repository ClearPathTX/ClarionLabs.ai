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
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { metaFormsApi, type MetaForm, type LinkedAd } from '../services/metaFormsApi'

interface TestState {
  formId: string
  ok: boolean
  statusCode: number | null
  error: string | null
  body: string | null
}

interface AdsState {
  loading: boolean
  ads: Array<{
    ad_id: string | null
    ad_name: string | null
    adset_name: string | null
    campaign_name: string | null
  }>
  error: string | null
}

const formatTimestamp = (value: string | null | undefined): string => {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return value
  }
}

export const MetaFormsSettings = ({
  onFlash,
}: {
  onFlash?: (kind: 'success' | 'error', text: string) => void
}) => {
  const [forms, setForms] = useState<MetaForm[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [editingUrlFor, setEditingUrlFor] = useState<string | null>(null)
  const [urlDraft, setUrlDraft] = useState('')
  const [savingId, setSavingId] = useState<string | null>(null)
  const [testing, setTesting] = useState<string | null>(null)
  const [testResult, setTestResult] = useState<TestState | null>(null)
  const [expandedAdsFor, setExpandedAdsFor] = useState<string | null>(null)
  const [adsByForm, setAdsByForm] = useState<Record<string, AdsState>>({})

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

  useEffect(() => {
    loadForms()
  }, [])

  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      await metaFormsApi.refresh()
      flash('success', 'Discovery queued — list will update shortly')
      setTimeout(loadForms, 1500)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Refresh failed')
    } finally {
      setRefreshing(false)
    }
  }

  const startEditUrl = (form: MetaForm) => {
    setEditingUrlFor(form.form_id)
    setUrlDraft(form.ctm_receiver_url || '')
  }

  const cancelEditUrl = () => {
    setEditingUrlFor(null)
    setUrlDraft('')
  }

  const saveUrl = async (form: MetaForm) => {
    setSavingId(form.form_id)
    try {
      const updated = await metaFormsApi.updateForm(form.form_id, {
        ctm_receiver_url: urlDraft.trim(),
      })
      setForms((prev) => prev.map((f) => (f.form_id === form.form_id ? updated : f)))
      setEditingUrlFor(null)
      setUrlDraft('')
      flash('success', `Saved URL for ${form.form_name || form.form_id}`)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSavingId(null)
    }
  }

  const clearUrl = async (form: MetaForm) => {
    if (!confirm(`Remove CTM URL from "${form.form_name || form.form_id}"?`)) return
    setSavingId(form.form_id)
    try {
      const updated = await metaFormsApi.updateForm(form.form_id, {
        ctm_receiver_url: '',
      })
      setForms((prev) => prev.map((f) => (f.form_id === form.form_id ? updated : f)))
      flash('success', 'URL cleared')
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Clear failed')
    } finally {
      setSavingId(null)
    }
  }

  const toggleForwarding = async (form: MetaForm) => {
    const next = !form.forwarding_enabled
    if (next && !form.ctm_receiver_url) {
      flash('error', 'Add a CTM URL before enabling forwarding')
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
      flash(result.ok ? 'success' : 'error', result.ok ? 'Test succeeded' : `Test failed: ${result.error || result.status_code}`)
    } catch (e) {
      flash('error', e instanceof Error ? e.message : 'Test failed')
    } finally {
      setTesting(null)
    }
  }

  const toggleAdsExpand = async (form: MetaForm) => {
    const isOpen = expandedAdsFor === form.form_id
    if (isOpen) {
      setExpandedAdsFor(null)
      return
    }
    setExpandedAdsFor(form.form_id)
    if (!adsByForm[form.form_id]) {
      setAdsByForm((prev) => ({
        ...prev,
        [form.form_id]: { loading: true, ads: [], error: null },
      }))
      try {
        const resp = await metaFormsApi.getAds(form.form_id)
        setAdsByForm((prev) => ({
          ...prev,
          [form.form_id]: { loading: false, ads: resp.ads, error: null },
        }))
      } catch (e) {
        setAdsByForm((prev) => ({
          ...prev,
          [form.form_id]: {
            loading: false,
            ads: [],
            error: e instanceof Error ? e.message : 'Failed to load ads',
          },
        }))
      }
    }
  }

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text).catch(() => {})
  }

  const stats = useMemo(() => {
    const total = forms.length
    const enabled = forms.filter((f) => f.forwarding_enabled).length
    const errored = forms.filter((f) => (f.forward_error_count || 0) > 0).length
    return { total, enabled, errored }
  }, [forms])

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
              Attach a CallTrackingMetrics FormReactor URL to each Meta lead form. Replaces the old Zapier automation.
            </p>
          </div>
        </div>
        <button
          onClick={handleRefresh}
          disabled={refreshing}
          className="px-3 py-2 rounded-xl text-sm text-gray-300 hover:text-white hover:bg-white/5 transition-all flex items-center gap-2 disabled:opacity-50"
          title="Re-scan Meta for new forms"
        >
          <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-3 gap-3 mb-6">
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-xs uppercase tracking-wider text-gray-400">Total forms</p>
          <p className="mt-1 text-2xl font-semibold text-white">{stats.total}</p>
        </div>
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-xs uppercase tracking-wider text-gray-400">Forwarding on</p>
          <p className="mt-1 text-2xl font-semibold text-emerald-400">{stats.enabled}</p>
        </div>
        <div className="rounded-2xl bg-navy-700/40 p-4">
          <p className="text-xs uppercase tracking-wider text-gray-400">With errors</p>
          <p className="mt-1 text-2xl font-semibold text-red-400">{stats.errored}</p>
        </div>
      </div>

      {loading ? (
        <div className="py-12 text-center text-gray-400">
          <div className="animate-spin w-8 h-8 border-2 border-cyan-500 border-t-transparent rounded-full mx-auto"></div>
          <p className="mt-3 text-sm">Loading Meta forms…</p>
        </div>
      ) : forms.length === 0 ? (
        <div className="py-12 text-center text-gray-400">
          <Zap className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p className="text-sm">No Meta forms discovered yet</p>
          <p className="text-xs mt-1">Click Refresh to scan your connected Meta pages.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {forms.map((form) => {
            const isEditingUrl = editingUrlFor === form.form_id
            const isSaving = savingId === form.form_id
            const isTesting = testing === form.form_id
            const isExpanded = expandedAdsFor === form.form_id
            const adsState = adsByForm[form.form_id]
            const hasError = (form.forward_error_count || 0) > 0 && !form.last_forwarded_at
            const lastResult: TestState | null =
              testResult && testResult.formId === form.form_id ? testResult : null

            return (
              <div
                key={form.id}
                className="bg-navy-700/50 rounded-2xl p-4 border border-navy-600/30"
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="text-white font-medium truncate">
                        {form.form_name || `Form ${form.form_id}`}
                      </h4>
                      <span
                        className={`px-2 py-0.5 rounded-full text-xs ${
                          form.forwarding_enabled
                            ? 'bg-emerald-500/20 text-emerald-400'
                            : 'bg-gray-500/20 text-gray-400'
                        }`}
                      >
                        {form.forwarding_enabled ? 'Forwarding ON' : 'Off'}
                      </span>
                      {hasError && (
                        <span className="px-2 py-0.5 rounded-full text-xs bg-red-500/20 text-red-400 flex items-center gap-1">
                          <AlertCircle className="w-3 h-3" />
                          {form.forward_error_count} error{form.forward_error_count === 1 ? '' : 's'}
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-gray-400">
                      <span>
                        <span className="text-gray-500">Page:</span>{' '}
                        {form.page_name || form.page_id || '—'}
                      </span>
                      <button
                        onClick={() => copyToClipboard(form.form_id)}
                        className="flex items-center gap-1 hover:text-gray-200"
                        title="Copy form_id"
                      >
                        <span className="text-gray-500">ID:</span>
                        <code className="font-mono">{form.form_id}</code>
                        <Copy className="w-3 h-3" />
                      </button>
                      <span>
                        <span className="text-gray-500">Last forwarded:</span>{' '}
                        {formatTimestamp(form.last_forwarded_at)}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      onClick={() => toggleForwarding(form)}
                      disabled={isSaving}
                      className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-all disabled:opacity-50 ${
                        form.forwarding_enabled
                          ? 'bg-emerald-500/20 text-emerald-400 hover:bg-emerald-500/30'
                          : 'bg-navy-600/60 text-gray-300 hover:bg-navy-600'
                      }`}
                    >
                      {form.forwarding_enabled ? 'Disable' : 'Enable'}
                    </button>
                    <button
                      onClick={() => runTest(form)}
                      disabled={isTesting || !form.ctm_receiver_url}
                      className="px-3 py-1.5 rounded-xl text-xs font-medium bg-cyan-500/20 text-cyan-300 hover:bg-cyan-500/30 transition-all disabled:opacity-50 flex items-center gap-1"
                    >
                      <PlayCircle className="w-3.5 h-3.5" />
                      {isTesting ? 'Testing…' : 'Test'}
                    </button>
                  </div>
                </div>

                <div className="mt-3">
                  <label className="text-xs text-gray-400 mb-1 block">
                    CTM FormReactor URL
                  </label>
                  {isEditingUrl ? (
                    <div className="flex items-center gap-2">
                      <Input
                        value={urlDraft}
                        onChange={(e) => setUrlDraft(e.target.value)}
                        placeholder="https://api.calltrackingmetrics.com/api/v1/formreactor/FRA..."
                        className="flex-1"
                      />
                      <Button
                        onClick={() => saveUrl(form)}
                        disabled={isSaving}
                        size="sm"
                      >
                        {isSaving ? 'Saving…' : 'Save'}
                      </Button>
                      <Button onClick={cancelEditUrl} disabled={isSaving} size="sm" variant="secondary">
                        Cancel
                      </Button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2">
                      <code className="flex-1 text-xs text-gray-300 bg-navy-800/60 rounded-lg px-3 py-2 truncate">
                        {form.ctm_receiver_url || <span className="text-gray-500">Not set</span>}
                      </code>
                      <Button onClick={() => startEditUrl(form)} size="sm" variant="secondary">
                        {form.ctm_receiver_url ? 'Edit' : 'Set URL'}
                      </Button>
                      {form.ctm_receiver_url && (
                        <button
                          onClick={() => clearUrl(form)}
                          disabled={isSaving}
                          className="p-1.5 rounded-lg text-gray-400 hover:text-red-400 hover:bg-red-500/10 transition-all disabled:opacity-50"
                          title="Remove URL"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  )}
                </div>

                {form.last_forward_error && (
                  <div className="mt-3 rounded-xl bg-red-500/10 border border-red-500/20 px-3 py-2 text-xs text-red-300 flex items-start gap-2">
                    <AlertCircle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                    <div className="min-w-0">
                      <div className="font-medium">
                        Last forward failed
                        {form.last_forward_status_code
                          ? ` (HTTP ${form.last_forward_status_code})`
                          : ''}
                      </div>
                      <div className="mt-0.5 text-red-200/80 break-words">
                        {form.last_forward_error}
                      </div>
                    </div>
                  </div>
                )}

                {lastResult && (
                  <div
                    className={`mt-3 rounded-xl px-3 py-2 text-xs border ${
                      lastResult.ok
                        ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-300'
                        : 'bg-red-500/10 border-red-500/20 text-red-300'
                    }`}
                  >
                    <div className="flex items-center gap-2 font-medium">
                      {lastResult.ok ? (
                        <Check className="w-3.5 h-3.5" />
                      ) : (
                        <AlertCircle className="w-3.5 h-3.5" />
                      )}
                      Test {lastResult.ok ? 'succeeded' : 'failed'}
                      {lastResult.statusCode ? ` (HTTP ${lastResult.statusCode})` : ''}
                    </div>
                    {lastResult.body && (
                      <pre className="mt-1 whitespace-pre-wrap break-words opacity-80">
                        {lastResult.body.slice(0, 400)}
                      </pre>
                    )}
                  </div>
                )}

                <div className="mt-3">
                  <button
                    onClick={() => toggleAdsExpand(form)}
                    className="flex items-center gap-1 text-xs text-gray-400 hover:text-gray-200"
                  >
                    {isExpanded ? (
                      <ChevronDown className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5" />
                    )}
                    Attached ads
                    {form.linked_ads && form.linked_ads.length > 0 && (
                      <span className="text-gray-500">(seen: {form.linked_ads.length})</span>
                    )}
                  </button>
                  {isExpanded && (
                    <div className="mt-2 rounded-xl bg-navy-800/40 p-3 text-xs">
                      {adsState?.loading ? (
                        <p className="text-gray-400">Loading ads from Meta…</p>
                      ) : adsState?.error ? (
                        <p className="text-red-400">{adsState.error}</p>
                      ) : (
                        <>
                          <p className="text-gray-400 mb-2">
                            Live from Meta ({adsState?.ads.length ?? 0})
                          </p>
                          {(adsState?.ads.length ?? 0) === 0 ? (
                            <p className="text-gray-500">No ads currently attached in Meta.</p>
                          ) : (
                            <ul className="space-y-1">
                              {adsState!.ads.map((ad) => (
                                <li key={ad.ad_id || Math.random()} className="text-gray-300">
                                  <span className="text-white">{ad.ad_name || '(unnamed)'}</span>
                                  {ad.campaign_name && (
                                    <span className="text-gray-500"> · {ad.campaign_name}</span>
                                  )}
                                </li>
                              ))}
                            </ul>
                          )}
                          {form.linked_ads && form.linked_ads.length > 0 && (
                            <>
                              <p className="text-gray-400 mt-3 mb-1">Observed from incoming leads</p>
                              <ul className="space-y-1">
                                {form.linked_ads.map((ad: LinkedAd, i) => (
                                  <li key={`${ad.ad_id}-${i}`} className="text-gray-300">
                                    <span className="text-white">{ad.ad_name || ad.ad_id || '(unnamed)'}</span>
                                    {ad.campaign_name && (
                                      <span className="text-gray-500"> · {ad.campaign_name}</span>
                                    )}
                                    {ad.last_seen_at && (
                                      <span className="text-gray-500"> · last {formatTimestamp(ad.last_seen_at)}</span>
                                    )}
                                  </li>
                                ))}
                              </ul>
                            </>
                          )}
                        </>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
