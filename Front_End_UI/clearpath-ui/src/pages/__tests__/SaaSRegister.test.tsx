import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { SaaSRegister } from '../saas/SaaSRegister'
import { ThemeProvider } from '../../context/ThemeContext'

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
    register: vi.fn(),
    createStripeCustomer: vi.fn(),
    createCheckoutSession: vi.fn(),
    isAuthenticated: vi.fn(() => false),
  },
}))

function renderRegister() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <SaaSRegister />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('SaaSRegister page', () => {
  beforeEach(() => {
    localStorage.clear()
    mockNavigate.mockReset()
    vi.restoreAllMocks()
  })

  it('renders the account creation form', () => {
    renderRegister()

    expect(screen.getByText('Create Your Account')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('John')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Smith')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Acme Marketing Inc')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('you@company.com')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Minimum 8 characters')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Repeat your password')).toBeInTheDocument()
  })

  it('clears SaaS auth data on mount', () => {
    localStorage.setItem('saas_token', 'old')
    localStorage.setItem('saas_user', '{}')

    renderRegister()

    expect(localStorage.getItem('saas_token')).toBeNull()
    expect(localStorage.getItem('saas_user')).toBeNull()
  })

  it('validates required fields', async () => {
    const user = userEvent.setup()
    renderRegister()

    // Submit empty form
    await user.click(screen.getByRole('button', { name: /continue/i }))

    expect(screen.getByText('First name is required')).toBeInTheDocument()
    expect(screen.getByText('Last name is required')).toBeInTheDocument()
    expect(screen.getByText('Company name is required')).toBeInTheDocument()
    expect(screen.getByText('Email is required')).toBeInTheDocument()
    expect(screen.getByText('Password is required')).toBeInTheDocument()
  })

  it('validates email format', async () => {
    const user = userEvent.setup()
    renderRegister()

    await user.type(screen.getByPlaceholderText('John'), 'John')
    await user.type(screen.getByPlaceholderText('Smith'), 'Doe')
    await user.type(screen.getByPlaceholderText('Acme Marketing Inc'), 'Acme')
    await user.type(screen.getByPlaceholderText('you@company.com'), 'not-email')
    await user.type(screen.getByPlaceholderText('Minimum 8 characters'), 'password123')
    await user.type(screen.getByPlaceholderText('Repeat your password'), 'password123')

    // Use fireEvent.submit to bypass HTML5 native email validation in jsdom
    fireEvent.submit(screen.getByRole('button', { name: /continue/i }).closest('form')!)

    expect(screen.getByText('Invalid email format')).toBeInTheDocument()
  })

  it('validates password minimum length', async () => {
    const user = userEvent.setup()
    renderRegister()

    await user.type(screen.getByPlaceholderText('John'), 'John')
    await user.type(screen.getByPlaceholderText('Smith'), 'Doe')
    await user.type(screen.getByPlaceholderText('Acme Marketing Inc'), 'Acme')
    await user.type(screen.getByPlaceholderText('you@company.com'), 'john@acme.com')
    await user.type(screen.getByPlaceholderText('Minimum 8 characters'), 'short')
    await user.type(screen.getByPlaceholderText('Repeat your password'), 'short')

    await user.click(screen.getByRole('button', { name: /continue/i }))

    expect(screen.getByText('Password must be at least 8 characters')).toBeInTheDocument()
  })

  it('validates password confirmation matches', async () => {
    const user = userEvent.setup()
    renderRegister()

    await user.type(screen.getByPlaceholderText('John'), 'John')
    await user.type(screen.getByPlaceholderText('Smith'), 'Doe')
    await user.type(screen.getByPlaceholderText('Acme Marketing Inc'), 'Acme')
    await user.type(screen.getByPlaceholderText('you@company.com'), 'john@acme.com')
    await user.type(screen.getByPlaceholderText('Minimum 8 characters'), 'password123')
    await user.type(screen.getByPlaceholderText('Repeat your password'), 'different123')

    await user.click(screen.getByRole('button', { name: /continue/i }))

    expect(screen.getByText('Passwords do not match')).toBeInTheDocument()
  })

  it('has a sign in link', () => {
    renderRegister()
    expect(screen.getByText('Already have an account?')).toBeInTheDocument()
    expect(screen.getByText('Sign in')).toBeInTheDocument()
  })

  it('shows terms and privacy links', () => {
    renderRegister()
    expect(screen.getByText('Terms of Service')).toBeInTheDocument()
    expect(screen.getByText('Privacy Policy')).toBeInTheDocument()
  })
})
