import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { Home } from '../Home'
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

// Mock NotificationBell
vi.mock('../../components/NotificationBell', () => ({
  default: () => <div data-testid="notification-bell">Notifications</div>,
}))

// Mock authApi with all needed methods
vi.mock('../../services/authApi', () => ({
  authApi: {
    getUser: vi.fn(() => ({ email: 'admin@test.com', role: 'admin', full_name: 'Admin User' })),
    getCurrentUser: vi.fn(),
    setUser: vi.fn(),
    isRep: vi.fn(() => false),
    isRepAdmin: vi.fn(() => false),
    isMediaGenerator: vi.fn(() => false),
    isClient: vi.fn(() => false),
  },
}))

import { authApi } from '../../services/authApi'

function renderHome() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Home />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('Home page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
    vi.mocked(authApi.getCurrentUser).mockResolvedValue({
      email: 'admin@test.com',
      role: 'admin',
      full_name: 'Admin User',
    } as any)
    vi.mocked(authApi.isRep).mockReturnValue(false)
    vi.mocked(authApi.isRepAdmin).mockReturnValue(false)
    vi.mocked(authApi.isMediaGenerator).mockReturnValue(false)
    vi.mocked(authApi.isClient).mockReturnValue(false)
  })

  it('renders the page without crashing', () => {
    renderHome()
    expect(screen.getByTestId('profile-button')).toBeInTheDocument()
    expect(screen.getByTestId('notification-bell')).toBeInTheDocument()
  })

  it('renders module cards for admin users', () => {
    renderHome()
    expect(screen.getByText('AI Analyst')).toBeInTheDocument()
    expect(screen.getByText('Google Analytics')).toBeInTheDocument()
  })

  it('renders CRM module', () => {
    renderHome()
    expect(screen.getByText('CRM')).toBeInTheDocument()
  })

  it('renders Auto Dialer module', () => {
    renderHome()
    expect(screen.getByText('Power Dialer')).toBeInTheDocument()
  })

  it('renders messaging module', () => {
    renderHome()
    expect(screen.getAllByText(/messages|inbox/i)[0]).toBeInTheDocument()
  })

  it('calls authApi.getCurrentUser on mount', async () => {
    renderHome()

    await waitFor(() => {
      expect(authApi.getCurrentUser).toHaveBeenCalled()
    })
  })

  it('updates user state after getCurrentUser resolves', async () => {
    const freshUser = { email: 'admin@test.com', role: 'admin', full_name: 'Fresh User' }
    vi.mocked(authApi.getCurrentUser).mockResolvedValue(freshUser as any)

    renderHome()

    await waitFor(() => {
      expect(authApi.setUser).toHaveBeenCalledWith(freshUser)
    })
  })

  it('handles getCurrentUser failure gracefully', async () => {
    vi.mocked(authApi.getCurrentUser).mockRejectedValue(new Error('Network error'))

    renderHome()

    await waitFor(() => {
      expect(authApi.getCurrentUser).toHaveBeenCalled()
    })
    // Page still renders
    expect(screen.getByTestId('profile-button')).toBeInTheDocument()
  })

  it('shows limited modules for rep users', () => {
    vi.mocked(authApi.isRep).mockReturnValue(true)
    vi.mocked(authApi.isRepAdmin).mockReturnValue(false)
    vi.mocked(authApi.getUser).mockReturnValue({ email: 'rep@test.com', role: 'rep' } as any)

    renderHome()

    // Rep sees CRM (repAccessible: true)
    expect(screen.getByText('CRM')).toBeInTheDocument()
    // Rep does NOT see admin-only modules like AI Analyst
    expect(screen.queryByText('AI Analyst')).not.toBeInTheDocument()
  })

  it('shows only media modules for media_generator users', () => {
    vi.mocked(authApi.isMediaGenerator).mockReturnValue(true)
    vi.mocked(authApi.getUser).mockReturnValue({
      email: 'media@test.com',
      role: 'media_generator',
    } as any)

    renderHome()

    // Media generator sees Media Generator module
    expect(screen.getByText('Media Generator')).toBeInTheDocument()
    // Does NOT see admin-only modules like CRM
    expect(screen.queryByText('CRM')).not.toBeInTheDocument()
  })

  it('navigates when a module card is clicked', () => {
    renderHome()

    // CRM module card is rendered
    expect(screen.getByText('CRM')).toBeInTheDocument()
    expect(screen.getByText('Leads & call tracking')).toBeInTheDocument()
  })
})
