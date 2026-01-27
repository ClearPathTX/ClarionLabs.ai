# Multi-Tenant Database Architecture Migration Plan

## Overview

Migrate from dual-database architecture (clarion_postgres + clearpath_app_db) to a single consolidated database with Row Level Security (RLS) and proper Organization-based multi-tenancy.

**Goal:** Enable ClearPath to onboard SaaS customers who connect their own Google Ads/Meta accounts, while keeping all existing ClearPath data isolated under a "ClearPath Solutions" organization.

---

## Current State Summary

| Aspect | Current |
|--------|---------|
| Databases | 2 separate DBs on same RDS instance |
| Multi-tenancy | JSONB arrays on User (`allowed_campaign_ids`, `allowed_customer_ids`) |
| Isolation | Application-layer only (manual filtering) |
| Models | 59 total across both databases |
| Local dev | **Blocked** - config.py prevents localhost connections |

---

## Target State

| Aspect | Target |
|--------|--------|
| Database | Single consolidated database (`clarion_postgres`) |
| Multi-tenancy | Organization entity + RLS policies |
| Isolation | Database-enforced via PostgreSQL RLS |
| Platform org | ClearPath Solutions (superadmins see all) |
| Client orgs | Each SaaS customer is an Organization |

---

## Phase 0: Local Development Environment Setup ✅ COMPLETED

**Goal:** Enable safe local testing without affecting production.

**Status:** ✅ Completed on 2026-01-26

### 0.1 Add Local PostgreSQL to Docker Compose ✅

Created `docker-compose.local.yml` with:
- PostgreSQL **15** container (port 5433 to avoid conflicts) - *Updated from 14 to match production*
- Redis container (port 6380)
- Initialization script to create both databases
- Volume for data persistence

### 0.2 Modify Config for Local Development ✅

Updated `app/core/config.py`:
- Added `ENVIRONMENT` check (development vs production)
- Added `_is_local_dev` property for checking localhost + development mode
- Allow localhost connections when `ENVIRONMENT=development`
- Skip SSL requirement for local connections
- Keep production validation intact

### 0.3 Create Local Environment File ✅

Created `.env.local` with:
```ini
ENVIRONMENT=development
POSTGRES_SERVER=localhost
POSTGRES_PORT=5433
POSTGRES_DB=clarion_postgres_local
APP_DB_SERVER=localhost
APP_DB_PORT=5433
APP_DB_NAME=clearpath_app_local
```

### 0.4 Database Seeding Script ✅

Created `scripts/setup/seed_local_db.py`:
- Creates test user (admin@clearpath.local / password123)
- Safety checks to only run on localhost

### 0.5 Production Database Replication ✅ (Added)

Created `scripts/setup/replicate_production_db.sh`:
- Replicates both production databases to local Docker container
- Uses pg_dump/pg_restore via Docker exec (no local psql required)
- Verified: 96 tables in marketing DB, 39 tables in app DB

**Files created/modified:**
- `docker-compose.local.yml` ✅ (new)
- `app/core/config.py` ✅ (modified)
- `.env.local` ✅ (new)
- `scripts/setup/seed_local_db.py` ✅ (new)
- `scripts/setup/init_local_postgres.sql` ✅ (new)
- `scripts/setup/replicate_production_db.sh` ✅ (new - added for full data replication)

---

## Phase 1: Create Organization Models ✅ COMPLETED

**Goal:** Add new tables for multi-tenant structure.

**Status:** ✅ Completed on 2026-01-26

### 1.1 New SQLAlchemy Models ✅

Added to `app/models/sqlalchemy_models.py`:

```python
class Organization(Base):
    __tablename__ = "organizations"

    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False)

    # Organization type
    org_type = Column(String(20), default='client')  # 'platform_provider' or 'client'

    # Industry (for learning system Phase 3)
    industry = Column(String(50))  # 'addiction_treatment', 'legal_services', etc.

    # Healthcare provider info (for B.E.N.)
    npi = Column(String(10))
    taxonomy_code = Column(String(20))
    address = Column(JSONB)
    phone = Column(String(20))
    tax_id = Column(String(20))

    # Subscription (from colleague's model)
    subscription_tier = Column(String(50), default='free')
    subscription_status = Column(String(20), default='trialing')
    trial_ends_at = Column(DateTime(timezone=True))

    # Settings & Status
    settings = Column(JSONB, default=dict)
    status = Column(String(20), default='active')

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class OrganizationMember(Base):
    __tablename__ = "organization_members"

    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID, ForeignKey('organizations.id', ondelete='CASCADE'))
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'))

    # Role within organization
    # For clients: 'owner', 'admin', 'member', 'viewer'
    # For platform_provider: 'superadmin', 'admin', 'member', 'viewer'
    role = Column(String(50), nullable=False, default='member')

    permissions = Column(JSONB, default=dict)
    status = Column(String(20), default='active')
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint('organization_id', 'user_id'),
    )


class OrganizationGoogleAdsAccount(Base):
    __tablename__ = "organization_google_ads_accounts"

    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID, ForeignKey('organizations.id', ondelete='CASCADE'))
    customer_id = Column(BigInteger, nullable=False)  # Google Ads customer ID
    customer_name = Column(String(255))

    # OAuth tokens (encrypted)
    refresh_token = Column(Text)
    access_token = Column(Text)
    token_expires_at = Column(DateTime(timezone=True))

    # Discovery metadata (from colleague's model)
    discovered_via_api = Column(Boolean, default=False)
    discovered_from_data = Column(Boolean, default=False)

    # Sync tracking
    is_active = Column(Boolean, default=True)
    sync_enabled = Column(Boolean, default=True)
    last_sync = Column(DateTime(timezone=True))

    connected_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint('organization_id', 'customer_id'),
    )


class OrganizationMetaAdsAccount(Base):
    __tablename__ = "organization_meta_ads_accounts"

    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    organization_id = Column(UUID, ForeignKey('organizations.id', ondelete='CASCADE'))
    account_id = Column(String(50), nullable=False)
    account_name = Column(String(255))

    access_token = Column(Text)  # Encrypted

    is_active = Column(Boolean, default=True)
    sync_enabled = Column(Boolean, default=True)
    last_sync = Column(DateTime(timezone=True))

    connected_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint('organization_id', 'account_id'),
    )


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    organization_id = Column(UUID, ForeignKey('organizations.id'))
    user_id = Column(Integer, ForeignKey('users.id'))

    action = Column(String(50), nullable=False)  # view, create, update, delete, export
    resource_type = Column(String(100), nullable=False)
    resource_id = Column(String(100))
    ip_address = Column(INET)
    changes = Column(JSONB)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
```

