# External Celery Workers

> **CRITICAL**: These workers live in separate codebases. Do NOT recreate any of this
> functionality in ClarionLabs.ai. All three codebases share the same Postgres database.

---

## Meta Ads Pipeline (`meta-ads-pipeline` repo)

**Infrastructure**: ECS Fargate on `clearpath-prod` cluster. Worker (512 CPU / 2048 MB), Beat (256 CPU / 512 MB). ECR: `meta-ads-pipeline/worker`. Redis DB 2.

### Queues & Worker Configuration

5 queues, single worker pool (4 concurrent workers):

| Queue       | Purpose                                                        |
|-------------|----------------------------------------------------------------|
| `structure` | Campaigns, ad sets, ads, creatives                             |
| `insights`  | Daily performance metrics                                      |
| `media`     | Image/video downloads                                          |
| `backfill`  | Historical insights (isolated so daily sync is never blocked)  |
| `celery`    | Default / orchestration tasks                                  |

### Beat Scheduled Tasks

| Task                              | Schedule        | What it does                                                                 |
|-----------------------------------|-----------------|------------------------------------------------------------------------------|
| `discover_ad_accounts`            | Daily 1 AM      | Finds new accounts; creates 3-year backfill jobs                             |
| `daily_sync_orchestrator`         | Daily 2 AM      | Main daily sync for all accounts                                             |
| `weekly_full_refresh`             | Sundays 3 AM    | Re-syncs structure only (no insights)                                        |
| `process_pending_media_downloads` | Every 30 min    | Queues pending image/video downloads                                         |
| `process_pending_backfills`       | Every 5 min     | Claims & dispatches up to 10 backfill jobs (fair-share across orgs)          |
| `auto_retry_failed_backfills`     | Every 30 min    | Resets failed jobs to pending if retries remain (skips token errors)          |
| `publish_queue_depth_metric`      | Every 60 sec    | Publishes total queue depth to CloudWatch for ECS auto-scaling               |
| `publish_health_metrics`          | Every 5 min     | Publishes FailedBackfillJobs + DisconnectedOrgs to CloudWatch alarms         |
| `check_token_expiry`              | Daily midnight   | Checks each OAuth token via Meta `/debug_token`; warns if <7 days remaining |

### Per-Account Sync Chain

Both daily sync and backfill run the same ordered chain per account:

```
sync_campaigns
  → sync_ad_sets
  → sync_creatives
  → sync_ads
  → sync_images_metadata
  → sync_videos_metadata
  → sync_daily_insights        (skipped in weekly_full_refresh)
  → sync_demographic_insights  (skipped in weekly_full_refresh)
```

All steps use `ON CONFLICT DO UPDATE` (safe to re-run).

### Internal Org (Single-Tenant) vs External Orgs (Multi-Tenant)

| Behavior              | Internal Org                          | External Orgs (OAuth)                                          |
|-----------------------|---------------------------------------|----------------------------------------------------------------|
| Token source          | `META_ACCESS_TOKEN` env var           | Per-org encrypted OAuth token from DB                          |
| Account discovery     | `meta_ads_accounts` table             | `organization_meta_ads_accounts` table                         |
| New account handling  | Creates `data_sync_jobs` backfill     | Creates `data_sync_jobs` backfill                              |
| Daily sync            | Runs alongside OAuth path             | Runs from `get_active_org_accounts()`                          |
| Token expiry          | Never (system user token)             | Checked daily; marks `is_connected=false` on TokenExpiredError |
| Backfill window       | 37 × 30 = 1,110 days (~3 years)      | Same                                                           |

### Historical Backfill Flow

1. `process_pending_backfills` claims a job
2. Resolves org token (OAuth → env var fallback for internal)
3. Runs structure sync chain (campaigns → ads → media metadata)
4. `backfill_insights` splits date range into monthly chunks
5. Chunks dispatched as Celery chord — all run in parallel on `backfill` queue
6. Chord callback `complete_backfill_job` marks `data_sync_jobs` as completed and sets `historical_sync_status = 'completed'` on `organization_meta_ads_accounts`

