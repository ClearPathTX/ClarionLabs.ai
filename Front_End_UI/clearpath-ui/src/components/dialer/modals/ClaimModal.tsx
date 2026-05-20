import {
  PhoneIncoming,
  PhoneOff,
  PhoneForwarded,
  Mic,
  MicOff,
  MapPin,
  Clock,
  FileText,
  Building2,
  TrendingUp,
  Zap,
  Pause,
  AlertCircle,
  CheckCircle,
  RefreshCw,
  UserCheck,
  Check,
  X,
  Minimize2,
  Users,
} from 'lucide-react'

/* ----------------------------------------------------------------
 * Local helpers — duplicated from AutoDialer.tsx so the modal can
 * stay dumb / self-contained. CallTimer + CopyablePhone are tiny
 * presentational components; once Agent A or another agent extracts
 * them to src/components/dialer/atoms/, this file should switch to
 * the shared version.
 * ---------------------------------------------------------------- */
import { useState, useEffect } from 'react'
import { Copy } from 'lucide-react'

const CallTimer = ({ startTime }: { startTime: string }) => {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    if (!startTime) return
    const start = new Date(startTime).getTime()
    if (isNaN(start)) return
    const tick = () => setElapsed(Math.max(0, Math.floor((Date.now() - start) / 1000)))
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [startTime])
  const m = Math.floor(elapsed / 60)
  const s = elapsed % 60
  return (
    <span className="font-mono">
      {m}:{s.toString().padStart(2, '0')}
    </span>
  )
}

const CopyablePhone = ({
  phone,
  className = '',
  showIcon = true,
}: {
  phone: string
  className?: string
  showIcon?: boolean
}) => {
  const [copied, setCopied] = useState(false)
  const formatPhoneDisplay = (p: string) => {
    const digits = p.replace(/\D/g, '')
    if (digits.length === 11 && digits.startsWith('1'))
      return `(${digits.slice(1, 4)}) ${digits.slice(4, 7)}-${digits.slice(7)}`
    if (digits.length === 10)
      return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
    return p
  }
  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await navigator.clipboard.writeText(phone.replace(/\D/g, ''))
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {}
  }
  return (
    <span className="inline-flex items-center gap-1.5 group">
      <span className={className}>{formatPhoneDisplay(phone)}</span>
      {showIcon && (
        <button
          type="button"
          onClick={handleCopy}
          className="dialer-btn dialer-btn-sm dialer-btn-ghost"
          style={{ padding: '2px 6px' }}
          title={copied ? 'Copied!' : 'Copy phone number'}
        >
          {copied ? <Check size={12} /> : <Copy size={12} />}
        </button>
      )}
    </span>
  )
}

const SalesforceIcon = ({ size = 14 }: { size?: number }) => (
  <svg viewBox="0 0 24 24" fill="currentColor" width={size} height={size}>
    <path d="M10.05 3.75c1.07 0 2.07.36 2.88.97A5.08 5.08 0 0 1 16.87 3c2.68 0 4.88 2.07 5.1 4.7a3.75 3.75 0 0 1-.72 7.43h-.37a4.13 4.13 0 0 1-3.63 2.12 4.07 4.07 0 0 1-1.87-.45A4.5 4.5 0 0 1 11.25 19a4.5 4.5 0 0 1-3.38-1.52 4.88 4.88 0 0 1-1.62.27A4.88 4.88 0 0 1 1.5 12.5a4.88 4.88 0 0 1 3.18-4.57A5.25 5.25 0 0 1 10.05 3.75Z" />
  </svg>
)

/* ----------------------------------------------------------------
 * Public types
 * ---------------------------------------------------------------- */

export interface ClaimModalData {
  lead_id: string
  call_sid: string
  lead_name: string | null
  lead_phone: string
  lead_state: string | null
  facility_name: string | null
  campaign_name: string | null
  ad_name: string | null
  form_name: string | null
  form_responses: Record<string, any> | null
  attempts: number
  last_outcome: string | null
  agent_id: number | null
  agent_name: string | null
  transfer_to_number: string | null
  timestamp: string
  salesforce_lead_id: string | null
  salesforce_instance_url: string | null
  from_number?: string | null
}

export interface SubmissionResult {
  decision: 'claim' | 'keep_in_dialer'
  sync_results: {
    keep_in_dialer: 'ok' | 'failed' | 'skipped'
    status: 'ok' | 'failed' | 'skipped'
    disposition: 'ok' | 'failed' | 'skipped'
    task: 'ok' | 'failed' | 'skipped'
    owner: 'ok' | 'failed' | 'skipped'
  }
  notes_detail: Record<string, unknown>
}

export interface WarmTransferInfo {
  call_sid: string
  transfer_to: string
  facility_name?: string
}

export interface FacilityForTransfer {
  id: string
  name: string
  external_transfer_number: string | null
}