### 1.2 Alembic Migration ✅

Created migration: `alembic/versions/025_create_organization_tables.py`
- Creates `organizations` table with all fields (name, slug, org_type, industry, NPI, subscription, etc.)
- Creates `organization_members` junction table (links users to orgs with roles)
- Creates `organization_google_ads_accounts` (Google Ads connections per org)
- Creates `organization_meta_ads_accounts` (Meta Ads connections per org)
- Creates `audit_log` table (HIPAA-compliant access logging)
- Merges two existing alembic branches (024 + 020)

**Files modified:**
- `app/models/sqlalchemy_models.py` ✅
- `alembic/versions/025_create_organization_tables.py` ✅ (new migration)

---

## Phase 2: Add organization_id to Existing Tables ✅ COMPLETED

**Goal:** Add tenant foreign key to all data tables.

**Status:** ✅ Completed on 2026-01-26

### 2.1 Marketing Data Tables ✅

Added `organization_id UUID` to (78 tables in marketing database):
- `campaign_performance` ✅
- `keyword_performance` ✅
- `search_term_performance` ✅
- `ad_group_performance` ✅
- `ads_performance` ✅
- `call_level_data` ✅
- `crm_enhancement` ✅
- `google_ads_data` ✅
- `conversion_actions` ✅
- Plus 69 more tables (GA4, ML, copy analysis, etc.)

### 2.2 Meta Ads Tables ✅

Added `organization_id` to:
- `meta_ads_accounts` ✅
- `meta_ads_campaigns` ✅
- `meta_ads_ad_sets` ✅
- `meta_ads_ads` ✅
- `meta_ads_insights_daily` ✅
- `meta_ads_insights_demographics` ✅
- Plus related tables (creatives, images, videos, sync_log, etc.)

### 2.3 Power Dialer & B.E.N. Tables ✅

Added `organization_id` to:
- `power_dialer_leads` ✅
- `facilities` ✅
- `ben_patients` ✅
- `ben_eligibility_checks` ✅
- `ben_insurance_policies` ✅
- Plus related tables (lead_messages, facility_reps, ben_benefits, etc.)

### 2.4 App Tables ✅

Added `organization_id` to (33 tables in app database):
- `conversations` ✅
- `notifications` ✅
- `campaign_alerts` ✅
- `tasks` ✅
- Plus: messages, contacts, assessments, chat_rooms, prospects, websites, etc.

### 2.5 Learning Tables ✅

Added `organization_id` to:
- `search_term_learnings` ✅ (nullable for global/industry tiers)
- `ml_change_learnings` ✅
- `recommendation_feedback` ✅

### 2.6 Create Indexes ✅

Created indexes on all tables:
```sql
CREATE INDEX ix_campaign_performance_organization_id ON campaign_performance(organization_id);
CREATE INDEX ix_keyword_performance_organization_id ON keyword_performance(organization_id);
-- etc. for all 111 tables
```

**Implementation Notes:**
- App database tables have FK constraint to `organizations.id` with CASCADE delete
- Marketing database tables have `organization_id` column but NO FK constraint yet
  - FK will be added after database consolidation (Phase 6)
  - This is because organizations table is in app database, not marketing database

**Files created/modified:**
- `alembic/versions/026_add_organization_id_to_tables.py` ✅ (for app database)
- `scripts/setup/add_organization_id_to_marketing_db.py` ✅ (for marketing database)

**Results:**
- App database: 33 tables with organization_id + FK
- Marketing database: 78 tables with organization_id (no FK until consolidation)
- **Total: 111 tables updated**

---

## Phase 3: Data Migration ✅ COMPLETED

**Goal:** Backfill organization_id for all existing data.

**Status:** ✅ Completed on 2026-01-26

### 3.1 Create ClearPath Organization ✅

```sql
-- Fixed UUID for consistency across environments
INSERT INTO organizations (id, name, slug, org_type, industry, status)
VALUES (
    '11111111-1111-1111-1111-111111111111',
    'ClearPath Solutions',
    'clearpath',
    'platform_provider',
    'marketing_agency',
    'active'
);
```

### 3.2 Link Existing Google Ads Accounts ✅

Linked 7 Google Ads customer IDs to ClearPath organization via `organization_google_ads_accounts` table.

### 3.3 Link Existing Meta Ads Accounts ✅

Linked 16 Meta Ads accounts to ClearPath organization via `organization_meta_ads_accounts` table.

### 3.4 Backfill organization_id on Data Tables ✅

**App Database:** 29 tables updated, ~173,000 rows backfilled
**Marketing Database:** 60 tables updated, ~4.67 million rows backfilled

All rows now have `organization_id = '11111111-1111-1111-1111-111111111111'`

### 3.5 Migrate Existing Users ✅

Linked 26 users to ClearPath organization via `organization_members` table:
- 9 superadmins (users with `is_superuser=true`)
- 11 admins (users with `role='admin'` or `role='rep_admin'`)
- 6 members (users with `role='rep'` or other)

