import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { SaaSVerifyEmail } from '../saas/SaaSVerifyEmail'
import { saasApi } from '../../services/saasApi'

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

vi.mock('../../services/saasApi', () => ({
  saasApi: {
    verifyEmail: vi.fn(),
  },
}))

function renderVerify(search = '?token=valid-token') {
  return render(
    <MemoryRouter initialEntries={[`/verify-email${search}`]}>
      <SaaSVerifyEmail />
    </MemoryRouter>
  )
}

describe('SaaSVerifyEmail page', () => {
  beforeEach(() => {
    vi.useRealTimers()
    mockNavigate.mockReset()
    vi.mocked(saasApi.verifyEmail).mockReset()
  })

  it('shows the verifying state on initial render', () => {
    vi.mocked(saasApi.verifyEmail).mockReturnValue(new Promise(() => {}))
    renderVerify()
    expect(screen.getByText('Verifying your email...')).toBeInTheDocument()
  })

  it('shows error when no token is in the URL', async () => {
    renderVerify('')
    await waitFor(() => {
      expect(screen.getByText('Verification Failed')).toBeInTheDocument()
    })
    expect(screen.getByText('No verification token provided.')).toBeInTheDocument()
    expect(saasApi.verifyEmail).not.toHaveBeenCalled()
  })

  it('auto-redirects to dashboard on success when a SaaS session exists', async () => {
    localStorage.setItem('saas_token', 'fake-jwt')
    vi.mocked(saasApi.verifyEmail).mockResolvedValue({
      message: 'Email verified successfully',
      verified: true,
    })

    renderVerify()

    await waitFor(() => {
      expect(screen.getByText('Email Verified!')).toBeInTheDocument()
    })
    expect(screen.getByText('Taking you to your dashboard...')).toBeInTheDocument()
    expect(mockNavigate).not.toHaveBeenCalled()

    // Wait past the 1.5s redirect timer with real timers, plus a small buffer.
    await waitFor(
      () => {
        expect(mockNavigate).toHaveBeenCalledWith('/saas/dashboard')
      },
      { timeout: 2500 }
    )
  })

  it('shows the Continue to Login button on success when no session exists', async () => {
    vi.mocked(saasApi.verifyEmail).mockResolvedValue({
      message: 'Email verified successfully',
      verified: true,
    })

    renderVerify()

    await waitFor(() => {
      expect(screen.getByText('Email Verified!')).toBeInTheDocument()
    })
    expect(
      screen.getByRole('button', { name: /continue to login/i })
    ).toBeInTheDocument()
    expect(screen.queryByText('Taking you to your dashboard...')).not.toBeInTheDocument()
    expect(mockNavigate).not.toHaveBeenCalled()
  })

  it('renders friendly copy for an expired token', async () => {
    vi.mocked(saasApi.verifyEmail).mockRejectedValue(
      new Error('Verification token has expired. Please request a new verification email.')
    )

    renderVerify()

    await waitFor(() => {
      expect(screen.getByText('Verification Failed')).toBeInTheDocument()
    })
    expect(
      screen.getByText(
        'This verification link has expired. Request a new one from the login page.'
      )
    ).toBeInTheDocument()
  })

  it('renders friendly copy for an invalid token', async () => {
    // Backend's invalid-case string is "Invalid or expired verification token" —
    // contains both keywords. The "invalid" check must win to avoid telling the
    // user their link expired when it's actually malformed/already-used.
    vi.mocked(saasApi.verifyEmail).mockRejectedValue(
      new Error('Invalid or expired verification token')
    )

    renderVerify()

    await waitFor(() => {
      expect(screen.getByText('Verification Failed')).toBeInTheDocument()
    })
    expect(
      screen.getByText(
        'This verification link is invalid. It may have already been used or copied incorrectly.'
      )
    ).toBeInTheDocument()
  })

  it('falls back to the generic message for unrecognized error strings', async () => {
    vi.mocked(saasApi.verifyEmail).mockRejectedValue(new Error('Server unreachable'))

    renderVerify()

    await waitFor(() => {
      expect(screen.getByText('Verification Failed')).toBeInTheDocument()
    })
    expect(screen.getByText('Server unreachable')).toBeInTheDocument()
  })
})