export interface TwilioDeviceLite {
  activeCall: unknown
  isMuted: boolean
  toggleMute: () => void
  disconnectCall: () => void
}

export interface ClaimModalProps {
  data: ClaimModalData
  isCallActive: boolean
  disconnectReason: string | null
  isStandaloneMode: boolean
  twilioDevice: TwilioDeviceLite | null
  isPaused: boolean

  decisionSubmitted: boolean
  isSubmittingDecision: boolean
  lastDecisionType: 'claim' | 'keep_in_dialer' | null

  // Salesforce
  salesforceConnected: boolean
  salesforceStatuses: Array<{ value: string; label: string }>
  salesforceDispositions: Array<{ value: string; label: string }>
  selectedSalesforceStatus: string
  selectedSalesforceDisposition: string
  callLogNotes: string
  assignOwner: boolean
  onSalesforceStatusChange: (val: string) => void
  onSalesforceDispositionChange: (val: string) => void
  onCallLogNotesChange: (val: string) => void
  onAssignOwnerChange: (val: boolean) => void

  // Submission flow
  submissionResult: SubmissionResult | null
  onSubmitDecision: (decision: 'claim' | 'keep_in_dialer') => void | Promise<void>
  onCloseAfterPartialFailure: () => void
  onEditNotesAndRetry: () => void

  // Hangup (standalone)
  onHangup: () => void | Promise<void>

  // Transfer flow
  transferPanelOpen: boolean
  onTransferPanelToggle: (open: boolean) => void
  transferNumber: string
  onTransferNumberChange: (val: string) => void
  transferring: boolean
  warmTransferActive: boolean
  warmTransferInfo: WarmTransferInfo | null
  warmTransferDestStatus: string
  facilitiesForTransfer: FacilityForTransfer[]
  onWarmTransferToNumber: () => void | Promise<void>
  onBlindTransferToNumber: () => void | Promise<void>
  onWarmTransferToFacility: (facility: FacilityForTransfer) => void | Promise<void>
  onCompleteWarmTransfer: () => void | Promise<void>
  onCancelWarmTransfer: () => void | Promise<void>

  // 3-way conference flow (Feature 2). Same Twilio Conference primitive as warm
  // transfer, but the rep stays on after the third party joins.
  conferenceActive: boolean
  conferenceInfo: WarmTransferInfo | null
  conferenceDestStatus: string
  onConferenceInToNumber: () => void | Promise<void>
  onConferenceInToFacility: (facility: FacilityForTransfer) => void | Promise<void>
  onHangupThirdParty: () => void | Promise<void>
  onEndConference: () => void | Promise<void>

  // Coaches currently listening in via whisper coaching (Feature 1).
  activeCoaches: Array<{ coach_id: string; coach_name: string | null }>

  // Close (used for the "Close" button after a successful claim)
  onClose: () => void

  /** Optional: collapse the modal into the floating MiniCallBar without
   *  ending the call or dispositioning the lead. The rep can re-expand
   *  from MiniCallBar's expand button. If absent, the minimize affordance
   *  is hidden. */
  onMinimize?: () => void
}

/* ----------------------------------------------------------------
 * Component
 * ---------------------------------------------------------------- */

