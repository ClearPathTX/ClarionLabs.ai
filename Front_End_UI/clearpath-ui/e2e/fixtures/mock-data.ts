/**
 * Centralized mock data for Playwright E2E tests.
 * Shapes mirror the API response interfaces from src/services/.
 */

// Fake JWT: header.payload.signature — internal user, expires year 2099
const fakeJwtPayload = btoa(JSON.stringify({
  sub: 'admin@clearpathtx.com',
  type: 'access',
  role: 'admin',
  exp: 4102444800, // 2099-12-31
}));
export const FAKE_JWT = `eyJhbGciOiJIUzI1NiJ9.${fakeJwtPayload}.fake-sig`;

export const mockUser = {
  id: 1,
  email: 'admin@clearpathtx.com',
  full_name: 'Test Admin',
  is_active: true,
  role: 'admin',
};

export const mockLoginResponse = {
  access_token: FAKE_JWT,
  token_type: 'bearer',
  user: mockUser,
  user_type: 'internal' as const,
};

// KPI data matching KPIResponse from analyticsApi.ts
export const mockKPIs = {
  leads: { value: 142, delta: 12.5, trend: [100, 110, 120, 130, 142] },
  vob: { value: 89, delta: 8.3, trend: [70, 75, 80, 85, 89] },
  admissions: { value: 34, delta: -2.1, trend: [40, 38, 36, 35, 34] },
  cost_per_conversion: { value: 245.67, delta: -5.2, trend: [280, 270, 260, 250, 245] },
  roas: { value: 3.2, delta: 0.4, trend: [2.5, 2.7, 2.9, 3.1, 3.2] },
  click_to_lead_rate: { value: 4.8, delta: 0.3, trend: [4.0, 4.2, 4.4, 4.6, 4.8] },
};

// Campaign data matching CampaignSummary from analyticsApi.ts
export const mockCampaigns = [
  {
    campaign_id: 1001,
    campaign_name: 'Brand Awareness - Detox',
    status: 'ENABLED',
    impressions: 45200,
    clicks: 1890,
    ctr: 4.18,
    cost: 3250.50,
    conversions: 42,
    cost_per_conversion: 77.39,
    conversion_rate: 2.22,
    roas: 3.8,
  },
  {
    campaign_id: 1002,
    campaign_name: 'Residential Treatment Search',
    status: 'ENABLED',
    impressions: 32100,
    clicks: 1245,
    ctr: 3.88,
    cost: 2180.00,
    conversions: 28,
    cost_per_conversion: 77.86,
    conversion_rate: 2.25,
    roas: 2.9,
  },
  {
    campaign_id: 1003,
    campaign_name: 'IOP - Local',
    status: 'PAUSED',
    impressions: 18500,
    clicks: 620,
    ctr: 3.35,
    cost: 1100.25,
    conversions: 15,
    cost_per_conversion: 73.35,
    conversion_rate: 2.42,
    roas: 4.1,
  },
];

// CRM leads
export const mockLeads = [
  {
    id: 1,
    first_name: 'John',
    last_name: 'Doe',
    email: 'john@example.com',
    phone: '555-0101',
    status: 'new',
    source: 'Google Ads',
    created_at: '2026-03-01T10:00:00Z',
    assigned_to: 'Test Admin',
  },
  {
    id: 2,
    first_name: 'Jane',
    last_name: 'Smith',
    email: 'jane@example.com',
    phone: '555-0102',
    status: 'contacted',
    source: 'Meta Ads',
    created_at: '2026-03-02T14:30:00Z',
    assigned_to: 'Test Admin',
  },
  {
    id: 3,
    first_name: 'Mike',
    last_name: 'Johnson',
    email: 'mike@example.com',
    phone: '555-0103',
    status: 'qualified',
    source: 'Website',
    created_at: '2026-02-28T09:15:00Z',
    assigned_to: null,
  },
  {
    id: 4,
    first_name: 'Sara',
    last_name: 'Williams',
    email: 'sara@example.com',
    phone: '555-0104',
    status: 'vob_completed',
    source: 'Google Ads',
    created_at: '2026-02-27T16:45:00Z',
    assigned_to: 'Test Admin',
  },
  {
    id: 5,
    first_name: 'Chris',
    last_name: 'Brown',
    email: 'chris@example.com',
    phone: '555-0105',
    status: 'admitted',
    source: 'Referral',
    created_at: '2026-02-26T11:00:00Z',
    assigned_to: 'Test Admin',
  },
];

