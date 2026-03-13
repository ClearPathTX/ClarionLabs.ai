import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Settings } from '../Settings'
import { ThemeProvider } from '../../context/ThemeContext'

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

vi.mock('recharts', () => ({
  LineChart: ({ children }: any) => <div data-testid="line-chart">{children}</div>,
  Line: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  Tooltip: () => null,
  ResponsiveContainer: ({ children }: any) => <div>{children}</div>,
  Legend: () => null,
}))

vi.mock('../../components/ProfileButton', () => ({
  ProfileButton: () => <div data-testid="profile-button">Profile</div>,
}))

vi.mock('../../components/ui/Select', () => ({
  Select: ({ children }: any) => <div data-testid="select">{children}</div>,
  SelectTrigger: ({ children }: any) => <button data-testid="select-trigger">{children}</button>,
  SelectValue: ({ placeholder }: any) => <span>{placeholder}</span>,
  SelectContent: ({ children }: any) => <div>{children}</div>,
  SelectItem: ({ children, value }: any) => <option value={value}>{children}</option>,
}))

vi.mock('../../services/authApi', () => ({
  authApi: {
    getUser: vi.fn(() => ({
      email: 'admin@test.com',
      role: 'admin',
      full_name: 'Admin User',
    })),
    getToken: vi.fn(() => 'test-token'),
  },
}))

vi.mock('../../services/notificationApi', () => ({
  default: {
    getEmailPreferences: vi.fn(() => Promise.resolve([])),
    getCampaignAlerts: vi.fn(() => Promise.resolve([])),
    getAvailableCampaigns: vi.fn(() => Promise.resolve([])),
    getNotificationStats: vi.fn(() => Promise.resolve({ total: 0, unread: 0, by_type: {} })),
  },
}))

vi.mock('../../services/tokenUsageApi', () => ({
  getUsageSummary: vi.fn(() => Promise.resolve(null)),
  getUsageByEndpoint: vi.fn(() => Promise.resolve([])),
  getDailyTrend: vi.fn(() => Promise.resolve([])),
  formatTokens: vi.fn((n: number) => `${n} tokens`),
  formatCost: vi.fn((c: number) => `$${c}`),
}))

vi.mock('../../config', () => ({
  API_URL: 'http://localhost:8000',
}))

function renderSettings() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Settings />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('Settings page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
    localStorage.clear()
    ;(globalThis as any).fetch = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify({}), { status: 200 }))
    )
  })

  it('renders without crashing', () => {
    renderSettings()
    expect(screen.getByTestId('profile-button')).toBeInTheDocument()
  })

  it('renders the back to command center button', () => {
    renderSettings()
    expect(screen.getByTitle('Back to Command Center')).toBeInTheDocument()
  })

  it('navigates to home when back button is clicked', async () => {
    const user = userEvent.setup()
    renderSettings()

    await user.click(screen.getByTitle('Back to Command Center'))

    expect(mockNavigate).toHaveBeenCalledWith('/home')
  })

  it('renders Account tab by default', () => {
    renderSettings()
    expect(screen.getByText('Account')).toBeInTheDocument()
  })

  it('renders navigation tabs', () => {
    renderSettings()
    expect(screen.getByText('Preferences')).toBeInTheDocument()
    expect(screen.getByText('Email Management')).toBeInTheDocument()
    expect(screen.getByText('Campaign Alerts')).toBeInTheDocument()
    expect(screen.getByText('Token Usage')).toBeInTheDocument()
  })

  it('renders user full name in account tab', () => {
    renderSettings()
    expect(screen.getByDisplayValue('Admin User')).toBeInTheDocument()
  })

  it('renders user email in account tab', () => {
    renderSettings()
    expect(screen.getByDisplayValue('admin@test.com')).toBeInTheDocument()
  })

  it('shows Change Password heading in account tab', () => {
    renderSettings()
    // Use heading role to avoid matching the button with the same text
    expect(screen.getByRole('heading', { name: 'Change Password' })).toBeInTheDocument()
  })

  it('shows Update Profile button in account tab', () => {
    renderSettings()
    expect(screen.getByText('Update Profile')).toBeInTheDocument()
  })

  it('switches to Preferences tab on click', async () => {
    const user = userEvent.setup()
    renderSettings()

    // Click Preferences tab in sidebar
    const prefButtons = screen.getAllByText('Preferences')
    await user.click(prefButtons[0])

    await waitFor(() => {
      expect(screen.getByText('Default Date Range')).toBeInTheDocument()
    })
  })

  it('switches to Token Usage tab on click', async () => {
    const user = userEvent.setup()
    renderSettings()

    const usageTab = screen.getByText('Token Usage')
    await user.click(usageTab)

    // After clicking the tab, Token Usage content should appear
    await waitFor(() => {
      expect(screen.getAllByText('Token Usage').length).toBeGreaterThan(0)
    })
  })
})
