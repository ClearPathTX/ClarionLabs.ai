/**
 * Authentication API service
 */
import { API_URL } from '../config'

const API_BASE_URL = API_URL

export interface LoginRequest {
  email: string
  password: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: {
    id: number
    email: string
    full_name: string
    is_active: boolean
    role?: string
    allowed_campaign_ids?: number[]
    allowed_customer_ids?: string[]
  }
}

export interface User {
  id: number
  email: string
  full_name: string
  is_active: boolean
  role?: string
  allowed_campaign_ids?: number[]
  allowed_customer_ids?: string[]
}

class AuthApiService {
  private baseUrl: string
  private tokenKey = 'auth_token'
  private userKey = 'auth_user'

  constructor() {
    this.baseUrl = `${API_BASE_URL}/auth`
  }

  /**
   * Login with email and password
   */
  async login(email: string, password: string): Promise<LoginResponse> {
    const response = await fetch(`${this.baseUrl}/login`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email, password }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Login failed' }))
      throw new Error(error.detail || 'Invalid credentials')
    }

    const data: LoginResponse = await response.json()

    // Store token and user info
    this.setToken(data.access_token)
    this.setUser(data.user)

    return data
  }

  /**
   * Register new user
   */
  async register(email: string, password: string, fullName: string): Promise<LoginResponse> {
    const response = await fetch(`${this.baseUrl}/register`, {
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
   */
  logout(): void {
    localStorage.removeItem(this.tokenKey)
    localStorage.removeItem(this.userKey)
  }

  /**
   * Get current auth token
   */
  getToken(): string | null {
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
   * Check if current user is admin
   */
  isAdmin(): boolean {
    const user = this.getUser()
    return user?.role === 'admin' || !user?.role // Default to admin if role not set
  }

  /**
   * Check if current user is client
   */
  isClient(): boolean {
    const user = this.getUser()
    return user?.role === 'client'
  }

  /**
   * Get allowed campaign IDs for current user
   */
  getAllowedCampaignIds(): number[] | null {
    const user = this.getUser()
    if (!user) return null
    if (this.isAdmin()) return null // Admins can see all
    return user.allowed_campaign_ids || []
  }

  /**
   * Get current user info from API
   */
  async getCurrentUser(): Promise<User> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await fetch(`${this.baseUrl}/me`, {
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

    const response = await fetch(`${this.baseUrl}/change-password`, {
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
   * Update user profile
   */
  async updateProfile(fullName: string): Promise<User> {
    const token = this.getToken()
    if (!token) {
      throw new Error('Not authenticated')
    }

    const response = await fetch(`${this.baseUrl}/me`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify({
        full_name: fullName,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update profile' }))
      throw new Error(error.detail || 'Failed to update profile')
    }

    const updatedUser = await response.json()
    this.setUser(updatedUser)
    return updatedUser
  }
}

// Export singleton instance
export const authApi = new AuthApiService()
