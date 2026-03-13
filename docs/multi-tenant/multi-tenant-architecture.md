# Multi-Tenant Architecture — Database Changes & SQLAlchemy Models

**Last updated:** 2026-02-11
**Migration range:** 032 → 042
**Database:** `clarion_postgres` (single consolidated database)

---

## Table of Contents

1. [Overview](#overview)
2. [Migration Chain](#migration-chain)
3. [New Tables](#new-tables)
4. [organization_id Column on Existing Tables](#organization_id-column-on-existing-tables)
5. [SQLAlchemy Model Changes](#sqlalchemy-model-changes)
6. [Tenant Resolution (API Layer)](#tenant-resolution-api-layer)
7. [Organization Resolver (Webhooks/Workers)](#organization-resolver-webhooksworkers)
8. [Database Session Helpers](#database-session-helpers)
9. [Key Constants](#key-constants)
10. [CPTS Backend Integration Guide](#cpts-backend-integration-guide)

---

## Overview

The ClearPath backend has been migrated from a per-user permission model to a full multi-tenant architecture. Every tenant is an **Organization**, and all data is scoped by `organization_id`.

**Key facts:**
- All tables now live in a single database: `clarion_postgres`
- 77 existing tables have a new `organization_id` column (VARCHAR(36), NOT NULL, indexed)
- All `organization_id` columns have a PostgreSQL `DEFAULT` of the ClearPath internal org UUID
- 5 new tables were created for the org/membership model
- The ClearPath internal org is pre-seeded with a deterministic UUID

---

## Migration Chain

```
031_merge_heads_and_add_security
  └── 032_consolidate_databases        — Merged marketing + app DB into one
      └── 033_add_organization_models   — Created organizations, organization_members, etc.
          └── 034_align_schema          — Schema alignment (add missing columns, rename tables)
              └── 035_add_org_id        — Added organization_id column to 79 tables (nullable)
                  └── 036_backfill_org  — Backfilled all existing data to ClearPath org
                      └── 037_enforce_not_null — Set NOT NULL on organization_id
                          └── 038_add_org_server_defaults — Added PostgreSQL DEFAULT values
                              └── 039_cleanup_orphaned_tables — Dropped 10 empty deprecated tables
                                  └── 040_extend_schema_for_saas_merge — SaaS→Org consolidation tables
                                      └── 041_migrate_saas_data — Migrated saas_* data to org structure
                                          └── 042_enable_rls — PostgreSQL Row Level Security
```

### What each migration does:

| Migration | Description |
|-----------|-------------|
| **032** | Consolidated dual databases (`clarion_postgres` + `clearpath_app_db`) into single `clarion_postgres` |
| **033** | Created 5 new tables: `organizations`, `organization_members`, `organization_google_ads_accounts`, `organization_meta_ads_accounts`, `audit_log` |
| **034** | Schema alignment — added missing columns, fixed table names |
| **035** | Added `organization_id VARCHAR(36)` column (nullable, indexed, FK to `organizations.id`) on 79 tables |
| **036** | Backfilled all existing rows with ClearPath org UUID; seeded the ClearPath Organization row |
| **037** | Enforced `NOT NULL` constraint on `organization_id` across 79 tables |
| **038** | Added PostgreSQL `server_default` (DEFAULT clause) on all 81 org_id columns; also fixed 2 tables missed by 037 (`recommendation_feedback`, `audit_log`) and 3 table name corrections |
| **039** | Dropped 10 empty deprecated tables (`change_events`, `dialer_accounts`, `meta_leads`, etc.) |
| **040** | SaaS→Organization consolidation: added billing/subscription columns to `organizations`, created `organization_oauth_connections` + `organization_billing_events` |
| **041** | Migrated data from `saas_users` → `users` + `organizations` + `organization_members`, `saas_oauth_connections` → `organization_oauth_connections`, `saas_billing_events` → `organization_billing_events` |
| **042** | Enabled PostgreSQL Row Level Security: created `app_user` role, RLS policies on all 83 tenant-scoped tables |

---

## New Tables

### `organizations`

Core tenant entity. Every client company is an Organization.

```sql
CREATE TABLE organizations (
    id              VARCHAR(36) PRIMARY KEY,   -- UUID
    name            VARCHAR(255) NOT NULL,
    slug            VARCHAR(100) UNIQUE NOT NULL,  -- URL-safe identifier
    legal_name      VARCHAR(255),
    tax_id          VARCHAR(20),               -- EIN for HIPAA BAA
    industry        VARCHAR(50),               -- 'addiction_treatment', 'legal_services', etc.
    npi             VARCHAR(10),               -- Healthcare NPI
    taxonomy_code   VARCHAR(20),
    address         JSONB,                     -- Full address object
    phone           VARCHAR(20),
    settings        JSONB DEFAULT '{}',
    status          VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at      TIMESTAMP,
    updated_at      TIMESTAMP
);
-- Indexes: ix_organization_status, ix_organization_industry, slug (unique)
```

**SQLAlchemy model:** `app/models/sqlalchemy_models.py` → `class Organization(Base)`

---

### `organization_members`

Links users to organizations with role-based access.

```sql
CREATE TABLE organization_members (
    id              VARCHAR(36) PRIMARY KEY,   -- UUID
    organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            VARCHAR(50) NOT NULL DEFAULT 'member',  -- owner, admin, member, viewer
    permissions     JSONB DEFAULT '{}',
    status          VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at      TIMESTAMP,
    UNIQUE (organization_id, user_id)
);
-- Indexes: ix_org_member_user, ix_org_member_org
```

**SQLAlchemy model:** `app/models/sqlalchemy_models.py` → `class OrganizationMember(Base)`

---

### `organization_google_ads_accounts`

Maps Google Ads customer IDs to organizations.

```sql
CREATE TABLE organization_google_ads_accounts (
    id              VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    customer_id     BIGINT NOT NULL,           -- Google Ads customer ID
    customer_name   VARCHAR(255),
    refresh_token   TEXT,                       -- Encrypted
    access_token    TEXT,                       -- Encrypted
    connected_at    TIMESTAMP,
    last_sync       TIMESTAMP,
    is_active       BOOLEAN DEFAULT TRUE,
    UNIQUE (organization_id, customer_id)
);
```

**SQLAlchemy model:** `app/models/sqlalchemy_models.py` → `class OrganizationGoogleAdsAccount(Base)`

---

### `organization_meta_ads_accounts`

Maps Meta (Facebook) Ads account IDs to organizations.

```sql
CREATE TABLE organization_meta_ads_accounts (
    id              VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    account_id      VARCHAR(50) NOT NULL,
    account_name    VARCHAR(255),
    access_token    TEXT,                       -- Encrypted
    connected_at    TIMESTAMP,
    last_sync       TIMESTAMP,
    is_active       BOOLEAN DEFAULT TRUE,
    UNIQUE (organization_id, account_id)
);
```

**SQLAlchemy model:** `app/models/sqlalchemy_models.py` → `class OrganizationMetaAdsAccount(Base)`

---

### `audit_log`

HIPAA-compliant audit trail for all data access.

```sql
CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL DEFAULT '00000000-0000-4000-a000-000000000001'
                    REFERENCES organizations(id),
    user_id         INTEGER REFERENCES users(id),
    action          VARCHAR(50) NOT NULL,      -- view, create, update, delete, export
    resource_type   VARCHAR(100) NOT NULL,
    resource_id     VARCHAR(100),
    ip_address      VARCHAR(45),               -- Supports IPv6
    changes         JSONB,
    created_at      TIMESTAMP NOT NULL
);
-- Indexes: ix_audit_log_org_created, ix_audit_log_user_created, ix_audit_log_action
```

**SQLAlchemy model:** `app/models/sqlalchemy_models.py` → `class AuditLog(Base)`

---

## organization_id Column on Existing Tables

**77 existing tables** now have this column:

```sql
organization_id VARCHAR(36) NOT NULL DEFAULT '00000000-0000-4000-a000-000000000001'
    REFERENCES organizations(id)
    -- Indexed on every table
```

### Complete list of tables with organization_id:

**Google Ads (10):**
`campaign_performance`, `keyword_performance`, `search_term_performance`, `ad_group_performance`, `ads_performance`, `ad_group_performance`, `google_ads_change_events`, `call_level_data`, `conversion_actions`, `change_events`

**CRM (1):**
`crm_enhancement`

**Meta Ads (8):**
`meta_ads_accounts`, `meta_ads_campaigns`, `meta_ads_ad_sets`, `meta_ads_ads`, `meta_ads_insights_daily`, `meta_ads_insights_demographics`, `meta_ads_creatives`, `meta_ads_images`

**Power Dialer (3):**
`power_dialer_leads`, `lead_messages`, `message_templates`

**Facilities (4):**
`facilities`, `facility_reps`, `facility_rep_assignments`, `ctm_transfer_correlations`

**Rep Analytics (5):**
`rep_dialer_sessions`, `rep_active_calls`, `dialer_call_attempts`, `rep_session_events`, `rep_daily_stats`

**Outbound (8):**
`outbound_facilities`, `outbound_phone_numbers`, `outbound_calls`, `outbound_call_attempts`, `outbound_callbacks`, `outbound_daily_stats`, `outbound_call_configs`, `vapi_assistants`

**B.E.N. (6):**
`ben_patients`, `ben_insurance_policies`, `ben_eligibility_checks`, `ben_benefits`, `ben_check_history`, `ben_check_notes`

**Chat/Messaging (9):**
`conversations`, `messages`, `notifications`, `campaign_alerts`, `direct_messages`, `conversation_shares`, `chat_rooms`, `chat_room_members`, `chat_room_messages`

**Tasks (2):**
`tasks`, `task_tags`

**Websites (6):**
`websites`, `website_pages`, `website_assets`, `website_deployments`, `contacts`, `assessments`

**Media (1):**
`generated_media`

**Prospector (6):**
`prospector_searches`, `prospects`, `prospector_custom_columns`, `prospector_custom_column_values`, `prospector_folders`, `prospector_folder_assignments`

**Recommendations (2):**
`search_term_keyword_recommendations`, `search_term_negative_recommendations`

**Infrastructure (4):**
`mac_mini_devices`, `mac_mini_health_log`, `llm_token_usage`, `user_email_preferences`

**Activity/Security (3):**
`user_activities`, `security_events`, `facility_services`

**Other (2):**
`recommendation_feedback`, `audit_log`

### Tables that do NOT have organization_id:

| Table | Reason |
|-------|--------|
| `users` | Users belong to orgs via `organization_members` (many-to-many) |
| `organization_members` | Junction table — has org_id as part of its own structure |
| `organization_google_ads_accounts` | Junction table |
| `organization_meta_ads_accounts` | Junction table |

---

## SQLAlchemy Model Changes

### Pattern — Every tenant-scoped model now has:

```python
from sqlalchemy import Column, String, ForeignKey

class SomeModel(Base):
    __tablename__ = "some_table"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        String(36),
        ForeignKey('organizations.id'),
        nullable=False,
        server_default='00000000-0000-4000-a000-000000000001',
        index=True,
    )
    # ... rest of columns
```

**Key attributes:**
- `String(36)` — UUID stored as string
- `ForeignKey('organizations.id')` — referential integrity to organizations table
- `nullable=False` — required on every row
- `server_default='00000000-0000-4000-a000-000000000001'` — PostgreSQL DEFAULT clause (safety net for INSERTs that omit org_id)
- `index=True` — indexed for query performance

### Model files affected:

| File | Models Updated | Count |
|------|---------------|-------|
| `app/models/sqlalchemy_models.py` | All 77 tenant-scoped models | 77 columns |
| `app/models/activity_models.py` | `UserActivity`, `SecurityEvent` | 2 columns |
| `app/models/recommendation_feedback.py` | `RecommendationFeedback` | 1 column (no FK, just String(36)) |

### Example — CampaignPerformance (before → after):

```python
# BEFORE (pre-migration 035):
class CampaignPerformance(Base):
    __tablename__ = 'campaign_performance'
    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, index=True)
    # ...

# AFTER (current):
class CampaignPerformance(Base):
    __tablename__ = 'campaign_performance'
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'),
                             nullable=False,
                             server_default='00000000-0000-4000-a000-000000000001',
                             index=True)
    customer_id = Column(BigInteger, index=True)
    campaign_id = Column(BigInteger, index=True)
    # ...
```

---

## Tenant Resolution (API Layer)

**File:** `app/core/tenant.py`

Authenticated API endpoints use `TenantContext` to resolve the calling user's organization.

### TenantContext dataclass

```python
@dataclass
class TenantContext:
    organization: Organization      # Full Organization ORM object
    membership: OrganizationMember  # The user's membership record
    user: User                      # The authenticated user
    org_id: str                     # Shorthand: organization.id
    is_platform_admin: bool         # True if org.industry == 'platform_provider' and role in ('admin', 'owner')
```

### How it resolves:

```python
async def get_tenant_context(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_organization_id: Optional[str] = Header(None),
) -> TenantContext:
```

1. Queries `organization_members` for the user's active memberships
2. **Single membership** → auto-selects that org
3. **Multiple memberships** → requires `X-Organization-Id` header
4. **No membership** → 403 error
5. Verifies org is `status='active'`

### Helper functions:

```python
# Shorthand to get just the org_id string
async def get_org_id(ctx: TenantContext = Depends(get_tenant_context)) -> str

# Apply org filter to an existing query
def apply_org_filter(query: Query, model, org_id: str) -> Query
# Usage: query = apply_org_filter(query, Lead, ctx.org_id)

# Create a new query pre-filtered by org
def org_query(db: Session, model, org_id: str) -> Query
# Usage: leads = org_query(db, Lead, ctx.org_id).filter(Lead.status == 'new').all()
```

### Usage in endpoints:

```python
from app.core.tenant import TenantContext, get_tenant_context, apply_org_filter

@router.get("/leads")
async def get_leads(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    leads = db.query(PowerDialerLead).filter(
        PowerDialerLead.organization_id == ctx.org_id
    ).all()
    return leads
```

---

## Organization Resolver (Webhooks/Workers)

**File:** `app/services/org_resolver.py`

For unauthenticated data flows (webhooks, Celery workers) that don't have a user session.

```python
CLEARPATH_ORG_ID = '00000000-0000-4000-a000-000000000001'

def resolve_organization_id(db: Session, facility_name: str | None) -> str:
    """
    Resolve organization_id from facility name.
    Falls back to ClearPath default org if facility not found or has no org.
    """
    if facility_name:
        facility = db.query(Facility).filter(
            Facility.name == facility_name,
            Facility.organization_id.isnot(None),
        ).first()
        if facility:
            return facility.organization_id

    return CLEARPATH_ORG_ID  # fallback
```

**For CPTS backend:** If your workers know the facility name, call this function. Otherwise, omit `organization_id` from INSERTs — the PostgreSQL DEFAULT will fill in the ClearPath org UUID automatically.

---

## Database Session Helpers

**File:** `app/db/session.py`

```python
# Standard session for API requests
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    """FastAPI dependency — yields a session. RLS activated by TenantContext via activate_rls().
    RESET ROLE always called in finally to clean up before returning connection to pool."""

def activate_rls(db, org_id: str) -> bool:
    """Called by TenantContext to SET ROLE app_user + SET app.current_org_id on the request's db session.
    Returns False gracefully if migration 042 hasn't run yet (app_user role doesn't exist)."""

def get_org_scoped_session(org_id: str):
    """For Celery workers that operate on a single org's data. Activates RLS."""

def get_unscoped_session():
    """For cross-org operations (ML learning, analytics). No SET ROLE → bypasses RLS."""
```

**Pool settings:** 10 persistent + 20 overflow = 30 max connections, 30min recycle, pre-ping enabled.

**Timeouts:** statement_timeout=2min, idle_in_transaction_session_timeout=5min.

### Row Level Security (RLS)

Migration 042 enables PostgreSQL RLS as a database-enforced second layer of tenant isolation.

**How it works:**
1. `TenantContext` resolves org_id from JWT → calls `activate_rls(db, org_id)`
2. `activate_rls()` executes `SET ROLE app_user` + `SET app.current_org_id = '<uuid>'`
3. RLS policy on every tenant-scoped table: `organization_id = current_setting('app.current_org_id')`
4. `get_db()` finally block always runs `RESET ROLE` to return to postgres superuser

**Bypass paths (intentional):**
- Alembic migrations run as postgres superuser → bypass RLS
- `get_unscoped_session()` — no SET ROLE → bypass RLS
- Unauthenticated webhooks — no TenantContext → no SET ROLE → bypass RLS (they use `org_resolver` + explicit org_id filtering)

## Audit Logging

**File:** `app/services/audit_service.py`

HIPAA-compliant audit trail. Writes to `audit_log` table atomically with data mutations.

```python
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE

# Inside route handler, after data mutation, before db.commit():
log_audit(db=db, org_id=ctx.org_id, user_id=ctx.user.id,
          action=ACTION_CREATE, resource_type="BenPatient",
          resource_id=new_patient.id, ip_address=get_client_ip(request))
```

**Wired into:** BEN patients CRUD, BEN eligibility checks, power dialer leads (webhook/update/delete), conversations (create/delete), meta leads webhook (system action).

---

## Key Constants

| Constant | Value | Location |
|----------|-------|----------|
| ClearPath Org UUID | `00000000-0000-4000-a000-000000000001` | `app/services/org_resolver.py` → `CLEARPATH_ORG_ID` |
| ClearPath Org Slug | `clearpath-solutions` | Seeded by migration 036 |
| ClearPath Org Name | `ClearPath Solutions` | Seeded by migration 036 |

---

## CPTS Backend Integration Guide

### What you need to do:

1. **Add `organization_id` to your SQLAlchemy models** — copy the column pattern:
   ```python
   organization_id = Column(
       String(36),
       ForeignKey('organizations.id'),
       nullable=False,
       server_default='00000000-0000-4000-a000-000000000001',
       index=True,
   )
   ```

2. **For Celery workers that INSERT data** — you have two options:
   - **Option A (easiest):** Do nothing. The PostgreSQL DEFAULT will automatically fill `organization_id` with the ClearPath org UUID on any INSERT that omits the column.
   - **Option B (explicit):** Set `organization_id` to `'00000000-0000-4000-a000-000000000001'` in your INSERT/create logic.

3. **For Celery workers that READ data** — add `organization_id` filter to queries:
   ```python
   # Instead of:
   leads = db.query(PowerDialerLead).filter(PowerDialerLead.customer_id == cid).all()

   # Do:
   leads = db.query(PowerDialerLead).filter(
       PowerDialerLead.customer_id == cid,
       PowerDialerLead.organization_id == CLEARPATH_ORG_ID,
   ).all()
   ```
   This is optional for now (all data belongs to ClearPath org) but will be required when external clients onboard.

4. **Import the Organization models** if you need to reference them:
   ```python
   from app.models.sqlalchemy_models import (
       Organization,
       OrganizationMember,
       OrganizationGoogleAdsAccount,
       OrganizationMetaAdsAccount,
   )
   ```

5. **For OAuth routes handling multi-tenant auth:**
   - After authenticating a user, query `organization_members` to find their org(s)
   - If multiple orgs, require `X-Organization-Id` header
   - Use `TenantContext` pattern from `app/core/tenant.py` as reference

### What NOT to worry about:

- **Existing data** — All rows have been backfilled with the ClearPath org UUID (migration 036)
- **Missing org_id on INSERT** — PostgreSQL DEFAULT handles it (migration 038)
- **Running migrations** — Migrations 032-038 are already applied to production; your local DB just needs to run them via `alembic upgrade head`

### Organization membership flow:

```
User authenticates → query organization_members → resolve org
  ↓
  Single org  → auto-select
  Multiple    → require X-Organization-Id header
  None        → 403 Forbidden
```

### Database connection:

```
DATABASE_URI = postgresql://user:pass@host:5432/clarion_postgres
```

Single database — no more dual-database setup. `MarketingSessionLocal` and `AppSessionLocal` references in old code are deprecated. Use `SessionLocal` from `app/db/session.py`.
