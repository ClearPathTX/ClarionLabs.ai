import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { WhatChangedCTA } from '../WhatChangedCTA'
import type { User } from '../../../services/authApi'

// Capture navigations without mounting a Routes tree. Mirrors the
// AskClarionButton + AnomaliesSection test pattern.
const navigateMock = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return {
    ...actual,
    useNavigate: () => navigateMock,
  }
})

// Mock authApi so the component's internal `/auth/me` fetch and
// localStorage read don't hit real services. Both methods are mocked
// even when we pass a `user` prop, so accidental new dependencies show
// up as call-count assertions failing.
const getCurrentUserMock = vi.fn()
const getUserMock = vi.fn()
vi.mock('../../../services/authApi', () => ({
  authApi: {
    getCurrentUser: (...args: unknown[]) => getCurrentUserMock(...args),
    getUser: (...args: unknown[]) => getUserMock(...args),
  },
}))

function renderWithRouter(ui: React.ReactNode) {
  return render(<MemoryRouter>{ui}</MemoryRouter>)
}

function makeUser(partial: Partial<User> = {}): User {
  return {
    id: 1,
    email: 'kevin@clearpathtx.com',
    full_name: 'Kevin',
    is_active: true,
    last_login: null,
    ...partial,
  }
}

const REFERENCE_NOW = new Date('2026-05-05T12:00:00Z').getTime()

describe('WhatChangedCTA', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    getCurrentUserMock.mockReset()
    getUserMock.mockReset()
    getUserMock.mockReturnValue(null)
    getCurrentUserMock.mockResolvedValue(makeUser())
  })

  it('renders the CTA when last_login is older than 1 hour', () => {
    // last_login = 3 hours before "now" — well outside the suppress threshold
    const user = makeUser({
      last_login: new Date(REFERENCE_NOW - 3 * 60 * 60 * 1000).toISOString(),
    })
    renderWithRouter(<WhatChangedCTA user={user} now={REFERENCE_NOW} />)
    expect(screen.getByTestId('what-changed-section')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /what changed since you were last here/i })
    ).toBeInTheDocument()
  })

  it('returns null when last_login is within the 1-hour suppress threshold', () => {
    const user = makeUser({
      last_login: new Date(REFERENCE_NOW - 30 * 60 * 1000).toISOString(),
    })
    const { container } = renderWithRouter(
      <WhatChangedCTA user={user} now={REFERENCE_NOW} />
    )
    expect(container.firstChild).toBeNull()
    expect(screen.queryByTestId('what-changed-section')).not.toBeInTheDocument()
  })

  it('falls back to a 7-day window when last_login is missing', async () => {
    const user = makeUser({ last_login: null })
    renderWithRouter(<WhatChangedCTA user={user} now={REFERENCE_NOW} />)
    const btn = screen.getByRole('button', {
      name: /what changed since you were last here/i,
    })
    const ureal = userEvent.setup()
    await ureal.click(btn)
    expect(navigateMock).toHaveBeenCalledTimes(1)
    const url = String(navigateMock.mock.calls[0][0])
    // 7 days before REFERENCE_NOW (2026-05-05T12:00:00Z) is 2026-04-28T12:00:00Z
    expect(url).toContain('change_window_start=2026-04-28T12')
    expect(url).toContain('change_window_end=2026-05-05T12')
  })

  it('passes last_login as the start ISO when present', async () => {
    const lastLoginIso = '2026-05-01T08:30:00.000Z'
    const user = makeUser({ last_login: lastLoginIso })
    renderWithRouter(<WhatChangedCTA user={user} now={REFERENCE_NOW} />)
    const btn = screen.getByRole('button', {
      name: /what changed since you were last here/i,
    })
    const ureal = userEvent.setup()
    await ureal.click(btn)
    const url = String(navigateMock.mock.calls[0][0])
    expect(url).toContain(`change_window_start=${encodeURIComponent(lastLoginIso)}`)
    expect(url).toContain('change_window_end=2026-05-05T12')
  })

  it('seeds the canonical "since I was last here" prompt', async () => {
    const user = makeUser({
      last_login: new Date(REFERENCE_NOW - 24 * 60 * 60 * 1000).toISOString(),
    })
    renderWithRouter(<WhatChangedCTA user={user} now={REFERENCE_NOW} />)
    const ureal = userEvent.setup()
    await ureal.click(
      screen.getByRole('button', {
        name: /what changed since you were last here/i,
      })
    )
    const url = String(navigateMock.mock.calls[0][0])
    // URLSearchParams encodes spaces as '+'; the seed phrase should ride in
    // the `q=` param verbatim (modulo URL encoding).
    expect(url).toContain('q=What+changed+in+my+account+since+I+was+last+here')
  })

  it('routes to /saas/analyst when analystPath override is provided', async () => {
    const user = makeUser({
      last_login: new Date(REFERENCE_NOW - 24 * 60 * 60 * 1000).toISOString(),
    })
    renderWithRouter(
      <WhatChangedCTA
        user={user}
        now={REFERENCE_NOW}
        analystPath="/saas/analyst"
      />
    )
    const ureal = userEvent.setup()
    await ureal.click(
      screen.getByRole('button', {
        name: /what changed since you were last here/i,
      })
    )
    expect(String(navigateMock.mock.calls[0][0])).toMatch(/^\/saas\/analyst\?/)
  })

  it('renders the rail-mode icon button when collapsed', () => {
    const user = makeUser({
      last_login: new Date(REFERENCE_NOW - 24 * 60 * 60 * 1000).toISOString(),
    })
    const onExpand = vi.fn()
    renderWithRouter(
      <WhatChangedCTA
        user={user}
        now={REFERENCE_NOW}
        collapsed
        onExpand={onExpand}
      />
    )
    const rail = screen.getByTestId('what-changed-rail')
    expect(rail).toBeInTheDocument()
    // Section card should NOT render in collapsed mode.
    expect(screen.queryByTestId('what-changed-section')).not.toBeInTheDocument()
  })

  it('rail-mode click lifts the sidebar via onExpand', async () => {
    const user = makeUser({
      last_login: new Date(REFERENCE_NOW - 24 * 60 * 60 * 1000).toISOString(),
    })
    const onExpand = vi.fn()
    renderWithRouter(
      <WhatChangedCTA
        user={user}
        now={REFERENCE_NOW}
        collapsed
        onExpand={onExpand}
      />
    )
    const ureal = userEvent.setup()
    await ureal.click(screen.getByTestId('what-changed-rail'))
    expect(onExpand).toHaveBeenCalledTimes(1)
  })

  it('fetches the user via authApi.getCurrentUser when no user prop is supplied', async () => {
    getCurrentUserMock.mockResolvedValueOnce(
      makeUser({
        last_login: new Date(REFERENCE_NOW - 12 * 60 * 60 * 1000).toISOString(),
      })
    )
    renderWithRouter(<WhatChangedCTA now={REFERENCE_NOW} />)
    await waitFor(() => {
      expect(
        screen.getByRole('button', {
          name: /what changed since you were last here/i,
        })
      ).toBeInTheDocument()
    })
    expect(getCurrentUserMock).toHaveBeenCalledTimes(1)
  })
})
