# Multi-Tenant Database Architecture Plan for Clarion

## Decision Summary

**Recommendation: Merge into a single database with proper multi-tenant model + Row Level Security (RLS)**

This provides the best balance of strict data isolation, operational simplicity, and HIPAA compliance for your expected scale of 1-10 tenants. Importantly, this architecture supports your existing [MULTI_TENANT_LEARNING_PLAN.md](MULTI_TENANT_LEARNING_PLAN.md) which requires:
- **Tenant-scoped data** (each company's proprietary marketing data)
- **Shared global learnings** (aggregated insights across all accounts)
- **Industry-level learnings** (cross-tenant patterns within the same vertical)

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

## Current State

- **clarion_postgres**: Marketing data (Google Ads, Meta, CRM, B.E.N., power dialer leads)
- **clearpath_app_db**: App data (users, conversations, notifications, outbound calls)
- **Multi-tenancy**: JSONB arrays on User (`allowed_campaign_ids`, `allowed_customer_ids`)
- **Isolation**: Application-layer only - no database enforcement
- **Learning System (Phase 1 complete)**: 140 global patterns in `search_term_learnings` table

---

## Alignment with Existing Multi-Tenant Learning Plan

Your existing [MULTI_TENANT_LEARNING_PLAN.md](MULTI_TENANT_LEARNING_PLAN.md) outlines:

| Phase | Description | Status | DB Architecture Dependency |
|-------|-------------|--------|---------------------------|
| Phase 1 | Global Learnings | ✅ Done | No tenant isolation needed |
| Phase 2 | Account-Level Segmentation | Planned | Needs `organization_id` on data tables |
| Phase 3 | Industry Segmentation | Planned | Needs `industry` field on Organizations |
| Phase 4 | Multi-Tenant User System | Planned | **This plan provides the foundation** |
| Phase 5 | Frontend Dashboard | Planned | Depends on Phase 4 |

**This database plan provides the foundation for Phases 2-5** by establishing:
- Organization entity for tenant isolation
- Proper `organization_id` foreign keys (replaces `customer_id` as tenant key)
- Industry field on Organization (enables industry-tier learnings)
- Google Ads account connections per organization (not per user)

---

## Implementation Plan

### Phase 1: Create Organization Model

Add new tables to handle multi-tenancy:

**New Tables:**

```sql
-- Core tenant entity
CREATE TABLE organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(100) UNIQUE NOT NULL,  -- URL-safe identifier

    -- Business details
    legal_name VARCHAR(255),
    tax_id VARCHAR(20),  -- EIN for HIPAA BAA

    -- Industry classification (for Phase 3 learnings)
    industry VARCHAR(50),  -- 'addiction_treatment', 'legal_services', 'healthcare', etc.

    -- Healthcare provider info (for B.E.N.)
    npi VARCHAR(10),
    taxonomy_code VARCHAR(20),
    address JSONB,
    phone VARCHAR(20),

    -- Settings
    settings JSONB DEFAULT '{}',

    -- Status
    status VARCHAR(20) DEFAULT 'active',

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Google Ads account connections (per organization)
-- Aligns with MULTI_TENANT_LEARNING_PLAN Phase 4
CREATE TABLE organization_google_ads_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    customer_id BIGINT NOT NULL,  -- Google Ads customer ID
    customer_name VARCHAR(255),
    refresh_token TEXT,  -- Encrypted
    access_token TEXT,   -- Encrypted
    connected_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_sync TIMESTAMP WITH TIME ZONE,
    is_active BOOLEAN DEFAULT true,
    UNIQUE(organization_id, customer_id)
);

-- Meta Ads account connections (per organization)
CREATE TABLE organization_meta_ads_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    account_id VARCHAR(50) NOT NULL,
    account_name VARCHAR(255),
    access_token TEXT,  -- Encrypted
    connected_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_sync TIMESTAMP WITH TIME ZONE,
    is_active BOOLEAN DEFAULT true,
    UNIQUE(organization_id, account_id)
);

-- Organization membership (users belong to organizations)
CREATE TABLE organization_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL DEFAULT 'member',  -- owner, admin, member, viewer
    permissions JSONB DEFAULT '{}',
    status VARCHAR(20) DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(organization_id, user_id)
);

-- Audit log for HIPAA compliance
CREATE TABLE audit_log (
    id BIGSERIAL PRIMARY KEY,
    organization_id UUID REFERENCES organizations(id),
    user_id INTEGER REFERENCES users(id),
    action VARCHAR(50) NOT NULL,  -- view, create, update, delete, export
    resource_type VARCHAR(100) NOT NULL,
    resource_id VARCHAR(100),
    ip_address INET,
    changes JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

**Files to modify:**
- `app/models/sqlalchemy_models.py` - Add Organization, OrganizationMember, OrganizationGoogleAdsAccount, AuditLog models

### Phase 2: Add organization_id to Existing Tables

Add `organization_id UUID REFERENCES organizations(id)` to all tenant-scoped tables:

**Marketing tables:**
- campaign_performance, keyword_performance, search_term_performance
- ad_group_performance, ads_performance, call_level_data, crm_enhancement
- meta_ads_accounts, meta_ads_campaigns, meta_ads_ad_sets, meta_ads_ads, meta_ads_insights_daily
- power_dialer_leads, ben_patients, ben_eligibility_checks

**Learning tables (for Phase 2-3 of learning plan):**
- search_term_learnings: Add `organization_id` column (already planned: `customer_id`, `learning_tier`, `industry`)

**App tables:**
- conversations, messages (already have user_id - get org via user)
- facility_services, prospector_* tables

**Create indexes** on `organization_id` for RLS performance.

### Phase 3: Data Migration

Create migration script to:
1. Identify unique tenants from existing patterns:
   - Each `facility_name` on User model
   - Each unique `customer_id` in campaign_performance
   - Each unique `account_id` in meta_ads_accounts
2. Create Organization records with industry classification
3. Create OrganizationMember records linking users
4. Create OrganizationGoogleAdsAccount records
5. Backfill `organization_id` on all historical data

### Phase 4: Enable Row Level Security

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

### Phase 5: Update Application Layer

**Security middleware updates:**
- `app/core/security.py` - Add `get_current_organization()` dependency
- Set PostgreSQL session variable `app.current_org_id` on each request

**Database session updates:**
- `app/db/session.py` - Add:
  - `get_db_with_tenant()` - Sets tenant RLS context
  - `get_db_for_learning()` - Uses learning service role (no RLS)

**Remove legacy filtering:**
- Replace `filter_campaigns_by_user()` pattern with RLS
- Remove manual `allowed_campaign_ids` filtering from endpoints

### Phase 6: Database Consolidation

After RLS is working:
1. Create unified database (or rename existing)
2. Migrate all tables to single database
3. Update connection config to use single DATABASE_URI
4. Remove dual-database logic from session.py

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

## Migration Files Structure

```
alembic/versions/
  xxx_create_organizations_table.py
  xxx_create_organization_google_ads_accounts.py
  xxx_create_organization_meta_ads_accounts.py
  xxx_create_organization_members_table.py
  xxx_create_audit_log_table.py
  xxx_add_organization_id_to_marketing_tables.py
  xxx_add_organization_id_to_learning_tables.py
  xxx_backfill_organization_ids.py
  xxx_enable_rls_policies.py
```

---

## Critical Files

| File | Changes |
|------|---------|
| `app/models/sqlalchemy_models.py` | Add Organization, OrganizationMember, OrganizationGoogleAdsAccount, AuditLog; add organization_id to existing models |
| `app/core/security.py` | Add tenant context management, organization dependencies |
| `app/db/session.py` | Update session factories to set RLS context; add learning service session |
| `app/core/config.py` | Consolidate to single DATABASE_URI |
| `app/routes/analytics_api.py` | Remove manual campaign filtering (RLS handles it) |
| `app/workers/search_term_learning_tasks.py` | Update to use organization_id for account-level learnings |

---

## Schema Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         TENANT HIERARCHY                            │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────┐
│  organizations  │──────────────┬─────────────────┬──────────────────┐
│  (tenant root)  │              │                 │                  │
│                 │              │                 │                  │
│  - id (UUID)    │              │                 │                  │
│  - name         │              │                 │                  │
│  - industry     │◄── For Phase 3 learnings      │                  │
│  - npi          │              │                 │                  │
│  - status       │              │                 │                  │
└────────┬────────┘              │                 │                  │
         │                       │                 │                  │
         │ 1:N                   │ 1:N             │ 1:N              │ 1:N
         ▼                       ▼                 ▼                  ▼
┌─────────────────┐  ┌───────────────────┐  ┌───────────────┐  ┌───────────────┐
│ organization_   │  │ organization_     │  │ organization_ │  │ campaign_     │
│ members         │  │ google_ads_       │  │ meta_ads_     │  │ performance   │
│                 │  │ accounts          │  │ accounts      │  │               │
│ - user_id ──────┼──│ - customer_id     │  │ - account_id  │  │ - org_id (FK) │
│ - role          │  │ - refresh_token   │  │ - access_token│  │ - campaign_id │
└────────┬────────┘  │ - org_id (FK)     │  │ - org_id (FK) │  │ - metrics...  │
         │           └───────────────────┘  └───────────────┘  └───────────────┘
         │ N:1
         ▼
┌─────────────────┐
│     users       │──────────────────────────────────────────────────┐
│                 │                                                   │
│ - id            │                                                   │
│ - email         │  (Legacy fields to deprecate:)                   │
│ - role          │  - allowed_campaign_ids  ──► Remove after migration
│ - facility_*    │  - allowed_customer_ids  ──► Remove after migration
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

1. **Access Control**: RLS prevents cross-tenant PHI access at database level
2. **Audit Controls**: `audit_log` table captures all PHI access with user, timestamp, IP
3. **Integrity**: Foreign keys with CASCADE ensure complete tenant data deletion
4. **Person Authentication**: Organization membership validates user-to-tenant relationship

---

## Verification Plan

1. **Unit tests**: Create tests that attempt cross-tenant data access (must fail)
2. **RLS validation**: Query with wrong `app.current_org_id` should return 0 rows
3. **Audit logging**: Verify all PHI access creates audit records
4. **Data migration**: Compare record counts pre/post migration
5. **Performance**: Benchmark queries with RLS vs manual filtering
6. **Learning system**: Verify global learnings still aggregate correctly across orgs

---

## Rollback Plan

If issues arise:
1. RLS policies can be disabled without data loss: `ALTER TABLE x DISABLE ROW LEVEL SECURITY`
2. Keep legacy `allowed_campaign_ids` columns during transition
3. Run old and new filtering in parallel until confident
