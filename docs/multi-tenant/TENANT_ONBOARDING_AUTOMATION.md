# Tenant Onboarding Automation Plan

**Created:** 2025-01-13
**Rewritten:** 2026-02-16
**Updated:** 2026-02-18 (OAuth consolidation — all OAuth flows moved to ClarionLabs.ai)
**Status:** ALL PHASES COMPLETE + OAuth Consolidated
**Depends on:** [MULTI_TENANT_DATABASE_ARCHITECTURE.md](MULTI_TENANT_DATABASE_ARCHITECTURE.md) (COMPLETE)
**Related:** [AWS_ECS_MIGRATION_PLAN.md](../aws-infrastructure/AWS_ECS_MIGRATION_PLAN.md) (COMPLETE)

---

## Executive Summary

This plan defines how new tenants connect their ad platforms and receive automatic historical data backfill + ongoing daily syncs. The system spans **three separate codebases** that all write to the same `clarion_postgres` database:

| Codebase | Repo | Owns |
|----------|------|------|
| **ClarionLabs.ai** | This repo | Frontend, **ALL OAuth flows** (Meta Ads, Google Ads, GA4, Salesforce, CTM), connection management, sync dashboard, orchestration triggers, user auth (JWT issuance) |
| **CPTS Backend** | `/ClearPath/CPTS-backend` | Google Ads/GA4/Salesforce/CTM **Celery workers only** (data collection) |
| **Meta Ads Pipeline** | `/ClearPath/Meta-ads-pipeline` | Meta Ads structure sync, insights, media downloads + Celery workers |

**Architecture change (2026-02-18):** All OAuth flows consolidated into ClarionLabs.ai. CPTS Backend and Meta Ads Pipeline are now **worker-only** codebases. ClarionLabs.ai is the single API surface for all tenant-facing endpoints. The cross-codebase coordination happens via the `data_sync_jobs` database table — ClarionLabs.ai creates pending jobs after OAuth, and CPTS/Meta Pipeline workers poll and execute them.

**Auth model:** ClarionLabs.ai is the **only** system that registers users and issues JWTs. CPTS Backend no longer needs JWT validation for OAuth routes (those have been removed).

**OAuth state:** All OAuth CSRF state is managed via Redis (`oauth_state_service.py`) with automatic TTL expiry. Falls back to in-memory if Redis is unavailable.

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
| `organization_ga4_accounts` table | **COMPLETE** | Migration 049 |
| `data_sync_jobs` table | **COMPLETE** | Migration 048 |
| Redis OAuth state service | **COMPLETE** | `app/services/oauth_state_service.py` |
| Google Ads OAuth + MCC account discovery | **COMPLETE** | `app/routes/saas_api.py` |
| GA4 OAuth + property discovery | **COMPLETE** | `app/routes/saas_api.py` |
| Salesforce OAuth flow | **COMPLETE** | `app/routes/saas_api.py` |
| Meta Ads OAuth flow (OAuth + System User token) | **COMPLETE** | `app/routes/saas_api.py` |
| CTM connect with API validation | **COMPLETE** | `app/routes/saas_api.py` |
| Google/GA4 token refresh | **COMPLETE** | `app/services/oauth_token_service.py` |
| data_sync_jobs creation after all OAuth callbacks | **COMPLETE** | All 5 OAuth/connect flows create pending jobs |
| Sync trigger for all 5 platforms | **COMPLETE** | `app/routes/saas_sync_api.py` |
| Celery Beat (27 tasks + connection health) | **COMPLETE** | `app/workers/celery_app.py` |
| Data sync workers for external APIs | **NONE** | N/A — belongs in CPTS / Meta Pipeline |
| Connection management endpoints | **COMPLETE** | `GET/DELETE /saas/connections/*` |
| Sync dashboard (tenant + admin) | **COMPLETE** | `app/routes/saas_sync_api.py` + `app/routes/sync_monitor_api.py` |
| Connection health monitoring | **COMPLETE** | `app/workers/connection_health_tasks.py` |
| Meta Leads webhook (every 60s) | **COMPLETE** | `app/routes/meta_leads_api.py` (ClearPath internal only, not tenant-facing) |

### CPTS Backend (Separate Codebase) — WORKER-ONLY

**Branch:** `SaaS_development` (not yet deployed to production)
**Role:** Celery workers only (Google Ads, GA4, Salesforce, CTM data collection). No tenant-facing API endpoints.

**Architecture change (2026-02-18):** All OAuth flows moved from CPTS to ClarionLabs.ai. CPTS no longer handles OAuth authorization/callback or JWT validation. ClarionLabs.ai creates `data_sync_jobs` after each OAuth flow, and CPTS workers poll `process_pending_backfills` to pick them up.

**Before deploying CPTS `SaaS_development`:**
- Align encryption: Change from `SHA-256(TOKEN_ENCRYPTION_KEY)` key derivation to direct Fernet key (`ENCRYPTION_KEY`), matching ClarionLabs.ai's approach
- Align Google Ads table: Update `organization_google_ads_customers` references → `organization_google_ads_accounts`
- Add `OrganizationGA4Account` model matching ClarionLabs.ai migration 049
- Remove/disable OAuth routes (no longer needed)

| Component | Status | Notes |
|-----------|--------|-------|
| Google Ads data collection | **COMPLETE** (org-scoped) | Services accept `organization_id`, use per-org credentials from `OrganizationOAuthConnection` |
| GA4 data collection | **COMPLETE** (org-scoped) | `SaaSGA4DataPullService` pulls per-org |
| Salesforce data collection | **COMPLETE** (org-scoped) | `SaasSalesforceDataPullService` + discovery per-org |
| CTM data collection | **COMPLETE** (org-scoped) | `SaasCTMDataPullService` + discovery per-org |
| OAuth flows | **REMOVED** | Moved to ClarionLabs.ai (2026-02-18) |
| JWT validation | **REMOVED** | No longer needed (no tenant-facing endpoints) |
| `process_pending_backfills` | **COMPLETE** | Polls `data_sync_jobs` every 5 min for google_ads/ga4/salesforce/ctm |
| Fan-out dispatchers | **COMPLETE** | 4 dispatcher tasks: Google Ads 6AM+2PM, GA4 2:30AM, SF 3AM, CTM 4AM |
| Sync tracking updates | **COMPLETE** | `_update_sync_tracking()` helper updates account table after each job |
| `organization_id` on writes | **COMPLETE** | All 4 data pull services + 2 gaps fixed in `storage_service.py` |
| Celery Beat schedule | **COMPLETE** | Dispatchers + `process_pending_backfills` registered |

### Meta Ads Pipeline (Separate Codebase) — MULTI-TENANT COMPLETE

