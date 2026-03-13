import { describe, it, expect, vi, beforeEach } from 'vitest'
import { authApi } from '../authApi'
import {
  mockInternalUser,
  mockSaaSUser,
  mockInternalLoginResponse,
  mockSaaSLoginResponse,
  mockFetchResponse,
} from '../../test/mocks'

describe('AuthApiService', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
  })

  // -------------------------------------------------------------------------
  // login
  // -------------------------------------------------------------------------
  describe('login', () => {
    it('stores internal user token and user data on success', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockInternalLoginResponse)
      )

      const response = await authApi.login('admin@clearpathtx.com', 'password')

      expect(response.user_type).toBe('internal')
      expect(localStorage.getItem('auth_token')).toBe(mockInternalLoginResponse.access_token)
      expect(JSON.parse(localStorage.getItem('auth_user')!)).toEqual(mockInternalUser)
      // SaaS markers should be cleared
      expect(localStorage.getItem('is_saas_user')).toBeNull()
      expect(localStorage.getItem('saas_token')).toBeNull()
    })

    it('stores SaaS user data in saas_* keys', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockSaaSLoginResponse)
      )

      const response = await authApi.login('saas@company.com', 'password')

      expect(response.user_type).toBe('saas')
      expect(localStorage.getItem('saas_token')).toBe(mockSaaSLoginResponse.access_token)
      expect(localStorage.getItem('is_saas_user')).toBe('true')
      expect(JSON.parse(localStorage.getItem('saas_user')!).email).toBe('saas@company.com')
    })

    it('throws on invalid credentials', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ detail: 'Incorrect email or password' }, 401)
      )

      await expect(authApi.login('bad@email.com', 'wrong')).rejects.toThrow(
        'Incorrect email or password'
      )
    })

    it('sends correct request body', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockInternalLoginResponse)
      )

      await authApi.login('test@test.com', 'secret123')

      const [url, options] = fetchSpy.mock.calls[0]
      expect(url).toContain('/auth/login')
      expect(options?.method).toBe('POST')
      expect(JSON.parse(options?.body as string)).toEqual({
        email: 'test@test.com',
        password: 'secret123',
      })
    })
  })

  // -------------------------------------------------------------------------
  // register
  // -------------------------------------------------------------------------
  describe('register', () => {
    it('stores token and user on success', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockInternalLoginResponse)
      )

      await authApi.register('new@test.com', 'pass1234', 'New User')

      expect(localStorage.getItem('auth_token')).toBe(mockInternalLoginResponse.access_token)
    })

    it('throws on duplicate email', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ detail: 'Email already registered' }, 400)
      )

      await expect(
        authApi.register('existing@test.com', 'pass1234', 'Existing')
      ).rejects.toThrow('Email already registered')
    })
  })

  // -------------------------------------------------------------------------
  // logout
  // -------------------------------------------------------------------------
  describe('logout', () => {
    it('clears all auth data from localStorage', () => {
      localStorage.setItem('auth_token', 'tok123')
      localStorage.setItem('auth_user', JSON.stringify(mockInternalUser))
      localStorage.setItem('saas_token', 'saas_tok')
      localStorage.setItem('saas_user', '{}')
      localStorage.setItem('is_saas_user', 'true')

      authApi.logout()

      expect(localStorage.getItem('auth_token')).toBeNull()
      expect(localStorage.getItem('auth_user')).toBeNull()
      expect(localStorage.getItem('saas_token')).toBeNull()
      expect(localStorage.getItem('saas_user')).toBeNull()
      expect(localStorage.getItem('is_saas_user')).toBeNull()
    })
  })

  // -------------------------------------------------------------------------
  // getToken
  // -------------------------------------------------------------------------
  describe('getToken', () => {
    it('returns internal token by default', () => {
      localStorage.setItem('auth_token', 'internal_tok')
      expect(authApi.getToken()).toBe('internal_tok')
    })

    it('returns saas token when is_saas_user is set', () => {
      localStorage.setItem('auth_token', 'internal_tok')
      localStorage.setItem('saas_token', 'saas_tok')
      localStorage.setItem('is_saas_user', 'true')
      expect(authApi.getToken()).toBe('saas_tok')
    })

    it('returns null when no token exists', () => {
      expect(authApi.getToken()).toBeNull()
    })
  })

  // -------------------------------------------------------------------------
  // getUser / setUser
  // -------------------------------------------------------------------------
  describe('getUser / setUser', () => {
    it('returns parsed user from localStorage', () => {
      authApi.setUser(mockInternalUser)
      expect(authApi.getUser()).toEqual(mockInternalUser)
    })

    it('returns null when no user stored', () => {
      expect(authApi.getUser()).toBeNull()
    })

    it('returns null for invalid JSON', () => {
      localStorage.setItem('auth_user', '{invalid')
      expect(authApi.getUser()).toBeNull()
    })
  })

  // -------------------------------------------------------------------------
  // isAuthenticated
  // -------------------------------------------------------------------------
  describe('isAuthenticated', () => {
    it('returns true when token exists', () => {
      localStorage.setItem('auth_token', 'tok')
      expect(authApi.isAuthenticated()).toBe(true)
    })

    it('returns false when no token', () => {
      expect(authApi.isAuthenticated()).toBe(false)
    })
  })

  // -------------------------------------------------------------------------
  // Role checks
  // -------------------------------------------------------------------------
  describe('role checks', () => {
    it('isAdmin returns true for admin role', () => {
      authApi.setUser({ ...mockInternalUser, role: 'admin' })
      expect(authApi.isAdmin()).toBe(true)
    })

    it('isAdmin returns false for non-admin', () => {
      authApi.setUser({ ...mockInternalUser, role: 'rep' })
      expect(authApi.isAdmin()).toBe(false)
    })

    it('isAdmin returns false when no user', () => {
      expect(authApi.isAdmin()).toBe(false)
    })

    it('isClient returns true for client role', () => {
      authApi.setUser({ ...mockInternalUser, role: 'client' })
      expect(authApi.isClient()).toBe(true)
    })

    it('isRep returns true for rep role', () => {
      authApi.setUser({ ...mockInternalUser, role: 'rep' })
      expect(authApi.isRep()).toBe(true)
    })

    it('isRep returns true for rep_admin role', () => {
      authApi.setUser({ ...mockInternalUser, role: 'rep_admin' })
      expect(authApi.isRep()).toBe(true)
    })

    it('isRepAdmin only returns true for rep_admin', () => {
      authApi.setUser({ ...mockInternalUser, role: 'rep_admin' })
      expect(authApi.isRepAdmin()).toBe(true)

      authApi.setUser({ ...mockInternalUser, role: 'rep' })
      expect(authApi.isRepAdmin()).toBe(false)
    })

    it('isMediaGenerator returns true for media_generator role', () => {
      authApi.setUser({ ...mockInternalUser, role: 'media_generator' })
      expect(authApi.isMediaGenerator()).toBe(true)
    })
  })

  // -------------------------------------------------------------------------
  // getCurrentUser
  // -------------------------------------------------------------------------
  describe('getCurrentUser', () => {
    it('fetches user from API with auth header', async () => {
      localStorage.setItem('auth_token', 'tok123')
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse(mockInternalUser)
      )

      const user = await authApi.getCurrentUser()

      expect(user).toEqual(mockInternalUser)
      const [, options] = vi.mocked(fetch).mock.calls[0]
      expect(options?.headers).toEqual(
        expect.objectContaining({ Authorization: 'Bearer tok123' })
      )
    })

    it('throws when not authenticated', async () => {
      await expect(authApi.getCurrentUser()).rejects.toThrow('Not authenticated')
    })
  })

  // -------------------------------------------------------------------------
  // changePassword
  // -------------------------------------------------------------------------
  describe('changePassword', () => {
    it('sends current and new password', async () => {
      localStorage.setItem('auth_token', 'tok')
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({}, 200)
      )

      await authApi.changePassword('old123', 'new456')

      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string)
      expect(body.current_password).toBe('old123')
      expect(body.new_password).toBe('new456')
    })

    it('throws when not authenticated', async () => {
      await expect(authApi.changePassword('a', 'b')).rejects.toThrow('Not authenticated')
    })
  })

  // -------------------------------------------------------------------------
  // forgotPassword
  // -------------------------------------------------------------------------
  describe('forgotPassword', () => {
    it('sends email to forgot-password endpoint', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ message: 'If an account exists, a reset link has been sent.' })
      )

      await authApi.forgotPassword('user@test.com')

      expect(fetchSpy.mock.calls[0][0]).toContain('/auth/forgot-password')
      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string)
      expect(body.email).toBe('user@test.com')
    })
  })

  // -------------------------------------------------------------------------
  // resetPassword
  // -------------------------------------------------------------------------
  describe('resetPassword', () => {
    it('sends token and new password', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ message: 'Password has been reset' })
      )

      await authApi.resetPassword('reset-tok-123', 'newpass456')

      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string)
      expect(body.token).toBe('reset-tok-123')
      expect(body.new_password).toBe('newpass456')
    })

    it('throws on invalid/expired token', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ detail: 'Invalid or expired reset token' }, 400)
      )

      await expect(authApi.resetPassword('bad-tok', 'pass')).rejects.toThrow(
        'Invalid or expired reset token'
      )
    })
  })

  // -------------------------------------------------------------------------
  // Rep management (admin only)
  // -------------------------------------------------------------------------
  describe('rep management', () => {
    beforeEach(() => {
      localStorage.setItem('auth_token', 'admin-tok')
    })

    it('createRep sends correct payload', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({ id: 99, email: 'rep@test.com', full_name: 'New Rep', is_active: true, role: 'rep', created_at: '' })
      )

      await authApi.createRep('rep@test.com', 'pass123', 'New Rep')

      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string)
      expect(body).toEqual({ email: 'rep@test.com', password: 'pass123', full_name: 'New Rep' })
    })

    it('listReps calls GET /auth/reps', async () => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse([])
      )

      await authApi.listReps()

      expect(vi.mocked(fetch).mock.calls[0][0]).toContain('/auth/reps')
    })

    it('deleteRep calls DELETE /auth/reps/:id', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        mockFetchResponse({}, 200)
      )

      await authApi.deleteRep(42)

      expect(fetchSpy.mock.calls[0][0]).toContain('/auth/reps/42')
      expect(fetchSpy.mock.calls[0][1]?.method).toBe('DELETE')
    })
  })
})
