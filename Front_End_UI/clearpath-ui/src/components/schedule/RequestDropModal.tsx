/**
 * Modal for reps to submit a drop request on a claimed slot.
 *
 * Once submitted, the slot stays assigned to the rep until an admin
 * approves the request. This is the only "exit" path a rep has — Phase 5
 * removed the self-release endpoint.
 */
import { useState, type FormEvent } from 'react'
import { AlertTriangle, X } from 'lucide-react'

import { scheduleApi } from '../../services/scheduleApi'
import type { ShiftRead, SlotRead } from '../../types/schedule'

interface RequestDropModalProps {
  isOpen: boolean
  onClose: () => void
  onSubmitted: () => void
  shift: ShiftRead | null
  slot: SlotRead | null
}

export function RequestDropModal({
  isOpen,
  onClose,
  onSubmitted,
  shift,
  slot,
}: RequestDropModalProps) {
  const [reason, setReason] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!isOpen || !shift || !slot) return null

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await scheduleApi.requestDrop(slot!.id, { reason: reason.trim() || null })
      onSubmitted()
      setReason('')
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit request')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
      <div className="bg-(--surface) rounded-xl border border-(--accent-line) shadow-2xl w-[90vw] max-w-md flex flex-col overflow-hidden">
        <header className="flex items-start justify-between p-5 border-b border-(--hairline-2)">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-lg bg-amber-50 border border-amber-200 flex items-center justify-center shrink-0">
              <AlertTriangle className="w-5 h-5 text-amber-600" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-(--ink)">Request a drop</h2>
              <p className="text-xs text-(--text-2) mt-0.5">
                An admin will review and decide. You stay on the shift until they approve.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 hover:bg-(--surface-3) rounded-lg transition-colors"
            aria-label="Close"
          >
            <X className="w-4 h-4 text-(--text-2)" />
          </button>
        </header>

        <form onSubmit={handleSubmit} className="p-5 space-y-3">
          <div className="rounded-md bg-(--surface-2) border border-(--hairline-2) p-3">
            <p className="text-xs text-(--text-3) uppercase tracking-wide mb-1">
              Slot
            </p>
            <p className="text-sm font-semibold text-(--ink)">
              {shift.name} · {slot.task_name}
            </p>
            <p className="text-xs text-(--text-2) mt-0.5">
              {shift.shift_date} · {shift.start_time.slice(0, 5)}–{shift.end_time.slice(0, 5)}
            </p>
          </div>

          <div>
            <label className="block text-xs font-medium text-(--text-2) mb-1">
              Reason <span className="text-(--text-3)">(optional, but helps the admin decide)</span>
            </label>
            <textarea
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              maxLength={2000}
              placeholder="e.g. doctor's appointment, family emergency, scheduling conflict…"
              className="w-full bg-(--surface-2) border border-(--hairline-2) rounded-lg px-3 py-2 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50 resize-none"
            />
          </div>

          {error && (
            <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 px-3 py-2 text-sm">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="px-4 py-2 text-sm font-medium text-(--text-2) hover:bg-(--surface-3) rounded-lg disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 text-sm font-medium bg-amber-100 text-amber-900 border border-amber-300 rounded-lg hover:bg-amber-200 disabled:opacity-50"
            >
              {submitting ? 'Submitting…' : 'Submit request'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default RequestDropModal
