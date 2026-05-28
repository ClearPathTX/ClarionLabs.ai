/**
 * Authentication API service
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'
import { clearCurrentFacility } from './currentFacility'

const API_BASE_URL = API_URL

export interface LoginRequest {
  email: string
  password: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: {
    id: number | string
    email: string
    full_name: string
    is_active: boolean
    role?: string
    company_name?: string
    subscription_tier?: string
    subscription_status?: string
  }
  user_type: 'internal' | 'saas'
}

/** Org-membership snapshot returned by `/auth/me` and `/saas/profile`.
 *
 *  Drives the capability gate. `role` here is the org-membership role
 *  (`owner|admin|manager|rep|biller`) — distinct from `User.role`, which is
 *  the legacy Clarion-internal axis (`clearpath_employee|rep|rep_admin|...`).
 *  All capability checks should read `user.membership?.role`. */
export interface UserMembership {
  organization_id: string
  role: string
  status: string
}

export interface User {
  id: number | string
  email: string
  full_name: string
  is_active: boolean
  /** Legacy Clarion-internal role axis. For RBAC capability gating use
   *  `membership.role` instead. Kept here for the staff/dialer surfaces
   *  that still distinguish `rep` vs `rep_admin` vs `clearpath_employee`. */
  role?: string
  company_name?: string
  subscription_tier?: string
  subscription_status?: string
  is_email_verified?: boolean
  timezone?: string
  /** Server-persisted UI theme preference. ``null`` (or absent) means the
   *  user has not picked one and the client should fall back to localStorage
   *  / its default. */
  theme?: 'light' | 'dark' | null
  deletion_status?: 'pending' | 'cancelled' | 'completed' | 'anonymized' | null
  deletion_scheduled_for?: string | null
  /** ISO 8601 timestamp of the user's previous successful login (the
   *  Postgres `users.last_login` column). Returned by `/auth/me`. The
   *  Phase 7 "What changed" CTA reads this to compute its window. */
  last_login?: string | null
  /** Active org-membership for this user. Populated by the backend join in
   *  `/auth/me`. May be null for users with no active membership (rare;
   *  Clarion-internal accounts not backfilled into an org). */
  membership?: UserMembership | null
}

class AuthApiService {
  private baseUrl: string
  private tokenKey = 'auth_token'
  private userKey = 'auth_user'

  constructor() {
    this.baseUrl = `${API_BASE_URL}/auth`
  }

  /**
   * @deprecated Use `saasApi.login` instead. The `/auth/login` endpoint
   * still routes both internal + SaaS users (this method dispatches
   * storage accordingly based on the response's `user_type`), but the
   * canonical entry point in app code is now `saasApi.login`. This
   * method is kept for the staff-only `Login.tsx` and `ClientLogin.tsx`
   * call sites that have not yet been migrated — see the ticket
   * 86e1ajk9x follow-up to retire those call sites + this method.
   *
   * Login with email and password. Handles both internal and SaaS users.
   */
  async login(email: string, password: string): Promise<LoginResponse> {
    const response = await apiFetch(`${this.baseUrl}/login`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email, password }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Login failed' }))
      const detail = typeof error.detail === 'string' ? error.detail : error.detail?.message || 'Invalid credentials'
      throw new Error(detail)
    }

    const data: LoginResponse = await response.json()

    // Clear any stale facility selection from a previous session on this
    // browser. The FacilityProvider will reconcile from /auth/facilities on
    // mount — for org admins this means landing on 'All facilities' by
    // default, instead of whatever specific facility a prior session left
    // behind (Epic 12).
    clearCurrentFacility()
    try {
      localStorage.removeItem('facility-scope-migrated-v1')
    } catch {
      // localStorage unavailable — best-effort clear, the resolver still
      // does the right thing for new sessions.
    }

