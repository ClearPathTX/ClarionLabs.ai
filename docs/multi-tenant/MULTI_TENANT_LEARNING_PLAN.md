# Multi-Tenant Learning System - Implementation Plan

**Created:** 2025-12-22
**Status:** PLANNED (for future implementation)
**Goal:** Enable individual users to sign up, connect their Google Ads data, and receive AI recommendations based on their own data PLUS collective learnings from all accounts.

---

## Vision

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          THE END STATE                                      │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   NEW USER SIGNS UP                                                         │
│         │                                                                   │
│         ▼                                                                   │
│   Connects Google Ads Account (OAuth)                                       │
│         │                                                                   │
│         ▼                                                                   │
│   System pulls historical search_term_performance                           │
│         │                                                                   │
│         ▼                                                                   │
│   AI Analyst gives recommendations using:                                   │
│   ├── Their own data (what's working for them)                             │
│   ├── Global learnings (what works across ALL accounts)                    │
│   ├── Industry learnings (what works for similar businesses)               │
│   └── Account learnings (what's worked for them historically)              │
│         │                                                                   │
│         ▼                                                                   │
│   User implements recommendations                                           │
│         │                                                                   │
│         ▼                                                                   │
│   System measures outcomes → feeds back into learnings                      │
│   (improves recommendations for everyone!)                                  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Current State (Completed)

| Component | Status | Notes |
|-----------|--------|-------|
| Global learnings | ✅ Done | 140 patterns in search_term_learnings |
| Historical analysis | ✅ Done | Analyzes search_term_performance data |
| Feedback loop | ✅ Done | Daily extraction at 6:30 AM UTC |
| Positive change outcomes | ✅ Done | Measures conv growth, CPA improvement, CVR improvement |

---

## Implementation Phases

### Phase 1: Current State ✅ COMPLETE

**What exists:**
- `search_term_learnings` table with global patterns
- `extract_search_term_learnings()` Celery task
- `_apply_learning_adjustments()` method in SearchTermKeywordOptimizer
- Historical analysis with positive change outcomes
- 140 patterns learned from 7 accounts, 19 campaigns

**Limitations:**
- All patterns are global (not segmented)
- No multi-tenant support
- Single Google Ads connection

---

### Phase 2: Account-Level Segmentation

**Goal:** Store and retrieve learnings at both global AND account level

**Database Changes:**
```sql
-- Add columns to search_term_learnings
ALTER TABLE search_term_learnings ADD COLUMN customer_id BIGINT;
ALTER TABLE search_term_learnings ADD COLUMN learning_tier VARCHAR(20) DEFAULT 'global';
-- learning_tier: 'global', 'industry', 'account'

-- Add index for account-specific lookups
CREATE INDEX ix_search_term_learnings_customer_tier
    ON search_term_learnings(customer_id, learning_tier, confidence DESC);

-- Update unique constraint to allow same pattern at different tiers
ALTER TABLE search_term_learnings DROP CONSTRAINT IF EXISTS search_term_learnings_pattern_key;
ALTER TABLE search_term_learnings ADD CONSTRAINT search_term_learnings_pattern_tier_customer_key
    UNIQUE (pattern, learning_tier, customer_id);
```

**Code Changes:**

1. **Update `extract_search_term_learnings()` task:**
```python
def extract_search_term_learnings():
    # Extract GLOBAL patterns (all accounts combined)
    extract_patterns(tier='global', customer_id=None)

    # Extract ACCOUNT-SPECIFIC patterns (per customer_id)
    for customer_id in get_distinct_customer_ids():
        extract_patterns(tier='account', customer_id=customer_id)
```

2. **Update `_apply_learning_adjustments()` method:**
```python
def _apply_learning_adjustments(self, df, customer_id=None):
    # Get global learnings
    global_learnings = get_learnings(tier='global')

    # Get account-specific learnings (if customer_id provided)
    account_learnings = get_learnings(tier='account', customer_id=customer_id)

    # Weighted combination
    # Account-specific: 60% weight (if exists)
    # Global: 40% weight (always)
    for pattern in df['search_term']:
        global_adj = global_learnings.get(pattern, 1.0)
        account_adj = account_learnings.get(pattern, 1.0)

        if account_adj != 1.0:  # Has account-specific learning
            adjustment = (account_adj * 0.6) + (global_adj * 0.4)
        else:
            adjustment = global_adj
```

**Files to Modify:**
- `alembic/versions/015_add_account_segmentation.py` (new migration)
- `app/workers/search_term_learning_tasks.py`
- `app/ml/search_term_optimizer.py`

**Estimated Effort:** 4-6 hours

---

### Phase 3: Industry/Vertical Segmentation

**Goal:** Group learnings by industry so new users benefit from industry-specific patterns immediately

**Database Changes:**
```sql
-- Add industry column
ALTER TABLE search_term_learnings ADD COLUMN industry VARCHAR(50);

-- Add accounts/customers table if not exists
CREATE TABLE IF NOT EXISTS customer_profiles (
    customer_id BIGINT PRIMARY KEY,
    customer_name VARCHAR(255),
    industry VARCHAR(50),
    vertical VARCHAR(50),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Predefined industries
-- 'addiction_treatment', 'legal_services', 'healthcare', 'home_services',
-- 'financial_services', 'education', 'ecommerce', 'saas', 'other'
```

**Code Changes:**

1. **Add industry detection (optional - can be manual):**
```python
def detect_industry(customer_id):
    """Analyze campaign names and search terms to guess industry"""
    # Look for keywords like 'rehab', 'attorney', 'plumber', etc.
    pass
```

2. **Update extraction to include industry tier:**
```python
def extract_search_term_learnings():
    # Global
    extract_patterns(tier='global')

    # Industry
    for industry in get_distinct_industries():
        extract_patterns(tier='industry', industry=industry)

    # Account
    for customer_id in get_distinct_customer_ids():
        extract_patterns(tier='account', customer_id=customer_id)
```

3. **Update scoring with 3-tier weights:**
```python
def get_learning_adjustment(search_term, customer_id, industry):
    global_adj = get_learning(search_term, tier='global')
    industry_adj = get_learning(search_term, tier='industry', industry=industry)
    account_adj = get_learning(search_term, tier='account', customer_id=customer_id)

    # Weighted combination
    # Account: 40%, Industry: 30%, Global: 30%
    weights = {'account': 0.40, 'industry': 0.30, 'global': 0.30}

    adjustment = (
        account_adj * weights['account'] +
        industry_adj * weights['industry'] +
        global_adj * weights['global']
    )
    return adjustment
```

**Files to Modify:**
- `alembic/versions/016_add_industry_segmentation.py` (new migration)
- `app/workers/search_term_learning_tasks.py`
- `app/ml/search_term_optimizer.py`
- `app/models/customer_profile.py` (new model)

**Estimated Effort:** 6-8 hours

---

### Phase 4: Multi-Tenant User System

**Goal:** Allow individual users to sign up and manage their own accounts

**New Components:**

1. **User Authentication:**
```python
# app/models/user.py
class User(Base):
    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True)
    password_hash = Column(String)
    created_at = Column(DateTime)

    # Relationships
    google_ads_accounts = relationship("GoogleAdsAccount")
```

2. **Google Ads OAuth Connection:**
```python
# app/models/google_ads_account.py
class GoogleAdsAccount(Base):
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    customer_id = Column(BigInteger)  # Google Ads customer ID
    refresh_token = Column(String)  # Encrypted
    access_token = Column(String)   # Encrypted
    connected_at = Column(DateTime)
    last_sync = Column(DateTime)
```

3. **Automatic Historical Pull on Signup:**
```python
# app/services/onboarding.py
async def onboard_new_account(user_id, customer_id):
    """Called when user connects their Google Ads account"""

    # 1. Pull historical search term data (last 90-180 days)
    await pull_search_term_performance(customer_id, days=180)

    # 2. Run historical analysis for this account
    await run_historical_analysis(customer_id)

    # 3. Generate initial recommendations
    recommendations = await generate_recommendations(customer_id)

    # 4. Notify user
    await send_welcome_email(user_id, recommendations)
```

4. **API Endpoints:**
```python
# app/routes/auth.py
POST /api/auth/signup          # Create account
POST /api/auth/login           # Login
POST /api/auth/google-ads/connect  # OAuth flow for Google Ads

# app/routes/recommendations.py
GET  /api/recommendations      # Get recommendations for user's accounts
POST /api/recommendations/{id}/implement  # Mark as implemented
GET  /api/recommendations/{id}/measure    # Get measurement results

# app/routes/learnings.py
GET  /api/learnings/global     # View global learnings
GET  /api/learnings/account    # View account-specific learnings
```

**New Files:**
- `app/models/user.py`
- `app/models/google_ads_account.py`
- `app/routes/auth.py`
- `app/routes/recommendations.py`
- `app/services/onboarding.py`
- `app/services/google_ads_oauth.py`
- `alembic/versions/017_add_user_tables.py`

**Estimated Effort:** 2-3 weeks

---

### Phase 5: Frontend Dashboard

**Goal:** User-facing dashboard to view recommendations and track performance

**Pages:**
1. **Login/Signup**
2. **Connect Google Ads** (OAuth flow)
3. **Dashboard**
   - Current recommendations
   - Implementation status
   - Performance metrics
4. **Learnings Explorer**
   - View what patterns the system has learned
   - Filter by global/industry/account
5. **Settings**
   - Account management
   - Notification preferences

**Tech Stack Options:**
- Current: React (Front_End_UI/clearpath-ui)
- Alternative: Next.js for SSR

**Estimated Effort:** 2-4 weeks

---

## Data Flow Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         MULTI-TENANT DATA FLOW                              │
└─────────────────────────────────────────────────────────────────────────────┘

    USER SIGNUP                         EXISTING USERS
         │                                    │
         ▼                                    │
    ┌─────────────┐                           │
    │ OAuth Flow  │                           │
    │ Google Ads  │                           │
    └─────────────┘                           │
         │                                    │
         ▼                                    ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │                    GOOGLE ADS API                               │
    │    Pull: search_term_performance, campaign data, etc.           │
    └─────────────────────────────────────────────────────────────────┘
         │                                    │
         ▼                                    ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │                    DATA WAREHOUSE                               │
    │                                                                 │
    │   search_term_performance (416K+ rows)                         │
    │   ├── customer_id (account identifier)                         │
    │   ├── campaign_id                                              │
    │   ├── search_term                                              │
    │   ├── conversions, cost, clicks, etc.                          │
    │   └── date                                                     │
    │                                                                 │
    └─────────────────────────────────────────────────────────────────┘
         │
         ▼ (Daily 6:30 AM UTC)
    ┌─────────────────────────────────────────────────────────────────┐
    │              LEARNING EXTRACTION ENGINE                         │
    │                                                                 │
    │   FOR each tier (global, industry, account):                   │
    │       Analyze search term performance                           │
    │       Calculate: conv_growth, cpa_improvement, cvr_improvement  │
    │       Store patterns in search_term_learnings                   │
    │                                                                 │
    └─────────────────────────────────────────────────────────────────┘
         │
         ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │                  LEARNINGS DATABASE                             │
    │                                                                 │
    │   search_term_learnings                                         │
    │   ├── pattern                                                   │
    │   ├── learning_tier ('global', 'industry', 'account')          │
    │   ├── customer_id (NULL for global/industry)                   │
    │   ├── industry (NULL for global/account)                       │
    │   ├── success_rate (positive change outcome)                   │
    │   ├── avg_accuracy                                             │
    │   ├── confidence                                               │
    │   └── measured_count                                           │
    │                                                                 │
    └─────────────────────────────────────────────────────────────────┘
         │
         ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │                   AI ANALYST                                    │
    │                                                                 │
    │   User asks: "What search terms should I add?"                 │
    │                                                                 │
    │   SearchTermKeywordOptimizer:                                  │
    │   1. Base scoring from user's data                             │
    │   2. Apply learning adjustments:                               │
    │      └── get_weighted_adjustment(                              │
    │            global=0.30,                                        │
    │            industry=0.30,                                      │
    │            account=0.40                                        │
    │          )                                                     │
    │   3. Return personalized recommendations                       │
    │                                                                 │
    └─────────────────────────────────────────────────────────────────┘
         │
         ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │                   USER DASHBOARD                                │
    │                                                                 │
    │   "Based on your data and learnings from 500+ accounts:        │
    │                                                                 │
    │    1. Add 'na meetings near me' as exact match                 │
    │       Estimated impact: $450/month                             │
    │       Confidence: 92% (high - proven across industry)          │
    │                                                                 │
    │    2. Add 'narcotics anonymous' as phrase match                │
    │       Estimated impact: $380/month                             │
    │       Confidence: 88%                                          │
    │                                                                 │
    │    [Implement] [Dismiss] [Ask AI]"                             │
    │                                                                 │
    └─────────────────────────────────────────────────────────────────┘
```

---

## Database Schema (Final State)

```sql
-- Users and Authentication
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    last_login TIMESTAMP
);

-- Google Ads Account Connections
CREATE TABLE google_ads_accounts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    customer_id BIGINT NOT NULL,
    customer_name VARCHAR(255),
    refresh_token TEXT,  -- Encrypted
    connected_at TIMESTAMP DEFAULT NOW(),
    last_sync TIMESTAMP,
    industry VARCHAR(50),
    UNIQUE(user_id, customer_id)
);

