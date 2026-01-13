# Tenant Onboarding Automation Plan

**Created:** 2025-01-13
**Status:** PLANNED
**Depends on:** [MULTI_TENANT_DATABASE_ARCHITECTURE.md](MULTI_TENANT_DATABASE_ARCHITECTURE.md)

## Overview

This plan automates the onboarding of new tenants who need to connect their Google Ads and Meta Ads accounts. Currently, data sync is manual and single-tenant. This plan enables:

- Self-service OAuth connection flows
- Manual credential configuration (fallback)
- Automatic historical data pull (maximum available: ~3 years Google, ~37 months Meta)
- Automated daily incremental sync for all tenants

---

## Current State

| Aspect | Google Ads | Meta Ads |
|--------|------------|----------|
| **Authentication** | OAuth 2.0 refresh token (single account) | Static access token |
| **Credentials Storage** | Environment variables only | Environment variables only |
| **Historical Data Sync** | None - pre-populated manually | None - manual script only |
| **Automated Daily Refresh** | No Celery task exists | No Celery task exists |
| **Multi-account Support** | Single `GOOGLE_ADS_CUSTOMER_ID` | Single `META_ACCESS_TOKEN` |

**Key Finding**: No automated data sync tasks exist in Celery. Historical data was manually populated.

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
  │ OAuth Flow      │                                  │
  │ (Self-service)  │                                  │
  │ OR              │                                  │
  │ Manual Config   │                                  │
  └────────┬────────┘                                  │
           │                                           │
           ▼                                           │
  ┌─────────────────────────────────────────────────────────────────┐
  │              organization_*_connections tables                  │
  │  - Encrypted OAuth tokens                                       │
  │  - Sync status & progress                                       │
  │  - Connection metadata                                          │
  └────────┬────────────────────────────────────────────────────────┘
           │                                           │
           ▼                                           ▼
  ┌─────────────────┐                      ┌─────────────────┐
  │ HISTORICAL SYNC │                      │   DAILY SYNC    │
  │ (One-time)      │                      │   (Celery Beat) │
  │                 │                      │                 │
  │ • 3 years data  │     completes        │ • Yesterday's   │
  │ • Chunked by    │ ─────────────────────│   data only     │
  │   month         │                      │ • All active    │
  │ • Progress      │                      │   connections   │
  │   tracking      │                      │ • 5 AM daily    │
  └────────┬────────┘                      └────────┬────────┘
           │                                        │
           └────────────────────┬───────────────────┘
                                │
                                ▼
  ┌─────────────────────────────────────────────────────────────────┐
  │                    MARKETING DATABASE                           │
  │  campaign_performance, keyword_performance,                     │
  │  meta_ads_insights_daily, etc.                                  │
  │  (All tables have organization_id FK)                           │
  └─────────────────────────────────────────────────────────────────┘
```

---

## Implementation Plan

### Phase 1: Database Schema

#### New Tables

```sql
-- Ad Platform Connection Tables
CREATE TABLE organization_google_ads_connections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,

    -- Google Ads Account Info
    customer_id VARCHAR(20) NOT NULL,  -- Google Ads customer ID (no hyphens)
    customer_name VARCHAR(255),
    manager_customer_id VARCHAR(20),   -- MCC account ID if applicable

    -- OAuth Credentials (encrypted)
    refresh_token TEXT NOT NULL,
    access_token TEXT,
    token_expires_at TIMESTAMP WITH TIME ZONE,

    -- Connection Status
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    -- Values: pending, active, disconnected, error
    error_message TEXT,

    -- Sync Configuration
    sync_enabled BOOLEAN DEFAULT true,
    last_sync_at TIMESTAMP WITH TIME ZONE,
    last_sync_status VARCHAR(50),
    last_sync_error TEXT,

    -- Historical Sync Status
    historical_sync_status VARCHAR(50) DEFAULT 'pending',
    -- Values: pending, in_progress, completed, failed
    historical_sync_started_at TIMESTAMP WITH TIME ZONE,
    historical_sync_completed_at TIMESTAMP WITH TIME ZONE,
    historical_sync_progress JSONB,  -- {campaigns: 100, keywords: 45, ...}

    -- Metadata
    connected_by_user_id INTEGER REFERENCES users(id),
    connected_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    CONSTRAINT uq_org_google_customer UNIQUE(organization_id, customer_id)
);

CREATE TABLE organization_meta_ads_connections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,

    -- Meta Ads Account Info
    account_id VARCHAR(50) NOT NULL,
    account_name VARCHAR(255),
    business_id VARCHAR(50),

    -- OAuth Credentials (encrypted)
    access_token TEXT NOT NULL,
    token_expires_at TIMESTAMP WITH TIME ZONE,

    -- Connection Status
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    error_message TEXT,

    -- Sync Configuration
    sync_enabled BOOLEAN DEFAULT true,
    last_sync_at TIMESTAMP WITH TIME ZONE,
    last_sync_status VARCHAR(50),
    last_sync_error TEXT,

    -- Historical Sync Status
    historical_sync_status VARCHAR(50) DEFAULT 'pending',
    historical_sync_started_at TIMESTAMP WITH TIME ZONE,
    historical_sync_completed_at TIMESTAMP WITH TIME ZONE,
    historical_sync_progress JSONB,

    -- Metadata
    connected_by_user_id INTEGER REFERENCES users(id),
    connected_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    CONSTRAINT uq_org_meta_account UNIQUE(organization_id, account_id)
);