    if (data.user_type === 'saas') {
      // Store SaaS user data in saas_* keys
      localStorage.setItem('saas_token', data.access_token)
      localStorage.setItem('saas_user', JSON.stringify({
        user_id: data.user.id,
        email: data.user.email,
        first_name: data.user.full_name.split(' ')[0] || '',
        last_name: data.user.full_name.split(' ').slice(1).join(' ') || '',
        company_name: data.user.company_name,
        subscription_tier: data.user.subscription_tier,
        subscription_status: data.user.subscription_status
      }))
      // Set marker for SaaS user
      localStorage.setItem('is_saas_user', 'true')
      // Wipe legacy/internal keys so multipart endpoints don't pick a stale token.
      localStorage.removeItem('token')
    } else {
      // Store internal user data
      this.setToken(data.access_token)
      this.setUser(data.user as User)
      // Ensure no SaaS markers
      localStorage.removeItem('is_saas_user')
      localStorage.removeItem('saas_token')
      localStorage.removeItem('saas_user')
    }

    return data
  }

  /**
   * Register new user
   */
  async register(email: string, password: string, fullName: string): Promise<LoginResponse> {
    const response = await apiFetch(`${this.baseUrl}/register`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        email,
        password,
        full_name: fullName,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Registration failed' }))
      throw new Error(error.detail || 'Registration failed')
    }

    const data: LoginResponse = await response.json()

    // Store token and user info
    this.setToken(data.access_token)
    this.setUser(data.user)

    return data
  }

  /**
   * Logout user
   * Clears both internal and SaaS user data
   */
  logout(): void {
    // Clear internal user data
    localStorage.removeItem(this.tokenKey)
    localStorage.removeItem(this.userKey)
    // Clear SaaS user data
    localStorage.removeItem('saas_token')
    localStorage.removeItem('saas_user')
    localStorage.removeItem('is_saas_user')
    // Sweep the legacy 'token' key in case anything wrote it.
    localStorage.removeItem('token')
    // Clear the current facility selection so the next user on this
    // browser doesn't inherit it via the X-Facility-Id header (Epic 12).
    clearCurrentFacility()
    // Clear per-session feature probes (e.g. BEN access) so the next
    // user on this browser doesn't inherit them.
    try {
      sessionStorage.removeItem('ben_access_v1')
    } catch {
      // ignore storage unavailable
    }
  }

  /**
   * Get current auth token
   * Checks both internal (auth_token) and SaaS (saas_token) storage
   */
  getToken(): string | null {
    // Check if SaaS user — fall back to internal token if saas_token is missing
    // (handles edge case where is_saas_user marker persists but token was cleared)
    if (localStorage.getItem('is_saas_user') === 'true') {
      return localStorage.getItem('saas_token') || localStorage.getItem(this.tokenKey)
    }
    // Default to internal user token
    return localStorage.getItem(this.tokenKey)
  }

  /**
   * Set auth token
   */
  setToken(token: string): void {
    localStorage.setItem(this.tokenKey, token)
  }

  /**
   * Get current user
   */
  getUser(): User | null {
    const userStr = localStorage.getItem(this.userKey)
    if (!userStr) return null
    try {
      return JSON.parse(userStr)
    } catch {
      return null
    }
  }

  /**
   * Set current user
   */
  setUser(user: User): void {
    localStorage.setItem(this.userKey, JSON.stringify(user))
  }

  /**
   * Check if user is authenticated
   */
  isAuthenticated(): boolean {
    return !!this.getToken()
  }

  /**
   * Check if current user is an internal-org user (not SaaS).
   *
   * Sourced from the stored user record's `user_type` field (set at login
   * from the backend response). Falls back to the legacy `is_saas_user`
   * localStorage marker for sessions that pre-date the user_type field —
   * the marker is still set on SaaS login for backward compat.
   */
  isInternal(): boolean {
    const user = this.getUser()
    const userType = (user as { user_type?: string } | null)?.user_type
    if (userType === 'saas') return false
    if (userType === 'internal') return true
    // Legacy session — fall back to the marker.
    return localStorage.getItem('is_saas_user') !== 'true'
  }

  /**
   * Inverse of `isInternal()` — kept as a dedicated helper so callers
   * don't open-code `localStorage.getItem('is_saas_user')` directly.
   * The marker is still set on SaaS login as a transitional safety net;
   * read it ONLY through this method so we can drop the marker entirely
   * in a future pass.
   */
  isSaaS(): boolean {
    return !this.isInternal()
  }

  /**
   * Check if current user is admin
   * SECURITY: Users must have explicit 'admin' role - no defaults
   */
  isAdmin(): boolean {
    const user = this.getUser()
    return user?.role === 'admin' || user?.role === 'owner'
  }

  /**
   * Check if current user is a true "client" account with no app access.
   *
   * The legacy `User.role === 'client'` value was set on a) genuine
   * limited-access client accounts AND b) every SaaS tenant by default
   * (it's the User model column default). After PR 1's
   * `repairLegacySession()` started hydrating `auth_user` from `/auth/me`
   * for SaaS users too, this method began incorrectly returning `true`
   * for all SaaS tenants — hiding the BEN widget and other surfaces.
   *
   * The right test: a "client" account is one with `User.role === 'client'`
   * AND `user_type === 'internal'`. SaaS tenants are `user_type === 'saas'`
   * and have access to everything their org membership permits.
   */
  isClient(): boolean {
    const user = this.getUser() as { role?: string; user_type?: string } | null
    if (!user) return false
    if (user.role !== 'client') return false
    // SaaS tenants default to `role: 'client'` on the users table but are
    // full app users — they're not the "client" axis this method gates on.
    return user.user_type !== 'saas'
  }

  /**
   * Check if current user is a dialer rep (only sees Auto-Dialer)
   */
  isRep(): boolean {
    const user = this.getUser()
    return user?.role === 'rep' || user?.role === 'rep_admin'
  }

  /**
   * Check if current user is a rep admin (can control dialer settings)
   */
  isRepAdmin(): boolean {
    const user = this.getUser()
    return user?.role === 'rep_admin'
  }

  /**
   * Check if current user is media generator only (only sees Media Generator)
   */
  isMediaGenerator(): boolean {
    const user = this.getUser()
    return user?.role === 'media_generator'
  }

  /**
   * Repair a legacy session shape on app boot.
   *
   * Sessions issued before `user_type` was added to the user record only
   * carry the `is_saas_user` marker. Now that we route everything through
   * `authApi.isInternal()` / `isSaaS()` which prefer `user_type`, those
   * legacy sessions still work via the marker fallback — but they're
   * fragile (the marker is being retired).
   *
   * This method is called once on app mount. If it finds a token but
   * the cached user record lacks `user_type`, it transparently re-fetches
   * the profile and replaces the cached record. No re-login required.
   *
   * Failures are swallowed: if the token is actually invalid, the next
   * authenticated request will 401 and the existing logout flow handles it.
   *
   * Idempotent — safe to call on every mount; bails out fast if the
   * session is already in the new shape.
   */
  async repairLegacySession(): Promise<void> {
    try {
      const token = this.getToken()
      if (!token) return
      const cached = this.getUser() as { user_type?: string } | null
      if (cached?.user_type) return  // already in the new shape
      // Try the unified /auth/me — it accepts either internal or saas tokens
      // and returns a user record carrying user_type.
      const fresh = await this.getCurrentUser()
      this.setUser(fresh)
      // Bust per-session feature probes so they re-evaluate against the
      // refreshed user shape. The BEN widget caches a `denied` result when
      // its probe 403s; if the session refresh just changed who we are
      // (e.g. user_type became known, membership populated), the old probe
      // result is stale.
      try {
        sessionStorage.removeItem('ben_access_v1')
        sessionStorage.removeItem('ben_access_v2')
        sessionStorage.removeItem('ben_access_v3')
      } catch {
        // ignore
      }
    } catch {
      // Token may be stale; let the next authenticated request handle it.
    }
  }

  /**
   * Get current user info from API
   */
  async getCurrentUser(): Promise<User> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/me`, {
      headers: {
        'Authorization': `Bearer ${token}`,
      },
    })

    if (!response.ok) {
      throw new Error('Failed to get user info')
    }

    return response.json()
  }

  /**
   * Change password for current user
   */
  async changePassword(currentPassword: string, newPassword: string): Promise<void> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/change-password`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to change password' }))
      throw new Error(error.detail || 'Failed to change password')
    }
  }

  /**
   * Update user profile (partial: full_name and/or timezone).
   *
   * SaaS callers can pass an explicit `token` so the same helper works for both
   * auth modes — the User table is unified, and `/auth/me` accepts either token.
   * When the call is the SaaS one, `setUser` is skipped to avoid clobbering the
   * SaaS-specific cached profile.
   */
  async updateProfile(
    updates: { full_name?: string; timezone?: string; theme?: 'light' | 'dark' | null },
    options?: { token?: string },
  ): Promise<User> {
    const token = options?.token ?? this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/me`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify(updates),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update profile' }))
      throw new Error(error.detail || 'Failed to update profile')
    }

    const updatedUser = await response.json()
    if (!options?.token) {
      this.setUser(updatedUser)
    }
    return updatedUser
  }

  // =============================================================================
  // PASSWORD RESET
  // =============================================================================

  /**
   * Request password reset email
   */
  async forgotPassword(email: string): Promise<{ message: string }> {
    const response = await apiFetch(`${this.baseUrl}/forgot-password`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email }),
    })

    return response.json()
  }

  /**
   * Validate a password reset token
   */
  async validateResetToken(token: string): Promise<{ valid: boolean; email?: string }> {
    const response = await apiFetch(`${this.baseUrl}/validate-reset-token`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ token }),
    })

    return response.json()
  }

  /**
   * Reset password using token
   */
  async resetPassword(token: string, newPassword: string): Promise<{ message: string }> {
    const response = await apiFetch(`${this.baseUrl}/reset-password`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ token, new_password: newPassword }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to reset password' }))
      throw new Error(error.detail || 'Failed to reset password')
    }

    return response.json()
  }

  // =============================================================================
  // REP ACCOUNT MANAGEMENT (Admin Only)
  // =============================================================================

  /**
   * Create a new rep account (admin only)
   */
  async createRep(email: string, password: string, fullName: string): Promise<RepAccount> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/reps`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify({
        email,
        password,
        full_name: fullName,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create rep account' }))
      throw new Error(error.detail || 'Failed to create rep account')
    }

    return response.json()
  }

  /**
   * List all rep accounts (admin only)
   */
  async listReps(): Promise<RepAccount[]> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/reps`, {
      headers: {
        'Authorization': `Bearer ${token}`,
      },
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to list reps' }))
      throw new Error(error.detail || 'Failed to list reps')
    }

    return response.json()
  }

  /**
   * Update a rep account (admin only)
   */
  async updateRep(repId: number, updates: { full_name?: string; is_active?: boolean; password?: string }): Promise<RepAccount> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/reps/${repId}`, {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify(updates),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update rep' }))
      throw new Error(error.detail || 'Failed to update rep')
    }

    return response.json()
  }

  /**
   * Delete a rep account (admin only)
   */
  async deleteRep(repId: number): Promise<void> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await apiFetch(`${this.baseUrl}/reps/${repId}`, {
      method: 'DELETE',
      headers: {
        'Authorization': `Bearer ${token}`,
      },
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to delete rep' }))
      throw new Error(error.detail || 'Failed to delete rep')
    }
  }
}

export interface RepAccount {
  id: number
  email: string
  full_name: string | null
  is_active: boolean
  role: string
  created_at: string
}

// Export singleton instance
export const authApi = new AuthApiService()
