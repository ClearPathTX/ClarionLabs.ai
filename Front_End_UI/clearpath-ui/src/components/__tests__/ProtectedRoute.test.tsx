import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { ProtectedRoute } from '../ProtectedRoute'
import { validInternalToken, validSaaSToken, expiredToken } from '../../test/mocks'

function renderWithRoute(initialPath: string) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <Routes>
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <div>Dashboard Content</div>
            </ProtectedRoute>
          }
        />
        <Route path="/login" element={<div>Login Page</div>} />
        <Route path="/saas/dashboard" element={<div>SaaS Dashboard</div>} />
      </Routes>
    </MemoryRouter>
  )
}

describe('ProtectedRoute', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('renders children when user has valid internal token', () => {
    localStorage.setItem('auth_token', validInternalToken)
    localStorage.setItem('auth_user', JSON.stringify({ id: 1, role: 'admin' }))

    renderWithRoute('/dashboard')

    expect(screen.getByText('Dashboard Content')).toBeInTheDocument()
  })

  it('redirects to /login when no token exists', () => {
    renderWithRoute('/dashboard')

    expect(screen.getByText('Login Page')).toBeInTheDocument()
    expect(screen.queryByText('Dashboard Content')).not.toBeInTheDocument()
  })

  it('redirects to /login when token is expired', () => {
    localStorage.setItem('auth_token', expiredToken)
    localStorage.setItem('auth_user', JSON.stringify({ id: 1, role: 'admin' }))

    renderWithRoute('/dashboard')

    expect(screen.getByText('Login Page')).toBeInTheDocument()
  })

  it('redirects SaaS token users to /saas/dashboard', () => {
    localStorage.setItem('auth_token', validSaaSToken)

    renderWithRoute('/dashboard')

    expect(screen.getByText('SaaS Dashboard')).toBeInTheDocument()
    expect(screen.queryByText('Dashboard Content')).not.toBeInTheDocument()
  })

  it('redirects when is_saas_user marker is set', () => {
    localStorage.setItem('auth_token', validInternalToken)
    localStorage.setItem('is_saas_user', 'true')

    renderWithRoute('/dashboard')

    expect(screen.getByText('SaaS Dashboard')).toBeInTheDocument()
  })
})
