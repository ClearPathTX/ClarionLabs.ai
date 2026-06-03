import React, { useState, useEffect } from 'react'
import { crmApi, contactApi } from '../../services/crmApi'

interface ReferOutModalProps {
  isOpen: boolean
  onClose: () => void
  leadId: number | null | undefined
  onSuccess?: () => void | Promise<void>
}

// Cache the org's BD email once per modal mount so we can surface "BD
// will be notified at X" without an extra round-trip per submit. If not
// configured, the modal renders a hint that one should be set in
// Settings → CRM.
type CrmConfig = { business_development_email?: string }

const EMPTY_FORM = {
  referral_org: '',
  representative: '',
  reason: '',
  note: '',
  recipient_email: '',
  send_summary_pdf: false,
}

export const ReferOutModal: React.FC<ReferOutModalProps> = ({
  isOpen,
  onClose,
  leadId,
  onSuccess,
}) => {
  const [form, setForm] = useState(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [referralOrgOptions, setReferralOrgOptions] = useState<string[]>([])
  const [showOrgOptions, setShowOrgOptions] = useState(false)
  const [bdEmail, setBdEmail] = useState<string>('')

  useEffect(() => {
    if (!isOpen) return
    contactApi
      .listAccounts(undefined, 'referral_source')
      .then((accts) => setReferralOrgOptions(accts.map((a) => a.name).filter(Boolean)))
      .catch(() => setReferralOrgOptions([]))
    // Fetch the BD email so the modal can show "BD will be notified at X"
    // before the user submits. crmApi.getConfig returns the same dict
    // the backend exposes at GET /crm/config (see __init__.py:333).
    crmApi
      .getConfig()
      .then((cfg: CrmConfig) => setBdEmail((cfg?.business_development_email || '').trim()))
      .catch(() => setBdEmail(''))
  }, [isOpen])

  if (!isOpen) return null

  const canSubmit =
    !!form.referral_org.trim() &&
    !saving &&
    !(form.send_summary_pdf && !form.recipient_email.trim())

  const handleSubmit = async () => {
    if (!leadId) return
    setSaving(true)
    try {
      await crmApi.referOutLead(leadId, {
        referral_org: form.referral_org.trim(),
        representative: form.representative.trim() || undefined,
        note: form.note.trim() || undefined,
        reason: form.reason.trim() || undefined,
        recipient_email:
          form.send_summary_pdf && form.recipient_email.trim()
            ? form.recipient_email.trim()
            : undefined,
      })
      setForm(EMPTY_FORM)
      onClose()
      if (onSuccess) await onSuccess()
    } catch (err: any) {
      alert(err?.message || 'Failed to refer out')
    } finally {
      setSaving(false)
    }
  }

  const q = form.referral_org.trim().toLowerCase()
  const filteredOrgOptions = q
    ? referralOrgOptions.filter((n) => n.toLowerCase().includes(q))
    : referralOrgOptions

  return (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-(--hairline-2) bg-(--surface-2) shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 border-b border-(--hairline-2)">
          <h3 className="text-base font-bold text-(--ink)">Refer Out</h3>
          <p className="text-xs text-(--ink-soft) mt-0.5">
            Send this prospect to an external facility
          </p>
          {/* Surface where the BD copy will land so the rep knows the
              notification is happening automatically (eliminates "did
              anyone tell BD?" follow-ups). If unset, point them at
              Settings — refer-out still works without it. */}
          {bdEmail ? (
            <p className="text-[11px] text-(--ink-soft) mt-1.5 flex items-center gap-1.5">
              <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-(--accent-soft) text-(--accent) font-semibold text-[10px] uppercase tracking-wider">
                Auto
              </span>
              Business Development will be notified at <span className="font-mono text-(--ink)">{bdEmail}</span>
            </p>
          ) : (
            <p className="text-[11px] text-(--warn) mt-1.5">
              No Business Development email configured.{' '}
              <span className="text-(--ink-soft)">Set one in Settings → CRM to auto-notify BD on every Refer Out.</span>
            </p>
          )}
        </div>
        <div className="px-6 py-5 space-y-3">
          <div className="relative">
            <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">
              Referral Organization *
            </label>
            <input
              value={form.referral_org}
              onChange={(e) => {
                setForm((f) => ({ ...f, referral_org: e.target.value }))
                setShowOrgOptions(true)
              }}
              onFocus={() => setShowOrgOptions(true)}
              onBlur={() => setTimeout(() => setShowOrgOptions(false), 150)}
              className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
              placeholder="Facility name (or pick from your referral sources)"
              autoComplete="off"
            />
            {showOrgOptions && filteredOrgOptions.length > 0 && (
              <ul className="absolute z-10 mt-1 w-full max-h-44 overflow-y-auto rounded-lg border border-(--hairline-2) bg-(--surface-2) shadow-lg">
                {filteredOrgOptions.slice(0, 20).map((name) => (
                  <li
                    key={name}
                    onMouseDown={() => {
                      setForm((f) => ({ ...f, referral_org: name }))
                      setShowOrgOptions(false)
                    }}
                    className="px-3 py-1.5 text-sm text-(--ink) hover:bg-(--surface-3) cursor-pointer"
                  >
                    {name}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">
              Representative
            </label>
            <input
              value={form.representative}
              onChange={(e) => setForm((f) => ({ ...f, representative: e.target.value }))}
              className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
              placeholder="Contact person"
            />
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">
              Reason
            </label>
            <input
              value={form.reason}
              onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))}
              className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
              placeholder="e.g., Insurance not accepted, wrong LOC"
            />
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">
              Notes
            </label>
            <textarea
              value={form.note}
              onChange={(e) => setForm((f) => ({ ...f, note: e.target.value }))}
              rows={3}
              className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent) resize-none"
              placeholder="Additional details..."
            />
          </div>
          <div className="pt-1 border-t border-(--hairline-2)">
            <label className="flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={form.send_summary_pdf}
                onChange={(e) =>
                  setForm((f) => ({ ...f, send_summary_pdf: e.target.checked }))
                }
                className="rounded border-(--hairline)"
              />
              <span className="text-xs text-(--ink)">Send patient summary PDF to recipient</span>
            </label>
          </div>
          {form.send_summary_pdf && (
            <div>
              <label className="text-[10px] uppercase tracking-wider text-(--ink-mute) font-medium">
                Recipient Email *
              </label>
              <input
                type="email"
                value={form.recipient_email}
                onChange={(e) => setForm((f) => ({ ...f, recipient_email: e.target.value }))}
                className="mt-1 w-full px-3 py-2 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-sm focus:outline-none focus:border-(--accent)"
                placeholder="referral.contact@example.com"
              />
            </div>
          )}
        </div>
        <div className="px-6 py-3 border-t border-(--hairline-2) flex items-center justify-end gap-2">
          <button
            onClick={onClose}
            className="px-4 py-2 text-sm text-(--ink-soft) hover:text-(--ink)"
          >
            Cancel
          </button>
          <button
            disabled={!canSubmit}
            onClick={handleSubmit}
            className="px-4 py-2 text-sm font-medium rounded-lg bg-(--accent) text-white hover:opacity-90 disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Refer Out'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default ReferOutModal
