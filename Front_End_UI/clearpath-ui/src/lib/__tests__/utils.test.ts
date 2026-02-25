import { describe, it, expect } from 'vitest'
import {
  cn,
  formatNumber,
  formatCurrency,
  formatPercent,
  formatDuration,
  getROIBadgeVariant,
  getQualityBadgeVariant,
  getStatusBadgeVariant,
  getStatusColor,
} from '../utils'

// ---------------------------------------------------------------------------
// cn (className merge)
// ---------------------------------------------------------------------------
describe('cn', () => {
  it('merges multiple class strings', () => {
    expect(cn('foo', 'bar')).toBe('foo bar')
  })

  it('handles conditional classes', () => {
    expect(cn('base', false && 'hidden', 'extra')).toBe('base extra')
  })

  it('returns empty string for no inputs', () => {
    expect(cn()).toBe('')
  })
})

// ---------------------------------------------------------------------------
// formatNumber
// ---------------------------------------------------------------------------
describe('formatNumber', () => {
  it('formats integers with commas', () => {
    expect(formatNumber(1000)).toBe('1,000')
    expect(formatNumber(1234567)).toBe('1,234,567')
  })

  it('handles zero', () => {
    expect(formatNumber(0)).toBe('0')
  })

  it('handles decimals', () => {
    expect(formatNumber(1234.56)).toBe('1,234.56')
  })

  it('handles negative numbers', () => {
    expect(formatNumber(-500)).toBe('-500')
  })
})

// ---------------------------------------------------------------------------
// formatCurrency
// ---------------------------------------------------------------------------
describe('formatCurrency', () => {
  it('formats as USD', () => {
    expect(formatCurrency(1234.56)).toBe('$1,234.56')
  })

  it('handles zero', () => {
    expect(formatCurrency(0)).toBe('$0.00')
  })

  it('handles large amounts', () => {
    expect(formatCurrency(99999.99)).toBe('$99,999.99')
  })

  it('handles negative amounts', () => {
    expect(formatCurrency(-250)).toBe('-$250.00')
  })
})

// ---------------------------------------------------------------------------
// formatPercent
// ---------------------------------------------------------------------------
describe('formatPercent', () => {
  it('converts decimal to percentage', () => {
    expect(formatPercent(0.5)).toBe('50.00%')
  })

  it('handles zero', () => {
    expect(formatPercent(0)).toBe('0.00%')
  })

  it('handles values over 100%', () => {
    expect(formatPercent(1.5)).toBe('150.00%')
  })

  it('preserves two decimal places', () => {
    expect(formatPercent(0.3333)).toBe('33.33%')
  })
})

// ---------------------------------------------------------------------------
// formatDuration
// ---------------------------------------------------------------------------
describe('formatDuration', () => {
  it('formats seconds into minutes and seconds', () => {
    expect(formatDuration(90)).toBe('1m 30s')
  })

  it('handles zero', () => {
    expect(formatDuration(0)).toBe('0m 0s')
  })

  it('handles full minutes', () => {
    expect(formatDuration(120)).toBe('2m 0s')
  })

  it('handles less than a minute', () => {
    expect(formatDuration(45)).toBe('0m 45s')
  })

  it('handles fractional seconds', () => {
    expect(formatDuration(90.7)).toBe('1m 30s')
  })
})

// ---------------------------------------------------------------------------
// getROIBadgeVariant
// ---------------------------------------------------------------------------
describe('getROIBadgeVariant', () => {
  describe('vob type', () => {
    it('returns success for rate >= 0.5', () => {
      expect(getROIBadgeVariant(0.5, 'vob')).toBe('success')
      expect(getROIBadgeVariant(0.8, 'vob')).toBe('success')
    })

    it('returns warning for rate between 0.3 and 0.5', () => {
      expect(getROIBadgeVariant(0.3, 'vob')).toBe('warning')
      expect(getROIBadgeVariant(0.4, 'vob')).toBe('warning')
    })

    it('returns error for rate < 0.3', () => {
      expect(getROIBadgeVariant(0.1, 'vob')).toBe('error')
      expect(getROIBadgeVariant(0, 'vob')).toBe('error')
    })
  })

  describe('admission type', () => {
    it('returns success for rate >= 0.3', () => {
      expect(getROIBadgeVariant(0.3, 'admission')).toBe('success')
    })

    it('returns warning for rate between 0.15 and 0.3', () => {
      expect(getROIBadgeVariant(0.15, 'admission')).toBe('warning')
      expect(getROIBadgeVariant(0.2, 'admission')).toBe('warning')
    })

    it('returns error for rate < 0.15', () => {
      expect(getROIBadgeVariant(0.1, 'admission')).toBe('error')
    })
  })
})

// ---------------------------------------------------------------------------
// getQualityBadgeVariant
// ---------------------------------------------------------------------------
describe('getQualityBadgeVariant', () => {
  it('returns success for score >= 0.25', () => {
    expect(getQualityBadgeVariant(0.25)).toBe('success')
    expect(getQualityBadgeVariant(0.5)).toBe('success')
  })

  it('returns warning for score between 0.15 and 0.25', () => {
    expect(getQualityBadgeVariant(0.15)).toBe('warning')
    expect(getQualityBadgeVariant(0.2)).toBe('warning')
  })

  it('returns error for score < 0.15', () => {
    expect(getQualityBadgeVariant(0.1)).toBe('error')
    expect(getQualityBadgeVariant(0)).toBe('error')
  })
})

// ---------------------------------------------------------------------------
// getStatusBadgeVariant
// ---------------------------------------------------------------------------
describe('getStatusBadgeVariant', () => {
  it('returns default for null', () => {
    expect(getStatusBadgeVariant(null)).toBe('default')
  })

  it('returns default for "new"', () => {
    expect(getStatusBadgeVariant('new')).toBe('default')
    expect(getStatusBadgeVariant('New')).toBe('default')
  })

  it('returns warning for vob statuses', () => {
    expect(getStatusBadgeVariant('vob')).toBe('warning')
    expect(getStatusBadgeVariant('VOB Verified')).toBe('warning')
  })

  it('returns success for admitted statuses', () => {
    expect(getStatusBadgeVariant('admitted')).toBe('success')
    expect(getStatusBadgeVariant('Admit')).toBe('success')
  })

  it('returns error for lost/closed', () => {
    expect(getStatusBadgeVariant('lost')).toBe('error')
    expect(getStatusBadgeVariant('Closed')).toBe('error')
  })

  it('returns default for unknown statuses', () => {
    expect(getStatusBadgeVariant('other')).toBe('default')
  })
})

// ---------------------------------------------------------------------------
// getStatusColor
// ---------------------------------------------------------------------------
describe('getStatusColor', () => {
  it('returns gray for null', () => {
    expect(getStatusColor(null)).toBe('text-gray-400')
  })

  it('returns blue for new', () => {
    expect(getStatusColor('new')).toBe('text-blue-400')
  })

  it('returns purple for contact', () => {
    expect(getStatusColor('contact')).toBe('text-purple-400')
    expect(getStatusColor('Contacted')).toBe('text-purple-400')
  })

  it('returns yellow for vob', () => {
    expect(getStatusColor('vob')).toBe('text-yellow-400')
  })

  it('returns green for admitted', () => {
    expect(getStatusColor('admitted')).toBe('text-green-400')
  })

  it('returns red for lost', () => {
    expect(getStatusColor('lost')).toBe('text-red-400')
  })

  it('returns gray for unknown', () => {
    expect(getStatusColor('random')).toBe('text-gray-400')
  })
})
