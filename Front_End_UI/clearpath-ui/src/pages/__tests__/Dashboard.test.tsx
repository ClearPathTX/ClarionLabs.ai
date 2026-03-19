import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Dashboard } from '../Dashboard'
import { ThemeProvider } from '../../context/ThemeContext'

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

// Mock recharts to avoid rendering issues in jsdom
vi.mock('recharts', () => ({
  LineChart: ({ children }: any) => <div data-testid="line-chart">{children}</div>,
  Line: () => null,
  ResponsiveContainer: ({ children }: any) => <div>{children}</div>,
}))

// Mock ProfileButton
vi.mock('../../components/ProfileButton', () => ({
  ProfileButton: () => <div data-testid="profile-button">Profile</div>,
}))

// Mock Select (renders as simple elements for testing)
vi.mock('../../components/ui/Select', () => ({
  Select: ({ children, value, onValueChange, disabled }: any) => (
    <div data-testid="select">{children}</div>
  ),
  SelectTrigger: ({ children }: any) => <button data-testid="select-trigger">{children}</button>,
  SelectValue: ({ placeholder }: any) => <span>{placeholder}</span>,
  SelectContent: ({ children }: any) => <div>{children}</div>,
  SelectItem: ({ children, value }: any) => <option value={value}>{children}</option>,
}))

const mockKpis = {
  conversions: { value: 150, delta: 0.12, trend: [10, 12, 15, 18, 20] },
  impressions: { value: 31868, delta: 0.05, trend: [4000, 4200, 4500, 4800, 5000] },
  clicks: { value: 2001, delta: -0.05, trend: [300, 280, 320, 310, 290] },
  ctr: { value: 6.28, delta: 0.02, trend: [5.8, 6.0, 6.2, 6.1, 6.3] },
  cost_per_conversion: { value: 250.5, delta: -0.1, trend: [300, 280, 260, 255, 250] },
  roas: { value: 4.2, delta: 0.15, trend: [3.5, 3.8, 4.0, 4.1, 4.2] },
}

const mockCampaigns = [
  {
    campaign_id: 1,
    campaign_name: 'Test Campaign',
    status: 'Active',
    impressions: 10000,
    clicks: 500,
    ctr: 0.05,
    cost: 2500,
    conversions: 25,
    cost_per_conversion: 100,
    conversion_rate: 0.05,
    roas: 4.0,
  },
]

const mockMultipleCampaigns = [
  {
    campaign_id: 1,
    campaign_name: 'Alpha Campaign',
    status: 'Active',
    impressions: 5000,
    clicks: 200,
    ctr: 0.04,
    cost: 1200,
    conversions: 10,
    cost_per_conversion: 120,
    conversion_rate: 0.05,
    roas: 3.0,
  },
  {
    campaign_id: 2,
    campaign_name: 'Beta Campaign',
    status: 'Paused',
    impressions: 15000,
    clicks: 900,
    ctr: 0.06,
    cost: 4500,
    conversions: 50,
    cost_per_conversion: 90,
    conversion_rate: 0.056,
    roas: 6.0,
  },
  {
    campaign_id: 3,
    campaign_name: 'Gamma Campaign',
    status: 'Active',
    impressions: 8000,
    clicks: 400,
    ctr: 0.05,
    cost: 2000,
    conversions: 30,
    cost_per_conversion: 66.67,
    conversion_rate: 0.075,
    roas: 5.0,
  },
]

vi.mock('../../services/analyticsApi', () => ({
  analyticsApi: {
    getKPIs: vi.fn(),
    getCampaigns: vi.fn(),
    exportCampaignsToCSV: vi.fn(),
  },
}))

vi.mock('../../services/authApi', () => ({
  authApi: {
    getUser: vi.fn(() => ({ email: 'admin@test.com', role: 'admin' })),
    getToken: vi.fn(() => 'test-token'),
  },
}))

