/**
 * Dialer Admin API Service
 * Handles admin-only dialer monitoring and rep statistics operations
 */
import axios from 'axios'
import { API_URL } from '../config'

/**
 * Call duration statistics
 */
export interface CallDurationStats {
  avg: number  // Average duration in seconds
  min: number  // Minimum duration
  max: number  // Maximum duration
  avg_ring_time?: number  // Average ring time in seconds
  avg_wait_time?: number  // Average wait time in seconds
  avg_talk_time?: number  // Average talk time in seconds
}

/**
 * Rep dialer session status
 */
export interface RepSessionStatus {
  rep_id: number
  rep_name: string | null
  is_logged_in?: boolean
  dialer_active?: boolean
  dialer_status: string // 'running', 'paused', 'stopped'
  is_available: boolean
  active_calls: number
  current_call?: any
  stats_today?: {
    completed?: number
    transferred?: number
    no_answers?: number
  }
  completed_today?: number
  transferred_today?: number
  no_answers_today?: number
  started_at?: string
  paused_at?: string
  last_call_at?: string  // When the last call was made
  stats_reset_at?: string  // When stats were last reset
  transfer_phone?: string  // Transfer phone number
  selected_age_group?: string  // Age group being targeted: new, recent, older, stale, all
  created_at?: string  // Session creation timestamp
  updated_at?: string  // Session last update timestamp

  // NEW: Rep profile data
  email?: string
  facilities?: string[]
  last_login?: string

  // NEW: Lead metrics
  lead_status_breakdown?: Record<string, number>
  lead_outcome_breakdown?: Record<string, number>

  // NEW: Call metrics
  call_status_breakdown?: Record<string, number>
  call_duration_stats?: CallDurationStats

  // NEW: Calculated metrics
  answer_rate?: number  // Percentage (0-100)
  transfer_success_rate?: number  // Percentage (0-100)
  queue_depth?: number  // Number of leads waiting
}

/**
 * Admin dashboard response with all reps' status
 */
export interface AdminDashboardResponse {
  reps: RepSessionStatus[]
  total_active_calls?: number
  total_completed_today?: number
  total_reps_online?: number
  total_reps_dialing?: number
}

/**
 * Get auth headers with JWT token
 */
const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token')
  return {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  }
}

/**
 * Get all reps' dialer session status (Admin/Rep Admin only)
 * Returns real-time statistics for all active rep dialer sessions
 */
export const getAllRepsStatus = async (): Promise<AdminDashboardResponse> => {
  try {
    const url = `${API_URL}/auto-dialer/admin/reps/status`
    console.debug('[dialerAdminApi] Fetching from:', url)

    const response = await axios.get<AdminDashboardResponse>(
      url,
      getAuthHeaders()
    )

    console.debug('[dialerAdminApi] Success response:', response.data)
    return response.data
  } catch (error: any) {
    console.error('[dialerAdminApi] Error fetching reps status:', {
      status: error.response?.status,
      statusText: error.response?.statusText,
      data: error.response?.data,
      url: error.config?.url,
      message: error.message,
    })
    throw error
  }
}

/**
 * React Query compatible query keys for dialer admin operations
 */
export const dialerAdminQueryKeys = {
  allRepsStatus: ['dialer', 'admin', 'reps-status'] as const,
}