// Meta leads for power dialer — matches MetaLead interface from powerDialerLeadsApi.ts
export const mockMetaLeads = [
  {
    id: 101,
    full_name: 'Alex Turner',
    phone_number: '555-0201',
    email: 'alex@example.com',
    ad_name: 'Detox Landing Page',
    campaign_name: 'Meta - Detox Awareness',
    dialer_status: 'new',
    status: 'new',
    created_time: '2026-03-01T08:00:00Z',
    created_at: '2026-03-01T08:00:00Z',
    updated_at: '2026-03-01T08:00:00Z',
    platform: 'meta',
    facility_name: 'ClearPath TX',
    state: 'TX',
  },
  {
    id: 102,
    full_name: 'Emily Clark',
    phone_number: '555-0202',
    email: 'emily@example.com',
    ad_name: 'IOP Signup',
    campaign_name: 'Meta - IOP Campaign',
    dialer_status: 'contacted',
    status: 'contacted',
    created_time: '2026-02-28T15:30:00Z',
    created_at: '2026-02-28T15:30:00Z',
    updated_at: '2026-02-28T15:30:00Z',
    platform: 'meta',
    facility_name: 'ClearPath TX',
    state: 'FL',
  },
];

export const mockMetaStats = {
  total: 25,
  new: 8,
  contacted: 10,
  qualified: 5,
  admitted: 2,
};

// CRM analytics
export const mockCrmAnalytics = {
  total_leads: 142,
  leads_by_status: {
    new: 35,
    contacted: 42,
    qualified: 28,
    vob_completed: 22,
    admitted: 15,
  },
  leads_by_source: {
    'Google Ads': 65,
    'Meta Ads': 42,
    Website: 20,
    Referral: 15,
  },
  conversion_rate: 10.56,
};

// Meta accounts — matches MetaAccount interface from metaAdsApi.ts
export const mockMetaAccounts = [
  {
    account_id: 'act_123456',
    name: 'Main Ad Account',
    currency: 'USD',
    campaign_count: 2,
    total_spend: 2230.50,
    total_leads: 30,
  },
];

// Meta leads stats — matches MetaLeadsStats from powerDialerLeadsApi.ts
export const mockMetaLeadsStats = {
  total: 2,
  by_status: { new: 1, contacted: 1 },
  by_facility: { 'ClearPath TX': 2 },
  today: 0,
};

// Meta dashboard data — campaigns must match MetaCampaign interface
export const mockMetaDashboard = {
  campaigns: [
    {
      campaign_id: '2001',
      campaign_name: 'Meta - Detox Awareness',
      status: 'ACTIVE',
      objective: 'LEAD_GENERATION',
      spend: 1250.00,
      impressions: 28000,
      clicks: 890,
      leads: 18,
      cpl: 69.44,
      ctr: 3.18,
    },
    {
      campaign_id: '2002',
      campaign_name: 'Meta - IOP Campaign',
      status: 'ACTIVE',
      objective: 'LEAD_GENERATION',
      spend: 980.50,
      impressions: 19500,
      clicks: 620,
      leads: 12,
      cpl: 81.71,
      ctr: 3.18,
    },
  ],
  summary: {
    total_spend: 2230.50,
    total_impressions: 47500,
    total_clicks: 1510,
    total_leads: 30,
    avg_cpl: 74.35,
  },
};

// Messaging / SMS
export const mockConversations = [
  {
    id: 1,
    contact_name: 'John Doe',
    contact_phone: '555-0101',
    last_message: 'Thank you for the information',
    last_message_at: '2026-03-04T09:30:00Z',
    unread_count: 0,
  },
  {
    id: 2,
    contact_name: 'Jane Smith',
    contact_phone: '555-0102',
    last_message: 'When can I schedule a tour?',
    last_message_at: '2026-03-04T10:15:00Z',
    unread_count: 1,
  },
];

export const mockMessages = [
  {
    id: 1,
    conversation_id: 1,
    direction: 'inbound',
    body: 'Hi, I am interested in your program',
    created_at: '2026-03-04T09:00:00Z',
  },
  {
    id: 2,
    conversation_id: 1,
    direction: 'outbound',
    body: 'Thank you for reaching out! We offer several programs...',
    created_at: '2026-03-04T09:15:00Z',
  },
];

