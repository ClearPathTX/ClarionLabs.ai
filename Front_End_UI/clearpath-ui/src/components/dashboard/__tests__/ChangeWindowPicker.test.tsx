import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { ChangeWindowPicker } from '../ChangeWindowPicker'

// Capture navigations without spinning up a Routes tree. Mirrors
// AskClarionButton.test.tsx.
const navigateMock = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return {
    ...actual,
    useNavigate: () => navigateMock,
  }
})

function renderWithRouter(ui: React.ReactNode) {
  return render(<MemoryRouter>{ui}</MemoryRouter>)
}

describe('ChangeWindowPicker', () => {
  beforeEach(() => {
    navigateMock.mockClear()
  })

  it('renders the title and the helper copy', () => {
    renderWithRouter(<ChangeWindowPicker />)
    expect(screen.getByText('Compare two time periods')).toBeInTheDocument()
    expect(
      screen.getByText(/pick any two dates and clarion will diff your account/i)
    ).toBeInTheDocument()
  })

  it('Compare button is disabled until both dates are filled', () => {
    renderWithRouter(<ChangeWindowPicker />)
    expect(
      screen.getByTestId('change-window-submit-disabled')
    ).toBeInTheDocument()
  })

  it('shows an inline error when end date is on or before start date', async () => {
    const ureal = userEvent.setup()
    renderWithRouter(<ChangeWindowPicker />)
    const startInput = screen.getByTestId('change-window-start') as HTMLInputElement
    const endInput = screen.getByTestId('change-window-end') as HTMLInputElement
    await ureal.type(startInput, '2026-04-15')
    await ureal.type(endInput, '2026-04-10')
    expect(screen.getByTestId('change-window-error')).toHaveTextContent(
      /end date must be after start date/i
    )
    expect(
      screen.getByTestId('change-window-submit-disabled')
    ).toBeInTheDocument()
  })

  it('enables the Compare button once both dates are valid', async () => {
    const ureal = userEvent.setup()
    renderWithRouter(<ChangeWindowPicker />)
    const startInput = screen.getByTestId('change-window-start') as HTMLInputElement
    const endInput = screen.getByTestId('change-window-end') as HTMLInputElement
    await ureal.type(startInput, '2026-04-01')
    await ureal.type(endInput, '2026-05-01')
    // The disabled stub disappears; the AskClarionButton renders in its place.
    expect(
      screen.queryByTestId('change-window-submit-disabled')
    ).not.toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /compare these two dates with clarion/i })
    ).toBeInTheDocument()
  })

  it('on Compare click, ships ISO strings with T00 / T23 boundary times', async () => {
    const ureal = userEvent.setup()
    renderWithRouter(<ChangeWindowPicker />)
    await ureal.type(screen.getByTestId('change-window-start'), '2026-04-01')
    await ureal.type(screen.getByTestId('change-window-end'), '2026-05-01')
    await ureal.click(
      screen.getByRole('button', { name: /compare these two dates with clarion/i })
    )
    expect(navigateMock).toHaveBeenCalledTimes(1)
    const url = String(navigateMock.mock.calls[0][0])
    expect(url).toContain(
      `change_window_start=${encodeURIComponent('2026-04-01T00:00:00Z')}`
    )
    expect(url).toContain(
      `change_window_end=${encodeURIComponent('2026-05-01T23:59:59Z')}`
    )
  })

  it('seeds the prompt with friendly date formatting', async () => {
    const ureal = userEvent.setup()
    renderWithRouter(<ChangeWindowPicker />)
    await ureal.type(screen.getByTestId('change-window-start'), '2026-04-01')
    await ureal.type(screen.getByTestId('change-window-end'), '2026-05-01')
    await ureal.click(
      screen.getByRole('button', { name: /compare these two dates with clarion/i })
    )
    const url = String(navigateMock.mock.calls[0][0])
    // URLSearchParams encodes the seed in `q=...`. Spaces -> '+', commas
    // are percent-encoded. We just spot-check the human-readable months.
    expect(url).toMatch(/q=What\+changed\+between\+Apr\+1/)
    expect(url).toMatch(/and\+May\+1/)
  })

  it('routes through analystPath override (SaaS surface)', async () => {
    const ureal = userEvent.setup()
    renderWithRouter(<ChangeWindowPicker analystPath="/saas/analyst" />)
    await ureal.type(screen.getByTestId('change-window-start'), '2026-04-01')
    await ureal.type(screen.getByTestId('change-window-end'), '2026-05-01')
    await ureal.click(
      screen.getByRole('button', { name: /compare these two dates with clarion/i })
    )
    expect(String(navigateMock.mock.calls[0][0])).toMatch(/^\/saas\/analyst\?/)
  })
})