-- Sync Job Tracking
CREATE TABLE data_sync_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,

    -- Job Type
    platform VARCHAR(20) NOT NULL,      -- 'google_ads', 'meta_ads'
    job_type VARCHAR(50) NOT NULL,      -- 'historical_full', 'daily', 'manual'
    connection_id UUID NOT NULL,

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

### Phase 2: OAuth Connection Flows

#### Google Ads OAuth

**Endpoint**: `GET /api/v1/oauth/google-ads/authorize`
- Generate OAuth URL with encrypted state (contains organization_id)
- Scopes: `https://www.googleapis.com/auth/adwords`

**Endpoint**: `GET /api/v1/oauth/google-ads/callback`
- Exchange authorization code for refresh token
- Fetch accessible customer IDs via API
- Create connection record
- **Automatically trigger historical sync**

**Endpoint**: `POST /api/v1/oauth/google-ads/manual`
- Accept: developer_token, client_id, client_secret, refresh_token, customer_id
- Validate credentials before storing
- Trigger historical sync on success

#### Meta Ads OAuth

**Endpoint**: `GET /api/v1/oauth/meta-ads/authorize`
- Generate Facebook OAuth URL
- Scopes: `ads_read`, `ads_management`, `business_management`

**Endpoint**: `GET /api/v1/oauth/meta-ads/callback`
- Exchange short-lived token for long-lived (60 days)
- Fetch accessible ad accounts
- Create connection record
- **Automatically trigger historical sync**

#### Secure Credential Storage

New service: `app/services/credential_encryption_service.py`
- Uses Fernet symmetric encryption
- Key from `ENCRYPTION_KEY` environment variable
- Encrypt tokens before database storage
- Decrypt on API client initialization

### Phase 3: Historical Data Sync Tasks

#### Google Ads Historical Sync

**New file**: `app/workers/google_ads_sync_tasks.py`

```python
@celery_app.task(bind=True, max_retries=3)
def sync_google_ads_historical(self, connection_id: str, job_id: str):
    """
    Pull maximum historical data (~3 years).

    Chunking strategy:
    - Split into 30-day chunks
    - Sync each entity type per chunk
    - Track progress in data_sync_jobs table

    Data pulled:
    - campaign_performance (daily metrics)
    - keyword_performance (daily metrics)
    - search_term_performance (daily metrics)
    - ad_group_performance (daily metrics)
    - ads_performance (daily metrics)
    """
```

#### Meta Ads Historical Sync

**New file**: `app/workers/meta_ads_sync_tasks.py`

```python
@celery_app.task(bind=True, max_retries=3)
def sync_meta_ads_historical(self, connection_id: str, job_id: str):
    """
    Pull maximum historical data (~37 months).

    Data pulled:
    - meta_ads_accounts
    - meta_ads_campaigns
    - meta_ads_ad_sets (with targeting)
    - meta_ads_ads
    - meta_ads_creatives
    - meta_ads_images (download to S3)
    - meta_ads_insights_daily
    - meta_ads_insights_demographics
    """
```

#### Progress Tracking

Jobs update `data_sync_jobs.progress_details`:
```json
{
  "campaigns": {"total": 50, "processed": 25, "failed": 0},
  "keywords": {"total": 5000, "processed": 2500, "failed": 10},
  "current_phase": "keywords",
  "current_month": "2024-06",
  "estimated_completion": "2025-01-15T10:00:00Z"
}
```

### Phase 4: Automated Daily Sync

#### Celery Beat Schedule Updates

**Modify**: `app/workers/celery_app.py`

```python
celery_app.conf.beat_schedule.update({
    # Google Ads daily sync - 5 AM UTC
    'sync-google-ads-daily': {
        'task': 'app.workers.google_ads_sync_tasks.sync_all_google_ads_accounts',
        'schedule': crontab(hour=5, minute=0),
        'options': {'expires': 3600}
    },

    # Meta Ads daily sync - 6 AM UTC
    'sync-meta-ads-daily': {
        'task': 'app.workers.meta_ads_sync_tasks.sync_all_meta_ads_accounts',
        'schedule': crontab(hour=6, minute=0),
        'options': {'expires': 3600}
    },

    # Token refresh - every 6 hours
    'refresh-ad-platform-tokens': {
        'task': 'app.workers.oauth_tasks.refresh_expiring_tokens',
        'schedule': crontab(minute=0, hour='*/6'),
        'options': {'expires': 600}
    },
})
```

#### Daily Sync Logic

