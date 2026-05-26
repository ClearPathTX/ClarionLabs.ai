/**
 * ConstraintProfileEditor — edit the org's default constraint profile.
 *
 * Focuses on the fields admins are most likely to change:
 *   - Target headcount per (weekday, shift)
 *   - Priority days (tier-1 anchor)
 *   - Allowed off-day patterns
 *   - Hard rule toggles
 *
 * Save writes the entire profile back via PATCH.
 */
import { useEffect, useState } from 'react'

import { scheduleApi } from '../../services/scheduleApi'
import type {
  ConstraintProfileRead,
  ConstraintProfileUpdate,
} from '../../types/schedule'

const WEEKDAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export function ConstraintProfileEditor() {
  const [profile, setProfile] = useState<ConstraintProfileRead | null>(null)
  const [pending, setPending] = useState<ConstraintProfileUpdate>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const load = async () => {
      try {
        const profiles = await scheduleApi.listConstraintProfiles()
        const def = profiles.find((p) => p.is_default) ?? profiles[0]
        if (def) setProfile(def)
      } catch (e) {
        setError(String(e))
      }
    }
    void load()
  }, [])

  if (!profile) {
    return <div className="p-4 text-sm text-gray-500">Loading profile…</div>
  }

  const effective = { ...profile, ...pending } as ConstraintProfileRead

  const handleTargetChange = (
    day: string,
    shift: 'M' | 'E',
    value: number,
  ) => {
    const target = {
      ...(pending.target_headcount ?? profile.target_headcount),
      [day]: {
        ...((pending.target_headcount ?? profile.target_headcount)[day] ?? {}),
        [shift]: value,
      },
    }
    setPending({ ...pending, target_headcount: target })
  }

  const toggleOffPattern = (pattern: string) => {
    const current = pending.allowed_off_patterns ?? profile.allowed_off_patterns
    const next = current.includes(pattern)
      ? current.filter((p) => p !== pattern)
      : [...current, pattern]
    setPending({ ...pending, allowed_off_patterns: next })
  }

  const togglePriorityDay = (day: string) => {
    const current = pending.tier1_anchor_days ?? profile.tier1_anchor_days
    const next = current.includes(day)
      ? current.filter((d) => d !== day)
      : [...current, day]
    setPending({ ...pending, tier1_anchor_days: next })
  }

  const save = async () => {
    setSaving(true)
    try {
      const updated = await scheduleApi.updateConstraintProfile(profile.id, pending)
      setProfile(updated)
      setPending({})
    } catch (e) {
      setError(String(e))
    } finally {
      setSaving(false)
    }
  }

  const offPatterns = [
    'mon-tue',
    'tue-wed',
    'wed-thu',
    'thu-fri',
    'sat-sun',
  ]

  return (
    <div className="space-y-4">
      {error && (
        <div className="rounded bg-red-50 p-2 text-xs text-red-700">{error}</div>
      )}
      <div className="rounded-lg border border-gray-200 bg-white p-4">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="font-semibold">{profile.name}</h3>
          <button
            type="button"
            disabled={saving || Object.keys(pending).length === 0}
            onClick={save}
            className="rounded bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-gray-300"
          >
            {saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>

        <h4 className="mb-2 text-sm font-semibold text-gray-700">Target headcount</h4>
        <div className="overflow-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-gray-50">
                <th className="px-2 py-1 text-left">Shift</th>
                {WEEKDAY_LABELS.map((d) => (
                  <th key={d} className="px-2 py-1 text-center">{d}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(['M', 'E'] as const).map((shift) => (
                <tr key={shift} className="border-t border-gray-100">
                  <td className="px-2 py-1 font-semibold">{shift === 'M' ? 'Morning' : 'Evening'}</td>
                  {WEEKDAY_KEYS.map((day) => (
                    <td key={`${day}-${shift}`} className="px-2 py-1 text-center">
                      <input
                        type="number"
                        min={0}
                        max={50}
                        value={effective.target_headcount[day]?.[shift] ?? 0}
                        onChange={(e) =>
                          handleTargetChange(day, shift, Number(e.target.value) || 0)
                        }
                        className="w-12 rounded border border-gray-300 px-1 text-center"
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h4 className="mt-4 mb-2 text-sm font-semibold text-gray-700">Tier-1 anchor days</h4>
        <div className="flex flex-wrap gap-2">
          {WEEKDAY_KEYS.map((day, idx) => {
            const active = (effective.tier1_anchor_days ?? []).includes(day)
            return (
              <button
                key={day}
                type="button"
                onClick={() => togglePriorityDay(day)}
                className={`rounded px-2 py-1 text-xs font-medium ${
                  active
                    ? 'bg-yellow-200 text-yellow-900'
                    : 'bg-gray-100 text-gray-600'
                }`}
              >
                {WEEKDAY_LABELS[idx]}
              </button>
            )
          })}
        </div>

        <h4 className="mt-4 mb-2 text-sm font-semibold text-gray-700">Allowed off-day patterns</h4>
        <div className="flex flex-wrap gap-2">
          {offPatterns.map((pat) => {
            const active = (effective.allowed_off_patterns ?? []).includes(pat)
            return (
              <button
                key={pat}
                type="button"
                onClick={() => toggleOffPattern(pat)}
                className={`rounded px-2 py-1 text-xs font-medium ${
                  active
                    ? 'bg-green-100 text-green-900'
                    : 'bg-gray-100 text-gray-500'
                }`}
              >
                {pat}
              </button>
            )
          })}
        </div>

        <h4 className="mt-4 mb-2 text-sm font-semibold text-gray-700">Hard rules</h4>
        <div className="space-y-2 text-xs">
          {(
            [
              ['require_2_consecutive_off', '2 consecutive days off'],
              ['forbid_e_to_m_turnaround', 'Forbid E→M turnaround'],
              ['require_director_daily', 'Require director on duty daily'],
              ['forbid_directors_off_same_day', "Directors can't be off same day"],
              ['pair_new_hires_with_tier1', 'Pair new hires with Tier-1'],
            ] as const
          ).map(([field, label]) => (
            <label key={field} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={Boolean((effective as unknown as Record<string, unknown>)[field])}
                onChange={(e) =>
                  setPending({ ...pending, [field]: e.target.checked })
                }
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
      </div>
    </div>
  )
}