**Files created:**
- `scripts/migrations/migrate_to_multi_tenant.py` ✅

**Verification Results:**
- ✅ ClearPath organization exists with correct settings
- ✅ All Google/Meta ads accounts linked
- ✅ All users have organization membership
- ✅ Zero NULL organization_ids in key tables

---

## Phase 4: Enable Row Level Security ✅ COMPLETED

**Goal:** Database-enforced tenant isolation.

**Status:** ✅ Completed on 2026-01-26

### 4.1 Create Helper Functions ✅

Created PostgreSQL functions for safe session variable access:

```sql
-- Safe accessor for current organization ID
CREATE FUNCTION current_org_id() RETURNS UUID
-- Returns NULL if not set, avoiding errors

-- Safe accessor for superadmin flag
CREATE FUNCTION is_platform_superadmin() RETURNS BOOLEAN
-- Returns false if not set
```

### 4.2 Enable RLS on Tables ✅

Enabled RLS on 33 tenant-scoped tables in the app database:
- `power_dialer_leads`, `lead_messages`, `message_templates`
- `facilities`, `facility_reps`, `facility_rep_assignments`
- `conversations`, `messages`, `notifications`
- `tasks`, `prospects`, `prospector_*` tables
- `websites`, `website_assets`, `generated_media`
- `chat_rooms`, `chat_room_members`, `chat_room_messages`
- `audit_log` (with special insert-only policy)
- And more...

### 4.3 Create RLS Policies ✅

Created tenant isolation policy on each table:

```sql
CREATE POLICY tenant_isolation_{table} ON {table}
    FOR ALL
    USING (
        organization_id = current_org_id()
        OR is_platform_superadmin() = true
        OR current_org_id() IS NULL  -- Allow system operations
    )
    WITH CHECK (
        organization_id = current_org_id()
        OR is_platform_superadmin() = true
        OR current_org_id() IS NULL
    )
```

### 4.4 RLS Test Results ✅

Verified RLS works correctly with non-superuser role:
- ✅ SELECT with matching org: Returns all matching rows
- ✅ SELECT with different org: Returns **0 rows** (blocked)
- ✅ SELECT with superadmin flag: Returns all rows (bypass)
- ✅ INSERT with matching org: Succeeds
- ✅ INSERT with wrong org: **Blocked** by RLS policy

**Files created:**
- `alembic/versions/027_enable_row_level_security.py` ✅

**Note:** Marketing database RLS will be enabled after database consolidation (Phase 6).

---

## Phase 5: Update Application Layer ✅ IN PROGRESS

**Goal:** Integrate RLS with FastAPI.

**Status:** 🔄 In Progress (Started 2026-01-26)

### 5.1 Update Security Module ✅ COMPLETED

Added to `app/core/security.py`:

**New dataclass for organization context:**
```python
@dataclass
class OrganizationContext:
    """Organization context for multi-tenant data access."""
    organization_id: UUID
    organization_name: str
    organization_slug: str
    org_type: str  # 'platform_provider' or 'client'
    member_role: str  # User's role in this organization
    is_platform_superadmin: bool  # Can see all orgs' data

    @property
    def is_platform_provider(self) -> bool:
        return self.org_type == 'platform_provider'

# ClearPath's fixed organization ID
CLEARPATH_ORG_ID = UUID("11111111-1111-1111-1111-111111111111")
```

**New dependency function:**
```python
async def get_current_organization(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_app_db),
) -> OrganizationContext:
    """Get the organization context for the current user."""
    # Looks up organization membership
    # Returns OrganizationContext with all needed info
    # Determines if user is platform superadmin
```

Also added `get_current_organization_optional()` for endpoints that work with or without auth.

### 5.2 Update Database Session ✅ COMPLETED

Added to `app/db/session.py`:

**Core RLS functions:**
```python
def set_rls_context(
    db: Session,
    organization_id: Optional[UUID] = None,
    is_superadmin: bool = False
) -> None:
    """Set PostgreSQL session variables for Row Level Security."""
    if organization_id:
        db.execute(text(f"SET LOCAL app.current_org_id = '{str(organization_id)}'"))
    else:
        db.execute(text("SET LOCAL app.current_org_id = ''"))
    db.execute(text(f"SET LOCAL app.is_platform_superadmin = '{str(is_superadmin).lower()}'"))


def clear_rls_context(db: Session) -> None:
    """Clear RLS session variables."""
    db.execute(text("SET LOCAL app.current_org_id = ''"))
    db.execute(text("SET LOCAL app.is_platform_superadmin = 'false'"))


@contextmanager
def rls_context(db, organization_id, is_superadmin=False):
    """Context manager for RLS-protected database operations."""
    try:
        set_rls_context(db, organization_id, is_superadmin)
        yield db
    finally:
        clear_rls_context(db)
```

### 5.3 Update Route Dependencies 🔄 IN PROGRESS

**How to use RLS in routes (pattern):**

```python
from app.core.security import get_current_organization, OrganizationContext
from app.db.session import get_app_db, set_rls_context

@router.get("/my-data")
async def get_my_data(
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_app_db)
):
    # Set RLS context BEFORE any queries
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)

    # Query automatically filtered by RLS - no manual filtering needed!
    data = db.query(MyModel).all()
    return data
```

**Key changes needed in each route file:**
1. Import `get_current_organization` and `OrganizationContext`
2. Import `set_rls_context` from session
3. Add `org: OrganizationContext = Depends(get_current_organization)` parameter
4. Call `set_rls_context(db, org.organization_id, org.is_platform_superadmin)` before queries
5. Remove any manual filtering by `allowed_campaign_ids` or `allowed_customer_ids`

### 5.4 Remove Legacy Filtering (Pending)

Remove from routes:
- `filter_campaigns_by_user()` function in `analytics_api.py`
- Manual `allowed_campaign_ids` filtering
- Manual `allowed_customer_ids` filtering