| Component | Status | Notes |
|-----------|--------|-------|
| Campaign/AdSet/Ad/Creative sync | **COMPLETE** (multi-tenant) | Per-org token, `organization_id` on all writes |
| Daily insights sync | **COMPLETE** (multi-tenant) | `sync_daily_insights`, `sync_demographic_insights` |
| Media downloads (S3) | **COMPLETE** | `download_image`, `download_video` to `clarion-meta-ads-media` bucket |
| Account discovery | **COMPLETE** (multi-tenant) | Per-org token discovery, scoped to org |
| Celery Beat schedule | **COMPLETE** | Daily sync + `process_pending_backfills` every 5 min |
| `organization_id` on models | **COMPLETE** | All 10 models have `organization_id` column |
| Per-org token support | **COMPLETE** | Instance-scoped `MetaAdsClient` (no more global `FacebookAdsApi.init()`) |
| Token decryption from DB | **COMPLETE** | `encryption.py` + `token_service.py` read from `organization_oauth_connections` |
| `process_pending_backfills` | **COMPLETE** | Polls `data_sync_jobs` for pending Meta Ads backfills |
| Dual-mode orchestrator | **COMPLETE** | Supports both legacy (env var) and multi-tenant (DB tokens) modes |
| ECS Fargate deployment | **COMPLETE** | Worker (512 CPU/2048 MB) + Beat (256 CPU/512 MB) on `clearpath-prod` cluster |

### ~~Critical Schema Mismatch~~ (RESOLVED)

~~ClarionLabs.ai SQLAlchemy models define `organization_id` on `meta_ads_*` tables (with server default). Meta Pipeline's own models do **NOT** have this column.~~

**Resolved:** Meta Pipeline models now include `organization_id` on all 10 tables. The dual-mode orchestrator sets `organization_id` per-account when running in multi-tenant mode, and falls back to the server default in legacy mode.

---

## Current Infrastructure Per Codebase

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                      CURRENT DEPLOYMENT TOPOLOGY (as of 2026-02-17)        │
└─────────────────────────────────────────────────────────────────────────────┘

  ClarionLabs.ai                 CPTS Backend               Meta Ads Pipeline
  ─────────────                  ────────────               ─────────────────
  ECS Fargate (clearpath-prod)   AWS App Runner              ECS Fargate (clearpath-prod)
  ┌────────────────────┐         ┌────────────────────┐     ┌────────────────────┐
  │ Backend API        │         │ FastAPI on uvicorn  │     │ Celery Worker      │
  │ 1 vCPU / 2 GB     │         │ 1 vCPU / 2 GB      │     │ 512 CPU / 2048 MB  │
  │ nginx sidecar      │         │ Auto-deploy from GH │     │ concurrency=4      │
  │ ALB → api.         │         │ VPC Connector for   │     │ ECR: meta-ads-     │
  │   clarionlabs.ai   │         │   RDS/Redis access  │     │   pipeline/worker  │
  └────────────────────┘         └────────────────────┘     └────────────────────┘
  ┌────────────────────┐         ┌────────────────────┐     ┌────────────────────┐
  │ Celery Worker      │         │ Celery Worker       │     │ Celery Beat        │
  │ ECS Fargate        │         │ ECS Fargate         │     │ 256 CPU / 512 MB   │
  │ 512 CPU / 1024 MB  │         │ (clarion-celery-    │     └────────────────────┘
  │ concurrency=4      │         │  cluster)           │
  └────────────────────┘         │ 1024 CPU / 2048 MB  │
  ┌────────────────────┐         │ concurrency=1       │
  │ Celery Beat        │         │ --pool=solo         │
  │ ECS Fargate        │         └────────────────────┘
  └────────────────────┘         ┌────────────────────┐
                                 │ Celery Beat         │
                                 │ ECS Fargate         │
                                 │ 256 CPU / 512 MB    │
                                 └────────────────────┘

  ┌──────────────────────────────────────────────────────────────────────────┐
  │  ElastiCache (clearpath-redis) t3.micro                                 │
  │  DB 0 = ClarionLabs prod  |  DB 1 = ClarionLabs staging                │
  │  DB 2 = Meta Pipeline      |  CPTS uses separate clarion-redis instance │
  └──────────────────────────────────────────────────────────────────────────┘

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

| Issue | Codebase | Problem | Impact | Status |
|-------|----------|---------|--------|--------|
| ~~**EC2 can't auto-scale**~~ | ~~Meta Pipeline~~ | ~~Single EC2 instance~~ | ~~Blocked at ~10 tenants~~ | **RESOLVED** — migrated to ECS Fargate 2026-02-17 |
| ~~**Local Redis not HA**~~ | ~~Meta Pipeline~~ | ~~Redis in Docker on EC2~~ | ~~No fault tolerance~~ | **RESOLVED** — uses ElastiCache DB 2 |
| **concurrency=1, pool=solo** | CPTS | Worker processes one task at a time. Cannot parallelize. | Backfills take forever | OPEN |
| **No queue routing** | CPTS | All tasks go to single default queue. Long backfills block daily syncs. | Priority inversion | OPEN |
| **Separate Redis brokers** | All | Each codebase has its own Redis. Fine for isolation, but limits observability. | Limited observability | OPEN (acceptable) |

## Architecture: Who Owns What

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        TENANT ONBOARDING FLOW                              │
└─────────────────────────────────────────────────────────────────────────────┘

  React Frontend (S3 + CloudFront)
       │
       │  User logs in → JWT issued by ClarionLabs.ai
       │  Same JWT used for all API calls (shared secret)
       │
       ├─── "Connect Meta Ads" ──────────────────────────────────────────┐
       │                                                                 │
       ├─── "Connect Google Ads" / "GA4" / "Salesforce" / "CTM" ──┐     │
       │                                                           │     │
       ▼                                                           ▼     ▼
  ┌──────────────────────────────────────┐  ┌──────────────────────────────────┐
  │  ClarionLabs.ai Backend (ECS)       │  │  CPTS Backend (App Runner)       │
  │                                      │  │                                  │
  │  • User registration + JWT issuance  │  │  • Validates JWT (shared secret) │
  │  • Meta Ads OAuth flow               │  │  • Google Ads OAuth flow         │
  │  • Store tokens → org_oauth_conns    │  │  • GA4 OAuth flow                │
  │  • Sync status dashboard             │  │  • Salesforce OAuth flow         │
  │  • Connection health monitoring      │  │  • CTM API key connection        │
  │  • data_sync_jobs trigger            │  │  • Store tokens → org_oauth_conns│
  └────────────┬─────────────────────────┘  │  • Discovery + data pull services│
               │                             │  • Celery Beat: daily syncs      │
               │  DB poll (every 5 min)      └──────────┬───────────────────────┘
               │                                        │
               ▼                                        │
  ┌─────────────────────────┐                           │
  │  Meta Ads Pipeline (ECS) │                           │
  │                          │                           │
  │  • Polls data_sync_jobs  │                           │
  │  • Campaign/ad sync      │                           │
  │  • Daily insights        │                           │
  │  • Media downloads (S3)  │                           │
  └────────────┬─────────────┘                           │
               │                                         │
               └────────────────┬────────────────────────┘
                                ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  clarion_postgres (shared RDS)                               │
  │                                                              │
  │  organization_oauth_connections  ← All 3 codebases read/write│
  │  data_sync_jobs                  ← Cross-codebase job queue  │
  │  organization_google_ads_accounts, _meta_ads_accounts        │
  │  campaign_performance, meta_ads_insights_daily, etc.         │
  │  All tables have organization_id (RLS enforced)              │
  └──────────────────────────────────────────────────────────────┘
