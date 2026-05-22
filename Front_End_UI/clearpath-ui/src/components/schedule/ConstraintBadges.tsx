/**
 * ConstraintBadges — sidebar of rule pass/fail badges + violation list.
 *
 * Top: a compact icon grid of all 9 rules with green/red/gray status.
 * Below: scrollable list of every individual violation, click to focus.
 */
import { AlertTriangle, CheckCircle2, MinusCircle, XCircle } from 'lucide-react'

import type { ValidationResponse, ViolationRead } from '../../types/schedule'

const RULE_LABELS: Record<string, string> = {
  '40_hour_week': '40-hr / 5-shift week',
  'two_consecutive_off': '2 consecutive days off',
  'e_to_m_turnaround': 'No E→M turnaround',
  'director_daily_coverage': 'Director on duty daily',
  'every_other_weekend_off': 'Every-other-weekend off',
  'target_headcount': 'Target headcount',
  'tier1_anchor_days': 'Tier-1 on priority days',
  'new_hire_paired': 'New hires paired w/ Tier-1',
  'off_pattern_allowed': 'Allowed off-pattern',
}

const ALL_RULES = Object.keys(RULE_LABELS)

interface ConstraintBadgesProps {
  validation: ValidationResponse | null
  onViolationClick?: (v: ViolationRead) => void
}

export function ConstraintBadges({ validation, onViolationClick }: ConstraintBadgesProps) {
  if (!validation) {
    return (
      <div className="rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-500">
        Run validation to see rule status.
      </div>
    )
  }

  // Compute per-rule status: error | warning | pass | unknown
  const ruleStatus: Record<string, 'error' | 'warning' | 'pass'> = {}
  for (const rule of ALL_RULES) ruleStatus[rule] = 'pass'
  for (const v of validation.errors) {
    if (ruleStatus[v.rule] !== 'error') ruleStatus[v.rule] = 'error'
  }
  for (const v of validation.warnings) {
    if (ruleStatus[v.rule] === 'pass') ruleStatus[v.rule] = 'warning'
  }

  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-gray-200 bg-white p-3">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold">Constraints</h3>
          <span
            className={`rounded px-2 py-0.5 text-xs font-medium ${
              validation.is_valid
                ? 'bg-green-100 text-green-800'
                : 'bg-red-100 text-red-800'
            }`}
          >
            {validation.is_valid ? 'Valid' : `${validation.errors.length} error(s)`}
          </span>
        </div>
        <ul className="space-y-1.5">
          {ALL_RULES.map((rule) => {
            const status = ruleStatus[rule]
            const Icon =
              status === 'error'
                ? XCircle
                : status === 'warning'
                ? AlertTriangle
                : CheckCircle2
            const color =
              status === 'error'
                ? 'text-red-600'
                : status === 'warning'
                ? 'text-amber-500'
                : 'text-green-600'
            return (
              <li key={rule} className="flex items-center gap-2 text-xs">
                <Icon className={`h-4 w-4 ${color}`} />
                <span className="truncate">{RULE_LABELS[rule]}</span>
              </li>
            )
          })}
        </ul>
      </div>

      {(validation.errors.length > 0 || validation.warnings.length > 0) && (
        <div className="rounded-lg border border-gray-200 bg-white p-3">
          <h3 className="mb-2 text-sm font-semibold">Violations</h3>
          <ul className="max-h-72 space-y-1 overflow-y-auto text-xs">
            {validation.errors.map((v, idx) => (
              <ViolationRow key={`e-${idx}`} v={v} onClick={onViolationClick} severity="error" />
            ))}
            {validation.warnings.map((v, idx) => (
              <ViolationRow key={`w-${idx}`} v={v} onClick={onViolationClick} severity="warning" />
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function ViolationRow({
  v,
  onClick,
  severity,
}: {
  v: ViolationRead
  onClick?: (v: ViolationRead) => void
  severity: 'error' | 'warning'
}) {
  const Icon = severity === 'error' ? XCircle : MinusCircle
  const color = severity === 'error' ? 'text-red-600' : 'text-amber-500'
  return (
    <li
      onClick={() => onClick?.(v)}
      className="flex cursor-pointer items-start gap-1.5 rounded p-1 hover:bg-gray-50"
    >
      <Icon className={`mt-0.5 h-3.5 w-3.5 flex-shrink-0 ${color}`} />
      <span className="text-gray-700">{v.message}</span>
    </li>
  )
}
