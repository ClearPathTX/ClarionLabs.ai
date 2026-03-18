import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { GoogleAdsGenerator } from '../GoogleAdsGenerator'
import { mockFetchResponse } from '../../test/mocks'

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return { ...actual, useNavigate: () => vi.fn() }
})

vi.mock('../../components/ProfileButton', () => ({
  ProfileButton: () => <div data-testid="profile-button">Profile</div>,
}))

// ── CSV download spy helpers ──────────────────────────────────────────────────

let downloadedFilename = ''
let capturedCsvContent = ''

function setupDownloadSpies() {
  // Intercept Blob constructor to capture the raw CSV string before it's wrapped
  const OriginalBlob = globalThis.Blob
  globalThis.Blob = class extends OriginalBlob {
    constructor(parts?: BlobPart[], options?: BlobPropertyBag) {
      super(parts, options)
      capturedCsvContent = (parts ?? []).join('')
    }
  } as typeof Blob

  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock')
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})

  // Intercept document.createElement('a') to capture the downloaded filename
  const realCreateElement = document.createElement.bind(document)
  vi.spyOn(document, 'createElement').mockImplementation((tag: string) => {
    if (tag === 'a') {
      const anchor = realCreateElement('a') as HTMLAnchorElement
      Object.defineProperty(anchor, 'click', {
        value: vi.fn().mockImplementation(() => {
          downloadedFilename = anchor.download
        }),
      })
      return anchor
    }
    return realCreateElement(tag)
  })
}

function getCsvContent(): string {
  return capturedCsvContent
}

// ── Render helper ─────────────────────────────────────────────────────────────

const renderComponent = () =>
  render(
    <MemoryRouter>
      <GoogleAdsGenerator />
    </MemoryRouter>
  )

// ── Tests ─────────────────────────────────────────────────────────────────────