```python
@celery_app.task(bind=True)
def sync_all_google_ads_accounts(self):
    """
    Iterate all active connections and sync yesterday's data.

    Error isolation: Each org syncs independently.
    """
    connections = db.query(OrganizationGoogleAdsConnection)\
        .filter(status='active', sync_enabled=True)\
        .all()

    for conn in connections:
        try:
            sync_google_ads_incremental.delay(
                connection_id=str(conn.id),
                date=yesterday.isoformat()
            )
        except Exception as e:
            logger.error(f"Failed to queue sync for org {conn.organization_id}: {e}")
            # Continue to next org - don't fail all
```

### Phase 5: Rate Limiting & Error Handling

#### API Rate Limits

| Platform | Limit | Strategy |
|----------|-------|----------|
| Google Ads | 15,000 ops/day per dev token | Token bucket in Redis |
| Meta Ads | 200 calls/hour per access token | Rate limit with backoff |

**New service**: `app/services/api_rate_limiter.py`

#### Error Handling

```python
@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=300,  # 5 minutes
    retry_backoff=True,       # Exponential backoff
    retry_backoff_max=3600,   # Max 1 hour
    autoretry_for=(APIError, RateLimitError, ConnectionError)
)
def sync_task(self, ...):
    try:
        # Sync logic
    except RateLimitError as e:
        raise self.retry(countdown=e.retry_after or 300)
```

#### Alerting

After 3 consecutive failures, notify organization admins:
```python
if connection.consecutive_failures >= 3:
    NotificationService.send_urgent(
        org_id=connection.organization_id,
        title="Ad Account Sync Failing",
        message=f"Google Ads sync has failed 3 times."
    )
```

---

## Files to Create

| File | Purpose |
|------|---------|
| `app/routes/oauth_api.py` | OAuth flow endpoints (authorize, callback, manual) |
| `app/routes/integrations_api.py` | Connection management, sync status endpoints |
| `app/services/credential_encryption_service.py` | Token encryption/decryption |
| `app/services/onboarding_service.py` | Onboarding workflow orchestration |
| `app/services/api_rate_limiter.py` | Rate limiting for API calls |
| `app/workers/google_ads_sync_tasks.py` | Google Ads sync Celery tasks |
| `app/workers/meta_ads_sync_tasks.py` | Meta Ads sync Celery tasks |
| `app/workers/oauth_tasks.py` | Token refresh scheduled tasks |
| `app/integrations/google_ads_multi_tenant_client.py` | Multi-tenant Google Ads client |
| `app/integrations/meta_ads_client.py` | Meta Ads API client |

## Files to Modify

| File | Changes |
|------|---------|
| `app/workers/celery_app.py` | Add daily sync tasks to beat schedule |
| `app/models/sqlalchemy_models.py` | Add connection and sync job models |
| `app/core/config.py` | Add ENCRYPTION_KEY, OAuth client IDs |
| `app/main.py` | Register new routers |

## Alembic Migrations

```
alembic/versions/
  xxx_add_google_ads_connections.py
  xxx_add_meta_ads_connections.py
  xxx_add_data_sync_jobs.py
```

---

## API Endpoints

### OAuth Flow

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/oauth/google-ads/authorize` | Generate OAuth URL |
| GET | `/api/v1/oauth/google-ads/callback` | OAuth callback handler |
| POST | `/api/v1/oauth/google-ads/manual` | Manual credential config |
| GET | `/api/v1/oauth/meta-ads/authorize` | Generate OAuth URL |
| GET | `/api/v1/oauth/meta-ads/callback` | OAuth callback handler |
| POST | `/api/v1/oauth/meta-ads/manual` | Manual credential config |

### Connection Management

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/integrations/connections` | List all connections |
| GET | `/api/v1/integrations/connections/{id}/sync-status` | Get sync status |
| POST | `/api/v1/integrations/connections/{id}/trigger-sync` | Manual sync trigger |
| DELETE | `/api/v1/integrations/connections/{id}` | Disconnect account |

---

## Onboarding Workflow

```
1. Tenant clicks "Connect Google Ads" in UI
       │
       ▼
2. Backend generates OAuth URL with encrypted state
       │
       ▼
3. Tenant authorizes in Google/Facebook
       │
       ▼
4. Callback receives code, exchanges for tokens
       │
       ▼
5. System fetches accessible ad accounts
       │
       ▼
6. Connection record created with encrypted tokens
       │
       ▼
7. Historical sync job queued automatically
       │
       ▼
8. Notification sent: "Data sync started"
       │
       ▼
9. Historical sync runs (chunked by month)
       │
       ▼
10. On completion: Enable daily sync schedule
       │
       ▼
11. Notification sent: "Account ready to use"
```

---

## Verification Plan

1. **OAuth Flow Testing**
   - Connect test Google Ads account
   - Connect test Meta Ads account
   - Verify tokens stored encrypted

2. **Historical Sync Testing**
   - Verify data pulled for full date range
   - Check progress tracking updates correctly
   - Test resumability after failure

3. **Daily Sync Testing**
   - Verify Celery beat triggers at scheduled time
   - Check data for yesterday appears correctly
   - Test error isolation between orgs

4. **Multi-tenant Isolation**
   - Connect multiple org accounts
   - Verify each org only sees their data
   - Verify sync failure in one org doesn't affect others