```

### Auth Architecture Decision

**Single auth source, shared JWT validation:**

1. **ClarionLabs.ai** is the ONLY system that registers users and issues JWTs
2. **CPTS Backend** shares the same `SAAS_JWT_SECRET` env var and validates tokens issued by ClarionLabs.ai
3. CPTS needs a lightweight `get_current_saas_user` dependency that decodes the JWT and resolves `organization_id`
4. CPTS does NOT need: registration endpoints, login endpoints, password reset, email verification, token issuance, refresh token management, account lockout
5. CPTS DOES need: request authentication (JWT validation), rate limiting on its own endpoints

**JWT payload format (issued by ClarionLabs.ai):**

```json
{
  "sub": "<user_id>",
  "email": "user@example.com",
  "type": "saas_access",
  "exp": 1708300000,
  "iat": 1708298200
}
```

CPTS resolves `organization_id` from `user_id` via `get_current_organization_id()` (already implemented in `organization_service.py`).

### Responsibility Matrix

| Responsibility | ClarionLabs.ai | CPTS Backend | Meta Pipeline |
|---------------|----------------|-------------|---------------|
| User registration + login | **OWNS** | — | — |
| JWT issuance | **OWNS** | Validates (shared secret) | — |
| Meta Ads OAuth flow | **OWNS** | — | — |
| Google Ads OAuth flow | — | **OWNS** | — |
| GA4 OAuth flow | — | **OWNS** | — |
| Salesforce OAuth flow | — | **OWNS** | — |
| CTM connection | — | **OWNS** | — |
| Token storage (all platforms) | Writes meta_ads tokens | Writes google/ga4/sf/ctm tokens | Reads meta_ads tokens |
| Token storage table | `organization_oauth_connections` | `organization_oauth_connections` | `organization_oauth_connections` |
| Account ↔ Org mapping | Writes meta_ads mapping | Writes google/ga4/sf/ctm mapping | Reads meta_ads mapping |
| Google Ads data sync | — | **OWNS** | — |
| GA4 data sync | — | **OWNS** | — |
| Salesforce data sync | — | **OWNS** | — |
| CTM data sync | — | **OWNS** | — |
| Meta Ads data sync | — | — | **OWNS** |
| Historical backfill trigger | **INITIATES** (via `data_sync_jobs`) | **EXECUTES** | **EXECUTES** |
| Daily Celery Beat schedule | Monitors status | **RUNS** its own | **RUNS** its own |
| Sync status dashboard | **OWNS** | Writes to `data_sync_jobs` | Writes to `data_sync_jobs` |
| Connection health checks | **OWNS** | Reports health via DB | Reports health via DB |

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

### Phase 4: CPTS Backend Integration — COMPLETE

**Branch:** `SaaS_development`
**Completed:** 2026-02-17
**Status:** All 8 integration steps implemented. Ready for testing.

The `SaaS_development` branch has been fully reconciled with ClarionLabs.ai's shared schema. Below are the detailed instructions that were followed (kept for reference).

#### 4.1: Discard All CPTS Alembic Migrations (CRITICAL)

The `SaaS_development` branch contains 11 new migrations that create `organizations`, `organization_members`, `organization_connections`, etc. **These tables already exist in production** (created by ClarionLabs.ai migrations 033-048 and applied 2026-02-16).

**Action:** Delete all 11 migration files from the CPTS `alembic/versions/` directory. Do NOT run them. The schema is owned by ClarionLabs.ai.

The CPTS codebase needs SQLAlchemy models that **match** the existing production schema (see section 4.2), but it must NOT create its own migrations. Schema changes to the shared database are always done via ClarionLabs.ai's Alembic chain.

If CPTS needs new tables that don't exist yet (e.g., `OrganizationCTMAccount`, `OrganizationSalesforceLead`), those tables should be created via a new ClarionLabs.ai migration first, then the CPTS models should match.

#### 4.2: Replace `OrganizationConnection` with `OrganizationOAuthConnection` (CRITICAL)

The CPTS branch created an `OrganizationConnection` model (table: `organization_connections`) with a **flat schema** — one row per org, with columns per platform:

```python
# WRONG — CPTS branch created this:
class OrganizationConnection(Base):
    __tablename__ = "organization_connections"
    organization_id = Column(UUID, primary_key=True)  # 1:1 with org
    google_ads_access_token = Column(Text)    # Encrypted
    google_ads_refresh_token = Column(Text)   # Encrypted
    ga4_access_token = Column(Text)           # ...
    salesforce_access_token = Column(Text)    # ...
    ctm_api_key = Column(Text)               # ...
```

**This table does not exist in production.** The production table is `organization_oauth_connections` with a **normalized schema** — one row per (org, service, account):

```python
# CORRECT — What exists in production (ClarionLabs.ai migration 040):
class OrganizationOAuthConnection(Base):
    __tablename__ = "organization_oauth_connections"

    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    connected_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Service identification — THIS IS THE KEY DIFFERENCE
    service = Column(String(50), nullable=False)
    # Values: 'google_ads', 'ga4', 'salesforce', 'ctm', 'meta_ads'

    # Encrypted tokens (Fernet encryption, NOT AES-256-GCM)
    access_token_encrypted = Column(Text, nullable=True)
    refresh_token_encrypted = Column(Text, nullable=True)
    token_expires_at = Column(DateTime, nullable=True)

    # Service-specific metadata
    account_id = Column(String(255), nullable=True)
    account_name = Column(String(255), nullable=True)
    scopes = Column(ARRAY(String), nullable=True)

    # Health tracking (per-connection, not per-org)
    is_connected = Column(Boolean, default=False)
    is_healthy = Column(Boolean, default=False)
    last_refresh_at = Column(DateTime, nullable=True)
    last_health_check = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    connected_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('organization_id', 'service', 'account_id',
                         name='uix_org_oauth_service_account'),
    )

    # Helper methods for encryption (use Fernet, not AES-GCM):
    def set_access_token(self, token: str):
        from app.core.encryption import encrypt_token
        self.access_token_encrypted = encrypt_token(token) if token else None

    def get_access_token(self):
        from app.core.encryption import decrypt_token
        return decrypt_token(self.access_token_encrypted) if self.access_token_encrypted else None

    def set_refresh_token(self, token: str):
        from app.core.encryption import encrypt_token
        self.refresh_token_encrypted = encrypt_token(token) if token else None

    def get_refresh_token(self):
        from app.core.encryption import decrypt_token
        return decrypt_token(self.refresh_token_encrypted) if self.refresh_token_encrypted else None
```

**Why this matters:** The Meta Ads Pipeline already reads from `organization_oauth_connections` with `WHERE service='meta_ads'`. If CPTS writes to a different table, tokens won't be found by any other codebase.

**What to change in CPTS:**

1. Delete the `OrganizationConnection` model entirely
2. Create an `OrganizationOAuthConnection` model matching the schema above
3. Update `app/core/encryption_service.py` to use **Fernet** encryption (same as ClarionLabs.ai's `app/core/encryption.py`), NOT AES-256-GCM. The encryption key comes from `ENCRYPTION_KEY` env var.
4. Update all OAuth callback handlers to write to `organization_oauth_connections`:

```python
# In Google Ads OAuth callback:
oauth_conn = db.query(OrganizationOAuthConnection).filter_by(
    organization_id=org_id,
    service='google_ads'
).first()

if not oauth_conn:
    oauth_conn = OrganizationOAuthConnection(
        organization_id=org_id,
        service='google_ads',
        connected_by_user_id=user_id,
    )
    db.add(oauth_conn)

