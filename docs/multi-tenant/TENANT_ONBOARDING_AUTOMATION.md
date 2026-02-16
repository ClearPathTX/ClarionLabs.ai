# Tenant Onboarding Automation Plan

**Created:** 2025-01-13
**Rewritten:** 2026-02-16
**Status:** PLANNED
**Depends on:** [MULTI_TENANT_DATABASE_ARCHITECTURE.md](MULTI_TENANT_DATABASE_ARCHITECTURE.md) (COMPLETE)
**Related:** [AWS_ECS_MIGRATION_PLAN.md](../aws-infrastructure/AWS_ECS_MIGRATION_PLAN.md) (COMPLETE)

---

## Executive Summary

This plan defines how new tenants connect their ad platforms and receive automatic historical data backfill + ongoing daily syncs. The system spans **three separate codebases** that all write to the same `clarion_postgres` database:

| Codebase | Repo | Owns |
|----------|------|------|
| **ClarionLabs.ai** | This repo | Frontend, OAuth UI, connection management, sync status dashboard, orchestration triggers |
| **CPTS Backend** | `/ClearPath/CPTS-backend` | Google Ads, GA4, Salesforce, CTM data collection + Celery workers |
| **Meta Ads Pipeline** | `/ClearPath/Meta-ads-pipeline` | Meta Ads structure sync, insights, media downloads + Celery workers |

The core challenge: **CPTS and Meta Pipeline are currently single-tenant.** Making onboarding work at scale requires multi-tenant refactoring in all three codebases, not just this one.

---

## Current State (Codebase Audit)

### ClarionLabs.ai (This Codebase)

| Component | Status | Location |
|-----------|--------|----------|
| Multi-tenant architecture (`organization_id` on 83 tables) | **COMPLETE** | Migrations 026-046 |
| Organization models + RLS | **COMPLETE** | `app/models/sqlalchemy_models.py` |
| `OrganizationOAuthConnection` (encrypted per-org tokens) | **COMPLETE** | Migration 040 |
| `organization_google_ads_accounts` table | **COMPLETE** | Migration 033 |
| `organization_meta_ads_accounts` table | **COMPLETE** | Migration 033 |
| Salesforce OAuth flow | **COMPLETE** | `app/routes/saas_api.py` lines 677-891 |
| Meta Ads OAuth flow (OAuth + System User token) | **COMPLETE** | `app/routes/saas_api.py` lines 1208-1427 |
| Google Ads OAuth | **STUB (501)** | `app/routes/saas_api.py` lines 600-637 |
| GA4 OAuth | **STUB (501)** | `app/routes/saas_api.py` lines 640-670 |
| Celery Beat (27 tasks) | **COMPLETE** | `app/workers/celery_app.py` |
| Data sync workers for external APIs | **NONE** | N/A — belongs in CPTS / Meta Pipeline |
| Connection management endpoints | **COMPLETE** | `GET/DELETE /saas/connections/*` |
| Meta Leads webhook (every 60s) | **COMPLETE** | `app/routes/meta_leads_api.py` (ClearPath internal only, not tenant-facing) |

### CPTS Backend (Separate Codebase)

| Component | Status | Notes |
|-----------|--------|-------|
| Google Ads data collection | **COMPLETE** (single-tenant) | `full_data_integration_service.py` uses `get_internal_user_id()` — one user |
| GA4 data collection | **COMPLETE** (single-tenant) | `daily_ga4_extraction_task` discovers properties, extracts for ALL |
| Salesforce data collection | **COMPLETE** (single-tenant) | JWT Bearer flow auth |
| CTM data collection | **COMPLETE** (single-tenant) | API key connection |
| Celery Beat schedule | **COMPLETE** | Daily at 6 AM + 2 PM weekdays (Google Ads), 2 AM (GA4), every 6h (customer discovery) |
| Multi-tenant refactor | **IN PROGRESS** | Colleague refactoring OAuth + per-org data pull |
| `organization_id` on data tables | **NOT STARTED** | Uses `user_id` / `customer_id`, no org FK |
| Per-org OAuth token storage | **NOT STARTED** | Currently uses env var credentials |
| SaaS endpoints for frontend | **DOCUMENTED** | See `docs/clarion-frontend-integration-guide.md` |

### Meta Ads Pipeline (Separate Codebase)

| Component | Status | Notes |
|-----------|--------|-------|
| Campaign/AdSet/Ad/Creative sync | **COMPLETE** (single-token) | `orchestration.py` chains per account |
| Daily insights sync | **COMPLETE** | `sync_daily_insights`, `sync_demographic_insights` |
| Media downloads (S3) | **COMPLETE** | `download_image`, `download_video` to `clarion-meta-ads-media` bucket |
| Account discovery | **COMPLETE** | `discover_ad_accounts` upserts from API, triggers initial sync |
| Celery Beat schedule | **COMPLETE** | Daily sync 2 AM, discovery 1 AM, weekly refresh Sunday 3 AM, media every 30 min |
| `organization_id` on models | **NOT PRESENT** | Models only have `account_id` — no org FK |
| Per-org token support | **NOT PRESENT** | Single `meta_access_token` env var via `Settings` |
| Multi-account token mapping | **NOT PRESENT** | `MetaAdsClient()` uses one global token |

### Critical Schema Mismatch

ClarionLabs.ai SQLAlchemy models define `organization_id` on `meta_ads_*` tables (with server default). Meta Pipeline's own models do **NOT** have this column. Both write to the same DB. Currently, Meta Pipeline writes go through because the column has a server default, but they all get the same default org ID — this breaks multi-tenancy.

**Resolution required:** Either (a) Meta Pipeline models add `organization_id` and set it per-account, or (b) a post-sync process in ClarionLabs.ai backfills `organization_id` based on the `account_id` → org mapping in `organization_meta_ads_accounts`.

---

