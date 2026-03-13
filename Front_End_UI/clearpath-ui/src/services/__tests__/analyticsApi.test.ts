import { describe, it, expect, vi, beforeEach } from 'vitest'
import { analyticsApi } from '../analyticsApi'

describe('AnalyticsApiService', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  // -------------------------------------------------------------------------
  // exportCampaignsToCSV
  // -------------------------------------------------------------------------
  describe('exportCampaignsToCSV', () => {
    const campaigns = [
      {
        campaign_id: 1,
        campaign_name: 'Forward Recovery',
        status: 'Active',
        impressions: 10000,
        clicks: 500,
        ctr: 0.05,
        cost: 2500.5,
        conversions: 25,
        cost_per_conversion: 100.02,
        conversion_rate: 0.05,
        roas: 4.0,
      },
      {
        campaign_id: 2,
        campaign_name: 'Quest, Behavioral Health',
        status: 'Paused',
        impressions: 8000,
        clicks: 300,
        ctr: 0.0375,
        cost: 1800,
        conversions: 15,
        cost_per_conversion: 120,
        conversion_rate: 0.05,
        roas: 3.2,
      },
    ]

    /** Helper: intercept Blob to capture the CSV string content */
    function setupCsvCapture() {
      let capturedCsv = ''
      const OriginalBlob = globalThis.Blob

      globalThis.Blob = class extends OriginalBlob {
        constructor(parts: BlobPart[], options?: BlobPropertyBag) {
          super(parts, options)
          capturedCsv = parts[0] as string
        }
      } as typeof Blob

      window.URL.createObjectURL = vi.fn(() => 'blob:fake')
      window.URL.revokeObjectURL = vi.fn()
      vi.spyOn(document, 'createElement').mockReturnValue({
        href: '', download: '', click: vi.fn(),
      } as unknown as HTMLAnchorElement)

      return {
        getCsv: () => capturedCsv,
        restore: () => { globalThis.Blob = OriginalBlob },
      }
    }

    it('creates a CSV blob and triggers download', () => {
      const mockClick = vi.fn()
      const mockCreateObjectURL = vi.fn(() => 'blob:http://localhost/fake')
      const mockRevokeObjectURL = vi.fn()

      vi.spyOn(document, 'createElement').mockReturnValue({
        href: '',
        download: '',
        click: mockClick,
      } as unknown as HTMLAnchorElement)

      window.URL.createObjectURL = mockCreateObjectURL
      window.URL.revokeObjectURL = mockRevokeObjectURL

      analyticsApi.exportCampaignsToCSV(campaigns, 'test_export')

      expect(mockCreateObjectURL).toHaveBeenCalledWith(expect.any(Blob))
      expect(mockClick).toHaveBeenCalled()
      expect(mockRevokeObjectURL).toHaveBeenCalledWith('blob:http://localhost/fake')
    })

    it('generates correct CSV headers', () => {
      const { getCsv, restore } = setupCsvCapture()

      analyticsApi.exportCampaignsToCSV(campaigns)
      restore()

      const headerLine = getCsv().split('\n')[0]
      expect(headerLine).toContain('Campaign ID')
      expect(headerLine).toContain('Campaign Name')
      expect(headerLine).toContain('Status')
      expect(headerLine).toContain('Impressions')
      expect(headerLine).toContain('Clicks')
      expect(headerLine).toContain('CTR')
      expect(headerLine).toContain('Cost')
      expect(headerLine).toContain('Conversions')
      expect(headerLine).toContain('ROAS')
    })

    it('quotes campaign names to handle commas', () => {
      const { getCsv, restore } = setupCsvCapture()

      analyticsApi.exportCampaignsToCSV(campaigns)
      restore()

      expect(getCsv()).toContain('"Quest, Behavioral Health"')
    })

    it('uses the provided filename', () => {
      const mockAnchor = { href: '', download: '', click: vi.fn() }
      vi.spyOn(document, 'createElement').mockReturnValue(mockAnchor as unknown as HTMLAnchorElement)
      window.URL.createObjectURL = vi.fn(() => 'blob:fake')
      window.URL.revokeObjectURL = vi.fn()

      analyticsApi.exportCampaignsToCSV(campaigns, 'my_custom_filename')

      expect(mockAnchor.download).toBe('my_custom_filename.csv')
    })

    it('defaults filename to campaigns.csv', () => {
      const mockAnchor = { href: '', download: '', click: vi.fn() }
      vi.spyOn(document, 'createElement').mockReturnValue(mockAnchor as unknown as HTMLAnchorElement)
      window.URL.createObjectURL = vi.fn(() => 'blob:fake')
      window.URL.revokeObjectURL = vi.fn()

      analyticsApi.exportCampaignsToCSV(campaigns)

      expect(mockAnchor.download).toBe('campaigns.csv')
    })

    it('does nothing when campaigns array is empty', () => {
      const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
      const createSpy = vi.spyOn(document, 'createElement')

      analyticsApi.exportCampaignsToCSV([])

      expect(warnSpy).toHaveBeenCalledWith('No campaigns to export')
      expect(createSpy).not.toHaveBeenCalled()
    })

    it('includes correct number of data rows', () => {
      const { getCsv, restore } = setupCsvCapture()

      analyticsApi.exportCampaignsToCSV(campaigns)
      restore()

      const lines = getCsv().split('\n').filter(Boolean)
      // 1 header + 2 data rows
      expect(lines.length).toBe(3)
    })

    it('formats numeric values with correct precision', () => {
      const { getCsv, restore } = setupCsvCapture()

      analyticsApi.exportCampaignsToCSV(campaigns)
      restore()

      const firstDataRow = getCsv().split('\n')[1]
      // CTR should have 4 decimals: 0.0500
      expect(firstDataRow).toContain('0.0500')
      // Cost should have 2 decimals: 2500.50
      expect(firstDataRow).toContain('2500.50')
      // ROAS should have 2 decimals: 4.00
      expect(firstDataRow).toContain('4.00')
    })
  })
})