-- Learnings (Updated)
CREATE TABLE search_term_learnings (
    id SERIAL PRIMARY KEY,
    pattern VARCHAR(255) NOT NULL,
    learning_tier VARCHAR(20) DEFAULT 'global',  -- NEW
    customer_id BIGINT,                          -- NEW (NULL for global/industry)
    industry VARCHAR(50),                        -- NEW (NULL for global/account)
    recommendation_type VARCHAR(50),
    search_term_quality VARCHAR(50),
    success_rate FLOAT,
    avg_accuracy FLOAT,
    confidence INTEGER,
    measured_count INTEGER,
    avg_impact FLOAT,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(pattern, learning_tier, customer_id, industry)
);

-- Indexes
CREATE INDEX ix_learnings_global ON search_term_learnings(learning_tier, confidence DESC)
    WHERE learning_tier = 'global';
CREATE INDEX ix_learnings_industry ON search_term_learnings(industry, learning_tier, confidence DESC)
    WHERE learning_tier = 'industry';
CREATE INDEX ix_learnings_account ON search_term_learnings(customer_id, learning_tier, confidence DESC)
    WHERE learning_tier = 'account';
```

---

## Timeline Estimate

| Phase | Description | Effort | Dependencies |
|-------|-------------|--------|--------------|
| Phase 1 | Global Learnings | ✅ Done | - |
| Phase 2 | Account Segmentation | 4-6 hours | Phase 1 |
| Phase 3 | Industry Segmentation | 6-8 hours | Phase 2 |
| Phase 4 | Multi-Tenant User System | 2-3 weeks | Phase 3 |
| Phase 5 | Frontend Dashboard | 2-4 weeks | Phase 4 |

**Total Estimated Effort:** 5-8 weeks for full multi-tenant platform

---

## Quick Start for Phase 2

When ready to implement Phase 2 (account segmentation), run:

```bash
# 1. Create migration
docker-compose exec backend alembic revision -m "add_account_segmentation"

