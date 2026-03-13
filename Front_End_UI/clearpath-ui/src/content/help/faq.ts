export interface FAQEntry {
  question: string
  answer: string
  category?: string
}

export const FAQ_ENTRIES: FAQEntry[] = [
  {
    question: 'How long is the free trial?',
    answer: 'The free trial lasts **14 days** and includes full Professional-tier access. No credit card is required to start.',
    category: 'billing',
  },
  {
    question: 'What happens when my trial expires?',
    answer: 'When your trial expires, your data remains safe but you won\'t be able to perform actions like triggering syncs or using the AI Analyst. You can still access billing to upgrade and contact support. Upgrade at any time to restore full access.',
    category: 'billing',
  },
  {
    question: 'Which ad platforms are supported?',
    answer: 'Clarion currently supports **Google Ads**, **Meta Ads** (Facebook & Instagram), **Google Analytics 4 (GA4)**, **Salesforce CRM**, and **CallTrackingMetrics (CTM)**. We\'re continuously adding new integrations.',
    category: 'connections',
  },
  {
    question: 'How often does data sync?',
    answer: 'Data syncs automatically every **4 hours** for most platforms. You can also trigger a manual sync at any time from the Sync Dashboard. Lead form submissions from Meta are synced in **real-time** via webhooks.',
    category: 'connections',
  },
  {
    question: 'Is my data secure?',
    answer: 'Yes. All data is encrypted in transit (TLS 1.3) and at rest (AES-256). We use PostgreSQL Row-Level Security for multi-tenant data isolation, and our infrastructure runs on AWS with SOC 2 Type II aligned controls. We never use your data for AI model training.',
    category: 'team',
  },
  {
    question: 'Are you HIPAA compliant?',
    answer: 'Yes. Clarion is designed for behavioral health facilities and supports HIPAA compliance. We offer a **Business Associate Agreement (BAA)** that you can review and accept during onboarding or from the Admin Console.',
    category: 'team',
  },
  {
    question: 'How many team members can I add?',
    answer: 'The number of team members depends on your plan:\n- **Starter** — 1 user\n- **Professional** — up to 5 users\n- **Enterprise** — unlimited users\n\nYou can upgrade your plan at any time to add more seats.',
    category: 'team',
  },
  {
    question: 'What roles are available for team members?',
    answer: 'There are two roles:\n- **Admin** — full access including billing, connections, team management, and all analytics\n- **Member** — can view dashboards, use the AI Analyst, and access analytics, but cannot manage billing or connections',
    category: 'team',
  },
  {
    question: 'Can I connect multiple ad accounts?',
    answer: 'Yes! You can connect multiple accounts for each platform. For example, if you manage ads across multiple Google Ads MCC accounts or multiple Meta Business accounts, you can connect them all. The number of accounts depends on your plan tier.',
    category: 'connections',
  },
  {
    question: 'How does the AI Analyst work?',
    answer: 'The AI Analyst uses **Claude AI** by Anthropic to analyze your marketing data. You ask questions in plain English, and the analyst queries your connected data sources to provide insights, comparisons, and recommendations. It remembers context within a conversation so you can ask follow-up questions.',
    category: 'analytics',
  },
  {
    question: 'Can I cancel my subscription at any time?',
    answer: 'Yes. You can cancel your subscription at any time from **Admin Console** > **Billing** > **Manage Billing**. Your access continues until the end of the current billing period. There are no cancellation fees.',
    category: 'billing',
  },
  {
    question: 'What payment methods do you accept?',
    answer: 'We accept all major credit and debit cards (Visa, Mastercard, American Express) through our payment partner **Stripe**. Enterprise customers can arrange invoice-based billing.',
    category: 'billing',
  },
  {
    question: 'How do I reset my password?',
    answer: 'Click **Forgot Password** on the login page, enter your email address, and we\'ll send you a password reset link. The link expires after 24 hours.',
  },
  {
    question: 'What if a data connection stops working?',
    answer: 'If a connection shows a **Failing** status:\n1. Go to the **Sync Dashboard** to see the error details\n2. Try disconnecting and reconnecting the account\n3. Make sure your access hasn\'t been revoked in the ad platform\n4. If the issue persists, contact support and we\'ll help resolve it',
    category: 'connections',
  },
  {
    question: 'Can I export my data?',
    answer: 'The AI Analyst can generate summaries and reports from your data. For bulk data export, contact our support team and we\'ll work with you on the best approach for your needs.',
    category: 'analytics',
  },
]
