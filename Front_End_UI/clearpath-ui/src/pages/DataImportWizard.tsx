import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Upload, FileArchive, FileSpreadsheet, CheckCircle2, AlertTriangle,
  ChevronRight, ArrowLeft, ArrowRight, Loader2, X, Info, Database,
  Users, Building2, UserCircle, Download, RotateCcw, Briefcase, Clock,
  BookOpen, Save, Trash2, History,
} from 'lucide-react'
import { CRMLayout, getCrmBase, GlassCard } from '../components/crm'
import {
  importWizardApi,
} from '../services/crmApi'
import type {
  ImportAnalysisResponse,
  ConfirmedFieldMapping,
  ObjectImportConfig,
  ImportExecuteResponse,
  ObjectImportResult,
  ImportJobStatus,
  ImportJobSummary,
  MappingTemplate,
} from '../services/crmApi'

// =============================================================================
// CONSTANTS
// =============================================================================

const STEPS = ['Upload', 'Detected Objects', 'Field Mapping', 'Import']

const OBJECT_ICONS: Record<string, typeof Users> = {
  lead: UserCircle,
  contact: Users,
  account: Building2,
  opportunity: Briefcase,
}

const OBJECT_LABELS: Record<string, string> = {
  lead: 'Prospects',
  contact: 'Contacts',
  account: 'Accounts',
  opportunity: 'Opportunities',
}

const ACTION_COLORS: Record<string, string> = {
  map: 'text-emerald-400',
  custom: 'text-cyan-400',
  skip: 'text-gray-500',
}

const TYPE_OPTIONS = ['text', 'number', 'date', 'dropdown', 'multi_select', 'checkbox', 'currency']

const POLL_INTERVAL_MS = 3000

// =============================================================================
// MAIN COMPONENT
// =============================================================================

