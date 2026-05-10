import { X, Settings, Shield } from 'lucide-react'

export interface SettingsForm {
  transfer_message: string
  rep_phone_number: string
  calls_per_minute: number
  use_amd: boolean
  hipaa_compliant_number: string
}

interface SettingsModalProps {
  form: SettingsForm
  onChange: (next: SettingsForm) => void
  onSubmit: () => void | Promise<void>
  onClose: () => void
}

export const SettingsModal = ({ form, onChange, onSubmit, onClose }: SettingsModalProps) => {
  return (
    <div
      className="dialer-modal-overlay"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="dialer-modal md" onClick={(e) => e.stopPropagation()}>
        <div className="dialer-modal-head">
          <div className="dialer-modal-title">
            <span className="inline-flex items-center gap-2">
              <Settings className="w-5 h-5" style={{ color: 'var(--accent)' }} />
              Dialer Settings
            </span>
            <span className="dialer-modal-title-sub">Per-rep call routing &amp; rate limits</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="dialer-modal-close"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <div className="dialer-modal-body">
          {/* HIPAA Compliant Number — required for healthcare */}
          <div
            className="dialer-modal-banner"
            style={{
              background: 'var(--ok-soft)',
              borderColor: 'var(--ok-line)',
              flexDirection: 'column',
              alignItems: 'stretch',
            }}
          >
            <div
              className="inline-flex items-center gap-2 mb-2"
              style={{ color: 'var(--ok)', fontWeight: 600 }}
            >
              <Shield size={14} />
              HIPAA Compliant Number *
            </div>
            <input
              type="tel"
              className="dialer-input"
              value={form.hipaa_compliant_number}
              onChange={(e) => onChange({ ...form, hipaa_compliant_number: e.target.value })}
              placeholder="+1 (XXX) XXX-XXXX"
            />
            <p className="dialer-field-hint mt-2">
              Twilio HIPAA-eligible number. All outbound calls will use this number for healthcare compliance.
            </p>
          </div>

          <label className="dialer-field">
            <span className="dialer-field-label">Rep Phone Number *</span>
            <input
              type="tel"
              className="dialer-input"
              value={form.rep_phone_number}
              onChange={(e) => onChange({ ...form, rep_phone_number: e.target.value })}
              placeholder="(239) 270-6650"
            />
            <span className="dialer-field-hint">
              Calls will be transferred to this number when a lead answers.
            </span>
          </label>

          <label className="dialer-field">
            <span className="dialer-field-label">Transfer Message</span>
            <textarea
              className="dialer-textarea"
              rows={3}
              value={form.transfer_message}
              onChange={(e) => onChange({ ...form, transfer_message: e.target.value })}
            />
            <span className="dialer-field-hint">
              This message plays when someone answers the call (uses ElevenLabs AI voice).
            </span>
          </label>

          <label className="dialer-field">
            <span className="dialer-field-label">Calls Per Minute</span>
            <input
              type="number"
              min={1}
              max={20}
              className="dialer-input"
              value={form.calls_per_minute}
              onChange={(e) =>
                onChange({ ...form, calls_per_minute: parseInt(e.target.value) || 5 })
              }
            />
            <span className="dialer-field-hint">
              Rate limit for outbound calls. Higher = faster dialing.
            </span>
          </label>

          <div
            className="flex items-center justify-between"
            style={{
              background: 'var(--surface-2)',
              border: '1px solid var(--hairline)',
              borderRadius: 'var(--r-md)',
              padding: 'var(--sp-4)',
            }}
          >
            <div>
              <div style={{ color: 'var(--ink)', fontWeight: 500 }}>Voicemail Detection (AMD)</div>
              <div className="dialer-field-hint">Auto-detect and skip voicemails</div>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={form.use_amd}
              onClick={() => onChange({ ...form, use_amd: !form.use_amd })}
              className={`dialer-toggle ${form.use_amd ? 'dialer-toggle-on' : ''}`}
            />
          </div>
        </div>

        <div className="dialer-modal-foot">
          <button type="button" onClick={onClose} className="dialer-btn dialer-btn-ghost">
            Cancel
          </button>
          <button type="button" onClick={onSubmit} className="dialer-btn dialer-btn-primary">
            Save Settings
          </button>
        </div>
      </div>
    </div>
  )
}