// Activity dashboard
export const mockActivity = {
  recent_activity: [
    { id: 1, user: 'Test Admin', action: 'Created lead', target: 'John Doe', timestamp: '2026-03-04T09:00:00Z' },
    { id: 2, user: 'Test Admin', action: 'Made call', target: 'Jane Smith', timestamp: '2026-03-04T08:45:00Z' },
    { id: 3, user: 'Test Admin', action: 'Updated status', target: 'Mike Johnson', timestamp: '2026-03-04T08:30:00Z' },
  ],
  stats: {
    calls_today: 24,
    leads_created: 8,
    vobs_completed: 3,
    admissions: 1,
  },
};

// Meta KPIs matching MetaKPIResponse shape
export const mockMetaKPIs = {
  spend: { value: 2230.50, delta: 5.2, trend: [1800, 1950, 2100, 2200, 2230] },
  leads: { value: 30, delta: 12.0, trend: [20, 22, 25, 28, 30] },
  cpl: { value: 74.35, delta: -3.1, trend: [85, 80, 78, 76, 74] },
  impressions: { value: 47500, delta: 8.5, trend: [35000, 38000, 42000, 45000, 47500] },
  clicks: { value: 1510, delta: 6.2, trend: [1100, 1200, 1350, 1450, 1510] },
  ctr: { value: 3.18, delta: 0.2, trend: [2.8, 2.9, 3.0, 3.1, 3.18] },
  reach: { value: 42000, delta: 7.0, trend: [30000, 33000, 36000, 39000, 42000] },
  frequency: { value: 1.13, delta: 0.1, trend: [1.0, 1.05, 1.08, 1.1, 1.13] },
};

// Meta conversion funnel
export const mockMetaFunnel = {
  impressions: 47500,
  clicks: 1510,
  landing_page_views: 1200,
  leads: 30,
  vob_verified: 12,
  admitted: 5,
};

// Meta time series — matches TimeSeriesPoint from metaAdsApi.ts
// Fields: date, leads, cpl, spend (NOT cost/conversions)
export const mockMetaTimeSeries = [
  { date: '2026-02-25', leads: 4, cpl: 80, spend: 320, impressions: 6500, clicks: 200 },
  { date: '2026-02-26', leads: 5, cpl: 68, spend: 340, impressions: 7000, clicks: 220 },
  { date: '2026-02-27', leads: 3, cpl: 100, spend: 300, impressions: 6200, clicks: 190 },
  { date: '2026-02-28', leads: 6, cpl: 60, spend: 360, impressions: 7500, clicks: 240 },
  { date: '2026-03-01', leads: 4, cpl: 82.5, spend: 330, impressions: 6800, clicks: 210 },
  { date: '2026-03-02', leads: 5, cpl: 70, spend: 350, impressions: 7200, clicks: 230 },
  { date: '2026-03-03', leads: 3, cpl: 110, spend: 330, impressions: 6300, clicks: 220 },
];

// Notifications
export const mockNotifications: unknown[] = [];

// Activity Dashboard — Online Users
export const mockOnlineUsers = {
  users: [
    {
      user_id: 1,
      email: 'admin@clearpathtx.com',
      full_name: 'Test Admin',
      last_seen: '2026-03-04T09:30:00Z',
      current_page: '/dashboard',
      ip_address: '192.168.1.1',
    },
  ],
  total: 1,
};

// Activity Dashboard — Analytics
export const mockActivityAnalytics = {
  total_requests: 1250,
  unique_users: 5,
  error_rate: 0.02,
  daily_active_users: [
    { date: '2026-03-01', count: 3 },
    { date: '2026-03-02', count: 4 },
    { date: '2026-03-03', count: 5 },
  ],
  top_endpoints: [
    { endpoint: '/api/crm/leads', count: 320 },
    { endpoint: '/api/analytics/kpis', count: 210 },
  ],
};

// Activity Dashboard — Security Summary
export const mockSecuritySummary = {
  unresolved_critical: 0,
  unresolved_high: 0,
  unresolved_medium: 1,
  unresolved_low: 2,
  last_24h_events: 3,
  total_unresolved: 3,
};

// Activity Dashboard — Security Events
export const mockSecurityEvents: unknown[] = [];

// Activity Dashboard — All Users
export const mockAllUsers = [
  {
    id: 1,
    email: 'admin@clearpathtx.com',
    full_name: 'Test Admin',
    role: 'admin',
    is_active: true,
    last_login: '2026-03-04T08:00:00Z',
    created_at: '2026-01-01T00:00:00Z',
  },
];

