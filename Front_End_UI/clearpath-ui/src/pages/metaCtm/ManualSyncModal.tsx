import { useEffect, useMemo, useState } from 'react'
import { X, AlertTriangle } from 'lucide-react'
import { Button } from '../../components/ui/Button'
import {
  metaFormsApi,
  type ManualSyncResponse,
  type MetaForm,
} from '../../services/metaFormsApi'

interface Props {
  form: MetaForm
  onClose: () => void
  onSynced: (result: ManualSyncResponse) => void
  defaultStart?: string
  defaultEnd?: string
}

const MAX_RANGE_DAYS = 90

const toLocalIsoDate = (d: Date): string => {
  // <input type="date"> wants YYYY-MM-DD in local time.
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${dd}`
}

const today = () => toLocalIsoDate(new Date())
const daysAgo = (n: number) => {
  const d = new Date()
  d.setDate(d.getDate() - n)
  return toLocalIsoDate(d)
}

export const ManualSyncModal = ({
  form,
  onClose,
  onSynced,
  defaultStart,
  defaultEnd,
}: Props) => {
  const [start, setStart] = useState<string>(defaultStart ?? daysAgo(7))
  const [end, setEnd] = useState<string>(defaultEnd ?? today())
  const [onlyFailed, setOnlyFailed] = useState(true)
  const [force, setForce] = useState(false)
  const [overrideDisabled, setOverrideDisabled] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const formDisabled = !form.forwarding_enabled

  const rangeDays = useMemo(() => {
    if (!start || !end) return 0
    const s = new Date(`${start}T00:00:00`)
    const e = new Date(`${end}T23:59:59`)
    if (e <= s) return -1
    return Math.ceil((e.getTime() - s.getTime()) / (1000 * 60 * 60 * 24))
  }, [start, end])

  const rangeError = rangeDays < 0
    ? 'End date must be after start date'
    : rangeDays > MAX_RANGE_DAYS
      ? `Range exceeds ${MAX_RANGE_DAYS} days. Narrow the window.`
      : null

  useEffect(() => {
    setError(null)
  }, [start, end, onlyFailed, force, overrideDisabled])

  const handleSubmit = async () => {
    if (rangeError) {
      setError(rangeError)
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const result = await metaFormsApi.manualSyncForm(form.form_id, {
        start: new Date(`${start}T00:00:00`).toISOString(),
        end: new Date(`${end}T23:59:59`).toISOString(),
        only_failed: onlyFailed,
        force,
        override_disabled: overrideDisabled,
      })
      onSynced(result)
    } catch (e: any) {
      setError(e?.message || 'Failed to queue manual sync')
      setSubmitting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="bg-(--surface) border border-(--hairline-2) rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between p-5 border-b border-(--hairline)">
          <div>
            <h3 className="text-lg font-semibold text-(--ink)">Manual sync</h3>
            <p className="text-xs text-(--ink-mute) mt-1 truncate max-w-md">
              {form.form_name || form.form_id}
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-(--surface-2) text-(--ink-mute) hover:text-(--ink)"
            aria-label="Close"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 space-y-4 overflow-y-auto">
          {/* Date range */}
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-xs font-medium text-(--ink-soft)">Start date</span>
              <input
                type="date"
                value={start}
                onChange={(e) => setStart(e.target.value)}
                max={end || today()}
                className="mt-1 w-full px-3 py-2 bg-(--surface-2) border border-(--hairline) rounded-xl text-sm text-(--ink) focus:outline-none focus:border-(--accent)"
              />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-(--ink-soft)">End date</span>
              <input
                type="date"
                value={end}
                onChange={(e) => setEnd(e.target.value)}
                max={today()}
                className="mt-1 w-full px-3 py-2 bg-(--surface-2) border border-(--hairline) rounded-xl text-sm text-(--ink) focus:outline-none focus:border-(--accent)"
              />
            </label>
          </div>

          {/* Quick presets */}
          <div className="flex gap-2 flex-wrap">
            {[
              { label: 'Today', s: today() },
              { label: 'Last 7d', s: daysAgo(7) },
              { label: 'Last 30d', s: daysAgo(30) },
              { label: 'Last 90d', s: daysAgo(90) },
            ].map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => {
                  setStart(preset.s)
                  setEnd(today())
                }}
                className="px-2.5 py-1 text-xs rounded-full bg-(--surface-2) border border-(--hairline) text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3)"
              >
                {preset.label}
              </button>
            ))}
          </div>

          {rangeError && (
            <div className="text-xs text-(--crit) flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5" />
              {rangeError}
            </div>
          )}

          {/* Toggles */}
          <div className="space-y-2 pt-2">
            <label className="flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={onlyFailed}
                onChange={(e) => setOnlyFailed(e.target.checked)}
                className="mt-0.5 accent-(--accent)"
              />
              <div>
                <div className="text-sm text-(--ink)">Only retry failed / never-synced leads</div>
                <div className="text-[11px] text-(--ink-mute)">
                  Skips leads already marked as synced. Leave on for a safe replay.
                </div>
              </div>
            </label>

            <label className="flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={force}
                onChange={(e) => setForce(e.target.checked)}
                className="mt-0.5 accent-(--accent)"
              />
              <div>
                <div className="text-sm text-(--ink)">Force re-send already-synced leads</div>
                <div className="text-[11px] text-(--warn)">
                  Will create duplicates in CTM. Only use after a CTM URL change or known data loss.
                </div>
              </div>
            </label>

            {formDisabled && (
              <label className="flex items-start gap-3 cursor-pointer p-3 bg-(--warn-soft) border border-(--warn-line) rounded-xl">
                <input
                  type="checkbox"
                  checked={overrideDisabled}
                  onChange={(e) => setOverrideDisabled(e.target.checked)}
                  className="mt-0.5 accent-(--accent)"
                />
                <div>
                  <div className="text-sm text-(--ink)">Override disabled forwarding</div>
                  <div className="text-[11px] text-(--ink-mute)">
                    Forwarding is currently turned OFF for this form. Tick to send anyway.
                  </div>
                </div>
              </label>
            )}
          </div>

          {error && (
            <div className="p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) text-xs">
              {error}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 p-5 border-t border-(--hairline)">
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={handleSubmit}
            disabled={submitting || !!rangeError || (formDisabled && !overrideDisabled)}
          >
            {submitting ? 'Queuing…' : 'Queue manual sync'}
          </Button>
        </div>
      </div>
    </div>
  )
}

export default ManualSyncModal
