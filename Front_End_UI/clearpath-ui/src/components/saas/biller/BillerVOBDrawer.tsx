import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  X, User, ShieldCheck, FileText, Upload, MessageSquare,
  Loader2, CheckCircle2, Send, Download, AlertCircle, ClipboardCheck, ExternalLink,
} from 'lucide-react'
import { crmApi } from '../../../services/crmApi'
import type { VOBDetailResponse, LeadNote, VOBParsePDFResponse } from '../../../services/crmApi'
import { ParsedFieldsReviewPanel } from '../../crm/ParsedFieldsReviewPanel'
import { PolicyDetailsSection } from '../../crm/PolicyDetailsSection'
import { VOBFilesList } from '../../crm/VOBFilesList'

interface BillerVOBDrawerProps {
  vobId: string | null
  onClose: () => void
  onCommitted: () => void // called after any state-changing action so the queue can refresh
}

const STATUS_LABEL: Record<string, string> = {
  sent: 'Sent',
  in_progress: 'In Progress',
  pending_approval: 'Pending Approval',
  approved: 'Approved',
  approved_with_funds: 'Approved w/ Funds',
  denied: 'Denied',
  expired: 'Expired',
}

const STATUS_TONE: Record<string, string> = {
  sent: 'border-sky-500/40 text-sky-300 bg-sky-500/10',
  in_progress: 'border-amber-500/40 text-amber-300 bg-amber-500/10',
  pending_approval: 'border-orange-500/40 text-orange-300 bg-orange-500/10',
  approved: 'border-emerald-500/40 text-emerald-300 bg-emerald-500/10',
  approved_with_funds: 'border-emerald-500/40 text-emerald-300 bg-emerald-500/10',
  denied: 'border-rose-500/40 text-rose-300 bg-rose-500/10',
  expired: 'border-slate-600 text-slate-400 bg-slate-800/40',
}

// Benefit fields the biller fills in. Order matches the typical phone-call
// flow with an insurance rep: identify plan, walk through accumulators, then
// per-service deductions.
const BENEFIT_FIELDS: { key: keyof BenefitDraft; label: string; type: 'number' | 'text'; prefix?: string; suffix?: string }[] = [
  { key: 'deductible',            label: 'Deductible',           type: 'number', prefix: '$' },
  { key: 'deductible_met',        label: 'Deductible Met',       type: 'number', prefix: '$' },
  { key: 'out_of_pocket_max',     label: 'Out-of-Pocket Max',    type: 'number', prefix: '$' },
  { key: 'oop_met',               label: 'Out-of-Pocket Met',    type: 'number', prefix: '$' },
  { key: 'copay',                 label: 'Copay',                type: 'number', prefix: '$' },
  { key: 'coinsurance_percent',   label: 'Coinsurance',          type: 'number', suffix: '%' },
]

interface BenefitDraft {
  deductible: string
  deductible_met: string
  out_of_pocket_max: string
  oop_met: string
  copay: string
  coinsurance_percent: string
  notes: string
}

const EMPTY_DRAFT: BenefitDraft = {
  deductible: '', deductible_met: '', out_of_pocket_max: '', oop_met: '',
  copay: '', coinsurance_percent: '', notes: '',
}

function toDraft(detail: VOBDetailResponse): BenefitDraft {
  const num = (v: number | null | undefined) => (v == null ? '' : String(v))
  return {
    deductible:           num(detail.deductible),
    deductible_met:       num((detail as { deductible_met?: number | null }).deductible_met),
    out_of_pocket_max:    num(detail.out_of_pocket_max),
    oop_met:              num((detail as { oop_met?: number | null }).oop_met),
    copay:                num((detail as { copay?: number | null }).copay),
    coinsurance_percent:  num((detail as { coinsurance_percent?: number | null }).coinsurance_percent),
    notes:                detail.notes ?? '',
  }
}

function draftToPatch(draft: BenefitDraft): Record<string, unknown> {
  const parseNum = (v: string) => (v === '' ? null : Number(v))
  return {
    deductible:           parseNum(draft.deductible),
    deductible_met:       parseNum(draft.deductible_met),
    out_of_pocket_max:    parseNum(draft.out_of_pocket_max),
    oop_met:              parseNum(draft.oop_met),
    copay:                parseNum(draft.copay),
    coinsurance_percent:  parseNum(draft.coinsurance_percent),
    notes:                draft.notes || null,
  }
}

