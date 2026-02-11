# Multi-Tenant Database Architecture Plan for Clarion

## Decision Summary

**Recommendation: Merge into a single database with proper multi-tenant model + Row Level Security (RLS)**

This provides the best balance of strict data isolation, operational simplicity, and HIPAA compliance for your expected scale of 1-10 tenants. Importantly, this architecture supports your existing [MULTI_TENANT_LEARNING_PLAN.md](MULTI_TENANT_LEARNING_PLAN.md) which requires:
- **Tenant-scoped data** (each company's proprietary marketing data)
- **Shared global learnings** (aggregated insights across all accounts)
- **Industry-level learnings** (cross-tenant patterns within the same vertical)

---

## Implementation Progress

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 1 | Create Organization Model | **COMPLETE** |
| Phase 2 | Add organization_id to Existing Tables | **COMPLETE** |
| Phase 3 | Data Migration (backfill organization_ids) | **COMPLETE** |
| Phase 4 | Enable Row Level Security | **COMPLETE** |
| Phase 5 | Update Application Layer (tenant filtering) | **COMPLETE** |
| Phase 6 | Database Consolidation (single DB) | **COMPLETE** |
| Phase 7 | Server Defaults (migration 038) | **COMPLETE** |
| Phase 8 | SaaS→Organization Consolidation (039-041) | **COMPLETE** |
| Phase 9 | Audit Log Wiring | **COMPLETE** |
| Phase 10 | Meta Leads org_id Fix | **COMPLETE** |
| Phase 11 | Legacy Permission Field Deprecation | **COMPLETE** |
| Production Deployment | Migrations 032-043 run on production DB | **COMPLETE** |

### What's Been Done

- **Alembic migrations 032-042** created and deployed:
  - `032` — Consolidate `clearpath_app_db` tables into `clarion_postgres`
  - `033` — Organization models (`organizations`, `organization_members`, audit_log, etc.)
  - `034` — Align schema after consolidation
  - `035` — Add `organization_id` column to all tenant-scoped tables
  - `036` — Backfill `organization_id` values across all rows
  - `037` — Enforce NOT NULL on `organization_id` columns
  - `038` — Add server defaults (`DEFAULT '00000000-0000-4000-a000-000000000001'`) on all org_id columns
  - `039` — Dropped 10 empty deprecated tables (`change_events`, `dialer_accounts`, `meta_leads`, etc.)
  - `040` — SaaS→Organization consolidation: added billing/subscription columns to `organizations`, created `organization_oauth_connections` + `organization_billing_events`
  - `041` — Migrated data: `saas_users` → `users`+`organizations`+`organization_members`, `saas_oauth_connections` → `organization_oauth_connections`, `saas_billing_events` → `organization_billing_events`
  - `042` — PostgreSQL Row Level Security: `app_user` role + tenant_isolation policy on all 83 tenant-scoped tables
  - `043` — Dropped legacy `allowed_campaign_ids` and `allowed_customer_ids` columns from `users` table
- **Application-layer tenant filtering** across 60+ route files, 16 workers, 7 services
- **TenantContext middleware** (`app/core/tenant.py`) resolves org from user membership
- **Database-enforced RLS** — `SET ROLE app_user` + `SET app.current_org_id` activates RLS per request; `RESET ROLE` in finally block returns to postgres superuser
- **HIPAA audit logging** — `audit_service.py` writes to `audit_log` table atomically with data mutations; wired into all mutation endpoints: BEN patients/policies, eligibility checks, CRM leads, auto-dialer (decisions, block/unblock, reset, admin assign/unassign), meta leads (webhook, sync, bulk-sync, SF backfill), messaging (DMs, shares, rooms), message templates, manual actions, and conversations
- **Meta Leads org_id fix** — all 3 endpoints (`receive_webhook`, `sync_leads_from_form`, `bulk_sync_all_leads`) now stamp `organization_id`, scope duplicate checks, and pass org_id to `send_welcome_message` and `ensure_facility_exists`
- **SaaS→Organization merge** — `saas_users` and `saas_billing_events` migrated to unified org model; Stripe service uses Organization directly
- **21 cross-tenant isolation tests** passing (conversation, notification, template, token, security event isolation)
- **Database consolidation** validated — app runs on single `clarion_postgres` DB (no `clearpath_app_db` needed)
- **Production backups** created on EC2 at `/home/ubuntu/db-backups/`
- **`config.py` SSL fix** — `_sslmode` now hostname-based (localhost=disable, RDS=require)

### What's Remaining

- **Audit wiring complete** — all mutation endpoints now have audit logging

### Deferred (Separate Initiative)

- **Tiered learning system** — Add global/industry/account learning tiers to `search_term_learnings` and `ml_change_learnings`. Not a blocker for multi-tenant — learning tasks already use `get_unscoped_session()` which bypasses RLS. See [TIERED_LEARNING_SYSTEM_PLAN.md](TIERED_LEARNING_SYSTEM_PLAN.md) for full plan.

---

## Why Single Database?

| Factor | Current (Two DBs) | Single DB + RLS | DB per Tenant |
|--------|-------------------|-----------------|---------------|
| Strict Isolation | Manual filtering only | Strong (RLS enforced) | Maximum (physical) |
| Operational Load | Medium | Low | High |
| Foreign Key Integrity | Not possible | Full support | N/A |
| HIPAA Compliance | Harder to audit | Unified audit log | Easiest |
| Tenant Data Deletion | Complex (2 DBs) | Simple (CASCADE) | Simple |
| Scale Fit (1-10) | OK | Ideal | Overkill |
| Cross-tenant Learnings | Complex | Easy (RLS bypass for aggregates) | Very Complex |

**Key reasons for merging:**
1. Both databases are already on the same RDS instance
2. RLS provides database-enforced isolation (not just application-level filtering)
3. Proper foreign keys enable CASCADE DELETE for GDPR/HIPAA compliance
4. Single audit log simplifies compliance reporting
5. Your current `allowed_campaign_ids` pattern can be replaced with proper Organization membership
6. **Supports learning system**: Single database makes cross-tenant aggregation (global/industry learnings) simpler

---

## Current State (Production)

- **clarion_postgres**: Single consolidated database — all tables (marketing + app) with `organization_id` NOT NULL + server default on every tenant-scoped table
- **clearpath_app_db**: No longer used — all data consolidated into `clarion_postgres`
- **Migrations**: 032-038 deployed to production
- **Multi-tenancy**: `TenantContext` middleware resolves org from `saas_organization_members`, every query filtered by `organization_id`
- **Isolation**: Application-layer filtering via `TenantContext` (RLS not yet enabled)
- **Server defaults**: All `organization_id` columns have `DEFAULT '00000000-0000-4000-a000-000000000001'` — safety net for workers/webhooks that omit org_id
- **Learning System (Phase 1 complete)**: 140 global patterns in `search_term_learnings` table

---

## Alignment with Existing Multi-Tenant Learning Plan

Your existing [MULTI_TENANT_LEARNING_PLAN.md](MULTI_TENANT_LEARNING_PLAN.md) outlines:

| Phase | Description | Status | DB Architecture Dependency |
|-------|-------------|--------|---------------------------|
| Phase 1 | Global Learnings | Done | No tenant isolation needed |
| Phase 2 | Account-Level Segmentation | Planned | Needs `organization_id` on data tables |
| Phase 3 | Industry Segmentation | Planned | Needs `industry` field on Organizations |
| Phase 4 | Multi-Tenant User System | **Done (app layer)** | **Foundation now in place** |
| Phase 5 | Frontend Dashboard | Planned | Depends on Phase 4 |

**This database plan provides the foundation for Phases 2-5** by establishing:
- Organization entity for tenant isolation
- Proper `organization_id` foreign keys (replaces `customer_id` as tenant key)
- Industry field on Organization (enables industry-tier learnings)
- Google Ads account connections per organization (not per user)

---

## Implementation Plan

### Phase 1: Create Organization Model — COMPLETE

New tables created via migrations 032-033:

- `saas_organizations` — Core tenant entity (id, name, slug, industry, NPI, settings, status)
- `saas_organization_members` — User-to-org membership (user_id, organization_id, role, status)

**Actual table names** use `saas_` prefix (differs from original plan's unprefixed names). Models defined in `app/models/saas_models.py`.

**Migration files:**
- `032_add_saas_organization_tables.py`
- `033_add_user_org_membership.py` (creates default org, links all existing users)

### Phase 2: Add organization_id to Existing Tables — COMPLETE

`organization_id` (VARCHAR, NOT NULL) added to all tenant-scoped tables via migration 035, enforced NOT NULL via migration 037.

**Tables with organization_id:**
- Marketing: campaign_performance, keyword_performance, search_term_performance, ad_group_performance, ads_performance, call_level_data, crm_enhancement, meta_ads_*, power_dialer_leads, ben_patients, ben_eligibility_checks
- App: conversations, messages, notifications, outbound_calls, message_templates, token_usage, security_events, prospector_*, facility_services, and all others
- Learning: search_term_learnings

**Migration files:**
- `035_add_organization_id_to_all_tables.py`
- `037_enforce_organization_id_not_null.py`

### Phase 3: Data Migration — COMPLETE

Migration 036 backfills `organization_id` on all historical data:
1. Identifies the default organization from `saas_organizations`
2. Sets `organization_id` on every row in every tenant-scoped table
3. Verified: 0 NULL values remaining across all tables

**Migration file:**
- `036_backfill_organization_ids.py`

### Phase 4: Enable Row Level Security — COMPLETE

**Migration:** `042_enable_row_level_security.py`

**Approach: SET ROLE (single engine, no new connection strings)**

Instead of creating a separate database engine for `app_user`, the implementation uses `SET ROLE app_user` within the existing postgres connection:
- Single connection pool (no dual-engine complexity)
- No new `APP_USER_DB_PASSWORD` environment variable
- `SET ROLE` makes the session subject to RLS policies
- `RESET ROLE` returns to postgres superuser (bypasses RLS)

**What migration 042 creates:**

```sql
-- 1. Create app_user role (NOLOGIN — assumed via SET ROLE, not direct login)
CREATE ROLE app_user NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;

-- 2. Enable RLS + create policy on all 83 tenant-scoped tables
ALTER TABLE power_dialer_leads ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON power_dialer_leads
    USING (organization_id = current_setting('app.current_org_id', true))
    WITH CHECK (organization_id = current_setting('app.current_org_id', true));
-- ... repeated for all 83 tables
```

`current_setting('app.current_org_id', true)` returns NULL if not set → queries return 0 rows (deny by default).

**Application integration (`app/db/session.py` + `app/core/tenant.py`):**

```python
# session.py — activate_rls() called by TenantContext on the request's db session
def activate_rls(db, org_id: str) -> bool:
    if _check_rls_available(db):
        db.execute(text("SET ROLE app_user"))
        db.execute(text(f"SET app.current_org_id = '{org_id}'"))
        return True
    return False

# get_db() — RESET ROLE always called in finally
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            db.execute(text("RESET ROLE"))
        except Exception:
            pass
        db.rollback()
        db.close()

# tenant.py — activates RLS after resolving org
async def get_tenant_context(...) -> TenantContext:
    # ... resolve org ...
    _current_org_id.set(org.id)
    activate_rls(db, org.id)
    return TenantContext(...)
```

**RLS bypass paths (intentional):**
- **Alembic migrations** — run as postgres superuser → bypass RLS
- **`get_unscoped_session()`** — no SET ROLE → bypass RLS (ML workers, analytics)
- **Unauthenticated webhooks** — no TenantContext → no SET ROLE → bypass RLS (use `org_resolver` + explicit org_id filtering)
- **Graceful fallback** — if `app_user` role doesn't exist (migration not run), `_check_rls_available()` returns False and skips SET ROLE

**Learning System:** Cross-tenant learning aggregation uses `get_unscoped_session()` which runs as postgres superuser and bypasses RLS. No separate `app_learning_service` role needed.

### Phase 5: Update Application Layer — COMPLETE

**Tenant middleware (`app/core/tenant.py`):**
- `TenantContext` class resolves organization from authenticated user's membership
- `get_tenant_context` FastAPI dependency injected into all route endpoints
- Supports `X-Organization-Id` header for multi-org users

**Database session helpers (`app/db/session.py`):**
- `get_org_scoped_session()` — returns session + org_id for filtered queries
- `get_unscoped_session()` — for cross-tenant operations (learning aggregation)
- `apply_org_filter()` — helper to add org filter to any SQLAlchemy query

**Application-layer coverage:**
- 60+ route files — all queries filter by `ctx.org_id`, all creates stamp `organization_id`
- 16 worker files — all Celery tasks propagate `organization_id`
- 7 service files — all service methods accept and use `organization_id`
- SecurityService — all 8 methods scoped to organization

**Cross-tenant isolation tests (21 passing):**
- TenantContext resolution (single/multi org, wrong org, inactive org)
- Conversation, notification, message template, token usage, security event isolation
- Cross-org ID access blocked (returns 404)
- Create operations stamp correct org_id

### Phase 6: Database Consolidation — COMPLETE

Migration 032 consolidates `clearpath_app_db` tables into `clarion_postgres`:
1. All tables from both databases now in single `clarion_postgres`
2. `config.py` updated to use single `DATABASE_URI` (no more `APP_DATABASE_URI`)
3. `session.py` uses single engine (no more `MarketingSessionLocal` / `AppSessionLocal` split)

**Migration file:**
- `032_consolidate_databases.py`

---

## Updates to Learning System

After database consolidation, update the learning extraction to use organization model:

**Current (Phase 1):**
```python
# Extracts global patterns only
extract_patterns(tier='global', customer_id=None)
```

**After this migration (enables Phase 2-3):**
```python
# Global patterns (aggregated across all orgs)
extract_patterns(tier='global')

# Industry patterns (aggregated by org.industry)
for industry in get_distinct_industries():
    extract_patterns(tier='industry', industry=industry)

# Account patterns (per organization)
for org in get_all_organizations():
    extract_patterns(tier='account', organization_id=org.id)
```

**Files to update:**
- `app/workers/search_term_learning_tasks.py` - Add organization_id parameter
- `app/ml/search_term_optimizer.py` - Query learnings by organization

---

## Migration Files (Actual)

```
alembic/versions/
  032_consolidate_databases.py             # Merge clearpath_app_db into clarion_postgres
  033_add_organization_models.py           # Create organizations, organization_members, audit_log, etc.
  034_align_schema_after_consolidation.py  # Fix column type mismatches between model/DB
  035_add_organization_id_to_all_tables.py # Add organization_id column (nullable)
  036_backfill_organization_ids.py         # Set organization_id on all rows
  037_enforce_organization_id_not_null.py  # Make organization_id NOT NULL
  038_add_org_id_server_defaults.py        # Add DEFAULT on all organization_id columns
  (future) xxx_enable_rls_policies.py      # RLS policies
```

---

## Critical Files

| File | Changes | Status |
|------|---------|--------|
| `app/models/saas_models.py` | SaaSOrganization, SaaSOrganizationMember models | Done |
| `app/models/sqlalchemy_models.py` | `organization_id` added to all models | Done |
| `app/core/tenant.py` | TenantContext middleware, get_tenant_context dependency | Done |
| `app/core/config.py` | Single DATABASE_URI, hostname-based SSL mode | Done |
| `app/db/session.py` | Single engine, org-scoped session helpers | Done |
| `app/services/security_service.py` | All 8 methods scoped to organization_id | Done |
| `app/routes/*` (60+ files) | All endpoints use TenantContext filtering | Done |
| `app/workers/*` (16 files) | All tasks propagate organization_id | Done |
| `app/services/*` (7 files) | All services accept organization_id | Done |
| `tests/test_tenant_isolation/` | 21 cross-tenant isolation tests | Done |

---

## Schema Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         TENANT HIERARCHY                            │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────┐
│  saas_organizations  │──────────────┬──────────────────────────────┐
│  (tenant root)       │              │                              │
│                      │              │                              │
│  - id (VARCHAR)      │              │                              │
│  - name              │              │                              │
│  - industry          │◄── For Phase 3 learnings                   │
│  - npi               │              │                              │
│  - status            │              │                              │
└────────┬─────────────┘              │                              │
         │                            │                              │
         │ 1:N                        │ 1:N                          │ 1:N
         ▼                            ▼                              ▼
┌──────────────────────────┐  ┌───────────────┐  ┌─────────────────────────┐
│ saas_organization_       │  │ All tenant-   │  │ campaign_performance,   │
│ members                  │  │ scoped tables │  │ power_dialer_leads,     │
│                          │  │ have          │  │ ben_patients,           │
│ - user_id ───────────────│  │ organization_ │  │ conversations,          │
│ - organization_id        │  │ id (NOT NULL) │  │ security_events, etc.   │
│ - role                   │  │               │  │                         │
│ - status                 │  │               │  │ - organization_id (FK)  │
└────────┬─────────────────┘  └───────────────┘  └─────────────────────────┘
         │ N:1
         ▼
┌─────────────────┐
│     users       │
│                 │
│ - id            │
│ - email         │
│ - role          │
└─────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                      LEARNING SYSTEM DATA                           │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────┐
│   search_term_learnings     │
│                             │
│ - pattern                   │
│ - learning_tier ◄─────────── 'global', 'industry', 'account'
│ - organization_id (FK) ◄─── NULL for global/industry tiers
│ - industry ◄──────────────── NULL for global/account tiers
│ - success_rate              │
│ - confidence                │
└─────────────────────────────┘
```

---

## HIPAA Compliance

The new architecture addresses HIPAA requirements:

1. **Access Control**: Application-layer TenantContext enforces tenant isolation (RLS planned as additional layer)
2. **Audit Controls**: `audit_log` table with `audit_service.py` — all mutation endpoints wired with `log_audit()` for create/update/delete tracking
3. **Integrity**: Foreign keys with CASCADE ensure complete tenant data deletion
4. **Person Authentication**: Organization membership validates user-to-tenant relationship

---

## Verification Plan

1. **Unit tests**: 21 cross-tenant isolation tests passing (attempt cross-tenant data access — blocked)
2. **RLS validation**: Pending (Phase 4) — query with wrong `app.current_org_id` should return 0 rows
3. **Audit logging**: COMPLETE — all mutation endpoints wired with `log_audit()` calls
4. **Data migration**: Verified on production — 0 NULL organization_ids, all users linked to org
5. **Performance**: Pending benchmark — queries with RLS vs application-layer filtering
6. **Learning system**: Pending — verify global learnings still aggregate correctly across orgs

---

## Production Deployment — COMPLETE

Migrations 032-038 have been deployed to the production `clarion_postgres` database on AWS RDS.

**Backups available at** `/home/ubuntu/db-backups/` on EC2:
- `clarion_postgres_pre_multitenant_20260210.dump` (254 MB)
- `clearpath_app_db_pre_multitenant_20260210.dump` (6.5 MB)

---

## Rollback Plan

If issues arise:
1. Restore from pre-migration backups on EC2 (`/home/ubuntu/db-backups/`)
2. Revert to previous Docker image (pre-merge code)
3. RLS policies can be disabled without data loss: `ALTER TABLE x DISABLE ROW LEVEL SECURITY`
4. Migration 043 downgrade restores `allowed_campaign_ids`/`allowed_customer_ids` if needed