**Files to modify:**
- `app/routes/analytics_api.py` - Remove `filter_campaigns_by_user()`
- `app/routes/data_api.py` - Update to use RLS
- `app/routes/llm_api.py` - Update to use RLS
- `app/routes/meta_analyst_api.py` - Update to use RLS
- All other route files with tenant-scoped data

**Note:** The `allowed_campaign_ids` and `allowed_customer_ids` fields on User will remain for now as they're used in the auth response. They will be removed in Phase 7 when the User model is cleaned up.

---

## Phase 6: Database Consolidation ✅ COMPLETED

**Goal:** Merge both databases into `clarion_postgres`.

**Status:** ✅ Completed on 2026-01-27

**Decision:** Use existing `clarion_postgres` as the unified database (less migration work, keeps existing data in place).

### 6.1 Copy App-Only Tables to Marketing DB ✅

Copied 28 app-only tables (with structure and data) via `pg_dump`/`psql`:
- `organizations`, `organization_members`, `organization_google_ads_accounts`, `organization_meta_ads_accounts`
- `audit_log`, `facilities`, `facility_reps`, `lead_messages`, `message_templates`
- `notifications`, `user_email_preferences`, `chat_rooms`, `chat_room_members`, `chat_room_messages`
- `direct_messages`, `conversation_shares`, `contacts`, `assessments`
- `prospector_folders`, `prospector_folder_assignments`, `prospector_custom_columns`, `prospector_custom_column_values`
- `saas_users`, `saas_refresh_tokens`, `saas_oauth_connections`, `saas_billing_events`
- `security_events`, `user_activities`

### 6.2 Migrate Overlapping Tables ✅

14 tables existed in both databases. Used CSV export/import with explicit column matching:
- **Schema fixes required:**
  - `users.allowed_campaign_ids`: Changed from `INT4[]` to `JSONB` in marketing DB (to match app DB)
  - `prospects.search_id`: Changed from `NOT NULL` to nullable (to match app DB)
- **Tables migrated** (app DB is master): `users` (26), `conversations` (266), `messages` (1140), `tasks` (1343), `prospects` (13921), `websites` (1), `website_assets` (3), `campaign_alerts` (4), `generated_media` (49), `facility_rep_assignments` (6), `facility_services` (5), `prospector_searches` (109)
- **Marketing DB is master**: `power_dialer_leads` (6581) - no migration needed

### 6.3 Update Configuration ✅

Updated `app/core/config.py`:
- `APP_DB_*` env vars now default to `POSTGRES_*` values (same database)
- Removed separate app DB validation (no longer a separate database)
- `.env.local` updated: `APP_DB_NAME=clarion_postgres_local`

### 6.4 Update Session Factory ✅

Updated `app/db/session.py`:
- Single `engine` and `SessionLocal` replacing dual engines
- `get_db()` is now the primary dependency function
- `get_marketing_db` and `get_app_db` are aliases to `get_db` for backward compatibility
- `MarketingSessionLocal`, `AppSessionLocal`, `marketing_engine`, `app_engine` are aliases

### 6.5 Enable RLS on All Tables ✅

- Created `current_org_id()` and `is_platform_superadmin()` helper functions in consolidated DB
- Enabled RLS on 81 marketing-only tables (adding to the 20 app tables that already had RLS)
- **Total: 101 tables with RLS enabled**
- All tables have `tenant_isolation_*` policies

### 6.6 RLS Verification ✅

Tested with `app_user` role on marketing tables:
- ✅ Correct org → returns all matching rows (414,942 for keyword_performance)
- ✅ Wrong org → returns **0 rows** (blocked)
- ✅ Superadmin flag → returns all rows (bypass)
- ✅ No context set → allows access (for system operations)

**Consolidated Database Stats:**
- **124 tables** in unified `clarion_postgres_local`
- **101 tables** with RLS enabled and tenant isolation policies
- All data preserved from both source databases

**Files modified:**
- `app/core/config.py` ✅ (APP_DB defaults to POSTGRES settings)
- `app/db/session.py` ✅ (single engine, backward-compatible aliases)
- `.env.local` ✅ (APP_DB_NAME → clarion_postgres_local)
- `scripts/migrations/consolidate_databases.py` ✅ (analysis script)
- `scripts/migrations/consolidate_databases.sh` ✅ (migration script)
- All route files (change `get_app_db` → `get_db`)

---

## Phase 7: Update User Model

**Goal:** Slim down User model, remove legacy fields.

### 7.1 Fields to Remove from User

```python
# Remove these fields (now on Organization or OrganizationMember)
- allowed_campaign_ids  # Replaced by RLS
- allowed_customer_ids  # Replaced by OrganizationMember
- facility_name         # Moved to Organization
- facility_npi          # Moved to Organization
- facility_taxonomy     # Moved to Organization
- facility_address      # Moved to Organization
- facility_phone        # Moved to Organization
- facility_tax_id       # Moved to Organization
- facility_service_codes  # Linked via Organization
```

### 7.2 Keep on User

```python
# Keep these (authentication/identity)
- id
- email
- hashed_password
- full_name
- is_active
- is_superuser  # For emergency access / system admin
- created_at
- updated_at
- last_login
```

**Files to modify:**
- `app/models/sqlalchemy_models.py`
- `alembic/versions/xxx_cleanup_user_model.py`

---

## Critical Files Summary

| File | Changes |
|------|---------|
| `docker-compose.local.yml` | NEW - Local PostgreSQL |
| `app/core/config.py` | Allow local dev, single DB URI |
| `app/db/session.py` | RLS context management |
| `app/core/security.py` | Organization dependencies |
| `app/models/sqlalchemy_models.py` | Organization models, add org_id to all |
| `app/routes/*.py` | Remove legacy filtering, use RLS |
| `alembic/versions/` | 5-6 new migrations |
| `scripts/migrations/migrate_to_multi_tenant.py` | Data migration script |

