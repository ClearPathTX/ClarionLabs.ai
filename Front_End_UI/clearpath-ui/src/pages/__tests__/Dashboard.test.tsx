import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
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
  leads: { value: 150, delta: 0.12, trend: [10, 12, 15, 18, 20] },
  vob: { value: 80, delta: -0.05, trend: [8, 7, 9, 6, 8] },
  admissions: { value: 40, delta: 0.08, trend: [3, 4, 5, 4, 6] },
  click_to_lead_rate: { value: 3.5, delta: 0.02, trend: [3, 3.2, 3.5, 3.4, 3.5] },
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
      expect(screen.getByText('Leads')).toBeInTheDocument()
      expect(screen.getByText('Admissions')).toBeInTheDocument()
      expect(screen.getByText('Click→Lead %')).toBeInTheDocument()
      expect(screen.getByText('Cost/Conv')).toBeInTheDocument()
      // 'ROAS' and 'VOB' appear in both KPI cards and campaign table headers
      expect(screen.getByText('150')).toBeInTheDocument() // leads value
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
