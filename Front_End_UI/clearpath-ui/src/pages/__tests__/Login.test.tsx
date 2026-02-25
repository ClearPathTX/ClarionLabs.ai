import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Login } from '../Login'
import { ThemeProvider } from '../../context/ThemeContext'
import { mockInternalLoginResponse, mockFetchResponse } from '../../test/mocks'

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

function renderLogin() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Login />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('Login page', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
    mockNavigate.mockReset()
  })

  it('renders the login form', () => {
    renderLogin()

    expect(screen.getByText('Email')).toBeInTheDocument()
    expect(screen.getByText('Password')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('you@example.com')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Enter your password')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /access platform/i })).toBeInTheDocument()
  })

  it('renders the ClarionLabs.AI title', () => {
    renderLogin()
    expect(screen.getByText('ClarionLabs.AI')).toBeInTheDocument()
  })

  it('clears localStorage on mount', () => {
    localStorage.setItem('auth_token', 'old_token')
    localStorage.setItem('saas_token', 'old_saas')

    renderLogin()

    expect(localStorage.getItem('auth_token')).toBeNull()
    expect(localStorage.getItem('saas_token')).toBeNull()
  })

  it('shows validation errors for empty fields', async () => {
    const user = userEvent.setup()
    renderLogin()

    await user.click(screen.getByRole('button', { name: /access platform/i }))

    expect(screen.getByText('Email is required')).toBeInTheDocument()
    expect(screen.getByText('Password is required')).toBeInTheDocument()
  })

  it('submits the form and navigates to /home on internal login', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      mockFetchResponse(mockInternalLoginResponse)
    )

    renderLogin()

    await user.type(screen.getByPlaceholderText('you@example.com'), 'admin@clearpathtx.com')
    await user.type(screen.getByPlaceholderText('Enter your password'), 'password123')
    await user.click(screen.getByRole('button', { name: /access platform/i }))

    // Wait for splash animation timeout
    vi.advanceTimersByTime(3000)

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith('/home')
    })

    vi.useRealTimers()
  })

  it('shows error message on failed login', async () => {
    const user = userEvent.setup()

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      mockFetchResponse({ detail: 'Incorrect email or password' }, 401)
    )

    renderLogin()

    await user.type(screen.getByPlaceholderText('you@example.com'), 'bad@test.com')
    await user.type(screen.getByPlaceholderText('Enter your password'), 'wrong')
    await user.click(screen.getByRole('button', { name: /access platform/i }))

    await waitFor(() => {
      expect(screen.getByText('Incorrect email or password')).toBeInTheDocument()
    })
  })

  it('shows loading state while authenticating', async () => {
    const user = userEvent.setup()

    // Never resolve this fetch to keep the loading state
    vi.spyOn(globalThis, 'fetch').mockReturnValueOnce(new Promise(() => {}))

    renderLogin()

    await user.type(screen.getByPlaceholderText('you@example.com'), 'test@test.com')
    await user.type(screen.getByPlaceholderText('Enter your password'), 'pass')
    await user.click(screen.getByRole('button', { name: /access platform/i }))

    expect(screen.getByText('Authenticating...')).toBeInTheDocument()
  })

  it('has a forgot password link that opens the modal', async () => {
    const user = userEvent.setup()
    renderLogin()

    await user.click(screen.getByText('Forgot password?'))

    expect(screen.getByText('Reset Password')).toBeInTheDocument()
  })

  it('has a sign up button that navigates to /saas/register', async () => {
    const user = userEvent.setup()
    renderLogin()

    await user.click(screen.getByRole('button', { name: /sign up for clarionlabs/i }))

    expect(mockNavigate).toHaveBeenCalledWith('/saas/register')
  })

  it('has remember me checkbox', () => {
    renderLogin()
    expect(screen.getByText('Remember me')).toBeInTheDocument()
    expect(screen.getByRole('checkbox')).toBeInTheDocument()
  })
})