oauth_conn.set_access_token(access_token)
oauth_conn.set_refresh_token(refresh_token)
oauth_conn.token_expires_at = token_expiry
oauth_conn.is_connected = True
oauth_conn.is_healthy = True
oauth_conn.connected_at = datetime.utcnow()
db.commit()
```

5. Update all service credential lookups:

```python
# In SaaSAdGroupPerformancePullService (or wherever credentials are read):
oauth_conn = db.query(OrganizationOAuthConnection).filter_by(
    organization_id=organization_id,
    service='google_ads',
    is_connected=True
).first()

if not oauth_conn:
    raise ValueError("Google Ads not connected for this organization")

access_token = oauth_conn.get_access_token()
refresh_token = oauth_conn.get_refresh_token()
```

6. For CTM (API key, not OAuth): Store the API key as the `access_token_encrypted`:

```python
oauth_conn = OrganizationOAuthConnection(
    organization_id=org_id,
    service='ctm',
    connected_by_user_id=user_id,
    account_id=ctm_account_id,
)
oauth_conn.set_access_token(ctm_api_key)  # API key stored as "access token"
oauth_conn.is_connected = True
oauth_conn.is_healthy = True
```

#### 4.3: Match Existing Organization Models (CRITICAL)

The CPTS branch creates its own `Organization` and `OrganizationMember` models. These **already exist in production**. CPTS models must match exactly.

**Key differences to watch:**

| Field | ClarionLabs.ai (production) | CPTS branch |
|-------|---------------------------|-------------|
| `Organization.id` | `String(36)` (UUID as string) | `UUID` (native) |
| `OrganizationMember.user_id` | `Integer` (FK to `users.id`) | `UUID` (FK to `users.id`) |
| `Organization.stripe_*` fields | Present (added in migration 040) | Not present |
| `Organization.subscription_*` fields | Present | Not present |

**Action:** Update CPTS's Organization/OrganizationMember models to use `String(36)` for IDs (not native UUID) and `Integer` for user_id FK. Add the Stripe/subscription columns as nullable fields (CPTS doesn't need to use them, but the model must match the table schema for SQLAlchemy to work correctly).

The ClearPath Solutions internal organization UUID is: `00000000-0000-4000-a000-000000000001`

#### 4.4: Remove Duplicate Auth System (Keep OAuth, Remove Login/Register)

The `SaaS_development` branch implements a complete auth system. **Remove the login/registration system but keep the OAuth flows and request authentication.**

**REMOVE these components:**

| Component | File(s) | Reason |
|-----------|---------|--------|
| User registration endpoint (`POST /saas/register`) | `saas_oauth_api.py` | ClarionLabs.ai owns registration |
| User login endpoint (`POST /saas/login`) | `saas_oauth_api.py` | ClarionLabs.ai owns login |
| Password reset/change endpoints | `saas_oauth_api.py` | ClarionLabs.ai owns password management |
| Email verification endpoints | `saas_oauth_api.py` | ClarionLabs.ai owns email verification |
| Token refresh endpoint (`POST /saas/refresh`) | `saas_oauth_api.py` | ClarionLabs.ai owns token refresh |
| JWT token creation functions | `saas_oauth_api.py` or auth module | ClarionLabs.ai issues JWTs |
| `AccountLockoutService` | `account_lockout_service.py` | ClarionLabs.ai handles lockout |
| `PasswordValidator` | `password_validator.py` | ClarionLabs.ai validates passwords |
| `TokenBlacklistService` | `token_blacklist_service.py` | ClarionLabs.ai manages token lifecycle |
| `EmailService` (for auth emails) | `email_service.py` | ClarionLabs.ai sends auth emails |

**KEEP these components:**

| Component | File(s) | Reason |
|-----------|---------|--------|
| Google Ads OAuth (`/authorize` + `/callback`) | `saas_oauth_api.py` | CPTS owns Google Ads OAuth |
| GA4 OAuth (`/authorize` + `/callback`) | `saas_oauth_api.py` | CPTS owns GA4 OAuth |
| Salesforce OAuth (`/authorize` + `/callback`) | `saas_oauth_api.py` | CPTS owns Salesforce OAuth |
| CTM connection endpoint | `saas_ctm_api.py` | CPTS owns CTM connection |
| `SaaSOAuthService` (token exchange logic) | `saas_oauth_service.py` | Handles Google/SF token exchange |
| `RedisOAuthService` (CSRF state) | `redis_oauth_service.py` | Needed for OAuth CSRF protection |
| `AuditLogger` | `audit_logger.py` | Good to keep for OAuth audit trail |
| Rate limiting on OAuth endpoints | `rate_limiter.py` | Keep rate limiting on CPTS's own endpoints |
| `get_current_saas_user` dependency | auth module | Validates JWT, resolves user — see below |
| Organization invitation endpoints | `saas_oauth_api.py` | Keep if CPTS UI needs org management |

**REPLACE the JWT issuance with JWT validation:**

```python
# CPTS needs this dependency to validate JWTs issued by ClarionLabs.ai:
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security = HTTPBearer()

# Must match ClarionLabs.ai's values:
SAAS_JWT_SECRET = os.environ["SAAS_JWT_SECRET"]  # Same env var, same value
SAAS_JWT_ALGORITHM = "HS256"

async def get_current_saas_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> User:
    """Validate JWT issued by ClarionLabs.ai and return the user."""
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SAAS_JWT_SECRET, algorithms=[SAAS_JWT_ALGORITHM])
        if payload.get("type") != "saas_access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = payload.get("sub")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user
```

Then each OAuth endpoint uses it:

```python
@router.get("/saas/oauth/google-ads/authorize")
async def google_ads_authorize(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db)
):
    org_id = get_current_organization_id(current_user, db)
    # ... generate OAuth URL with org_id in state ...
```

**Env var requirement:** CPTS must have access to the same `SAAS_JWT_SECRET` value as ClarionLabs.ai. Add this to CPTS's environment configuration (Secrets Manager, App Runner env, etc.).

#### 4.5: Verify CTM/Salesforce Organization Tables Exist in Prod

The CPTS branch creates many organization-scoped tables for Salesforce and CTM:

- `OrganizationSalesforceObject`, `OrganizationSalesforceField`
- `OrganizationSalesforceLead`, `OrganizationSalesforceContact`, `OrganizationSalesforceAccount`
- `OrganizationSalesforceOpportunity`, `OrganizationSalesforceCampaign`, `OrganizationSalesforceCampaignMember`
- `OrganizationCTMAccount`, `OrganizationCTMTrackingSource`, `OrganizationCTMTrackingNumber`, `OrganizationCTMCall`

**These tables may NOT exist in the production database yet.** ClarionLabs.ai's migrations (033-048) created `organization_google_ads_accounts` and `organization_meta_ads_accounts`, but the Salesforce/CTM org tables may not have been included.

**Action:** Before merging, check if these tables exist in `clarion_postgres`:

```sql
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public'
AND table_name LIKE 'organization_%'
ORDER BY table_name;
```

If they don't exist, a new ClarionLabs.ai migration (049) must create them BEFORE the CPTS code that writes to them can be deployed. Coordinate with ClarionLabs.ai to create this migration.

#### 4.6: Add `process_pending_backfills` Task (MISSING)

The CPTS branch has **no** code to poll `data_sync_jobs`. This is the core mechanism for cross-codebase backfill triggering.

**What ClarionLabs.ai does:** When a tenant connects an account (or clicks "Sync Now" in the dashboard), ClarionLabs.ai creates a `DataSyncJob` record:

```python
job = DataSyncJob(
    organization_id=org_id,
    platform='google_ads',        # or 'ga4', 'salesforce', 'ctm'
    job_type='historical_backfill',  # or 'manual', 'daily_incremental'
    account_id='1234567890',
    status='pending',
    date_start=date(2023, 1, 1),
    date_end=date.today() - timedelta(days=1),
    worker_codebase='cpts',
)
```

**What CPTS must do:** Add a Celery Beat task that polls for pending jobs:

```python
# New file or add to existing saas_celery_tasks.py:

@celery_app.task(name='cpts.process_pending_backfills')
def process_pending_backfills():
    """Poll data_sync_jobs for pending CPTS platform jobs."""
    db = get_db_session()
    try:
        # Find pending jobs for platforms CPTS owns
        pending_jobs = db.query(DataSyncJob).filter(
            DataSyncJob.status == 'pending',
            DataSyncJob.platform.in_(['google_ads', 'ga4', 'salesforce', 'ctm']),
        ).order_by(DataSyncJob.created_at.asc()).limit(5).all()

        for job in pending_jobs:
            # Claim the job
            job.status = 'running'
            job.started_at = datetime.utcnow()
            job.worker_codebase = 'cpts'
            db.commit()

            try:
                # Dispatch to the appropriate service
                if job.platform == 'google_ads':
                    execute_google_ads_sync(job, db)
                elif job.platform == 'ga4':
                    execute_ga4_sync(job, db)
                elif job.platform == 'salesforce':
                    execute_salesforce_sync(job, db)
                elif job.platform == 'ctm':
                    execute_ctm_sync(job, db)

                job.status = 'completed'
                job.completed_at = datetime.utcnow()
            except Exception as e:
                job.status = 'failed'
                job.error_message = str(e)
                job.retry_count += 1
                if job.retry_count < job.max_retries:
                    job.status = 'pending'  # Will be picked up again
            db.commit()
    finally:
        db.close()


def execute_google_ads_sync(job: DataSyncJob, db: Session):
    """Execute a Google Ads sync job using per-org credentials."""
    # Read credentials from OrganizationOAuthConnection
    oauth_conn = db.query(OrganizationOAuthConnection).filter_by(
        organization_id=job.organization_id,
        service='google_ads',
        is_connected=True
    ).first()

    if not oauth_conn:
        raise ValueError("Google Ads not connected for this organization")

    # Get per-org tokens
    access_token = oauth_conn.get_access_token()
    refresh_token = oauth_conn.get_refresh_token()

    # developer_token, client_id, client_secret are shared env vars
    service = SaaSAdGroupPerformancePullService(
        organization_id=job.organization_id,
        access_token=access_token,
        refresh_token=refresh_token,
        developer_token=settings.GOOGLE_ADS_DEVELOPER_TOKEN,
        client_id=settings.SAAS_GOOGLE_OAUTH_CLIENT_ID,
        client_secret=settings.SAAS_GOOGLE_OAUTH_CLIENT_SECRET,
        db=db
    )

    # Calculate days_back from job.date_start / job.date_end
    days_back = (date.today() - job.date_start).days if job.date_start else 5
    service.run_full_data_pull(days_back=days_back, customer_ids=[job.account_id])

    # Update progress as we go
    job.progress_details = {"status": "completed", "account_id": job.account_id}
```

**Add to Celery Beat schedule:**

```python
# In task_manager.py or celery_app.py Beat schedule:
'process-pending-backfills': {
    'task': 'cpts.process_pending_backfills',
    'schedule': crontab(minute='*/5'),  # Every 5 minutes
},
```

**DataSyncJob model for CPTS** (must match ClarionLabs.ai's table exactly):

```python
class DataSyncJob(Base):
    __tablename__ = "data_sync_jobs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)

    platform = Column(String(20), nullable=False)
    job_type = Column(String(50), nullable=False)
    account_id = Column(String(100), nullable=True)

    status = Column(String(50), nullable=False, default='pending')
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    total_items = Column(Integer, nullable=True)
    processed_items = Column(Integer, default=0)
    failed_items = Column(Integer, default=0)
    progress_details = Column(JSONB, nullable=True)

    date_start = Column(Date, nullable=True)
    date_end = Column(Date, nullable=True)

    error_message = Column(Text, nullable=True)
    error_details = Column(JSONB, nullable=True)
    retry_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)

    celery_task_id = Column(String(255), nullable=True)
    worker_codebase = Column(String(50), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
```

#### 4.7: Add Fan-Out Dispatcher for Daily Syncs (MISSING)

The Beat schedule currently uses `get_internal_organization_id()` which returns ONE org (the ClearPath internal org). For multi-tenancy, daily syncs must iterate ALL organizations with active connections.

**Replace single-org tasks with dispatcher + per-org worker tasks:**

```python
@celery_app.task(name='cpts.daily_google_ads_dispatcher')
def daily_google_ads_dispatcher():
    """Fan-out: queue one sync per active Google Ads org."""
    db = get_db_session()
    try:
        # Find all orgs with completed historical sync + sync enabled
        active_accounts = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.sync_enabled == True,
            OrganizationGoogleAdsAccount.historical_sync_status == 'completed',
            OrganizationGoogleAdsAccount.is_active == True,
        ).all()

        for account in active_accounts:
            # Create a data_sync_jobs record for tracking
            job = DataSyncJob(
                organization_id=account.organization_id,
                platform='google_ads',
                job_type='daily_incremental',
                account_id=str(account.customer_id),
                status='pending',
                date_start=date.today() - timedelta(days=1),
                date_end=date.today() - timedelta(days=1),
                worker_codebase='cpts',
            )
            db.add(job)
        db.commit()

        # The process_pending_backfills task will pick these up
        # OR dispatch directly:
        # sync_google_ads_for_org.delay(account.organization_id, str(account.customer_id))

    finally:
        db.close()


@celery_app.task(name='cpts.daily_ga4_dispatcher')
def daily_ga4_dispatcher():
    """Fan-out: queue one sync per active GA4 org."""
    # Same pattern — query OrganizationGA4Property (or equivalent)
    # where sync_enabled=True, create data_sync_jobs records
    pass


@celery_app.task(name='cpts.daily_salesforce_dispatcher')
def daily_salesforce_dispatcher():
    """Fan-out: queue one sync per active Salesforce org."""
    pass


@celery_app.task(name='cpts.daily_ctm_dispatcher')
def daily_ctm_dispatcher():
    """Fan-out: queue one sync per active CTM org."""
    pass
