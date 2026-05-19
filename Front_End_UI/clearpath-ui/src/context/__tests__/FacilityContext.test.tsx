/**
 * Tests for FacilityContext (Epic 12 Phase 1.4).
 *
 * Covers:
 *  - Initial fetch of /auth/facilities on mount.
 *  - localStorage hydration of currentFacilityId.
 *  - Reconciliation: keep stored ID if still valid, fall back to default,
 *    then first entry.
 *  - setCurrentFacility persists to localStorage and updates context value.
 *  - Skips fetch when unauthenticated.
 *  - Empty list (user with no facility access) — provider doesn't crash.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { FacilityProvider, useCurrentFacility } from '../FacilityContext'
import { __resetCurrentFacilityForTests } from '../../services/currentFacility'

// Mock the authApi to control authentication state.
vi.mock('../../services/authApi', () => ({
  authApi: {
    isAuthenticated: vi.fn(() => true),
  },
}))

// Spy on global fetch (apiFetch wraps fetch).
const mockFetch = vi.fn()
const ORIGINAL_FETCH = globalThis.fetch

function Consumer() {
  const { currentFacility, availableFacilities, isOrgAdmin, isLoaded, setCurrentFacility } =
    useCurrentFacility()
  return (
    <div>
      <span data-testid="loaded">{isLoaded ? 'yes' : 'no'}</span>
      <span data-testid="current">{currentFacility?.id ?? 'none'}</span>
      <span data-testid="available-count">{availableFacilities.length}</span>
      <span data-testid="is-org-admin">{isOrgAdmin ? 'yes' : 'no'}</span>
      <button onClick={() => setCurrentFacility('facility-b')}>Switch</button>
      <button onClick={() => setCurrentFacility(null)}>Clear</button>
    </div>
  )
}

function mockResponse(body: unknown, ok = true) {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 403,
    json: () => Promise.resolve(body),
  } as Response)
}

describe('FacilityContext', () => {
  beforeEach(() => {
    localStorage.clear()
    __resetCurrentFacilityForTests()
    mockFetch.mockReset()
    globalThis.fetch = mockFetch as unknown as typeof fetch
  })

  afterEach(() => {
    globalThis.fetch = ORIGINAL_FETCH
  })

  it('fetches /auth/facilities on mount and auto-selects the default', async () => {
    mockFetch.mockReturnValueOnce(
      mockResponse({
        facilities: [
          { id: 'facility-a', name: 'A', slug: 'a', role: 'admin', is_default: true },
          { id: 'facility-b', name: 'B', slug: 'b', role: 'editor', is_default: false },
        ],
        is_org_admin: false,
        default_facility_id: 'facility-a',
      }),
    )

    render(
      <FacilityProvider>
        <Consumer />
      </FacilityProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('loaded').textContent).toBe('yes'))
    expect(screen.getByTestId('current').textContent).toBe('facility-a')
    expect(screen.getByTestId('available-count').textContent).toBe('2')
    expect(screen.getByTestId('is-org-admin').textContent).toBe('no')
    expect(localStorage.getItem('currentFacilityId')).toBe('facility-a')
  })

  it('keeps the stored facility selection if it is still valid', async () => {
    localStorage.setItem('currentFacilityId', 'facility-b')
    mockFetch.mockReturnValueOnce(
      mockResponse({
        facilities: [
          { id: 'facility-a', name: 'A', slug: 'a', role: 'admin', is_default: true },
          { id: 'facility-b', name: 'B', slug: 'b', role: 'editor', is_default: false },
        ],
        is_org_admin: false,
        default_facility_id: 'facility-a',
      }),
    )

    render(
      <FacilityProvider>
        <Consumer />
      </FacilityProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('loaded').textContent).toBe('yes'))
    expect(screen.getByTestId('current').textContent).toBe('facility-b')
  })

  it('falls back to default when stored selection is no longer valid', async () => {
    localStorage.setItem('currentFacilityId', 'long-gone-facility')
    mockFetch.mockReturnValueOnce(
      mockResponse({
        facilities: [
          { id: 'facility-a', name: 'A', slug: 'a', role: 'admin', is_default: true },
        ],
        is_org_admin: true,
        default_facility_id: 'facility-a',
      }),
    )

    render(
      <FacilityProvider>
        <Consumer />
      </FacilityProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('loaded').textContent).toBe('yes'))
    expect(screen.getByTestId('current').textContent).toBe('facility-a')
    expect(screen.getByTestId('is-org-admin').textContent).toBe('yes')
    expect(localStorage.getItem('currentFacilityId')).toBe('facility-a')
  })

  it('setCurrentFacility persists to localStorage and updates the context', async () => {
    mockFetch.mockReturnValueOnce(
      mockResponse({
        facilities: [
          { id: 'facility-a', name: 'A', slug: 'a', role: 'admin', is_default: true },
          { id: 'facility-b', name: 'B', slug: 'b', role: 'editor', is_default: false },
        ],
        is_org_admin: false,
        default_facility_id: 'facility-a',
      }),
    )

    const user = userEvent.setup()
    render(
      <FacilityProvider>
        <Consumer />
      </FacilityProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('loaded').textContent).toBe('yes'))
    expect(screen.getByTestId('current').textContent).toBe('facility-a')

    await user.click(screen.getByText('Switch'))

    expect(screen.getByTestId('current').textContent).toBe('facility-b')
    expect(localStorage.getItem('currentFacilityId')).toBe('facility-b')
  })

  it('skips fetch when unauthenticated', async () => {
    const { authApi } = await import('../../services/authApi')
    ;(authApi.isAuthenticated as ReturnType<typeof vi.fn>).mockReturnValueOnce(false)

    render(
      <FacilityProvider>
        <Consumer />
      </FacilityProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('loaded').textContent).toBe('yes'))
    expect(mockFetch).not.toHaveBeenCalled()
    expect(screen.getByTestId('available-count').textContent).toBe('0')
  })

  it('handles 403 from /auth/facilities gracefully (empty list, isLoaded=true)', async () => {
    mockFetch.mockReturnValueOnce(mockResponse({ detail: 'forbidden' }, false))

    render(
      <FacilityProvider>
        <Consumer />
      </FacilityProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('loaded').textContent).toBe('yes'))
    expect(screen.getByTestId('available-count').textContent).toBe('0')
    expect(screen.getByTestId('current').textContent).toBe('none')
  })
})
