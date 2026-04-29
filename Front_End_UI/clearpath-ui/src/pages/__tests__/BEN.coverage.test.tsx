import { describe, it, expect } from 'vitest'
import { getCoverageStatusUI, shouldSuppressBenefitDetails } from '../BEN'

describe('getCoverageStatusUI', () => {
  it('returns ACTIVE + emerald for is_active=true with Active coverage_status', () => {
    expect(getCoverageStatusUI({ is_active: true, coverage_status: 'Active' })).toEqual({
      label: 'ACTIVE',
      textColor: 'text-emerald-400',
    })
  })

  it('returns INACTIVE + red for is_active=false with Inactive coverage_status', () => {
    expect(getCoverageStatusUI({ is_active: false, coverage_status: 'Inactive' })).toEqual({
      label: 'INACTIVE',
      textColor: 'text-red-400',
    })
  })

  it('collapses "Mixed" to NEEDS FOLLOW-UP + amber (ClickUp 86e12jq67)', () => {
    // Mixed and Unknown both surface as one actionable state for agents.
    expect(
      getCoverageStatusUI({ is_active: false, coverage_status: 'Mixed — please verify manually' }),
    ).toEqual({ label: 'NEEDS FOLLOW-UP', textColor: 'text-amber-400' })
  })

  it('collapses "Unknown" to NEEDS FOLLOW-UP + amber', () => {
    expect(getCoverageStatusUI({ is_active: false, coverage_status: 'Unknown' })).toEqual({
      label: 'NEEDS FOLLOW-UP',
      textColor: 'text-amber-400',
    })
  })

  it('NEEDS FOLLOW-UP stays amber even when is_active=true (ambiguity, not green)', () => {
    // Ensures Mixed/Unknown are never rendered as green. coverage_status is authoritative.
    expect(
      getCoverageStatusUI({ is_active: true, coverage_status: 'Mixed — please verify manually' }),
    ).toEqual({ label: 'NEEDS FOLLOW-UP', textColor: 'text-amber-400' })
  })

  it('falls back to is_active when coverage_status is missing', () => {
    expect(getCoverageStatusUI({ is_active: true })).toEqual({
      label: 'ACTIVE',
      textColor: 'text-emerald-400',
    })
    expect(getCoverageStatusUI({ is_active: false })).toEqual({
      label: 'INACTIVE',
      textColor: 'text-red-400',
    })
  })

  it('is case-insensitive on coverage_status', () => {
    expect(getCoverageStatusUI({ is_active: false, coverage_status: 'MIXED — foo' })).toEqual({
      label: 'NEEDS FOLLOW-UP',
      textColor: 'text-amber-400',
    })
    expect(getCoverageStatusUI({ is_active: false, coverage_status: 'unknown' })).toEqual({
      label: 'NEEDS FOLLOW-UP',
      textColor: 'text-amber-400',
    })
  })
})

// ClickUp 86e12jq67 follow-up: when the matcher can't confidently attribute the
// 271's benefits to the entered policy, the benefit-detail tabs hide them rather
// than risk quoting another plan's numbers as if they applied to this policy.
// True for Inactive (entered policy terminated, benefits from a different plan),
// Mixed (couldn't pin the entered policy), and Unknown (no usable status data).
// False for Active (matched + valid) and null (legacy pre-matcher row).
describe('shouldSuppressBenefitDetails', () => {
  it('suppresses for Inactive — entered policy terminated, benefits belong to another plan', () => {
    expect(shouldSuppressBenefitDetails({ matched_plan_status: 'Inactive' })).toBe(true)
  })

  it('suppresses for Mixed — matcher could not pin the entered policy', () => {
    expect(shouldSuppressBenefitDetails({ matched_plan_status: 'Mixed' })).toBe(true)
  })

  it('suppresses for Unknown — matcher saw no usable plan-status data', () => {
    expect(shouldSuppressBenefitDetails({ matched_plan_status: 'Unknown' })).toBe(true)
  })

  it('does NOT suppress for Active — matched plan is valid, benefits apply', () => {
    expect(shouldSuppressBenefitDetails({ matched_plan_status: 'Active' })).toBe(false)
  })

  it('does NOT suppress when matched_plan_status is null — legacy pre-matcher row, fall back to old behavior', () => {
    expect(shouldSuppressBenefitDetails({ matched_plan_status: null })).toBe(false)
    expect(shouldSuppressBenefitDetails({})).toBe(false)
  })

  it('is case-sensitive — only matches the canonical strings the parser writes', () => {
    // Backend writes literal "Inactive"/"Mixed"/"Unknown". A lowercase value would
    // mean the matcher path didn't run; fall back to is_active rather than suppress.
    expect(shouldSuppressBenefitDetails({ matched_plan_status: 'inactive' })).toBe(false)
    expect(shouldSuppressBenefitDetails({ matched_plan_status: 'mixed' })).toBe(false)
  })
})
