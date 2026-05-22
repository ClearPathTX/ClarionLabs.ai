/**
 * Admin drawer listing rep drop requests with approve / deny actions.
 *
 * Defaults to the "pending" filter — approving a row releases the slot
 * via the existing unassign path and notifies the rep; denying leaves
 * the rep on the shift.
 */
import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, Inbox, X, XCircle } from 'lucide-react'

import { useToast } from '../ui/Toast'
import { scheduleApi } from '../../services/scheduleApi'
import type { DropRequestRead } from '../../types/schedule'

interface DropRequestsDrawerProps {
  isOpen: boolean
  onClose: () => void
  /** Called when any approval/denial changes underlying schedule data so the
   *  parent page can refresh its shift list. */
  onResolved: () => void
}

const FILTERS: { label: string; value: 'pending' | 'approved' | 'denied' }[] = [
  { label: 'Pending', value: 'pending' },
  { label: 'Approved', value: 'approved' },
  { label: 'Denied', value: 'denied' },
]

function formatTimestamp(iso: string): string {
  const d = new Date(iso)
  return `${d.toLocaleDateString()} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
}

export function DropRequestsDrawer({
  isOpen,
  onClose,
  onResolved,
}: DropRequestsDrawerProps) {
  const toast = useToast()
  const [filter, setFilter] = useState<'pending' | 'approved' | 'denied'>('pending')
  const [requests, setRequests] = useState<DropRequestRead[]>([])
  const [pendingCount, setPendingCount] = useState(0)
  const [loading, setLoading] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await scheduleApi.listDropRequests(filter)
      setRequests(res.requests)
      setPendingCount(res.pending_count)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load drop requests')
    } finally {
      setLoading(false)
    }
  }, [filter])

  useEffect(() => {
    if (!isOpen) return
    load()
  }, [isOpen, load])

  async function handleApprove(req: DropRequestRead) {
    if (
      !window.confirm(
        `Approve ${req.rep_name || 'this rep'}'s drop request for "${req.task_name}" on ${req.shift_date}? The slot will be released.`,
      )
    ) {
      return
    }
    try {
      setBusyId(req.id)
      await scheduleApi.approveDropRequest(req.id)
      toast.success('Drop approved · rep notified')
      await load()
      onResolved()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to approve')
    } finally {
      setBusyId(null)
    }
  }

  async function handleDeny(req: DropRequestRead) {
    try {
      setBusyId(req.id)
      await scheduleApi.denyDropRequest(req.id)
      toast.warning('Drop denied · rep notified')
      await load()
      onResolved()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to deny')
    } finally {
      setBusyId(null)
    }
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-black bg-opacity-40" onClick={onClose} />
      <aside className="relative bg-(--surface) border-l border-(--hairline-2) shadow-2xl w-full max-w-lg flex flex-col">
        <header className="flex items-center justify-between p-4 border-b border-(--hairline-2)">
          <div className="flex items-center gap-2">
            <Inbox className="w-4 h-4 text-(--accent)" />
            <div>
              <h3 className="text-sm font-semibold text-(--ink)">Drop requests</h3>
              <p className="text-xs text-(--text-2)">
                {pendingCount === 0
                  ? 'No pending requests'
                  : `${pendingCount} pending review`}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 hover:bg-(--surface-3) rounded-md"
            aria-label="Close"
          >
            <X className="w-4 h-4 text-(--text-2)" />
          </button>
        </header>

        <div className="px-4 pt-3">
          <div className="inline-flex rounded-lg border border-(--hairline-2) bg-(--surface-2) p-0.5">
            {FILTERS.map((f) => (
              <button
                type="button"
                key={f.value}
                onClick={() => setFilter(f.value)}
                className={`px-2.5 py-1 rounded text-xs font-medium ${
                  filter === f.value
                    ? 'bg-(--accent-soft) text-(--accent)'
                    : 'text-(--text-2) hover:bg-(--surface-3)'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-2">
          {loading && <p className="text-sm text-(--text-2)">Loading…</p>}
          {!loading && error && (
            <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 p-3 text-sm">
              {error}
            </div>
          )}
          {!loading && !error && requests.length === 0 && (
            <p className="text-sm text-(--text-2) italic text-center py-8">
              No {filter} requests.
            </p>
          )}
          {!loading && !error && requests.map((req) => (
            <article
              key={req.id}
              className="rounded-lg border border-(--hairline) bg-(--surface-2) p-3"
            >
              <header className="flex items-start justify-between gap-2 mb-1">
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-(--ink) truncate">
                    {req.rep_name || `User #${req.rep_user_id}`}
                  </p>
                  <p className="text-xs text-(--text-2)">
                    wants out of <strong>{req.task_name}</strong> on{' '}
                    <strong>{req.shift_name}</strong>
                  </p>
                  <p className="text-[11px] text-(--text-3) mt-0.5">
                    Shift: {req.shift_date} · submitted {formatTimestamp(req.created_at)}
                  </p>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wide border ${
                    req.status === 'pending'
                      ? 'bg-amber-50 text-amber-700 border-amber-200'
                      : req.status === 'approved'
                        ? 'bg-(--accent-soft) text-(--accent) border-(--accent-line)'
                        : 'bg-(--surface-3) text-(--text-3) border-(--hairline-2)'
                  }`}
                >
                  {req.status}
                </span>
              </header>

              {req.reason && (
                <p className="mt-2 text-xs text-(--text-2) italic bg-(--surface) rounded border border-(--hairline-2) px-2 py-1.5">
                  “{req.reason}”
                </p>
              )}

              {req.status === 'pending' && (
                <div className="mt-3 flex gap-2 justify-end">
                  <button
                    type="button"
                    onClick={() => handleDeny(req)}
                    disabled={busyId === req.id}
                    className="flex items-center gap-1 px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-(--text-3) border border-(--hairline-2) rounded-md hover:bg-(--surface-3) disabled:opacity-50"
                  >
                    <XCircle className="w-3 h-3" />
                    Deny
                  </button>
                  <button
                    type="button"
                    onClick={() => handleApprove(req)}
                    disabled={busyId === req.id}
                    className="flex items-center gap-1 px-2.5 py-1 text-xs font-semibold uppercase tracking-wide bg-(--accent-soft) text-(--accent) border border-(--accent-line) rounded-md hover:bg-(--accent-soft) disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-3 h-3" />
                    Approve drop
                  </button>
                </div>
              )}
            </article>
          ))}
        </div>
      </aside>
    </div>
  )
}

export default DropRequestsDrawer