## Current Infrastructure Per Codebase

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                      CURRENT DEPLOYMENT TOPOLOGY                           │
└─────────────────────────────────────────────────────────────────────────────┘

  ClarionLabs.ai                 CPTS Backend               Meta Ads Pipeline
  ─────────────                  ────────────               ─────────────────
  ECS Fargate (clearpath-prod)   AWS App Runner              EC2 t3.medium
  ┌────────────────────┐         ┌────────────────────┐     ┌────────────────────┐
  │ Backend API        │         │ FastAPI on uvicorn  │     │ docker-compose     │
  │ 1 vCPU / 2 GB     │         │ 1 vCPU / 2 GB      │     │ ┌────────────────┐ │
  │ nginx sidecar      │         │ Auto-deploy from GH │     │ │ Redis (local)  │ │
  │ ALB → api.         │         │ VPC Connector for   │     │ │ 256 MB max     │ │
  │   clarionlabs.ai   │         │   RDS/Redis access  │     │ ├────────────────┤ │
  └────────────────────┘         └────────────────────┘     │ │ Celery Worker  │ │
  ┌────────────────────┐         ┌────────────────────┐     │ │ concurrency=4  │ │
  │ Celery Worker      │         │ Celery Worker       │     │ │ 2 GB limit     │ │
  │ ECS Fargate        │         │ ECS Fargate         │     │ ├────────────────┤ │
  │ 512 CPU / 1024 MB  │         │ (clarion-celery-    │     │ │ Celery Beat    │ │
  │ concurrency=4      │         │  cluster)           │     │ │ 512 MB limit   │ │
  └────────────────────┘         │ 1024 CPU / 2048 MB  │     │ └────────────────┘ │
  ┌────────────────────┐         │ concurrency=1       │     │                    │
  │ Celery Beat        │         │ --pool=solo         │     │ systemd service    │
  │ ECS Fargate        │         └────────────────────┘     │ GH Actions → SSM   │
  └────────────────────┘         ┌────────────────────┐     └────────────────────┘
                                 │ Celery Beat         │
                                 │ ECS Fargate         │
                                 │ 256 CPU / 512 MB    │
                                 └────────────────────┘

  ┌────────────────┐             ┌────────────────┐         ┌────────────────┐
  │ ElastiCache    │             │ ElastiCache    │         │ Redis (local)  │
  │ (ClarionLabs)  │             │ (clarion-redis)│         │ on EC2         │
  │ t3.micro       │             │ t3.micro       │         │ in Docker      │
  │ DB 0=prod      │             │ DB 0           │         │                │
  │ DB 1=staging   │             │                │         │                │
  └────────────────┘             └────────────────┘         └────────────────┘

  └──────────────────────────────────┬──────────────────────────────────────┘
                                     │
                                     ▼
                      ┌─────────────────────────────────┐
                      │  clarion_postgres (shared RDS)   │
                      │  All 3 codebases write here      │
                      │  organization_id on all tables   │
                      └─────────────────────────────────┘
```

### Infrastructure Issues for Multi-Tenant Scaling

| Issue | Codebase | Problem | Impact |
|-------|----------|---------|--------|
| **EC2 can't auto-scale** | Meta Pipeline | Single EC2 instance, fixed capacity. Cannot add workers on demand. | Blocked at ~10 tenants |
| **Local Redis not HA** | Meta Pipeline | Redis runs inside Docker on the EC2. If instance dies, broker is lost. | No fault tolerance |
| **concurrency=1, pool=solo** | CPTS | Worker processes one task at a time. Cannot parallelize even on the existing ECS task. | Backfills take forever |
| **No queue routing** | CPTS | All tasks go to single default queue. Long backfills block daily syncs. | Priority inversion |
| **Separate Redis brokers** | All | Each codebase has its own Redis. Fine for isolation, but ClarionLabs.ai cannot monitor queue depth of other codebases. | Limited observability |

## Architecture: Who Owns What

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        TENANT ONBOARDING FLOW                              │
└─────────────────────────────────────────────────────────────────────────────┘

  React Frontend (S3 + CloudFront)
       │
       │  "Connect Google Ads" / "Connect Meta Ads" / etc.
       ▼
  ┌──────────────────────────────────────────────────┐
  │  ClarionLabs.ai Backend (ECS Fargate)            │
  │                                                  │
  │  • OAuth initiation + callback handlers          │
  │  • Store encrypted tokens in                     │
  │    OrganizationOAuthConnection                   │
  │  • Map account → organization                    │
  │  • Write data_sync_jobs record (pending)         │
  │  • Sync status dashboard + notifications         │
  │  • Connection health monitoring                  │
  └───────────┬──────────────────┬───────────────────┘
              │                  │
    DB poll   │                  │  DB poll
    (every    │                  │  (every
     5 min)   │                  │   5 min)
              ▼                  ▼
  ┌────────────────────┐  ┌─────────────────────────┐
  │  CPTS Backend       │  │  Meta Ads Pipeline       │
  │  (App Runner + ECS) │  │  (EC2 → migrate to ECS) │
  │                     │  │                          │
  │  • Google Ads sync  │  │  • Campaign/ad sync      │
  │  • GA4 extraction   │  │  • Daily insights        │
  │  • Salesforce sync  │  │  • Demographic insights  │
  │  • CTM data pull    │  │  • Media downloads (S3)  │
  │  • Celery Beat:     │  │  • Celery Beat:          │
  │    daily refreshes  │  │    daily refreshes       │
  └────────────────────┘  └─────────────────────────┘
              │                  │
              └───────┬──────────┘
                      ▼
  ┌─────────────────────────────────────────────────────┐
  │  clarion_postgres (shared RDS)                       │
  │                                                      │
  │  All tables have organization_id (RLS enforced)      │
  │  campaign_performance, keyword_performance,          │
  │  meta_ads_insights_daily, meta_ads_campaigns, etc.   │
  └──────────────────────────────────────────────────────┘
```

### Responsibility Matrix

| Responsibility | ClarionLabs.ai | CPTS Backend | Meta Pipeline |
|---------------|----------------|-------------|---------------|
| OAuth UI + redirect | **OWNS** | — | — |
| Token exchange + storage | **OWNS** | Reads tokens from DB | Reads tokens from DB |
| Account ↔ Org mapping | **OWNS** | Reads mapping | Reads mapping |
| Google Ads data sync | — | **OWNS** | — |
| GA4 data sync | — | **OWNS** | — |
| Salesforce data sync | — | **OWNS** | — |
| CTM data sync | — | **OWNS** | — |
| Meta Ads data sync | — | — | **OWNS** |
| Historical backfill trigger | **INITIATES** | **EXECUTES** | **EXECUTES** |
| Daily Celery Beat schedule | Monitors status | **RUNS** its own | **RUNS** its own |
| Sync status dashboard | **OWNS** | Writes to `data_sync_jobs` | Writes to `data_sync_jobs` |
| Connection health checks | **OWNS** | Reports health | Reports health |
| Rate limiting | — | **IMPLEMENTS** its own | **IMPLEMENTS** its own |

---

## Implementation Plan

