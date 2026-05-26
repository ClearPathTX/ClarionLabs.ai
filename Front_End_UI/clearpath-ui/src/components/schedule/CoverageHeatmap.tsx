/**
 * CoverageHeatmap — per (week, day) headcount vs target.
 *
 * Compact table: rows = weeks, columns = days. Each cell shows actual /
 * target with a color band (green = on-target, amber = under by 1, red =
 * under by 2+, blue = over). Mon and Fri columns are emphasized.
 */
import type { ConstraintProfileRead, ValidationResponse } from '../../types/schedule'

const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const WEEKDAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

interface CoverageHeatmapProps {
  validation: ValidationResponse | null
  profile: ConstraintProfileRead | null
}

function bandColor(actual: number, target: number | null): string {
  if (target == null) return 'bg-gray-50 text-gray-600'
  const delta = actual - target
  if (delta === 0) return 'bg-green-100 text-green-900'
  if (delta < 0 && delta >= -1) return 'bg-amber-100 text-amber-900'
  if (delta < -1) return 'bg-red-200 text-red-900'
  return 'bg-blue-100 text-blue-900' // over target
}

export function CoverageHeatmap({ validation, profile }: CoverageHeatmapProps) {
  if (!validation) {
    return (
      <div className="rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-500">
        No coverage data yet.
      </div>
    )
  }
  const weeks = Object.keys(validation.coverage).sort((a, b) => Number(a) - Number(b))
  const targets = profile?.target_headcount ?? {}

  return (
    <div className="rounded-lg border border-gray-200 bg-white p-3">
      <h3 className="mb-2 text-sm font-semibold">Coverage</h3>
      <div className="overflow-auto">
        <table className="w-full text-xs">
          <thead>
            <tr>
              <th className="px-1 py-1 text-left font-medium text-gray-600">Wk</th>
              {WEEKDAY_LABELS.map((d, idx) => (
                <th
                  key={d}
                  className={`px-1 py-1 text-center font-medium text-gray-600 ${
                    idx === 0 || idx === 4 ? 'bg-yellow-50' : ''
                  }`}
                >
                  {d}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {weeks.map((week) => (
              <tr key={`cov-w-${week}`}>
                <td className="px-1 py-1 text-left font-semibold text-gray-600">
                  {Number(week) + 1}
                </td>
                {WEEKDAY_KEYS.map((dayKey, dayIdx) => {
                  const dayCov = validation.coverage[week]?.[String(dayIdx)] ?? { M: 0, E: 0, total: 0 }
                  const dayTarget = targets[dayKey]
                  const mActual = dayCov.M ?? 0
                  const eActual = dayCov.E ?? 0
                  const totalActual = dayCov.total ?? 0
                  const mTarget = dayTarget?.M ?? null
                  const eTarget = dayTarget?.E ?? null
                  const total = (mTarget ?? 0) + (eTarget ?? 0) || null
                  return (
                    <td key={`cov-${week}-${dayIdx}`} className="p-0.5">
                      <div
                        className={`flex flex-col items-center rounded p-1 ${bandColor(
                          totalActual,
                          total,
                        )}`}
                        title={`M: ${mActual}/${mTarget ?? '?'}  E: ${eActual}/${eTarget ?? '?'}`}
                      >
                        <span className="font-semibold">{totalActual}</span>
                        {total != null && (
                          <span className="text-[10px] opacity-70">/ {total}</span>
                        )}
                      </div>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2 flex flex-wrap gap-2 text-[10px] text-gray-500">
        <span className="rounded bg-green-100 px-1.5 py-0.5">on-target</span>
        <span className="rounded bg-amber-100 px-1.5 py-0.5">−1 under</span>
        <span className="rounded bg-red-200 px-1.5 py-0.5">−2+ under</span>
        <span className="rounded bg-blue-100 px-1.5 py-0.5">over</span>
      </div>
    </div>
  )
}