Media downloads land in `download_status = 'pending'` and get picked up by `process_pending_media_downloads` every 30 minutes (not part of backfill chain).

### Error Handling

- Structure/insights tasks: max 3 retries, 60s delay
- Media downloads: max 5 retries, 30s delay
- `TokenExpiredError`: no retry — marks org as disconnected immediately, notifies via CloudWatch
- Failed backfill jobs: auto-retried every 30 min up to `max_retries`, unless error is token-related

---

## CPTS Backend (`cpts-backend` repo)

**Infrastructure**: ECS Fargate on `clearpath-prod` cluster. Worker concurrency is 1 (solo pool — tasks execute sequentially). Redis DB 0 (shared with ClarionLabs prod).

**Platforms owned**: Google Ads, GA4, Salesforce, CTM (Call Tracking Metrics).

### 1. Discovery Tasks

| Task | Schedule | What it does |
|------|----------|--------------|
| `saas.periodic_account_discovery` | Daily 1 AM | External orgs only. Dispatches per-org Google Ads + GA4 discovery tasks |
| `saas.discover_org_customers` | On-demand | Queries MCC for Google Ads customer accounts; creates 730-day backfill jobs |
| `saas.discover_org_ga4_properties` | On-demand | Discovers GA4 properties via OAuth; creates 425-day backfill jobs |
| `saas.full_org_discovery` | On-demand | Dispatches both Google Ads + GA4 discovery in parallel for one org |
| `saas.salesforce_initial_setup` | On OAuth callback | Discovers SF objects/fields, auto-maps them, creates 730-day backfill |
| `data_integration.customer_discovery` | Every 6 hrs at :30 | Internal org only. Legacy multi-source discovery (Google Ads MCC, DB, GA4, env) |

**Note**: Internal org Google Ads/GA4 discovery runs inline at the top of daily dispatchers, not as separate tasks.

### 2. Fan-Out Dispatchers

These create `DataSyncJob` rows. The backfill poller picks them up.

| Task | Schedule | Scope |
|------|----------|-------|
| `saas.daily_google_ads_dispatcher` | 6 AM daily + 2 PM weekdays | All orgs. Runs internal discovery inline, then creates one job per customer account |
| `saas.daily_ga4_dispatcher` | 2:30 AM daily | All orgs. Runs internal discovery inline, then creates one job per property |
| `saas.daily_ctm_dispatcher` | 4 AM daily | All orgs (external OAuth + internal env vars) |
| `saas.ctm_incremental_dispatcher` | Every 15 min, 6 AM–7 PM | All orgs. Near-real-time call capture during business hours |
| `saas.daily_salesforce_dispatcher` | 3 AM daily | All orgs (external OAuth + internal env vars) |

All dispatchers have duplicate guards (skip if pending/running job exists for same account+date). Google Ads dispatcher also skips accounts with 5+ consecutive failed daily_sync jobs.

### 3. Backfill Poller & Executor

**`saas.process_pending_backfills`** — every 5 minutes

Central job processing engine:
1. Resets failed jobs with remaining retries back to `pending`
2. Resets stuck jobs (dispatched/running >15 min) back to `pending`
3. Queries `DataSyncJob` rows where `worker_codebase='cpts'` and `status='pending'`
4. Dispatches each as `saas.execute_backfill_job`

**`saas.execute_backfill_job`** routes to the appropriate platform service:

| Platform | Service | Data Types |
|----------|---------|------------|
| `google_ads` | `SaaSAdGroupPerformancePullService.run_full_data_pull()` | 10 types: campaigns, ad groups, ads, geo, search terms, audiences, conversion actions, keywords, change events, change status |
| `ga4` | `SaaSGA4DataPullService.run_full_data_pull()` | GA4 reporting data for all active properties |
| `ctm` | `SaasCTMDataPullService.pull_calls()` | Call records with caller info, duration, source, tracking data |
| `salesforce` | `SaaSSalesforceDataPullService.run_full_data_pull()` | All sync-enabled SF objects (Leads, Contacts, Opportunities, etc.) |

