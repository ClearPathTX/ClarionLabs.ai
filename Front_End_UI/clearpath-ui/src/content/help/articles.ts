export interface HelpArticle {
  slug: string
  title: string
  category: string
  summary: string
  content: string
  tags: string[]
}

export interface HelpCategory {
  id: string
  label: string
  icon: string
}

export const HELP_CATEGORIES: HelpCategory[] = [
  { id: 'getting-started', label: 'Getting Started', icon: 'Compass' },
  { id: 'connections', label: 'Data Connections', icon: 'Link2' },
  { id: 'analytics', label: 'Analytics & AI', icon: 'BarChart3' },
  { id: 'billing', label: 'Billing & Plans', icon: 'CreditCard' },
  { id: 'team', label: 'Team Management', icon: 'Users' },
]

export const HELP_ARTICLES: HelpArticle[] = [
  // ── Data Connections ──────────────────────────────────────────────
  {
    slug: 'connect-google-ads',
    title: 'Connecting Google Ads',
    category: 'connections',
    summary: 'Link your Google Ads account to start syncing campaign data.',
    tags: ['google ads', 'connect', 'oauth', 'setup'],
    content: `
## Connecting Google Ads

To connect your Google Ads account to Clarion:

1. Navigate to **Admin Console** from your profile menu
2. Click **Connect Data** or go to the **Connections** page
3. Click the **Google Ads** card and select **Connect**
4. You'll be redirected to Google to authorize Clarion access
5. Select the Google account that has access to your Ads account
6. Grant the requested permissions and you'll be redirected back

### What data is synced?

Once connected, Clarion automatically syncs:
- **Campaigns** — name, status, budget, bidding strategy
- **Ad Groups** — targeting, bids, ad group status
- **Ads** — headlines, descriptions, final URLs
- **Performance Metrics** — impressions, clicks, conversions, cost
- **Search Terms** — actual queries triggering your ads

### Sync frequency

Data syncs automatically every **4 hours**. You can also trigger a manual sync from the Sync Dashboard.

### Multiple accounts

You can connect multiple Google Ads accounts (e.g., different MCC accounts). Each account syncs independently.
`,
  },
  {
    slug: 'connect-meta-ads',
    title: 'Connecting Meta Ads (Facebook & Instagram)',
    category: 'connections',
    summary: 'Link your Meta Ads account to sync Facebook and Instagram campaign data.',
    tags: ['meta', 'facebook', 'instagram', 'connect', 'oauth'],
    content: `
## Connecting Meta Ads

To connect your Meta (Facebook/Instagram) Ads account:

1. Go to **Admin Console** > **Connect Data**
2. Click the **Meta Ads** card
3. You'll be redirected to Facebook to authorize access
4. Select the Facebook Business account with your ad accounts
5. Choose which ad accounts to connect
6. Grant the requested permissions

### What data is synced?

- **Campaigns** — campaign objective, status, budget
- **Ad Sets** — targeting, placement, scheduling
- **Ads** — creative assets, copy, CTAs
- **Insights** — impressions, reach, spend, conversions, ROAS
- **Lead Ads** — form submissions synced in real-time via webhooks

### Creative media

Ad creatives (images and videos) are stored and viewable directly within Clarion so you can analyze which creatives perform best.
`,
  },
  {
    slug: 'connect-google-analytics',
    title: 'Connecting Google Analytics 4 (GA4)',
    category: 'connections',
    summary: 'Link GA4 to bring website analytics into your dashboard.',
    tags: ['ga4', 'google analytics', 'connect', 'website'],
    content: `
## Connecting Google Analytics 4

GA4 integration gives you website behavior data alongside your ad performance.

1. Go to **Admin Console** > **Connect Data**
2. Click the **Google Analytics** card
3. Authorize with your Google account
4. Select the GA4 property to connect

### What data is synced?

- **Sessions & Users** — traffic volume, new vs returning
- **Conversions** — goal completions tied to ad traffic
- **Traffic Sources** — which campaigns drive the most engagement
- **Page Performance** — landing page metrics

### How it helps

GA4 data is combined with your ad data in the AI Analyst, so you can ask questions like *"Which campaigns have the highest conversion rate on our website?"*
`,
  },
  {
    slug: 'connect-salesforce',
    title: 'Connecting Salesforce CRM',
    category: 'connections',
    summary: 'Sync leads, opportunities, and sales data from Salesforce.',
    tags: ['salesforce', 'crm', 'connect', 'leads'],
    content: `
## Connecting Salesforce

Salesforce integration syncs your CRM data to close the loop between ad spend and revenue.

1. Go to **Admin Console** > **Connect Data**
2. Click the **Salesforce** card
3. Log in with your Salesforce credentials
4. Authorize Clarion access

### What data is synced?

- **Leads** — name, status, source, contact info
- **Lead Status Changes** — track the full lifecycle
- **Activities** — calls, emails, tasks linked to leads
- **Custom Fields** — any custom fields on your lead objects

### Use cases

- Track which ad campaigns produce the most qualified leads
- Measure cost-per-admission and full-funnel ROI
- Auto-sync lead statuses between Clarion and Salesforce
`,
  },
  {
    slug: 'sync-status',
    title: 'Understanding Sync Status & Health',
    category: 'connections',
    summary: 'Learn what the sync status indicators mean and how to troubleshoot issues.',
    tags: ['sync', 'status', 'health', 'troubleshooting'],
    content: `
## Sync Status & Health

The **Sync Dashboard** shows real-time status for all your data connections.

### Status indicators

- **Healthy** (green) — syncing normally, last sync within expected window
- **Warning** (amber) — sync is delayed but not failing
- **Stale** (orange) — no sync in over 24 hours
- **Failing** (red) — sync errors detected, may need re-authentication

### Troubleshooting

If a connection shows **Failing**:

1. Try disconnecting and reconnecting the account
2. Ensure your access hasn't been revoked in the ad platform
3. Check that the ad account is still active
4. Contact support if the issue persists

### Manual sync

You can trigger an immediate sync from the Sync Dashboard by clicking the **Sync Now** button on any connection.
`,
  },

  // ── Analytics & AI ────────────────────────────────────────────────
  {
    slug: 'ai-analyst-overview',
    title: 'Using the AI Analyst',
    category: 'analytics',
    summary: 'Ask questions about your marketing data in plain English.',
    tags: ['ai', 'analyst', 'claude', 'questions', 'natural language'],
    content: `
## AI Analyst

The AI Analyst is your conversational data partner. It uses Claude AI to analyze your marketing data in real-time.

### How to use it

1. Click **AI Analyst** from the dashboard or navigation
2. Type a question in plain English
3. The analyst queries your connected data and returns insights

### Example questions

- *"How are my Google Ads campaigns performing this month?"*
- *"Which Meta ad sets have the lowest cost per lead?"*
- *"Compare this week's performance to last week"*
- *"What's my total ad spend across all platforms?"*
- *"Show me the top 5 performing ads by conversion rate"*

### Tips for better results

- Be specific about the time period you're interested in
- Mention the platform (Google Ads, Meta) if you want platform-specific data
- Ask follow-up questions to dive deeper into initial findings
- The analyst remembers context within a conversation
`,
  },
  {
    slug: 'analytics-dashboard',
    title: 'Reading the Analytics Dashboard',
    category: 'analytics',
    summary: 'Understand the metrics, charts, and KPIs on your analytics dashboard.',
    tags: ['dashboard', 'metrics', 'kpi', 'charts', 'analytics'],
    content: `
## Analytics Dashboard

Your analytics dashboard provides a real-time overview of your marketing performance.

### Key metrics

- **Impressions** — how many times your ads were shown
- **Clicks** — how many people clicked your ads
- **CTR** — click-through rate (clicks / impressions)
- **Conversions** — completed goal actions (calls, forms, etc.)
- **Cost per Conversion** — average spend per conversion
- **ROAS** — return on ad spend

### Date ranges

Use the date picker to view different time periods. Compare current performance against previous periods to spot trends.

### Campaign drill-down

Click any campaign to see detailed performance metrics, ad group breakdowns, and individual ad performance.
`,
  },
  {
    slug: 'meta-dashboard',
    title: 'Meta Ads Dashboard',
    category: 'analytics',
    summary: 'View Facebook and Instagram ad performance, creatives, and lead data.',
    tags: ['meta', 'facebook', 'instagram', 'dashboard', 'creatives'],
    content: `
## Meta Ads Dashboard

The Meta Ads dashboard gives you a dedicated view of your Facebook and Instagram advertising.

### Features

- **Campaign overview** — all campaigns with key metrics
- **Ad creative gallery** — view images and videos alongside performance data
- **Lead forms** — see lead ad submissions in real-time
- **Audience insights** — understand who's engaging with your ads

### Creative analysis

See which ad creatives (images, videos, carousels) perform best by comparing metrics like CTR, conversion rate, and cost per result side by side.
`,
  },

  // ── Billing & Plans ───────────────────────────────────────────────
  {
    slug: 'subscription-plans',
    title: 'Subscription Plans & Pricing',
    category: 'billing',
    summary: 'Compare plans and understand what each tier includes.',
    tags: ['pricing', 'plans', 'subscription', 'tiers', 'billing'],
    content: `
## Subscription Plans

Clarion offers tiered plans to fit your needs:

### Starter
- Up to 2 connected ad accounts
- Basic analytics dashboard
- AI Analyst access
- Email support

### Professional
- Up to 10 connected ad accounts
- Advanced analytics & reporting
- Team member access (up to 5)
- Priority support
- Weekly insight digests

### Enterprise
- Unlimited ad accounts
- Custom integrations
- Dedicated account manager
- SLA guarantees
- HIPAA BAA included

### Changing your plan

Go to **Admin Console** > **Billing** to upgrade, downgrade, or manage your subscription. Changes take effect immediately — you'll be prorated for the current billing period.
`,
  },
  {
    slug: 'billing-management',
    title: 'Managing Billing & Payments',
    category: 'billing',
    summary: 'Update payment methods, view invoices, and manage your subscription.',
    tags: ['billing', 'payment', 'invoice', 'stripe', 'credit card'],
    content: `
## Billing Management

All billing is handled through our secure payment partner, Stripe.

### Updating payment method

1. Go to **Admin Console** > **Billing**
2. Click **Manage Billing** to open the Stripe Customer Portal
3. Update your credit card or payment method

### Viewing invoices

Invoice history is available in the Stripe Customer Portal. You can download PDF invoices for your records.

### Cancellation

You can cancel your subscription at any time from the billing portal. Your access continues until the end of the current billing period.

### Free trial

New accounts start with a 14-day free trial of the Professional plan. No credit card required to start.
`,
  },

  // ── Team Management ───────────────────────────────────────────────
  {
    slug: 'invite-team-members',
    title: 'Inviting Team Members',
    category: 'team',
    summary: 'Add colleagues to your workspace with role-based access.',
    tags: ['team', 'invite', 'members', 'roles', 'permissions'],
    content: `
## Inviting Team Members

Collaborate with your team by inviting them to your Clarion workspace.

### How to invite

1. Go to **Team** from your profile menu or Admin Console
2. Click **Invite Member**
3. Enter the email address
4. Select a role: **Admin** or **Member**
5. Click **Send Invitation**

### Roles

- **Admin** — full access including billing, connections, and team management
- **Member** — can view dashboards, use AI Analyst, and access analytics

### Managing invitations

Pending invitations appear in the Team page. You can resend or revoke invitations at any time.

### Removing members

Admins can remove team members from the Team page. Removed users immediately lose access.
`,
  },
  {
    slug: 'baa-hipaa',
    title: 'BAA & HIPAA Compliance',
    category: 'team',
    summary: 'Understand our HIPAA compliance and how to sign the BAA.',
    tags: ['hipaa', 'baa', 'compliance', 'security', 'healthcare'],
    content: `
## BAA & HIPAA Compliance

Clarion is built for behavioral health facilities and takes data security seriously.

### Business Associate Agreement (BAA)

Healthcare organizations are required to sign a BAA with any vendor that handles Protected Health Information (PHI).

### How to sign

1. During onboarding, you'll be prompted to review and accept the BAA
2. You can also access it from **Admin Console** > **Compliance**
3. Review the agreement and click **Accept BAA**

### Security measures

- All data encrypted in transit (TLS 1.3) and at rest (AES-256)
- Multi-tenant data isolation via PostgreSQL Row-Level Security
- SOC 2 Type II aligned controls
- Regular security audits and penetration testing
- Access logging and audit trails

### Data handling

- PHI is never used for AI model training
- Data is stored in AWS US regions only
- You can request data deletion at any time
`,
  },
  {
    slug: 'demo-mode',
    title: 'Using Demo / Sandbox Mode',
    category: 'getting-started',
    summary: 'Explore Clarion with sample data before connecting your own accounts.',
    tags: ['demo', 'sandbox', 'sample data', 'trial'],
    content: `
## Demo / Sandbox Mode

Want to explore Clarion before connecting real data? Use Demo Mode.

### What's included

Demo mode provides realistic sample data so you can:
- Explore the analytics dashboard with sample campaigns
- Try the AI Analyst with pre-loaded data
- See how sync status and health monitoring works
- Experience the full UI without any setup

### Accessing demo mode

Click **Try Demo** on the login page to access the sandbox environment.

### Limitations

- Demo data is read-only — you can't modify campaigns
- Support forms are disabled in demo mode
- Data resets periodically

### Switching to real data

Ready to connect your real accounts? Sign up for a free trial and follow the Getting Started guide to connect your ad platforms.
`,
  },
]
