import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { ToastProvider } from '../../../../components/ui/Toast'
import { FacilitiesPage } from '../FacilitiesPage'

// Mock the capability gate so the page renders without needing the real
// hook to populate. Optimistic=false in the page means we'd otherwise see
// a "loading…" view while useCapability fetches.
vi.mock('../../../../hooks/useCapability', () => ({
  useCapability: () => ({ allowed: true, loading: false }),
}))

// Mock saasApi — every test stubs the methods it needs.
vi.mock('../../../../services/saasApi', () => ({
  saasApi: {
    listTenantFacilities: vi.fn(),
    createTenantFacility: vi.fn(),
    updateTenantFacility: vi.fn(),
    archiveTenantFacility: vi.fn(),
    reassignAdAccountFacility: vi.fn(),
    createFacilityCampaignOverride: vi.fn(),
    deleteFacilityCampaignOverride: vi.fn(),
  },
}))

// Re-import the typed reference so each test can override mocks.
import { saasApi } from '../../../../services/saasApi'
const mockedSaasApi = saasApi as unknown as {
  listTenantFacilities: ReturnType<typeof vi.fn>
  createTenantFacility: ReturnType<typeof vi.fn>
  updateTenantFacility: ReturnType<typeof vi.fn>
  archiveTenantFacility: ReturnType<typeof vi.fn>
  reassignAdAccountFacility: ReturnType<typeof vi.fn>
  createFacilityCampaignOverride: ReturnType<typeof vi.fn>
  deleteFacilityCampaignOverride: ReturnType<typeof vi.fn>
}

const SAMPLE_FACILITY = {
  id: 'fac-main',
  organization_id: 'org-1',
  name: 'Main Campus',
  slug: 'main-campus',
  is_active: true,
  is_default: true,
  archived_at: null,
  created_at: '2026-01-01T00:00:00Z',
  user_count: 4,
  google_account_count: 1,
  meta_account_count: 2,
}

const SECONDARY_FACILITY = {
  ...SAMPLE_FACILITY,
  id: 'fac-west',
  name: 'West Wing',
  slug: 'west-wing',
  is_default: false,
  user_count: 2,
  google_account_count: 0,
  meta_account_count: 0,
}

function renderPage() {
  return render(
    <ToastProvider>
      <FacilitiesPage />
    </ToastProvider>,
  )
}

describe('FacilitiesPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('lists facilities returned by the API', async () => {
    mockedSaasApi.listTenantFacilities.mockResolvedValue([SAMPLE_FACILITY, SECONDARY_FACILITY])

    renderPage()

    const mainMatches = await screen.findAllByText('Main Campus')
    expect(mainMatches.length).toBeGreaterThan(0)
    expect(screen.getAllByText('West Wing').length).toBeGreaterThan(0)
    // Slug appears in both the F.1 row and the F.2 drop card.
    expect(screen.getAllByText('main-campus').length).toBeGreaterThan(0)
    // Default badge — unique to the F.1 row.
    expect(screen.getByText('Default')).toBeInTheDocument()
  })

  it('creates a facility through the inline form', async () => {
    mockedSaasApi.listTenantFacilities.mockResolvedValue([SAMPLE_FACILITY])
    mockedSaasApi.createTenantFacility.mockResolvedValue({
      ...SECONDARY_FACILITY,
      name: 'Annex',
      slug: 'annex',
      is_default: false,
    })

    const user = userEvent.setup()
    renderPage()
    await screen.findAllByText('Main Campus')

    await user.type(screen.getByPlaceholderText('Facility name'), 'Annex')
    await user.click(screen.getByRole('button', { name: /add facility/i }))

    await waitFor(() => {
      expect(mockedSaasApi.createTenantFacility).toHaveBeenCalledWith({
        name: 'Annex',
        slug: undefined,
      })
    })
  })

  it('archives a non-default facility on confirm', async () => {
    mockedSaasApi.listTenantFacilities.mockResolvedValue([SAMPLE_FACILITY, SECONDARY_FACILITY])
    mockedSaasApi.archiveTenantFacility.mockResolvedValue({ status: 'archived', facility_id: 'fac-west' })

    // window.confirm returns true by default in jsdom unless stubbed.
    vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))

    const user = userEvent.setup()
    renderPage()
    await screen.findAllByText('West Wing')

    // The West Wing row has an Archive button; the default row does not.
    const archiveButtons = screen.getAllByRole('button', { name: /archive/i })
    expect(archiveButtons.length).toBeGreaterThan(0)
    await user.click(archiveButtons[0])

    await waitFor(() => {
      expect(mockedSaasApi.archiveTenantFacility).toHaveBeenCalledWith('fac-west')
    })
  })

  it('opens the campaign override modal and submits a new override', async () => {
    mockedSaasApi.listTenantFacilities.mockResolvedValue([SAMPLE_FACILITY, SECONDARY_FACILITY])
    mockedSaasApi.createFacilityCampaignOverride.mockResolvedValue({
      id: 'override-1',
      facility_id: 'fac-main',
      platform: 'meta',
      account_id: 'act_999',
      campaign_id: '111',
      campaign_name: null,
    })

    const user = userEvent.setup()
    renderPage()
    await screen.findAllByText('Main Campus')

    await user.click(screen.getByRole('button', { name: /shared account override/i }))

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText('Add shared-account override')).toBeInTheDocument()

    await user.type(screen.getByPlaceholderText(/act_/), 'act_999')
    // Campaign ID field is the only generic text input remaining without a placeholder
    // — find it by label.
    const campaignIdInput = screen
      .getAllByRole('textbox')
      .find((el) => el.previousSibling?.textContent === 'Campaign ID')
    expect(campaignIdInput).toBeTruthy()
    if (campaignIdInput) await user.type(campaignIdInput, '111')

    await user.click(screen.getByRole('button', { name: /save override/i }))

    await waitFor(() => {
      expect(mockedSaasApi.createFacilityCampaignOverride).toHaveBeenCalled()
    })
    const callArg = mockedSaasApi.createFacilityCampaignOverride.mock.calls[0][0]
    expect(callArg.platform).toBe('meta')
    expect(callArg.account_id).toBe('act_999')
    expect(callArg.campaign_id).toBe('111')
    // facility_id auto-populated from the default facility.
    expect(callArg.facility_id).toBe('fac-main')
  })

  it('shows an empty state when the org has no facilities', async () => {
    mockedSaasApi.listTenantFacilities.mockResolvedValue([])
    renderPage()
    expect(await screen.findByText(/No facilities yet/i)).toBeInTheDocument()
  })
})
