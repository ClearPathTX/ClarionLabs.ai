import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ForgotPasswordModal } from '../ForgotPasswordModal'
import { mockFetchResponse } from '../../../test/mocks'

describe('ForgotPasswordModal', () => {
  const mockOnClose = vi.fn()

  beforeEach(() => {
    mockOnClose.mockReset()
    vi.restoreAllMocks()
  })

  it('does not render when isOpen is false', () => {
    render(<ForgotPasswordModal isOpen={false} onClose={mockOnClose} />)
    expect(screen.queryByText('Reset Password')).not.toBeInTheDocument()
  })

  it('renders the form when isOpen is true', () => {
    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)
    expect(screen.getByText('Reset Password')).toBeInTheDocument()
    expect(screen.getByText('Email Address')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('you@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /send reset link/i })).toBeInTheDocument()
  })

  it('shows error when email is empty', async () => {
    const user = userEvent.setup()
    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    await user.click(screen.getByRole('button', { name: /send reset link/i }))

    expect(screen.getByText('Email is required')).toBeInTheDocument()
  })

  it('shows error for invalid email format', async () => {
    const user = userEvent.setup()
    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    await user.type(screen.getByPlaceholderText('you@example.com'), 'not-an-email')
    // Use fireEvent.submit to bypass HTML5 native email validation in jsdom
    fireEvent.submit(screen.getByRole('button', { name: /send reset link/i }).closest('form')!)

    expect(screen.getByText('Please enter a valid email address')).toBeInTheDocument()
  })

  it('shows success state after valid submission', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      mockFetchResponse({ message: 'Reset email sent' })
    )

    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    await user.type(screen.getByPlaceholderText('you@example.com'), 'user@test.com')
    await user.click(screen.getByRole('button', { name: /send reset link/i }))

    await waitFor(() => {
      expect(screen.getByText('Check Your Email')).toBeInTheDocument()
    })
    expect(screen.getByText(/user@test.com/)).toBeInTheDocument()
  })

  it('shows success even on network error (prevents enumeration)', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new Error('Network error'))

    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    await user.type(screen.getByPlaceholderText('you@example.com'), 'user@test.com')
    await user.click(screen.getByRole('button', { name: /send reset link/i }))

    await waitFor(() => {
      expect(screen.getByText('Check Your Email')).toBeInTheDocument()
    })
  })

  it('calls onClose when Cancel is clicked', async () => {
    const user = userEvent.setup()
    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    await user.click(screen.getByRole('button', { name: /cancel/i }))

    expect(mockOnClose).toHaveBeenCalled()
  })

  it('calls onClose when backdrop is clicked', async () => {
    const user = userEvent.setup()
    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    // Click the backdrop (the blur overlay)
    const backdrop = document.querySelector('.backdrop-blur-sm')!
    await user.click(backdrop)

    expect(mockOnClose).toHaveBeenCalled()
  })

  it('shows loading state while sending', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockReturnValueOnce(new Promise(() => {}))

    render(<ForgotPasswordModal isOpen={true} onClose={mockOnClose} />)

    await user.type(screen.getByPlaceholderText('you@example.com'), 'user@test.com')
    await user.click(screen.getByRole('button', { name: /send reset link/i }))

    expect(screen.getByText('Sending...')).toBeInTheDocument()
  })
})