### Phase 1: Shared Sync Job Tracking (ClarionLabs.ai)

All three codebases need a common table to track sync progress. This codebase owns the migration since it owns the schema.

**New table (Alembic migration):**

```sql
CREATE TABLE data_sync_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,

    -- Job identification
    platform VARCHAR(20) NOT NULL,         -- 'google_ads', 'meta_ads', 'ga4', 'salesforce', 'ctm'
    job_type VARCHAR(50) NOT NULL,         -- 'historical_backfill', 'daily_incremental', 'manual'
    account_id VARCHAR(100),               -- The external account ID being synced

    -- Job status
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    -- Values: pending, running, completed, failed, cancelled, rate_limited
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,

    -- Progress tracking
    total_items INTEGER,
    processed_items INTEGER DEFAULT 0,
    failed_items INTEGER DEFAULT 0,
    progress_details JSONB,
    -- Example: {"current_phase": "keywords", "current_month": "2024-06",
    --           "phases_completed": ["campaigns", "ad_groups"]}

    -- Date range being synced
    date_start DATE,
    date_end DATE,

    -- Error handling
    error_message TEXT,
    error_details JSONB,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,

    -- Worker reference
    celery_task_id VARCHAR(255),
    worker_codebase VARCHAR(50),           -- 'cpts', 'meta_pipeline', 'clarionlabs'

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX ix_sync_jobs_org_status ON data_sync_jobs(organization_id, status);
CREATE INDEX ix_sync_jobs_platform_status ON data_sync_jobs(platform, status);
CREATE INDEX ix_sync_jobs_org_platform ON data_sync_jobs(organization_id, platform);
```

**Add sync tracking to org account tables:**

```sql
ALTER TABLE organization_google_ads_accounts
    ADD COLUMN sync_enabled BOOLEAN DEFAULT true,
    ADD COLUMN last_sync_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN last_sync_status VARCHAR(50),
    ADD COLUMN last_sync_error TEXT,
    ADD COLUMN historical_sync_status VARCHAR(50) DEFAULT 'pending',
    ADD COLUMN historical_sync_completed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN consecutive_failures INTEGER DEFAULT 0;

ALTER TABLE organization_meta_ads_accounts
    ADD COLUMN sync_enabled BOOLEAN DEFAULT true,
    ADD COLUMN last_sync_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN last_sync_status VARCHAR(50),
    ADD COLUMN last_sync_error TEXT,
    ADD COLUMN historical_sync_status VARCHAR(50) DEFAULT 'pending',
    ADD COLUMN historical_sync_completed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN consecutive_failures INTEGER DEFAULT 0;
```

**Why here:** All three codebases write sync job records to this table. The ClarionLabs frontend reads from it to show sync status. The schema lives where the migration tooling lives.

---

### Phase 2: Google Ads + GA4 OAuth Implementation (ClarionLabs.ai)

The OAuth routes exist as stubs. Implement following the Salesforce OAuth pattern already in `saas_api.py`.

**Google Ads OAuth (`GET /saas/oauth/google-ads/authorize` + `callback`):**

1. Generate OAuth URL with state parameter (encrypted, contains `user_id` + `organization_id`)
2. Scopes: `https://www.googleapis.com/auth/adwords`
3. Exchange code for refresh token + access token
4. Call Google Ads API to list accessible customer IDs (MCC hierarchy)
5. Store tokens in `OrganizationOAuthConnection` (encrypted via Fernet)
6. Create `OrganizationGoogleAdsAccount` record linking account to org
7. **Trigger backfill:** POST to CPTS backend endpoint to start historical sync

**GA4 OAuth (`GET /saas/oauth/ga4/authorize` + `callback`):**

1. Same OAuth flow with scope: `https://www.googleapis.com/auth/analytics.readonly`
2. Call GA4 Admin API to list accessible properties
3. Store tokens, create org-level GA4 account record
4. **Trigger backfill:** POST to CPTS backend endpoint

**Account selection endpoints (when user has multiple accounts):**

