# Tenant Onboarding Automation Plan

**Created:** 2025-01-13
**Updated:** 2026-02-10
**Status:** PLANNED
**Depends on:** [MULTI_TENANT_DATABASE_ARCHITECTURE.md](MULTI_TENANT_DATABASE_ARCHITECTURE.md) (must be completed first)
**Related:** [AWS_ECS_MIGRATION_PLAN.md](AWS_ECS_MIGRATION_PLAN.md) (compatible, can run in parallel)

## Overview

This plan automates the onboarding of new tenants who need to connect their Google Ads and Meta Ads accounts. It builds on the multi-tenant database architecture (organizations, RLS, org-level ad account tables) and adds:

- Self-service OAuth connection flows (Google Ads implementation; Meta already done)
- Automatic historical data pull on connection (3 years Google, 37 months Meta)
- Automated daily incremental sync for all tenants via Celery Beat
- Sync job tracking with progress and error handling
- API rate limiting per platform

---

## What Already Exists (Codebase Audit)

Before defining what to build, here's what the codebase already provides:

### Already Built

| Component | Status | Location |
|-----------|--------|----------|
| Salesforce OAuth flow | Complete | `app/routes/saas_api.py` (lines 569-773) |
| Meta Ads OAuth flow | Complete | `app/routes/saas_api.py` (lines 1078-1289) |
| Meta Ads account selection | Complete | `POST /saas/oauth/meta-ads/select-account` |
| Meta System User token connect | Complete | `POST /saas/connections/meta-ads/token` |
| Google Ads OAuth routes | Stubbed (501) | `app/routes/saas_api.py` (lines 496-533) |
| OAuth token refresh service | Complete | `app/services/oauth_token_service.py` |
| Token encryption (Fernet) | Complete | Used in `saas_models.py` (`encrypt_token`/`decrypt_token`) |
| SaaS OAuth connection model | Complete | `app/models/saas_models.py` (`SaaSoAuthConnection`) |
| Organization models | Pending | `MULTI_TENANT_DATABASE_ARCHITECTURE.md` (in progress) |
| Org Google Ads account model | Pending | Migration 033 (`OrganizationGoogleAdsAccount`) |
| Org Meta Ads account model | Pending | Migration 033 (`OrganizationMetaAdsAccount`) |
| Google Ads API client | Complete | `app/integrations/google_ads_client.py` |
| Google Ads service layer | Complete | `app/services/google_ads_service.py` |
| Meta Ads data tables | Multi-account ready | All have `account_id` FK |
| Meta Ads dashboard routes (SaaS) | Complete | `app/routes/saas_meta_api.py` (live API calls) |
| Meta Ads dashboard routes (legacy) | Complete | `app/routes/meta_api.py` (database queries) |
| Meta Lead Ads webhook | Complete | `app/routes/meta_leads_api.py` |
| Celery infrastructure | Complete | `app/workers/celery_app.py` |
| Connection management endpoints | Complete | `GET/DELETE /saas/connections/*` |
| Org member management | Complete | `app/routes/saas_organization_api.py` |

### Not Yet Built (This Plan's Scope)