**Error handling**: Job-level retries via `DataSyncJob.retry_count` vs `max_retries` (default 3). Failed jobs with retries remaining are reset to pending by the poller. Token/auth errors are not retried.

### 4. Legacy Internal-Org Tasks (`task_manager.py`)

These predate the SaaS architecture and only serve the internal org:

| Task | Schedule | What it does |
|------|----------|--------------|
| `data_integration.full_pull` | 6 AM daily + 2 PM weekdays | Monolithic Google Ads + Salesforce + CTM pull (3-day window) |
| `daily_ga4_extraction_task` | 2 AM daily | Legacy GA4 pipeline: auto-discovers properties, extracts yesterday's data |
| `data_integration.sync_search_term_performance` | 4 AM daily | Dedicated search term sync: discovers MCC accounts, fetches 7 days |
| `data_integration.ctm_call_sync` | DISABLED | Replaced by `saas.ctm_incremental_dispatcher` |

### 5. Org-Level Full Sync

| Task | Schedule | What it does |
|------|----------|--------------|
| `saas.sync_org_data` | On-demand | All-in-one sync for one org: Google Ads → GA4 → CTM → Salesforce → Cross-Enrichment → ClickView Resolution |
| `saas.daily_org_sync` | 7 AM daily | Dispatches `sync_org_data` for every org with at least one connected OAuth service |

**Cross-Enrichment**: `CrossEnrichmentService.enrich_crm_leads()` matches CTM calls to CRM leads via gclid. `resolve_campaign_ids()` resolves gclid → campaign_id via Google Ads ClickView API.

### 6. Maintenance Tasks

| Task | Schedule | What it does |
|------|----------|--------------|
| `saas.refresh_org_tokens` | Every 6 hours | Refreshes Google Ads + GA4 OAuth tokens (Salesforce uses JWT, no refresh needed) |
| `saas.cleanup_inactive_connections` | Sundays 3 AM | Flags `OrganizationOAuthConnection` rows not updated in 30+ days |

### 7. Audit Log Archiving

| Task | Schedule | What it does |
|------|----------|--------------|
| `archive_old_audit_logs` | 1st of month, 2 AM | Archives audit logs older than 2 years to archive table |
| `delete_old_archived_audit_logs` | 1st of month, 3 AM | Permanently deletes archived logs older than 7 years |
| `audit_log_retention_report` | Mondays 9 AM | Generates retention stats, warns if logs need archiving |

### 8. Infrastructure

| Task | Schedule | What it does |
|------|----------|--------------|
| `saas.publish_queue_depth_metric` | Every 60 sec | Publishes queue depth to CloudWatch (`CPTS/CeleryQueue/CeleryQueueDepth`). Drives ECS auto-scaling (target: 5 tasks/instance, max 3) |
| `data_integration.health_check` | Every 6 hours | Basic health status with available task list |

### Daily Timeline (Mountain Time)

| Time | Task | Scope |
|------|------|-------|
| 1:00 AM | `periodic_account_discovery` | External orgs — Google Ads + GA4 discovery |
| 2:00 AM | `daily_ga4_extraction_task` | Internal org — legacy GA4 pipeline |
| 2:30 AM | `daily_ga4_dispatcher` | All orgs — GA4 sync jobs |
| 3:00 AM | `daily_salesforce_dispatcher` | All orgs — Salesforce sync jobs |
| 4:00 AM | `daily_ctm_dispatcher` | All orgs — CTM daily sync jobs |
| 4:00 AM | `sync_search_term_performance` | Internal org — dedicated search term sync |
| 6:00 AM | `daily_google_ads_dispatcher` | All orgs — Google Ads sync jobs |
| 6:00 AM | `full_pull` | Internal org — legacy monolithic integration |
| 6 AM–7 PM | `ctm_incremental_dispatcher` | All orgs — every 15 min CTM incremental |
| 7:00 AM | `daily_org_sync` | All orgs — dispatches full sync per org |
| 2:00 PM | `daily_google_ads_dispatcher` (weekdays) | All orgs — afternoon Google Ads refresh |
| 2:00 PM | `full_pull` (weekdays) | Internal org — afternoon legacy pull |
| Every 5 min | `process_pending_backfills` | All orgs — picks up and executes DataSyncJobs |
| Every 60s | `publish_queue_depth_metric` | Infrastructure — CloudWatch auto-scaling |
| Every 6 hrs | `refresh_org_tokens` | All orgs — keep OAuth tokens warm |

