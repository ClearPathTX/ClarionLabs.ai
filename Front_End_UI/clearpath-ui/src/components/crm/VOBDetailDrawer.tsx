import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  X, Shield, CheckCircle2, XCircle, AlertTriangle,
  Upload, Trash2, FileText, Loader2, User, Download, ScanSearch, ExternalLink,
} from 'lucide-react'
import { crmApi } from '../../services/crmApi'
import type { VOBDetailResponse, VOBUpdateRequest, BenEligibilitySummary, VOBParsePDFResponse } from '../../services/crmApi'
import { CollapsibleSection } from './CollapsibleSection'
import { getCrmBase } from './CRMLayout'
import { ParsedFieldsReviewPanel } from './ParsedFieldsReviewPanel'
import { PolicyDetailsBlocks, hasPolicyData } from './PolicyDetailsSection'
import { VOBFilesList } from './VOBFilesList'
import { useCRM } from '../../contexts/CRMContext'

/* ------------------------------------------------------------------ */
/*  Props                                                              */
/* ------------------------------------------------------------------ */

interface VOBDetailDrawerProps {
  open: boolean
  onClose: () => void
  vobId: string | null
  leadId: number | null
  onUpdate: () => void
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

const fmt = (n: number | null | undefined) =>
  n != null ? `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—'

const pct = (n: number | null | undefined) => (n != null ? `${n}%` : '—')

const STATUS_LABELS: Record<string, { label: string; cls: string }> = {
  sent:                { label: 'Sent',                cls: 'bg-blue-500/10 text-blue-400 border-blue-500/20' },
  in_progress:         { label: 'In Progress',         cls: 'bg-(--warn-soft) text-(--warn) border-(--warn-line)' },
  pending_approval:    { label: 'Pending Approval',    cls: 'bg-orange-500/10 text-orange-400 border-orange-500/20' },
  approved:            { label: 'Approved',             cls: 'bg-(--ok-soft) text-(--ok) border-(--ok-line)' },
  approved_with_funds: { label: 'Approved w/ Funds',   cls: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' },
  denied:              { label: 'Denied',               cls: 'bg-(--crit-soft) text-(--crit) border-(--crit-line)' },
  expired:             { label: 'Expired',              cls: 'bg-(--surface-2) text-(--ink-soft) border-(--hairline-2)' },
}

const PRIORITY_LABELS: Record<string, { label: string; cls: string }> = {
  urgent: { label: 'Urgent', cls: 'bg-(--crit-soft) text-(--crit)' },
  high:   { label: 'High',   cls: 'bg-(--warn-soft) text-(--warn)' },
  medium: { label: 'Medium', cls: 'bg-(--warn-soft) text-(--warn)' },
  low:    { label: 'Low',    cls: 'bg-(--surface-2) text-(--ink-soft)' },
}

/* ------------------------------------------------------------------ */
/*  Stat Card (read-only)                                              */
/* ------------------------------------------------------------------ */

function InfoRow({ label, value }: { label: string; value: string | null | undefined }) {
  if (!value) return null
  return (
    <div className="flex items-center justify-between py-1.5 px-2">
      <span className="text-xs text-(--ink-mute) w-36 shrink-0">{label}</span>
      <span className="text-sm text-(--ink) text-right truncate">{value}</span>
    </div>
  )
}

function StatCell({ label, value, accent }: { label: string; value: string; accent?: string }) {
  return (
    <div className="bg-(--surface-2) rounded-xl p-3 border border-(--hairline-2)/30">
      <p className="text-[10px] text-(--ink-mute) uppercase tracking-wider mb-0.5">{label}</p>
      <p className={`text-lg font-bold ${accent || 'text-(--ink)'}`}>{value}</p>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  Inline editable field                                              */
/* ------------------------------------------------------------------ */

function InlineField({
  label, value, type = 'text', onSave, disabled,
}: {
  label: string
  value: string | number | null
  type?: 'text' | 'number' | 'currency' | 'textarea' | 'select'
  options?: { value: string; label: string }[]
  onSave: (val: string) => void
  disabled?: boolean
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(String(value ?? ''))
  const inputRef = useRef<HTMLInputElement | HTMLTextAreaElement>(null)

  useEffect(() => { setDraft(String(value ?? '')) }, [value])
  useEffect(() => { if (editing) inputRef.current?.focus() }, [editing])

  const commit = () => {
    setEditing(false)
    if (draft !== String(value ?? '')) onSave(draft)
  }

  const display = type === 'currency' && value != null ? fmt(Number(value)) : String(value ?? '—')

  if (disabled || !editing) {
    return (
      <div
        className={`group flex items-center justify-between py-1.5 px-2 rounded-lg ${disabled ? '' : 'hover:bg-(--surface-3)/30 cursor-pointer'}`}
        onClick={() => !disabled && setEditing(true)}
      >
        <span className="text-xs text-(--ink-mute) w-36 shrink-0">{label}</span>
        <span className="text-sm text-(--ink) text-right truncate">{display}</span>
      </div>
    )
  }

  return (
    <div className="flex items-center gap-2 py-1 px-2">
      <span className="text-xs text-(--ink-mute) w-36 shrink-0">{label}</span>
      {type === 'textarea' ? (
        <textarea
          ref={inputRef as any}
          value={draft}
          onChange={e => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={e => e.key === 'Escape' && (setEditing(false), setDraft(String(value ?? '')))}
          rows={3}
          className="flex-1 px-2 py-1 text-sm bg-(--surface-2) border border-(--accent-line) rounded-lg text-(--ink) focus:outline-none"
        />
      ) : (
        <input
          ref={inputRef as any}
          type={type === 'currency' || type === 'number' ? 'number' : 'text'}
          step={type === 'currency' ? '0.01' : undefined}
          value={draft}
          onChange={e => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={e => {
            if (e.key === 'Enter') commit()
            if (e.key === 'Escape') { setEditing(false); setDraft(String(value ?? '')) }
          }}
          className="flex-1 px-2 py-1 text-sm bg-(--surface-2) border border-(--accent-line) rounded-lg text-(--ink) focus:outline-none text-right"
        />
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  Stedi Eligibility Section                                          */
/* ------------------------------------------------------------------ */

function StediSection({ ben }: { ben: BenEligibilitySummary }) {
  const hasOon = ben.ind_deductible_oon_remaining != null || ben.ind_oop_oon_remaining != null
    || ben.fam_deductible_oon_remaining != null || ben.fam_oop_oon_remaining != null
    || ben.copay_oon_amount != null || ben.coinsurance_oon_percent != null

  const hasMhSa = ben.mh_inpatient_days_remaining != null || ben.sa_detox_days_remaining != null
    || ben.residential_days_remaining != null

  return (
    <div className="space-y-3">
      {/* Active / Inactive banner */}
      <div className={`rounded-xl p-3 border-2 flex items-center gap-3 ${
        ben.is_active
          ? 'bg-(--ok-soft) border-(--ok-line)'
          : 'bg-(--crit-soft) border-(--crit-line)'
      }`}>
        {ben.is_active ? <CheckCircle2 className="w-6 h-6 text-(--ok)" /> : <XCircle className="w-6 h-6 text-(--crit)" />}
        <div>
          <p className={`text-base font-bold ${ben.is_active ? 'text-(--ok)' : 'text-(--crit)'}`}>
            {ben.is_active ? 'Active Coverage' : 'Inactive Coverage'}
          </p>
          <p className="text-xs text-(--ink-soft)">
            {ben.payer_name}{ben.plan_name ? ` • ${ben.plan_name}` : ''}{ben.plan_type ? ` (${ben.plan_type})` : ''}
          </p>
        </div>
      </div>

      {/* Subscriber */}
      {ben.subscriber_name && (
        <p className="text-xs text-(--ink-mute)">Subscriber: <span className="text-(--ink)">{ben.subscriber_name}</span></p>
      )}

      {/* In-network grid */}
      <p className="text-[10px] font-semibold text-(--ok) uppercase tracking-wider">In-Network</p>
      <div className="grid grid-cols-2 gap-2">
        <StatCell label="Deductible Remaining" value={fmt(ben.ind_deductible_remaining)} accent="text-(--accent)" />
        <StatCell label="OOP Remaining" value={fmt(ben.ind_oop_remaining)} accent="text-(--accent-2)" />
        <StatCell label="Copay" value={fmt(ben.copay_amount)} accent="text-(--ok)" />
        <StatCell label="Coinsurance" value={pct(ben.coinsurance_percent)} accent="text-(--warn)" />
      </div>

      {/* OON grid */}
      {hasOon && (
        <>
          <p className="text-[10px] font-semibold text-orange-400 uppercase tracking-wider pt-1">Out-of-Network</p>
          <div className="grid grid-cols-2 gap-2">
            <StatCell label="Deductible Remaining" value={fmt(ben.ind_deductible_oon_remaining ?? ben.fam_deductible_oon_remaining)} />
            <StatCell label="OOP Remaining" value={fmt(ben.ind_oop_oon_remaining ?? ben.fam_oop_oon_remaining)} />
            <StatCell label="Copay" value={fmt(ben.copay_oon_amount)} />
            <StatCell label="Coinsurance" value={pct(ben.coinsurance_oon_percent)} />
          </div>
        </>
      )}

      {/* MH / SA days */}
      {hasMhSa && (
        <>
          <p className="text-[10px] font-semibold text-(--accent-2) uppercase tracking-wider pt-1">Treatment Days</p>
          <div className="grid grid-cols-3 gap-2">
            {ben.mh_inpatient_days_remaining != null && (
              <StatCell label="MH Inpatient" value={`${ben.mh_inpatient_days_remaining} days`} />
            )}
            {ben.sa_detox_days_remaining != null && (
              <StatCell label="SA Detox" value={`${ben.sa_detox_days_remaining} days`} />
            )}
            {ben.residential_days_remaining != null && (
              <StatCell label="Residential" value={`${ben.residential_days_remaining} days`} />
            )}
          </div>
        </>
      )}

      {/* Prior auth */}
      {ben.prior_auth_required != null && (
        <div className={`rounded-lg p-2 border text-xs flex items-center gap-2 ${
          ben.prior_auth_required ? 'bg-(--warn-soft) border-(--warn-line) text-(--warn)' : 'bg-(--ok-soft) border-(--ok-line) text-(--ok)'
        }`}>
          <AlertTriangle className="w-3.5 h-3.5" />
          Prior Auth: {ben.prior_auth_required ? 'Required' : 'Not Required'}
          {ben.prior_auth_phone && <span className="ml-auto text-(--ink-mute)">{ben.prior_auth_phone}</span>}
        </div>
      )}

      {/* Check date */}
      {ben.check_date && (
        <p className="text-[10px] text-(--ink-mute) text-right">
          Checked {new Date(ben.check_date).toLocaleDateString()} {new Date(ben.check_date).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
        </p>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/*  Main Drawer                                                        */
/* ------------------------------------------------------------------ */

export function VOBDetailDrawer({ open, onClose, vobId, leadId, onUpdate }: VOBDetailDrawerProps) {
  const { orgCrmConfig } = useCRM()
  const isBiller = orgCrmConfig.user_role === 'biller'
  const navigate = useNavigate()

  const [detail, setDetail] = useState<VOBDetailResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  // Status action modals
  const [showDenyModal, setShowDenyModal] = useState(false)
  const [denyReason, setDenyReason] = useState('')
  const [showApproveNotes, setShowApproveNotes] = useState(false)
  const [approveNotes, setApproveNotes] = useState('')
  const [approveIntent, setApproveIntent] = useState<'approved' | 'approved_with_funds'>('approved')

  // Files
  const [files, setFiles] = useState<any[]>([])
  const [uploading, setUploading] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // PDF Auto-Parse
  const [parsing, setParsing] = useState(false)
  const [parsedResult, setParsedResult] = useState<VOBParsePDFResponse | null>(null)
  const [showParseReview, setShowParseReview] = useState(false)
  const [applyingParsed, setApplyingParsed] = useState(false)
  const parseFileInputRef = useRef<HTMLInputElement>(null)
  // Bumped after every successful parse so VOBFilesList refetches the
  // attached-files list and shows the newly auto-saved PDF without
  // requiring a full drawer remount.
  const [filesRefreshKey, setFilesRefreshKey] = useState(0)

  /* ── Fetch ──────────────────────────────────────────────────────── */

  const fetchDetail = useCallback(async () => {
    if (!vobId) return
    setLoading(true)
    setError(null)
    try {
      const data = await crmApi.getVOBDetail(vobId)
      setDetail(data)
      // fetch files
      if (data.lead_id) {
        try {
          const f = await crmApi.getVOBFiles(data.lead_id, vobId)
          setFiles(f)
        } catch { setFiles([]) }
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load VOB detail')
    } finally {
      setLoading(false)
    }
  }, [vobId])

  useEffect(() => {
    if (open && vobId) {
      fetchDetail()
      setShowDenyModal(false)
      setShowApproveNotes(false)
      setDenyReason('')
      setApproveNotes('')
    }
  }, [open, vobId, fetchDetail])

  // ESC to close
  useEffect(() => {
    if (!open) return
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [open, onClose])

  // Lock body scroll
  useEffect(() => {
    if (open) document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = '' }
  }, [open])

  /* ── Field save ─────────────────────────────────────────────────── */

  const saveField = async (field: string, value: string) => {
    if (!detail || !leadId) return
    setSaving(true)
    try {
      const payload: VOBUpdateRequest = {}
      const numericFields = ['deductible', 'deductible_met', 'out_of_pocket_max', 'oop_met', 'copay', 'minimum_amount_needed', 'coinsurance_percent']
      if (numericFields.includes(field)) {
        (payload as any)[field] = value ? Number(value) : null
      } else {
        (payload as any)[field] = value || null
      }
      await crmApi.updateLeadVOB(detail.lead_id, detail.id, payload)
      await fetchDetail()
    } catch (err: any) {
      console.error('Save failed:', err)
    } finally {
      setSaving(false)
    }
  }

  /* ── Status actions ─────────────────────────────────────────────── */

  const changeStatus = async (status: string, extra: Partial<VOBUpdateRequest> = {}) => {
    if (!detail || !leadId) return
    setSaving(true)
    try {
      await crmApi.updateLeadVOB(detail.lead_id, detail.id, { status: status as any, ...extra })
      setShowDenyModal(false)
      setShowApproveNotes(false)
      onUpdate()
      // Refetch detail so the drawer shows updated status/buttons
      await fetchDetail()
    } catch (err: any) {
      console.error('Status change failed:', err)
    } finally {
      setSaving(false)
    }
  }

  /* ── File upload ────────────────────────────────────────────────── */

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !detail) return
    setUploading(true)
    try {
      await crmApi.uploadVOBFile(detail.lead_id, detail.id, file)
      const f = await crmApi.getVOBFiles(detail.lead_id, detail.id)
      setFiles(f)
    } catch (err: any) {
      console.error('Upload failed:', err)
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const handleFileDelete = async (fileId: string) => {
    if (!detail) return
    try {
      await crmApi.deleteVOBFile(detail.lead_id, detail.id, fileId)
      setFiles(prev => prev.filter(f => f.id !== fileId))
    } catch (err: any) {
      console.error('Delete failed:', err)
    }
  }

  /* ── PDF download ───────────────────────────────────────────────── */

  const [downloading, setDownloading] = useState(false)

  const handleDownloadPdf = async () => {
    if (!detail) return
    setDownloading(true)
    try {
      const blob = await crmApi.downloadVobPdf(detail.id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `VOB_${(detail.lead_name || detail.lead_id || '').toString().replace(/\s+/g, '_')}_${new Date().toISOString().slice(0, 10)}.pdf`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch (err: any) {
      console.error('PDF download failed:', err)
    } finally {
      setDownloading(false)
    }
  }

  /* ── PDF Auto-Parse ────────────────────────────────────────────── */

  const handleParsePdf = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !detail) return
    setParsing(true)
    setParsedResult(null)
    try {
      const result = await crmApi.parseVobPdf(detail.lead_id, detail.id, file)
      setParsedResult(result)
      // Parse-pdf endpoint auto-saves the source PDF to S3 + CRMLeadFile,
      // so refresh the attached-files list to surface the new row.
      setFilesRefreshKey((k) => k + 1)
      if (result.error) {
        console.error('Parse error:', result.error)
      } else {
        setShowParseReview(true)
      }
    } catch (err: any) {
      console.error('Parse failed:', err)
    } finally {
      setParsing(false)
      if (parseFileInputRef.current) parseFileInputRef.current.value = ''
    }
  }

  const handleApplyParsed = async () => {
    if (!detail || !parsedResult) return
    setApplyingParsed(true)
    try {
      // Forward the FULL parser output (not just filtered updates) so the
      // server can stash field_map + sections in parsed_pdf_data JSONB.
      // Without this, any parsed field outside the column allowlist is lost.
      await crmApi.applyParsedVobPdf(detail.lead_id, detail.id, {
        vob_updates: parsedResult.vob_updates,
        lead_updates: parsedResult.lead_updates,
        save_full_parsed: true,
        field_map: parsedResult.field_map,
        sections: parsedResult.sections,
        coverage_services: parsedResult.coverage_services,
        accreditations: parsedResult.accreditations,
        parse_quality: parsedResult.parse_quality,
      })
      setShowParseReview(false)
      setParsedResult(null)
      fetchDetail()
      onUpdate()
    } catch (err: any) {
      console.error('Apply parsed failed:', err)
    } finally {
      setApplyingParsed(false)
    }
  }

  /* ── Render ─────────────────────────────────────────────────────── */

  if (!open) return null

  const DEFAULT_STATUS = { label: 'Unknown', cls: 'bg-(--surface-2) text-(--ink-soft) border-(--hairline-2)' }
  const statusCfg = detail ? STATUS_LABELS[detail.status] || DEFAULT_STATUS : DEFAULT_STATUS
  const priorityCfg = detail?.file_priority ? PRIORITY_LABELS[detail.file_priority] : null
  const isFinalized = detail?.status === 'approved' || detail?.status === 'approved_with_funds' || detail?.status === 'denied'

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/40" onClick={onClose} />

      {/* Drawer */}
      <div className="relative w-full max-w-xl h-full flex flex-col bg-(--canvas) border-l border-(--hairline) shadow-2xl overflow-hidden animate-in slide-in-from-right duration-200">

        {/* ── Header ──────────────────────────────────────────────── */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-(--hairline) bg-(--surface)/80 shrink-0">
          <div className="min-w-0">
            <h2 className="text-base font-bold text-(--ink) truncate">
              {detail?.lead_name || (detail ? `Prospect #${detail.lead_id}` : 'Loading...')}
            </h2>
            <div className="flex items-center gap-2 mt-1 flex-wrap">
              {detail && (
                <span className={`text-[10px] px-2 py-0.5 rounded-full border font-medium ${statusCfg.cls}`}>
                  {statusCfg.label}
                </span>
              )}
              {priorityCfg && (
                <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${priorityCfg.cls}`}>
                  {priorityCfg.label}
                </span>
              )}
              {detail?.insurance_provider && (
                <span className="text-[10px] text-(--ink-mute)">{detail.insurance_provider}</span>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            {detail?.lead_id && (
              <button
                onClick={() => {
                  const id = detail.lead_id
                  onClose()
                  navigate(`${getCrmBase()}/leads/${id}`)
                }}
                title="Open lead"
                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-(--accent-soft) hover:bg-(--accent)/30 text-(--accent) border border-(--accent-line) transition-colors text-xs font-medium"
              >
                <ExternalLink className="w-4 h-4" />
                <span>Open Lead</span>
              </button>
            )}
            {detail && (
              <button
                onClick={handleDownloadPdf}
                disabled={downloading}
                title="Download PDF"
                className="p-2 rounded-lg hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--accent) transition-colors"
              >
                {downloading ? <Loader2 className="w-5 h-5 animate-spin" /> : <Download className="w-5 h-5" />}
              </button>
            )}
            <button onClick={onClose} className="p-2 rounded-lg hover:bg-(--surface-3) text-(--ink-soft) hover:text-(--ink) transition-colors">
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* ── Body ────────────────────────────────────────────────── */}
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {loading && (
            <div className="flex items-center justify-center py-16">
              <Loader2 className="w-6 h-6 animate-spin text-(--accent)" />
            </div>
          )}

          {error && (
            <div className="p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) text-sm">{error}</div>
          )}

          {detail && !loading && (
            <>
              {/* ── Section 1: Stedi Eligibility (read-only) ───── */}
              {detail.ben_eligibility && (
                <CollapsibleSection title="Stedi Eligibility" icon={<Shield className="w-4 h-4" />} accentColor="green" defaultOpen>
                  <StediSection ben={detail.ben_eligibility} />
                </CollapsibleSection>
              )}

              {!detail.ben_eligibility && (
                <div className="text-xs text-(--ink-mute) py-2 px-3 bg-(--surface-2) rounded-lg border border-(--hairline-2)/30">
                  No B.E.N. check linked — this VOB was created manually.
                </div>
              )}

              {/* ── Section 1b: Patient & Insurance (read-only) ── */}
              {detail.lead_context && (
                <CollapsibleSection title="Patient &amp; Insurance" icon={<User className="w-4 h-4" />} accentColor="orange" defaultOpen={!detail.ben_eligibility}>
                  <div className="divide-y divide-(--hairline-2)/20">
                    {detail.lead_context.contact_name && (
                      <InfoRow label="Name" value={detail.lead_context.patient_name || detail.lead_context.contact_name} />
                    )}
                    {detail.lead_context.patient_dob && <InfoRow label="DOB" value={detail.lead_context.patient_dob} />}
                    {detail.lead_context.patient_gender && <InfoRow label="Gender" value={detail.lead_context.patient_gender} />}
                    {detail.lead_context.contact_phone && <InfoRow label="Phone" value={detail.lead_context.contact_phone} />}
                    {detail.lead_context.contact_email && <InfoRow label="Email" value={detail.lead_context.contact_email} />}
                    {detail.lead_context.facility_name && <InfoRow label="Facility" value={detail.lead_context.facility_name} />}

                    {/* Primary Insurance */}
                    {(detail.lead_context.insurance_name || detail.lead_context.insurance_picklist) && (
                      <>
                        <div className="pt-2 pb-1 px-2"><p className="text-[10px] font-semibold text-(--accent) uppercase tracking-wider">Primary Insurance</p></div>
                        <InfoRow label="Payer" value={detail.lead_context.insurance_name || detail.lead_context.insurance_picklist} />
                        {detail.lead_context.policy_number && <InfoRow label="Member / Policy #" value={detail.lead_context.policy_number} />}
                        {detail.lead_context.group_id && <InfoRow label="Group #" value={detail.lead_context.group_id} />}
                        {detail.lead_context.primary_subscriber && <InfoRow label="Subscriber" value={detail.lead_context.primary_subscriber} />}
                        {detail.lead_context.subscriber_dob && <InfoRow label="Subscriber DOB" value={detail.lead_context.subscriber_dob} />}
                        {detail.lead_context.subscriber_employer && <InfoRow label="Employer" value={detail.lead_context.subscriber_employer} />}
                      </>
                    )}

                    {/* Secondary Insurance */}
                    {detail.lead_context.sec_insurance_provider && (
                      <>
                        <div className="pt-2 pb-1 px-2"><p className="text-[10px] font-semibold text-(--accent-2) uppercase tracking-wider">Secondary Insurance</p></div>
                        <InfoRow label="Payer" value={detail.lead_context.sec_insurance_provider} />
                        {detail.lead_context.sec_member_id && <InfoRow label="Member ID" value={detail.lead_context.sec_member_id} />}
                        {detail.lead_context.sec_group_number && <InfoRow label="Group #" value={detail.lead_context.sec_group_number} />}
                      </>
                    )}
                  </div>
                </CollapsibleSection>
              )}

              {/* ── Section 1b: VOB Source Documents (auto-saved on parse) ── */}
              {/* Every PDF the biller uploads + parses is persisted to S3 + */}
              {/* CRMLeadFile so admins can re-pull the original document */}
              {/* weeks later (payer disputes, audit reviews, etc.). */}
              <CollapsibleSection title="VOB Source Documents" icon={<FileText className="w-4 h-4" />} accentColor="blue" defaultOpen>
                <VOBFilesList leadId={detail.lead_id} vobId={detail.id} refreshKey={filesRefreshKey} />
              </CollapsibleSection>

              {/* ── Section 1c: Policy & Coverage Details (auto-filled from PDF) ─ */}
              {/* Renders inside CollapsibleSection so the chrome matches the */}
              {/* surrounding sections. hasPolicyData() short-circuits the */}
              {/* whole section for legacy rows so the drawer doesn't grow an */}
              {/* empty "PDF data" stub when none has been parsed yet. */}
              {hasPolicyData(detail) && (
                <CollapsibleSection title="Policy & Coverage Details" icon={<FileText className="w-4 h-4" />} accentColor="teal" defaultOpen>
                  <PolicyDetailsBlocks detail={detail} />
                </CollapsibleSection>
              )}

              {/* ── Section 1d: Additional VOB Fields (editable, migration 195) ─ */}
              {/* Promoted to inline-editable columns so billers can correct a */}
              {/* miss-parse without re-uploading. Grouped to mirror the source */}
              {/* PDF's section structure (Subscriber → Pharmacy → Flags → ...). */}
              <CollapsibleSection title="Additional VOB Fields" icon={<FileText className="w-4 h-4" />} accentColor="cyan" defaultOpen={false}>
                <div className="space-y-3">
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Subscriber Details</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="SSN (masked)" value={detail.subscriber_ssn} onSave={v => saveField('subscriber_ssn', v)} disabled={isFinalized} />
                      <InlineField label="Relationship" value={detail.subscriber_relationship} onSave={v => saveField('subscriber_relationship', v)} disabled={isFinalized} />
                      <InlineField label="Address" value={detail.subscriber_address} type="textarea" onSave={v => saveField('subscriber_address', v)} disabled={isFinalized} />
                    </div>
                  </div>
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Pharmacy</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="Pharmacy Vendor" value={detail.pharmacy_vendor} onSave={v => saveField('pharmacy_vendor', v)} disabled={isFinalized} />
                      <InlineField label="Pharmacy Phone" value={detail.pharmacy_vendor_phone} onSave={v => saveField('pharmacy_vendor_phone', v)} disabled={isFinalized} />
                    </div>
                  </div>
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Plan Flags</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="VOB Complete" value={detail.vob_complete} onSave={v => saveField('vob_complete', v)} disabled={isFinalized} />
                      <InlineField label="AOB / PTP" value={detail.aob_ptp} onSave={v => saveField('aob_ptp', v)} disabled={isFinalized} />
                      <InlineField label="Primary Policy" value={detail.is_primary_policy} onSave={v => saveField('is_primary_policy', v)} disabled={isFinalized} />
                      <InlineField label="COBRA" value={detail.cobra} onSave={v => saveField('cobra', v)} disabled={isFinalized} />
                      <InlineField label="Through Employer" value={detail.plan_through_employer} onSave={v => saveField('plan_through_employer', v)} disabled={isFinalized} />
                      <InlineField label="Month-to-Month" value={detail.month_to_month_plan} onSave={v => saveField('month_to_month_plan', v)} disabled={isFinalized} />
                      <InlineField label="ACA Plan" value={detail.aca_plan} onSave={v => saveField('aca_plan', v)} disabled={isFinalized} />
                      <InlineField label="Ded → OOP" value={detail.ded_applies_to_oop} onSave={v => saveField('ded_applies_to_oop', v)} disabled={isFinalized} />
                      <InlineField label="Coins → OOP" value={detail.coins_apply_to_oop} onSave={v => saveField('coins_apply_to_oop', v)} disabled={isFinalized} />
                      <InlineField label="UA Covered" value={detail.ua_covered} onSave={v => saveField('ua_covered', v)} disabled={isFinalized} />
                      <InlineField label="Freestanding OK" value={detail.freestanding_facility_covered} onSave={v => saveField('freestanding_facility_covered', v)} disabled={isFinalized} />
                    </div>
                  </div>
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Plan Attributes</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="Plan Year Type" value={detail.plan_year_calendar_year} onSave={v => saveField('plan_year_calendar_year', v)} disabled={isFinalized} />
                      <InlineField label="Ind/Family" value={detail.individual_family_plan} onSave={v => saveField('individual_family_plan', v)} disabled={isFinalized} />
                      <InlineField label="Last COB Date" value={detail.date_of_last_cob} onSave={v => saveField('date_of_last_cob', v)} disabled={isFinalized} />
                    </div>
                  </div>
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Cost-Share Rules</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="OON Fee Schedule" value={detail.oon_fee_schedule} onSave={v => saveField('oon_fee_schedule', v)} disabled={isFinalized} />
                      <InlineField label="Preexisting Excl." value={detail.preexisting_exclusions} type="textarea" onSave={v => saveField('preexisting_exclusions', v)} disabled={isFinalized} />
                      <InlineField label="3rd-Party Pricing" value={detail.third_party_pricing} onSave={v => saveField('third_party_pricing', v)} disabled={isFinalized} />
                    </div>
                  </div>
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Drug Screen / UA</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="Dollar Limits" value={detail.dollar_limits} onSave={v => saveField('dollar_limits', v)} disabled={isFinalized} />
                      <InlineField label="UA Restrictions" value={detail.ua_limits_restrictions} type="textarea" onSave={v => saveField('ua_limits_restrictions', v)} disabled={isFinalized} />
                      <InlineField label="Code 80305" value={detail.ua_code_80305} onSave={v => saveField('ua_code_80305', v)} disabled={isFinalized} />
                    </div>
                  </div>
                  <div>
                    <h4 className="mb-1 text-[10px] uppercase tracking-wider text-(--ink-mute)">Other</h4>
                    <div className="divide-y divide-(--hairline-2)/20">
                      <InlineField label="State Restrictions" value={detail.state_restrictions} type="textarea" onSave={v => saveField('state_restrictions', v)} disabled={isFinalized} />
                    </div>
                  </div>
                </div>
              </CollapsibleSection>

              {/* ── Section 2: Biller Review (editable) ────────── */}
              <CollapsibleSection title="Biller Review" icon={<FileText className="w-4 h-4" />} accentColor="cyan" defaultOpen>
                <div className="divide-y divide-(--hairline-2)/20">
                  <InlineField label="Deductible" value={detail.deductible} type="currency" onSave={v => saveField('deductible', v)} disabled={isFinalized} />
                  <InlineField label="Deductible Met" value={detail.deductible_met} type="currency" onSave={v => saveField('deductible_met', v)} disabled={isFinalized} />
                  <InlineField label="OOP Max" value={detail.out_of_pocket_max} type="currency" onSave={v => saveField('out_of_pocket_max', v)} disabled={isFinalized} />
                  <InlineField label="OOP Met" value={detail.oop_met} type="currency" onSave={v => saveField('oop_met', v)} disabled={isFinalized} />
                  <InlineField label="Coinsurance %" value={detail.coinsurance_percent} type="number" onSave={v => saveField('coinsurance_percent', v)} disabled={isFinalized} />
                  <InlineField label="Copay" value={detail.copay} type="currency" onSave={v => saveField('copay', v)} disabled={isFinalized} />
                  <InlineField label="Min Amount Needed" value={detail.minimum_amount_needed} type="currency" onSave={v => saveField('minimum_amount_needed', v)} disabled={isFinalized} />
                  <InlineField label="Plan Type" value={detail.plan_type} onSave={v => saveField('plan_type', v)} disabled={isFinalized} />
                  <InlineField label="Facility" value={detail.facility_name} onSave={v => saveField('facility_name', v)} disabled={isFinalized} />
                  <InlineField label="Program" value={detail.program} onSave={v => saveField('program', v)} disabled={isFinalized} />
                  <InlineField label="Priority" value={detail.file_priority} onSave={v => saveField('file_priority', v)} disabled={isFinalized} />
                </div>
              </CollapsibleSection>

              {/* ── Section 3: Notes ───────────────────────────── */}
              <CollapsibleSection title="Notes" icon={<FileText className="w-4 h-4" />} accentColor="purple" defaultOpen={!!detail.notes}>
                <InlineField label="Notes" value={detail.notes} type="textarea" onSave={v => saveField('notes', v)} disabled={isFinalized} />
                {detail.approval_notes && (
                  <div className="mt-2 px-2">
                    <p className="text-[10px] text-(--ok) font-semibold uppercase">Approval Notes</p>
                    <p className="text-xs text-(--ink-soft) mt-1">{detail.approval_notes}</p>
                  </div>
                )}
                {detail.denial_reason && (
                  <div className="mt-2 px-2">
                    <p className="text-[10px] text-(--crit) font-semibold uppercase">Denial Reason</p>
                    <p className="text-xs text-(--ink-soft) mt-1">{detail.denial_reason}</p>
                  </div>
                )}
              </CollapsibleSection>

              {/* ── Section 4: Documents ───────────────────────── */}
              <CollapsibleSection title="Documents" icon={<FileText className="w-4 h-4" />} accentColor="blue" defaultOpen={files.length > 0}>
                <div className="space-y-2">
                  {files.map((f: any) => (
                    <div key={f.id} className="flex items-center justify-between py-1.5 px-2 bg-(--surface-2) rounded-lg border border-(--hairline-2)/30">
                      <div className="flex items-center gap-2 min-w-0">
                        <FileText className="w-3.5 h-3.5 text-(--ink-mute) shrink-0" />
                        <span className="text-xs text-(--ink) truncate">{f.file_name || f.filename || 'File'}</span>
                      </div>
                      {!isFinalized && (
                        <button onClick={() => handleFileDelete(f.id)} className="p-1 hover:bg-(--crit-soft) rounded text-(--ink-mute) hover:text-(--crit) transition-colors shrink-0">
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                  {!isFinalized && (
                    <div className="flex items-center gap-3">
                      <div>
                        <input ref={fileInputRef} type="file" className="hidden" onChange={handleFileUpload} />
                        <button
                          onClick={() => fileInputRef.current?.click()}
                          disabled={uploading}
                          className="flex items-center gap-2 text-xs text-(--accent) hover:text-(--accent)/80 py-1.5 px-2 transition-colors"
                        >
                          {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
                          {uploading ? 'Uploading...' : 'Upload Document'}
                        </button>
                      </div>
                      <div>
                        <input ref={parseFileInputRef} type="file" accept=".pdf" className="hidden" onChange={handleParsePdf} />
                        <button
                          onClick={() => parseFileInputRef.current?.click()}
                          disabled={parsing}
                          className="flex items-center gap-2 text-xs text-violet-400 hover:text-violet-300 py-1.5 px-2 transition-colors"
                        >
                          {parsing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ScanSearch className="w-3.5 h-3.5" />}
                          {parsing ? 'Parsing...' : 'Parse VOB PDF'}
                        </button>
                      </div>
                    </div>
                  )}
                  {files.length === 0 && isFinalized && (
                    <p className="text-xs text-(--ink-mute) py-2">No documents attached.</p>
                  )}
                </div>
              </CollapsibleSection>

              {/* ── Parse Review Panel ────────────────────────── */}
              {showParseReview && parsedResult && (
                <ParsedFieldsReviewPanel
                  result={parsedResult}
                  applying={applyingParsed}
                  onApply={handleApplyParsed}
                  onDiscard={() => { setShowParseReview(false); setParsedResult(null) }}
                />
              )}

              {/* ── Finalized info ─────────────────────────────── */}
              {(detail.status === 'approved' || detail.status === 'approved_with_funds') && detail.approved_at && (
                <div className="rounded-xl p-3 bg-(--ok-soft) border border-(--ok-line) text-xs text-(--ok)">
                  <CheckCircle2 className="w-4 h-4 inline mr-1.5" />
                  {detail.status === 'approved_with_funds' ? 'Approved with Funds' : 'Approved'} {new Date(detail.approved_at).toLocaleDateString()}
                </div>
              )}
              {detail.status === 'denied' && detail.denial_reason && (
                <div className="rounded-xl p-3 bg-(--crit-soft) border border-(--crit-line) text-xs text-(--crit)">
                  <XCircle className="w-4 h-4 inline mr-1.5" />
                  Denied: {detail.denial_reason}
                </div>
              )}
            </>
          )}
        </div>

        {/* ── Footer: Status Actions ──────────────────────────────── */}
        {/* Billers only have actions on sent/in_progress — hide footer otherwise */}
        {detail && !loading && !isFinalized && !(isBiller && detail.status === 'pending_approval') && (
          <div className="shrink-0 border-t border-(--hairline) bg-(--surface)/90 px-5 py-3">
            {/* Deny modal inline */}
            {showDenyModal && (
              <div className="mb-3 p-3 bg-(--surface-2) rounded-xl border border-(--hairline-2)/30 space-y-2">
                <p className="text-xs font-semibold text-(--crit)">Denial Reason *</p>
                <textarea
                  value={denyReason}
                  onChange={e => setDenyReason(e.target.value)}
                  rows={2}
                  placeholder="Why was this VOB denied?"
                  className="w-full px-3 py-2 text-sm bg-(--canvas) border border-(--hairline-2)/50 rounded-lg text-(--ink) focus:outline-none focus:border-(--crit)/50"
                  autoFocus
                />
                <div className="flex gap-2 justify-end">
                  <button onClick={() => setShowDenyModal(false)} className="text-xs text-(--ink-soft) px-3 py-1.5">Cancel</button>
                  <button
                    onClick={() => denyReason.trim() && changeStatus('denied', { denial_reason: denyReason.trim() })}
                    disabled={!denyReason.trim() || saving}
                    className="text-xs font-medium px-3 py-1.5 bg-(--crit) text-white rounded-lg disabled:opacity-50"
                  >
                    Confirm Deny
                  </button>
                </div>
              </div>
            )}

            {/* Approve notes inline — intent set by which footer button opened it */}
            {showApproveNotes && (
              <div className="mb-3 p-3 bg-(--surface-2) rounded-xl border border-(--hairline-2)/30 space-y-2">
                <p className="text-xs font-semibold text-(--ok)">
                  {approveIntent === 'approved_with_funds' ? 'Approve with Funds — notes (optional)' : 'Approval Notes (optional)'}
                </p>
                <textarea
                  value={approveNotes}
                  onChange={e => setApproveNotes(e.target.value)}
                  rows={2}
                  placeholder="Optional notes..."
                  className="w-full px-3 py-2 text-sm bg-(--canvas) border border-(--hairline-2)/50 rounded-lg text-(--ink) focus:outline-none focus:border-(--ok)/50"
                  autoFocus
                />
                <div className="flex gap-2 justify-end">
                  <button onClick={() => setShowApproveNotes(false)} className="text-xs text-(--ink-soft) px-3 py-1.5">Cancel</button>
                  <button
                    onClick={() => changeStatus(approveIntent, { approved: true, approval_notes: approveNotes.trim() || undefined })}
                    disabled={saving}
                    className={`text-xs font-medium px-3 py-1.5 text-white rounded-lg disabled:opacity-50 ${
                      approveIntent === 'approved_with_funds' ? 'bg-emerald-500' : 'bg-(--ok)'
                    }`}
                  >
                    {approveIntent === 'approved_with_funds' ? 'Confirm Approve w/ Funds' : 'Confirm Approve'}
                  </button>
                </div>
              </div>
            )}

            {/* Action buttons — per-stage */}
            {!showDenyModal && !showApproveNotes && (
              <div className="flex items-center gap-2">
                {/* SENT → Mark In Progress */}
                {detail.status === 'sent' && (
                  <button
                    onClick={() => changeStatus('in_progress')}
                    disabled={saving}
                    className="flex-1 py-2 text-sm font-medium rounded-xl bg-(--warn) text-white hover:opacity-90 transition-opacity disabled:opacity-50"
                  >
                    Mark In Progress
                  </button>
                )}

                {/* IN PROGRESS → Submit for Approval, Deny (deny hidden for billers) */}
                {detail.status === 'in_progress' && (
                  <>
                    <button
                      onClick={() => changeStatus('pending_approval')}
                      disabled={saving}
                      className="flex-1 py-2 text-sm font-medium rounded-xl bg-orange-500 text-white hover:opacity-90 transition-opacity disabled:opacity-50"
                    >
                      Submit for Approval
                    </button>
                    {!isBiller && (
                      <button
                        onClick={() => setShowDenyModal(true)}
                        disabled={saving}
                        className="flex-1 py-2 text-sm font-medium rounded-xl bg-(--crit) text-white hover:opacity-90 transition-opacity disabled:opacity-50"
                      >
                        Deny
                      </button>
                    )}
                  </>
                )}

                {/* PENDING APPROVAL → Approve / Approve w/ Funds / Deny (manager only) */}
                {detail.status === 'pending_approval' && !isBiller && (
                  <>
                    <button
                      onClick={() => { setApproveIntent('approved'); setShowApproveNotes(true) }}
                      disabled={saving}
                      className="flex-1 py-2 text-sm font-medium rounded-xl bg-(--ok) text-white hover:opacity-90 transition-opacity disabled:opacity-50"
                    >
                      Approve
                    </button>
                    <button
                      onClick={() => { setApproveIntent('approved_with_funds'); setShowApproveNotes(true) }}
                      disabled={saving}
                      className="flex-1 py-2 text-sm font-medium rounded-xl bg-emerald-500 text-white hover:opacity-90 transition-opacity disabled:opacity-50"
                    >
                      Approve w/ Funds
                    </button>
                    <button
                      onClick={() => setShowDenyModal(true)}
                      disabled={saving}
                      className="flex-1 py-2 text-sm font-medium rounded-xl bg-(--crit) text-white hover:opacity-90 transition-opacity disabled:opacity-50"
                    >
                      Deny
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        )}

        {/* Reopen button for finalized (manager only — billers cannot reopen) */}
        {detail && isFinalized && !isBiller && (
          <div className="shrink-0 border-t border-(--hairline) bg-(--surface)/90 px-5 py-3">
            <button
              onClick={() => changeStatus('sent')}
              disabled={saving}
              className="w-full py-2 text-sm font-medium rounded-xl border border-(--hairline-2) text-(--ink-soft) hover:bg-(--surface-3)/30 transition-colors disabled:opacity-50"
            >
              Reopen VOB
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

export default VOBDetailDrawer
