import { describe, it, expect } from 'vitest'
import { getCoverageStatusUI } from '../BEN'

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

  it('returns MIXED + amber when coverage_status starts with "Mixed" (ClickUp 86e12jq67)', () => {
    expect(
      getCoverageStatusUI({ is_active: false, coverage_status: 'Mixed — please verify manually' }),
    ).toEqual({ label: 'MIXED', textColor: 'text-amber-400' })
  })

  it('returns UNKNOWN + amber when coverage_status is "Unknown"', () => {
    expect(getCoverageStatusUI({ is_active: false, coverage_status: 'Unknown' })).toEqual({
      label: 'UNKNOWN',
      textColor: 'text-amber-400',
    })
  })

  it('Mixed stays amber even when is_active=true (Mixed is "which plan?" ambiguity, not green)', () => {
    // Ensures Mixed is never rendered as green. coverage_status is authoritative.
    expect(
      getCoverageStatusUI({ is_active: true, coverage_status: 'Mixed — please verify manually' }),
    ).toEqual({ label: 'MIXED', textColor: 'text-amber-400' })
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
      label: 'MIXED',
      textColor: 'text-amber-400',
    })
    expect(getCoverageStatusUI({ is_active: false, coverage_status: 'unknown' })).toEqual({
      label: 'UNKNOWN',
      textColor: 'text-amber-400',
    })
  })
})
