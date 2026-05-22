/**
 * RepAttributeEditor — table view + inline edit of per-org scheduling
 * attributes for every active org member.
 *
 * Fields: tier (anchor/closer/regular/trainee), director toggle, preferred
 * shift, eligible shifts, rotation group, notes. Edits PATCH on blur.
 */
import { useEffect, useState } from 'react'

import { scheduleApi } from '../../services/scheduleApi'
import type {
  PreferredShift,
  RepAttributeRead,
  RepAttributeUpdate,
  RotationGroup,
  Tier,
} from '../../types/schedule'

export function RepAttributeEditor() {
  const [reps, setReps] = useState<RepAttributeRead[] | null>(null)
  const [savingId, setSavingId] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    try {
      const data = await scheduleApi.listRepAttributes()
      setReps(data)
    } catch (e) {
      setError(String(e))
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const save = async (userId: number, patch: RepAttributeUpdate) => {
    setSavingId(userId)
    try {
      const updated = await scheduleApi.updateRepAttribute(userId, patch)
      setReps((prev) =>
        (prev ?? []).map((r) => (r.user_id === userId ? { ...r, ...updated } : r)),
      )
    } catch (e) {
      setError(String(e))
    } finally {
      setSavingId(null)
    }
  }

  if (!reps) return <div className="p-4 text-sm text-gray-500">Loading reps…</div>

  return (
    <div className="space-y-3">
      {error && (
        <div className="rounded bg-red-50 p-2 text-xs text-red-700">{error}</div>
      )}
      <div className="overflow-auto rounded-lg border border-gray-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-gray-50">
            <tr>
              <th className="px-3 py-2 text-left font-semibold">Name</th>
              <th className="px-3 py-2 text-left font-semibold">Tier</th>
              <th className="px-3 py-2 text-left font-semibold">Director?</th>
              <th className="px-3 py-2 text-left font-semibold">Pref. shift</th>
              <th className="px-3 py-2 text-left font-semibold">Rotation grp</th>
              <th className="px-3 py-2 text-left font-semibold">Notes</th>
            </tr>
          </thead>
          <tbody>
            {reps.map((rep) => (
              <tr key={rep.user_id} className="border-t border-gray-100">
                <td className="px-3 py-2">
                  <div className="font-medium">{rep.user_name ?? `User ${rep.user_id}`}</div>
                  {rep.user_email && (
                    <div className="text-xs text-gray-500">{rep.user_email}</div>
                  )}
                </td>
                <td className="px-3 py-2">
                  <select
                    value={rep.tier}
                    disabled={savingId === rep.user_id}
                    onChange={(e) => save(rep.user_id, { tier: e.target.value as Tier })}
                    className="rounded border border-gray-300 px-2 py-1 text-xs"
                  >
                    <option value="anchor">anchor</option>
                    <option value="closer">closer</option>
                    <option value="regular">regular</option>
                    <option value="trainee">trainee</option>
                  </select>
                </td>
                <td className="px-3 py-2">
                  <input
                    type="checkbox"
                    checked={rep.is_director}
                    disabled={savingId === rep.user_id}
                    onChange={(e) =>
                      save(rep.user_id, { is_director: e.target.checked })
                    }
                  />
                </td>
                <td className="px-3 py-2">
                  <select
                    value={rep.preferred_shift}
                    disabled={savingId === rep.user_id}
                    onChange={(e) =>
                      save(rep.user_id, {
                        preferred_shift: e.target.value as PreferredShift,
                      })
                    }
                    className="rounded border border-gray-300 px-2 py-1 text-xs"
                  >
                    <option value="M">Morning</option>
                    <option value="E">Evening</option>
                    <option value="either">Either</option>
                  </select>
                </td>
                <td className="px-3 py-2">
                  <select
                    value={rep.rotation_group}
                    disabled={savingId === rep.user_id}
                    onChange={(e) =>
                      save(rep.user_id, { rotation_group: e.target.value as RotationGroup })
                    }
                    className="rounded border border-gray-300 px-2 py-1 text-xs"
                  >
                    <option value="auto">auto</option>
                    <option value="A">A</option>
                    <option value="B">B</option>
                  </select>
                </td>
                <td className="px-3 py-2">
                  <input
                    type="text"
                    defaultValue={rep.notes ?? ''}
                    disabled={savingId === rep.user_id}
                    onBlur={(e) => {
                      const v = e.target.value
                      if (v !== (rep.notes ?? '')) {
                        void save(rep.user_id, { notes: v || null })
                      }
                    }}
                    className="w-full rounded border border-gray-300 px-2 py-1 text-xs"
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
