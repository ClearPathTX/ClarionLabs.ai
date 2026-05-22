import { describe, it, expect } from 'vitest'
import { getCoverageStatusUI, shouldSuppressBenefitDetails, isAsoCheck } from '../BEN'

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

  it('returns red PAYER REJECTED for coverage_status="Payer Rejected" (AAA error)', () => {
    expect(
      getCoverageStatusUI({ is_active: null, coverage_status: 'Payer Rejected' }),
    ).toEqual({ label: 'PAYER REJECTED', textColor: 'text-red-400' })
  })

  it('Payer Rejected wins over Mixed when both could apply (defensive)', () => {
    // The backend short-circuits the matcher when AAA fires, so coverage_status
    // is exactly "Payer Rejected" — the helper must not mis-classify as NEEDS
    // FOLLOW-UP just because Payer Rejected isn't a recognized "active" string.
    expect(
      getCoverageStatusUI({ is_active: false, coverage_status: 'payer rejected' }),
    ).toEqual({ label: 'PAYER REJECTED', textColor: 'text-red-400' })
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

  it('suppresses for Payer Rejected (AAA) — no benefits returned at all', () => {
    expect(
      shouldSuppressBenefitDetails({
        matched_plan_status: null,
        coverage_status: 'Payer Rejected',
      }),
    ).toBe(true)
    // Case-insensitive on coverage_status (mirrors getCoverageStatusUI)
    expect(
      shouldSuppressBenefitDetails({
        matched_plan_status: null,
        coverage_status: 'payer rejected',
      }),
    ).toBe(true)
  })
})

// ASO (self-insured trust) flag. Backend `_detect_aso_thin_pattern` sets is_aso
// when the 271 confirms Active + group + network but carries no cost data and an
// EB*U "Contact Following Entity" segment. Frontend just consumes the boolean —
// the helper exists for unit-testable filter logic + the hero branch guard.
describe('isAsoCheck', () => {
  it('returns true when is_aso is exactly true', () => {
    expect(isAsoCheck({ is_aso: true })).toBe(true)
  })

  it('returns false when is_aso is false', () => {
    expect(isAsoCheck({ is_aso: false })).toBe(false)
  })

  it('returns false when is_aso is null — legacy pre-detector row, do not assume ASO', () => {
    expect(isAsoCheck({ is_aso: null })).toBe(false)
  })

  it('returns false when is_aso is undefined / omitted', () => {
    expect(isAsoCheck({})).toBe(false)
    expect(isAsoCheck({ is_aso: undefined })).toBe(false)
  })

  it('only accepts strict boolean true — falsy/truthy coercion does not apply', () => {
    // Backend writes a real Python bool, which serializes to a real JSON boolean.
    // If we ever see a truthy string here something is wrong upstream — better to
    // miss the banner than to falsely claim ASO and quote the wrong workflow.
    expect(isAsoCheck({ is_aso: 1 as unknown as boolean })).toBe(false)
    expect(isAsoCheck({ is_aso: 'true' as unknown as boolean })).toBe(false)
  })
})