### Meta Ads Pipeline — `meta_ads_change_events` writer

| Field | Value |
|---|---|
| **Repo** | `Meta-ads-pipeline` (separate codebase, `/Users/krod/ClearPath/Meta-ads-pipeline/`) |
| **What it writes** | `meta_ads_change_events` — Meta's Activity Log / Change History events surfaced by the `/act_<id>/activities` Graph edge |
| **When** | Hourly Celery beat task in the pipeline repo. Initial backfill per account is the full 180-day Meta retention window |
| **Source API** | `GET /act_<account_id>/activities?fields=event_type,event_time,object_id,object_name,object_type,actor_id,actor_name,extra_data,translated_event_type` |
| **Watermark** | `organization_meta_ads_accounts.last_change_events_synced_at` (this repo owns the column; pipeline reads + writes it) |
| **Idempotency** | `INSERT ... ON CONFLICT (organization_id, dedup_hash) DO NOTHING` — `dedup_hash` is SHA-256(event_time, event_type, object_id, actor_id, extra_data) |
| **Auth** | Pipeline reads + decrypts `organization_meta_ads_accounts.access_token` (per-account Meta OAuth long-lived token) |
| **Object types** | `ACCOUNT`, `CAMPAIGN_GROUP` (= UI "campaign"), `CAMPAIGN` (= UI "ad set"), `ADGROUP` (= UI "ad"). Legacy naming — translated at the API boundary in `app/services/meta_change_event_renderer.py` |

**Observers in THIS repo** (read-only against the table — never write to Meta):

- `app/routes/meta_change_events_api.py` — `/meta/dashboard/changes*` endpoints (feed, summary, health, context, impact, ranked, actors, pulse/campaigns, sessions, creative-diff) powering the Changes tab + chart marker overlay + impact attribution
- `app/workers/meta_change_events_health_tasks.py` — hourly check that `max(synced_at)` is fresh per org; admin notification when the writer goes silent past the 6-hour stale threshold
- `app/workers/meta_change_events_proactive_tasks.py` — Monday weekly digest + daily smart alerts (Tier 8). Notifications only
- `app/llm/fetchers/meta_change_event_fetcher.py` — pulls events into the AI Analyst's data blob + injects a rendered prompt section when the query intent matches `change_history`

**Operational notes**:
- The writer (pipeline repo) and observers (this repo) communicate purely through the schema. No webhook, no message bus.
- If the writer is offline, this repo keeps rendering the data it already has; the Changes tab surfaces a "Pipeline is stale" banner via `/health` once `max(synced_at)` exceeds 6 hours.
- Per CLAUDE.md: do NOT add data-sync workers to this repo. Anything that calls `graph.facebook.com` lives in the Meta Ads Pipeline.

### Internal vs External Org Summary

| Capability | Internal Org | External Orgs |
|------------|-------------|---------------|
| Google Ads auth | Env vars (MCC) | OAuth per org |
| Google Ads discovery | Inline in dispatcher | `periodic_account_discovery` → `discover_org_customers` |
| GA4 auth | Env vars | OAuth per org |
| GA4 discovery | Inline in dispatcher + legacy task | `periodic_account_discovery` → `discover_org_ga4_properties` |
| CTM auth | Env vars (Basic Auth) | OAuth per org |
| Salesforce auth | Env vars (JWT) | OAuth per org |
| Salesforce discovery | None | `salesforce_initial_setup` on OAuth callback |
| Cross-enrichment | Via `daily_org_sync` | Via `daily_org_sync` |
| Search term sync | Dedicated legacy task (4 AM) | Included in 10-type Google Ads pull |
| Historical backfill | Auto on discovery | Auto on discovery |
