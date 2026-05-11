import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { CRM } from '../CRM'
import { ThemeProvider } from '../../context/ThemeContext'

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

// Mock ProfileButton
vi.mock('../../components/ProfileButton', () => ({
  ProfileButton: () => <div data-testid="profile-button">Profile</div>,
}))

// Mock Select
vi.mock('../../components/ui/Select', () => ({
  Select: ({ children }: any) => <div data-testid="select">{children}</div>,
  SelectTrigger: ({ children }: any) => <button data-testid="select-trigger">{children}</button>,
  SelectValue: ({ placeholder }: any) => <span>{placeholder}</span>,
  SelectContent: ({ children }: any) => <div>{children}</div>,
  SelectItem: ({ children, value }: any) => <option value={value}>{children}</option>,
}))

// Mock CRM modals and toolbar
vi.mock('../../components/crm', () => ({
  CreateLeadModal: ({ isOpen }: any) => isOpen ? <div data-testid="create-lead-modal">Create Lead Modal</div> : null,
  BulkSelectToolbar: ({ selectedCount }: any) => selectedCount > 0 ? <div data-testid="bulk-toolbar">{selectedCount} selected</div> : null,
  BulkEditModal: ({ isOpen }: any) => isOpen ? <div data-testid="bulk-edit-modal">Bulk Edit Modal</div> : null,
}))

// Mock CRM context
vi.mock('../../contexts/CRMContext', () => ({
  useCRM: () => ({ orgCrmConfig: { skip_prospect_stage: true, disable_lead_delete: false, user_role: 'member', quarterly_admit_target: 18 } }),
}))

const mockAnalytics = {
  total_leads: 250,
  vob_verified_count: 80,
  admitted_count: 40,
  vob_rate: 0.32,
  admission_rate: 0.16,
  conversion_rate: 0.16,
  recent_activity_count: 15,
  leads_by_status: { new: 50, contacted: 100, qualified: 60, admitted: 40 },
  leads_by_source: { google: 200, manual: 50 },
}

const mockLeadsResponse = {
  leads: [
    {
      id: 1,
      lead_id: 'LEAD-001',
      gclid: null,
      campaign_id: 1,
      campaign_name: 'Test Campaign',
      status: 'new',
      lead_source: 'google',
      vob_verified: false,
      admitted: false,
      lead_created_at: '2025-01-01T00:00:00Z',
      contact_name: 'John Doe',
      contact_phone: '555-0100',
      lead_score: 75,
      assigned_to_user_id: null,
      next_follow_up_at: null,
      is_manual_entry: false,
      lead_status_flag: 'none',
      disposition: null,
      facility_name: null,
      is_hotlist: false,
      last_activity_at: null,
      ad_group_name: null,
      last_contacted_at: null,
      notes: null,
    },
  ],
  total: 1,
  page: 1,
  page_size: 50,
  total_pages: 1,
}

vi.mock('../../services/crmApi', () => ({
  crmApi: {
    getAnalytics: vi.fn(),
    getLeads: vi.fn(),
    getCampaignROI: vi.fn(),
    bulkUpdate: vi.fn(),
    bulkDelete: vi.fn(),
  },
}))

vi.mock('../../services/powerDialerLeadsApi', () => ({
  powerDialerLeadsApi: {
    getLeads: vi.fn(),
    getStats: vi.fn(),
  },
}))

import { crmApi } from '../../services/crmApi'

function renderCRM() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <CRM />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('CRM page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
  })

  it('renders the page header', () => {
    vi.mocked(crmApi.getAnalytics).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getLeads).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    expect(screen.getByText('Leads')).toBeInTheDocument()
    expect(screen.getByText('Track and manage your leads')).toBeInTheDocument()
  })

  it('renders Google Ads and Meta Ads tabs', () => {
    vi.mocked(crmApi.getAnalytics).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getLeads).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    expect(screen.getByText('Google Ads Leads')).toBeInTheDocument()
    expect(screen.getByText('Meta Ads Leads')).toBeInTheDocument()
  })

  it('shows loading state while fetching data', () => {
    vi.mocked(crmApi.getAnalytics).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getLeads).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    expect(screen.getByText('Loading leads...')).toBeInTheDocument()
  })

  it('shows error state when API fails', async () => {
    vi.mocked(crmApi.getAnalytics).mockRejectedValue(new Error('API error'))
    vi.mocked(crmApi.getLeads).mockRejectedValue(new Error('API error'))
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    await waitFor(() => {
      expect(screen.getByText('Failed to load CRM data')).toBeInTheDocument()
    })
  })

  it('renders analytics KPI cards when data loads', async () => {
    vi.mocked(crmApi.getAnalytics).mockResolvedValue(mockAnalytics)
    vi.mocked(crmApi.getLeads).mockResolvedValue(mockLeadsResponse)
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    await waitFor(() => {
      expect(screen.getByText('Total Leads')).toBeInTheDocument()
      expect(screen.getByText('VOB Rate')).toBeInTheDocument()
      expect(screen.getByText('Admission Rate')).toBeInTheDocument()
      expect(screen.getByText('Conversion Rate')).toBeInTheDocument()
    })
  })

  it('renders leads table when data loads', async () => {
    vi.mocked(crmApi.getAnalytics).mockResolvedValue(mockAnalytics)
    vi.mocked(crmApi.getLeads).mockResolvedValue(mockLeadsResponse)
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    await waitFor(() => {
      expect(screen.getByText('LEAD-001')).toBeInTheDocument()
      expect(screen.getByText('Test Campaign')).toBeInTheDocument()
    })
  })

  it('shows empty state when no leads exist', async () => {
    vi.mocked(crmApi.getAnalytics).mockResolvedValue(mockAnalytics)
    vi.mocked(crmApi.getLeads).mockResolvedValue({
      leads: [],
      total: 0,
      page: 1,
      page_size: 50,
      total_pages: 0,
    })
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    await waitFor(() => {
      expect(screen.getByText('No leads found')).toBeInTheDocument()
    })
  })

  it('renders filter section with search input', () => {
    vi.mocked(crmApi.getAnalytics).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getLeads).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    expect(screen.getByText('Search & Filter')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Search leads by name, phone, or ID...')).toBeInTheDocument()
  })

  it('has New and Intelligence View buttons', () => {
    vi.mocked(crmApi.getAnalytics).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getLeads).mockReturnValue(new Promise(() => {}))
    vi.mocked(crmApi.getCampaignROI).mockResolvedValue([])

    renderCRM()

    expect(screen.getByText('New')).toBeInTheDocument()
    expect(screen.getByText('Intelligence View')).toBeInTheDocument()
  })
})
