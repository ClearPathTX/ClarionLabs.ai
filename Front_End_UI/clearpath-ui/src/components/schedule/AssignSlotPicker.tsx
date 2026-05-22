/**
 * Inline rep picker for admin slot assignment.
 *
 * Renders a small <select> dropdown of active org members. Picking one
 * fires the assign API; clearing fires unassign. Used on shifts with
 * `pick_mode === 'assigned'` where admins manually place reps after
 * the shift has already been created.
 *
 * Members are fetched via the shared `useOrgMembers` hook so this picker
 * shares its cache with the ShiftBuilderModal inline picker.
 */
import { useEffect, useState } from 'react'

import { useOrgMembers } from '../../hooks/useOrgMembers'
import { scheduleApi } from '../../services/scheduleApi'
import type { SlotRead } from '../../types/schedule'

interface AssignSlotPickerProps {
  slot: SlotRead
  onChanged: (updated: SlotRead) => void
  onError: (message: string) => void
  disabled?: boolean
}

export function AssignSlotPicker({
  slot,
  onChanged,
  onError,
  disabled,
}: AssignSlotPickerProps) {
  const { members, error: loadError } = useOrgMembers()
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (loadError) onError(loadError)
  }, [loadError, onError])

  async function handleChange(e: React.ChangeEvent<HTMLSelectElement>) {
    const value = e.target.value
    setBusy(true)
    try {
      if (!value) {
        const updated = await scheduleApi.unassignSlot(slot.id)
        onChanged(updated)
      } else {
        const updated = await scheduleApi.assignSlot(slot.id, { user_id: parseInt(value, 10) })
        onChanged(updated)
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to update slot')
    } finally {
      setBusy(false)
    }
  }

  return (
    <select
      value={slot.assigned_user_id ?? ''}
      onChange={handleChange}
      disabled={disabled || busy}
      className="bg-(--surface) border border-(--hairline-2) rounded-md px-2 py-1 text-xs text-(--ink) focus:outline-none focus:ring-2 focus:ring-(--accent)/50 disabled:opacity-50"
    >
      <option value="">— unassigned —</option>
      {members.map((m) => (
        <option key={m.user_id} value={m.user_id}>
          {m.name || m.email}
        </option>
      ))}
    </select>
  )
}

export default AssignSlotPicker
