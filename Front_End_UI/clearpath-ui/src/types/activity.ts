/**
 * Activity Monitoring Types
 * TypeScript interfaces for user activity tracking, presence, and security events
 */

// =============================================================================
// Online Users / Presence
// =============================================================================

export interface OnlineUser {
  user_id: number;
  email: string | null;
  full_name: string | null;
  last_seen: string;
  current_page: string;
  ip_address: string;
}

export interface OnlineUsersResponse {
  count: number;
  users: OnlineUser[];
}

// =============================================================================
// Activity Records
// =============================================================================

export interface ActivityRecord {
  id: number;
  user_id: number | null;
  endpoint: string;
  method: string;
  status_code: number | null;
  response_time_ms: number | null;
  ip_address: string | null;
  resource_type: string | null;
  resource_id: string | null;
  created_at: string;
}

// =============================================================================
// Analytics
// =============================================================================

export interface DailyActiveUsers {
  date: string;
  count: number;
}

export interface EndpointUsage {
  endpoint: string;
  count: number;
  avg_response_ms: number | null;
}

export interface ActivityAnalytics {
  period_days: number;
  total_requests: number;
  unique_users: number;
  avg_response_time_ms: number | null;
  error_rate_percent: number;
  daily_active_users: DailyActiveUsers[];
  top_endpoints: EndpointUsage[];
}

export interface DailyStats {
  date: string;
  requests: number;
  unique_users: number;
}

// =============================================================================
// Security Events
// =============================================================================

export type SecurityEventType =
  | 'failed_login'
  | 'rate_limit_exceeded'
  | 'suspicious_activity'
  | 'new_ip_address'
  | 'bulk_export'
  | 'admin_action'
  | 'unusual_hours'
  | 'account_locked';

export type SecuritySeverity = 'low' | 'medium' | 'high' | 'critical';

export interface SecurityEvent {
  id: number;
  user_id: number | null;
  event_type: SecurityEventType;
  severity: SecuritySeverity;
  ip_address: string;
  user_agent: string | null;
  endpoint: string | null;
  description: string | null;
  metadata: Record<string, unknown> | null;
  is_resolved: boolean;
  resolved_at: string | null;
  resolved_by: number | null;
  resolution_notes: string | null;
  created_at: string;
}

export interface SecuritySummary {
  period_days: number;
  total_events: number;
  total_unresolved: number;
  by_severity: Record<SecuritySeverity, number>;
  by_type: Record<SecurityEventType, number>;
  unresolved_by_severity: Record<SecuritySeverity, number>;
}

export interface TopOffendingIP {
  ip_address: string;
  event_count: number;
}

// =============================================================================
// API Request/Response Types
// =============================================================================

export interface SecurityEventFilters {
  event_type?: SecurityEventType;
  severity?: SecuritySeverity;
  is_resolved?: boolean;
  ip_address?: string;
  days?: number;
  limit?: number;
  offset?: number;
}

export interface ResolveEventRequest {
  resolution_notes?: string;
}

// =============================================================================
// Comprehensive User Data
// =============================================================================

export interface EndpointUsageDetail {
  endpoint: string;
  count: number;
  percentage: number;
}

export interface HourlyActivity {
  hour: number;
  count: number;
}

export interface RecentIPInfo {
  ip_address: string;
  last_used: string;
  request_count: number;
}

export interface ConversationSummary {
  id: number;
  title: string;
  created_at: string | null;
  updated_at: string | null;
  message_count: number;
  last_message_preview: string | null;
  is_pinned: boolean;
  is_archived: boolean;
}

export interface ActivityLogItem {
  id: number;
  endpoint: string;
  method: string;
  status_code: number | null;
  response_time_ms: number | null;
  ip_address: string | null;
  resource_type: string | null;
  resource_id: string | null;
  created_at: string | null;
}

export interface UserSecurityEventSummary {
  id: number;
  event_type: string;
  severity: SecuritySeverity;
  ip_address: string;
  endpoint: string | null;
  description: string | null;
  is_resolved: boolean;
  created_at: string | null;
  resolved_at: string | null;
}

export interface UserDetailedProfile {
  // Basic Info
  id: number;
  email: string;
  full_name: string | null;
  role: string;
  is_active: boolean;
  is_superuser: boolean;
  created_at: string;
  updated_at: string | null;
  last_login: string | null;

  // Facility Info (for B.E.N.)
  facility_name: string | null;
  facility_npi: string | null;
  facility_taxonomy: string | null;
  facility_address: string | null;
  facility_phone: string | null;
  facility_tax_id: string | null;

  // Access Permissions
  allowed_campaign_ids: number[] | null;
  allowed_customer_ids: number[] | null;

  // Activity Stats
  total_requests_all_time: number;
  total_requests_30_days: number;
  total_requests_7_days: number;
  total_requests_today: number;
  first_activity: string | null;
  last_activity: string | null;

  // Usage Patterns
  most_used_endpoints: EndpointUsageDetail[];
  peak_activity_hours: HourlyActivity[];
  avg_requests_per_day: number;
  days_active: number;

  // Device/Browser Info
  browsers_used: string[];
  devices_used: string[];

  // Security Info
  unique_ips_used: number;
  recent_ips: RecentIPInfo[];
  login_attempts_30_days: number;
  failed_login_attempts_30_days: number;
  security_events_count: number;
  security_events_by_type: Record<string, number>;
  last_security_event: string | null;

  // Enhanced Security Data
  unresolved_security_events_count: number;
  critical_security_events_count: number;
  high_security_events_count: number;
  rate_limit_violations_30_days: number;
  recent_security_events: UserSecurityEventSummary[];

  // Session Info
  is_currently_online: boolean;
  current_page: string | null;
  current_ip: string | null;
  last_seen: string | null;

  // Resource Usage
  conversations_count: number;
  resources_accessed: Record<string, number>;

  // Conversations & Activity
  recent_conversations: ConversationSummary[];
  recent_activity: ActivityLogItem[];

  // Performance Metrics
  avg_response_time_ms: number | null;
  error_rate_percent: number;
  error_count_30_days: number;
  success_count_30_days: number;

  // Engagement Metrics
  activity_trend: 'increasing' | 'decreasing' | 'stable';
  activity_trend_percent: number;
  activity_rank: number;
  total_users_count: number;
  days_since_last_active: number | null;

  // HTTP Method Breakdown
  http_methods_breakdown: Record<string, number>;
}

export interface AllUsersListItem {
  id: number;
  email: string;
  full_name: string | null;
  role: string;
  is_active: boolean;
  created_at: string;
  last_login: string | null;
  is_online: boolean;
  total_requests_7_days: number;
  last_activity: string | null;
}
