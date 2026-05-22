/**
 * Admin-only side drawer that surfaces the audit trail for a single shift.
 *
 * Loads `GET /schedule/admin/shifts/{id}/events` on open, renders the
 * event log newest-first with the actor name + a human-readable action.
 * No actions on this surface — read-only audit view.
 */
import { useEffect, useState } from 'react'
import { Activity, X } from 'lucide-react'

import { scheduleApi } from '../../services/scheduleApi'
import type { ShiftEventLogEntry } from '../../types/schedule'

interface ShiftActivityDrawerProps {
  shiftId: string | null
  shiftName?: string
  onClose: () => void
}

const ACTION_LABELS: Record<string, string> = {
  shift_created: 'Created',
  published: 'Published',
  cancelled: 'Cancelled',
  assigned: 'Assigned slot',
  reassigned: 'Reassigned slot',
  unassigned: 'Unassigned slot',
  claimed: 'Slot claimed',
  released: 'Slot released',
  template_created: 'Template created',
  template_archived: 'Template archived',
  template_expanded: 'Template expanded',
}

function formatActionLabel(action: string): string {
  return ACTION_LABELS[action] || action.replace(/_/g, ' ')
}

function formatTimestamp(iso: string): string {
  const d = new Date(iso)
  return `${d.toLocaleDateString()} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
}

export function ShiftActivityDrawer({ shiftId, shiftName, onClose }: ShiftActivityDrawerProps) {
  const [events, setEvents] = useState<ShiftEventLogEntry[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!shiftId) return
    let cancelled = false
    setLoading(true)
    setError(null)
    scheduleApi
      .getShiftEvents(shiftId)
      .then((res) => {
        if (cancelled) return
        setEvents(res.events)
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Failed to load activity')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [shiftId])

  if (!shiftId) return null

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-black bg-opacity-40" onClick={onClose} />
      <aside className="relative bg-(--surface) border-l border-(--hairline-2) shadow-2xl w-full max-w-md flex flex-col">
        <header className="flex items-center justify-between p-4 border-b border-(--hairline-2)">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-(--accent)" />
            <div>
              <h3 className="text-sm font-semibold text-(--ink)">Activity</h3>
              {shiftName && <p className="text-xs text-(--text-2)">{shiftName}</p>}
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

        <div className="flex-1 overflow-y-auto p-4">
          {loading && <p className="text-sm text-(--text-2)">Loading…</p>}
          {!loading && error && (
            <div className="rounded-lg border border-red-300 bg-red-50 text-red-800 p-3 text-sm">
              {error}
            </div>
          )}
          {!loading && !error && events.length === 0 && (
            <p className="text-sm text-(--text-2)">No activity recorded yet.</p>
          )}
          {!loading && !error && events.length > 0 && (
            <ol className="relative border-l border-(--hairline-2) pl-4 space-y-4">
              {events.map((event) => (
                <li key={event.id} className="relative">
                  <span className="absolute -left-[19px] top-1.5 w-2 h-2 rounded-full bg-(--accent) ring-2 ring-(--surface)" />
                  <p className="text-sm font-medium text-(--ink)">
                    {formatActionLabel(event.action)}
                  </p>
                  <p className="text-xs text-(--text-2) mt-0.5">
                    {event.actor_name || 'System'} · {formatTimestamp(event.created_at)}
                  </p>
                  {event.payload && Object.keys(event.payload).length > 0 && (
                    <pre className="mt-1 text-[11px] font-mono text-(--text-3) whitespace-pre-wrap break-words">
                      {Object.entries(event.payload)
                        .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`)
                        .join('\n')}
                    </pre>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      </aside>
    </div>
  )
}

export default ShiftActivityDrawer