---

## Testing & Verification Plan

### Local Testing Checklist

1. **Database Setup**
   - [x] Local PostgreSQL container starts
   - [x] Both databases created
   - [x] Production data replicated locally (96 + 39 tables)
   - [x] Migrations run successfully (025, 026)

2. **Organization Creation**
   - [x] ClearPath organization created (ID: 11111111-1111-1111-1111-111111111111)
   - [x] Existing users linked as members (26 users: 9 superadmin, 11 admin, 6 member)
   - [x] Google Ads accounts linked (7 accounts)
   - [x] Meta Ads accounts linked (16 accounts)
   - [ ] Superadmin can see all data

3. **RLS Verification**
   - [x] Client user only sees their org's data (tested with different org context → 0 rows)
   - [x] Superadmin sees all organizations (tested with is_platform_superadmin=true)
   - [x] Direct SQL query respects RLS (verified with non-superuser role)
   - [ ] Learning service can aggregate across orgs (deferred until Phase 5)

4. **API Testing**
   - [ ] Auth endpoints work
   - [ ] Analytics endpoints filter correctly
   - [ ] No cross-tenant data leakage

5. **Data Integrity**
   - [x] organization_id column added to 111 tables
   - [x] All existing data has organization_id backfilled (~4.85M rows)
   - [x] Foreign keys valid (app DB tables have FK to organizations)
   - [x] No orphaned records (verified: 0 NULL organization_ids)

### Commands for Verification

```bash
# Start local environment
docker-compose -f docker-compose.local.yml up -d

# Run migrations
alembic upgrade head

# Seed test data
python scripts/setup/seed_local_db.py

# Run tests
pytest tests/test_multi_tenant.py -v

# Verify RLS
psql -h localhost -p 5433 -U postgres -d clarion_postgres_local
SET app.current_org_id = 'client-org-uuid';
SELECT * FROM campaign_performance;  -- Should only show client's data
```

---

## Rollback Plan

If issues arise during any phase:

1. **RLS can be disabled**: `ALTER TABLE x DISABLE ROW LEVEL SECURITY`
2. **Keep legacy columns during transition**: Don't drop `allowed_campaign_ids` until verified
3. **Dual-database logic preserved**: Can revert session.py changes
4. **Migration reversible**: Each Alembic migration has downgrade()

---

## Implementation Order

1. **Phase 0** - Local dev setup (do first, enables safe testing)
2. **Phase 1** - Organization models (foundation)
3. **Phase 2** - Add organization_id columns (schema prep)
4. **Phase 3** - Data migration (backfill)
5. **Phase 4** - Enable RLS (security)
6. **Phase 5** - Update application layer (integration)
7. **Phase 6** - Database consolidation (cleanup)
8. **Phase 7** - User model cleanup (final)
9. **Phase 8** - Comprehensive integration testing (every feature area)

All phases are implemented and tested locally before any production deployment.

---

## Migration Strategy: Clean Cut (No Compatibility Shims)

Since all changes are tested locally first, we use a **clean migration approach**:

- No compatibility shims or deprecated functions
- No feature flags
- All changes made together, tested thoroughly, then deployed as a complete package

### Local Testing Flow

```
┌─────────────────────────────────────────────────────────────────┐
│  LOCAL ENVIRONMENT                                               │
│                                                                  │
│  1. Spin up local PostgreSQL (docker-compose.local.yml)         │
│  2. Apply all migrations                                         │
│  3. Run data migration script                                    │
│  4. Update all code                                              │
│  5. Run full test suite                                          │
│  6. Manual testing of all features                               │
│  7. Fix any issues found                                         │
│  8. Repeat until everything passes                               │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ Only when fully working
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  PRODUCTION DEPLOYMENT                                           │
│                                                                  │
│  1. Put app in maintenance mode                                  │
│  2. Backup production databases                                  │
│  3. Apply migrations to production                               │
│  4. Run data migration script                                    │
│  5. Deploy new code                                              │
│  6. Verify critical paths                                        │
│  7. Remove maintenance mode                                      │
└─────────────────────────────────────────────────────────────────┘
```

---

## Complete File Change List

Every file that needs modification:

### Database Layer
| File | Change |
|------|--------|
| `app/db/session.py` | Single engine, remove `get_marketing_db`/`get_app_db`, add RLS context setting |
| `app/core/config.py` | Single DATABASE_URI, allow localhost in development |

### Models
| File | Change |
|------|--------|
| `app/models/sqlalchemy_models.py` | Add Organization models, add `organization_id` to ~30 models, slim User model |

### Security
| File | Change |
|------|--------|
| `app/core/security.py` | Add `get_current_organization()` dependency |

### Routes (change `get_app_db` → `get_db`)
| File | Current DB | Changes |
|------|------------|---------|
| `app/routes/auth_api.py` | app_db | → `get_db`, add org context |
| `app/routes/conversation_api.py` | app_db | → `get_db`, add org context |
| `app/routes/notification_api.py` | app_db | → `get_db`, add org context |
| `app/routes/activity_api.py` | app_db | → `get_db`, add org context |
| `app/routes/saas_api.py` | app_db | → `get_db`, add org context |
| `app/routes/saas_billing_api.py` | app_db | → `get_db`, add org context |

