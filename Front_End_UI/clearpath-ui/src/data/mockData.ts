export const mockCustomers = [
  { id: 1, name: 'Acme Healthcare', industry: 'Healthcare' },
  { id: 2, name: 'BrightWell Clinic', industry: 'Healthcare' },
  { id: 3, name: 'ClearMind Wellness', industry: 'Mental Health' },
  { id: 4, name: 'Recovery Center Plus', industry: 'Addiction Treatment' },
]

export const mockCampaigns = [
  {
    id: 1,
    name: 'Google Search - Brand',
    status: 'Active',
    impressions: 125430,
    clicks: 8234,
    ctr: 0.0656,
    cost: 12450.00,
    conversions: 234,
    costPerConversion: 53.21,
    conversionRate: 0.0284,
    revenue: 58500.00,
    roas: 4.7,
  },
  {
    id: 2,
    name: 'Facebook - Awareness',
    status: 'Active',
    impressions: 456780,
    clicks: 12340,
    ctr: 0.027,
    cost: 8900.00,
    conversions: 156,
    costPerConversion: 57.05,
    conversionRate: 0.0126,
    revenue: 39000.00,
    roas: 4.38,
  },
  {
    id: 3,
    name: 'Google Display - Retargeting',
    status: 'Active',
    impressions: 789450,
    clicks: 5670,
    ctr: 0.0072,
    cost: 4560.00,
    conversions: 89,
    costPerConversion: 51.24,
    conversionRate: 0.0157,
    revenue: 22250.00,
    roas: 4.88,
  },
  {
    id: 4,
    name: 'LinkedIn - B2B',
    status: 'Paused',
    impressions: 34560,
    clicks: 890,
    ctr: 0.0258,
    cost: 6780.00,
    conversions: 45,
    costPerConversion: 150.67,
    conversionRate: 0.0506,
    revenue: 11250.00,
    roas: 1.66,
  },
]

export const mockKPIs = {
  leads: { value: 524, delta: 0.12, trend: [45, 52, 48, 55, 58, 61, 64] },
  vob: { value: 412, delta: 0.08, trend: [38, 42, 40, 44, 46, 48, 52] },
  admissions: { value: 234, delta: -0.05, trend: [28, 30, 29, 27, 26, 25, 24] },
  costPerConversion: { value: 54.32, delta: -0.15, trend: [65, 62, 59, 58, 56, 55, 54] },
  roas: { value: 4.52, delta: 0.18, trend: [3.8, 4.0, 4.1, 4.3, 4.4, 4.5, 4.5] },
}

export const mockTimeSeriesData = Array.from({ length: 30 }, (_, i) => ({
  date: new Date(Date.now() - (29 - i) * 24 * 60 * 60 * 1000).toISOString().split('T')[0],
  clicks: Math.floor(Math.random() * 500) + 200,
  cost: Math.floor(Math.random() * 800) + 300,
  conversions: Math.floor(Math.random() * 30) + 5,
}))

export const mockDatabaseSchemas = [
  {
    name: 'marketing',
    tables: [
      { name: 'campaigns', rowCount: 156 },
      { name: 'leads', rowCount: 12450 },
      { name: 'conversions', rowCount: 3420 },
      { name: 'ad_groups', rowCount: 890 },
    ]
  },
  {
    name: 'customers',
    tables: [
      { name: 'accounts', rowCount: 45 },
      { name: 'contacts', rowCount: 2340 },
      { name: 'opportunities', rowCount: 567 },
    ]
  },
]

export const mockTableData = {
  campaigns: Array.from({ length: 50 }, (_, i) => ({
    id: i + 1,
    name: `Campaign ${i + 1}`,
    status: ['Active', 'Paused', 'Completed'][Math.floor(Math.random() * 3)],
    budget: Math.floor(Math.random() * 50000) + 5000,
    spent: Math.floor(Math.random() * 30000) + 2000,
    impressions: Math.floor(Math.random() * 500000) + 10000,
    clicks: Math.floor(Math.random() * 10000) + 500,
    conversions: Math.floor(Math.random() * 200) + 10,
  })),
  leads: Array.from({ length: 100 }, (_, i) => ({
    id: i + 1,
    firstName: ['John', 'Jane', 'Bob', 'Alice', 'Charlie'][i % 5],
    lastName: ['Doe', 'Smith', 'Johnson', 'Williams', 'Brown'][i % 5],
    email: `user${i + 1}@example.com`,
    phone: `555-${String(i + 1).padStart(4, '0')}`,
    source: ['Google', 'Facebook', 'LinkedIn', 'Direct'][i % 4],
    status: ['New', 'Contacted', 'Qualified', 'Lost'][i % 4],
    createdAt: new Date(Date.now() - Math.random() * 30 * 24 * 60 * 60 * 1000).toISOString(),
  })),
}

export const mockChatResponses = {
  'top campaigns': {
    text: "Here are your top performing campaigns by ROAS in the last 30 days:",
    table: [
      { campaign: 'Google Display - Retargeting', roas: 4.88, conversions: 89, cost: 4560 },
      { campaign: 'Google Search - Brand', roas: 4.70, conversions: 234, cost: 12450 },
      { campaign: 'Facebook - Awareness', roas: 4.38, conversions: 156, cost: 8900 },
    ]
  },
  'performance': {
    text: "Overall performance metrics for the selected period show strong growth:",
    bullets: [
      'Total conversions increased by 12% vs previous period',
      'Cost per conversion decreased by 15%',
      'ROAS improved from 3.8 to 4.5',
      'Click-through rate increased by 8%'
    ]
  },
  'default': {
    text: "I can help you analyze your marketing data. Try asking about:\n• Top performing campaigns\n• Recent performance trends\n• Cost analysis\n• Conversion metrics"
  }
}
