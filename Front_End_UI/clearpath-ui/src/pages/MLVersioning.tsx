import { useState, useEffect, useCallback } from 'react'
import { mlVersioningApi } from '../services/mlVersioningApi'
import type { ModelVersion, ABTest, ABTestResults, CreateABTestPayload } from '../services/mlVersioningApi'

const MODEL_TYPES = ['lead', 'creative', 'fatigue', 'demographic', 'anomaly']

const STATUS_BADGE: Record<string, string> = {
  registered: 'badge-neutral',
  active: 'badge-success',
  archived: 'badge-ghost',
  deprecated: 'badge-error',
  draft: 'badge-neutral',
  running: 'badge-info',
  completed: 'badge-success',
  cancelled: 'badge-error',
  paused: 'badge-warning',
}

function badge(status: string) {
  return `badge badge-sm ${STATUS_BADGE[status] ?? 'badge-neutral'}`
}

function fmtDate(s: string | null) {
  if (!s) return '—'
  return new Date(s).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function fmtMetrics(m: Record<string, unknown> | null): string {
  if (!m || Object.keys(m).length === 0) return '—'
  const pairs = Object.entries(m)
    .filter(([, v]) => typeof v === 'number')
    .slice(0, 3)
    .map(([k, v]) => `${k}: ${(v as number).toFixed(3)}`)
  return pairs.join('  ·  ') || JSON.stringify(m).slice(0, 60)
}

// ─── Versions Tab ─────────────────────────────────────────────────────────────

function VersionsTab() {
  const [modelType, setModelType] = useState('lead')
  const [versions, setVersions] = useState<ModelVersion[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [activating, setActivating] = useState<number | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await mlVersioningApi.listVersions(modelType)
      setVersions(data.versions)
    } catch (e) {
      setError(String(e))
    } finally {
      setLoading(false)
    }
  }, [modelType])

  useEffect(() => { load() }, [load])

  async function activate(v: ModelVersion) {
    if (!confirm(`Activate version ${v.version_string} for ${modelType}? This will archive the current active version.`)) return
    setActivating(v.id)
    try {
      await mlVersioningApi.activateVersion(modelType, v.id)
      await load()
    } catch (e) {
      alert(`Error: ${e}`)
    } finally {
      setActivating(null)
    }
  }

  return (
    <div className="space-y-4">
      {/* Model type selector */}
      <div className="flex gap-2 flex-wrap">
        {MODEL_TYPES.map(t => (
          <button
            key={t}
            onClick={() => setModelType(t)}
            className={`btn btn-sm ${modelType === t ? 'btn-primary' : 'btn-outline'}`}
          >
            {t}
          </button>
        ))}
        <button onClick={load} className="btn btn-sm btn-ghost ml-auto">↻ Refresh</button>
      </div>

      {error && <div className="alert alert-error text-sm">{error}</div>}

      {loading ? (
        <div className="flex justify-center py-8"><span className="loading loading-spinner" /></div>
      ) : versions.length === 0 ? (
        <div className="text-center text-base-content/50 py-8">
          No versions registered yet. Trigger training to create the first version.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="table table-sm w-full">
            <thead>
              <tr>
                <th>Version</th>
                <th>Status</th>
                <th>Metrics</th>
                <th>Trained</th>
                <th>Duration</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {versions.map(v => (
                <tr key={v.id} className={v.is_active ? 'bg-success/10' : ''}>
                  <td className="font-mono font-medium">
                    {v.version_string}
                    {v.is_active && <span className="ml-2 badge badge-success badge-xs">active</span>}
                  </td>
                  <td><span className={badge(v.status)}>{v.status}</span></td>
                  <td className="text-xs text-base-content/70 max-w-xs truncate">{fmtMetrics(v.metrics)}</td>
                  <td className="text-xs">{fmtDate(v.training_completed_at)}</td>
                  <td className="text-xs">{v.training_duration_seconds ? `${v.training_duration_seconds}s` : '—'}</td>
                  <td>
                    {!v.is_active && (
                      <button
                        onClick={() => activate(v)}
                        disabled={activating === v.id}
                        className="btn btn-xs btn-outline"
                      >
                        {activating === v.id ? <span className="loading loading-spinner loading-xs" /> : 'Activate'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// ─── A/B Tests Tab ────────────────────────────────────────────────────────────

function ABTestsTab() {
  const [tests, setTests] = useState<ABTest[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [results, setResults] = useState<ABTestResults | null>(null)
  const [resultsLoading, setResultsLoading] = useState(false)
  const [showCreate, setShowCreate] = useState(false)
  const [actionPending, setActionPending] = useState<number | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await mlVersioningApi.listTests()
      setTests(data.tests)
    } catch (e) {
      setError(String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function viewResults(testId: number) {
    setResultsLoading(true)
    setResults(null)
    try {
      const r = await mlVersioningApi.getTestResults(testId)
      setResults(r)
    } catch (e) {
      alert(`Error: ${e}`)
    } finally {
      setResultsLoading(false)
    }
  }

  async function action(testId: number, fn: (id: number) => Promise<unknown>) {
    setActionPending(testId)
    try {
      await fn(testId)
      await load()
    } catch (e) {
      alert(`Error: ${e}`)
    } finally {
      setActionPending(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-between items-center">
        <button onClick={load} className="btn btn-sm btn-ghost">↻ Refresh</button>
        <button onClick={() => setShowCreate(v => !v)} className="btn btn-sm btn-primary">
          {showCreate ? 'Cancel' : '+ New A/B Test'}
        </button>
      </div>

      {showCreate && <CreateTestForm onCreated={async () => { setShowCreate(false); await load() }} />}

      {error && <div className="alert alert-error text-sm">{error}</div>}

      {loading ? (
        <div className="flex justify-center py-8"><span className="loading loading-spinner" /></div>
      ) : tests.length === 0 ? (
        <div className="text-center text-base-content/50 py-8">No A/B tests yet.</div>
      ) : (
        <div className="space-y-2">
          {tests.map(t => (
            <div key={t.id} className="card card-bordered bg-base-100 shadow-sm">
              <div className="card-body p-4">
                <div className="flex flex-wrap justify-between items-start gap-2">
                  <div>
                    <div className="font-semibold">{t.test_name}</div>
                    <div className="text-xs text-base-content/60">
                      {t.model_type} · control v{t.control_version_id} vs treatment v{t.treatment_version_id} · {t.treatment_split_pct}% traffic to treatment
                    </div>
                    {t.started_at && (
                      <div className="text-xs text-base-content/50 mt-0.5">
                        Started {fmtDate(t.started_at)}{t.ended_at ? ` · Ended ${fmtDate(t.ended_at)}` : ''}
                      </div>
                    )}
                    {t.improvement_pct != null && (
                      <div className={`text-xs mt-1 font-medium ${t.improvement_pct > 0 ? 'text-success' : 'text-error'}`}>
                        {t.improvement_pct > 0 ? '+' : ''}{t.improvement_pct.toFixed(1)}% MAE · p={t.p_value?.toFixed(3) ?? '?'} · {t.is_statistically_significant ? '✓ significant' : 'not significant'}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className={badge(t.status)}>{t.status}</span>
                    {t.status === 'draft' && (
                      <button onClick={() => action(t.id, mlVersioningApi.startTest)} disabled={actionPending === t.id} className="btn btn-xs btn-success">
                        {actionPending === t.id ? <span className="loading loading-spinner loading-xs" /> : 'Start'}
                      </button>
                    )}
                    {t.status === 'running' && (
                      <button onClick={() => action(t.id, mlVersioningApi.stopTest)} disabled={actionPending === t.id} className="btn btn-xs btn-warning">
                        {actionPending === t.id ? <span className="loading loading-spinner loading-xs" /> : 'Stop'}
                      </button>
                    )}
                    {['draft', 'running', 'paused'].includes(t.status) && (
                      <button onClick={() => action(t.id, mlVersioningApi.cancelTest)} disabled={actionPending === t.id} className="btn btn-xs btn-error btn-outline">
                        Cancel
                      </button>
                    )}
                    <button onClick={() => viewResults(t.id)} className="btn btn-xs btn-outline">
                      {resultsLoading ? <span className="loading loading-spinner loading-xs" /> : 'Results'}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {results && <ResultsModal results={results} onClose={() => setResults(null)} />}
    </div>
  )
}

// ─── Create Test Form ─────────────────────────────────────────────────────────

function CreateTestForm({ onCreated }: { onCreated: () => void }) {
  const [form, setForm] = useState<CreateABTestPayload>({
    model_type: 'lead',
    test_name: '',
    control_version_id: 0,
    treatment_version_id: 0,
    split_pct: 50,
    primary_metric: 'mae',
    min_sample_size: 100,
  })
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  async function submit() {
    if (!form.test_name || !form.control_version_id || !form.treatment_version_id) {
      setErr('Test name, control version ID, and treatment version ID are required.')
      return
    }
    setSaving(true)
    setErr(null)
    try {
      await mlVersioningApi.createTest(form)
      onCreated()
    } catch (e) {
      setErr(String(e))
    } finally {
      setSaving(false)
    }
  }

  const set = (k: keyof CreateABTestPayload, v: unknown) => setForm(f => ({ ...f, [k]: v }))

  return (
    <div className="card card-bordered bg-base-200 p-4 space-y-3">
      <div className="text-sm font-semibold">New A/B Test</div>
      {err && <div className="alert alert-error text-sm py-2">{err}</div>}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="label label-text text-xs">Model Type</label>
          <select className="select select-sm select-bordered w-full" value={form.model_type} onChange={e => set('model_type', e.target.value)}>
            {MODEL_TYPES.map(t => <option key={t}>{t}</option>)}
          </select>
        </div>
        <div>
          <label className="label label-text text-xs">Test Name</label>
          <input className="input input-sm input-bordered w-full" value={form.test_name} onChange={e => set('test_name', e.target.value)} placeholder="e.g. LightGBM v1.1 vs v1.2" />
        </div>
        <div>
          <label className="label label-text text-xs">Control Version ID</label>
          <input type="number" className="input input-sm input-bordered w-full" value={form.control_version_id || ''} onChange={e => set('control_version_id', parseInt(e.target.value))} placeholder="ID from Versions tab" />
        </div>
        <div>
          <label className="label label-text text-xs">Treatment Version ID</label>
          <input type="number" className="input input-sm input-bordered w-full" value={form.treatment_version_id || ''} onChange={e => set('treatment_version_id', parseInt(e.target.value))} placeholder="ID from Versions tab" />
        </div>
        <div>
          <label className="label label-text text-xs">Traffic to Treatment (%)</label>
          <input type="number" min={1} max={99} className="input input-sm input-bordered w-full" value={form.split_pct} onChange={e => set('split_pct', parseInt(e.target.value))} />
        </div>
        <div>
          <label className="label label-text text-xs">Min Sample Size (per arm)</label>
          <input type="number" className="input input-sm input-bordered w-full" value={form.min_sample_size} onChange={e => set('min_sample_size', parseInt(e.target.value))} />
        </div>
      </div>
      <div className="flex justify-end">
        <button onClick={submit} disabled={saving} className="btn btn-sm btn-primary">
          {saving ? <span className="loading loading-spinner loading-xs" /> : 'Create Test'}
        </button>
      </div>
    </div>
  )
}

// ─── Results Modal ────────────────────────────────────────────────────────────

function ResultsModal({ results: r, onClose }: { results: ABTestResults; onClose: () => void }) {
  const impColor = r.improvement_pct == null ? '' : r.improvement_pct > 0 ? 'text-success' : 'text-error'

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="card bg-base-100 shadow-xl w-full max-w-xl mx-4">
        <div className="card-body space-y-4">
          <div className="flex justify-between items-start">
            <div>
              <div className="font-bold text-lg">{r.test_name}</div>
              <div className="text-sm text-base-content/60">{r.model_type} · <span className={badge(r.status)}>{r.status}</span></div>
            </div>
            <button onClick={onClose} className="btn btn-sm btn-ghost">✕</button>
          </div>

          <div className="grid grid-cols-2 gap-4">
            {(['control', 'treatment'] as const).map(arm => {
              const a = r[arm]
              return (
                <div key={arm} className="bg-base-200 rounded p-3 space-y-1">
                  <div className="text-xs font-semibold uppercase tracking-wide">{arm} (v{a.version_id})</div>
                  <div className="text-xs">Predictions: <span className="font-mono">{a.n_total}</span></div>
                  <div className="text-xs">With actuals: <span className="font-mono">{a.n_with_actuals}</span></div>
                  <div className="text-xs">MAE: <span className="font-mono">{a.mae?.toFixed(3) ?? '—'}</span></div>
                  <div className="text-xs">RMSE: <span className="font-mono">{a.rmse?.toFixed(3) ?? '—'}</span></div>
                </div>
              )
            })}
          </div>

          <div className="space-y-1 text-sm">
            {r.improvement_pct != null && (
              <div>MAE improvement: <span className={`font-bold ${impColor}`}>{r.improvement_pct > 0 ? '+' : ''}{r.improvement_pct.toFixed(2)}%</span></div>
            )}
            {r.p_value != null && (
              <div>p-value: <span className="font-mono">{r.p_value.toFixed(4)}</span> · {r.is_statistically_significant ? <span className="text-success font-medium">statistically significant</span> : <span className="text-warning">not significant</span>}</div>
            )}
            <div>Min sample size met: {r.meets_min_sample_size ? <span className="text-success">Yes</span> : <span className="text-warning">No</span>}</div>
          </div>

          <div className="alert alert-info text-sm py-2">
            <span>💡 {r.recommendation}</span>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export function MLVersioning() {
  const [tab, setTab] = useState<'versions' | 'abtests'>('versions')

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold">ML Model Versioning</h1>
        <p className="text-base-content/60 text-sm mt-1">
          Manage trained model versions, promote to production, and run A/B tests to compare performance.
        </p>
      </div>

      <div className="tabs tabs-boxed w-fit">
        <button className={`tab ${tab === 'versions' ? 'tab-active' : ''}`} onClick={() => setTab('versions')}>Model Versions</button>
        <button className={`tab ${tab === 'abtests' ? 'tab-active' : ''}`} onClick={() => setTab('abtests')}>A/B Tests</button>
      </div>

      <div className="card bg-base-100 shadow border border-base-300">
        <div className="card-body">
          {tab === 'versions' ? <VersionsTab /> : <ABTestsTab />}
        </div>
      </div>
    </div>
  )
}
