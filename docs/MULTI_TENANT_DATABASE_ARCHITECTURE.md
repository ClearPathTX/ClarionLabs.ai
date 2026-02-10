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
| Phase 3 | Data Migration (backfill organization_ids) | **COMPLETE** (validated on test clone) |
| Phase 4 | Enable Row Level Security | Not Started |
| Phase 5 | Update Application Layer (tenant filtering) | **COMPLETE** |
| Phase 6 | Database Consolidation (single DB) | **COMPLETE** (validated on test clone) |
| Production Deployment | Run migrations on production DB | Not Started |

### What's Been Done

- **Alembic migrations 032-037** created and validated against `clarion_postgres_test` (production clone):
  - `032` — SaaS organization tables (`saas_organizations`, `saas_organization_members`)
  - `033` — User org membership + default org creation
  - `034` — Consolidate `clearpath_app_db` tables into `clarion_postgres`
  - `035` — Add `organization_id` column to all tenant-scoped tables
  - `036` — Backfill `organization_id` values across all rows
  - `037` — Enforce NOT NULL on `organization_id` columns
- **Application-layer tenant filtering** across 60+ route files, 16 workers, 7 services
- **TenantContext middleware** (`app/core/tenant.py`) resolves org from user membership
- **21 cross-tenant isolation tests** passing (conversation, notification, template, token, security event isolation)
- **Database consolidation** validated — app runs on single `clarion_postgres` DB (no `clearpath_app_db` needed)
- **Production backups** created on EC2 at `/home/ubuntu/db-backups/`
- **`config.py` SSL fix** — `_sslmode` now hostname-based (localhost=disable, RDS=require)

### What's Remaining

- **RLS policies** (Phase 4) — not yet implemented; current isolation is application-layer via `TenantContext`
- **Audit log implementation** — table defined in schema but logging not wired up
- **Production deployment** — merge branch, clean alembic heads, run migrations on prod
- **Legacy field deprecation** — `allowed_campaign_ids`, `allowed_customer_ids` still on User model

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

## Current State (Post-Migration on Test Clone)

- **clarion_postgres_test**: All tables consolidated (marketing + app) with `organization_id` on every tenant-scoped table — NOT NULL enforced, backfill verified (0 NULLs)
- **clearpath_app_db_test**: No longer needed — confirmed app works without it
- **Multi-tenancy**: `TenantContext` middleware resolves org from `saas_organization_members`, every query filtered by `organization_id`
- **Isolation**: Application-layer filtering via `TenantContext` (RLS not yet enabled)
- **Learning System (Phase 1 complete)**: 140 global patterns in `search_term_learnings` table

### Production State (Unchanged)

- **clarion_postgres**: Marketing data (Google Ads, Meta, CRM, B.E.N., power dialer leads)
- **clearpath_app_db**: App data (users, conversations, notifications, outbound calls)
- **Multi-tenancy**: Still JSONB arrays on User (`allowed_campaign_ids`, `allowed_customer_ids`)
- Migrations 032-037 have NOT been run on production yet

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

### Phase 3: Data Migration — COMPLETE (on test clone)

Migration 036 backfills `organization_id` on all historical data:
1. Identifies the default organization from `saas_organizations`
2. Sets `organization_id` on every row in every tenant-scoped table
3. Verified: 0 NULL values remaining across all tables

**Migration file:**
- `036_backfill_organization_ids.py`

### Phase 4: Enable Row Level Security — NOT STARTED

```sql
-- Enable RLS on tenant tables
ALTER TABLE campaign_performance ENABLE ROW LEVEL SECURITY;
ALTER TABLE search_term_performance ENABLE ROW LEVEL SECURITY;
ALTER TABLE power_dialer_leads ENABLE ROW LEVEL SECURITY;
ALTER TABLE ben_patients ENABLE ROW LEVEL SECURITY;

-- Tenant isolation policy (normal users see only their org's data)
CREATE POLICY tenant_isolation ON campaign_performance
    FOR ALL
    TO app_user
    USING (
        organization_id = current_setting('app.current_org_id')::UUID
        OR current_setting('app.is_superuser')::BOOLEAN = true
    );

-- Learning aggregation policy (allows cross-tenant reads for global learnings)
CREATE POLICY learning_aggregation ON search_term_performance
    FOR SELECT
    TO app_learning_service
    USING (true);  -- Learning service can read all for aggregation
```