```

**Updated Beat schedule:**

```python
beat_schedule = {
    # Fan-out dispatchers (replace single-org tasks)
    'daily-google-ads-dispatch': {
        'task': 'cpts.daily_google_ads_dispatcher',
        'schedule': crontab(hour=6, minute=0),  # 6 AM daily
    },
    'daily-google-ads-dispatch-afternoon': {
        'task': 'cpts.daily_google_ads_dispatcher',
        'schedule': crontab(hour=14, minute=0, day_of_week='1-5'),  # 2 PM weekdays
    },
    'daily-ga4-dispatch': {
        'task': 'cpts.daily_ga4_dispatcher',
        'schedule': crontab(hour=2, minute=0),  # 2 AM daily
    },
    'daily-salesforce-dispatch': {
        'task': 'cpts.daily_salesforce_dispatcher',
        'schedule': crontab(hour=3, minute=0),  # 3 AM daily
    },
    'daily-ctm-dispatch': {
        'task': 'cpts.daily_ctm_dispatcher',
        'schedule': crontab(hour=4, minute=0),  # 4 AM daily
    },

    # Backfill poller (picks up pending jobs from any source)
    'process-pending-backfills': {
        'task': 'cpts.process_pending_backfills',
        'schedule': crontab(minute='*/5'),  # Every 5 minutes
    },

    # Keep existing internal org tasks for backwards compatibility
    # These can be removed once all data pull is via dispatchers
}
```

**Keep `get_internal_organization_id()` temporarily** — The internal ClearPath org tasks should continue working during the transition. The dispatchers handle multi-tenant; the legacy tasks handle the internal org. Eventually the legacy tasks can be removed once the internal org is treated as just another tenant.

#### 4.8: Update Sync Tracking on Account Tables

When CPTS completes a sync (daily or backfill), it must update the tracking columns on the account tables:

```python
# After successful daily sync:
account = db.query(OrganizationGoogleAdsAccount).filter_by(
    organization_id=org_id,
    customer_id=customer_id
).first()
account.last_sync_at = datetime.utcnow()
account.last_sync_status = 'completed'
account.last_sync_error = None
account.consecutive_failures = 0

# After successful historical backfill:
account.historical_sync_status = 'completed'
account.historical_sync_completed_at = datetime.utcnow()

# After failed sync:
account.last_sync_status = 'failed'
account.last_sync_error = str(error)
account.consecutive_failures += 1
```

These columns exist on `organization_google_ads_accounts` (added by ClarionLabs.ai migration 048):
- `sync_enabled` (Boolean, default true)
- `last_sync_at` (DateTime)
- `last_sync_status` (String(50))
- `last_sync_error` (Text)
- `historical_sync_status` (String(50), default 'pending')
- `historical_sync_completed_at` (DateTime)
- `consecutive_failures` (Integer, default 0)

#### 4.9: Data Tables Already Have `organization_id`

ClarionLabs.ai migration 035 already added `organization_id` (String(36), NOT NULL, server default) to ALL data tables including:

- `campaign_performance`, `keyword_performance`, `search_term_performance`
- `ad_group_performance`, `ads_performance`, `ad_group_performance`
- `google_ads_change_events`, `call_level_data`, `conversion_actions`
- All GA4 tables (`ga4_summary_daily`, `ga4_traffic_daily`, etc.)

**CPTS does NOT need to add `organization_id` to these tables** — it's already there. CPTS just needs to:
1. Include `organization_id` in its SQLAlchemy models for these tables
2. SET `organization_id` on every INSERT (not rely on the server default, which is the ClearPath internal org)
3. FILTER by `organization_id` on every SELECT

The server default (`00000000-0000-4000-a000-000000000001`) ensures backwards compatibility — legacy single-tenant inserts still work. But multi-tenant inserts MUST explicitly set the org ID.

#### 4.10: Summary of CPTS Changes

| # | Change | Priority | Status |
|---|--------|----------|--------|
| 4.1 | Delete all 11 CPTS migrations + remove auto-migrate from main.py | **P0** | **DONE** |
| 4.2 | Replace `OrganizationConnection` → `OrganizationOAuthConnection` (all 8 services, 5 routes, celery tasks) | **P0** | **DONE** |
| 4.3 | Match Organization/Member models to prod schema (UUID→String(36), UUID→Integer for user_id, ~65 FK columns) | **P0** | **DONE** |
| 4.4 | Remove duplicate auth (~1,800 lines removed from saas_oauth_api.py), add `app/core/saas_auth.py` for shared JWT validation | **P0** | **DONE** |
| 4.5 | Verify CTM/SF org tables exist (coordinate migration) | **P1** | **DONE** (tables verified) |
| 4.6 | Add `process_pending_backfills` task + `DataSyncJob` model | **P1** | **DONE** |
| 4.7 | Add fan-out dispatcher tasks (4 dispatchers: Google Ads 6AM+2PM, GA4 2:30AM, SF 3AM, CTM 4AM) | **P1** | **DONE** |
| 4.8 | Update sync tracking columns (`_update_sync_tracking()` helper on both account models) | **P2** | **DONE** |
| 4.9 | Ensure `organization_id` on all data writes (fixed 2 gaps in `storage_service.py`) | **P2** | **DONE** |

---

### Phase 5: Multi-Tenant Refactor in Meta Ads Pipeline — COMPLETE

**Completed:** 2026-02-17
**Branch:** `main` (merged)
**Infrastructure:** ECS Fargate on `clearpath-prod` cluster (Worker + Beat services)

All items below have been implemented:

1. **Instance-scoped `MetaAdsClient`** — No more global `FacebookAdsApi.init()`. Each sync operation creates a client with per-org decrypted token.
2. **`organization_id` on all 10 models** — `Account`, `Campaign`, `AdSet`, `Ad`, `Creative`, `Image`, `Video`, `InsightsDaily`, `InsightsDemographics`, plus account discovery model.
3. **`token_service.py` + `encryption.py`** — Reads from `organization_oauth_connections` WHERE `service='meta_ads'`, decrypts with Fernet (matching ClarionLabs.ai's encryption).
4. **Dual-mode orchestrator** — Supports legacy (env var token) and multi-tenant (DB token) modes. When `organization_meta_ads_accounts` rows exist with `sync_enabled=True`, uses per-org tokens. Falls back to env var for backwards compatibility.
5. **`process_pending_backfills`** — Celery Beat task (every 5 min) polls `data_sync_jobs` for pending Meta Ads backfills. Claims jobs, executes, updates progress.
6. **ECS Fargate deployment** — Worker: 512 CPU / 2048 MB. Beat: 256 CPU / 512 MB. ECR: `meta-ads-pipeline/worker`. Redis: ElastiCache DB 2.

---

### Phase 6: Sync Status Dashboard (ClarionLabs.ai) — COMPLETE

**Completed:** 2026-02-17
**Branch:** `feature/tenant-onboarding-automation`

Two separate dashboards were built — one for SaaS tenants (their own data only) and one for ClearPath admins (cross-org monitoring).

#### Backend API — SaaS Tenant Sync (`app/routes/saas_sync_api.py`)

7 endpoints, all org-scoped via `get_current_saas_user` + org membership lookup:

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/saas/sync/status` | Connected accounts + recent jobs + active job count |
| GET | `/saas/sync/jobs` | List sync jobs with `platform`/`status` filters (max 100) |
| GET | `/saas/sync/jobs/{job_id}` | Single job detail |
| POST | `/saas/sync/trigger` | Trigger manual sync or historical backfill (creates `DataSyncJob` with status='pending') |
| GET | `/saas/sync/accounts` | All connected ad accounts across platforms |
| GET | `/saas/sync/metrics` | 7-day success rate, avg duration, items synced (24h/7d), platform breakdown |
| GET | `/saas/sync/accounts/{account_id}/history` | Sync job history for specific account |

