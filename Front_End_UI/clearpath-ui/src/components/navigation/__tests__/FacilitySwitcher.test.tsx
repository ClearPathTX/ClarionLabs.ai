/**
 * Tests for FacilitySwitcher (Epic 12 Phase 2.8).
 *
 * The component is thin: render-or-not based on facility count, dropdown
 * open/close, click-selects-and-closes. We mock useCurrentFacility to
 * isolate the switcher's behavior from FacilityContext integration
 * (which has its own test file).
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { FacilitySwitcher } from '../FacilitySwitcher'

// Mock the context hook.
const mockSetCurrentFacility = vi.fn()
let mockState: ReturnType<typeof defaultState>

function defaultState() {
  return {
    currentFacility: null as null | { id: string; name: string; slug: string; role: string; is_default: boolean },
    availableFacilities: [] as Array<{ id: string; name: string; slug: string; role: string; is_default: boolean }>,
    isOrgAdmin: false,
    isLoaded: true,
    setCurrentFacility: mockSetCurrentFacility,
    refetchFacilities: async () => {},
  }
}

vi.mock('../../../context/FacilityContext', () => ({
  useCurrentFacility: () => mockState,
}))

describe('FacilitySwitcher', () => {
  beforeEach(() => {
    mockState = defaultState()
    mockSetCurrentFacility.mockReset()
  })

  it('renders nothing while the provider is still loading', () => {
    mockState.isLoaded = false
    mockState.availableFacilities = [
      { id: 'a', name: 'A', slug: 'a', role: 'admin', is_default: true },
      { id: 'b', name: 'B', slug: 'b', role: 'editor', is_default: false },
    ]
    const { container } = render(<FacilitySwitcher />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders nothing for single-facility orgs', () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Only Facility', slug: 'only', role: 'admin', is_default: true },
    ]
    mockState.currentFacility = mockState.availableFacilities[0]
    const { container } = render(<FacilitySwitcher />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders nothing when the org has zero facilities', () => {
    mockState.availableFacilities = []
    const { container } = render(<FacilitySwitcher />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders a dropdown trigger when the user has > 1 facility', () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Laguna', slug: 'laguna', role: 'admin', is_default: true },
      { id: 'b', name: 'Seaside', slug: 'seaside', role: 'editor', is_default: false },
    ]
    mockState.currentFacility = mockState.availableFacilities[0]
    render(<FacilitySwitcher />)
    expect(screen.getByRole('button', { name: /switch facility/i })).toBeInTheDocument()
    expect(screen.getByText('Laguna')).toBeInTheDocument()
  })

  it('opens the dropdown on click and lists all facilities', async () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Laguna', slug: 'laguna', role: 'admin', is_default: true },
      { id: 'b', name: 'Seaside', slug: 'seaside', role: 'editor', is_default: false },
    ]
    mockState.currentFacility = mockState.availableFacilities[0]
    const user = userEvent.setup()
    render(<FacilitySwitcher />)
    await user.click(screen.getByRole('button', { name: /switch facility/i }))
    // Both facilities visible inside the menu.
    expect(screen.getAllByText('Laguna').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Seaside')).toBeInTheDocument()
  })

  it('selecting a facility calls setCurrentFacility with its id and closes', async () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Laguna', slug: 'laguna', role: 'admin', is_default: true },
      { id: 'b', name: 'Seaside', slug: 'seaside', role: 'editor', is_default: false },
    ]
    mockState.currentFacility = mockState.availableFacilities[0]
    const user = userEvent.setup()
    render(<FacilitySwitcher />)
    await user.click(screen.getByRole('button', { name: /switch facility/i }))
    await user.click(screen.getByText('Seaside'))
    expect(mockSetCurrentFacility).toHaveBeenCalledWith('b')
    // Menu should be closed — "Seaside" only appears once (in the trigger label was Laguna)
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('shows "All facilities" option only for org admins', () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Laguna', slug: 'laguna', role: 'admin', is_default: true },
      { id: 'b', name: 'Seaside', slug: 'seaside', role: 'admin', is_default: false },
    ]
    mockState.currentFacility = mockState.availableFacilities[0]
    mockState.isOrgAdmin = true
    const { rerender } = render(<FacilitySwitcher />)
    fireEvent.click(screen.getByRole('button', { name: /switch facility/i }))
    expect(screen.getByText('All facilities')).toBeInTheDocument()

    // Non-admin re-render: should NOT show "All facilities".
    mockState.isOrgAdmin = false
    rerender(<FacilitySwitcher />)
    expect(screen.queryByText('All facilities')).not.toBeInTheDocument()
  })

  it('selecting "All facilities" sends the "all" sentinel', async () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Laguna', slug: 'laguna', role: 'admin', is_default: true },
      { id: 'b', name: 'Seaside', slug: 'seaside', role: 'admin', is_default: false },
    ]
    mockState.currentFacility = mockState.availableFacilities[0]
    mockState.isOrgAdmin = true
    const user = userEvent.setup()
    render(<FacilitySwitcher />)
    await user.click(screen.getByRole('button', { name: /switch facility/i }))
    await user.click(screen.getByText('All facilities'))
    expect(mockSetCurrentFacility).toHaveBeenCalledWith('all')
  })

  it('shows "All facilities" as the trigger label when currentFacility is null', () => {
    mockState.availableFacilities = [
      { id: 'a', name: 'Laguna', slug: 'laguna', role: 'admin', is_default: true },
      { id: 'b', name: 'Seaside', slug: 'seaside', role: 'admin', is_default: false },
    ]
    mockState.currentFacility = null
    mockState.isOrgAdmin = true
    render(<FacilitySwitcher />)
    // The trigger label uses "All facilities" when no current facility is set.
    const trigger = screen.getByRole('button', { name: /switch facility/i })
    expect(trigger).toHaveTextContent('All facilities')
  })
})