// Admin Sync Monitor — Overview
export const mockSyncOverview = {
  organizations: [
    {
      organization_id: 'org_1',
      organization_name: 'ClearPath TX',
      meta_accounts_count: 1,
      google_accounts_count: 1,
      active_jobs: 0,
      failing_accounts: 0,
      stale_accounts: 0,
      warning_accounts: 0,
      last_activity: '2026-03-04T08:00:00Z',
      status: 'healthy',
    },
  ],
  total_active_jobs: 0,
  total_failing_accounts: 0,
  total_stale_accounts: 0,
  total_warning_accounts: 0,
};

// Admin Sync Monitor — Metrics
export const mockSyncMetrics = {
  sync_success_rate_7d: 98.5,
  avg_sync_duration_seconds: 12.3,
  total_items_synced_24h: 450,
  total_items_synced_7d: 3200,
  jobs_completed_24h: 24,
  jobs_failed_24h: 0,
  platform_breakdown: {},
};

// Admin Sync Monitor — Health
export const mockSyncHealth = {
  accounts: [],
  total: 0,
};

// Admin Sync Monitor — Jobs
export const mockSyncJobs = {
  jobs: [],
  total: 0,
};

// Settings — Facility Settings
export const mockFacilitySettings = {
  facility_name: 'ClearPath TX',
  npi: '1234567890',
  taxonomy: '261QR0405X',
  address: '123 Main St, Austin, TX 78701',
  phone: '512-555-0100',
  tax_id: '12-3456789',
};

// Settings — Facility Services
export const mockFacilityServices = [
  { id: 1, service_code: 'H0010', description: 'Detox', daily_rate: 850.00, stay_days: 7 },
  { id: 2, service_code: 'H0018', description: 'Residential', daily_rate: 650.00, stay_days: 30 },
  { id: 3, service_code: 'H0015', description: 'IOP', daily_rate: 350.00, stay_days: 60 },
];

// Settings — Notification Preferences
export const mockNotificationPreferences = {
  email_digest: true,
  campaign_alerts: true,
  sync_failures: true,
};

// Settings — Email Addresses
export const mockEmailAddresses = [
  { email: 'admin@clearpathtx.com', verified: true },
];

// Settings — Campaign Alerts
export const mockCampaignAlerts = [
  { id: 1, campaign_id: 1001, campaign_name: 'Brand Awareness - Detox', alert_type: 'spend', threshold: 500, comparison: 'above', method: 'email' },
];

// Settings — Token Usage
export const mockTokenUsageSummary = {
  total_tokens: 125000,
  total_cost: 4.50,
  period_days: 30,
};

export const mockTokenUsageByEndpoint = [
  { endpoint: '/llm/chat', tokens: 80000, cost: 2.88 },
  { endpoint: '/call-analysis/analyze', tokens: 30000, cost: 1.08 },
  { endpoint: '/recommendations/generate', tokens: 15000, cost: 0.54 },
];

export const mockTokenUsageDailyTrend = [
  { date: '2026-03-08', tokens: 4200 },
  { date: '2026-03-09', tokens: 3800 },
  { date: '2026-03-10', tokens: 4500 },
];

// B.E.N. — Payers list
export const mockBenPayers = [
  { payer_id: 'BCBS', payer_name: 'Blue Cross Blue Shield', state: 'TX' },
  { payer_id: 'AETNA', payer_name: 'Aetna', state: 'TX' },
  { payer_id: 'CIGNA', payer_name: 'Cigna', state: 'TX' },
];

// B.E.N. — Eligibility Checks history (uses patient_name, not member_name)
export const mockBenChecks = [
  {
    id: 1,
    member_id: 'MBR001',
    patient_name: 'John Doe',
    payer_name: 'Blue Cross Blue Shield',
    coverage_status: 'active',
    is_active: true,
    plan_type: 'PPO',
    created_at: '2026-03-04T10:00:00Z',
    service_type: 'Detox',
    facility_name: 'ClearPath TX',
    verified_by_name: 'Test Admin',
  },
  {
    id: 2,
    member_id: 'MBR002',
    patient_name: 'Jane Smith',
    payer_name: 'Aetna',
    coverage_status: 'inactive',
    is_active: false,
    plan_type: 'HMO',
    created_at: '2026-03-03T14:30:00Z',
    service_type: 'Residential',
    facility_name: 'ClearPath TX',
    verified_by_name: 'Test Admin',
  },
];