# 2. Edit migration file with schema changes above

# 3. Apply migration
docker-compose exec backend alembic upgrade head

# 4. Update code files

# 5. Re-run historical analysis with account segmentation
docker-compose exec backend python3 -c "
from app.workers.search_term_learning_tasks import extract_search_term_learnings_by_account
extract_search_term_learnings_by_account()
"
```

---

## Questions to Answer Before Implementation

1. **How many accounts do you expect?**
   - <100: Phase 2 sufficient
   - 100-1000: Phase 3 recommended
   - 1000+: Full Phase 4-5 needed

2. **Will accounts be in different industries?**
   - Same industry: Skip Phase 3
   - Multiple industries: Phase 3 important

3. **Self-service or managed?**
   - Managed: Can skip Phase 4-5, use internal tools
   - Self-service: Need full Phase 4-5

4. **Pricing model?**
   - Free tier with limits?
   - Per-account pricing?
   - This affects dashboard design

---

## Files Reference

**Current Implementation (Phase 1):**
- `app/workers/search_term_learning_tasks.py` - Learning extraction
- `app/ml/search_term_optimizer.py` - Scoring with adjustments
- `app/workers/celery_app.py` - Task scheduling
- `alembic/versions/014_add_search_term_learnings_table.py` - Schema

**Documentation:**
- `SEARCH_TERM_FEEDBACK_LOOP_IMPLEMENTATION.md` - Current implementation
- `OPTION_B_IMPLEMENTATION_SUMMARY.md` - What was built
- `MANUAL_TESTING_REPORT.md` - Test results
- `MULTI_TENANT_LEARNING_PLAN.md` - This file (future plan)

---

**Status:** SAVED FOR FUTURE IMPLEMENTATION

When ready to proceed, start with Phase 2 (Account Segmentation) and work through each phase sequentially.