export const ClaimModal = ({
  data,
  isCallActive,
  disconnectReason,
  isStandaloneMode,
  twilioDevice,
  isPaused,

  decisionSubmitted,
  isSubmittingDecision,
  lastDecisionType,

  salesforceConnected,
  salesforceStatuses,
  salesforceDispositions,
  selectedSalesforceStatus,
  selectedSalesforceDisposition,
  callLogNotes,
  assignOwner,
  onSalesforceStatusChange,
  onSalesforceDispositionChange,
  onCallLogNotesChange,
  onAssignOwnerChange,

  submissionResult,
  onSubmitDecision,
  onCloseAfterPartialFailure,
  onEditNotesAndRetry,

  onHangup,

  transferPanelOpen,
  onTransferPanelToggle,
  transferNumber,
  onTransferNumberChange,
  transferring,
  warmTransferActive,
  warmTransferInfo,
  warmTransferDestStatus,
  facilitiesForTransfer,
  onWarmTransferToNumber,
  onBlindTransferToNumber,
  onWarmTransferToFacility,
  onCompleteWarmTransfer,
  onCancelWarmTransfer,

  conferenceActive,
  conferenceInfo,
  conferenceDestStatus,
  onConferenceInToNumber,
  onConferenceInToFacility,
  onHangupThirdParty,
  onEndConference,

  activeCoaches,

  onClose,
  onMinimize,
}: ClaimModalProps) => {
  // Facility list in the transfer panel can either warm-transfer or conference-in.
  // This local toggle picks which handler the facility buttons (and the
  // primary action button next to "Blind Transfer") invoke.
  const [facilityTransferMode, setFacilityTransferMode] = useState<'warm' | 'conference'>('warm')
  const sr = submissionResult?.sync_results
  const anyFailed =
    !!sr &&
    (sr.status === 'failed' ||
      sr.disposition === 'failed' ||
      sr.task === 'failed' ||
      sr.owner === 'failed')

  return (
    <div
      className="dialer-modal-overlay"
      style={{ zIndex: 70 }}
    >
      <div
        className="dialer-modal lg"
        style={{ maxWidth: 720 }}
      >
        {/* Header — accent strip, status-colored */}
        <div
          className="dialer-modal-head"
          style={{
            background: isCallActive
              ? 'linear-gradient(180deg, var(--ok-soft) 0%, transparent 100%)'
              : 'linear-gradient(180deg, var(--crit-soft) 0%, transparent 100%)',
            borderBottomColor: isCallActive ? 'var(--ok-line)' : 'var(--crit-line)',
          }}
        >
          <div className="flex items-center gap-4 min-w-0 flex-1">
            <div
              className="flex items-center justify-center rounded-full"
              style={{
                width: 48,
                height: 48,
                background: isCallActive ? 'var(--ok-soft)' : 'var(--crit-soft)',
                color: isCallActive ? 'var(--ok)' : 'var(--crit)',
                border: `1px solid ${isCallActive ? 'var(--ok-line)' : 'var(--crit-line)'}`,
                flexShrink: 0,
              }}
            >
              {isCallActive ? <PhoneIncoming size={22} /> : <PhoneOff size={22} />}
            </div>
            <div className="min-w-0 flex-1">
              <div
                className="inline-flex items-center gap-2 text-xs uppercase font-bold"
                style={{
                  color: isCallActive ? 'var(--ok)' : 'var(--crit)',
                  letterSpacing: '0.14em',
                }}
              >
                {isCallActive && (
                  <span className="dialer-dot dialer-dot-ok dialer-dot-pulse" />
                )}
                {isCallActive ? 'Call in progress' : disconnectReason || 'Call ended'}
              </div>
              <div className="dialer-modal-title" style={{ marginTop: 2 }}>
                {data.lead_name || 'Unknown Caller'}
              </div>
              <div className="flex items-center gap-3 mt-1">
                <CopyablePhone
                  phone={data.lead_phone}
                  className="text-base"
                />
                {data.lead_state && (
                  <span className="dialer-pill dialer-pill-mute">
                    <MapPin size={12} />
                    {data.lead_state}
                  </span>
                )}
              </div>
            </div>
          </div>
          <div className="flex items-start gap-3">
            <div className="text-right">
              <div className="text-xs uppercase" style={{ color: 'var(--ink-mute)' }}>
                Duration
              </div>
              <div
                className="text-2xl font-bold font-mono"
                style={{ color: 'var(--ink)' }}
              >
                <CallTimer startTime={data.timestamp} />
              </div>
            </div>
            {/* Minimize is the ONLY header action while a call is in
             *  progress. There's deliberately no X close — the rep can
             *  only exit the modal by dispositioning (Claim Lead /
             *  Keep in Dialer) or hanging up. The post-submit success
             *  state still has its own "Close" button (line ~1020) for
             *  legitimate dismissal once the call is fully resolved. */}
            {onMinimize && (
              <button
                type="button"
                onClick={onMinimize}
                className="dialer-modal-close"
                aria-label="Minimize claim modal"
                title="Minimize — keep the call live, collapse to the floating bar"
              >
                <Minimize2 size={16} />
              </button>
            )}
          </div>
        </div>

        {/* Audio/control strip — standalone mode only */}
        {isStandaloneMode && isCallActive && (
          <div
            style={{
              padding: '10px 24px',
              borderBottom: '1px solid var(--hairline)',
              background: 'var(--accent-soft)',
            }}
          >
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2">
                {twilioDevice?.activeCall ? (
                  <>
                    <span className="dialer-dot dialer-dot-ok dialer-dot-pulse" />
                    <Mic size={14} style={{ color: 'var(--accent)' }} />
                    <span style={{ color: 'var(--accent)', fontSize: 12, fontWeight: 500 }}>
                      Audio connected — speaking through browser
                    </span>
                  </>
                ) : (
                  <>
                    <span className="dialer-dot dialer-dot-warn dialer-dot-pulse" />
                    <span style={{ color: 'var(--warn)', fontSize: 12, fontWeight: 500 }}>
                      Connecting audio...
                    </span>
                  </>
                )}
              </div>
              {!!twilioDevice?.activeCall && (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={twilioDevice.toggleMute}
                    className={`dialer-btn dialer-btn-sm ${
                      twilioDevice.isMuted ? 'dialer-btn-secondary' : 'dialer-btn-ghost'
                    }`}
                  >
                    {twilioDevice.isMuted ? <MicOff size={12} /> : <Mic size={12} />}
                    {twilioDevice.isMuted ? 'Unmute' : 'Mute'}
                  </button>
                  {!decisionSubmitted && !warmTransferActive && !conferenceActive && (
                    <button
                      type="button"
                      onClick={() => {
                        onTransferPanelToggle(true)
                        setTimeout(() => {
                          document
                            .getElementById('transfer-panel-anchor')
                            ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
                        }, 50)
                      }}
                      className="dialer-btn dialer-btn-sm dialer-btn-secondary"
                      title="Warm or blind transfer to facility / number"
                    >
                      <PhoneForwarded size={12} />
                      Transfer
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={twilioDevice.disconnectCall}
                    className="dialer-btn dialer-btn-sm dialer-btn-danger"
                  >
                    <PhoneOff size={12} />
                    Hang Up
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Disconnect Reason banner */}
        {disconnectReason && (
          <div
            style={{
              padding: '10px 24px',
              borderBottom: '1px solid var(--crit-line)',
              background: 'var(--crit-soft)',
              color: 'var(--crit)',
            }}
          >
            <div className="inline-flex items-center gap-2">
              <PhoneOff size={16} />
              <span className="text-sm font-semibold">{disconnectReason}</span>
            </div>
          </div>
        )}

        {/* Paused indicator */}
        {isPaused && (
          <div
            style={{
              padding: '10px 24px',
              borderBottom: '1px solid var(--warn-line)',
              background: 'var(--warn-soft)',
              color: 'var(--warn)',
            }}
          >
            <div className="inline-flex items-center gap-2">
              <Pause size={16} />
              <span className="text-sm font-medium">
                Dialer is paused — click Resume when ready for next call
              </span>
            </div>
          </div>
        )}

        {/* Body */}
        <div className="dialer-modal-body">
          {/* Facility / Campaign */}
          <div className="dialer-kv-grid">
            <div className="dialer-kv">
              <div className="dialer-kv-label">
                <Building2 size={12} />
                Facility
              </div>
              <div className="dialer-kv-value-strong dialer-kv-value">
                {data.facility_name || 'Unknown'}
              </div>
            </div>
            <div className="dialer-kv">
              <div className="dialer-kv-label">
                <TrendingUp size={12} />
                Campaign
              </div>
              <div className="dialer-kv-value-strong dialer-kv-value">
                {data.campaign_name || 'Unknown'}
              </div>
            </div>
          </div>

          {/* Ad / Form names */}
          {(data.ad_name || data.form_name) && (
            <div className="dialer-kv-grid">
              {data.ad_name && (
                <div className="dialer-kv">
                  <div className="dialer-kv-label">
                    <Zap size={12} />
                    Ad Name
                  </div>
                  <div className="dialer-kv-value">{data.ad_name}</div>
                </div>
              )}
              {data.form_name && (
                <div className="dialer-kv">
                  <div className="dialer-kv-label">
                    <FileText size={12} />
                    Form Name
                  </div>
                  <div className="dialer-kv-value">{data.form_name}</div>
                </div>
              )}
            </div>
          )}

          {/* Call History */}
          <div className="dialer-kv">
            <div className="dialer-kv-label">
              <Clock size={12} />
              Call History
            </div>
            <div className="dialer-kv-grid-3 mt-2">
              <div>
                <div className="text-xs" style={{ color: 'var(--ink-mute)' }}>Attempts</div>
                <div
                  className="text-xl font-bold"
                  style={{ color: 'var(--accent)' }}
                >
                  {data.attempts}
                </div>
              </div>
              <div>
                <div className="text-xs" style={{ color: 'var(--ink-mute)' }}>Last Outcome</div>
                <div className="font-medium" style={{ color: 'var(--ink)' }}>
                  {data.last_outcome || 'First Call'}
                </div>
              </div>
              <div>
                <div className="text-xs" style={{ color: 'var(--ink-mute)' }}>Agent</div>
                <div className="font-medium" style={{ color: 'var(--ink)' }}>
                  {data.agent_name || 'Unassigned'}
                </div>
              </div>
            </div>
          </div>

          {/* Form responses */}
          {data.form_responses && Object.keys(data.form_responses).length > 0 && (
            <div className="dialer-kv">
              <div className="dialer-kv-label">
                <FileText size={12} />
                Form Responses
              </div>
              <div
                className="flex flex-col gap-2 mt-2 overflow-y-auto"
                style={{ maxHeight: 160 }}
              >
                {Object.entries(data.form_responses).map(([key, value]) => (
                  <div
                    key={key}
                    className="flex justify-between items-start py-2"
                    style={{ borderBottom: '1px solid var(--hairline)' }}
                  >
                    <span
                      className="text-sm capitalize"
                      style={{ color: 'var(--ink-mute)' }}
                    >
                      {key.replace(/_/g, ' ')}
                    </span>
                    <span
                      className="text-sm font-medium text-right"
                      style={{ color: 'var(--ink)', maxWidth: '60%', wordBreak: 'break-word' }}
                    >
                      {String(value) || '-'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Salesforce Update */}
          {salesforceConnected && salesforceStatuses.length > 0 && (
            <div className="dialer-kv">
              <div className="flex items-center justify-between">
                <div className="dialer-kv-label">
                  <FileText size={12} />
                  Salesforce Update (Optional)
                </div>
                {data.salesforce_lead_id && data.salesforce_instance_url && (
                  <a
                    href={`${data.salesforce_instance_url}/lightning/r/Lead/${data.salesforce_lead_id}/view`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="dialer-btn dialer-btn-sm dialer-btn-ghost"
                    style={{ color: '#00A1E0', borderColor: 'rgba(0,161,224,0.4)' }}
                    title="View this lead in Salesforce"
                  >
                    <SalesforceIcon size={14} />
                    View in Salesforce
                  </a>
                )}
              </div>

              <label className="dialer-field mt-3">
                <span className="dialer-field-label">Lead Status</span>
                <select
                  className="dialer-select"
                  value={selectedSalesforceStatus}
                  onChange={(e) => onSalesforceStatusChange(e.target.value)}
                >
                  <option value="">-- No Change --</option>
                  {salesforceStatuses.map((status) => (
                    <option key={status.value} value={status.value}>
                      {status.label}
                    </option>
                  ))}
                </select>
              </label>

              {salesforceDispositions.length > 0 && (
                <label className="dialer-field mt-3">
                  <span className="dialer-field-label">Disposition</span>
                  <select
                    className="dialer-select"
                    value={selectedSalesforceDisposition}
                    onChange={(e) => onSalesforceDispositionChange(e.target.value)}
                  >
                    <option value="">-- No Change --</option>
                    {salesforceDispositions.map((d) => (
                      <option key={d.value} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <label className="dialer-field mt-3">
                <span className="dialer-field-label">
                  Activity Log Notes (saved as Task)
                </span>
                <textarea
                  className="dialer-textarea"
                  rows={3}
                  maxLength={5000}
                  value={callLogNotes}
                  onChange={(e) => onCallLogNotesChange(e.target.value)}
                  placeholder="Follow-up actions, next steps, etc..."
                />
                <span
                  className="text-xs text-right"
                  style={{ color: 'var(--ink-mute)' }}
                >
                  {callLogNotes.length} / 5000 characters
                </span>
              </label>

              <label className="flex items-center gap-2 mt-3 cursor-pointer">
                <input
                  type="checkbox"
                  className="dialer-checkbox"
                  checked={assignOwner}
                  onChange={(e) => onAssignOwnerChange(e.target.checked)}
                />
                <span className="text-sm" style={{ color: 'var(--ink-soft)' }}>
                  Assign me as the owner of this lead in Salesforce
                </span>
              </label>
            </div>
          )}

          {/* Coach Indicator (Feature 1) — visible whenever any coach is on the call,
              regardless of other call states. */}
          {activeCoaches.length > 0 && (
            <div
              className="dialer-modal-banner dialer-modal-banner-info"
              style={{ display: 'flex', alignItems: 'center', gap: 10 }}
            >
              <span className="dialer-dot dialer-dot-info dialer-dot-pulse" />
              <Users size={14} style={{ color: 'var(--accent)' }} />
              <div style={{ flex: 1 }}>
                <div
                  className="text-xs uppercase"
                  style={{ color: 'var(--accent)', letterSpacing: '0.14em' }}
                >
                  Coaching
                </div>
                <div className="text-sm font-medium" style={{ color: 'var(--ink)' }}>
                  {activeCoaches
                    .map((c) => c.coach_name ?? `User ${c.coach_id}`)
                    .join(', ')}
                  {' '}
                  <span style={{ color: 'var(--ink-soft)', fontWeight: 400 }}>
                    — only you can hear them
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Warm Transfer Active */}
          {isStandaloneMode && warmTransferActive && warmTransferInfo && (
            <div
              className="dialer-modal-banner dialer-modal-banner-info"
              style={{ flexDirection: 'column', alignItems: 'stretch' }}
            >
              <div className="flex items-center justify-between">
                <div>
                  <div
                    className="text-xs uppercase"
                    style={{ color: 'var(--accent)', letterSpacing: '0.14em' }}
                  >
                    Warm Transfer In Progress
                  </div>
                  <div className="text-sm font-medium" style={{ color: 'var(--ink)' }}>
                    → {warmTransferInfo.facility_name || warmTransferInfo.transfer_to}
                  </div>
                </div>
                <div className="inline-flex items-center gap-2">
                  <span className="dialer-dot dialer-dot-info dialer-dot-pulse" />
                  <span className="text-xs" style={{ color: 'var(--accent)' }}>
                    {warmTransferDestStatus === 'answered' ||
                    warmTransferDestStatus === 'in-progress'
                      ? 'Connected'
                      : warmTransferDestStatus === 'ringing'
                      ? 'Ringing...'
                      : warmTransferDestStatus === 'no-answer'
                      ? 'No answer'
                      : warmTransferDestStatus === 'busy'
                      ? 'Busy'
                      : warmTransferDestStatus === 'failed'
                      ? 'Failed'
                      : 'Starting...'}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 mt-3 text-xs leading-snug">
                <div
                  style={{
                    padding: 8,
                    borderRadius: 'var(--r-sm)',
                    background: 'var(--ok-soft)',
                    border: '1px solid var(--ok-line)',
                  }}
                >
                  <div className="font-semibold" style={{ color: 'var(--ok)' }}>
                    Complete Transfer
                  </div>
                  <div style={{ color: 'var(--ink-soft)' }}>
                    You drop off. Lead stays connected to facility — successful handoff.
                  </div>
                </div>
                <div
                  style={{
                    padding: 8,
                    borderRadius: 'var(--r-sm)',
                    background: 'var(--crit-soft)',
                    border: '1px solid var(--crit-line)',
                  }}
                >
                  <div className="font-semibold" style={{ color: 'var(--crit)' }}>
                    Cancel Transfer
                  </div>
                  <div style={{ color: 'var(--ink-soft)' }}>
                    Facility drops off. You stay on the call with the lead.
                  </div>
                </div>
              </div>

              <div className="flex gap-2 mt-3">
                <button
                  type="button"
                  onClick={onCompleteWarmTransfer}
                  title="You drop off the call. Lead + facility stay connected — successful handoff."
                  className="dialer-btn dialer-btn-primary flex-1"
                >
                  <CheckCircle size={14} />
                  Complete Transfer
                </button>
                <button
                  type="button"
                  onClick={onCancelWarmTransfer}
                  title="Facility drops off. You stay on the call with the lead — use if the intro didn't work out."
                  className="dialer-btn dialer-btn-danger flex-1"
                >
                  <X size={14} />
                  Cancel Transfer
                </button>
              </div>
            </div>
          )}

          {/* 3-Way Conference Active (Feature 2) */}
          {isStandaloneMode && conferenceActive && conferenceInfo && (
            <div
              className="dialer-modal-banner dialer-modal-banner-info"
              style={{ flexDirection: 'column', alignItems: 'stretch' }}
            >
              <div className="flex items-center justify-between">
                <div>
                  <div
                    className="text-xs uppercase"
                    style={{ color: 'var(--accent)', letterSpacing: '0.14em' }}
                  >
                    Conference Call In Progress
                  </div>
                  <div className="text-sm font-medium" style={{ color: 'var(--ink)' }}>
                    + {conferenceInfo.facility_name || conferenceInfo.transfer_to}
                  </div>
                </div>
                <div className="inline-flex items-center gap-2">
                  <span className="dialer-dot dialer-dot-info dialer-dot-pulse" />
                  <span className="text-xs" style={{ color: 'var(--accent)' }}>
                    {conferenceDestStatus === 'answered' ||
                    conferenceDestStatus === 'in-progress'
                      ? 'Connected'
                      : conferenceDestStatus === 'ringing'
                      ? 'Ringing...'
                      : conferenceDestStatus === 'no-answer'
                      ? 'No answer'
                      : conferenceDestStatus === 'busy'
                      ? 'Busy'
                      : conferenceDestStatus === 'failed'
                      ? 'Failed'
                      : 'Starting...'}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 mt-3 text-xs leading-snug">
                <div
                  style={{
                    padding: 8,
                    borderRadius: 'var(--r-sm)',
                    background: 'var(--crit-soft)',
                    border: '1px solid var(--crit-line)',
                  }}
                >
                  <div className="font-semibold" style={{ color: 'var(--crit)' }}>
                    End Conference
                  </div>
                  <div style={{ color: 'var(--ink-soft)' }}>
                    Hangs up on everyone. Lead, third party, and you all drop off.
                  </div>
                </div>
                <div
                  style={{
                    padding: 8,
                    borderRadius: 'var(--r-sm)',
                    background: 'var(--ok-soft)',
                    border: '1px solid var(--ok-line)',
                  }}
                >
                  <div className="font-semibold" style={{ color: 'var(--ok)' }}>
                    Hang Up Third Party
                  </div>
                  <div style={{ color: 'var(--ink-soft)' }}>
                    Third party drops off. You stay on the call with the lead.
                  </div>
                </div>
              </div>

              <div className="flex gap-2 mt-3">
                <button
                  type="button"
                  onClick={onEndConference}
                  title="Hangs up on everyone — ends the entire call."
                  className="dialer-btn dialer-btn-danger flex-1"
                >
                  <X size={14} />
                  End Conference
                </button>
                <button
                  type="button"
                  onClick={onHangupThirdParty}
                  title="Third party drops off. You stay on the call with the lead."
                  className="dialer-btn dialer-btn-primary flex-1"
                >
                  <CheckCircle size={14} />
                  Hang Up Third Party
                </button>
              </div>
            </div>
          )}

          {/* Transfer call panel */}
          {isStandaloneMode && isCallActive && !decisionSubmitted && !warmTransferActive && !conferenceActive && (
            <div
              id="transfer-panel-anchor"
              className="dialer-modal-secondary-actions"
            >
              <button
                type="button"
                onClick={() => onTransferPanelToggle(!transferPanelOpen)}
                className="dialer-btn dialer-btn-sm dialer-btn-tonal"
                aria-pressed={transferPanelOpen}
              >
                <PhoneForwarded size={14} />
                {transferPanelOpen ? 'Hide Transfer Options' : 'Transfer Call'}
              </button>

              {transferPanelOpen && (
                <div
                  className="mt-3 p-3 flex flex-col gap-3"
                  style={{
                    border: '1px solid var(--accent-line)',
                    borderRadius: 'var(--r-md)',
                    background: 'var(--surface-2)',
                  }}
                >
                  {data.from_number && (
                    <div
                      className="flex items-center gap-2 px-3 py-2 text-xs"
                      style={{
                        background: 'var(--accent-soft)',
                        border: '1px solid var(--accent-line)',
                        borderRadius: 'var(--r-sm)',
                        color: 'var(--ink-soft)',
                      }}
                    >
                      <PhoneIncoming
                        size={14}
                        style={{ color: 'var(--accent)', flexShrink: 0 }}
                      />
                      <span>Destination will see incoming call from</span>
                      <CopyablePhone
                        phone={data.from_number}
                        className="font-mono font-semibold"
                      />
                    </div>
                  )}

                  <input
                    type="tel"
                    placeholder="+1 (555) 123-4567"
                    value={transferNumber}
                    onChange={(e) => onTransferNumberChange(e.target.value)}
                    className="dialer-input"
                  />
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={onWarmTransferToNumber}
                      disabled={transferring || !transferNumber.trim()}
                      className="dialer-btn dialer-btn-primary flex-1"
                      title="Stay on the call, introduce the lead, then drop off"
                    >
                      <PhoneForwarded size={14} />
                      Warm Transfer
                    </button>
                    <button
                      type="button"
                      onClick={onConferenceInToNumber}
                      disabled={transferring || !transferNumber.trim()}
                      className="dialer-btn dialer-btn-primary flex-1"
                      title="Add someone to the call — they join you and the lead, everyone hears each other"
                    >
                      <Users size={14} />
                      Add to Call
                    </button>
                    <button
                      type="button"
                      onClick={onBlindTransferToNumber}
                      disabled={transferring || !transferNumber.trim()}
                      className="dialer-btn dialer-btn-secondary flex-1"
                      title="Blind transfer — rep drops immediately"
                    >
                      Blind Transfer
                    </button>
                  </div>

                  {facilitiesForTransfer.length > 0 && (
                    <>
                      <div className="flex items-center justify-between">
                        <div
                          className="text-xs uppercase"
                          style={{ color: 'var(--ink-mute)', letterSpacing: '0.14em' }}
                        >
                          Facilities ({facilityTransferMode === 'warm' ? 'Warm Transfer' : 'Add to Call'})
                        </div>
                        <div className="inline-flex rounded-md overflow-hidden" style={{ border: '1px solid var(--accent-line)' }}>
                          <button
                            type="button"
                            onClick={() => setFacilityTransferMode('warm')}
                            className={`text-xs px-2 py-1 ${facilityTransferMode === 'warm' ? 'dialer-btn-primary' : 'dialer-btn-ghost'}`}
                            style={{ borderRadius: 0 }}
                            title="Facility row taps will warm-transfer (you drop off after intro)"
                          >
                            Warm
                          </button>
                          <button
                            type="button"
                            onClick={() => setFacilityTransferMode('conference')}
                            className={`text-xs px-2 py-1 ${facilityTransferMode === 'conference' ? 'dialer-btn-primary' : 'dialer-btn-ghost'}`}
                            style={{ borderRadius: 0 }}
                            title="Facility row taps will add the facility to the call (everyone stays on)"
                          >
                            Add
                          </button>
                        </div>
                      </div>
                      <div
                        className="flex flex-col gap-1 overflow-y-auto"
                        style={{ maxHeight: 128 }}
                      >
                        {facilitiesForTransfer.map((f) => (
                          <button
                            key={f.id}
                            type="button"
                            onClick={() => facilityTransferMode === 'warm' ? onWarmTransferToFacility(f) : onConferenceInToFacility(f)}
                            disabled={transferring}
                            className="dialer-row"
                            style={{ cursor: 'pointer' }}
                          >
                            <span className="dialer-row-name">{f.name}</span>
                            <span className="dialer-row-meta font-mono">
                              {f.external_transfer_number}
                            </span>
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer with action buttons */}
        <div
          className="dialer-modal-foot"
          style={{ flexDirection: 'column', alignItems: 'stretch', gap: 12 }}
        >
          {/* Status indicator */}
          <div className="flex items-center justify-center gap-2">
            {isCallActive ? (
              <>
                <span className="dialer-dot dialer-dot-ok dialer-dot-pulse" />
                <span
                  className="text-sm font-medium"
                  style={{ color: 'var(--ok)' }}
                >
                  Call Active
                </span>
              </>
            ) : (
              <>
                <span className="dialer-dot dialer-dot-crit" />
                <span
                  className="text-sm font-semibold"
                  style={{ color: 'var(--crit)' }}
                >
                  {disconnectReason || 'Call Ended'}
                </span>
              </>
            )}
            {decisionSubmitted && (
              <span className="dialer-pill dialer-pill-ok">
                <Check size={12} />
                Decision Submitted
              </span>
            )}
          </div>

          {/* Hangup — always visible in standalone mode. Sized smaller
           *  than the disposition CTAs below: hanging up without
           *  dispositioning is the unhappy path, the rep should be
           *  visually steered toward Claim/Keep instead. The danger
           *  variant is preserved (red) so it remains unmistakable. */}
          {isStandaloneMode && (
            <button
              type="button"
              onClick={onHangup}
              className={`dialer-btn dialer-btn-sm dialer-btn-block ${
                isCallActive ? 'dialer-btn-danger' : 'dialer-btn-secondary'
              }`}
            >
              <PhoneOff size={14} />
              {isCallActive ? 'Hang Up Call' : 'End Call & Disconnect Audio'}
            </button>
          )}

          {/* Salesforce sync banner */}
          {submissionResult && sr && (
            <div className="dialer-modal-banner dialer-modal-banner-crit">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="flex-1 min-w-0">
                <div className="font-semibold mb-1" style={{ color: 'var(--crit)' }}>
                  Some Salesforce updates failed
                </div>
                <ul className="text-sm space-y-0.5 leading-snug">
                  {sr.status === 'ok' && <li>✓ Status updated</li>}
                  {sr.status === 'failed' && <li>✗ Status update failed</li>}
                  {sr.disposition === 'ok' && <li>✓ Disposition updated</li>}
                  {sr.disposition === 'failed' && <li>✗ Disposition update failed</li>}
                  {sr.task === 'ok' && <li>✓ Activity log task created</li>}
                  {sr.task === 'failed' && <li>✗ Activity log task failed</li>}
                  {sr.owner === 'ok' && <li>✓ You're now the Salesforce owner</li>}
                  {sr.owner === 'failed' && <li>✗ Owner reassignment failed</li>}
                </ul>
                <div className="flex gap-2 mt-3">
                  {anyFailed && (
                    <button
                      type="button"
                      onClick={onEditNotesAndRetry}
                      className="dialer-btn dialer-btn-sm dialer-btn-secondary flex-1"
                    >
                      Edit and try again
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={onCloseAfterPartialFailure}
                    className="dialer-btn dialer-btn-sm dialer-btn-ghost flex-1"
                  >
                    Close anyway
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Disposition CTAs — sticky to the bottom of the modal so the
           *  rep can always reach them without scrolling.  Claim Lead and
           *  Keep in Dialer are the two legitimate exits from this modal
           *  (the X has been removed; the only other exit is Minimize in
           *  the header). They are sized larger and visually dominant. */}
          {!decisionSubmitted && !submissionResult ? (
            <div className="dialer-modal-cta-foot">
              <button
                type="button"
                onClick={() => onSubmitDecision('claim')}
                disabled={isSubmittingDecision}
                className="dialer-btn dialer-btn-primary dialer-btn-cta"
              >
                {isSubmittingDecision ? (
                  <>
                    <RefreshCw size={18} className="animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <UserCheck size={18} />
                    Claim Lead
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => onSubmitDecision('keep_in_dialer')}
                disabled={isSubmittingDecision}
                className="dialer-btn dialer-btn-cta dialer-btn-cta-secondary"
              >
                {isSubmittingDecision ? (
                  <>
                    <RefreshCw size={18} className="animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <RefreshCw size={18} />
                    Keep in Dialer
                  </>
                )}
              </button>
            </div>
          ) : lastDecisionType === 'claim' ? (
            <div className="dialer-modal-cta-foot">
              <button
                type="button"
                onClick={onClose}
                className="dialer-btn dialer-btn-ghost dialer-btn-cta dialer-btn-block"
              >
                <X size={16} />
                Close
              </button>
            </div>
          ) : (
            <div
              className="text-center text-sm"
              style={{ color: 'var(--ink-mute)' }}
            >
              {isCallActive ? 'Modal will close when call ends...' : 'Closing...'}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
