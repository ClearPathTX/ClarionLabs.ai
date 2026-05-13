/**
 * API service for notifications and email management
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const API_BASE = API_URL;

interface EmailPreference {
  id: number;
  user_id: number;
  email: string;
  is_primary: boolean;
  is_verified: boolean;
  email_notifications_enabled: boolean;
  campaign_alerts_enabled: boolean;
  weekly_digest_enabled: boolean;
  created_at: string;
}

interface CampaignAlert {
  id: number;
  user_id: number;
  campaign_id: number;  // REQUIRED
  campaign_name: string;  // REQUIRED
  alert_type: string;
  threshold_value: number;
  comparison_operator: string;
  is_active: boolean;
  notification_method: string;
  created_at: string;
  updated_at: string;
}

interface Notification {
  id: number;
  title: string;
  message: string;
  notification_type: string;
  severity: string;
  is_read: boolean;
  related_campaign_id?: number;
  extra_data?: any;
  created_at: string;
  read_at?: string;
}

interface NotificationStats {
  total: number;
  unread: number;
  by_type: Record<string, number>;
}

// Phase 6 — sidebar inbox badge payload. Mirrors AnomalyUnreadSummary
// in app/routes/notification_api.py.
interface AnomalyUnreadSummary {
  count: number;
  latest_severity?: string | null;
  oldest_unread_at?: string | null;
}

interface CampaignOption {
  campaign_id: number;
  campaign_name: string;
  total_records: number;
}

interface CampaignMetrics {
  total_impressions: number;
  total_clicks: number;
  total_conversions: number;
  avg_ctr: number;
  avg_cpc: number;
  avg_roas: number;
  total_records: number;
  ad_group_count: number;
  date_range_start: string;
  date_range_end: string;
}

interface CampaignDetail {
  campaign_id: number;
  campaign_name: string;
  metrics: CampaignMetrics;
  alerts: CampaignAlert[];
  has_active_alerts: boolean;
  total_alerts: number;
}

const getAuthHeaders = () => {
  const token = localStorage.getItem('auth_token');
  return {
    'Content-Type': 'application/json',
    ...(token && { 'Authorization': `Bearer ${token}` })
  };
};

const notificationApi = {
  // Email Preferences
  async getEmailPreferences(): Promise<EmailPreference[]> {
    const response = await apiFetch(`${API_BASE}/notifications/emails`, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch email preferences');
    return response.json();
  },

  async addEmailPreference(email: string, isPrimary: boolean = false): Promise<EmailPreference> {
    const response = await apiFetch(`${API_BASE}/notifications/emails`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ email, is_primary: isPrimary })
    });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || 'Failed to add email');
    }
    return response.json();
  },

  async updateEmailPreference(
    emailId: number,
    updates: {
      email_notifications_enabled?: boolean;
      campaign_alerts_enabled?: boolean;
      weekly_digest_enabled?: boolean;
    }
  ): Promise<EmailPreference> {
    const response = await apiFetch(`${API_BASE}/notifications/emails/${emailId}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify(updates)
    });
    if (!response.ok) throw new Error('Failed to update email preference');
    return response.json();
  },

  async deleteEmailPreference(emailId: number): Promise<void> {
    const response = await apiFetch(`${API_BASE}/notifications/emails/${emailId}`, {
      method: 'DELETE',
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to delete email');
  },

  async verifyEmail(token: string): Promise<{ message: string }> {
    const response = await apiFetch(`${API_BASE}/notifications/emails/verify/${token}`, {
      method: 'POST',
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to verify email');
    return response.json();
  },

  // Campaigns
  async getAvailableCampaigns(): Promise<CampaignOption[]> {
    const response = await apiFetch(`${API_BASE}/notifications/campaigns`, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch campaigns');
    return response.json();
  },

  async getCampaignsWithDetails(): Promise<CampaignDetail[]> {
    const response = await apiFetch(`${API_BASE}/notifications/campaigns/details`, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch campaign details');
    return response.json();
  },

  async getCampaignDetails(campaignId: number): Promise<CampaignDetail> {
    const response = await apiFetch(`${API_BASE}/notifications/campaigns/${campaignId}/details`, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch campaign details');
    return response.json();
  },

  // Campaign Alerts
  async getCampaignAlerts(activeOnly: boolean = false): Promise<CampaignAlert[]> {
    const url = activeOnly
      ? `${API_BASE}/notifications/alerts?active_only=true`
      : `${API_BASE}/notifications/alerts`;

    const response = await apiFetch(url, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch campaign alerts');
    return response.json();
  },

  async createCampaignAlert(alert: {
    campaign_id: number;  // REQUIRED
    campaign_name: string;  // REQUIRED
    alert_type: string;
    threshold_value: number;
    comparison_operator: string;
    notification_method?: string;
  }): Promise<CampaignAlert> {
    const response = await apiFetch(`${API_BASE}/notifications/alerts`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(alert)
    });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || 'Failed to create alert');
    }
    return response.json();
  },

  async updateCampaignAlert(
    alertId: number,
    updates: {
      threshold_value?: number;
      is_active?: boolean;
      notification_method?: string;
    }
  ): Promise<CampaignAlert> {
    const response = await apiFetch(`${API_BASE}/notifications/alerts/${alertId}`, {
      method: 'PATCH',
      headers: getAuthHeaders(),
      body: JSON.stringify(updates)
    });
    if (!response.ok) throw new Error('Failed to update alert');
    return response.json();
  },

  async deleteCampaignAlert(alertId: number): Promise<void> {
    const response = await apiFetch(`${API_BASE}/notifications/alerts/${alertId}`, {
      method: 'DELETE',
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to delete alert');
  },

  // Notifications
  async getNotifications(
    limit: number = 50,
    unreadOnly: boolean = false,
    notificationType?: string
  ): Promise<Notification[]> {
    const params = new URLSearchParams({
      limit: limit.toString(),
      ...(unreadOnly && { unread_only: 'true' }),
      ...(notificationType && { notification_type: notificationType })
    });

    const response = await apiFetch(`${API_BASE}/notifications/?${params}`, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch notifications');
    return response.json();
  },

  async getNotificationStats(): Promise<NotificationStats> {
    const response = await apiFetch(`${API_BASE}/notifications/stats`, {
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to fetch notification stats');
    return response.json();
  },

  async markNotificationRead(notificationId: number): Promise<Notification> {
    const response = await apiFetch(`${API_BASE}/notifications/${notificationId}/read`, {
      method: 'PATCH',
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to mark notification as read');
    return response.json();
  },

  async markAllNotificationsRead(): Promise<{ message: string }> {
    const response = await apiFetch(`${API_BASE}/notifications/mark-all-read`, {
      method: 'POST',
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to mark all notifications as read');
    return response.json();
  },

  async deleteNotification(notificationId: number): Promise<void> {
    const response = await apiFetch(`${API_BASE}/notifications/${notificationId}`, {
      method: 'DELETE',
      headers: getAuthHeaders()
    });
    if (!response.ok) throw new Error('Failed to delete notification');
  },

  // Phase 6 — proactive anomaly inbox helpers.
  async listAnomalies(limit: number = 20): Promise<Notification[]> {
    return this.getNotifications(limit, false, 'anomaly_detected');
  },

  async getAnomalyUnreadSummary(): Promise<AnomalyUnreadSummary> {
    const response = await apiFetch(
      `${API_BASE}/notifications/anomalies/unread-summary`,
      { headers: getAuthHeaders() }
    );
    if (!response.ok) throw new Error('Failed to fetch anomaly summary');
    return response.json();
  },
};

export default notificationApi;
export {
  type EmailPreference,
  type CampaignAlert,
  type Notification,
  type NotificationStats,
  type CampaignOption,
  type CampaignMetrics,
  type CampaignDetail,
  type AnomalyUnreadSummary
};