import { analyticsApi } from '../../services/analyticsApi'
import { authApi } from '../../services/authApi'

function renderDashboard() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Dashboard />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('Dashboard page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
  })

  it('renders the page header', () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue([])

    renderDashboard()

    expect(screen.getByText('Google Analytics')).toBeInTheDocument()
    expect(screen.getByText('Real-time KPIs & metrics')).toBeInTheDocument()
  })

  it('renders the back to home button', () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue([])

    renderDashboard()

    expect(screen.getByText('← Back to Home')).toBeInTheDocument()
  })

  it('shows loading state while fetching data', () => {
    vi.mocked(analyticsApi.getKPIs).mockReturnValue(new Promise(() => {}))
    vi.mocked(analyticsApi.getCampaigns).mockReturnValue(new Promise(() => {}))

    renderDashboard()

    expect(screen.getByText('Loading dashboard data...')).toBeInTheDocument()
  })

  it('shows error state when API fails', async () => {
    vi.mocked(analyticsApi.getKPIs).mockRejectedValue(new Error('API error'))
    vi.mocked(analyticsApi.getCampaigns).mockRejectedValue(new Error('API error'))

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Failed to load dashboard data')).toBeInTheDocument()
    })
  })

  it('renders KPI cards when data loads', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Conversions')).toBeInTheDocument()
      expect(screen.getByText('Impressions')).toBeInTheDocument()
      expect(screen.getByText('CTR')).toBeInTheDocument()
      expect(screen.getByText('Cost/Conv')).toBeInTheDocument()
      // 'ROAS' and 'Clicks' appear in both KPI cards and campaign table headers
      expect(screen.getByText('150')).toBeInTheDocument() // conversions value
    })
  })

  it('renders campaign performance table', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Campaign Performance')).toBeInTheDocument()
      expect(screen.getByText('Test Campaign')).toBeInTheDocument()
    })
  })

  it('shows empty state when no campaigns', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue([])

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('No campaign data available')).toBeInTheDocument()
    })
  })

  it('redirects client users to client dashboard', () => {
    vi.mocked(authApi.getUser).mockReturnValue({ email: 'client@test.com', role: 'client' } as any)

    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue([])

    renderDashboard()

    expect(mockNavigate).toHaveBeenCalledWith('/client-dashboard', { replace: true })
  })

  it('shows export button when campaigns exist', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Export')).toBeInTheDocument()
    })
  })
})