| Component | Priority | Notes |
|-----------|----------|-------|
| Google Ads OAuth implementation | High | Routes exist but return 501 |
| Google Ads historical data sync | High | No sync tasks exist |
| Meta Ads historical data sync | High | No sync tasks exist |
| Google Ads daily incremental sync | High | No Celery Beat schedule |
| Meta Ads daily incremental sync | High | No Celery Beat schedule |
| Meta Ads API client class | High | SaaS routes call API directly, no reusable client |
| Data sync job tracking model | Medium | No `data_sync_jobs` table |
| API rate limiter service | Medium | No rate limiting on API calls |
| Token refresh Celery task | Medium | Refresh exists in `oauth_token_service` but no scheduled task |
| Bridge: SaaS OAuth -> Org account | Medium | OAuth creates `SaaSoAuthConnection`, needs to also create `OrganizationGoogleAdsAccount` |
| Google Ads `organization_id` on data tables | Blocker | `campaign_performance` has `customer_id` (int) but no `organization_id` FK |

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    TENANT ONBOARDING WORKFLOW                           │
└─────────────────────────────────────────────────────────────────────────┘

  NEW TENANT                                    EXISTING TENANTS
       │                                               │
       ▼                                               │
  ┌─────────────────┐                                  │
  │ SaaS OAuth Flow │                                  │
  │ (saas_api.py)   │                                  │
  │ Google: Implement│                                  │
  │ Meta: Done ✅    │                                  │
  └────────┬────────┘                                  │
           │                                           │
           ▼                                           │
  ┌─────────────────────────────────────────────────────────────────┐
  │  SaaSoAuthConnection (user-level, per-service)                  │
  │  + OrganizationGoogleAdsAccount / OrganizationMetaAdsAccount   │
  │  - Encrypted OAuth tokens (Fernet)                              │
  │  - Account ID, name, health status                              │
  └────────┬────────────────────────────────────────────────────────┘
           │                                           │
           ▼                                           ▼
  ┌─────────────────┐                      ┌─────────────────┐
  │ HISTORICAL SYNC │                      │   DAILY SYNC    │
  │ (One-time)      │                      │   (Celery Beat) │
  │                 │                      │                 │
  │ • 3 years GA    │     completes        │ • Yesterday's   │
  │ • 37 months Meta│ ───────────────────▶ │   data only     │
  │ • Chunked by    │                      │ • All active    │
  │   month         │                      │   connections   │
  │ • Progress in   │                      │ • 5 AM UTC (GA) │
  │   data_sync_jobs│                      │ • 6 AM UTC (Meta│
  └────────┬────────┘                      └────────┬────────┘
           │                                        │
           └────────────────────┬───────────────────┘
                                │
                                ▼
  ┌─────────────────────────────────────────────────────────────────┐
  │                    MARKETING DATABASE                           │
  │  campaign_performance, keyword_performance (+ organization_id)  │
  │  meta_ads_insights_daily, meta_ads_campaigns (already have      │
  │  account_id, will get organization_id from multi-tenant plan)   │
  └─────────────────────────────────────────────────────────────────┘
```

---

## Implementation Plan

### Phase 1: Data Sync Job Tracking Model

The multi-tenant architecture plan creates `organizations`, `organization_google_ads_accounts`, and `organization_meta_ads_accounts`. This phase adds sync job tracking on top.

**New table (Alembic migration):**

```sql
CREATE TABLE data_sync_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,

    -- Job Type
    platform VARCHAR(20) NOT NULL,      -- 'google_ads', 'meta_ads'
    job_type VARCHAR(50) NOT NULL,      -- 'historical_full', 'daily_incremental', 'manual'
    connection_id UUID NOT NULL,        -- FK to org_google_ads_accounts or org_meta_ads_accounts

    -- Job Status
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    -- Values: pending, running, completed, failed, cancelled
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,

    -- Progress Tracking
    total_items INTEGER,
    processed_items INTEGER DEFAULT 0,
    failed_items INTEGER DEFAULT 0,
    progress_details JSONB,
    -- Example: {"current_phase": "keywords", "current_month": "2024-06",
    --           "campaigns": {"total": 50, "done": 25}, "keywords": {"total": 5000, "done": 2500}}

    -- Date Range
    date_start DATE,
    date_end DATE,

    -- Error Handling
    error_message TEXT,
    error_details JSONB,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,

    -- Celery Reference
    celery_task_id VARCHAR(255),

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX ix_sync_jobs_org_status ON data_sync_jobs(organization_id, status);
CREATE INDEX ix_sync_jobs_platform_status ON data_sync_jobs(platform, status);
```

**Add sync fields to existing org account tables:**

The `OrganizationGoogleAdsAccount` and `OrganizationMetaAdsAccount` models (from multi-tenant plan) need these additional columns:

```sql
-- Add to both org account tables
ALTER TABLE organization_google_ads_accounts ADD COLUMN sync_enabled BOOLEAN DEFAULT true;
ALTER TABLE organization_google_ads_accounts ADD COLUMN last_sync_status VARCHAR(50);
ALTER TABLE organization_google_ads_accounts ADD COLUMN last_sync_error TEXT;
ALTER TABLE organization_google_ads_accounts ADD COLUMN historical_sync_status VARCHAR(50) DEFAULT 'pending';
ALTER TABLE organization_google_ads_accounts ADD COLUMN historical_sync_completed_at TIMESTAMP WITH TIME ZONE;

-- Same for meta
ALTER TABLE organization_meta_ads_accounts ADD COLUMN sync_enabled BOOLEAN DEFAULT true;
ALTER TABLE organization_meta_ads_accounts ADD COLUMN last_sync_status VARCHAR(50);
ALTER TABLE organization_meta_ads_accounts ADD COLUMN last_sync_error TEXT;
ALTER TABLE organization_meta_ads_accounts ADD COLUMN historical_sync_status VARCHAR(50) DEFAULT 'pending';
ALTER TABLE organization_meta_ads_accounts ADD COLUMN historical_sync_completed_at TIMESTAMP WITH TIME ZONE;
```

---

### Phase 2: Implement Google Ads OAuth

The routes already exist at `GET /saas/oauth/google-ads/authorize` and `GET /saas/oauth/google-ads/callback` but return 501. Implement them following the Salesforce OAuth pattern in the same file.

**Modify:** `app/routes/saas_api.py`

**`GET /saas/oauth/google-ads/authorize`:**
1. Generate Google OAuth URL with state parameter (encrypted, contains `user_id`)
2. Scopes: `https://www.googleapis.com/auth/adwords`
3. Use `GOOGLE_ADS_CLIENT_ID` from env (already in compose files)
4. Redirect user to Google consent screen

**`GET /saas/oauth/google-ads/callback`:**
1. Validate state parameter, extract `user_id`
2. Exchange authorization code for refresh token + access token
3. Use refresh token to call Google Ads API: list accessible customer IDs
4. Create `SaaSoAuthConnection` record (service=`google_ads`, tokens encrypted)
5. **Bridge to org level:** Also create/update `OrganizationGoogleAdsAccount` record linking to user's organization
6. Return success with list of accessible accounts

**Add account selection endpoint (if multiple accounts):**
`POST /saas/oauth/google-ads/select-account` -- same pattern as Meta's `select-account` endpoint.

**New env vars needed:**
- `GOOGLE_ADS_OAUTH_CLIENT_ID` -- for OAuth flow (may differ from existing `GOOGLE_ADS_CLIENT_ID`)
- `GOOGLE_ADS_OAUTH_CLIENT_SECRET` -- for token exchange

> **Note:** The existing `GoogleAdsClient` in `app/integrations/google_ads_client.py` reads credentials from env vars. For multi-tenant, refactor the factory function `get_google_ads_client()` to accept credentials as parameters so it can be instantiated per-org from database-stored tokens.

---

### Phase 3: Meta Ads API Client

Currently, `app/routes/saas_meta_api.py` calls the Meta Graph API directly with inline `httpx` calls. Extract this into a reusable client class for use by sync workers.

**New file:** `app/integrations/meta_ads_client.py`

```python
class MetaAdsClient:
    """Reusable Meta Ads API client for multi-tenant data sync."""

    def __init__(self, access_token: str, account_id: str, api_version: str = "v21.0"):
        self.access_token = access_token
        self.account_id = account_id
        self.base_url = f"https://graph.facebook.com/{api_version}"

    async def get_campaigns(self, fields: list[str] = None) -> list[dict]:
        """Fetch all campaigns with pagination."""

    async def get_ad_sets(self, fields: list[str] = None) -> list[dict]:
        """Fetch all ad sets with targeting info."""

    async def get_ads(self, fields: list[str] = None) -> list[dict]:
        """Fetch all ads with creative references."""

    async def get_creatives(self, fields: list[str] = None) -> list[dict]:
        """Fetch all ad creatives."""

    async def get_insights(
        self, date_start: str, date_end: str,
        level: str = "ad",  # campaign, adset, ad
        breakdowns: list[str] = None,  # age, gender
        fields: list[str] = None
    ) -> list[dict]:
        """Fetch insights with date range and breakdowns. Handles pagination."""

    async def get_images(self) -> list[dict]:
        """Fetch ad images with hashes and URLs."""
```

**Pattern to follow:** The existing `GoogleAdsClient` class structure. Also reference the inline API calls in `saas_meta_api.py` (lines using `httpx.AsyncClient`) for the actual field lists and URL patterns.

---

### Phase 4: Historical Data Sync Tasks

**New file:** `app/workers/google_ads_sync_tasks.py`

```python
@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=300,
    retry_backoff=True,
    retry_backoff_max=3600,
)
def sync_google_ads_historical(self, connection_id: str, job_id: str):
    """
    Pull maximum historical data (~3 years) for a Google Ads account.

    Strategy:
    - Split into 30-day chunks (Google Ads API handles large ranges poorly)
    - Sync entities in order: campaigns -> ad_groups -> keywords -> search_terms -> ads
    - Update data_sync_jobs.progress_details after each chunk
    - On failure: record error, retry with exponential backoff
    - On resume: read progress_details to find last completed chunk

    Data pulled (into marketing DB tables):
    - campaign_performance (daily metrics per campaign)
    - keyword_performance (daily metrics per keyword)
    - search_term_performance (daily search term report)
    - ad_group_performance (daily metrics per ad group)

    GAQL queries follow same patterns as existing GoogleAdsClient methods.
    Each record gets organization_id set from the connection's org.
    """
```

**New file:** `app/workers/meta_ads_sync_tasks.py`

```python
@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=300,
    retry_backoff=True,
    retry_backoff_max=3600,
)
def sync_meta_ads_historical(self, connection_id: str, job_id: str):
    """
    Pull maximum historical data (~37 months) for a Meta Ads account.

    Strategy:
    - Sync structure first: accounts -> campaigns -> ad_sets -> ads -> creatives
    - Then sync insights in 30-day chunks (Meta API limit)
    - Download images to S3 (existing pattern in meta_leads_api.py)
    - Update data_sync_jobs.progress_details after each phase

    Data pulled (into marketing DB tables):
    - meta_ads_accounts
    - meta_ads_campaigns
    - meta_ads_ad_sets (with targeting JSONB)
    - meta_ads_ads
    - meta_ads_creatives
    - meta_ads_images (download to S3: clarion-meta-ads-media bucket)
    - meta_ads_insights_daily
    - meta_ads_insights_demographics
    """
```

**Trigger on connection:** After OAuth callback creates the org account record, automatically queue the historical sync:

```python
# In the OAuth callback, after creating OrganizationGoogleAdsAccount:
job = DataSyncJob(
    organization_id=org.id,
    platform="google_ads",
    job_type="historical_full",
    connection_id=account.id,
    status="pending",
    date_start=date.today() - timedelta(days=3*365),
    date_end=date.today() - timedelta(days=1),
)
db.add(job)
db.commit()
sync_google_ads_historical.delay(str(account.id), str(job.id))
```

---

### Phase 5: Automated Daily Sync

**Modify:** `app/workers/celery_app.py` -- add to `beat_schedule`:

```python
# Google Ads daily sync - 5 AM UTC (after Google's reporting day closes)
'sync-google-ads-daily': {
    'task': 'app.workers.google_ads_sync_tasks.sync_all_google_ads_daily',
    'schedule': crontab(hour=5, minute=0),
    'options': {'expires': 3600}
},

# Meta Ads daily sync - 6 AM UTC (staggered from Google)
'sync-meta-ads-daily': {
    'task': 'app.workers.meta_ads_sync_tasks.sync_all_meta_ads_daily',
    'schedule': crontab(hour=6, minute=0),
    'options': {'expires': 3600}
},

# Token refresh - every 6 hours (Meta long-lived tokens expire in 60 days)
'refresh-ad-platform-tokens': {
    'task': 'app.workers.oauth_tasks.refresh_expiring_tokens',
    'schedule': crontab(minute=0, hour='*/6'),
    'options': {'expires': 600}
},
```

**Daily sync logic** (follows existing `fireflies_tasks.py` pattern):

```python
@celery_app.task(bind=True)
def sync_all_google_ads_daily(self):
    """
    Fan-out: query all active Google Ads connections, queue one sync per connection.
    Error isolation: each org syncs independently.
    """
    connections = db.query(OrganizationGoogleAdsAccount)\
        .filter_by(is_active=True, sync_enabled=True)\
        .filter(OrganizationGoogleAdsAccount.historical_sync_status == 'completed')\
        .all()

    for conn in connections:
        try:
            sync_google_ads_incremental.delay(
                connection_id=str(conn.id),
                date=(date.today() - timedelta(days=1)).isoformat()
            )
        except Exception as e:
            logger.error(f"Failed to queue daily sync for org {conn.organization_id}: {e}")
            # Continue to next -- don't fail all orgs
```

> **Important:** Only sync accounts where `historical_sync_status == 'completed'`. Don't overlap historical and daily syncs.

**New file:** `app/workers/oauth_tasks.py`

```python
@celery_app.task(bind=True)
def refresh_expiring_tokens(self):
    """
    Refresh tokens approaching expiration.

    - Meta long-lived tokens: refresh 7 days before 60-day expiration
    - Google refresh tokens: don't expire, but access tokens do (1 hour)
    - Salesforce: refresh 90 minutes before 2-hour expiration

    Uses existing oauth_token_service.get_valid_token() which handles
    refresh logic per service type.
    """
```

> **Note:** `oauth_token_service.py` already has `refresh_meta_token()` and `refresh_salesforce_token()` methods. This task just iterates all connections and calls the existing service.

---

### Phase 6: Rate Limiting & Error Handling

**New file:** `app/services/api_rate_limiter.py`

| Platform | Limit | Strategy |
|----------|-------|----------|
| Google Ads | 15,000 operations/day per developer token | Token bucket in Redis, shared across all orgs |
| Meta Ads | 200 calls/hour per access token (per org) | Per-token rate limiter with exponential backoff |

```python
class APIRateLimiter:
    """Redis-backed rate limiter for external API calls."""

    def __init__(self, redis_client, platform: str, identifier: str):
        self.redis = redis_client
        self.key = f"rate_limit:{platform}:{identifier}"

    async def acquire(self, cost: int = 1) -> bool:
        """Check if operation is within rate limit. Returns True if allowed."""

    async def wait_if_needed(self, cost: int = 1):
        """Block until rate limit allows the operation."""

    @property
    def remaining(self) -> int:
        """Remaining operations in current window."""
```

**Error handling pattern for sync tasks:**

```python
@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=300,
    retry_backoff=True,
    retry_backoff_max=3600,
    autoretry_for=(RateLimitError, ConnectionError, httpx.TimeoutException)
)
def sync_task(self, connection_id: str, job_id: str):
    try:
        # Sync logic
        pass
    except RateLimitError as e:
        # Update job status, retry after rate limit resets
        update_job_status(job_id, "rate_limited", error=str(e))
        raise self.retry(countdown=e.retry_after or 300)
    except AuthenticationError as e:
        # Mark connection unhealthy, don't retry (needs re-auth)
        mark_connection_unhealthy(connection_id, str(e))
        update_job_status(job_id, "failed", error="Authentication expired")
        # Don't raise -- no retry for auth failures
```

**Alerting after consecutive failures:**

```python
# After 3 consecutive sync failures, notify org admins
if connection.consecutive_failures >= 3:
    # Use existing notification system
    NotificationService.send_to_org(
        org_id=connection.organization_id,
        title="Ad Account Sync Failing",
        message=f"{platform} sync has failed {connection.consecutive_failures} times. "
                f"Last error: {connection.last_sync_error}"
    )
```

---

## Bridge: SaaS OAuth -> Organization Account

The current OAuth flow creates a `SaaSoAuthConnection` (user-level). For tenant onboarding, the callback also needs to create/update the organization-level account record.

**Flow:**

```
1. User clicks "Connect Google Ads"
       │
       ▼
2. OAuth flow (saas_api.py, existing routes)
       │
       ▼
3. Callback creates SaaSoAuthConnection (user-level)   ← EXISTS
       │
       ▼
4. Look up user's organization via OrganizationMember   ← NEW
       │
       ▼
5. Create/update OrganizationGoogleAdsAccount            ← NEW
   (copy customer_id, tokens from SaaSoAuthConnection)
       │
       ▼
6. Queue historical sync job                              ← NEW
       │
       ▼
7. Send notification: "Data sync started"                 ← NEW
```

This bridge logic goes in the OAuth callback handlers. Both Google and Meta callbacks need it.

---

## Google Ads Multi-Tenant Client Refactor

The existing `GoogleAdsClient` in `app/integrations/google_ads_client.py` reads credentials from environment variables via a factory function. For multi-tenant use, it needs to accept credentials as parameters.

**Current:**
```python
def get_google_ads_client() -> GoogleAdsClient:
    return GoogleAdsClient(
        developer_token=os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN"),
        client_id=os.getenv("GOOGLE_ADS_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_ADS_CLIENT_SECRET"),
        refresh_token=os.getenv("GOOGLE_ADS_REFRESH_TOKEN"),
        customer_id=os.getenv("GOOGLE_ADS_CUSTOMER_ID"),
    )
```

**Multi-tenant (add new factory):**
```python
def get_google_ads_client_for_org(org_account: OrganizationGoogleAdsAccount) -> GoogleAdsClient:
    """Create a Google Ads client using org-level credentials."""
    return GoogleAdsClient(
        developer_token=os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN"),  # Shared across all orgs
        client_id=os.getenv("GOOGLE_ADS_CLIENT_ID"),              # Shared (our app)
        client_secret=os.getenv("GOOGLE_ADS_CLIENT_SECRET"),      # Shared (our app)
        refresh_token=decrypt_token(org_account.refresh_token),    # Per-org
        customer_id=str(org_account.customer_id),                  # Per-org
    )
```

> **Note:** `developer_token`, `client_id`, and `client_secret` are shared (they belong to our app). Only `refresh_token` and `customer_id` are per-org.

**Keep the existing factory** for backwards compatibility during migration. Legacy single-tenant routes can continue using `get_google_ads_client()`.

---

## Files Summary

### Files to Create

| File | Purpose |
|------|---------|
| `app/integrations/meta_ads_client.py` | Reusable Meta Ads API client class (extracted from inline calls in saas_meta_api.py) |
| `app/workers/google_ads_sync_tasks.py` | Google Ads historical + incremental sync Celery tasks |
| `app/workers/meta_ads_sync_tasks.py` | Meta Ads historical + incremental sync Celery tasks |
| `app/workers/oauth_tasks.py` | Scheduled token refresh task (calls existing oauth_token_service) |
| `app/services/api_rate_limiter.py` | Redis-backed rate limiting for external API calls |
| `alembic/versions/xxx_add_data_sync_jobs.py` | Migration for data_sync_jobs table |
| `alembic/versions/xxx_add_sync_fields_to_org_accounts.py` | Migration adding sync_enabled, historical_sync_status etc. |

### Files to Modify

| File | Changes |
|------|---------|
| `app/routes/saas_api.py` | Implement Google Ads OAuth (replace 501 stubs); add org-level bridge in callbacks |
| `app/integrations/google_ads_client.py` | Add `get_google_ads_client_for_org()` factory function |
| `app/workers/celery_app.py` | Add 3 new beat schedules (google daily, meta daily, token refresh) |
| `app/models/sqlalchemy_models.py` | Add `DataSyncJob` model; add sync fields to org account models |
| `app/main.py` | No changes needed -- SaaS routes already registered |

### Files to Reference (patterns to follow)

| File | Pattern |
|------|---------|
| `app/routes/saas_api.py` lines 569-773 | Salesforce OAuth flow (most complete OAuth example) |
| `app/services/oauth_token_service.py` | Token refresh logic, encryption, health tracking |
| `app/workers/fireflies_tasks.py` | Clean per-user sync pattern with error isolation |
| `app/routes/saas_meta_api.py` | Meta Graph API call patterns (fields, pagination, URL structure) |
| `app/routes/meta_api.py` | Database query patterns for Meta Ads dashboard (aggregation, JSONB) |

---

## API Endpoints

### Existing (no changes needed)

| Method | Endpoint | Status |
|--------|----------|--------|
| GET | `/saas/oauth/meta-ads/authorize` | Complete |
| GET | `/saas/oauth/meta-ads/callback` | Complete |
| POST | `/saas/oauth/meta-ads/select-account` | Complete |
| POST | `/saas/connections/meta-ads/token` | Complete |
| GET | `/saas/connections/status` | Complete |
| POST | `/saas/connections/{service}/test` | Complete |
| DELETE | `/saas/connections/{service}` | Complete |

### To Implement

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/saas/oauth/google-ads/authorize` | Implement (currently returns 501) |
| GET | `/saas/oauth/google-ads/callback` | Implement (currently returns 501) |
| POST | `/saas/oauth/google-ads/select-account` | New -- select from multiple customer IDs |
| GET | `/saas/organizations/{org_id}/sync-status` | Sync job status for all org connections |
| POST | `/saas/organizations/{org_id}/connections/{id}/trigger-sync` | Manual sync trigger |

---

## Onboarding Workflow

```
1. Tenant creates organization (saas_organization_api.py -- EXISTS)
       │
       ▼
2. Tenant clicks "Connect Google Ads" or "Connect Meta Ads" in settings
       │
       ▼
3. OAuth flow redirects to Google/Facebook consent screen
       │
       ▼
4. Callback receives code, exchanges for tokens
   - Creates SaaSoAuthConnection (encrypted)           ← EXISTS for Meta, IMPLEMENT for Google
       │
       ▼
5. System fetches accessible ad accounts
   - Google: list customer IDs via API
   - Meta: enumerate ad accounts from token             ← EXISTS
       │
       ▼
6. User selects account (if multiple)
   - Creates OrganizationGoogleAdsAccount or OrganizationMetaAdsAccount
       │
       ▼
7. Historical sync job created and queued automatically
   - data_sync_jobs record with status='pending'
   - Celery task dispatched
       │
       ▼
8. Notification sent: "Data sync started for [Account Name]"
       │
       ▼
9. Historical sync runs (chunked by month, progress tracked)
   - 3 years for Google Ads, 37 months for Meta Ads
   - Progress visible via /sync-status endpoint
       │
       ▼
10. On completion:
    - historical_sync_status = 'completed'
    - Account now included in daily sync schedule
    - Notification sent: "Account ready -- data available in dashboard"
```

---

## ECS Compatibility

This plan is fully compatible with the ECS migration (see `AWS_ECS_MIGRATION_PLAN.md`):

- **Celery worker auto-scaling** handles burst of historical syncs when new tenants connect
- **ElastiCache Redis** supports the API rate limiter (token bucket keys)
- **New OAuth secrets** (`GOOGLE_ADS_OAUTH_CLIENT_ID`, etc.) go into existing Secrets Manager JSON
- **Celery Beat** (single instance) handles the 3 new scheduled tasks
- **RDS connection limits:** With multiple tenants running concurrent syncs, verify `max_connections` is sufficient. Each sync task holds 1 DB session. Recommend `db.t3.small` (~150 connections) or higher.

---

## Verification Plan

1. **Google Ads OAuth Flow**
   - Connect test Google Ads account via OAuth
   - Verify `SaaSoAuthConnection` created with encrypted tokens
   - Verify `OrganizationGoogleAdsAccount` created and linked to org
   - Verify historical sync job queued automatically

2. **Meta Ads OAuth Flow** (regression test -- already works)
   - Connect test Meta Ads account
   - Verify org-level bridge creates `OrganizationMetaAdsAccount`
   - Verify historical sync job queued

3. **Historical Sync**
   - Verify Google Ads data pulled for full 3-year range
   - Verify Meta Ads data pulled for full 37-month range
   - Verify `data_sync_jobs.progress_details` updates in real-time
   - Test resumability: kill task mid-sync, restart, confirm it picks up from last chunk
   - Verify all records have `organization_id` set correctly

4. **Daily Sync**
   - Verify Celery Beat triggers at 5 AM / 6 AM UTC
   - Verify only accounts with `historical_sync_status='completed'` are synced
   - Verify yesterday's data appears correctly in dashboard
   - Test error isolation: break one org's token, confirm others still sync

5. **Rate Limiting**
   - Verify Google Ads stays under 15,000 ops/day
   - Verify Meta Ads stays under 200 calls/hour per token
   - Verify backoff works when rate limited

6. **Multi-tenant Isolation**
   - Connect two different org accounts
   - Verify each org only sees their own data in dashboards
   - Verify sync failure in one org doesn't affect others
   - Verify RLS prevents cross-org data leakage (after multi-tenant DB plan is complete)

7. **Token Refresh**
   - Verify Meta long-lived tokens refresh before 60-day expiration
   - Verify connections marked unhealthy when refresh fails
   - Verify notification sent after 3 consecutive failures
