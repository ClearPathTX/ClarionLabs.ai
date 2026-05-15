import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ShareAnalysisModal } from '../ShareAnalysisModal'
import type { AnalysisShareLink } from '../../../services/analysisShareApi'

// --- Mocks --------------------------------------------------------------

const listMock = vi.fn()
const createMock = vi.fn()
const revokeMock = vi.fn()

vi.mock('../../../services/analysisShareApi', () => ({
  default: {
    listShareLinksForMessage: (...args: unknown[]) => listMock(...args),
    createShareLink: (...args: unknown[]) => createMock(...args),
    revokeShareLink: (...args: unknown[]) => revokeMock(...args),
    getSharedAnalysis: vi.fn(),
  },
}))

// Stub the PDF renderer — keeps tests fast and free of jspdf-import flakes.
const renderPdfMock = vi.fn().mockResolvedValue(new Blob(['fake-pdf'], { type: 'application/pdf' }))
vi.mock('../pdfRenderer', async () => {
  const actual = await vi.importActual<typeof import('../pdfRenderer')>('../pdfRenderer')
  return {
    ...actual,
    renderMessagePdf: (...args: unknown[]) => renderPdfMock(...args),
  }
})

function makeLink(partial: Partial<AnalysisShareLink> = {}): AnalysisShareLink {
  return {
    id: 1,
    message_id: 100,
    conversation_id: 200,
    share_token: 'abcdef123456789',
    created_by_user_id: 1,
    created_at: new Date().toISOString(),
    expires_at: null,
    revoked_at: null,
    view_count: 0,
    last_viewed_at: null,
    ...partial,
  }
}

// --- Tests --------------------------------------------------------------

describe('ShareAnalysisModal', () => {
  beforeEach(() => {
    listMock.mockReset()
    createMock.mockReset()
    revokeMock.mockReset()
    renderPdfMock.mockClear()
  })

  it('returns null when isOpen=false', () => {
    const { container } = render(
      <ShareAnalysisModal
        isOpen={false}
        onClose={() => {}}
        messageId={1}
        message={{ conversationTitle: 'X', parts: [] }}
      />
    )
    expect(container.firstChild).toBeNull()
  })

  it('renders the PDF tab by default with all toggles checked', () => {
    render(
      <ShareAnalysisModal
        isOpen
        onClose={() => {}}
        messageId={1}
        message={{ conversationTitle: 'My analysis', parts: [] }}
      />
    )
    expect(screen.getByRole('dialog', { name: /share analysis/i })).toBeInTheDocument()
    // All three toggles default-checked
    const toggles = screen.getAllByRole('checkbox')
    expect(toggles).toHaveLength(3)
    toggles.forEach((t) => expect(t).toBeChecked())
  })

  it('clicking Download PDF triggers renderMessagePdf', async () => {
    const user = userEvent.setup()
    const blob = new Blob(['x'], { type: 'application/pdf' })
    renderPdfMock.mockResolvedValueOnce(blob)
    // Stub URL.createObjectURL — jsdom doesn't define it.
    const createUrl = vi.fn().mockReturnValue('blob:mock')
    const revokeUrl = vi.fn()
    Object.defineProperty(URL, 'createObjectURL', { value: createUrl, writable: true })
    Object.defineProperty(URL, 'revokeObjectURL', { value: revokeUrl, writable: true })

    render(
      <ShareAnalysisModal
        isOpen
        onClose={() => {}}
        messageId={42}
        message={{
          conversationTitle: 'Q1',
          parts: [{ kind: 'text', text: 'Body' }],
        }}
      />
    )

    await user.click(screen.getByTestId('share-download-pdf'))
    await waitFor(() => expect(renderPdfMock).toHaveBeenCalledTimes(1))
    expect(createUrl).toHaveBeenCalledWith(blob)
  })

  it('switching to the link tab fetches existing share links', async () => {
    const user = userEvent.setup()
    listMock.mockResolvedValueOnce([makeLink({ view_count: 3 })])
    render(
      <ShareAnalysisModal
        isOpen
        onClose={() => {}}
        messageId={42}
        message={{ conversationTitle: 'Q1', parts: [] }}
      />
    )
    await user.click(screen.getByRole('tab', { name: /get link/i }))
    await waitFor(() => expect(listMock).toHaveBeenCalledWith(42))
    expect(await screen.findByText(/3 views/i)).toBeInTheDocument()
  })

  it('Generate new link calls createShareLink and prepends it to the list', async () => {
    const user = userEvent.setup()
    const created = makeLink({ id: 99, share_token: 'new-token-xxxxx', view_count: 0 })
    createMock.mockResolvedValueOnce(created)

    render(
      <ShareAnalysisModal
        isOpen
        onClose={() => {}}
        messageId={42}
        message={{ conversationTitle: 'Q1', parts: [] }}
        initialTab="link"
        __testInitialLinks={[]}
      />
    )

    await user.click(screen.getByTestId('share-generate-link'))
    await waitFor(() => expect(createMock).toHaveBeenCalledWith(42, { expires_at: null }))
    // Token tail rendered (last 8 chars of 'new-token-xxxxx' is 'en-xxxxx')
    expect(await screen.findByText(/en-xxxxx/i)).toBeInTheDocument()
  })

  it('revoke calls revokeShareLink and the row appears revoked', async () => {
    const user = userEvent.setup()
    const link = makeLink({ id: 7, view_count: 1 })
    const revoked = { ...link, revoked_at: new Date().toISOString() }
    revokeMock.mockResolvedValueOnce(revoked)

    render(
      <ShareAnalysisModal
        isOpen
        onClose={() => {}}
        messageId={42}
        message={{ conversationTitle: 'Q1', parts: [] }}
        initialTab="link"
        __testInitialLinks={[link]}
      />
    )

    await user.click(screen.getByRole('button', { name: /revoke share link/i }))
    await waitFor(() => expect(revokeMock).toHaveBeenCalledWith(7))
    // Token tail still visible but row strikes through
    await waitFor(() =>
      expect(screen.getByText(/revoked/i)).toBeInTheDocument()
    )
  })

  it('shows an empty state when no links exist', async () => {
    render(
      <ShareAnalysisModal
        isOpen
        onClose={() => {}}
        messageId={42}
        message={{ conversationTitle: 'Q1', parts: [] }}
        initialTab="link"
        __testInitialLinks={[]}
      />
    )
    expect(await screen.findByText(/no share links yet/i)).toBeInTheDocument()
  })
})
