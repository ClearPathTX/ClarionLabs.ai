# Clarion Platform Specification
## Multi-Tenant AI Marketing Intelligence System

---

## 1. Purpose & Scope

Clarion is a **multi-tenant, subscription-based AI marketing analytics platform** that integrates with advertising and CRM data sources (Google Ads, Meta Ads, CTM, Salesforce).  

The platform provides:
- Secure, isolated data ingestion per client
- AI-powered insights and recommendations
- Tier-based access control
- Strict data privacy and isolation guarantees

This document defines **architecture rules, data usage logic, roles, permissions, onboarding, billing, and AI guardrails**.

---

## 2. Core Architectural Principles

### 2.1 Multi-Tenancy with Strict Data Isolation
- Each client account is logically isolated
- Clients can **only access their own data**
- No client can view, infer, or reference another client’s data
- Aggregated data may be used **only for pattern learning**, never exposed directly

**Non-negotiable rule:**  
Client data must never be mixed, leaked, referenced, or indirectly exposed.

---

## 3. Data Sources & Integrations

### 3.1 Primary Integrations
- Google Ads (required for base tier)
- Meta Ads (optional, tier-based)
- CallTrackingMetrics (optional, tier-based)
- Salesforce (optional, tier-based)

### 3.2 API Connection Flow
1. User subscribes to a tier
2. User connects allowed APIs (based on tier)
3. Historical data pull begins
4. Dedicated Celery worker is assigned
5. Daily sync runs while subscription is active

---

## 4. Data Ingestion & Processing

### 4.1 Historical Data Pull
- Initial pull retrieves full historical data (configurable lookback)
- System communicates expected processing time to the user

### 4.2 Ongoing Sync
- Celery workers run daily ingestion jobs
- Jobs are tied to:
  - Client ID
  - Data source
  - Subscription status

### 4.3 Subscription Enforcement
- Active → ingestion enabled
- Paused / Canceled → ingestion stopped or limited

---

## 5. Machine Learning & Insight Logic

### 5.1 Pattern Learning
- Client-specific models learn from individual account performance
- Global models learn from **aggregated, anonymized, compound data**

### 5.2 40 / 40 / 20 Recommendation Rule
When generating recommendations for a client:

- 40% → Client’s own historical performance
- 40% → Aggregated platform-wide success patterns (non-identifiable)
- 20% → LLM reasoning and strategic freedom

### 5.3 LLM Guardrails (Critical)
The LLM **must**:
- Speak only about the requesting client’s data
- Never mention other clients
- Never reference “our database shows other accounts…”
- Never expose comparative benchmarks tied to specific accounts

#### Example (Allowed Output)
> “I recommend pausing the keyword ‘dog’ due to high spend, low conversion rate, and weak call performance in your account.”

#### Example (Disallowed Output)
> “Other advertisers like you perform better when they pause this keyword.”

---

## 6. Dashboards

### 6.1 Available Dashboards
- Main Dashboard
- Meta Ads Dashboard

### 6.2 Dashboard Rules
- Dashboards display **only the client’s data**
- No cross-account visibility
- Widgets respect tier permissions

---

## 7. Roles & Permissions

### 7.1 Internal Admin Role (ClearPath)
**Email domain:** `@clearpathtx.com`

Capabilities:
- View all client accounts
- Ask questions across accounts (internal tooling)
- Debug ingestion and AI outputs
- Manage users and subscriptions

This role has **global visibility**.

---

### 7.2 Client User Role
Capabilities:
- View only their company’s data
- Access only features allowed by their tier
- Ask AI questions scoped to their account

Example:
- Tier 1 → Google Ads + Dashboard + AI Analyzer
- No Meta Ads unless tier includes it

---

### 7.3 Onboarding Admin Role
Purpose-built operational role.

Capabilities:
- Create and manage client accounts
- Assign and modify tiers
- Manage subscriptions
- Assist with API connections
- View client activity (operational metadata)
- Pause, resume, or terminate accounts upon request

This role **does not** have unrestricted access to all client analytics unless explicitly granted.

---

## 8. Client Onboarding Flow

1. User clicks **Sign Up**
2. Tier selection page is displayed
3. User selects desired tier
4. User enters account + billing details
5. User connects APIs
6. Historical ingestion begins
7. Celery worker is assigned
8. UI communicates sync progress

---

## 9. Tier Management

### 9.1 Tier Behavior
- Features and integrations are gated by tier
- Users can upgrade or downgrade at any time
- Feature access updates immediately or per billing cycle rules

### 9.2 In-App Controls
Client UI must allow:
- Upgrade tier
- Downgrade tier

---

## 10. Cancellation & Account Control

- Clients must call the provided number to cancel
- Onboarding/Admin role handles:
  - Subscription edits
  - Pausing accounts
  - Terminating accounts
  - Adjusting charges when required

Goal: avoid termination unless client requests it.

---

## 11. Pricing (Current Draft)

- Base Tier: **$500/month**
  - Limited features (to be finalized)
- Higher tiers unlock:
  - More data sources
  - Advanced dashboards
  - Expanded AI capabilities

Tier definitions to be provided later.

---

## 12. Stripe Billing Integration

### 12.1 Install Stripe CLI
```bash
brew install stripe/stripe-cli/stripe



