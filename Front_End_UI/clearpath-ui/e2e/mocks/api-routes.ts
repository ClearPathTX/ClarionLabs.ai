/**
 * Playwright route interception for all API endpoints.
 * Mocks backend responses so tests run without a live server.
 *
 * IMPORTANT: Playwright routes match in REVERSE registration order (last registered = first matched).
 * Within each section, register BROAD patterns FIRST (lowest priority),
 * then NARROW/SPECIFIC patterns LAST (highest priority).
 *
 * API calls go to http://localhost:8000 (production build fallback).
 * Page navigation goes to http://localhost:4173 (vite preview).
 * We ONLY intercept localhost:8000 to avoid catching page navigations.
 */
import type { Page } from '@playwright/test';
import * as data from '../fixtures/mock-data';

const API = 'http://localhost:8000';

export async function mockAllApiRoutes(page: Page) {
  // =============================================
  // CATCH-ALL — registered first (lowest priority)
  // =============================================
  await page.route(`${API}/**`, (route) =>
    route.fulfill({ status: 200, json: {} })
  );

  // =============================================
  // SPECIFIC ROUTES — registered after catch-all (higher priority)
  // Within each section: broad FIRST, narrow LAST
  // =============================================

  // ---- Auth ----
  await page.route(`${API}/auth/login`, (route) =>
    route.fulfill({ json: data.mockLoginResponse })
  );
  await page.route(`${API}/auth/me`, (route) =>
    route.fulfill({ json: data.mockUser })
  );
  await page.route(`${API}/auth/register`, (route) =>
    route.fulfill({ json: data.mockLoginResponse })
  );
  await page.route(`${API}/auth/forgot-password`, (route) =>
    route.fulfill({ json: { message: 'Reset email sent' } })
  );

  // ---- Notifications ----
  await page.route(`${API}/notifications*`, (route) =>
    route.fulfill({ json: data.mockNotifications })
  );

  // ---- Analytics / Dashboard ----
  await page.route(`${API}/analytics/kpis*`, (route) =>
    route.fulfill({ json: data.mockKPIs })
  );
  await page.route(`${API}/analytics/campaigns*`, (route) =>
    route.fulfill({ json: data.mockCampaigns })
  );
  await page.route(`${API}/analytics/facilities*`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/analytics/timeseries*`, (route) =>
    route.fulfill({ json: [] })
  );

  // ---- CRM ----
  await page.route(`${API}/crm/filters/**`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/crm/leads*`, (route) =>
    route.fulfill({
      json: {
        leads: data.mockLeads,
        total: data.mockLeads.length,
        page: 1,
        total_pages: 1,
      },
    })
  );
  await page.route(`${API}/crm/analytics*`, (route) =>
    route.fulfill({ json: data.mockCrmAnalytics })
  );
  await page.route(`${API}/crm/lead-stats*`, (route) =>
    route.fulfill({ json: data.mockCrmAnalytics })
  );

  // ---- Auto Dialer ----
  await page.route(`${API}/auto-dialer/my/status`, (route) =>
    route.fulfill({
      json: {
        status: 'idle',
        paused: false,
        current_call: null,
        leads_remaining: data.mockMetaLeads.length,
      },
    })
  );
  await page.route(`${API}/auto-dialer/my/calls*`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/auto-dialer/my/config`, (route) =>
    route.fulfill({
      json: {
        ring_timeout: 30,
        pause_between_calls: 5,
        max_attempts: 3,
        voicemail_detection: true,
      },
    })
  );
  await page.route(`${API}/auto-dialer/my/age-group-stats`, (route) =>
    route.fulfill({
      json: {
        stats: {
          'All Leads': data.mockMetaLeads.length,
          'New': 1,
          'Recent': 1,
          'Older': 0,
          'Stale': 0,
        },
      },
    })
  );
  await page.route(`${API}/auto-dialer/reps`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/auto-dialer/my/salesforce-lead-statuses`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/auto-dialer/facilities*`, (route) =>
    route.fulfill({ json: [] })
  );

  // ---- Power Dialer Leads ----
  // BROAD pattern first (lowest priority — Playwright matches last-registered first)
  await page.route(`${API}/power-dialer-leads*`, (route) => {
    const url = route.request().url();
    if (url.includes('limit=1000')) {
      // AutoDialer: flat array (matches backend List[PowerDialerLeadResponse])
      route.fulfill({ json: data.mockMetaLeads });
    } else {
      // CRM: paginated response
      route.fulfill({
        json: {
          leads: data.mockMetaLeads,
          total: data.mockMetaLeads.length,
          page: 1,
          page_size: 50,
          total_pages: 1,
        },
      });
    }
  });
  // NARROW pattern last (highest priority) — stats endpoint
  await page.route(`${API}/power-dialer-leads/stats*`, (route) =>
    route.fulfill({ json: data.mockMetaLeadsStats })
  );

  // ---- Meta Dashboard ----
  await page.route(`${API}/meta/ads/**`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/meta/demographics/**`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/meta/creative/**`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/meta/accounts*`, (route) =>
    route.fulfill({ json: data.mockMetaAccounts })
  );
  await page.route(`${API}/meta/kpis*`, (route) =>
    route.fulfill({ json: data.mockMetaKPIs })
  );
  await page.route(`${API}/meta/funnel*`, (route) =>
    route.fulfill({ json: data.mockMetaFunnel })
  );
  await page.route(`${API}/meta/timeseries*`, (route) =>
    route.fulfill({ json: data.mockMetaTimeSeries })
  );
  await page.route(`${API}/meta/campaigns*`, (route) =>
    route.fulfill({ json: data.mockMetaDashboard.campaigns })
  );

  // ---- Messaging / SMS ----
  await page.route(`${API}/messaging/**`, (route) =>
    route.fulfill({ json: data.mockConversations })
  );
  await page.route(`${API}/sms/**`, (route) =>
    route.fulfill({ json: data.mockConversations })
  );

  // ---- AI Analyst ----
  // Conversations: separate routes for list vs detail (avoids fragile regex matching)
  await page.route(`${API}/conversations*`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/conversations/*/messages*`, (route) =>
    route.fulfill({ json: { id: 1, role: 'assistant', content: 'OK' } })
  );
  // Detail route registered last = highest priority; matches /conversations/123 with optional query params
  await page.route(new RegExp(`${API.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/conversations/\\d+(?:\\?.*)?$`), (route) =>
    route.fulfill({ json: data.mockConversation })
  );
  await page.route(`${API}/llm/**`, (route) =>
    route.fulfill({
      json: {
        response: 'Mock analyst response',
        data_summary: null,
        needs_clarification: false,
        clarification: null,
        timestamp: new Date().toISOString(),
      },
    })
  );
  await page.route(`${API}/meta-analyst/**`, (route) =>
    route.fulfill({
      json: {
        response: 'Mock meta analyst response',
        data_summary: null,
        needs_clarification: false,
        clarification: null,
        timestamp: new Date().toISOString(),
      },
    })
  );
  await page.route(`${API}/call-analysis/**`, (route) =>
    route.fulfill({
      json: {
        status: 'success',
        question: '',
        answer: 'Mock call analysis response',
        data_sources: [],
      },
    })
  );
  await page.route(`${API}/recommendations/**`, (route) =>
    route.fulfill({ json: { id: 1 } })
  );
  await page.route(`${API}/analyst/**`, (route) =>
    route.fulfill({ json: { response: 'Mock analyst response' } })
  );
  await page.route(`${API}/insights/**`, (route) =>
    route.fulfill({ json: [] })
  );

  // ---- Settings ----
  await page.route(`${API}/auth/facility-settings*`, (route) =>
    route.fulfill({ json: data.mockFacilitySettings })
  );
  await page.route(`${API}/auth/facility-services*`, (route) => {
    if (route.request().method() === 'POST') {
      route.fulfill({ json: { message: 'Defaults initialized' } });
    } else {
      route.fulfill({ json: data.mockFacilityServices });
    }
  });
  await page.route(`${API}/notification/preferences*`, (route) => {
    if (route.request().method() === 'POST') {
      route.fulfill({ json: { message: 'Preferences updated' } });
    } else {
      route.fulfill({ json: data.mockNotificationPreferences });
    }
  });
  await page.route(`${API}/notification/email-addresses*`, (route) =>
    route.fulfill({ json: data.mockEmailAddresses })
  );
  await page.route(`${API}/notification/campaign-alerts*`, (route) =>
    route.fulfill({ json: data.mockCampaignAlerts })
  );
  await page.route(`${API}/token-usage/summary*`, (route) =>
    route.fulfill({ json: data.mockTokenUsageSummary })
  );
  await page.route(`${API}/token-usage/by-endpoint*`, (route) =>
    route.fulfill({ json: data.mockTokenUsageByEndpoint })
  );
  await page.route(`${API}/token-usage/daily-trend*`, (route) =>
    route.fulfill({ json: data.mockTokenUsageDailyTrend })
  );

  // ---- B.E.N. ----
  // BROAD pattern first
  await page.route(`${API}/ben/**`, (route) =>
    route.fulfill({ json: {} })
  );
  // NARROW patterns last — BEN uses /ben/eligibility/ prefix for all API calls
  await page.route(`${API}/ben/payers*`, (route) =>
    route.fulfill({ json: data.mockBenPayers })
  );
  await page.route(`${API}/ben/eligibility/checks*`, (route) =>
    route.fulfill({ json: { checks: data.mockBenChecks, total: data.mockBenChecks.length } })
  );
  await page.route(`${API}/ben/eligibility/filter-options*`, (route) =>
    route.fulfill({ json: data.mockBenFilterOptions })
  );
  await page.route(`${API}/ben/dashboard*`, (route) =>
    route.fulfill({ json: data.mockBenDashboard })
  );
  await page.route(`${API}/ben/eligibility/check`, (route) =>
    route.fulfill({
      json: {
        id: 'chk_99',
        patient_name: 'New Patient',
        payer_name: 'Blue Cross Blue Shield',
        coverage_status: 'active',
        is_active: true,
        plan_type: 'PPO',
        facility_name: 'ClearPath TX',
      },
    })
  );

  // ---- SaaS ----
  // BROAD pattern first
  await page.route(`${API}/saas/**`, (route) =>
    route.fulfill({ json: {} })
  );
  // NARROW patterns last
  await page.route(`${API}/saas/register`, (route) =>
    route.fulfill({ json: data.mockLoginResponse })
  );
  await page.route(`${API}/saas/profile*`, (route) =>
    route.fulfill({ json: data.mockSaasProfile })
  );
  await page.route(`${API}/saas/features*`, (route) =>
    route.fulfill({ json: data.mockSaasFeatures })
  );
  await page.route(`${API}/saas/onboarding/status*`, (route) =>
    route.fulfill({ json: data.mockSaasOnboardingStatus })
  );
  await page.route(`${API}/saas/onboarding/dashboard-status*`, (route) =>
    route.fulfill({ json: data.mockSaasDashboardStatus })
  );
  await page.route(`${API}/saas/connections/status*`, (route) =>
    route.fulfill({ json: data.mockSaasConnectionsStatus })
  );
  await page.route(`${API}/saas/tours/status*`, (route) =>
    route.fulfill({ json: data.mockSaasTourStatus })
  );
  await page.route(`${API}/saas/tours/mark-completed`, (route) =>
    route.fulfill({ json: { message: 'Tour completed' } })
  );
  await page.route(`${API}/saas/members*`, (route) =>
    route.fulfill({ json: data.mockSaasMembers })
  );
  await page.route(`${API}/saas/invitations*`, (route) =>
    route.fulfill({ json: data.mockSaasInvitations })
  );
  await page.route(`${API}/saas/admin/overview*`, (route) =>
    route.fulfill({ json: data.mockSaasAdminOverview })
  );
  await page.route(`${API}/saas/billing/history*`, (route) =>
    route.fulfill({ json: data.mockSaasBillingHistory })
  );
  await page.route(`${API}/saas/admin/settings*`, (route) =>
    route.fulfill({ json: data.mockSaasAdminSettings })
  );
  await page.route(`${API}/saas/billing/create-checkout-session`, (route) =>
    route.fulfill({ json: { url: 'https://checkout.stripe.com/test' } })
  );
  await page.route(`${API}/saas/billing/create-customer`, (route) =>
    route.fulfill({ json: { customer_id: 'cus_test123' } })
  );
  await page.route(`${API}/saas/billing/customer-portal`, (route) =>
    route.fulfill({ json: { url: 'https://billing.stripe.com/test' } })
  );

  // ---- Activity Dashboard ----
  // BROAD pattern first (lowest priority within section)
  await page.route(`${API}/activity*`, (route) =>
    route.fulfill({ json: data.mockActivity })
  );
  // NARROW patterns last (higher priority)
  await page.route(`${API}/activity/user/**`, (route) =>
    route.fulfill({ json: {} })
  );
  await page.route(`${API}/activity/users*`, (route) =>
    route.fulfill({ json: data.mockAllUsers })
  );
  await page.route(`${API}/activity/security-events*`, (route) =>
    route.fulfill({ json: data.mockSecurityEvents })
  );
  await page.route(`${API}/activity/security-events/summary*`, (route) =>
    route.fulfill({ json: data.mockSecuritySummary })
  );
  await page.route(`${API}/activity/analytics*`, (route) =>
    route.fulfill({ json: data.mockActivityAnalytics })
  );
  await page.route(`${API}/activity/online-users*`, (route) =>
    route.fulfill({ json: data.mockOnlineUsers })
  );

  // ---- Admin Sync Monitor ----
  // BROAD pattern first
  await page.route(`${API}/admin/sync-monitor/**`, (route) =>
    route.fulfill({ json: data.mockSyncOverview })
  );
  // NARROW patterns last
  await page.route(`${API}/admin/sync-monitor/orgs/**`, (route) =>
    route.fulfill({ json: { accounts: [], recent_jobs: [] } })
  );
  await page.route(`${API}/admin/sync-monitor/jobs*`, (route) =>
    route.fulfill({ json: [] })
  );
  await page.route(`${API}/admin/sync-monitor/health*`, (route) =>
    route.fulfill({ json: data.mockSyncHealth })
  );
  await page.route(`${API}/admin/sync-monitor/metrics*`, (route) =>
    route.fulfill({ json: data.mockSyncMetrics })
  );
  await page.route(`${API}/admin/sync-monitor/overview*`, (route) =>
    route.fulfill({ json: data.mockSyncOverview })
  );
}
