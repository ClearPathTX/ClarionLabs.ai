/**
 * RotationGrid — editable rep × weekday × week grid.
 *
 * Rows = reps. Columns = weekdays (Mon..Sun) × period_weeks.
 * Cells cycle M → E → OFF → M on click. Highlights priority days, anchor
 * reps, and director reps so the operator can see structural fit at a
 * glance. Pure presentation — all state hand-off via props.
 */
import { Fragment, useMemo } from 'react'

import type {
  RepAttributeRead,
  RotationSlotInput,
  ShiftType,
  ViolationRead,
} from '../../types/schedule'

const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

const TIER_BADGE: Record<string, string> = {
  anchor: 'bg-yellow-200 text-yellow-900',
  closer: 'bg-blue-200 text-blue-900',
  regular: 'bg-gray-100 text-gray-700',
  trainee: 'bg-purple-200 text-purple-900',
}

const SHIFT_CELL: Record<ShiftType, string> = {
  M: 'bg-sky-200 text-sky-900 ring-sky-500',
  E: 'bg-orange-200 text-orange-900 ring-orange-500',
  OFF: 'bg-gray-100 text-gray-400 ring-gray-300',
}

interface RotationGridProps {
  reps: RepAttributeRead[]
  periodWeeks: number
  slots: RotationSlotInput[]
  priorityDays?: string[]            // ["mon","fri"] etc — highlighted columns
  violations?: ViolationRead[]
  readOnly?: boolean
  onCellClick?: (userId: number, weekIndex: number, weekday: number) => void
}

export function RotationGrid({
  reps,
  periodWeeks,
  slots,
  priorityDays = [],
  violations = [],
  readOnly = false,
  onCellClick,
}: RotationGridProps) {
  // Index slots for O(1) lookup
  const slotMap = useMemo(() => {
    const m = new Map<string, ShiftType>()
    for (const s of slots) {
      m.set(`${s.user_id}:${s.week_index}:${s.weekday}`, s.shift_type)
    }
    return m
  }, [slots])

  // Group violation markers by (user_id, week, day) for cell badges
  const violationMap = useMemo(() => {
    const m = new Map<string, ViolationRead[]>()
    for (const v of violations) {
      if (v.rep_id == null || v.week_index == null || v.weekday == null) continue
      const k = `${v.rep_id}:${v.week_index}:${v.weekday}`
      const arr = m.get(k) ?? []
      arr.push(v)
      m.set(k, arr)
    }
    return m
  }, [violations])

  const priorityDayIdx = useMemo(
    () => new Set(priorityDays.map(d => WEEKDAY_LABELS.findIndex(wl => wl.toLowerCase() === d.toLowerCase()))),
    [priorityDays],
  )

  return (
    <div className="overflow-auto rounded-lg border border-gray-200 bg-white">
      <table className="w-full text-xs">
        <thead className="sticky top-0 z-10 bg-gray-50">
          <tr>
            <th className="sticky left-0 z-20 min-w-[180px] border-r border-gray-200 bg-gray-50 px-3 py-2 text-left font-semibold">
              Rep
            </th>
            {Array.from({ length: periodWeeks }).map((_, weekIdx) => (
              <th
                key={`week-h-${weekIdx}`}
                colSpan={7}
                className="border-l-2 border-gray-300 px-2 py-2 text-center font-semibold"
              >
                Week {weekIdx + 1}
              </th>
            ))}
          </tr>
          <tr>
            <th className="sticky left-0 z-20 border-b border-r border-gray-200 bg-gray-50" />
            {Array.from({ length: periodWeeks }).map((_, weekIdx) => (
              <Fragment key={`day-row-${weekIdx}`}>
                {WEEKDAY_LABELS.map((day, dayIdx) => (
                  <th
                    key={`day-h-${weekIdx}-${dayIdx}`}
                    className={`border-b border-l border-gray-200 px-1 py-1 text-center font-medium ${
                      priorityDayIdx.has(dayIdx) ? 'bg-yellow-50' : ''
                    }`}
                  >
                    {day}
                  </th>
                ))}
              </Fragment>
            ))}
          </tr>
        </thead>
        <tbody>
          {reps.map((rep) => {
            const tierBadge = TIER_BADGE[rep.tier] ?? TIER_BADGE.regular
            return (
              <tr key={rep.user_id} className="hover:bg-gray-50">
                <td className="sticky left-0 z-10 border-r border-b border-gray-200 bg-white px-3 py-2">
                  <div className="flex items-center gap-2">
                    <div className="truncate font-medium">{rep.user_name ?? `User ${rep.user_id}`}</div>
                    {rep.is_director && (
                      <span className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">
                        DIR
                      </span>
                    )}
                    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${tierBadge}`}>
                      {rep.tier.charAt(0).toUpperCase()}
                    </span>
                  </div>
                </td>
                {Array.from({ length: periodWeeks }).map((_, weekIdx) => (
                  <Fragment key={`row-${rep.user_id}-week-${weekIdx}`}>
                    {WEEKDAY_LABELS.map((_, dayIdx) => {
                      const key = `${rep.user_id}:${weekIdx}:${dayIdx}`
                      const value = slotMap.get(key) ?? 'OFF'
                      const cellCls = SHIFT_CELL[value]
                      const hasViolation = violationMap.has(key)
                      const isPriority = priorityDayIdx.has(dayIdx)
                      return (
                        <td
                          key={`cell-${rep.user_id}-${weekIdx}-${dayIdx}`}
                          className={`relative border-b border-l border-gray-200 p-0.5 ${
                            isPriority ? 'bg-yellow-50/50' : ''
                          }`}
                        >
                          <button
                            type="button"
                            disabled={readOnly}
                            onClick={() =>
                              onCellClick?.(rep.user_id, weekIdx, dayIdx)
                            }
                            className={`flex h-9 w-full items-center justify-center rounded font-semibold ring-1 transition ${cellCls} ${
                              readOnly ? 'cursor-default' : 'cursor-pointer hover:ring-2'
                            } ${hasViolation ? 'ring-2 ring-red-500' : ''}`}
                          >
                            {value === 'OFF' ? '·' : value}
                          </button>
                          {hasViolation && (
                            <span className="absolute -top-1 -right-1 h-2 w-2 rounded-full bg-red-500" />
                          )}
                        </td>
                      )
                    })}
                  </Fragment>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function cycleShift(current: ShiftType): ShiftType {
  if (current === 'M') return 'E'
  if (current === 'E') return 'OFF'
  return 'M'
}
