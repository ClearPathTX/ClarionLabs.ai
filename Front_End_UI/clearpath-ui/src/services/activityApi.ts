/**
 * Activity Monitoring API Service
 * Handles activity tracking, presence, and security event operations
 */
import axios from 'axios';
import { API_URL } from '../config';
import type {
  OnlineUsersResponse,
  ActivityRecord,
  ActivityAnalytics,
  DailyStats,
  SecurityEvent,
  SecuritySummary,
  SecurityEventFilters,
  TopOffendingIP,
  ResolveEventRequest,
  UserDetailedProfile,
  AllUsersListItem,
} from '../types/activity';

// Get auth token from localStorage
const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token');
  return {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  };
};

// =============================================================================
// Online Users / Presence
// =============================================================================

/**
 * Get currently online users (Admin only)
 */
export const getOnlineUsers = async (): Promise<OnlineUsersResponse> => {
  const response = await axios.get<OnlineUsersResponse>(
    `${API_URL}/activity/online-users`,
    getAuthHeaders()
  );
  return response.data;
};

/**
 * Get count of online users
 */
export const getOnlineUserCount = async (): Promise<{ count: number }> => {
  const response = await axios.get<{ count: number }>(
    `${API_URL}/activity/online-users/count`,
    getAuthHeaders()
  );
  return response.data;
};

// =============================================================================
// User Activity
// =============================================================================

/**
 * Get current user's own activity history
 */
export const getMyActivity = async (
  days: number = 7,
  limit: number = 50
): Promise<ActivityRecord[]> => {
  const response = await axios.get<ActivityRecord[]>(
    `${API_URL}/activity/my-activity`,
    {
      ...getAuthHeaders(),
      params: { days, limit },
    }
  );
  return response.data;
};

/**
 * Get specific user's activity history (Admin only)
 */
export const getUserActivity = async (
  userId: number,
  days: number = 7,
  limit: number = 50
): Promise<ActivityRecord[]> => {
  const response = await axios.get<ActivityRecord[]>(
    `${API_URL}/activity/user/${userId}`,
    {
      ...getAuthHeaders(),
      params: { days, limit },
    }
  );
  return response.data;
};

// =============================================================================
// Analytics
// =============================================================================

/**
 * Get comprehensive activity analytics (Admin only)
 */
export const getActivityAnalytics = async (
  days: number = 30
): Promise<ActivityAnalytics> => {
  const response = await axios.get<ActivityAnalytics>(
    `${API_URL}/activity/analytics`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get real-time daily stats from Redis (Admin only)
 */
export const getDailyStats = async (date?: string): Promise<DailyStats> => {
  const response = await axios.get<DailyStats>(
    `${API_URL}/activity/analytics/daily-stats`,
    {
      ...getAuthHeaders(),
      params: date ? { date } : {},
    }
  );
  return response.data;
};

// =============================================================================
// Security Events
// =============================================================================

/**
 * Get security events with optional filters (Admin only)
 */
export const getSecurityEvents = async (
  filters: SecurityEventFilters = {}
): Promise<SecurityEvent[]> => {
  const response = await axios.get<SecurityEvent[]>(
    `${API_URL}/activity/security-events`,
    {
      ...getAuthHeaders(),
      params: {
        event_type: filters.event_type,
        severity: filters.severity,
        is_resolved: filters.is_resolved,
        ip_address: filters.ip_address,
        days: filters.days || 7,
        limit: filters.limit || 50,
        offset: filters.offset || 0,
      },
    }
  );
  return response.data;
};

/**
 * Get security events summary for dashboard (Admin only)
 */
export const getSecuritySummary = async (
  days: number = 7
): Promise<SecuritySummary> => {
  const response = await axios.get<SecuritySummary>(
    `${API_URL}/activity/security-events/summary`,
    {
      ...getAuthHeaders(),
      params: { days },
    }
  );
  return response.data;
};

/**
 * Get unresolved security events (Admin only)
 */
export const getUnresolvedEvents = async (
  severity?: string,
  limit: number = 50
): Promise<SecurityEvent[]> => {
  const response = await axios.get<SecurityEvent[]>(
    `${API_URL}/activity/security-events/unresolved`,
    {
      ...getAuthHeaders(),
      params: { severity, limit },
    }
  );
  return response.data;
};

/**
 * Mark a security event as resolved (Admin only)
 */
export const resolveSecurityEvent = async (
  eventId: number,
  request: ResolveEventRequest = {}
): Promise<SecurityEvent> => {
  const response = await axios.post<SecurityEvent>(
    `${API_URL}/activity/security-events/${eventId}/resolve`,
    request,
    getAuthHeaders()
  );
  return response.data;
};

/**
 * Get IPs with most security events (Admin only)
 */
export const getTopOffendingIPs = async (
  days: number = 7,
  limit: number = 10
): Promise<TopOffendingIP[]> => {
  const response = await axios.get<TopOffendingIP[]>(
    `${API_URL}/activity/security-events/top-ips`,
    {
      ...getAuthHeaders(),
      params: { days, limit },
    }
  );
  return response.data;
};

/**
 * Unblock a blocked IP address (Admin only)
 */
export const unblockIP = async (
  ipAddress: string
): Promise<{ message: string }> => {
  const response = await axios.post<{ message: string }>(
    `${API_URL}/activity/security-events/unblock-ip`,
    null,
    {
      ...getAuthHeaders(),
      params: { ip_address: ipAddress },
    }
  );
  return response.data;
};

// =============================================================================
// Comprehensive User Data
// =============================================================================

/**
 * Get all users with activity stats (Admin only)
 */
export const getAllUsers = async (): Promise<AllUsersListItem[]> => {
  const response = await axios.get<AllUsersListItem[]>(
    `${API_URL}/activity/users`,
    getAuthHeaders()
  );
  return response.data;
};

/**
 * Get comprehensive details for a specific user (Admin only)
 */
export const getUserDetails = async (
  userId: number
): Promise<UserDetailedProfile> => {
  const response = await axios.get<UserDetailedProfile>(
    `${API_URL}/activity/user/${userId}/details`,
    getAuthHeaders()
  );
  return response.data;
};

// =============================================================================
// React Query Hooks (to be used with @tanstack/react-query)
// =============================================================================

export const activityQueryKeys = {
  onlineUsers: ['activity', 'online-users'] as const,
  onlineUserCount: ['activity', 'online-count'] as const,
  myActivity: (days: number) => ['activity', 'my-activity', days] as const,
  userActivity: (userId: number, days: number) =>
    ['activity', 'user', userId, days] as const,
  analytics: (days: number) => ['activity', 'analytics', days] as const,
  dailyStats: (date?: string) => ['activity', 'daily-stats', date] as const,
  securityEvents: (filters: SecurityEventFilters) =>
    ['activity', 'security-events', filters] as const,
  securitySummary: (days: number) =>
    ['activity', 'security-summary', days] as const,
  unresolvedEvents: (severity?: string) =>
    ['activity', 'unresolved', severity] as const,
  topIPs: (days: number) => ['activity', 'top-ips', days] as const,
  allUsers: ['activity', 'all-users'] as const,
  userDetails: (userId: number) => ['activity', 'user-details', userId] as const,
};