- `POST /saas/oauth/google-ads/select-account` (same pattern as Meta's existing `select-account`)
- `POST /saas/oauth/ga4/select-property`

**New env vars:**

- `GOOGLE_ADS_OAUTH_CLIENT_ID` / `GOOGLE_ADS_OAUTH_CLIENT_SECRET` (may differ from existing)
- Already exists: `GOOGLE_ADS_DEVELOPER_TOKEN` (shared across all tenants — this is our app's token)

---

### Phase 3: Backfill Trigger Mechanism (ClarionLabs.ai → CPTS / Meta Pipeline)

When a tenant connects an account via OAuth, ClarionLabs.ai must tell the appropriate sync codebase to start pulling historical data. Three options, in order of preference:

**Option A: Database-Driven Queue (Recommended)**

1. OAuth callback creates `data_sync_jobs` record with `status='pending'`, `job_type='historical_backfill'`
2. CPTS and Meta Pipeline each have a Celery Beat task that polls `data_sync_jobs` for pending backfill jobs matching their platform
3. When found, they claim the job (`status='running'`), read the org's credentials from `OrganizationOAuthConnection`, and execute

```python
# In CPTS Beat schedule (new task):
'check-pending-backfills': {
    'task': 'app.core.saas_celery_tasks.process_pending_backfills',
    'schedule': crontab(minute='*/5'),  # Check every 5 minutes
}

# In Meta Pipeline Beat schedule (new task):
'check-pending-meta-backfills': {
    'task': 'meta_ads_pipeline.tasks.orchestration.process_pending_backfills',
    'schedule': crontab(minute='*/5'),
}
```

**Why this approach:** No direct HTTP coupling between codebases. The database is already shared. Jobs are durable (survive restarts). No new infrastructure needed.

**Option B: Direct API Call**

ClarionLabs.ai calls a backfill endpoint on CPTS / Meta Pipeline. Requires those codebases to expose an internal API. Adds coupling and requires auth between services.

**Option C: Shared Redis Queue**

Publish a message to a Redis channel. Adds complexity and a new failure mode.

**Recommendation: Option A.** The database is the common denominator and already shared.

---

### Phase 4: Multi-Tenant Refactor in CPTS Backend (Colleague's Work)

This is the largest body of work and lives in the CPTS codebase. Documenting here for coordination.

**What must change:**

1. **`full_data_integration_service.py`** — Currently calls `get_internal_user_id(db)` to find ONE user. Must refactor to iterate all organizations with active connections:

```python
# Current (single-tenant):
user = get_internal_user_id(db)
service = SimpleGoogleAdsService(credentials_from_env)
service.pull_all(user)

# Multi-tenant target:
orgs = db.query(OrganizationGoogleAdsAccount).filter_by(
    sync_enabled=True,
    historical_sync_status='completed'
).all()

for org_account in orgs:
    credentials = get_credentials_from_oauth_connection(org_account)
    service = SimpleGoogleAdsService(credentials)
    service.pull_all(org_account.organization_id, org_account.customer_id)
```

2. **All data tables need `organization_id`** — `campaign_performance`, `keyword_performance`, `search_term_performance`, `ad_group_performance`, etc. must have `organization_id` column + FK.

3. **Credentials from DB, not env vars** — Read per-org tokens from `OrganizationOAuthConnection` table (encrypted with Fernet). The `developer_token`, `client_id`, `client_secret` remain shared env vars (they belong to our Google Cloud project).

4. **Beat schedule becomes fan-out** — Instead of one `full_pull` task, a dispatcher queries all active orgs and queues one sync per org:

```python
# New pattern:
@celery_app.task
def daily_google_ads_dispatcher():
    """Fan-out: queue one sync per active org."""
    orgs = get_active_google_ads_orgs()
    for org in orgs:
        sync_google_ads_for_org.delay(org.id)
```

5. **Backfill handler** — New task that polls `data_sync_jobs` for pending Google Ads / GA4 / Salesforce / CTM backfills and executes them.

6. **Same for GA4** — `daily_ga4_extraction_task` currently discovers ALL properties globally. Must scope to per-org properties.

---

### Phase 5: Multi-Tenant Refactor in Meta Ads Pipeline

**What must change:**

1. **`orchestration.py` — `_get_active_accounts()` needs org awareness:**

```python
# Current:
accounts = session.query(Account.account_id).all()

# Multi-tenant target:
# Join with organization_meta_ads_accounts to get org context + per-org token
accounts = session.query(
    Account.account_id,
    OrgMetaAdsAccount.organization_id,
    OrgOAuthConnection.access_token_encrypted,
).join(
    OrgMetaAdsAccount,
    Account.account_id == OrgMetaAdsAccount.account_id
).join(
    OrgOAuthConnection,
    and_(
        OrgMetaAdsAccount.organization_id == OrgOAuthConnection.organization_id,
        OrgOAuthConnection.service == 'meta_ads'
    )
).filter(OrgMetaAdsAccount.sync_enabled == True).all()
```

2. **`MetaAdsClient` needs per-org tokens:**

```python
# Current (settings.py):
meta_access_token: str  # Single env var

# Multi-tenant target:
# Client instantiated per-org with decrypted token from DB
client = MetaAdsClient(access_token=decrypt_token(org_token))
```

3. **Models need `organization_id`** — Add to `Account`, `Campaign`, `AdSet`, `Ad`, `Creative`, `Image`, `Video`, `InsightsDaily`, `InsightsDemographics` in `models/database.py`. Must match the column that already exists in ClarionLabs.ai's schema (server default for backwards compatibility).

4. **`discover_ad_accounts` refactor** — Currently uses one global token. Must iterate per-org tokens and discover accounts scoped to each org's auth.

5. **`daily_sync_orchestrator` refactor** — Fan-out per org, using per-org tokens:

```python
for org_account in active_org_accounts:
    token = decrypt_token(org_account.oauth_connection.access_token_encrypted)
    sync_chain = chain(
        sync_campaigns.s(org_account.account_id, token, org_account.organization_id),
        sync_ad_sets.si(org_account.account_id, token, org_account.organization_id),
        # ... etc
    )
    sync_chain.apply_async()
```

6. **Backfill handler** — New task that polls `data_sync_jobs` for pending Meta Ads backfills. On first connect, pull 37 months of insights in monthly chunks.

---

### Phase 6: Sync Status Dashboard (ClarionLabs.ai Frontend)

Frontend routes and API endpoints for tenants to monitor their data connections.

**New API endpoints:**

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/saas/organizations/{org_id}/sync-status` | All sync jobs for the org, with progress |
| GET | `/saas/organizations/{org_id}/connections` | All connected platforms with health |
| POST | `/saas/organizations/{org_id}/connections/{platform}/trigger-sync` | Manual re-sync trigger |
| POST | `/saas/organizations/{org_id}/connections/{platform}/disable` | Pause syncing |

**Frontend components:**

- Connection cards showing: platform, account name, last sync time, status (healthy/failing/syncing)
- Historical backfill progress bar (reads `data_sync_jobs.progress_details`)
- Manual "Sync Now" button
- Error details expandable per connection
- Alert banner when a connection has 3+ consecutive failures

---

### Phase 7: Connection Health Monitoring (ClarionLabs.ai)

Add Celery Beat tasks in this codebase to monitor connection health across all platforms.

```python
# Check for stale connections (no successful sync in 48 hours)
'check-connection-health': {
    'task': 'app.workers.connection_health_tasks.check_all_connections',
    'schedule': crontab(hour='*/6'),  # Every 6 hours
}

# Notify org admins of failing connections
'notify-failing-connections': {
    'task': 'app.workers.connection_health_tasks.notify_failing_connections',
    'schedule': crontab(hour=9, minute=0),  # Daily at 9 AM
}
```

Logic:
1. Query `data_sync_jobs` for each org's latest sync per platform
2. If latest sync is `failed` with `consecutive_failures >= 3`, mark connection unhealthy
3. If latest sync is `completed` but older than 48h, flag as stale
4. Send notification to org admins via existing notification system

---

## Onboarding Workflow (End-to-End)

```
1. Tenant admin clicks "Connect Google Ads" in settings
       │
       ▼
2. ClarionLabs.ai: OAuth flow → Google consent screen → callback
   - Tokens encrypted, stored in OrganizationOAuthConnection
   - OrganizationGoogleAdsAccount record created
       │
       ▼
3. ClarionLabs.ai: Create data_sync_jobs record
   - platform='google_ads', job_type='historical_backfill'
   - status='pending', date_start=3 years ago, date_end=yesterday
       │
       ▼
4. CPTS Backend: Beat task picks up pending backfill (polls every 5 min)
   - Claims job (status='running')
   - Reads org's OAuth credentials from OrganizationOAuthConnection
   - Instantiates GoogleAdsService with per-org credentials
       │
       ▼
5. CPTS Backend: Executes historical backfill
   - Chunks by month (36 months for 3 years)
   - Syncs: campaigns → ad_groups → keywords → search_terms → ads
   - Updates progress_details after each month chunk
   - All records written with organization_id
       │
       ▼
6. On completion:
   - data_sync_jobs.status = 'completed'
   - org_google_ads_accounts.historical_sync_status = 'completed'
   - Account now included in CPTS daily sync fan-out
   - ClarionLabs.ai health monitor picks up status → shows "Ready" in dashboard
       │
       ▼
7. Ongoing: CPTS Beat schedule runs daily sync at 6 AM
   - Queries all orgs with historical_sync_status='completed'
   - Queues one sync_google_ads_for_org task per org
   - Each task pulls yesterday's incremental data
   - Creates data_sync_jobs record with job_type='daily_incremental'
```

The same flow applies for Meta Ads (routed to Meta Pipeline), GA4, Salesforce, and CTM (all routed to CPTS).

---

## Scalability Analysis

### API Rate Limits Per Platform

| Platform | Rate Limit | Scope | Per-Tenant Daily Usage | Bottleneck at 50 Tenants? |
|----------|-----------|-------|----------------------|--------------------------|
| **Google Ads** | 15K ops/day (Basic), Unlimited (Standard) | Per developer token (shared) | ~7-8 GAQL queries | **NO** — under 3% of Basic quota |
| **Meta Marketing** | ~200 calls/hr per ad account (points-based) | Per access token | ~20 incremental calls | **NO** — well within per-account limits |
| **GA4 Data** | 25K tokens/day per property, 175K/day per project | Per property + per GCP project | ~305 tokens (~28 requests) | **NO** — under 9% of project quota |
| **Salesforce** | 100K+ calls/day (Enterprise) | Per customer SF org | ~80-300 calls | **NO** — per-org limits, 0.3% usage |
| **CTM** | 60 req/min per account | Per CTM account | ~35-140 calls | **NO** — per-account limits |

**Key finding:** No external API rate limits are a bottleneck at any scale up to 50 tenants. Google Ads, GA4, Salesforce, and CTM all have generous per-account/per-org limits that dwarf our usage. Meta's per-account BUC allocation (~200 calls/hr) is also well above the ~20 incremental calls per daily sync. The Meta leads polling (every 60s) is a ClearPath-internal feature for the power dialer and does not apply to tenants.

---

### RDS Database (clarion_postgres)

#### Connection Pool Math

Current pool settings across all services (from actual task definitions and configs):

| Service | Infra | Pool Config | Max Connections |
|---------|-------|-------------|----------------|
| ClarionLabs Backend (API) | ECS Fargate | pool_size=5, overflow=10 | 15 |
| ClarionLabs Celery Worker (4 processes) | ECS Fargate | pool_size=3, overflow=5, × 4 procs | 32 |
| ClarionLabs Celery Beat | ECS Fargate | pool_size=3, overflow=5 | 8 |
| CPTS App Runner (API) | App Runner | default SQLAlchemy pool | ~10 |
| CPTS Celery Worker (1 process, solo pool) | ECS Fargate | prefetch=1, single connection | ~5 |
| CPTS Celery Beat | ECS Fargate | single connection | ~3 |
| Meta Pipeline Worker (4 processes) | EC2 Docker | SQLAlchemy default × 4 procs | ~20 |
| Meta Pipeline Beat | EC2 Docker | single connection | ~3 |
| **Total (current, 1 tenant)** | | | **~96** |

Connections scale with **worker count**, not tenant count directly. But more tenants require more workers to complete syncs within the nightly window.

| Tenants | Worker Scaling | Est. Total Connections | vs. t3.medium (342 max) |
|---------|---------------|----------------------|------------------------|
| **10** | CPTS bump to conc=4, others stay | **~130** | 38% — comfortable |
| **20** | 6 total worker tasks (see sizing table) | **~210** | 61% — OK |
| **50** | 9 total worker tasks (see sizing table) | **~350** | **102% — AT LIMIT, need upgrade or PgBouncer** |

#### Storage Per Tenant

| Data Source | Estimated Storage |
|------------|------------------|
| Google Ads (3yr history) | ~7.5 GB |
| Meta Ads (37 months) | ~880 MB |
| GA4 (7-day rolling) | ~0.3 MB |
| Salesforce/CRM data | ~65 MB |
| CTM call data | ~17 MB |
| Shared (ML, activities, etc.) | ~120 MB |
| **Total per tenant** | **~8.6 GB** |

| Tenants | Raw Data | Indexes (30%) | WAL + temp | **Total** |
|---------|----------|--------------|------------|-----------|
| **10** | 86 GB | 26 GB | 15 GB | **~127 GB** |
| **20** | 172 GB | 52 GB | 25 GB | **~249 GB** |
| **50** | 430 GB | 129 GB | 50 GB | **~609 GB** |

#### IOPS

| Tenants | Peak IOPS (during sync window) | vs. gp3 Baseline (3,000) |
|---------|-------------------------------|--------------------------|
| 10 | ~1,500-2,500 | Fine |
| 20 | ~3,000-5,000 | Provision to 6,000 |
| 50 | ~7,000-12,000 | Provision to 12,000+ |

---

### Celery Worker Sizing (Per Codebase)

#### Sync Time Budget Per Tenant Per Day

| Task | Codebase | Duration | Notes |
|------|----------|----------|-------|
| Google Ads incremental sync | CPTS | 3-5 min | Campaigns, keywords, search terms, ads |
| GA4 report pull | CPTS | 30 sec | 7-day window refresh |
| Salesforce lead sync | CPTS | 1-2 min | Status updates, notes |
| CTM call data sync | CPTS | 1 min | Previous day's calls |
| Meta Ads insights sync | Meta Pipeline | 2-4 min | Insights + demographics for yesterday |
| ML model scoring | ClarionLabs | 5-10 min | Recommendations, grading |
| **CPTS total per tenant** | | **~6-9 min** | |
| **Meta Pipeline total per tenant** | | **~2-4 min** | |
| **ClarionLabs total per tenant** | | **~5-10 min** | |

#### Current Worker Capacity vs. What's Needed

**CPTS Backend (ECS Fargate — `clarion-celery-cluster`):**

| Config | Current | Problem |
|--------|---------|---------|
| Concurrency | `--concurrency=1 --pool=solo` | **One task at a time.** A 30-min backfill blocks ALL other tasks. |
| Max tasks/child | 100 | Fine |
| Task time limit | 60 min hard / 50 min soft | Fine |
| Queues | Single default queue | Long backfills block daily syncs |
| ECS task count | 1 worker | No horizontal scaling |

CPTS worker sizing at scale:

| Tenants | CPTS Sync Time | Current (1 worker) | Needed (4hr window) |
|---------|---------------|--------------------|--------------------|
| **10** | ~90 min | 90 min — OK | 1 ECS task, concurrency=4 |
| **20** | ~180 min | 180 min — over budget | 2 ECS tasks, concurrency=4 each |
| **50** | ~450 min | **7.5 hours — BROKEN** | 3 ECS tasks, concurrency=4, dedicated queues |

**Required CPTS changes:**
1. Change `--pool=solo --concurrency=1` → `--pool=prefork --concurrency=4` (or higher)
2. Add queue routing: `backfill` queue (long-running) vs `daily` queue (fast incremental)
3. At 20+ tenants: add second ECS worker task definition, one per queue
4. Update Terraform `main.tf` task definition + service desired_count

**Meta Ads Pipeline (EC2 t3.medium — Docker Compose):**

| Config | Current | Problem |
|--------|---------|---------|
| Concurrency | 4 | OK for now |
| Queue routing | `structure`, `insights`, `media` | Already good |
| Rate limiting | structure 60/min, insights 30/min, media 120/min | Already good |
| Infrastructure | Single EC2 | **Cannot add workers. Cannot auto-scale.** |
| Redis | Local Docker container | **No HA. Instance death = total loss.** |

Meta Pipeline worker sizing at scale:

| Tenants | Meta Sync Time | Current (4 workers on EC2) | Needed (4hr window) |
|---------|---------------|---------------------------|---------------------|
| **10** | ~40 min | 10 min parallel — OK | Current EC2 is fine |
| **20** | ~80 min | 20 min parallel — OK | Current EC2 is fine |
| **50** | ~200 min | 50 min parallel — still OK | EC2 is OK for daily sync, but backfill of 50 tenants at once needs ECS |

**Required Meta Pipeline changes:**
1. **At 10 tenants:** EC2 is adequate for daily syncs (only ~10 min of work with 4 workers). No changes needed.
2. **At 20 tenants:** Still OK for daily syncs. But if 10+ tenants connect simultaneously and trigger backfills (37 months each, ~45 min per backfill), you need burst capacity EC2 can't provide.
3. **At 20+ tenants — migrate to ECS Fargate:**
   - Create ECS task definitions (worker + beat) similar to CPTS pattern
   - Move Redis to ElastiCache (can share CPTS's `clarion-redis` on a different DB number)
   - Terraform for ECS service + auto-scaling
   - Keep the existing Docker image (already non-root, has healthcheck)
   - Retire EC2 instance

**ClarionLabs.ai (ECS Fargate — `clearpath-prod`):**

| Config | Current | Status |
|--------|---------|--------|
| Concurrency | 4 | OK |
| ECS task | 512 CPU / 1024 MB | Adequate |
| Queue routing | None | Add `sync` vs `ml` at 20+ tenants |

ClarionLabs workers don't do data collection — they run ML scoring, visual grading, activity monitoring, and Mac Mini fleet tasks. These scale more gently:

- **10 tenants:** Current setup is fine. ML scoring adds ~5-10 min per tenant but tasks are independent.
- **20 tenants:** Add a second worker ECS task. Split queues: `ml` (long) vs `default` (fast).
- **50 tenants:** 3 worker ECS tasks with concurrency=4 each.

#### Summary: Worker ECS Tasks Needed Per Codebase

| Tenants | ClarionLabs Workers | CPTS Workers | Meta Pipeline Workers | Total Worker Tasks |
|---------|--------------------|--------------|-----------------------|-------------------|
| **1** (today) | 1 (conc=4) | 1 (conc=1) | 1 EC2 (conc=4) | 3 |
| **10** | 1 (conc=4) | 1 (conc=4, bump pool) | 1 EC2 (conc=4) | 3 |
| **20** | 2 (conc=4, split queues) | 2 (conc=4, split queues) | 2 ECS (migrate from EC2) | 6 |
| **50** | 3 (conc=4) | 3 (conc=4, split queues) | 3 ECS (auto-scale 2→3) | 9 |

---

### Redis (ElastiCache)

| Component | Memory Per Tenant |
|-----------|------------------|
| Celery task queue (pending) | ~400 KB |
| Celery results (24hr TTL) | ~500 KB |
| Rate limiting keys | ~10 KB |
| Cache entries | ~2.5 MB |
| **Total per tenant** | **~3.4 MB** |

| Tenants | Steady State | Burst (all syncs queued) | vs. t3.micro (512 MB) |
|---------|-------------|------------------------|----------------------|
| **10** | 34 MB | ~100 MB | Fine |
| **20** | 68 MB | ~200 MB | Fine (barely) |
| **50** | 170 MB | ~400-500 MB | **At limit — upgrade** |

---

### Infrastructure Upgrade Roadmap

#### 10 Tenants

| Component | Current | Change | Cost Delta |
|-----------|---------|--------|-----------|
| RDS | db.t3.medium | Keep | $0 |
| RDS Storage | ~20 GB | Scale to 150 GB gp3 | +$10/mo |
| ClarionLabs Redis | cache.t3.micro | Keep | $0 |
| CPTS Redis | cache.t3.micro | Keep | $0 |
| Meta Pipeline | EC2 t3.medium + local Redis | Keep (adequate for 10 tenants) | $0 |
| CPTS Worker | ECS, conc=1, solo pool | **Change to conc=4, prefork pool** | $0 (same ECS task, just config) |
| ClarionLabs Workers | 1 ECS task, conc=4 | Keep | $0 |
| **Total delta** | | | **~$10/mo** |

#### 20 Tenants

| Component | Current | Change | Cost Delta |
|-----------|---------|--------|-----------|
| RDS | db.t3.medium | Keep + add **PgBouncer sidecar** | $0 |
| RDS Storage | ~20 GB | 300 GB gp3, provision 6K IOPS | +$42/mo |
| ClarionLabs Redis | cache.t3.micro | Keep | $0 |
| CPTS Redis | cache.t3.micro | **Upgrade to cache.t3.small** (shared more heavily) | +$12/mo |
| **Meta Pipeline → ECS** | EC2 t3.medium ($37/mo) | **Migrate to ECS Fargate** (2 worker tasks + 1 beat) + use CPTS Redis DB 1 as broker | +$30/mo (net, after retiring EC2) |
| CPTS Worker | 1 ECS task, conc=4 | **2 ECS tasks, conc=4, dedicated queues** (backfill vs daily) | +$30/mo |
| ClarionLabs Workers | 1 ECS task | **2 ECS tasks**, split ml vs default queue | +$20/mo |
| ClarionLabs Backend | 1 ECS task | **2 ECS tasks** behind ALB | +$30/mo |
| **Total delta** | | | **~$164/mo** |

#### 50 Tenants

| Component | Current | Change | Cost Delta |
|-----------|---------|--------|-----------|
| RDS | db.t3.medium | **Upgrade to db.t3.large** (683 max) + PgBouncer | +$50/mo |
| RDS Storage | ~20 GB | 700 GB gp3, provision 12K IOPS | +$115/mo |
| ClarionLabs Redis | cache.t3.micro | **Upgrade to cache.t3.small** | +$12/mo |
| CPTS Redis | cache.t3.micro | **Upgrade to cache.t3.small** | +$12/mo |
| Meta Pipeline Workers | 2 ECS tasks | **3 ECS tasks** with ECS auto-scaling (2→3) | +$20/mo |
| CPTS Workers | 2 ECS tasks | **3 ECS tasks**, conc=4, dedicated queues | +$30/mo |
| ClarionLabs Workers | 2 ECS tasks | **3 ECS tasks** | +$20/mo |
| ClarionLabs Backend | 2 ECS tasks | **3 ECS tasks** + ALB | +$30/mo |
| RDS Multi-AZ | Single-AZ | **Enable Multi-AZ** (production requirement at this scale) | +$170/mo |
| **Total delta (from 20-tenant baseline)** | | | **~$459/mo** |

#### Meta Pipeline EC2 → ECS Migration (Needed at ~20 Tenants)

The Meta Pipeline's existing Docker setup makes this straightforward:

1. **Docker image is already ECS-ready** — Dockerfile uses non-root user, has healthcheck, multi-stage build
2. **Create ECS task definitions** from existing `docker-compose.prod.yml` resource limits:
   - Worker: 2 GB memory limit, 1 GB reserved → 2048 MB / 1024 CPU Fargate task
   - Beat: 512 MB limit → 512 MB / 256 CPU Fargate task
3. **Redis broker** — Use CPTS's `clarion-redis` ElastiCache on DB 1 (DB 0 is already used by CPTS). No need for a new ElastiCache instance.
4. **Queue routing already configured** — `celeryconfig.py` routes structure/insights/media to separate queues. This carries over to ECS unchanged.
5. **Rate limiting already configured** — structure 60/min, insights 30/min, media 120/min. Carries over.
6. **Update deploy pipeline** — GitHub Actions currently deploys via SSM to EC2. Change to ECR push + ECS service update (same pattern as ClarionLabs.ai deploy).
7. **Retire EC2** — Terminate instance, remove systemd/CloudWatch agent setup, clean up IAM role.

**Terraform changes**: Add to CPTS's `terraform/main.tf` or create separate `meta-pipeline.tf`:
- ECS service for worker (desired_count=2)
- ECS service for beat (desired_count=1)
- ECR repository for meta-pipeline image
- CloudWatch log group

#### First Bottlenecks to Hit (In Order)

1. **CPTS worker throughput (~5 tenants)** — Solo pool with concurrency=1 hits the wall first. Fix: change to prefork pool with concurrency=4.
2. **Meta Pipeline burst capacity (~15-20 tenants)** — EC2 can handle daily syncs but not simultaneous backfills. Fix: migrate to ECS.
3. **RDS IOPS (~25 tenants)** — Solved by provisioned IOPS on gp3
4. **RDS connections (~40-50 tenants)** — Solved by PgBouncer + t3.large upgrade
5. **RDS storage (~40 tenants)** — Auto-scales with gp3
6. **Redis memory (~40 tenants under burst)** — Solved by t3.small upgrade

---

## Historical Backfill Details Per Platform

### Google Ads (3 Years)

| Dimension | Details |
|-----------|---------|
| **Date range** | 3 years (1,095 days) |
| **Chunking** | 30-day chunks = 36 chunks |
| **Entity order** | Campaigns → Ad Groups → Keywords → Search Terms → Ads → Conversions |
| **API calls per chunk** | ~7-8 GAQL queries |
| **Total API calls** | ~260-290 per backfill |
| **Estimated time** | 15-30 min per account (API response time dominant) |
| **Resumability** | Track `progress_details.current_month` — on restart, skip completed months |
| **Data volume** | ~7.5 GB per tenant |

### Meta Ads (37 Months)

| Dimension | Details |
|-----------|---------|
| **Date range** | 37 months (Meta's maximum retention) |
| **Chunking** | Structure sync first (no date range), then insights in 30-day chunks |
| **Entity order** | Campaigns → Ad Sets → Creatives → Ads → Images → Videos → Daily Insights → Demographics |
| **API calls** | ~500+ for full backfill (paginated insights over 37 months) |
| **Estimated time** | 30-60 min per account |
| **Resumability** | Track `progress_details.current_phase` + `current_month` |
| **Data volume** | ~880 MB per tenant |
| **Media downloads** | Queued separately via `process_pending_media_downloads` (existing) |

### GA4 (Limited History)

| Dimension | Details |
|-----------|---------|
| **Date range** | GA4 free: 14 months max. GA4 360: 50 months. Default to available range. |
| **Chunking** | Monthly chunks |
| **Estimated time** | 2-5 min per property |
| **Data volume** | ~50 MB per tenant (much less than ad platforms) |

### Salesforce

| Dimension | Details |
|-----------|---------|
| **Date range** | All leads in the SF org (no fixed history limit) |
| **Estimated time** | 5-15 min per org (depends on lead count) |
| **Data volume** | ~65 MB per tenant |

### CTM

| Dimension | Details |
|-----------|---------|
| **Date range** | Up to 2 years of call history |
| **Estimated time** | 2-5 min |
| **Data volume** | ~17 MB per tenant |

---

## Files Summary

### ClarionLabs.ai (This Codebase) — Files to Create/Modify

| File | Action | Purpose |
|------|--------|---------|
| `alembic/versions/xxx_add_data_sync_jobs.py` | **CREATE** | Migration for `data_sync_jobs` table |
| `alembic/versions/xxx_add_sync_fields.py` | **CREATE** | Add sync tracking columns to org account tables |
| `app/models/sqlalchemy_models.py` | **MODIFY** | Add `DataSyncJob` model |
| `app/routes/saas_api.py` | **MODIFY** | Implement Google Ads + GA4 OAuth (replace 501 stubs) |
| `app/routes/saas_api.py` | **MODIFY** | Add sync status + connection management endpoints |
| `app/workers/celery_app.py` | **MODIFY** | Add connection health Beat tasks |
| `app/workers/connection_health_tasks.py` | **CREATE** | Health monitoring + notification tasks |

### CPTS Backend — Changes Required (Separate Codebase)

**Application code:**

| File | Action | Purpose |
|------|--------|---------|
| `app/services/full_data_integration_service.py` | **REFACTOR** | Fan-out per org instead of single `get_internal_user_id()` |
| `app/core/task_manager.py` | **MODIFY** | Add backfill poller task to Beat schedule; add queue routing |
| All data models | **MODIFY** | Add `organization_id` FK to all performance tables |
| `app/core/saas_celery_tasks.py` | **MODIFY** | Add `process_pending_backfills` + `daily_dispatcher` tasks |
| Service layer (Google Ads, GA4, SF, CTM) | **REFACTOR** | Accept credentials as params instead of env vars |

**Infrastructure (Terraform `terraform/main.tf`):**

| Change | Details |
|--------|---------|
| Worker task definition | Change `--pool=solo --concurrency=1` → `--pool=prefork --concurrency=4` |
| Worker command | Add `-Q daily,backfill` queue routing |
| At 20 tenants: second worker service | Add ECS service `clarion-celery-worker-backfill` with `-Q backfill` |
| Worker memory/CPU | Keep 1024 CPU / 2048 MB (already adequate for concurrency=4) |

### Meta Ads Pipeline — Changes Required (Separate Codebase)

**Application code:**

| File | Action | Purpose |
|------|--------|---------|
| `meta_ads_pipeline/models/database.py` | **MODIFY** | Add `organization_id` to all models |
| `meta_ads_pipeline/config/settings.py` | **MODIFY** | Remove reliance on single `meta_access_token` |
| `meta_ads_pipeline/tasks/orchestration.py` | **REFACTOR** | Per-org token lookup + fan-out |
| `meta_ads_pipeline/api.py` | **MODIFY** | `MetaAdsClient` accepts token parameter |
| `meta_ads_pipeline/tasks/celery_app.py` | **MODIFY** | Add backfill poller to Beat schedule |
| `meta_ads_pipeline/config/celeryconfig.py` | **MODIFY** | Change broker URL from local Redis to ElastiCache |

**Infrastructure (EC2 → ECS migration at ~20 tenants):**

| Change | Details |
|--------|---------|
| **CREATE** ECS task definitions | Worker (2048 MB / 1024 CPU) + Beat (512 MB / 256 CPU) based on existing `docker-compose.prod.yml` |
| **CREATE** ECS services | Worker (desired_count=2) + Beat (desired_count=1) on `clarion-celery-cluster` |
| **CREATE** ECR repository | `meta-ads-pipeline` for Docker image push |
| **MODIFY** Redis broker | Switch from local Docker Redis to CPTS's `clarion-redis` ElastiCache on DB 1 |
| **MODIFY** `.github/workflows/deploy.yml` | Change from SSM→EC2 to ECR push + ECS service update |
| **RETIRE** EC2 t3.medium | Terminate instance, delete systemd service, CloudWatch agent config |
| **RETIRE** `deploy/` scripts | `user-data.sh`, `setup-ec2.sh`, `meta-ads-pipeline.service` no longer needed |

---

## Implementation Order

| Priority | Phase | Codebase | Estimated Effort | Dependencies |
|----------|-------|----------|-----------------|-------------|
| **1** | Phase 1: `data_sync_jobs` table | ClarionLabs.ai | 1 day | None |
| **2** | Phase 4: CPTS multi-tenant refactor | CPTS Backend | 2-3 weeks | Phase 1 (table must exist) |
| **3** | Phase 5: Meta Pipeline multi-tenant refactor | Meta Pipeline | 1-2 weeks | Phase 1 |
| **4** | Phase 2: Google Ads + GA4 OAuth | ClarionLabs.ai | 3-5 days | Phase 4 (CPTS must accept per-org syncs) |
| **5** | Phase 3: Backfill trigger mechanism | All three | 2-3 days | Phases 2, 4, 5 |
| **6** | Phase 6: Sync status dashboard | ClarionLabs.ai | 3-5 days | Phase 1 (reads `data_sync_jobs`) |
| **7** | Phase 7: Connection health monitoring | ClarionLabs.ai | 1-2 days | Phase 6 |

**Critical path:** Phases 4 and 5 (multi-tenant refactors in CPTS and Meta Pipeline) are the blockers. Everything else can proceed in parallel once Phase 1 is done, but actual backfills won't work until the data collection codebases support per-org credentials.

---

## Verification Plan

### 1. Single Tenant End-to-End

- Connect test Google Ads account via OAuth in ClarionLabs.ai
- Verify `OrganizationOAuthConnection` + `OrganizationGoogleAdsAccount` created
- Verify `data_sync_jobs` record with `status='pending'` created
- Verify CPTS picks up the job and starts backfill
- Verify historical data appears in dashboard with correct `organization_id`
- Verify daily sync runs next morning and pulls yesterday's data
- Repeat for Meta Ads, GA4, Salesforce, CTM

### 2. Multi-Tenant Isolation

- Connect two different organizations
- Verify each org only sees their own data via RLS
- Break one org's token — verify other org's syncs unaffected
- Verify `data_sync_jobs` scoped correctly per org

### 3. Backfill Resilience

- Start a historical backfill, kill the worker mid-sync
- Verify job resumes from `progress_details.current_month`, not from the beginning
- Simulate API rate limit — verify exponential backoff and eventual completion
- Simulate invalid token — verify job marked `failed`, connection marked unhealthy

### 4. Scalability

- Simulate 10 concurrent backfills — verify workers distribute load
- Monitor RDS connections during peak — verify PgBouncer manages pool
- Monitor Redis memory during burst scheduling
- Verify all syncs complete within 4-hour window at 10 tenants

### 5. Daily Sync

- Verify each platform's Beat task fires at scheduled time
- Verify fan-out dispatches one task per active org per platform
- Verify only `historical_sync_status='completed'` accounts are included
- Verify error isolation — one org failure doesn't cascade

### 6. Health Monitoring

- Simulate 3 consecutive sync failures
- Verify connection marked unhealthy
- Verify org admin notification sent
- Verify sync status dashboard shows alert
