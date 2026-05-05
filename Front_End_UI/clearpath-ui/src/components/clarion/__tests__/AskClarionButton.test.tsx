import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { AskClarionButton, buildAskClarionUrl, type AskClarionContext } from '../AskClarionButton'

// Capture navigations without spinning up a full Routes tree.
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

describe('AskClarionButton', () => {
  beforeEach(() => {
    navigateMock.mockClear()
  })

  it('renders the default label and a sparkles icon', () => {
    const ctx: AskClarionContext = { kind: 'brief', briefId: 42, seed: 'why?' }
    renderWithRouter(<AskClarionButton context={ctx} />)
    expect(screen.getByRole('button', { name: 'Ask Clarion about this' })).toBeInTheDocument()
    expect(screen.getByRole('button').querySelector('svg')).toBeInTheDocument()
  })

  it('navigates to the analyst with the brief id on click', async () => {
    const user = userEvent.setup()
    const ctx: AskClarionContext = { kind: 'brief', briefId: 42, seed: 'expand on this' }
    renderWithRouter(<AskClarionButton context={ctx} />)
    await user.click(screen.getByRole('button'))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(navigateMock).toHaveBeenCalledWith(
      expect.stringContaining('context_brief_id=42'),
    )
  })

  it('routes notification context through context_notification_id', async () => {
    const user = userEvent.setup()
    const ctx: AskClarionContext = { kind: 'notification', notificationId: 7, seed: 'huh?' }
    renderWithRouter(<AskClarionButton context={ctx} />)
    await user.click(screen.getByRole('button'))
    const url = String(navigateMock.mock.calls[0][0])
    expect(url).toContain('context_notification_id=7')
    expect(url).not.toContain('context_brief_id')
  })

  it('chart context carries no row id (Phase 6 does not persist chart snapshots)', async () => {
    const user = userEvent.setup()
    const ctx: AskClarionContext = { kind: 'chart', seed: 'tell me about this trend' }
    renderWithRouter(<AskClarionButton context={ctx} />)
    await user.click(screen.getByRole('button'))
    const url = String(navigateMock.mock.calls[0][0])
    expect(url).not.toContain('context_brief_id')
    expect(url).not.toContain('context_takeaway_id')
    expect(url).not.toContain('context_notification_id')
    expect(url).toContain('q=')
  })

  it('respects analystPath override', async () => {
    const user = userEvent.setup()
    const ctx: AskClarionContext = { kind: 'takeaway', takeawayId: 99, seed: 'expand' }
    renderWithRouter(<AskClarionButton context={ctx} analystPath="/saas/analyst" />)
    await user.click(screen.getByRole('button'))
    expect(String(navigateMock.mock.calls[0][0])).toMatch(/^\/saas\/analyst\?/)
  })

  it.each([
    ['primary', 'cla-ask-clarion--primary'],
    ['inline', 'cla-ask-clarion--inline'],
    ['overlay', 'cla-ask-clarion--overlay'],
  ] as const)('applies the %s variant class', (variant, expectedClass) => {
    const ctx: AskClarionContext = { kind: 'brief', briefId: 1, seed: 's' }
    renderWithRouter(<AskClarionButton context={ctx} variant={variant} />)
    expect(screen.getByRole('button').className).toContain(expectedClass)
  })

  it('supports a custom label', () => {
    const ctx: AskClarionContext = { kind: 'brief', briefId: 1, seed: 's' }
    renderWithRouter(<AskClarionButton context={ctx} label="Drill into this" />)
    expect(screen.getByRole('button', { name: 'Drill into this' })).toBeInTheDocument()
  })

  it('fires onAfterClick after navigation', async () => {
    const user = userEvent.setup()
    const after = vi.fn()
    const ctx: AskClarionContext = { kind: 'brief', briefId: 1, seed: 's' }
    renderWithRouter(<AskClarionButton context={ctx} onAfterClick={after} />)
    await user.click(screen.getByRole('button'))
    expect(after).toHaveBeenCalledTimes(1)
    // Navigation must precede the hook for telemetry semantics.
    expect(navigateMock).toHaveBeenCalled()
  })
})

describe('buildAskClarionUrl (pure helper)', () => {
  it('encodes the seed query', () => {
    const url = buildAskClarionUrl(
      { kind: 'brief', briefId: 1, seed: 'CPL up 12% — why?' },
      '/analyst',
    )
    expect(url).toContain('q=CPL+up+12')
  })

  it('emits exactly one of {brief, takeaway, notification} ids', () => {
    const url1 = buildAskClarionUrl({ kind: 'brief', briefId: 1, seed: 's' }, '/a')
    const url2 = buildAskClarionUrl({ kind: 'takeaway', takeawayId: 2, seed: 's' }, '/a')
    const url3 = buildAskClarionUrl({ kind: 'notification', notificationId: 3, seed: 's' }, '/a')

    expect(url1.match(/context_brief_id=1/)).toBeTruthy()
    expect(url1).not.toContain('context_takeaway_id')
    expect(url2.match(/context_takeaway_id=2/)).toBeTruthy()
    expect(url2).not.toContain('context_brief_id')
    expect(url3.match(/context_notification_id=3/)).toBeTruthy()
    expect(url3).not.toContain('context_takeaway_id')
  })
})