### Routes (change `get_marketing_db` → `get_db`, remove manual filtering)
| File | Current DB | Changes |
|------|------------|---------|
| `app/routes/analytics_api.py` | marketing_db | → `get_db`, remove `filter_campaigns_by_user()` |
| `app/routes/data_api.py` | marketing_db | → `get_db`, add org context |
| `app/routes/llm_api.py` | both | → `get_db` only, add org context |
| `app/routes/ml_api.py` | marketing_db | → `get_db`, add org context |
| `app/routes/database_explorer.py` | marketing_db | → `get_db`, add org context |
| `app/routes/meta_analyst_api.py` | both | → `get_db` only, add org context |
| `app/routes/meta_ml_api.py` | marketing_db | → `get_db`, add org context |
| `app/routes/ben_api.py` | marketing_db | → `get_db`, add org context |
| `app/routes/power_dialer_api.py` | marketing_db | → `get_db`, add org context |
| `app/routes/outbound_api.py` | marketing_db | → `get_db`, add org context |

### Workers/Background Tasks
| File | Change |
|------|--------|
| `app/workers/search_term_learning_tasks.py` | Use learning service session (bypasses RLS) |
| `app/workers/*.py` | Update any db session usage |

### Services
| File | Change |
|------|--------|
| Any service accessing `user.facility_*` | Change to access via Organization |

### New Files to Create
| File | Purpose |
|------|---------|
| `docker-compose.local.yml` | Local PostgreSQL container |
| `.env.local` | Local development environment |
| `scripts/setup/seed_local_db.py` | Seed test data |
| `scripts/setup/init_local_postgres.sql` | Initialize local databases |
| `scripts/migrations/migrate_to_multi_tenant.py` | Data migration script |
| `tests/test_multi_tenant.py` | Multi-tenant test suite |
| `alembic/versions/xxx_create_organization_tables.py` | Migration 1 |
| `alembic/versions/xxx_add_organization_id_columns.py` | Migration 2 |
| `alembic/versions/xxx_backfill_organization_ids.py` | Migration 3 |
| `alembic/versions/xxx_enable_rls_policies.py` | Migration 4 |
| `alembic/versions/xxx_consolidate_databases.py` | Migration 5 |
| `alembic/versions/xxx_cleanup_user_model.py` | Migration 6 |

---

## Phase 8: Comprehensive Integration Testing

**Goal:** Verify every feature area works correctly after the multi-tenant migration. All testing is local — nothing touches production.

**Prerequisites:**
- Docker containers running (`docker-compose -f docker-compose.local.yml up -d`)
- Alembic migrations applied through 028
- ClearPath org seeded with test data (users, campaigns, leads, etc.)
- A second "test client" org created to verify tenant isolation

---

### 8.1 Startup & Compilation

Verify the app boots without errors.

- [ ] `python -m py_compile` passes on all modified files
- [ ] FastAPI app starts (`uvicorn app.main:app`) without import errors
- [ ] All route registrations succeed (no missing imports, circular deps)
- [ ] Health check endpoint responds

**How to test:**
```bash
# Compile check all modified files
python3 -c "
import py_compile, glob
for f in glob.glob('app/**/*.py', recursive=True):
    py_compile.compile(f, doraise=True)
print('All files compile OK')
"

# Start the app
ENV_FILE=.env.local uvicorn app.main:app --reload --port 8000
# Verify: no tracebacks in console output
```

---

### 8.2 Authentication & User Management (`auth_api.py`)

- [ ] **POST /auth/register** — Creates user, returns Token with user dict (no `allowed_campaign_ids`/`allowed_customer_ids`)
- [ ] **POST /auth/login** (internal user) — Returns Token with `organization` field containing org id/name/slug/org_type/member_role
- [ ] **POST /auth/login** (SaaS user) — Returns Token with SaaS-specific fields (no org lookup)
- [ ] **POST /auth/login** (invalid creds) — Returns 401
- [ ] **GET /auth/me** — Returns `UserResponse` (no legacy fields)
- [ ] **PATCH /auth/me** — Updates user profile
- [ ] **POST /auth/change-password** — Password change works
- [ ] **POST /auth/forgot-password** — Sends reset email (or silent success)
- [ ] **POST /auth/validate-reset-token** — Token validation
- [ ] **POST /auth/reset-password** — Password reset with valid token
- [ ] **GET /auth/facility-settings** — Returns facility info from Organization (not User)
- [ ] **PUT /auth/facility-settings** — Updates Organization npi/taxonomy/address/phone/tax_id/service_codes
- [ ] **POST /auth/reps** — Admin creates rep account
- [ ] **GET /auth/reps** — Admin lists rep accounts
- [ ] **PUT /auth/reps/{id}** — Admin updates rep
- [ ] **DELETE /auth/reps/{id}** — Admin deletes rep

**Regression risks:** Login response shape changed (frontend expects `allowed_campaign_ids`?), facility settings now hit Organization table.

---

### 8.3 Organization & Multi-Tenant Isolation

- [ ] **ClearPath superadmin** (role=superadmin, org_type=platform_provider) sees ALL orgs' data
- [ ] **ClearPath admin** sees ClearPath org data
- [ ] **Client org user** sees ONLY their org's data
- [ ] **Cross-tenant query** returns 0 rows (set wrong org_id, query campaigns → 0 results)
- [ ] **RLS bypass** works for superadmin (is_platform_superadmin=true)
- [ ] **No org membership** user gets appropriate error (not a 500)

**How to test:**
```sql
-- As ClearPath superadmin
SET app.current_org_id = '11111111-1111-1111-1111-111111111111';
SET app.is_platform_superadmin = 'true';
SELECT count(*) FROM campaign_performance;  -- Should see all rows

-- As client user (wrong org)
SET app.current_org_id = '22222222-2222-2222-2222-222222222222';
SET app.is_platform_superadmin = 'false';
SELECT count(*) FROM campaign_performance;  -- Should see 0 rows
```

---

### 8.4 Analytics & Dashboards (`analytics_api.py`)

- [ ] **GET /analytics/kpi-summary** — Dashboard loads, data filtered by org
- [ ] **GET /analytics/campaigns** — Campaign list shows only org's campaigns
- [ ] **GET /analytics/campaign/{id}** — Campaign detail loads (no `allowed_campaign_ids` check, RLS handles it)
- [ ] **GET /analytics/keywords** — Keyword data filtered by org
- [ ] **GET /analytics/search-terms** — Search term analysis works