// Errors can be very long (HTML 502 pages, stack traces). Truncate by default
// and let the user expand. Local component to keep BillerVOBDrawer self-contained.
function ErrorBanner({ message, onDismiss }: { message: string; onDismiss: () => void }) {
  const [expanded, setExpanded] = useState(false)
  const LIMIT = 200
  const isLong = message.length > LIMIT
  const shown = !isLong || expanded ? message : message.slice(0, LIMIT) + '…'
  return (
    <div className="mx-5 mt-4 flex items-start gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
      <AlertCircle className="mt-0.5 h-4 w-4 flex-shrink-0" />
      <div className="min-w-0 flex-1 break-words whitespace-pre-wrap">
        {shown}
        {isLong && (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="ml-2 text-xs underline text-rose-200 hover:text-rose-100"
          >
            {expanded ? 'Show less' : 'Show details'}
          </button>
        )}
      </div>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss error"
        className="ml-1 rounded p-0.5 text-rose-300 hover:bg-rose-500/20 hover:text-rose-100"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

export const BillerVOBDrawer = ({ vobId, onClose, onCommitted }: BillerVOBDrawerProps) => {
  const navigate = useNavigate()
  const [detail, setDetail] = useState<VOBDetailResponse | null>(null)
  const [draft, setDraft] = useState<BenefitDraft>(EMPTY_DRAFT)
  const [notes, setNotes] = useState<LeadNote[]>([])
  const [newNote, setNewNote] = useState('')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState<null | 'draft' | 'claim' | 'submit' | 'note' | 'pdf' | 'apply'>(null)
  const [error, setError] = useState<string | null>(null)
  const [parsedResult, setParsedResult] = useState<VOBParsePDFResponse | null>(null)
  // Bumped after every successful parse so VOBFilesList refetches the
  // attached-files list and surfaces the newly auto-saved PDF.
  const [filesRefreshKey, setFilesRefreshKey] = useState(0)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // ── Fetch detail + notes when vobId changes ────────────────────────
  const refetch = useCallback(async (id: string) => {
    setLoading(true)
    setError(null)
    try {
      const d = await crmApi.getVOBDetail(id)
      setDetail(d)
      setDraft(toDraft(d))
      if (d.lead_id) {
        const n = await crmApi
          .getLeadNotes(d.lead_id, { pageSize: 20 })
          .catch(() => ({ notes: [], total: 0 }))
        setNotes(n.notes || [])
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load VOB')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (vobId) refetch(vobId)
    else {
      setDetail(null)
      setDraft(EMPTY_DRAFT)
      setNotes([])
      setError(null)
    }
  }, [vobId, refetch])

  // Esc to close
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const status = detail?.status ?? ''
  const isReadOnly = ['pending_approval', 'approved', 'approved_with_funds', 'denied', 'expired'].includes(status)
  const canSubmit = status === 'in_progress' && !isReadOnly
  const canClaim = status === 'sent'

  // ── Actions ─────────────────────────────────────────────────────────
  const updateVOB = async (patch: Record<string, unknown>, action: typeof saving) => {
    if (!detail) return
    setSaving(action)
    setError(null)
    try {
      const updated = await crmApi.updateLeadVOB(detail.lead_id, detail.id, patch)
      // Hydrate local state from the response so the UI reflects committed values.
      setDetail((prev) => prev ? { ...prev, ...updated } as VOBDetailResponse : prev)
      onCommitted()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(null)
    }
  }

  const handleClaim = () => updateVOB({ status: 'in_progress' }, 'claim')
  const handleSaveDraft = () => updateVOB(draftToPatch(draft), 'draft')
  const handleSubmit = () => updateVOB({ ...draftToPatch(draft), status: 'pending_approval' }, 'submit')

  const handleAddNote = async () => {
    if (!detail || !newNote.trim()) return
    setSaving('note')
    setError(null)
    try {
      const created = await crmApi.createLeadNote(detail.lead_id, {
        content: newNote.trim(),
        note_type: 'comment',
      })
      setNotes((prev) => [created, ...prev])
      setNewNote('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Add note failed')
    } finally {
      setSaving(null)
    }
  }

  const handleDownloadPdf = async () => {
    if (!detail) return
    try {
      const blob = await crmApi.downloadVobPdf(detail.id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `VOB_${detail.lead_name || detail.lead_id}_${detail.id.slice(0, 8)}.pdf`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Download failed')
    }
  }

  // Parse only — surface the extracted fields in a review panel so the biller
  // can confirm before they're written. (The previous flow auto-applied a
  // possibly-wrong parse and there was no way to back it out.)
  const handleUploadPdf = async (file: File) => {
    if (!detail?.id) {
      setError('VOB details are still loading — please wait a moment and try again.')
      return
    }
    setSaving('pdf')
    setError(null)
    setParsedResult(null)
    try {
      const parsed = await crmApi.parseVobPdf(detail.lead_id, detail.id, file)
      setParsedResult(parsed)
      // Parse-pdf endpoint auto-saves the source PDF to S3 + CRMLeadFile —
      // refresh the attached-files list so the new row appears immediately.
      setFilesRefreshKey((k) => k + 1)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'PDF parse failed')
    } finally {
      setSaving(null)
    }
  }

  const handleApplyParsed = async () => {
    if (!detail?.id || !parsedResult) return
    setSaving('apply')
    setError(null)
    try {
      // Forward the FULL parser output so the server can stash it in
      // parsed_pdf_data JSONB — preserves any field the column allowlists
      // currently drop (subscriber_address, accreditations, etc.).
      await crmApi.applyParsedVobPdf(detail.lead_id, detail.id, {
        vob_updates: parsedResult.vob_updates,
        lead_updates: parsedResult.lead_updates || {},
        field_map: parsedResult.field_map,
        sections: parsedResult.sections,
        coverage_services: parsedResult.coverage_services,
        accreditations: parsedResult.accreditations,
        parse_quality: parsedResult.parse_quality,
      })
      setParsedResult(null)
      await refetch(detail.id)
      onCommitted()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Apply failed')
    } finally {
      setSaving(null)
    }
  }

  const lead = detail?.lead_context
  const ben = detail?.ben_eligibility

  // ── Patient & insurance summary fields ─────────────────────────────
  const patientRows = useMemo(() => [
    { label: 'Patient',         value: lead?.patient_name || lead?.contact_name },
    { label: 'DOB',             value: lead?.patient_dob },
    { label: 'Phone',           value: lead?.contact_phone },
    { label: 'Insurance',       value: lead?.insurance_name || lead?.insurance_picklist },
    { label: 'Member ID',       value: lead?.policy_number },
    { label: 'Group',           value: lead?.group_id },
    { label: 'Subscriber',      value: lead?.primary_subscriber },
    { label: 'Subscriber DOB',  value: lead?.subscriber_dob },
    { label: 'Employer',        value: lead?.subscriber_employer },
    { label: 'Facility',        value: lead?.facility_name },
  ], [lead])

  if (!vobId) return null

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-slate-950/70 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden
      />

      {/* Drawer panel */}
      <aside
        role="dialog"
        aria-label="VOB detail"
        className="relative flex h-full w-full max-w-3xl flex-col border-l border-slate-800 bg-slate-950 shadow-2xl"
      >
        {/* Header */}
        <header className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-3">
              <h2 className="truncate text-lg font-semibold text-white">
                {detail?.lead_name || (loading ? 'Loading…' : 'VOB Record')}
              </h2>
              {status && (
                <span className={`rounded-full border px-2 py-0.5 text-xs font-semibold uppercase tracking-wider ${STATUS_TONE[status] ?? ''}`}>
                  {STATUS_LABEL[status] ?? status}
                </span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              {lead?.insurance_name || lead?.insurance_picklist || 'Insurance unknown'} · Lead #{detail?.lead_id ?? '—'}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {detail?.lead_id && (
              <button
                type="button"
                onClick={() => {
                  const id = detail.lead_id
                  onClose()
                  navigate(`/saas/crm/leads/${id}`)
                }}
                className="flex items-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20"
                title="Open lead"
              >
                <ExternalLink className="h-4 w-4" />
                <span>Open Lead</span>
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rounded-md p-1.5 text-slate-400 hover:bg-slate-900 hover:text-slate-200"
              aria-label="Close drawer"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </header>

        {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {loading || !detail ? (
            <div className="flex h-full items-center justify-center text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading VOB…
            </div>
          ) : (
            <div className="space-y-6">
              {/* Section 1 — Patient & Insurance */}
              <Section icon={User} title="Patient & Insurance" subtitle="Read-only context from the lead record">
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                  {patientRows.map((r) => (
                    <div key={r.label} className="flex flex-col">
                      <dt className="text-xs uppercase tracking-wider text-slate-500">{r.label}</dt>
                      <dd className="text-slate-200">{r.value || '—'}</dd>
                    </div>
                  ))}
                </dl>
              </Section>

              {/* Section 2 — Benefits Entry */}
              <Section icon={ShieldCheck} title="Benefits Entry" subtitle="Fill in what insurance confirmed on the call">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {BENEFIT_FIELDS.map(({ key, label, type, prefix, suffix }) => (
                    <label key={key} className="flex flex-col gap-1">
                      <span className="text-xs uppercase tracking-wider text-slate-500">{label}</span>
                      <div className="relative">
                        {prefix && (
                          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm text-slate-500">{prefix}</span>
                        )}
                        <input
                          type={type}
                          value={draft[key]}
                          disabled={isReadOnly}
                          onChange={(e) => setDraft((d) => ({ ...d, [key]: e.target.value }))}
                          className={`w-full rounded-md border border-slate-800 bg-slate-950 py-1.5 text-sm text-slate-200 focus:border-teal-500/50 focus:outline-none focus:ring-1 focus:ring-teal-500/40 disabled:opacity-60 ${prefix ? 'pl-7' : 'pl-3'} ${suffix ? 'pr-7' : 'pr-3'}`}
                        />
                        {suffix && (
                          <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-sm text-slate-500">{suffix}</span>
                        )}
                      </div>
                    </label>
                  ))}
                </div>
                {ben && (
                  <div className="mt-3 rounded-md border border-slate-800 bg-slate-900/40 px-3 py-2 text-xs text-slate-400">
                    B.E.N. eligibility on file ({ben.payer_name || 'unknown payer'}): in-network deductible $
                    {ben.ind_deductible_total ?? '—'} (met $
                    {ben.ind_deductible_met ?? '—'}), OOP max $
                    {ben.ind_oop_max ?? '—'}. Use as a reference — confirm with the rep before submitting.
                  </div>
                )}
              </Section>

              {/* Section 2.4 — VOB Source Documents (auto-saved on parse) */}
              {/* Every parsed PDF is persisted to S3 + CRMLeadFile so an */}
              {/* admin can re-pull the source document weeks later when a */}
              {/* payer disputes a benefit summary. */}
              <Section icon={FileText} title="VOB Source Documents" subtitle="Original uploaded PDFs — saved on parse">
                <VOBFilesList leadId={detail.lead_id} vobId={detail.id} refreshKey={filesRefreshKey} />
              </Section>

              {/* Section 2.5 — Policy & Coverage Details (auto-filled from PDF) */}
              <PolicyDetailsSection detail={detail} />

              {/* Section 3 — Documents */}
              <Section icon={FileText} title="Documents" subtitle="Upload billing-company PDF to auto-fill benefits; download a branded VOB summary">
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="application/pdf"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) handleUploadPdf(f)
                      // Reset so re-uploading the same file fires onChange again.
                      e.target.value = ''
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={!!saving || isReadOnly || !detail?.id}
                    title={!detail?.id ? 'VOB details still loading…' : !!saving ? 'Disabled while another change is saving' : ''}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:border-slate-600 hover:bg-slate-900 disabled:opacity-50"
                  >
                    {saving === 'pdf' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                    {saving === 'pdf' ? 'Parsing…' : 'Upload & parse PDF'}
                  </button>
                  <button
                    type="button"
                    onClick={handleDownloadPdf}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:border-slate-600 hover:bg-slate-900"
                  >
                    <Download className="h-4 w-4" />
                    Download VOB summary
                  </button>
                </div>

                {parsedResult && (
                  <div className="mt-3">
                    <ParsedFieldsReviewPanel
                      result={parsedResult}
                      applying={saving === 'apply'}
                      onApply={handleApplyParsed}
                      onDiscard={() => setParsedResult(null)}
                      leadUpdatesDeferred
                    />
                  </div>
                )}
              </Section>

              {/* Section 4 — Notes */}
              <Section icon={MessageSquare} title="Notes" subtitle="Internal — visible to managers on this lead">
                {!isReadOnly && (
                  <div className="mb-3 flex items-start gap-2">
                    <textarea
                      value={newNote}
                      onChange={(e) => setNewNote(e.target.value)}
                      rows={2}
                      placeholder="Add a note…"
                      className="flex-1 rounded-md border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-200 placeholder-slate-500 focus:border-teal-500/50 focus:outline-none focus:ring-1 focus:ring-teal-500/40"
                    />
                    <button
                      type="button"
                      onClick={handleAddNote}
                      disabled={!newNote.trim() || saving === 'note'}
                      className="inline-flex items-center gap-1 self-stretch rounded-md border border-teal-500/40 bg-teal-500/10 px-3 text-sm font-medium text-teal-200 hover:bg-teal-500/15 disabled:opacity-50"
                    >
                      {saving === 'note' ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Add'}
                    </button>
                  </div>
                )}
                {notes.length === 0 ? (
                  <div className="text-sm text-slate-500">No notes yet.</div>
                ) : (
                  <ul className="space-y-2">
                    {notes.map((n) => (
                      <li key={n.id} className="rounded-md border border-slate-800 bg-slate-900/40 px-3 py-2 text-sm text-slate-200">
                        <div className="whitespace-pre-wrap">{n.content}</div>
                        <div className="mt-1 text-xs text-slate-500">
                          {n.user_name || 'Unknown'} · {new Date(n.created_at).toLocaleString()}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </Section>
            </div>
          )}
        </div>

        {/* Footer — workflow actions */}
        <footer className="flex items-center justify-end gap-2 border-t border-slate-800 bg-slate-950/90 px-5 py-3">
          {status === 'pending_approval' && (
            <div className="mr-auto flex items-center gap-2 text-sm text-amber-300">
              <Clock />
              Awaiting manager review
            </div>
          )}
          {(status === 'approved' || status === 'approved_with_funds') && (
            <div className="mr-auto flex items-center gap-2 text-sm text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              {STATUS_LABEL[status]}
            </div>
          )}
          {status === 'denied' && (
            <div className="mr-auto flex items-center gap-2 text-sm text-rose-300">
              <AlertCircle className="h-4 w-4" />
              Denied
            </div>
          )}

          {canClaim && (
            <button
              type="button"
              onClick={handleClaim}
              disabled={!!saving}
              className="inline-flex items-center gap-1.5 rounded-md border border-teal-500/40 bg-teal-500/10 px-4 py-2 text-sm font-medium text-teal-200 hover:bg-teal-500/15 disabled:opacity-50"
            >
              {saving === 'claim' ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardCheck className="h-4 w-4" />}
              Claim
            </button>
          )}

          {status === 'in_progress' && (
            <>
              <button
                type="button"
                onClick={handleSaveDraft}
                disabled={!!saving}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 px-4 py-2 text-sm text-slate-200 hover:border-slate-600 hover:bg-slate-900 disabled:opacity-50"
              >
                {saving === 'draft' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Save draft
              </button>
              <button
                type="button"
                onClick={handleSubmit}
                disabled={!canSubmit || !!saving}
                className="inline-flex items-center gap-1.5 rounded-md border border-teal-500/40 bg-teal-500/10 px-4 py-2 text-sm font-medium text-teal-200 hover:bg-teal-500/15 disabled:opacity-50"
              >
                {saving === 'submit' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                Submit for approval
              </button>
            </>
          )}
        </footer>
      </aside>
    </div>
  )
}

interface SectionProps {
  icon: React.ComponentType<{ className?: string }>
  title: string
  subtitle?: string
  children: React.ReactNode
}

const Section = ({ icon: Icon, title, subtitle, children }: SectionProps) => (
  <section className="rounded-lg border border-slate-800 bg-slate-900/40 p-4">
    <div className="mb-3 flex items-start gap-2">
      <Icon className="mt-0.5 h-4 w-4 text-teal-300" />
      <div>
        <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
        {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
      </div>
    </div>
    {children}
  </section>
)

// Tiny inline clock-glyph for the pending-approval banner — avoids reusing
// the Lucide import path twice in render.
const Clock = () => (
  <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="10" /><polyline points="12 6 12 12 16 14" />
  </svg>
)

export default BillerVOBDrawer