// ---------------------------------------------------------------------------
// Campaign table sorting
// ---------------------------------------------------------------------------
describe('Dashboard — campaign table sorting', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
  })

  it('renders clickable column headers inside table header cells', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockMultipleCampaigns)

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Alpha Campaign')).toBeInTheDocument()
    })

    // Column headers should be inside <th> elements (SortableHeader renders as <th>)
    const headerRow = screen.getAllByRole('row')[0]
    const headers = within(headerRow).getAllByRole('columnheader')
    const headerTexts = headers.map(h => h.textContent)

    expect(headerTexts).toEqual(
      expect.arrayContaining(['Campaign Name', 'Impressions', 'Clicks', 'CTR', 'Cost', 'Conversions', 'ROAS'])
    )
  })

  it('sorts campaigns descending on first column click', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockMultipleCampaigns)
    const user = userEvent.setup()

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Alpha Campaign')).toBeInTheDocument()
    })

    // Click Clicks column header to sort descending
    await user.click(screen.getByText('Clicks'))

    // Get all campaign name cells — Beta (900) should be first since desc
    const rows = screen.getAllByRole('row')
    // First row is the header, data rows follow
    const dataRows = rows.slice(1)
    expect(dataRows.length).toBe(3)

    // Beta has 900 clicks (highest), should be first after desc sort
    expect(within(dataRows[0]).getByText('Beta Campaign')).toBeInTheDocument()
  })

  it('toggles sort direction on second click of same column', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockMultipleCampaigns)
    const user = userEvent.setup()

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Alpha Campaign')).toBeInTheDocument()
    })

    // Click Cost header twice — first desc, then asc
    await user.click(screen.getByText('Cost'))
    await user.click(screen.getByText('Cost'))

    // Now ascending: Alpha (1200) should be first
    const rows = screen.getAllByRole('row')
    const dataRows = rows.slice(1)
    expect(within(dataRows[0]).getByText('Alpha Campaign')).toBeInTheDocument()
  })

  it('defaults to new descending order when switching columns', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockMultipleCampaigns)
    const user = userEvent.setup()

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Alpha Campaign')).toBeInTheDocument()
    })

    // Sort by Cost ascending (click twice)
    await user.click(screen.getByText('Cost'))
    await user.click(screen.getByText('Cost'))

    // Now switch to Impressions — should reset to descending
    await user.click(screen.getByText('Impressions'))

    // Beta has 15000 impressions (highest), should be first
    const rows = screen.getAllByRole('row')
    const dataRows = rows.slice(1)
    expect(within(dataRows[0]).getByText('Beta Campaign')).toBeInTheDocument()
  })

  it('navigates to internal campaign detail for non-SaaS users', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)
    localStorage.removeItem('is_saas_user')
    const user = userEvent.setup()

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Test Campaign')).toBeInTheDocument()
    })

    await user.click(screen.getByText('Test Campaign'))

    // Non-SaaS users should navigate to /dashboard/campaign/:id
    expect(mockNavigate).toHaveBeenCalledWith('/dashboard/campaign/1')
  })

  it('navigates to SaaS campaign detail for SaaS users', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)
    localStorage.setItem('is_saas_user', 'true')
    const user = userEvent.setup()

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Test Campaign')).toBeInTheDocument()
    })

    await user.click(screen.getByText('Test Campaign'))

    // SaaS users should navigate to /saas/campaign/:id
    expect(mockNavigate).toHaveBeenCalledWith('/saas/campaign/1')
  })
})

// ---------------------------------------------------------------------------
// CSV Export
// ---------------------------------------------------------------------------
describe('Dashboard — CSV export', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
  })

  it('calls exportCampaignsToCSV when export button is clicked', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)
    const user = userEvent.setup()

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('Export')).toBeInTheDocument()
    })

    await user.click(screen.getByText('Export'))

    expect(analyticsApi.exportCampaignsToCSV).toHaveBeenCalledWith(
      mockCampaigns,
      expect.stringContaining('campaigns')
    )
  })

  it('does not show export button when there are no campaigns', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue([])

    renderDashboard()

    await waitFor(() => {
      expect(screen.getByText('No campaign data available')).toBeInTheDocument()
    })

    // Export button should not be present
    expect(screen.queryByText('Export')).not.toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Date range / data loading
// ---------------------------------------------------------------------------
describe('Dashboard — date range and data loading', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
  })

  it('loads data on initial render with default 30-day range', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue([])

    renderDashboard()

    await waitFor(() => {
      expect(analyticsApi.getKPIs).toHaveBeenCalledWith(
        expect.objectContaining({ days: 30 })
      )
      expect(analyticsApi.getCampaigns).toHaveBeenCalledWith(
        expect.objectContaining({ days: 30 })
      )
    })
  })

  it('fetches both KPIs and campaigns in parallel', async () => {
    vi.mocked(analyticsApi.getKPIs).mockResolvedValue(mockKpis)
    vi.mocked(analyticsApi.getCampaigns).mockResolvedValue(mockCampaigns)

    renderDashboard()

    await waitFor(() => {
      // Both endpoints should be called (Promise.all in loadDashboardData)
      expect(analyticsApi.getKPIs).toHaveBeenCalledTimes(1)
      expect(analyticsApi.getCampaigns).toHaveBeenCalledTimes(1)
    })
  })
})