**Regression risks:** Removed `allowed_campaign_ids` permission check in campaign detail endpoint. RLS must now handle this.

---

### 8.5 AI Analyst & Conversations (`llm_api.py`, `conversation_api.py`, `call_analysis_api.py`)

- [ ] **POST /llm/insights** — AI insight generation works with RLS context
- [ ] **GET /llm/health** — Health check responds
- [ ] **POST /conversations** — Create conversation
- [ ] **GET /conversations** — List conversations (filtered by org)
- [ ] **GET /conversations/{id}** — Get conversation with messages
- [ ] **POST /conversations/{id}/messages** — Add message to conversation
- [ ] **POST /call-analysis/chat** — Natural language campaign analysis
- [ ] **GET /call-analysis/recommendations** — ML recommendations load

---

### 8.6 B.E.N. Insurance Eligibility (`ben_api.py`)

- [ ] **GET /ben/payers** — Payer list loads
- [ ] **POST /ben/patients** — Patient creation works
- [ ] **POST /ben/eligibility/check** — Eligibility check uses org's NPI/taxonomy (from Organization, not User)
- [ ] **POST /ben/eligibility/batch** — Batch check uses org facility info
- [ ] **POST /ben/insurance/discover** — Insurance discovery uses org facility info
- [ ] **GET /ben/eligibility/history** — History filtered by org
- [ ] **GET /ben/vob/pdf/{id}** — VOB PDF generation works

**Regression risks:** `_get_org_facility_info()` helper must correctly look up Organization via OrganizationMember. If user has no org membership, should gracefully fall back to None values.

---

### 8.7 CRM & Lead Management (`crm_api.py`)

- [ ] **GET /crm/leads** — Lead list filtered by org
- [ ] **POST /crm/leads** — Create lead
- [ ] **GET /crm/leads/{id}** — Lead detail
- [ ] **POST /crm/leads/{id}/eligibility** — Inline eligibility check uses org facility info (from Organization, not User)
- [ ] **GET /crm/enhancements** — CRM enhancements load

**Regression risks:** `crm_api.py:1643-1645` now queries OrganizationMember → Organization for facility info instead of `user.facility_name`.

---

### 8.8 Power Dialer (`auto_dialer_api.py`, `power_dialer_leads_api.py`)

