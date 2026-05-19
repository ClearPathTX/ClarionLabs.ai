import { useState, useRef, useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { X, Shield, Search, ChevronRight, ArrowLeft, CheckCircle, XCircle, AlertTriangle, Clock, Phone, Brain, Pill, Building2, Calendar, Users, History, RefreshCw, Maximize2 } from 'lucide-react'
import { BENMark } from './brand/BENMark'
import { useBENWidget, type BENFormData } from '../contexts/BENWidgetContext'
import { useLauncherIdle } from '../hooks/useLauncherIdle'
import { apiFetch } from '../services/apiFetch'
import { API_URL } from '../config'
import type { SmartVerifyResponse, EligibilityCheck, Payer } from '../types/ben'
import { authApi } from '../services/authApi'

// ─── Helpers ──────────────────────────────────────────────────────────────────

function formatCurrency(n: number) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n)
}

// ─── Widget ───────────────────────────────────────────────────────────────────

export function BENWidget() {
  const navigate = useNavigate()
  const location = useLocation()
  const {
    isOpen,
    setIsOpen,
    view,
    setView,
    formData,
    setFormData,
    currentResult,
    setCurrentResult,
    selectedCheck,
    setSelectedCheck,
    resetForm,
  } = useBENWidget()

  const isIdle = useLauncherIdle()

  // Pick the right BEN page route depending on whether the rep is in the
  // SaaS surface or the internal staff one. The widget itself is rendered
  // globally on both, so we can't hard-code either.
  const fullBenPath = location.pathname.startsWith('/saas/') ? '/saas/ben' : '/ben'

  /** Navigate to the full B.E.N. page. Optionally deep-links to a
   *  specific check_id so the page can scroll/highlight the row. The
   *  widget closes itself after navigating so the rep lands cleanly on
   *  the full module. */
  const openFullBen = (checkId?: string | number) => {
    const url = checkId ? `${fullBenPath}?check=${encodeURIComponent(String(checkId))}` : fullBenPath
    setIsOpen(false)
    navigate(url)
  }

  // Push page content right when drawer is open (LEFT side panel)
  useEffect(() => {
    const DRAWER_WIDTH_PX = 460
    const prevPadding = document.body.style.paddingLeft
    const prevTransition = document.body.style.transition
    document.body.style.transition = 'padding-left 300ms ease-in-out'
    document.body.style.paddingLeft = isOpen ? `${DRAWER_WIDTH_PX}px` : '0px'
    return () => {
      document.body.style.paddingLeft = prevPadding
      document.body.style.transition = prevTransition
    }
  }, [isOpen])

  // Escape to close
  useEffect(() => {
    if (!isOpen) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsOpen(false)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [isOpen, setIsOpen])

  return (
    <div
      className={`ben-widget fixed top-0 left-0 h-screen z-70 transition-transform duration-300 ease-in-out ${
        isOpen ? 'translate-x-0' : '-translate-x-[460px]'
      }`}
      style={{ fontFamily: "'Inter', system-ui, -apple-system, sans-serif" }}
    >
      {/* Launcher pill — right edge of panel, flush to visible edge */}
      <button
        onClick={() => setIsOpen(true)}
        aria-label="Open B.E.N."
        aria-hidden={isOpen}
        className={`ben-launcher ${isOpen ? 'ben-launcher--hidden' : ''} ${!isOpen && isIdle ? 'ben-launcher--idle' : ''}`}
      >
        <span className="ben-launcher__dot" aria-hidden />
        <span className="ben-launcher__label">B.E.N.</span>
      </button>

      {/* Panel */}
      <div className="ben-panel">
        {/* Header */}
        <div className="ben-panel__header">
          <div className="clarion-panel__heading">
            <BENMark size={32} contained />
            <div className="clarion-panel__title-block">
              <span className="ben-panel__eyebrow">B.E.N.</span>
            </div>
          </div>
          <div className="clarion-panel__actions">
            {view !== 'form' && (
              <button
                onClick={resetForm}
                title="New check"
                className="clarion-icon-btn"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            )}
            <button
              onClick={() => setView('history')}
              title="Recent checks"
              className="clarion-icon-btn"
            >
              <History className="w-3.5 h-3.5" />
            </button>
            {/* Quick link to the full B.E.N. module — same module, more
                room and access to dashboard, batch, smart verify, etc.
                Closes the slideout after navigating so the rep lands on
                a clean page. */}
            <button
              onClick={() => openFullBen()}
              title="Open full B.E.N. tool"
              className="clarion-icon-btn"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setIsOpen(false)}
              title="Close"
              className="clarion-icon-btn"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="clarion-panel__body">
          {view === 'form' && (
            <FormView
              formData={formData}
              setFormData={setFormData}
              onResult={(r) => { setCurrentResult(r); setView('results') }}
              onViewCheck={(c) => { setSelectedCheck(c); setView('results') }}
              onOpenHistory={() => setView('history')}
            />
          )}
          {view === 'results' && (
            <ResultsView
              result={currentResult}
              check={selectedCheck}
              onBack={() => { setCurrentResult(null); setSelectedCheck(null); setView('form') }}
              onNewCheck={resetForm}
              onOpenInFullTool={openFullBen}
            />
          )}
          {view === 'history' && (
            <HistoryView
              onBack={() => setView('form')}
              onViewCheck={(c) => { setSelectedCheck(c); setView('results') }}
              onOpenInFullTool={openFullBen}
            />
          )}
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════════
// Sub-views (defined in same file to keep the widget self-contained)
// ═══════════════════════════════════════════════════════════════════════════════

// ─── Status Badge ──────────────────────────────────────────────────────────

function StatusBadge({ isActive, small }: { isActive?: boolean | null; small?: boolean }) {
  const size = small ? 10 : 12
  const cls = `inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium border`
  if (isActive === true) return (
    <span className={`${cls} bg-[var(--ok-soft)] text-[var(--ok)] border-[var(--ok-line)]`}>
      <CheckCircle size={size} /> Active
    </span>
  )
  if (isActive === false) return (
    <span className={`${cls} bg-[var(--crit-soft)] text-[var(--crit)] border-[var(--crit-line)]`}>
      <XCircle size={size} /> Inactive
    </span>
  )
  return (
    <span className={`${cls} bg-[var(--surface-3)] text-[var(--ink-soft)] border-[var(--hairline)]`}>
      <Clock size={size} /> Pending
    </span>
  )
}

// ─── Progress Bar ─────────────────────────────────────────────────────────

function ProgressBar({ label, total, met, remaining }: { label: string; total?: number | null; met?: number | null; remaining?: number | null }) {
  if (!total && total !== 0) return null
  const pct = total > 0 ? Math.min(((met ?? 0) / total) * 100, 100) : 0
  return (
    <div className="space-y-1">
      <div className="flex justify-between">
        <span className="text-[10px] text-[var(--ink-soft)]">{label}</span>
        <span className="text-[10px] font-medium text-[var(--ink)]">{formatCurrency(remaining ?? 0)} left</span>
      </div>
      <div className="h-1.5 rounded-full bg-[var(--surface-3)] overflow-hidden">
        <div className="h-full rounded-full bg-[var(--accent)] transition-all duration-300" style={{ width: `${pct}%` }} />
      </div>
      <div className="flex justify-between text-[9px] text-[var(--ink-mute)]">
        <span>{formatCurrency(met ?? 0)} met</span>
        <span>{formatCurrency(total)} total</span>
      </div>
    </div>
  )
}

// ─── Form View ─────────────────────────────────────────────────────────────

function FormView({ formData, setFormData, onResult, onViewCheck, onOpenHistory }: {
  formData: BENFormData
  setFormData: React.Dispatch<React.SetStateAction<BENFormData>>
  onResult: (r: SmartVerifyResponse) => void
  onViewCheck: (c: EligibilityCheck) => void
  onOpenHistory: () => void
}) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [recentChecks, setRecentChecks] = useState<EligibilityCheck[]>([])

  // Payer search
  const [payerQuery, setPayerQuery] = useState('')
  const [payerResults, setPayerResults] = useState<Payer[]>([])
  const [payerOpen, setPayerOpen] = useState(false)
  const [payerLoading, setPayerLoading] = useState(false)
  const debounceRef = useRef<ReturnType<typeof setTimeout>>(undefined)

  // Load recent checks
  useEffect(() => {
    apiFetch(`${API_URL}/ben/eligibility/checks?page_size=3&page=1`)
      .then(r => r.ok ? r.json() : null)
      .then(data => { if (data?.items) setRecentChecks(data.items) })
      .catch(() => {})
  }, [])

  const update = (field: keyof BENFormData, value: string) => {
    setFormData(prev => ({ ...prev, [field]: value }))
  }

  // Payer search debounced
  const searchPayer = (q: string) => {
    setPayerQuery(q)
    setPayerOpen(true)
    if (debounceRef.current) clearTimeout(debounceRef.current)
    if (q.length < 2) { setPayerResults([]); return }
    debounceRef.current = setTimeout(async () => {
      setPayerLoading(true)
      try {
        const params = new URLSearchParams({ q, limit: '8' })
        if (formData.state) params.set('state', formData.state)
        if (formData.member_id) params.set('member_id', formData.member_id)
        const r = await apiFetch(`${API_URL}/ben/payers/search?${params}`)
        if (r.ok) {
          const data = await r.json()
          setPayerResults(data.payers || [])
        }
      } catch { /* silent */ }
      setPayerLoading(false)
    }, 300)
  }

  const selectPayer = (p: Payer) => {
    setFormData(prev => ({ ...prev, payer_stedi_id: p.id, payer_name: p.name }))
    setPayerQuery(p.name)
    setPayerOpen(false)
  }

  const clearPayer = () => {
    setFormData(prev => ({ ...prev, payer_stedi_id: '', payer_name: '' }))
    setPayerQuery('')
  }

  // DOB formatting
  const [dobDisplay, setDobDisplay] = useState(() => {
    if (!formData.date_of_birth) return ''
    const [y, m, d] = formData.date_of_birth.split('-')
    return y && m && d ? `${m}/${d}/${y}` : ''
  })

  const handleDob = (raw: string) => {
    let digits = raw.replace(/[^\d]/g, '')
    if (digits.length > 4) digits = `${digits.slice(0,2)}/${digits.slice(2,4)}/${digits.slice(4,8)}`
    else if (digits.length > 2) digits = `${digits.slice(0,2)}/${digits.slice(2)}`
    setDobDisplay(digits)
    const parts = digits.split('/')
    if (parts.length === 3 && parts[2]?.length === 4) {
      const iso = `${parts[2]}-${parts[0].padStart(2,'0')}-${parts[1].padStart(2,'0')}`
      if (!isNaN(new Date(iso).getTime())) update('date_of_birth', iso)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)

    try {
      const user = authApi.getUser()
      const body = {
        first_name: formData.first_name.trim(),
        last_name: formData.last_name.trim(),
        date_of_birth: formData.date_of_birth,
        member_id: formData.member_id.trim().toUpperCase(),
        gender: formData.gender || undefined,
        state: formData.state || undefined,
        payer_stedi_id: formData.payer_stedi_id || undefined,
        payer_name: formData.payer_name || undefined,
        provider_npi: (user as unknown as Record<string, unknown>)?.facility_npi as string || undefined,
        provider_name: (user as unknown as Record<string, unknown>)?.facility_name as string || undefined,
      }

      const r = await apiFetch(`${API_URL}/ben/smart-verify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })

      if (!r.ok) {
        const data = await r.json().catch(() => ({}))
        throw new Error(data.detail || 'Verification failed')
      }

      const result: SmartVerifyResponse = await r.json()
      onResult(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed')
    } finally {
      setLoading(false)
    }
  }

  const isValid = formData.first_name && formData.last_name && formData.date_of_birth && formData.member_id

  const inputCls = 'w-full px-3 py-2 rounded-lg text-[12.5px] bg-[var(--surface)] text-[var(--ink)] placeholder:text-[var(--ink-mute)] border border-[var(--hairline)] focus:border-[var(--accent)] focus:outline-none focus:shadow-[0_0_0_3px_var(--accent-soft)] transition-all duration-150'

  return (
    <div className="flex flex-col h-full">
      {/* Empty state / form header */}
      <div className="flex items-center gap-2 mb-3">
        <Shield size={13} className="text-[var(--accent)]" />
        <span className="text-[9.5px] font-bold uppercase tracking-[0.22em] text-[var(--ink-mute)]" style={{ fontFamily: "'JetBrains Mono', monospace" }}>
          Verify Insurance
        </span>
      </div>

      <form onSubmit={handleSubmit} className="space-y-2.5 flex-shrink-0">
        {/* Name row */}
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">First Name *</label>
            <input className={inputCls} placeholder="John" value={formData.first_name} onChange={e => update('first_name', e.target.value)} required autoFocus />
          </div>
          <div>
            <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">Last Name *</label>
            <input className={inputCls} placeholder="Doe" value={formData.last_name} onChange={e => update('last_name', e.target.value)} required />
          </div>
        </div>

        {/* DOB */}
        <div>
          <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">Date of Birth *</label>
          <input className={inputCls} placeholder="MM/DD/YYYY" value={dobDisplay} onChange={e => handleDob(e.target.value)} maxLength={10} inputMode="numeric" required />
        </div>

        {/* Member ID */}
        <div>
          <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">Member ID *</label>
          <input className={`${inputCls} font-mono uppercase`} placeholder="XYZ123456789" value={formData.member_id} onChange={e => update('member_id', e.target.value)} required />
        </div>

        {/* Gender + State */}
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">Gender</label>
            <select className={inputCls} value={formData.gender} onChange={e => update('gender', e.target.value)}>
              <option value="">—</option>
              <option value="M">Male</option>
              <option value="F">Female</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">State</label>
            <input className={inputCls} placeholder="FL" value={formData.state} onChange={e => update('state', e.target.value.toUpperCase().slice(0,2))} maxLength={2} />
          </div>
        </div>

        {/* Payer search */}
        <div className="relative">
          <label className="block text-[10px] font-medium text-[var(--ink-soft)] mb-1">
            Payer <span className="text-[var(--ink-mute)]">(leave blank to auto-detect)</span>
          </label>
          {formData.payer_stedi_id ? (
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--accent-line)]">
              <span className="text-[12.5px] text-[var(--ink)] truncate flex-1">{formData.payer_name}</span>
              <button type="button" onClick={clearPayer} className="p-0.5 text-[var(--ink-mute)] hover:text-[var(--ink)]"><X size={12} /></button>
            </div>
          ) : (
            <>
              <div className="relative">
                <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-mute)]" />
                <input
                  className={`${inputCls} !pl-8`}
                  placeholder="Search payer..."
                  value={payerQuery}
                  onChange={e => searchPayer(e.target.value)}
                  onFocus={() => payerQuery.length >= 2 && setPayerOpen(true)}
                />
                {payerLoading && (
                  <div className="absolute right-3 top-1/2 -translate-y-1/2">
                    <div className="animate-spin h-3 w-3 border-2 border-[var(--accent)] border-t-transparent rounded-full" />
                  </div>
                )}
              </div>
              {payerOpen && payerResults.length > 0 && (
                <div className="absolute z-50 mt-1 w-full rounded-lg bg-[var(--surface)] border border-[var(--hairline)] shadow-[var(--shadow-overlay)] max-h-36 overflow-y-auto">
                  {payerResults.map(p => (
                    <button key={p.id} type="button" onClick={() => selectPayer(p)} className="w-full px-3 py-1.5 text-left text-[12px] text-[var(--ink)] hover:bg-[var(--surface-2)] transition-colors">
                      {p.name}
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>

        {/* Error */}
        {error && (
          <div className="px-3 py-2 rounded-lg bg-[var(--crit-soft)] border border-[var(--crit-line)]">
            <p className="text-[11px] text-[var(--crit)]">{error}</p>
          </div>
        )}

        {/* Submit */}
        <button
          type="submit"
          disabled={!isValid || loading}
          className="w-full py-2.5 rounded-lg text-[12.5px] font-semibold bg-[var(--accent)] text-[var(--accent-ink)] hover:brightness-110 active:scale-[0.98] transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
        >
          {loading && <div className="animate-spin h-3.5 w-3.5 border-2 border-current border-t-transparent rounded-full" />}
          {loading ? 'Verifying...' : 'Verify Insurance'}
        </button>
      </form>

      {/* Recent checks */}
      {recentChecks.length > 0 && (
        <div className="mt-4 pt-3 border-t border-[var(--hairline)]">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[9.5px] font-bold uppercase tracking-[0.22em] text-[var(--ink-mute)]" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Recent</span>
            <button onClick={onOpenHistory} className="text-[10px] text-[var(--accent)] hover:underline">View all</button>
          </div>
          {recentChecks.map(c => (
            <button key={c.id} onClick={() => onViewCheck(c)} className="w-full text-left px-3 py-2 mb-1.5 rounded-lg bg-[var(--surface)] border border-[var(--hairline)] hover:border-[var(--accent-line)] transition-all flex items-center justify-between">
              <div className="min-w-0 flex-1">
                <p className="text-[11px] font-medium text-[var(--ink)] truncate">{c.patient_first_name} {c.patient_last_name}</p>
                <p className="text-[10px] text-[var(--ink-mute)] truncate">{c.payer_name_from_response || 'Unknown'} · {new Date(c.created_at).toLocaleDateString()}</p>
              </div>
              <div className="flex items-center gap-1 ml-2 shrink-0">
                <StatusBadge isActive={c.is_active} small />
                <ChevronRight size={12} className="text-[var(--ink-mute)]" />
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

// ─── Results View ──────────────────────────────────────────────────────────

function ResultsView({ result, check, onBack, onNewCheck, onOpenInFullTool }: {
  result: SmartVerifyResponse | null
  check: EligibilityCheck | null
  onBack: () => void
  onNewCheck: () => void
  onOpenInFullTool: (checkId?: string | number) => void
}) {
  const data = result ?? check
  if (!data) return null

  const isActive = data.is_active
  const payerName = result?.payer_name ?? check?.payer_name_from_response

  // Either a freshly-verified result (SmartVerifyResponse.check_id) or a
  // historical row (EligibilityCheck.id). Both deep-link the same way.
  const fullToolCheckId = result?.check_id ?? check?.id ?? undefined

  return (
    <div className="flex flex-col gap-3">
      {/* Back */}
      <button onClick={onBack} className="flex items-center gap-1 text-[11px] text-[var(--ink-soft)] hover:text-[var(--ink)] transition-colors self-start">
        <ArrowLeft size={14} /> Back
      </button>

      {/* Status */}
      <div className={`p-3 rounded-xl border ${isActive ? 'bg-[var(--ok-soft)] border-[var(--ok-line)]' : isActive === false ? 'bg-[var(--crit-soft)] border-[var(--crit-line)]' : 'bg-[var(--warn-soft)] border-[var(--warn-line)]'}`}>
        <div className="flex items-center justify-between">
          <StatusBadge isActive={isActive} />
          {result?.identification_method && (
            <span className="text-[9px] px-2 py-0.5 rounded-full bg-[var(--surface-3)] text-[var(--ink-soft)] border border-[var(--hairline)]">
              {result.identification_method.replace(/_/g, ' ')} · {result.confidence}%
            </span>
          )}
        </div>
      </div>

      {/* Error */}
      {result?.error_message && (
        <div className="px-3 py-2 rounded-lg bg-[var(--crit-soft)] border border-[var(--crit-line)]">
          <p className="text-[11px] text-[var(--crit)]">{result.error_message}</p>
        </div>
      )}

      {/* Prior auth warning */}
      {data.prior_auth_required && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--warn-soft)] border border-[var(--warn-line)]">
          <AlertTriangle size={13} className="text-[var(--warn)] shrink-0" />
          <span className="text-[11px] text-[var(--warn)] font-medium">Prior Authorization Required</span>
        </div>
      )}

      {/* Plan info */}
      <div>
        <span className="text-[9.5px] font-bold uppercase tracking-[0.22em] text-[var(--ink-mute)] block mb-2" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Plan Details</span>
        <div className="space-y-1.5">
          <InfoRow icon={<Building2 size={12} />} label="Payer" value={payerName} />
          <InfoRow label="Plan" value={data.plan_name} />
          <InfoRow label="Type" value={data.plan_type} />
          <InfoRow icon={<Users size={12} />} label="Group" value={data.group_number} />
          <InfoRow label="Subscriber" value={data.subscriber_name} />
          {data.plan_begin_date && <InfoRow icon={<Calendar size={12} />} label="Dates" value={`${data.plan_begin_date}${data.plan_end_date ? ` → ${data.plan_end_date}` : ''}`} />}
        </div>
      </div>

      {/* Financials */}
      <div>
        <span className="text-[9.5px] font-bold uppercase tracking-[0.22em] text-[var(--ink-mute)] block mb-2" style={{ fontFamily: "'JetBrains Mono', monospace" }}>In-Network Financials</span>
        <div className="space-y-3">
          <ProgressBar label="Deductible" total={data.ind_deductible_total} met={data.ind_deductible_met} remaining={data.ind_deductible_remaining} />
          <ProgressBar label="Out-of-Pocket Max" total={data.ind_oop_max} met={data.ind_oop_met} remaining={data.ind_oop_remaining} />
          {(data.copay_amount != null || data.coinsurance_percent != null) && (
            <div className="flex gap-4">
              {data.copay_amount != null && <div><span className="text-[9px] text-[var(--ink-mute)] uppercase tracking-wider">Copay</span><p className="text-[12px] font-semibold text-[var(--ink)]">{formatCurrency(data.copay_amount)}</p></div>}
              {data.coinsurance_percent != null && <div><span className="text-[9px] text-[var(--ink-mute)] uppercase tracking-wider">Coinsurance</span><p className="text-[12px] font-semibold text-[var(--ink)]">{data.coinsurance_percent}%</p></div>}
            </div>
          )}
        </div>
      </div>

      {/* MH/SA Benefits */}
      {(data.mh_copay != null || data.sa_copay != null || data.mh_inpatient_days_remaining != null || data.sa_inpatient_days_remaining != null) && (
        <div>
          <span className="text-[9.5px] font-bold uppercase tracking-[0.22em] text-[var(--ink-mute)] block mb-2" style={{ fontFamily: "'JetBrains Mono', monospace" }}>Behavioral Health</span>
          {(data.mh_copay != null || data.mh_inpatient_days_remaining != null || data.mh_outpatient_visits_remaining != null) && (
            <div className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--hairline)] mb-2">
              <div className="flex items-center gap-1.5 mb-1.5"><Brain size={12} className="text-[var(--accent)]" /><span className="text-[10px] font-bold text-[var(--ink)] uppercase tracking-wider">Mental Health</span></div>
              <div className="divide-y divide-[var(--hairline)] text-[11px]">
                {data.mh_copay != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Copay</span><span className="font-medium text-[var(--ink)]">{formatCurrency(data.mh_copay)}</span></div>}
                {data.mh_coinsurance_percent != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Coinsurance</span><span className="font-medium text-[var(--ink)]">{data.mh_coinsurance_percent}%</span></div>}
                {data.mh_inpatient_days_remaining != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Inpatient Days Left</span><span className="font-medium text-[var(--ink)]">{data.mh_inpatient_days_remaining}</span></div>}
                {data.mh_outpatient_visits_remaining != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Outpatient Visits Left</span><span className="font-medium text-[var(--ink)]">{data.mh_outpatient_visits_remaining}</span></div>}
              </div>
            </div>
          )}
          {(data.sa_copay != null || data.sa_inpatient_days_remaining != null || data.sa_detox_days_remaining != null) && (
            <div className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--hairline)]">
              <div className="flex items-center gap-1.5 mb-1.5"><Pill size={12} className="text-[var(--accent-2)]" /><span className="text-[10px] font-bold text-[var(--ink)] uppercase tracking-wider">Substance Abuse</span></div>
              <div className="divide-y divide-[var(--hairline)] text-[11px]">
                {data.sa_copay != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Copay</span><span className="font-medium text-[var(--ink)]">{formatCurrency(data.sa_copay)}</span></div>}
                {data.sa_coinsurance_percent != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Coinsurance</span><span className="font-medium text-[var(--ink)]">{data.sa_coinsurance_percent}%</span></div>}
                {data.sa_inpatient_days_remaining != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Inpatient Days Left</span><span className="font-medium text-[var(--ink)]">{data.sa_inpatient_days_remaining}</span></div>}
                {data.sa_detox_days_remaining != null && <div className="flex justify-between py-1"><span className="text-[var(--ink-soft)]">Detox Days Left</span><span className="font-medium text-[var(--ink)]">{data.sa_detox_days_remaining}</span></div>}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Payer phone */}
      {data.payer_phone && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--hairline)]">
          <Phone size={12} className="text-[var(--accent)]" />
          <a href={`tel:${data.payer_phone}`} className="text-[11px] text-[var(--accent)] hover:underline">{data.payer_phone}</a>
        </div>
      )}

      {/* Footer actions — open the full B.E.N. module for this check
          (deep-links if we have an ID), or kick off a fresh verify. */}
      <div className="flex flex-col gap-1.5">
        {fullToolCheckId && (
          <button
            onClick={() => onOpenInFullTool(fullToolCheckId)}
            className="w-full py-2 rounded-lg text-[12px] font-semibold bg-[var(--surface-2)] text-[var(--ink)] border border-[var(--hairline)] hover:bg-[var(--surface-3)] hover:border-[var(--accent)] active:scale-[0.98] transition-all flex items-center justify-center gap-1.5"
            title="Open this check in the full B.E.N. tool"
          >
            <Maximize2 size={12} /> View in full B.E.N.
          </button>
        )}
        <button onClick={onNewCheck} className="w-full py-2 rounded-lg text-[12px] font-semibold bg-[var(--accent)] text-[var(--accent-ink)] hover:brightness-110 active:scale-[0.98] transition-all flex items-center justify-center gap-1.5">
          <RefreshCw size={13} /> New Check
        </button>
      </div>
    </div>
  )
}

// ─── History View ──────────────────────────────────────────────────────────

function HistoryView({ onBack, onViewCheck, onOpenInFullTool }: {
  onBack: () => void
  onViewCheck: (c: EligibilityCheck) => void
  onOpenInFullTool: (checkId?: string | number) => void
}) {
  const [checks, setChecks] = useState<EligibilityCheck[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')

  useEffect(() => {
    apiFetch(`${API_URL}/ben/eligibility/checks?page_size=30&page=1`)
      .then(r => r.ok ? r.json() : null)
      .then(data => { if (data?.items) setChecks(data.items) })
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const filtered = search
    ? checks.filter(c => `${c.patient_first_name ?? ''} ${c.patient_last_name ?? ''}`.toLowerCase().includes(search.toLowerCase()))
    : checks

  return (
    <div className="flex flex-col h-full">
      <button onClick={onBack} className="flex items-center gap-1 text-[11px] text-[var(--ink-soft)] hover:text-[var(--ink)] transition-colors self-start mb-3">
        <ArrowLeft size={14} /> Back
      </button>

      <div className="relative mb-3">
        <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-mute)]" />
        <input
          className="w-full pl-8 pr-3 py-2 rounded-lg text-[12px] bg-[var(--surface)] text-[var(--ink)] placeholder:text-[var(--ink-mute)] border border-[var(--hairline)] focus:border-[var(--accent)] focus:outline-none"
          placeholder="Search by patient name..."
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
      </div>

      <div className="flex-1 overflow-y-auto space-y-1.5">
        {loading && <div className="flex justify-center py-8"><div className="animate-spin h-5 w-5 border-2 border-[var(--accent)] border-t-transparent rounded-full" /></div>}
        {!loading && filtered.length === 0 && <p className="text-[11px] text-[var(--ink-mute)] text-center py-8">{search ? 'No matching checks' : 'No checks yet'}</p>}
        {filtered.map(c => (
          <div
            key={c.id}
            className="group flex items-stretch gap-1 rounded-lg bg-[var(--surface)] border border-[var(--hairline)] hover:border-[var(--accent-line)] transition-all overflow-hidden"
          >
            {/* Main row — opens the check in the slideout results view */}
            <button
              onClick={() => onViewCheck(c)}
              className="flex-1 min-w-0 text-left px-3 py-2"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <p className="text-[11px] font-medium text-[var(--ink)] truncate">{c.patient_first_name} {c.patient_last_name}</p>
                  <p className="text-[10px] text-[var(--ink-mute)]">{c.payer_name_from_response || 'Unknown'} · {new Date(c.created_at).toLocaleString()}</p>
                </div>
                <StatusBadge isActive={c.is_active} small />
              </div>
            </button>
            {/* Side action — jump straight to this check in the full
                B.E.N. tool (closes the slideout, deep-links by check id) */}
            <button
              onClick={(e) => { e.stopPropagation(); onOpenInFullTool(c.id) }}
              title="Open in full B.E.N. tool"
              aria-label="Open in full B.E.N. tool"
              className="px-2 flex items-center justify-center text-[var(--ink-mute)] hover:text-[var(--accent)] hover:bg-[var(--surface-2)] border-l border-[var(--hairline)] transition-colors"
            >
              <Maximize2 size={12} />
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}

// ─── Info Row helper ──────────────────────────────────────────────────────

function InfoRow({ icon, label, value }: { icon?: React.ReactNode; label: string; value?: string | null }) {
  if (!value) return null
  return (
    <div className="flex items-start gap-2">
      {icon && <span className="text-[var(--ink-mute)] mt-0.5">{icon}</span>}
      <div className="min-w-0">
        <span className="text-[9px] text-[var(--ink-mute)]">{label}</span>
        <p className="text-[11px] font-medium text-[var(--ink)] truncate">{value}</p>
      </div>
    </div>
  )
}