Features: duplicate job prevention, default date ranges (manual=yesterday, backfill=37 months), account ownership validation.

#### Backend API — Admin Sync Monitor (`app/routes/sync_monitor_api.py`)

5 endpoints, admin-only via `get_current_admin_user`:

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/admin/sync-monitor/overview` | All orgs with account counts, active jobs, failing accounts, health status |
| GET | `/admin/sync-monitor/orgs/{org_id}/status` | Detailed org status (accounts + recent 50 jobs) |
| GET | `/admin/sync-monitor/jobs` | Cross-org job feed with `org_id`/`platform`/`status` filters (max 200) |
| GET | `/admin/sync-monitor/metrics` | Global or org-scoped metrics (reuses `_compute_sync_metrics()`) |
| GET | `/admin/sync-monitor/orgs/{org_id}/accounts/{account_id}/history` | Account sync history (admin view) |

Health status logic: failing (consecutive_failures >= 3) > syncing (active jobs) > healthy > no_accounts.

#### Frontend — SaaS Tenant Dashboard (`SaaSSyncDashboard.tsx`)

Route: `/saas/sync` (SaaS protected)

- Health KPIs: success rate (7d, color-coded), active syncs, items synced today, avg duration
- Failing accounts alert banner (3+ consecutive failures) with retry button
- Connected account cards: platform icon, health badge, last sync time, "Sync Now" button, mini sync timeline (10 recent jobs with hover tooltips), backfill progress bar
- Sync job history: filterable by platform/status/date range, expandable job detail with timestamps, item counts, progress details, error messages, retry button
- Auto-refresh every 30 seconds when active jobs exist

#### Frontend — Admin Sync Monitor (`AdminSyncDashboard.tsx`)

Route: `/sync-monitor` (admin protected)

- Global KPIs: success rate (7d), active syncs, items synced (24h/7d), avg duration, failing accounts
- Platform breakdown: Meta Ads & Google Ads success rates, items/24h, avg duration
- Organizations table: sortable by name/accounts/active jobs/failing/last activity/status
- Expandable org detail: connected accounts with health badges, recent jobs with error details
- Cross-org job feed: platform + status filters, expandable job detail

Also built `SyncMonitor.tsx` — a simplified admin sync view (lighter alternative).

#### Frontend — Navigation Integration

- `SaaSDashboard.tsx`: Added "Data Sync" module card → `/saas/sync`
- `Home.tsx`: Added "Sync Monitor" module card (admin only) → `/sync-monitor`
- `App.tsx`: Routes registered with `SaaSProtectedRoute` and `AdminOnlyGuard`
- `saasApi.ts`: 7 new sync methods + TypeScript interfaces
- `analyticsApi.ts`: 5 new admin sync monitor methods + TypeScript interfaces

---

### Phase 7: Connection Health Monitoring (ClarionLabs.ai) — COMPLETE

**Status**: DONE (2026-02-17)

Two Celery Beat tasks + enhanced health APIs + improved dashboard status displays.

#### Backend — Celery Tasks

**`app/workers/connection_health_tasks.py`** (NEW):
- `check_all_connections` — Every 6 hours at :15. Scans all active orgs, evaluates each account:
  - **Failing**: `consecutive_failures >= 3`
  - **Stale**: No successful sync in 48h (or never synced while enabled)
  - **Warning**: 1-2 consecutive failures
  - **Healthy**: Active, syncing normally
  - Creates `Notification` records (type `sync_health`) for org admins. Deduplicates: won't re-notify within 6h.
- `notify_failing_connections` — Daily at 9 AM UTC. Sends consolidated `sync_health_daily` notification to org admins with failing/stale account details. Deduplicates: won't re-notify within 23h.

**`app/workers/celery_app.py`** — Added 2 beat schedule entries + `connection_health_tasks` to include list.

#### Backend — Health API Endpoints

**`app/routes/sync_monitor_api.py`** (admin):
- `GET /admin/sync-monitor/overview` — Enhanced: now returns `stale_accounts`, `warning_accounts` per org + `total_stale_accounts`, `total_warning_accounts` in response. Status logic: failing > stale > warning > syncing > healthy.
- `GET /admin/sync-monitor/health` (NEW) — Returns `ConnectionHealthResponse` with per-account health detail across all orgs, sorted by severity. Includes `hours_since_sync`.

**`app/routes/saas_sync_api.py`** (tenant):
- `GET /saas/sync/health` (NEW) — Returns `ConnectionHealthResponse` scoped to tenant's org. Same health evaluation logic.

#### Frontend — Admin Dashboard Improvements (`AdminSyncDashboard.tsx`)

- **5-column KPI grid**: Success Rate, Active Syncs, Items Synced, Failing, Stale/Warning
- **Connection Health bar**: Visual breakdown showing healthy/warning/stale/failing/inactive with proportional colored bar
- **Org table**: New "Stale" column showing stale + warning count per org
- **Org status badges**: Added "Stale" and "Warning" badge variants
- **Account health badges**: Now detect stale (>48h since sync) and warning (1-2 failures)
- **Expanded account detail**: Shows "Last sync was Xh ago (stale)" for stale accounts
- **Status sort order**: failing → stale → warning → syncing → healthy → no_accounts

#### Frontend — Tenant Dashboard Improvements (`SaaSSyncDashboard.tsx`)

- **Stale accounts alert**: Yellow warning banner for accounts with no sync in 48h+, with "Sync Now" action
- **Connection Health summary bar**: Compact health breakdown with colored dots + proportional bar
- **Account health badges**: Added stale detection (>48h) and warning (1-2 failures) states
- **Account cards**: Show "Stale (Xh since last sync)" warning in stats row

#### Frontend — API Services

- `analyticsApi.ts`: Added `ConnectionHealthResponse` type + `getConnectionHealth()` method
- `saasApi.ts`: Added `TenantConnectionHealthResponse` type + `getConnectionHealth()` method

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
| Meta Pipeline Worker (4 processes) | ECS Fargate | SQLAlchemy default × 4 procs | ~20 |
| Meta Pipeline Beat | ECS Fargate | single connection | ~3 |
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

| Config | Current | Status |
|--------|---------|--------|
| Concurrency | 4 | OK |
| Queue routing | `structure`, `insights`, `media` | Already good |
| Rate limiting | structure 60/min, insights 30/min, media 120/min | Already good |
| Infrastructure | **ECS Fargate** (512 CPU / 2048 MB) | **MIGRATED from EC2** (2026-02-17) |
| Redis | **ElastiCache DB 2** | **MIGRATED from local Docker** |

Meta Pipeline worker sizing at scale:

| Tenants | Meta Sync Time | Current (ECS Fargate) | Needed (4hr window) |
|---------|---------------|-----------------------|---------------------|
| **10** | ~40 min | 10 min parallel — OK | Current 1 worker task fine |
| **20** | ~80 min | 20 min parallel — OK | Current 1 worker task fine |
| **50** | ~200 min | 50 min parallel — still OK | Add second worker ECS task for backfill burst |

**Required Meta Pipeline changes:**
1. **At 10-20 tenants:** Current ECS Fargate setup is adequate.
2. **At 50 tenants:** Add second worker ECS task (auto-scaling 1→2) for backfill burst capacity.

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
| **1** (today) | 1 (conc=4) | 1 (conc=1) | 1 ECS (conc=4) | 3 |
| **10** | 1 (conc=4) | 1 (conc=4, bump pool) | 1 ECS (conc=4) | 3 |
| **20** | 2 (conc=4, split queues) | 2 (conc=4, split queues) | 1 ECS (conc=4) | 5 |
| **50** | 3 (conc=4) | 3 (conc=4, split queues) | 2 ECS (auto-scale 1→2) | 8 |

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
| Meta Pipeline | ECS Fargate (already migrated) | No change needed | $0 |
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
| Meta Pipeline | ECS Fargate (already migrated) | No change needed (already on ECS + ElastiCache DB 2) | $0 |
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
| Meta Pipeline Workers | 1 ECS task | **2 ECS tasks** with ECS auto-scaling (1→2) | +$20/mo |
| CPTS Workers | 2 ECS tasks | **3 ECS tasks**, conc=4, dedicated queues | +$30/mo |
| ClarionLabs Workers | 2 ECS tasks | **3 ECS tasks** | +$20/mo |
| ClarionLabs Backend | 2 ECS tasks | **3 ECS tasks** + ALB | +$30/mo |
| RDS Multi-AZ | Single-AZ | **Enable Multi-AZ** (production requirement at this scale) | +$170/mo |
| **Total delta (from 20-tenant baseline)** | | | **~$459/mo** |

#### ~~Meta Pipeline EC2 → ECS Migration~~ — COMPLETE (2026-02-17)

Meta Pipeline has been migrated to ECS Fargate. EC2 instance terminated. Details:
- Worker: 512 CPU / 2048 MB on `clearpath-prod` cluster
- Beat: 256 CPU / 512 MB on `clearpath-prod` cluster
- Redis: ElastiCache DB 2 (shared `clearpath-redis` instance)
- ECR: `meta-ads-pipeline/worker`
- Deploy: GitHub Actions → ECR push → ECS service update

#### First Bottlenecks to Hit (In Order)

1. **CPTS worker throughput (~5 tenants)** — Solo pool with concurrency=1 hits the wall first. Fix: change to prefork pool with concurrency=4.
2. ~~**Meta Pipeline burst capacity (~15-20 tenants)**~~ — **RESOLVED** by ECS migration.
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

### ClarionLabs.ai (This Codebase) — Files Created/Modified

| File | Action | Status | Purpose |
|------|--------|--------|---------|
| `alembic/versions/048_add_data_sync_jobs.py` | **CREATE** | **DONE** | Migration for `data_sync_jobs` table + sync tracking columns |
| `app/models/sqlalchemy_models.py` | **MODIFY** | **DONE** | `DataSyncJob`, `OrganizationOAuthConnection` models |
| `app/routes/saas_sync_api.py` | **CREATE** | **DONE** | SaaS tenant sync management API (7 endpoints) |
| `app/routes/sync_monitor_api.py` | **CREATE** | **DONE** | Admin cross-org sync monitor API (5 endpoints) |
| `app/core/security.py` | **MODIFY** | **DONE** | Added `get_current_admin_user` dependency |
| `app/main.py` | **MODIFY** | **DONE** | Registered `saas_sync_api` + `sync_monitor_api` routers |
| `Front_End_UI/.../pages/saas/SaaSSyncDashboard.tsx` | **CREATE** | **DONE** | SaaS tenant sync dashboard |
| `Front_End_UI/.../pages/AdminSyncDashboard.tsx` | **CREATE** | **DONE** | Admin cross-org sync monitor dashboard |
| `Front_End_UI/.../pages/SyncMonitor.tsx` | **CREATE** | **DONE** | Simplified admin sync monitor |
| `Front_End_UI/.../pages/saas/SaaSDashboard.tsx` | **MODIFY** | **DONE** | Added "Data Sync" module card |
| `Front_End_UI/.../pages/Home.tsx` | **MODIFY** | **DONE** | Added "Sync Monitor" admin module card |
| `Front_End_UI/.../App.tsx` | **MODIFY** | **DONE** | Routes: `/saas/sync` + `/sync-monitor` |
| `Front_End_UI/.../services/saasApi.ts` | **MODIFY** | **DONE** | 7 sync API methods + TypeScript interfaces |
| `Front_End_UI/.../services/analyticsApi.ts` | **MODIFY** | **DONE** | 5 admin sync monitor API methods + TypeScript interfaces |
| `app/routes/saas_api.py` | — | N/A | Google Ads + GA4 OAuth stubs remain 501 (CPTS owns these) |
| `app/workers/celery_app.py` | **MODIFY** | **DONE** | Added 2 connection health Beat tasks + include path |
| `app/workers/connection_health_tasks.py` | **CREATE** | **DONE** | `check_all_connections` (6h) + `notify_failing_connections` (daily 9AM) |

### CPTS Backend — COMPLETE

**All application code changes implemented.** See Phase 4 (sections 4.1-4.10) for details of what was done.

**Infrastructure (Terraform `terraform/main.tf`) — future scaling (not yet needed):**

| Change | When | Details |
|--------|------|---------|
| Worker pool/concurrency | At ~5 tenants | Change `--pool=solo --concurrency=1` → `--pool=prefork --concurrency=4` |
| Queue routing | At ~5 tenants | Add `-Q daily,backfill` to worker command |
| Second worker service | At 20 tenants | Add ECS service `clarion-celery-worker-backfill` with `-Q backfill` |

### Meta Ads Pipeline — COMPLETE

All application and infrastructure changes have been implemented and deployed. See Phase 5 above.

---

## Implementation Order

| Priority | Phase | Codebase | Status | Completed |
|----------|-------|----------|--------|-----------|
| ~~**1**~~ | ~~Phase 1: `data_sync_jobs` table~~ | ~~ClarionLabs.ai~~ | **DONE** | 2026-02-16 |
| ~~**2**~~ | ~~Phase 4: CPTS integration (sections 4.1-4.10)~~ | ~~CPTS Backend~~ | **DONE** | 2026-02-17 |
| ~~**3**~~ | ~~Phase 5: Meta Pipeline multi-tenant~~ | ~~Meta Pipeline~~ | **DONE** | 2026-02-17 |
| ~~**4**~~ | ~~Phase 2: Google Ads + GA4 OAuth~~ | ~~ClarionLabs.ai~~ | **N/A** | CPTS owns these |
| ~~**5**~~ | ~~Phase 3: Backfill trigger mechanism~~ | ~~CPTS Backend~~ | **DONE** | In Phase 4.6 |
| ~~**6**~~ | ~~Phase 6: Sync status dashboard~~ | ~~ClarionLabs.ai~~ | **DONE** | 2026-02-17 |
| ~~**7**~~ | ~~Phase 7: Connection health monitoring~~ | ~~ClarionLabs.ai~~ | **DONE** | 2026-02-17 |

**Status: ALL 7 PHASES COMPLETE.** All three backend codebases are multi-tenant ready. SaaS tenant and admin sync dashboards are built with rich health status displays. Automated Celery Beat health check tasks run every 6 hours + daily summary notifications. Connection health APIs expose stale/warning/failing/healthy breakdown for both admin and tenant views.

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