export default function DataImportWizard() {
  const navigate = useNavigate()
  const base = getCrmBase()

  const [step, setStep] = useState(0)
  const [file, setFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
  const [executing, setExecuting] = useState(false)
  const [error, setError] = useState('')

  // Progress state
  const [uploadPhase, setUploadPhase] = useState<'uploading' | 'analyzing' | ''>('')
  const [uploadPct, setUploadPct] = useState(0)

  // Analysis state
  const [analysis, setAnalysis] = useState<ImportAnalysisResponse | null>(null)
  const [includedObjects, setIncludedObjects] = useState<Record<string, boolean>>({})
  const [modes, setModes] = useState<Record<string, 'insert' | 'upsert'>>({})

  // Mapping state — keyed by filename
  const [mappings, setMappings] = useState<Record<string, ConfirmedFieldMapping[]>>({})
  const [activeTab, setActiveTab] = useState('')

  // Results state
  const [results, setResults] = useState<ImportExecuteResponse | null>(null)

  // Async import state
  const [_jobId, setJobId] = useState<string | null>(null)
  const [isImporting, setIsImporting] = useState(false)
  const [jobStatus, setJobStatus] = useState<ImportJobStatus | null>(null)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Elapsed time counter
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const elapsedRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Job history + mapping templates
  const [recentJobs, setRecentJobs] = useState<ImportJobSummary[]>([])
  const [templates, setTemplates] = useState<MappingTemplate[]>([])
  const [showSaveTemplate, setShowSaveTemplate] = useState(false)
  const [templateName, setTemplateName] = useState('')
  const [savingTemplate, setSavingTemplate] = useState(false)

  // Load job history + templates on mount
  useEffect(() => {
    importWizardApi.listJobs(1, 10).then(r => setRecentJobs(r.jobs)).catch(() => {})
    importWizardApi.listTemplates().then(setTemplates).catch(() => {})
  }, [])

  const refreshHistory = useCallback(() => {
    importWizardApi.listJobs(1, 10).then(r => setRecentJobs(r.jobs)).catch(() => {})
  }, [])

  // Clean up intervals on unmount
  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current)
      if (elapsedRef.current) clearInterval(elapsedRef.current)
    }
  }, [])

  // -------------------------------------------------------------------------
  // STEP 1: UPLOAD
  // -------------------------------------------------------------------------

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragging(false)
    const f = e.dataTransfer.files?.[0]
    if (f && (f.name.endsWith('.zip') || f.name.endsWith('.csv') || f.name.endsWith('.ZIP') || f.name.endsWith('.CSV'))) {
      setFile(f)
      setError('')
    } else {
      setError('Please upload a ZIP or CSV file')
    }
  }, [])

  const handleFileSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (f) {
      setFile(f)
      setError('')
    }
  }, [])

  const handleAnalyze = useCallback(async () => {
    if (!file) return
    setAnalyzing(true)
    setUploadPhase('uploading')
    setUploadPct(0)
    setError('')
    try {
      const res = await importWizardApi.analyze(file, (phase, pct) => {
        setUploadPhase(phase)
        setUploadPct(pct)
      })
      setAnalysis(res)
      // Initialize included objects + modes
      const inc: Record<string, boolean> = {}
      const mds: Record<string, 'insert' | 'upsert'> = {}
      const maps: Record<string, ConfirmedFieldMapping[]> = {}
      for (const obj of res.detected_objects) {
        inc[obj.filename] = true
        mds[obj.filename] = 'upsert'
        maps[obj.filename] = obj.mappings.map(m => ({
          source_column: m.source_column,
          action: m.action as 'map' | 'custom' | 'skip',
          target_field: m.suggested_target || undefined,
          custom_field_label: m.action === 'custom' ? humanize(m.source_column) : undefined,
          custom_field_type: m.action === 'custom' ? m.inferred_type : undefined,
        }))
      }
      setIncludedObjects(inc)
      setModes(mds)
      setMappings(maps)
      if (res.detected_objects.length > 0) {
        setActiveTab(res.detected_objects[0].filename)
      }
      setStep(1)
    } catch (e: any) {
      setError(e.message || 'Analysis failed')
    } finally {
      setAnalyzing(false)
    }
  }, [file])

  // -------------------------------------------------------------------------
  // STEP 3: EXECUTE (async with polling)
  // -------------------------------------------------------------------------

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
    if (elapsedRef.current) {
      clearInterval(elapsedRef.current)
      elapsedRef.current = null
    }
  }, [])

  const startPolling = useCallback((id: string) => {
    // Clear any existing intervals
    stopPolling()

    // Start elapsed timer
    setElapsedSeconds(0)
    elapsedRef.current = setInterval(() => {
      setElapsedSeconds(prev => prev + 1)
    }, 1000)

    // Poll for status
    pollRef.current = setInterval(async () => {
      try {
        const status = await importWizardApi.status(id)
        setJobStatus(status)

        if (status.status === 'completed') {
          stopPolling()
          setIsImporting(false)
          refreshHistory()
          if (status.results) {
            setResults(status.results)
            setStep(3)
          }
        } else if (status.status === 'failed') {
          stopPolling()
          setIsImporting(false)
          refreshHistory()
          setError(status.error_message || 'Import failed')
        }
      } catch (e: any) {
        // Don't stop polling on transient errors — just log
        console.error('Poll error:', e)
      }
    }, POLL_INTERVAL_MS)
  }, [stopPolling])

  const handleExecute = useCallback(async () => {
    if (!analysis) return
    setExecuting(true)
    setError('')
    try {
      const objects: ObjectImportConfig[] = analysis.detected_objects
        .filter(obj => includedObjects[obj.filename])
        .map(obj => ({
          object_type: obj.object_type,
          filename: obj.filename,
          mode: modes[obj.filename] || 'upsert',
          mappings: mappings[obj.filename] || [],
        }))

      const res = await importWizardApi.execute({
        session_id: analysis.session_id,
        objects,
      })

      // Async flow: API returns job_id, enter polling state
      setJobId(res.job_id)
      setIsImporting(true)
      setJobStatus(null)
      startPolling(res.job_id)
    } catch (e: any) {
      setError(e.message || 'Import failed')
    } finally {
      setExecuting(false)
    }
  }, [analysis, includedObjects, modes, mappings, startPolling])

  // -------------------------------------------------------------------------
  // TEMPLATE HELPERS
  // -------------------------------------------------------------------------

  const handleSaveTemplate = useCallback(async () => {
    if (!analysis || !templateName.trim()) return
    setSavingTemplate(true)
    try {
      // Build mappings keyed by object_type
      const byType: Record<string, ConfirmedFieldMapping[]> = {}
      for (const obj of analysis.detected_objects) {
        if (includedObjects[obj.filename]) {
          byType[obj.object_type] = mappings[obj.filename] || []
        }
      }
      const saved = await importWizardApi.saveTemplate(
        templateName.trim(),
        analysis.source_crm || null,
        byType,
      )
      setTemplates(prev => {
        const filtered = prev.filter(t => t.id !== saved.id && t.name !== saved.name)
        return [saved, ...filtered]
      })
      setShowSaveTemplate(false)
      setTemplateName('')
    } catch (e: any) {
      setError(e.message || 'Failed to save template')
    } finally {
      setSavingTemplate(false)
    }
  }, [analysis, includedObjects, mappings, templateName])

  const handleLoadTemplate = useCallback((template: MappingTemplate) => {
    if (!analysis) return
    // Apply template mappings: match source_column within each object's mappings
    setMappings(prev => {
      const updated = { ...prev }
      for (const obj of analysis.detected_objects) {
        const tplMaps = template.mappings[obj.object_type]
        if (!tplMaps?.length) continue
        const tplByCol = Object.fromEntries(tplMaps.map(m => [m.source_column, m]))
        updated[obj.filename] = (prev[obj.filename] || []).map(m => {
          const tpl = tplByCol[m.source_column]
          return tpl ? { ...m, ...tpl } : m
        })
      }
      return updated
    })
  }, [analysis])

  const handleDeleteTemplate = useCallback(async (id: string) => {
    try {
      await importWizardApi.deleteTemplate(id)
      setTemplates(prev => prev.filter(t => t.id !== id))
    } catch (e: any) {
      setError(e.message || 'Failed to delete template')
    }
  }, [])

  // -------------------------------------------------------------------------
  // MAPPING HELPERS
  // -------------------------------------------------------------------------

  const updateMapping = useCallback((filename: string, idx: number, updates: Partial<ConfirmedFieldMapping>) => {
    setMappings(prev => {
      const copy = { ...prev }
      const arr = [...(copy[filename] || [])]
      arr[idx] = { ...arr[idx], ...updates }
      copy[filename] = arr
      return copy
    })
  }, [])

  // -------------------------------------------------------------------------
  // COUNTS
  // -------------------------------------------------------------------------

  const includedCount = useMemo(() => {
    if (!analysis) return 0
    return analysis.detected_objects.filter(o => includedObjects[o.filename]).length
  }, [analysis, includedObjects])

  const customFieldCount = useMemo(() => {
    let count = 0
    for (const [fname, maps] of Object.entries(mappings)) {
      if (!includedObjects[fname]) continue
      count += maps.filter(m => m.action === 'custom').length
    }
    return count
  }, [mappings, includedObjects])

  // -------------------------------------------------------------------------
  // RENDER
  // -------------------------------------------------------------------------

  return (
    <CRMLayout title="Import Data" subtitle="Migrate from another CRM">
      {/* Stepper */}
      <div className="flex items-center gap-2 mb-8 px-1">
        {STEPS.map((label, i) => (
          <div key={label} className="flex items-center gap-2">
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full text-sm font-medium transition
              ${i === step ? 'bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40'
                : i < step ? 'bg-emerald-500/15 text-emerald-400' : 'bg-navy-800/50 text-gray-500'}`}
            >
              {i < step ? <CheckCircle2 size={14} /> : <span className="w-5 h-5 flex items-center justify-center rounded-full bg-navy-700/50 text-xs">{i + 1}</span>}
              <span className="hidden sm:inline">{label}</span>
            </div>
            {i < STEPS.length - 1 && <ChevronRight size={14} className="text-gray-600" />}
          </div>
        ))}
      </div>

      {/* Error banner */}
      {error && (
        <div className="mb-6 p-3 bg-rose-500/10 border border-rose-500/30 rounded-lg flex items-center gap-2 text-rose-300 text-sm">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError('')} className="ml-auto"><X size={14} /></button>
        </div>
      )}

      {/* Step content */}
      {step === 0 && renderUploadStep()}
      {step === 1 && analysis && renderObjectOverview()}
      {step === 2 && analysis && renderFieldMapping()}
      {step === 3 && results && renderResults()}

      {/* Modals */}
      {renderSaveTemplateModal()}
    </CRMLayout>
  )

  // =========================================================================
  // STEP 1: UPLOAD
  // =========================================================================
  function renderUploadStep() {
    return (
      <div className="max-w-2xl mx-auto">
        <GlassCard title="Upload CRM Export" icon={Upload} accent="cyan">
          <p className="text-gray-400 text-sm mb-6">
            Upload a Salesforce Weekly Export ZIP or a standalone CSV file.
            We'll auto-detect your objects and suggest field mappings.
          </p>

          {/* Drop zone */}
          <div
            className={`border-2 border-dashed rounded-xl p-12 text-center transition cursor-pointer
              ${dragging ? 'border-cyan-400 bg-cyan-500/5' : 'border-gray-600 hover:border-gray-500'}
              ${file ? 'border-emerald-500/40 bg-emerald-500/5' : ''}`}
            onDragOver={e => { e.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            onClick={() => document.getElementById('file-input')?.click()}
          >
            <input
              id="file-input"
              type="file"
              accept=".zip,.csv,.ZIP,.CSV"
              className="hidden"
              onChange={handleFileSelect}
            />
            {file ? (
              <div className="flex flex-col items-center gap-3">
                {file.name.toLowerCase().endsWith('.zip') ? <FileArchive size={40} className="text-cyan-400" /> : <FileSpreadsheet size={40} className="text-emerald-400" />}
                <div>
                  <p className="text-white font-medium">{file.name}</p>
                  <p className="text-gray-400 text-sm">{formatBytes(file.size)}</p>
                </div>
                <button
                  onClick={e => { e.stopPropagation(); setFile(null) }}
                  className="text-gray-400 hover:text-rose-400 text-sm flex items-center gap-1"
                >
                  <X size={14} /> Remove
                </button>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-3 text-gray-400">
                <Upload size={40} />
                <p>Drag & drop your file here, or <span className="text-cyan-400 underline">browse</span></p>
                <p className="text-xs text-gray-500">ZIP or CSV, up to 500 MB</p>
              </div>
            )}
          </div>

          {/* Progress bar or Analyze button */}
          {/* Recent imports hint */}
          {recentJobs.length > 0 && !file && (
            <div className="mt-4 p-3 bg-navy-700/30 rounded-lg border border-navy-600/30 flex items-center gap-2 text-xs text-gray-400">
              <History size={13} className="text-cyan-400 shrink-0" />
              Last import: <span className={`font-medium ${
                recentJobs[0].status === 'completed' ? 'text-emerald-400'
                : recentJobs[0].status === 'failed' ? 'text-rose-400'
                : 'text-amber-400'
              }`}>{recentJobs[0].status}</span>
              &mdash; {recentJobs[0].original_filename || 'unknown file'}
              {recentJobs[0].results && (
                <span className="ml-1">({recentJobs[0].results.total_created.toLocaleString()} records)</span>
              )}
            </div>
          )}

          {analyzing ? (
            <div className="mt-6 space-y-3">
              <div className="flex items-center justify-between text-sm">
                <span className="text-gray-300 flex items-center gap-2">
                  <Loader2 size={14} className="animate-spin text-cyan-400" />
                  {uploadPhase === 'uploading' ? 'Uploading file...' : 'Analyzing objects & mapping fields...'}
                </span>
                <span className="text-cyan-400 font-mono">{uploadPct}%</span>
              </div>
              <div className="w-full bg-navy-700/50 rounded-full h-2.5 overflow-hidden">
                <div
                  className="h-full rounded-full transition-all duration-300 ease-out bg-gradient-to-r from-cyan-500 to-emerald-500"
                  style={{ width: `${uploadPct}%` }}
                />
              </div>
              <p className="text-xs text-gray-500">
                {uploadPhase === 'uploading'
                  ? `${formatBytes(file!.size)} — this may take a moment for large exports`
                  : 'Detecting objects, reading columns, suggesting field mappings...'}
              </p>
            </div>
          ) : (
            <div className="mt-6 flex justify-end">
              <button
                onClick={handleAnalyze}
                disabled={!file}
                className="px-6 py-2.5 bg-cyan-600 hover:bg-cyan-500 disabled:opacity-40 disabled:cursor-not-allowed
                  rounded-lg text-white font-medium flex items-center gap-2 transition"
              >
                <Database size={16} /> Analyze File
              </button>
            </div>
          )}
        </GlassCard>

        {/* Recent Import Jobs */}
        {recentJobs.length > 0 && (
          <GlassCard title="Recent Imports" icon={History} accent="cyan">
            <div className="space-y-2">
              {recentJobs.map(job => {
                const statusColor = job.status === 'completed' ? 'text-emerald-400'
                  : job.status === 'failed' ? 'text-rose-400'
                  : job.status === 'running' ? 'text-cyan-400'
                  : 'text-amber-400'
                const pct = job.rows_total > 0
                  ? Math.round((job.rows_processed / job.rows_total) * 100) : null
                return (
                  <div
                    key={job.id}
                    className="flex items-center gap-3 px-3 py-2.5 rounded-lg bg-navy-800/40 border border-navy-700/30"
                  >
                    <div className={`w-2 h-2 rounded-full shrink-0 ${
                      job.status === 'completed' ? 'bg-emerald-400'
                      : job.status === 'failed' ? 'bg-rose-400'
                      : job.status === 'running' ? 'bg-cyan-400 animate-pulse'
                      : 'bg-amber-400'
                    }`} />
                    <div className="flex-1 min-w-0">
                      <p className="text-xs text-gray-200 truncate">
                        {job.original_filename || 'Unknown file'}
                      </p>
                      <p className="text-[10px] text-gray-500">
                        {job.source_crm || 'unknown'} &middot;{' '}
                        {job.created_at ? new Date(job.created_at).toLocaleDateString() : '—'}
                      </p>
                    </div>
                    <div className="text-right shrink-0">
                      <span className={`text-xs font-medium ${statusColor}`}>
                        {job.status === 'completed' && job.results
                          ? `${job.results.total_created.toLocaleString()} imported`
                          : job.status === 'failed' ? 'Failed'
                          : job.status === 'running' && pct !== null ? `${pct}%`
                          : job.status}
                      </span>
                      {job.status === 'failed' && job.error_message && (
                        <p className="text-[9px] text-rose-400 truncate max-w-[140px]">
                          {job.error_message}
                        </p>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </GlassCard>
        )}
      </div>
    )
  }

  // =========================================================================
  // STEP 2: OBJECT OVERVIEW
  // =========================================================================
  function renderObjectOverview() {
    if (!analysis) return null
    return (
      <div className="max-w-3xl mx-auto space-y-6">
        {/* Source badge */}
        <div className="flex items-center gap-3 mb-2">
          <span className="px-3 py-1 bg-indigo-500/15 text-indigo-300 rounded-full text-sm font-medium">
            {analysis.source_crm === 'salesforce' ? 'Salesforce Export' : analysis.source_crm === 'hubspot' ? 'HubSpot Export' : 'CRM Export'}
          </span>
          <span className="text-gray-400 text-sm">{analysis.detected_objects.length} object type(s) detected</span>
        </div>

        {/* Warnings */}
        {analysis.warnings.map((w, i) => (
          <div key={i} className="p-3 bg-amber-500/10 border border-amber-500/20 rounded-lg text-amber-300 text-sm flex items-center gap-2">
            <Info size={14} /> {w}
          </div>
        ))}

        {/* Object cards */}
        <div className="grid gap-4">
          {analysis.detected_objects.map(obj => {
            const Icon = OBJECT_ICONS[obj.object_type] || Database
            const included = includedObjects[obj.filename]
            const mappedCount = obj.mappings.filter(m => m.action === 'map').length
            const customCount = obj.mappings.filter(m => m.action === 'custom').length
            const skipCount = obj.mappings.filter(m => m.action === 'skip').length

            return (
              <div
                key={obj.filename}
                className={`p-5 rounded-xl border transition ${included ? 'bg-navy-800/60 border-cyan-500/30' : 'bg-navy-900/40 border-gray-700/30 opacity-60'}`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className={`p-2 rounded-lg ${included ? 'bg-cyan-500/15' : 'bg-gray-700/30'}`}>
                      <Icon size={20} className={included ? 'text-cyan-400' : 'text-gray-500'} />
                    </div>
                    <div>
                      <h3 className="text-white font-semibold">{OBJECT_LABELS[obj.object_type] || obj.object_type}</h3>
                      <p className="text-gray-400 text-sm">{obj.row_count.toLocaleString()} rows &middot; {obj.columns.length} columns &middot; {obj.filename}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-4">
                    {included && (
                      <select
                        value={modes[obj.filename] || 'upsert'}
                        onChange={e => setModes(prev => ({ ...prev, [obj.filename]: e.target.value as 'insert' | 'upsert' }))}
                        className="bg-navy-700/50 border border-gray-600 rounded-lg px-3 py-1.5 text-sm text-gray-200"
                      >
                        <option value="insert">Insert only</option>
                        <option value="upsert">Upsert</option>
                      </select>
                    )}
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={included}
                        onChange={e => setIncludedObjects(prev => ({ ...prev, [obj.filename]: e.target.checked }))}
                        className="w-4 h-4 rounded bg-navy-700 border-gray-500 text-cyan-500 focus:ring-cyan-500"
                      />
                      <span className="text-sm text-gray-300">Include</span>
                    </label>
                  </div>
                </div>
                {included && (
                  <div className="mt-3 flex gap-4 text-xs">
                    <span className="text-emerald-400">{mappedCount} auto-mapped</span>
                    <span className="text-cyan-400">{customCount} custom fields</span>
                    <span className="text-gray-500">{skipCount} skipped</span>
                  </div>
                )}
              </div>
            )
          })}
        </div>

        {/* Nav buttons */}
        <div className="flex justify-between pt-4">
          <button onClick={() => { setStep(0); setAnalysis(null); setFile(null) }}
            className="px-4 py-2 text-gray-400 hover:text-white flex items-center gap-2">
            <ArrowLeft size={16} /> Start Over
          </button>
          <button
            onClick={() => setStep(2)}
            disabled={includedCount === 0}
            className="px-6 py-2.5 bg-cyan-600 hover:bg-cyan-500 disabled:opacity-40 rounded-lg text-white font-medium flex items-center gap-2"
          >
            Configure Mappings <ArrowRight size={16} />
          </button>
        </div>
      </div>
    )
  }

  // =========================================================================
  // STEP 3: FIELD MAPPING (+ import progress overlay)
  // =========================================================================
  function renderFieldMapping() {
    if (!analysis) return null

    // Show progress view when import is running
    if (isImporting) {
      return renderImportProgress()
    }

    const included = analysis.detected_objects.filter(o => includedObjects[o.filename])
    const activeObj = included.find(o => o.filename === activeTab) || included[0]
    if (!activeObj) return null

    const objMappings = mappings[activeObj.filename] || []

    return (
      <div className="space-y-4">
        {/* Tabs + template actions */}
        <div className="flex items-center justify-between border-b border-gray-700/50 pb-2">
          <div className="flex gap-2">
          {included.map(obj => {
            const Icon = OBJECT_ICONS[obj.object_type] || Database
            return (
              <button
                key={obj.filename}
                onClick={() => setActiveTab(obj.filename)}
                className={`flex items-center gap-2 px-4 py-2 rounded-t-lg text-sm font-medium transition
                  ${activeTab === obj.filename ? 'bg-navy-800/60 text-cyan-300 border-b-2 border-cyan-400' : 'text-gray-400 hover:text-gray-200'}`}
              >
                <Icon size={16} />
                {OBJECT_LABELS[obj.object_type]} ({obj.row_count.toLocaleString()})
              </button>
            )
          })}
          </div>

          {/* Template actions */}
          <div className="flex items-center gap-2">
            {templates.length > 0 && (
              <div className="relative group">
                <button className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-700/50 border border-navy-600/40 text-gray-300 hover:text-white text-xs transition">
                  <BookOpen size={13} /> Load Template
                </button>
                <div className="absolute right-0 top-full mt-1 w-56 bg-navy-800 border border-navy-600/50 rounded-lg shadow-xl z-20 hidden group-hover:block">
                  {templates.map(t => (
                    <div key={t.id} className="flex items-center justify-between px-3 py-2 hover:bg-navy-700/50 group/item">
                      <button
                        onClick={() => handleLoadTemplate(t)}
                        className="flex-1 text-left text-xs text-gray-200 hover:text-white truncate"
                      >
                        {t.name}
                        {t.source_crm && <span className="ml-1 text-gray-500">({t.source_crm})</span>}
                      </button>
                      <button
                        onClick={() => handleDeleteTemplate(t.id)}
                        className="ml-2 text-gray-600 hover:text-rose-400 opacity-0 group-hover/item:opacity-100 transition"
                      >
                        <Trash2 size={11} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <button
              onClick={() => { setTemplateName(''); setShowSaveTemplate(true) }}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-700/50 border border-navy-600/40 text-gray-300 hover:text-white text-xs transition"
            >
              <Save size={13} /> Save Template
            </button>
          </div>
        </div>

        {/* Mapping table */}
        <div className="bg-navy-800/40 rounded-xl border border-gray-700/30 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-700/40 text-gray-400 text-left">
                <th className="px-4 py-3 font-medium">Source Column</th>
                <th className="px-4 py-3 font-medium">Sample Values</th>
                <th className="px-4 py-3 font-medium">Action</th>
                <th className="px-4 py-3 font-medium">Maps To / Custom Field</th>
              </tr>
            </thead>
            <tbody>
              {objMappings.map((m, idx) => {
                const original = activeObj.mappings[idx]
                return (
                  <tr key={m.source_column} className="border-b border-gray-800/40 hover:bg-navy-700/20">
                    {/* Source column */}
                    <td className="px-4 py-2.5">
                      <span className="text-gray-200 font-mono text-xs">{m.source_column}</span>
                      {original && original.confidence >= 0.9 && m.action === 'map' && (
                        <span className="ml-2 text-emerald-400 text-xs">auto</span>
                      )}
                    </td>

                    {/* Samples */}
                    <td className="px-4 py-2.5">
                      <div className="flex flex-wrap gap-1">
                        {(original?.sample_values || []).map((v, i) => (
                          <span key={i} className="px-1.5 py-0.5 bg-navy-700/50 rounded text-xs text-gray-400 max-w-[120px] truncate">
                            {v}
                          </span>
                        ))}
                      </div>
                    </td>

                    {/* Action selector */}
                    <td className="px-4 py-2.5">
                      <select
                        value={m.action}
                        onChange={e => {
                          const action = e.target.value as 'map' | 'custom' | 'skip'
                          const updates: Partial<ConfirmedFieldMapping> = { action }
                          if (action === 'custom') {
                            updates.custom_field_label = humanize(m.source_column)
                            updates.custom_field_type = original?.inferred_type || 'text'
                          }
                          if (action === 'skip') {
                            updates.target_field = undefined
                          }
                          updateMapping(activeObj.filename, idx, updates)
                        }}
                        className={`bg-navy-700/50 border border-gray-600 rounded px-2 py-1 text-xs ${ACTION_COLORS[m.action]}`}
                      >
                        <option value="map">Map to Field</option>
                        <option value="custom">Create Custom Field</option>
                        <option value="skip">Skip</option>
                      </select>
                    </td>

                    {/* Target / custom config */}
                    <td className="px-4 py-2.5">
                      {m.action === 'map' && (
                        <select
                          value={m.target_field || ''}
                          onChange={e => updateMapping(activeObj.filename, idx, { target_field: e.target.value })}
                          className="bg-navy-700/50 border border-gray-600 rounded px-2 py-1 text-xs text-gray-200 w-full max-w-[220px]"
                        >
                          <option value="">-- select field --</option>
                          {activeObj.available_targets.map(t => (
                            <option key={t.field_name} value={t.field_name}>
                              {t.field_label} {t.is_custom ? '(custom)' : ''}
                            </option>
                          ))}
                        </select>
                      )}
                      {m.action === 'custom' && (
                        <div className="flex gap-2">
                          <input
                            type="text"
                            value={m.custom_field_label || ''}
                            onChange={e => updateMapping(activeObj.filename, idx, { custom_field_label: e.target.value })}
                            placeholder="Label"
                            className="bg-navy-700/50 border border-gray-600 rounded px-2 py-1 text-xs text-gray-200 w-[140px]"
                          />
                          <select
                            value={m.custom_field_type || 'text'}
                            onChange={e => updateMapping(activeObj.filename, idx, { custom_field_type: e.target.value })}
                            className="bg-navy-700/50 border border-gray-600 rounded px-2 py-1 text-xs text-gray-200"
                          >
                            {TYPE_OPTIONS.map(t => (
                              <option key={t} value={t}>{t}</option>
                            ))}
                          </select>
                        </div>
                      )}
                      {m.action === 'skip' && (
                        <span className="text-gray-500 text-xs italic">Ignored</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        {/* Nav */}
        <div className="flex justify-between pt-4">
          <button onClick={() => setStep(1)} className="px-4 py-2 text-gray-400 hover:text-white flex items-center gap-2">
            <ArrowLeft size={16} /> Back
          </button>
          <div className="flex items-center gap-4">
            <span className="text-gray-400 text-sm">{customFieldCount} custom field(s) will be created</span>
            <button
              onClick={handleExecute}
              disabled={executing}
              className="px-6 py-2.5 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 rounded-lg text-white font-medium flex items-center gap-2"
            >
              {executing ? <><Loader2 size={16} className="animate-spin" /> Importing...</> : <><Download size={16} /> Start Import</>}
            </button>
          </div>
        </div>
      </div>
    )
  }

  // =========================================================================
  // IMPORT PROGRESS VIEW (shown on step 2 while isImporting)
  // =========================================================================
  function renderImportProgress() {
    if (!analysis) return null

    const includedObjs = analysis.detected_objects.filter(o => includedObjects[o.filename])
    const rowsProcessed = jobStatus?.rows_processed ?? 0
    const rowsTotal = jobStatus?.rows_total ?? 1
    const progressPct = rowsTotal > 0 ? Math.min(Math.round((rowsProcessed / rowsTotal) * 100), 100) : 0
    const completedSet = new Set((jobStatus?.objects_completed ?? []).map(o => o.object_type))
    const currentObject = jobStatus?.current_object ?? null

    return (
      <div className="max-w-2xl mx-auto space-y-6">
        <GlassCard title="Importing Data" icon={Download} accent="cyan">
          {/* Elapsed time */}
          <div className="flex items-center gap-2 text-gray-400 text-sm mb-6">
            <Clock size={14} className="text-cyan-400" />
            <span>Elapsed: {formatElapsed(elapsedSeconds)}</span>
          </div>

          {/* Overall progress bar */}
          <div className="space-y-2 mb-8">
            <div className="flex items-center justify-between text-sm">
              <span className="text-gray-300 flex items-center gap-2">
                <Loader2 size={14} className="animate-spin text-cyan-400" />
                Processing rows...
              </span>
              <span className="text-cyan-400 font-mono text-sm">
                {rowsProcessed.toLocaleString()} / {rowsTotal.toLocaleString()} ({progressPct}%)
              </span>
            </div>
            <div className="w-full bg-navy-700/50 rounded-full h-3 overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-500 ease-out bg-gradient-to-r from-cyan-500 to-emerald-500"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>

          {/* Per-object status chips */}
          <div className="space-y-3">
            <p className="text-gray-400 text-xs font-medium uppercase tracking-wide">Object Status</p>
            <div className="flex flex-wrap gap-3">
              {includedObjs.map(obj => {
                const objType = obj.object_type
                const Icon = OBJECT_ICONS[objType] || Database
                const isDone = completedSet.has(objType)
                const isRunning = currentObject === objType
                const isPending = !isDone && !isRunning

                let chipClass = 'bg-navy-700/50 border-gray-600 text-gray-400' // pending
                let statusLabel = 'Pending'
                if (isDone) {
                  chipClass = 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                  statusLabel = 'Done'
                } else if (isRunning) {
                  chipClass = 'bg-cyan-500/10 border-cyan-500/30 text-cyan-300'
                  statusLabel = 'Running'
                }

                return (
                  <div
                    key={obj.filename}
                    className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-sm ${chipClass}`}
                  >
                    {isDone ? (
                      <CheckCircle2 size={14} className="text-emerald-400" />
                    ) : isRunning ? (
                      <Loader2 size={14} className="animate-spin text-cyan-400" />
                    ) : (
                      <Icon size={14} />
                    )}
                    <span className="font-medium">{OBJECT_LABELS[objType] || objType}</span>
                    <span className={`text-xs ${isPending ? 'text-gray-500' : ''}`}>
                      {statusLabel}
                    </span>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Subtle hint */}
          <p className="text-gray-500 text-xs mt-8 text-center">
            This may take a few minutes for large exports. You can stay on this page or navigate away — the import will continue in the background.
          </p>
        </GlassCard>
      </div>
    )
  }

  // =========================================================================
  // STEP 4: RESULTS
  // =========================================================================
  function renderResults() {
    if (!results) return null
    return (
      <div className="max-w-3xl mx-auto space-y-6">
        {/* Summary banner */}
        <div className={`p-5 rounded-xl border ${results.total_errors > 0 ? 'bg-amber-500/5 border-amber-500/20' : 'bg-emerald-500/5 border-emerald-500/20'}`}>
          <div className="flex items-center gap-3">
            {results.total_errors > 0 ? <AlertTriangle size={24} className="text-amber-400" /> : <CheckCircle2 size={24} className="text-emerald-400" />}
            <div>
              <h3 className="text-white font-semibold text-lg">
                {results.total_created.toLocaleString()} record{results.total_created !== 1 ? 's' : ''} imported
              </h3>
              {results.total_errors > 0 && (
                <p className="text-amber-300 text-sm">{results.total_errors} error(s) encountered</p>
              )}
            </div>
          </div>
        </div>

        {/* Per-object result cards */}
        {results.results.map((r: ObjectImportResult) => {
          const Icon = OBJECT_ICONS[r.object_type] || Database
          return (
            <GlassCard key={r.object_type} title={OBJECT_LABELS[r.object_type] || r.object_type} icon={Icon}>
              <div className="grid grid-cols-4 gap-4 mb-3">
                <div className="text-center">
                  <p className="text-2xl font-bold text-emerald-400">{r.created}</p>
                  <p className="text-xs text-gray-400">Created</p>
                </div>
                <div className="text-center">
                  <p className="text-2xl font-bold text-cyan-400">{r.updated}</p>
                  <p className="text-xs text-gray-400">Updated</p>
                </div>
                <div className="text-center">
                  <p className={`text-2xl font-bold ${r.skipped > 0 ? 'text-amber-400' : 'text-gray-400'}`}>{r.skipped}</p>
                  <p className="text-xs text-gray-400">Skipped</p>
                </div>
                <div className="text-center">
                  <p className={`text-2xl font-bold ${r.errors.length > 0 ? 'text-rose-400' : 'text-gray-400'}`}>{r.errors.length}</p>
                  <p className="text-xs text-gray-400">Errors</p>
                </div>
              </div>
              {r.custom_fields_created.length > 0 && (
                <p className="text-cyan-400 text-xs mb-2">
                  Custom fields created: {r.custom_fields_created.join(', ')}
                </p>
              )}
              {r.skipped > 0 && r.errors.some(e => e.includes('unresolvable SF ref')) && (
                <div className="mb-2 px-3 py-2 bg-amber-500/10 border border-amber-500/20 rounded text-amber-300 text-xs">
                  <AlertTriangle size={11} className="inline mr-1" />
                  {r.errors.filter(e => e.includes('unresolvable SF ref')).length} row(s) skipped because their
                  Salesforce parent record (Prospect or Opportunity) wasn't found in the import.
                  Import Prospects and Opportunities first, then re-import this file.
                </div>
              )}
              {r.errors.length > 0 && (
                <details className="mt-2">
                  <summary className="text-rose-400 text-xs cursor-pointer">View errors ({r.errors.length})</summary>
                  <ul className="mt-2 space-y-1 max-h-40 overflow-y-auto">
                    {r.errors.map((err, i) => (
                      <li key={i} className="text-xs text-gray-400 font-mono">{err}</li>
                    ))}
                  </ul>
                </details>
              )}
            </GlassCard>
          )
        })}

        {/* Action buttons */}
        <div className="flex justify-between pt-4">
          <button
            onClick={() => {
              setStep(0)
              setFile(null)
              setAnalysis(null)
              setResults(null)
              setError('')
              setJobId(null)
              setIsImporting(false)
              setJobStatus(null)
              setElapsedSeconds(0)
            }}
            className="px-4 py-2 text-gray-400 hover:text-white flex items-center gap-2"
          >
            <RotateCcw size={16} /> Import Another
          </button>
          <button
            onClick={() => navigate(`${base}/opportunities`)}
            className="px-6 py-2.5 bg-cyan-600 hover:bg-cyan-500 rounded-lg text-white font-medium flex items-center gap-2"
          >
            View Opportunities <ArrowRight size={16} />
          </button>
        </div>
      </div>
    )
  }

  // =========================================================================
  // SAVE TEMPLATE MODAL
  // =========================================================================
  function renderSaveTemplateModal() {
    if (!showSaveTemplate) return null
    return (
      <div
        className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
        onClick={() => !savingTemplate && setShowSaveTemplate(false)}
      >
        <div
          onClick={e => e.stopPropagation()}
          className="w-full max-w-sm rounded-xl border border-navy-700/50 bg-navy-800/90 shadow-2xl"
        >
          <div className="px-5 py-4 border-b border-navy-700/50 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Save size={16} className="text-cyan-400" />
              <h3 className="text-sm font-bold text-white">Save Mapping Template</h3>
            </div>
            <button onClick={() => setShowSaveTemplate(false)} className="text-gray-400 hover:text-white">
              <X size={16} />
            </button>
          </div>
          <div className="p-5 space-y-3">
            <p className="text-xs text-gray-400">
              Save your current field mappings so you can load them on the next import
              without reconfiguring from scratch.
            </p>
            <input
              autoFocus
              value={templateName}
              onChange={e => setTemplateName(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && handleSaveTemplate()}
              placeholder="e.g. Salesforce Weekly Export"
              maxLength={255}
              className="w-full px-3 py-2 rounded-lg bg-navy-900/50 border border-navy-700/30 text-white text-sm placeholder-gray-500 focus:outline-none focus:border-cyan-500/40 focus:ring-2 focus:ring-cyan-500/20 transition"
            />
            {templates.some(t => t.name === templateName.trim()) && (
              <p className="text-amber-400 text-xs flex items-center gap-1">
                <AlertTriangle size={11} /> A template with this name exists — it will be overwritten.
              </p>
            )}
          </div>
          <div className="px-5 py-4 border-t border-navy-700/50 flex justify-end gap-2">
            <button
              onClick={() => setShowSaveTemplate(false)}
              className="px-4 py-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 text-sm"
            >
              Cancel
            </button>
            <button
              onClick={handleSaveTemplate}
              disabled={savingTemplate || !templateName.trim()}
              className="px-4 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5"
            >
              {savingTemplate ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
              Save
            </button>
          </div>
        </div>
      </div>
    )
  }
}

// =============================================================================
// UTILS
// =============================================================================

function humanize(col: string): string {
  return col
    .replace(/__c$/i, '')
    .replace(/[_\-]+/g, ' ')
    .replace(/\b\w/g, c => c.toUpperCase())
    .trim()
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatElapsed(totalSeconds: number): string {
  const mins = Math.floor(totalSeconds / 60)
  const secs = totalSeconds % 60
  if (mins === 0) return `${secs}s`
  return `${mins}m ${secs.toString().padStart(2, '0')}s`
}