// B.E.N. — Dashboard metrics
export const mockBenDashboard = {
  total_checks: 156,
  eligible_count: 124,
  ineligible_count: 32,
  eligibility_rate: 79.5,
  avg_response_time_ms: 2340,
  checks_today: 8,
  by_state: { TX: 80, FL: 45, CA: 31 },
  by_payer: { 'Blue Cross Blue Shield': 60, Aetna: 45, Cigna: 30, Other: 21 },
  daily_volume: [
    { date: '2026-03-08', count: 12 },
    { date: '2026-03-09', count: 8 },
    { date: '2026-03-10', count: 10 },
  ],
};

// B.E.N. — Filter options
export const mockBenFilterOptions = {
  statuses: ['eligible', 'ineligible', 'pending', 'error'],
  service_types: ['Detox', 'Residential', 'IOP', 'PHP', 'Outpatient'],
  facilities: ['ClearPath TX'],
};

// SaaS — Profile
export const mockSaasProfile = {
  id: 1,
  email: 'admin@clearpathtx.com',
  first_name: 'Test',
  last_name: 'Admin',
  company_name: 'ClearPath TX',
  role: 'owner',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  subscription_tier: 'pro',
  subscription_status: 'active',
};

// SaaS — Features
export const mockSaasFeatures = {
  analyst: true,
  dashboard: true,
  meta_dashboard: true,
  crm: true,
  auto_dialer: true,
  ben: true,
  media_generator: false,
};

// SaaS — Onboarding Status
export const mockSaasOnboardingStatus = {
  completed: true,
  current_step: null,
  steps_completed: ['account', 'plan', 'connections'],
};

// SaaS — Dashboard Onboarding
export const mockSaasDashboardStatus = {
  show_checklist: false,
  items: [
    { key: 'connect_google', label: 'Connect Google Ads', completed: true },
    { key: 'connect_meta', label: 'Connect Meta Ads', completed: true },
    { key: 'first_analyst_chat', label: 'Chat with AI Analyst', completed: false },
  ],
};

// SaaS — Connections Status
export const mockSaasConnectionsStatus = {
  google_ads: { connected: true, account_name: 'ClearPath - Google', account_id: 'ads-123', connected_at: '2026-02-01T00:00:00Z' },
  ga4: { connected: true, account_name: 'ClearPath - GA4', account_id: 'ga4-456', connected_at: '2026-02-01T00:00:00Z' },
  meta_ads: { connected: false },
  ctm: { connected: false },
  salesforce: { connected: false },
};

// SaaS — Tour Status
export const mockSaasTourStatus = {
  completed: false,
};

// SaaS — Team Members
export const mockSaasMembers = [
  { id: 1, email: 'admin@clearpathtx.com', full_name: 'Test Admin', role: 'owner', is_active: true },
  { id: 2, email: 'user@clearpathtx.com', full_name: 'Team Member', role: 'member', is_active: true },
];

// SaaS — Invitations
export const mockSaasInvitations = [
  { id: 1, email: 'invited@example.com', role: 'member', expires_at: '2026-03-17T00:00:00Z' },
];

// SaaS — Admin Overview
export const mockSaasAdminOverview = {
  organization_name: 'ClearPath TX',
  subscription_tier: 'pro',
  subscription_status: 'active',
  member_count: 2,
  trial_days_remaining: null,
  features: ['analyst', 'dashboard', 'meta_dashboard', 'crm', 'auto_dialer', 'ben'],
  add_ons: [],
  daily_usage: { tokens: 4500, api_calls: 120 },
  monthly_usage: { tokens: 125000, api_calls: 3200 },
};

// SaaS — Billing History
export const mockSaasBillingHistory = [
  { id: 1, event: 'payment', amount: 500.00, status: 'succeeded', created_at: '2026-03-01T00:00:00Z', description: 'ClarionLabs Pro - Monthly' },
  { id: 2, event: 'payment', amount: 500.00, status: 'succeeded', created_at: '2026-02-01T00:00:00Z', description: 'ClarionLabs Pro - Monthly' },
];

// SaaS — Admin Settings
export const mockSaasAdminSettings = {
  timezone: 'America/Chicago',
  email_digest: true,
  campaign_alerts: true,
  sync_failures: true,
  trial_alerts: true,
  data_retention_days: 365,
};

// Conversation for Analyst page — must match ConversationDetail interface
export const mockConversation = {
  id: 1,
  title: 'Test Conversation',
  user_id: 1,
  is_pinned: false,
  is_archived: false,
  tags: [],
  created_at: '2026-03-04T09:00:00Z',
  updated_at: '2026-03-04T09:00:00Z',
  message_count: 0,
  messages: [],
};