describe('GoogleAdsGenerator — CSV export', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    downloadedFilename = ''
    capturedCsvContent = ''
    setupDownloadSpies()
  })

  // ── Headlines ──────────────────────────────────────────────────────────────

  describe('Headlines tab', () => {
    it('downloads a CSV with correct headers and data after generation', async () => {
      const user = userEvent.setup()

      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({
          headlines: [
            { text: 'Get Help Today', charCount: 14 },
            { text: 'Recovery Starts Here', charCount: 20 },
            { text: 'Call Now, Feel Better', charCount: 21 },
          ],
        })
      )

      renderComponent()

      await user.type(screen.getByPlaceholderText('e.g., Forward Recovery'), 'Forward Recovery')
      await user.type(screen.getByPlaceholderText('https://forwardrecovery.com'), 'https://forwardrecovery.com')
      await user.click(screen.getByRole('button', { name: /generate headlines/i }))

      await waitFor(() => expect(screen.getByText('Get Help Today')).toBeInTheDocument())

      await user.click(screen.getByRole('button', { name: /download/i }))

      const csv = getCsvContent()
      const lines = csv.split('\n')

      expect(lines[0]).toBe('"Headline","Char Count"')
      expect(lines[1]).toBe('"Get Help Today","14"')
      expect(lines[2]).toBe('"Recovery Starts Here","20"')
      expect(lines[3]).toBe('"Call Now, Feel Better","21"')
      expect(downloadedFilename).toBe('Forward_Recovery_headlines.csv')
    })

    it('does not trigger download when no headlines exist', () => {
      renderComponent()

      // Download button should not be visible before generation
      expect(screen.queryByRole('button', { name: /download/i })).not.toBeInTheDocument()
      expect(URL.createObjectURL).not.toHaveBeenCalled()
    })
  })

  // ── Descriptions ──────────────────────────────────────────────────────────

  describe('Descriptions tab', () => {
    it('downloads a CSV with correct headers and data after generation', async () => {
      const user = userEvent.setup()

      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({
          descriptions: [
            { text: 'Compassionate care for lasting recovery — call our team today.', charCount: 63 },
            { text: 'Evidence-based treatment that transforms lives. Take the first step.', charCount: 69 },
          ],
        })
      )

      renderComponent()

      // Switch to Descriptions tab
      await user.click(screen.getByRole('button', { name: /descriptions/i }))

      await user.type(screen.getByPlaceholderText('e.g., Forward Recovery'), 'Wellness Haven')
      await user.click(screen.getByRole('button', { name: /generate descriptions/i }))

      await waitFor(() =>
        expect(screen.getByText(/compassionate care/i)).toBeInTheDocument()
      )

      await user.click(screen.getByRole('button', { name: /download/i }))

      const csv = getCsvContent()
      const lines = csv.split('\n')

      expect(lines[0]).toBe('"Description","Char Count"')
      expect(lines[1]).toContain('Compassionate care')
      expect(lines[1]).toContain('"63"')
      expect(downloadedFilename).toBe('Wellness_Haven_descriptions.csv')
    })
  })

  // ── Sitelinks ──────────────────────────────────────────────────────────────

  describe('Sitelinks tab', () => {
    it('downloads a CSV with correct headers and data after generation', async () => {
      const user = userEvent.setup()

      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({
          sitelinks: [
            {
              title: 'About Us',
              description1: 'Learn about our mission',
              description2: 'Dedicated to your recovery',
              url: 'https://example.com/about',
            },
            {
              title: 'Contact Us',
              description1: 'Reach our admissions team',
              description2: 'Available 24/7 for you',
              url: 'https://example.com/contact',
            },
          ],
        })
      )

      renderComponent()

      // Switch to Sitelinks tab
      await user.click(screen.getByRole('button', { name: /sitelinks/i }))

      await user.type(screen.getByPlaceholderText('e.g., Forward Recovery'), 'Spark Recovery')
      await user.type(screen.getByPlaceholderText('https://forwardrecovery.com'), 'https://sparkrecovery.com')
      await user.click(screen.getByRole('button', { name: /generate sitelinks/i }))

      await waitFor(() => expect(screen.getByText('About Us')).toBeInTheDocument())

      await user.click(screen.getByRole('button', { name: /download/i }))

      const csv = getCsvContent()
      const lines = csv.split('\n')

      expect(lines[0]).toBe('"Sitelink Text","Description Line 1","Description Line 2","Final URL"')
      expect(lines[1]).toBe('"About Us","Learn about our mission","Dedicated to your recovery","https://example.com/about"')
      expect(lines[2]).toBe('"Contact Us","Reach our admissions team","Available 24/7 for you","https://example.com/contact"')
      expect(downloadedFilename).toBe('Spark_Recovery_sitelinks.csv')
    })
  })

  // ── CSV escaping ───────────────────────────────────────────────────────────

  describe('CSV escaping', () => {
    it('escapes double-quotes inside cell values', async () => {
      const user = userEvent.setup()

      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({
          headlines: [
            { text: 'Say "Yes" to Recovery', charCount: 21 },
          ],
        })
      )

      renderComponent()

      await user.type(screen.getByPlaceholderText('e.g., Forward Recovery'), 'Test Facility')
      await user.type(screen.getByPlaceholderText('https://forwardrecovery.com'), 'https://test.com')
      await user.click(screen.getByRole('button', { name: /generate headlines/i }))

      await waitFor(() => expect(screen.getByText(/Say "Yes" to Recovery/i)).toBeInTheDocument())

      await user.click(screen.getByRole('button', { name: /download/i }))

      const csv = getCsvContent()
      const lines = csv.split('\n')

      // Double-quotes inside a value must be escaped as ""
      expect(lines[1]).toBe('"Say ""Yes"" to Recovery","21"')
    })

    it('handles commas inside cell values without breaking columns', async () => {
      const user = userEvent.setup()

      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({
          headlines: [
            { text: 'Call, Text, or Chat Now', charCount: 22 },
          ],
        })
      )

      renderComponent()

      await user.type(screen.getByPlaceholderText('e.g., Forward Recovery'), 'Test Facility')
      await user.type(screen.getByPlaceholderText('https://forwardrecovery.com'), 'https://test.com')
      await user.click(screen.getByRole('button', { name: /generate headlines/i }))

      await waitFor(() => expect(screen.getByText(/Call, Text, or Chat Now/i)).toBeInTheDocument())

      await user.click(screen.getByRole('button', { name: /download/i }))

      const csv = getCsvContent()
      const lines = csv.split('\n')

      // Value with commas must be quoted — still only 2 columns when parsed
      expect(lines[1]).toBe('"Call, Text, or Chat Now","22"')
    })
  })
})
