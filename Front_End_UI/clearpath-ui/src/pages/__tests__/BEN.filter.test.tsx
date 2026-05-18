import { describe, it, expect } from 'vitest'
import { filterBehavioralHealthBenefits } from '../BEN'

// Loosely-typed fixture builder — we only exercise the fields the filter reads.
const b = (partial: Record<string, unknown>) => partial as never

describe('filterBehavioralHealthBenefits', () => {
  it('includes MH-STC benefits even when neither name nor service_types contains "substance"', () => {
    // Regression for the BCBS IL / BlueCard case — 271 came back with MH-tagged OON
    // benefits that the old narrower filter dropped, producing "No OON benefits found".
    const benefits = [
      b({ service_type_codes: ['MH'], service_types: ['Mental Health'], name: 'Co-Payment', is_in_network: false }),
      b({ service_type_codes: ['MH'], service_types: ['Mental Health'], name: 'Co-Payment', is_in_network: true }),
    ]
    const result = filterBehavioralHealthBenefits(benefits, [])
    expect(result).toHaveLength(2)
  })

  it('prefers service_codes_used when the strict intersect returns results', () => {
    const benefits = [
      b({ service_type_codes: ['MH'], name: 'Co-Payment' }),               // matches requested ['MH']
      b({ service_type_codes: ['98'], name: 'Professional visit' }),        // does not match requested
      b({ service_type_codes: ['AI'], name: 'Substance Abuse' }),           // in BEHAVIORAL_HEALTH_STCS but NOT requested
    ]
    const result = filterBehavioralHealthBenefits(benefits, ['MH'])
    expect(result).toHaveLength(1)
    expect(result[0].service_type_codes).toEqual(['MH'])
  })

  it('falls back to keyword/STC allowlist when service_codes_used is set but strict intersect is empty', () => {
    // Regression for the "Active but no benefits" trap. Facility configured for
    // ["MH"] only, payer returned BH benefits tagged ["AI"]/["AK"] — strict
    // intersect was empty, so the detail page showed "Coverage Status Unknown"
    // even though the response contained usable substance-abuse coverage.
    const benefits = [
      b({ service_type_codes: ['98'], name: 'Professional visit' }),       // no BH signal
      b({ service_type_codes: ['AI'], name: 'Substance Abuse' }),          // BEHAVIORAL_HEALTH_STCS hit
      b({ service_type_codes: ['AK'], service_types: ['Substance Abuse'] }), // keyword hit
    ]
    const result = filterBehavioralHealthBenefits(benefits, ['MH'])
    expect(result).toHaveLength(2)
    expect(result.map(r => r.service_type_codes?.[0])).toEqual(['AI', 'AK'])
  })

  it('falls back to STC allowlist when no service_codes_used and no keyword match', () => {
    const benefits = [
      b({ service_type_codes: ['AJ'], service_types: ['Alcoholism'], name: 'Co-Insurance' }),     // AJ in allowlist
      b({ service_type_codes: ['30'], service_types: ['Health Benefit Plan Coverage'], name: 'Active Coverage' }), // nothing matches
    ]
    const result = filterBehavioralHealthBenefits(benefits, [])
    expect(result).toHaveLength(1)
    expect(result[0].service_type_codes).toEqual(['AJ'])
  })

  it('matches on keyword in service_types (e.g. "Mental Health")', () => {
    const benefits = [
      b({ service_type_codes: ['X1'], service_types: ['Mental Health'] }),
      b({ service_type_codes: ['X2'], service_types: ['Dental'] }),
    ]
    const result = filterBehavioralHealthBenefits(benefits, [])
    expect(result).toHaveLength(1)
    expect(result[0].service_type_codes).toEqual(['X1'])
  })

  it('matches on keyword in name (e.g. "detox", "rehab")', () => {
    const benefits = [
      b({ name: 'Inpatient Rehab', service_type_codes: ['X1'] }),
      b({ name: 'Medical Detox', service_type_codes: ['X2'] }),
      b({ name: 'Dental Cleaning', service_type_codes: ['X3'] }),
    ]
    const result = filterBehavioralHealthBenefits(benefits, [])
    expect(result).toHaveLength(2)
  })

  it('returns empty array when benefits is undefined', () => {
    expect(filterBehavioralHealthBenefits(undefined, [])).toEqual([])
    expect(filterBehavioralHealthBenefits(undefined, ['MH'])).toEqual([])
  })

  it('returns empty array when no benefit matches the filter', () => {
    const benefits = [
      b({ service_type_codes: ['98'], service_types: ['Dental'], name: 'Cleaning' }),
    ]
    expect(filterBehavioralHealthBenefits(benefits, [])).toEqual([])
  })
})