- [ ] **GET /auto-dialer/facilities** — Facility list loads
- [ ] **POST /auto-dialer/facilities/assign-rep** — Rep assignment works
- [ ] **POST /auto-dialer/facilities/remove-rep** — Rep removal works
- [ ] **GET /auto-dialer/queue** — Lead queue loads (filtered by org)
- [ ] **POST /auto-dialer/start** — Dialer session starts
- [ ] **POST /power-dialer-leads/upload** — Lead upload works
- [ ] **GET /power-dialer-leads** — Lead list (filtered by rep's assigned facilities)
- [ ] **GET /power-dialer-leads/stats** — Lead stats load
- [ ] **POST /power-dialer-leads/bulk-assign** — Bulk assignment
- [ ] **POST /power-dialer-leads/bulk-reset** — Bulk status reset

---

### 8.9 Meta Ads (`meta_analyst_api.py`, `meta_leads_api.py`, `meta_api.py`)

- [ ] **GET /meta/accounts** — Meta accounts list (filtered by org)
- [ ] **POST /meta-analyst/insights** — Cross-platform insight generation
- [ ] **POST /meta-analyst/cross-platform** — Cross-platform comparison
- [ ] **POST /meta-leads/sync** — Meta leads sync
- [ ] **POST /meta-leads/webhook** — Webhook lead creation
- [ ] **GET /meta-leads/stats** — Lead stats by facility

---

### 8.10 Notifications & Activity (`notification_api.py`, `activity_api.py`)

- [ ] **GET /notifications** — Notification list (filtered by org)
- [ ] **POST /notifications/preferences** — Email preferences save
- [ ] **POST /notifications/alerts** — Campaign alert creation
- [ ] **GET /activity/user-profile** — User profile loads (no facility_* fields, no allowed_* fields)
- [ ] **GET /activity/dashboard** — Activity dashboard loads

**Regression risks:** `UserDetailedProfileResponse` removed 8 fields. Frontend must not expect `facility_name`, `facility_npi`, `allowed_campaign_ids`, etc.

---

### 8.11 Additional Route Areas

- [ ] **Database Explorer** (`/database`) — Table browsing works with RLS
- [ ] **Data Validation** (`/validation`) — Validation endpoints work
- [ ] **Outbound Calling** (`/outbound`) — Outbound calls work
- [ ] **Messenger** (`/messenger`) — SMS messaging works
- [ ] **Message Templates** (`/message-templates`) — Template CRUD works
- [ ] **Prospector** (`/prospector`) — Prospector features work
- [ ] **Search Term Optimizer** (`/search-term-optimizer`) — Optimizer works
- [ ] **SaaS Management** (`/saas`) — SaaS admin features work
- [ ] **Website Builder** (`/website`) — Website builder works
- [ ] **ML Endpoints** (`/ml`) — ML model endpoints work
- [ ] **Manual Actions** (`/manual-actions`) — Action tracking works
- [ ] **Change History** (`/change-history`) — Change tracking works
- [ ] **Visual Patterns** (`/visual-patterns`) — Visual analysis works

---

### 8.12 Frontend Compatibility Check

The following API response shapes changed. The frontend must be checked:

| Endpoint | Change | Frontend Impact |
|----------|--------|-----------------|
| `POST /auth/login` | `user` dict now has `organization` instead of `allowed_campaign_ids`/`allowed_customer_ids` | Auth context/store needs update |
| `POST /auth/register` | `user` dict no longer has `allowed_campaign_ids`/`allowed_customer_ids` | Registration flow |
| `GET /auth/me` | `UserResponse` no longer has `allowed_campaign_ids`/`allowed_customer_ids` | Profile display |
| `GET /auth/facility-settings` | Same response shape, but data comes from Organization | Should be transparent |
| `GET /activity/user-profile` | Removed `facility_*` and `allowed_*` fields | Activity dashboard |

---

### 8.13 Error Handling & Edge Cases

- [ ] User with no org membership → login succeeds but `organization: null` in response
- [ ] User with no org membership → facility settings returns `is_configured: false`
- [ ] User with no org membership → B.E.N. eligibility uses env defaults (not crash)
- [ ] Expired JWT token → 401 Unauthorized
- [ ] Invalid org_id in RLS context → no data returned (not error)
- [ ] Database connection failure → proper 500 error with logging

---

### Phase 8 Test Execution Order

1. **8.1** Startup — must pass before anything else
2. **8.2** Auth — login/register are the gateway to all other tests
3. **8.3** Tenant isolation — core security guarantee
4. **8.12** Frontend compatibility — identify breaking changes early
5. **8.4-8.11** Feature areas — test in any order
6. **8.13** Edge cases — last, after happy paths work

---

## Production Deployment Checklist

When local testing is complete:

```bash
# 1. Put in maintenance mode
# (Update frontend to show maintenance message)

# 2. Backup databases
pg_dump -h clarion-postgres.xxx.rds.amazonaws.com -U postgres clarion_postgres > backup_marketing.sql
pg_dump -h clarion-postgres.xxx.rds.amazonaws.com -U postgres clearpath_app_db > backup_app.sql

# 3. Apply migrations
alembic upgrade head

# 4. Run data migration
python scripts/migrations/migrate_to_multi_tenant.py --production

# 5. Deploy new code
git push origin main
# (Trigger deployment pipeline)

# 6. Verify critical paths
# - Login works
# - Dashboard loads
# - No errors in logs

# 7. Remove maintenance mode
```

---

## Future Scaling Considerations

The single database + RLS approach is optimized for 1-10 tenants but can scale further:

| Tenants | Concern | Mitigation |
|---------|---------|------------|
| 10-50 | Table sizes grow | Proper indexing on `organization_id`, partitioning |
| 50-100 | Noisy neighbor problems | Connection pooling limits per org |
| 100-500 | Single RDS instance limits | Vertical scaling, read replicas |
| 500+ | Single database bottleneck | Consider sharding or database-per-tenant |

The schema we're designing works for all scaling options - `organization_id` becomes the routing/partition key if needed later.

---

**Last Updated:** 2026-01-27
**Status:** Implementation In Progress - Phase 0-7 Complete (local). Production deployment pending.

---

## Implementation Progress

| Phase | Status | Date Completed |
|-------|--------|----------------|
| Phase 0: Local Dev Setup | ✅ Complete | 2026-01-26 |
| Phase 1: Organization Models | ✅ Complete | 2026-01-26 |
| Phase 2: Add organization_id | ✅ Complete | 2026-01-26 |
| Phase 3: Data Migration | ✅ Complete | 2026-01-26 |
| Phase 4: Enable RLS | ✅ Complete | 2026-01-26 |
| Phase 5: Application Layer | ✅ Complete | 2026-01-27 |
| Phase 6: DB Consolidation | ✅ Complete | 2026-01-27 |
| Phase 7: User Model Cleanup | ✅ Complete | 2026-01-27 |
| Phase 8: Integration Testing | ⬜ Pending | - |

### Phase 5 Progress Detail

| Task | Status | Notes |
|------|--------|-------|
| 5.1 Security module | ✅ Complete | `OrganizationContext`, `get_current_organization()` |
| 5.2 Session module | ✅ Complete | `set_rls_context()`, `rls_context()` |
| 5.3 Routes - App DB | ✅ Complete | `notification_api.py` updated as example |
| 5.3 Routes - All routes | ✅ Complete | 36 route files updated via automation script |
| 5.4 Remove legacy filtering | ✅ Complete | `allowed_campaign_ids`/`allowed_customer_ids` filtering removed |

### Phase 7 Progress Detail

| Task | Status | Notes |
|------|--------|-------|
| 7.1 Remove legacy User fields | ✅ Complete | 9 fields removed from `sqlalchemy_models.py` |
| 7.2 Update auth_api.py | ✅ Complete | Org info in login response, facility settings → Organization |
| 7.3 Alembic migration | ✅ Complete | `028_remove_legacy_user_fields.py` |
| 7.4 Update references | ✅ Complete | `ben_api.py`, `crm_api.py`, `analytics_api.py`, `activity_api.py`, `security.py` |

**Files modified in Phase 7:**
- `app/models/sqlalchemy_models.py` - Removed 9 legacy fields from User
- `app/routes/auth_api.py` - Organization info in login, facility settings → Organization model
- `app/routes/ben_api.py` - Facility info from Organization via `_get_org_facility_info()`
- `app/routes/crm_api.py` - Facility info from Organization
- `app/routes/activity_api.py` - Removed legacy field references from response model
- `app/routes/analytics_api.py` - Removed `allowed_campaign_ids` filtering (RLS handles it)
- `app/core/security.py` - Removed `allowed_campaign_ids`/`allowed_customer_ids` from UnifiedUser
- `alembic/versions/028_remove_legacy_user_fields.py` - Column drops migration
- `scripts/utils/update_user_permissions.py` - Marked as deprecated

### Branch: `feature/multi-tenant-migration`

All work is being done on this feature branch and tested locally before production deployment.

### ClearPath Organization ID

The fixed UUID for ClearPath Solutions organization is:
```
11111111-1111-1111-1111-111111111111
```
This ID is consistent across local and production environments.