**Important for Learning System:** The learning extraction task needs to read across all organizations to compute global/industry learnings. Create a separate database role (`app_learning_service`) with read-only access that bypasses tenant RLS.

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

### Phase 6: Database Consolidation — COMPLETE (on test clone)

Migration 034 consolidates `clearpath_app_db` tables into `clarion_postgres`:
1. All tables from both databases now in single `clarion_postgres`
2. `config.py` updated to use single `DATABASE_URI` (no more `APP_DATABASE_URI`)
3. `session.py` uses single engine (no more `MarketingSessionLocal` / `AppSessionLocal` split)
4. Validated: app runs correctly against consolidated `clarion_postgres_test`

**Migration file:**
- `034_consolidate_databases.py`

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
  032_add_saas_organization_tables.py      # Create saas_organizations, saas_organization_members
  033_add_user_org_membership.py           # Default org + link all users
  034_consolidate_databases.py             # Merge clearpath_app_db into clarion_postgres
  035_add_organization_id_to_all_tables.py # Add organization_id column (nullable)
  036_backfill_organization_ids.py         # Set organization_id on all rows
  037_enforce_organization_id_not_null.py  # Make organization_id NOT NULL
  (future) xxx_enable_rls_policies.py      # RLS policies
  (future) xxx_create_audit_log_table.py   # Audit log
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
│     users       │──────────────────────────────────────────────────┐
│                 │                                                   │
│ - id            │                                                   │
│ - email         │  (Legacy fields to deprecate:)                   │
│ - role          │  - allowed_campaign_ids  ──► Remove after RLS
│ - facility_*    │  - allowed_customer_ids  ──► Remove after RLS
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
2. **Audit Controls**: `audit_log` table defined in schema (implementation pending)
3. **Integrity**: Foreign keys with CASCADE ensure complete tenant data deletion
4. **Person Authentication**: Organization membership validates user-to-tenant relationship

---

## Verification Plan

1. **Unit tests**: 21 cross-tenant isolation tests passing (attempt cross-tenant data access — blocked)
2. **RLS validation**: Pending (Phase 4) — query with wrong `app.current_org_id` should return 0 rows
3. **Audit logging**: Pending — verify all PHI access creates audit records
4. **Data migration**: Verified on test clone — 0 NULL organization_ids, all users linked to org
5. **Performance**: Pending benchmark — queries with RLS vs application-layer filtering
6. **Learning system**: Pending — verify global learnings still aggregate correctly across orgs

---

## Production Deployment Plan

1. Merge `feature/multi-tenant-migration` branch to `main`
2. SSH into EC2 (`ssh -i /Users/krod/ssh/clearpath-prod-key.pem ubuntu@18.188.30.46`)
3. Clean alembic_version table on production (remove stale multi-head entries, keep `031_add_geographic_routing`)
4. Rebuild Docker containers
5. Run `alembic upgrade head` against production `clarion_postgres`
6. Verify health + test key endpoints
7. Drop test databases (`clarion_postgres_test`, `clearpath_app_db_test`)

**Backups available at** `/home/ubuntu/db-backups/` on EC2:
- `clarion_postgres_pre_multitenant_20260210.dump` (254 MB)
- `clearpath_app_db_pre_multitenant_20260210.dump` (6.5 MB)

---

## Rollback Plan

If issues arise:
1. Restore from pre-migration backups on EC2 (`/home/ubuntu/db-backups/`)
2. Revert to previous Docker image (pre-merge code)
3. RLS policies (when implemented) can be disabled without data loss: `ALTER TABLE x DISABLE ROW LEVEL SECURITY`
4. Keep legacy `allowed_campaign_ids` columns during transition
5. Run old and new filtering in parallel until confident
