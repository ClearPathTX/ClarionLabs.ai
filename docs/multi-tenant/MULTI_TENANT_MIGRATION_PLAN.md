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

## Phase 0: Local Development Environment Setup

**Goal:** Enable safe local testing without affecting production.

### 0.1 Add Local PostgreSQL to Docker Compose

Create `docker-compose.local.yml` with:
- PostgreSQL 14 container (port 5433 to avoid conflicts)
- Initialization script to create both databases
- Volume for data persistence

### 0.2 Modify Config for Local Development

Update `app/core/config.py`:
- Add `ENVIRONMENT` check (development vs production)
- Allow localhost connections when `ENVIRONMENT=development`
- Keep production validation intact

### 0.3 Create Local Environment File

Create `.env.local` with:
```ini
ENVIRONMENT=development
POSTGRES_SERVER=localhost
POSTGRES_PORT=5433
POSTGRES_DB=clarion_postgres_local
APP_DB_SERVER=localhost
APP_DB_PORT=5433
APP_DB_NAME=clearpath_app_local
```

### 0.4 Database Seeding Script

Create `scripts/setup/seed_local_db.py`:
- Copy sample data structure (not PHI)
- Create test organizations
- Create test users with various roles

**Files to modify/create:**
- `docker-compose.local.yml` (new)
- `app/core/config.py` (modify)
- `.env.local` (new)
- `scripts/setup/seed_local_db.py` (new)
- `scripts/setup/init_local_postgres.sql` (new)

---

## Phase 1: Create Organization Models

**Goal:** Add new tables for multi-tenant structure.

### 1.1 New SQLAlchemy Models

Add to `app/models/sqlalchemy_models.py`:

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

### 1.2 Alembic Migration

Create migration: `alembic/versions/xxx_create_organization_tables.py`

**Files to modify:**
- `app/models/sqlalchemy_models.py`
- `alembic/versions/` (new migration)

---

## Phase 2: Add organization_id to Existing Tables

**Goal:** Add tenant foreign key to all data tables.

### 2.1 Marketing Data Tables

Add `organization_id UUID REFERENCES organizations(id)` to:
- `campaign_performance`
- `keyword_performance`
- `search_term_performance`
- `ad_group_performance`
- `ads_performance`
- `call_level_data`
- `crm_enhancement`
- `ad_group_performance`
- `conversion_actions`

### 2.2 Meta Ads Tables

Add `organization_id` to:
- `meta_ads_accounts`
- `meta_ads_campaigns`
- `meta_ads_ad_sets`
- `meta_ads_ads`
- `meta_ads_insights_daily`
- `meta_ads_insights_demographics`

### 2.3 Power Dialer & B.E.N. Tables

Add `organization_id` to:
- `power_dialer_leads`
- `facilities`
- `ben_patients`
- `ben_eligibility_checks`
- `ben_insurance_policies`

### 2.4 App Tables

Add `organization_id` to:
- `conversations`
- `notifications`
- `campaign_alerts`
- `tasks`

### 2.5 Learning Tables

Add `organization_id` to:
- `search_term_learnings` (nullable for global/industry tiers)

### 2.6 Create Indexes

```sql
CREATE INDEX idx_campaign_performance_org ON campaign_performance(organization_id);
CREATE INDEX idx_keyword_performance_org ON keyword_performance(organization_id);
-- etc. for all tables
```

**Files to modify:**
- `app/models/sqlalchemy_models.py` (add organization_id to all models)
- `alembic/versions/` (new migration for adding columns)

---

## Phase 3: Data Migration

**Goal:** Backfill organization_id for all existing data.

### 3.1 Create ClearPath Organization

```sql
INSERT INTO organizations (id, name, slug, org_type, industry, status)
VALUES (
    'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx',  -- Fixed UUID for ClearPath
    'ClearPath Solutions',
    'clearpath',
    'platform_provider',
    'marketing_agency',
    'active'
);
```

### 3.2 Link Existing Google Ads Accounts

```sql
-- Create OrganizationGoogleAdsAccount records for each customer_id
INSERT INTO organization_google_ads_accounts (organization_id, customer_id, customer_name)
SELECT
    'clearpath-uuid',
    DISTINCT customer_id,
    customer_name
FROM campaign_performance;
```

### 3.3 Link Existing Meta Ads Accounts

```sql
INSERT INTO organization_meta_ads_accounts (organization_id, account_id, account_name)
SELECT
    'clearpath-uuid',
    id,
    name
FROM meta_ads_accounts;
```

### 3.4 Backfill organization_id on Data Tables

```sql
-- Set all existing data to ClearPath organization
UPDATE campaign_performance SET organization_id = 'clearpath-uuid';
UPDATE keyword_performance SET organization_id = 'clearpath-uuid';
UPDATE meta_ads_campaigns SET organization_id = 'clearpath-uuid';
-- etc.
```

### 3.5 Migrate Existing Users

```sql
-- Create OrganizationMember records for existing users
INSERT INTO organization_members (organization_id, user_id, role)
SELECT
    'clearpath-uuid',
    id,
    CASE
        WHEN is_superuser THEN 'superadmin'
        WHEN role = 'clearpath_employee' THEN 'admin'
        ELSE 'member'
    END
FROM users;
```

**Files to create:**
- `scripts/migrations/migrate_to_multi_tenant.py`
- `alembic/versions/xxx_backfill_organization_ids.py`

---

## Phase 4: Enable Row Level Security

**Goal:** Database-enforced tenant isolation.

### 4.1 Create Database Roles

```sql
-- Application role (used by FastAPI)
CREATE ROLE app_user;

-- Learning service role (bypasses RLS for aggregation)
CREATE ROLE app_learning_service;
```

### 4.2 Enable RLS on Tables

```sql
ALTER TABLE campaign_performance ENABLE ROW LEVEL SECURITY;
ALTER TABLE keyword_performance ENABLE ROW LEVEL SECURITY;
ALTER TABLE meta_ads_campaigns ENABLE ROW LEVEL SECURITY;
-- etc.
```

### 4.3 Create RLS Policies

```sql
-- Tenant isolation policy
CREATE POLICY tenant_isolation ON campaign_performance
    FOR ALL
    TO app_user
    USING (
        organization_id = current_setting('app.current_org_id')::UUID
        OR current_setting('app.is_platform_superadmin')::BOOLEAN = true
    );

-- Learning aggregation policy (read-only, all orgs)
CREATE POLICY learning_aggregation ON search_term_performance
    FOR SELECT
    TO app_learning_service
    USING (true);
```

**Files to create:**
- `alembic/versions/xxx_enable_rls_policies.py`
- `scripts/sql/create_rls_policies.sql`

---

## Phase 5: Update Application Layer

**Goal:** Integrate RLS with FastAPI.

### 5.1 Update Security Module

Modify `app/core/security.py`:

```python
async def get_current_organization(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Tuple[Organization, bool]:
    """Get user's organization and superadmin status."""

    membership = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == current_user.id,
        OrganizationMember.status == 'active'
    ).first()

    if not membership:
        raise HTTPException(status_code=403, detail="No organization membership")

    org = db.query(Organization).get(membership.organization_id)

    is_platform_superadmin = (
        org.org_type == 'platform_provider'
        and membership.role in ['superadmin', 'admin']
    )

    return org, is_platform_superadmin
```

### 5.2 Update Database Session

Modify `app/db/session.py`:

```python
def get_db_with_tenant(
    org_id: UUID,
    is_superadmin: bool = False
):
    """Get database session with RLS context set."""
    db = SessionLocal()
    try:
        db.execute(text(f"SET app.current_org_id = '{org_id}'"))
        db.execute(text(f"SET app.is_platform_superadmin = {is_superadmin}"))
        yield db
    finally:
        db.close()


def get_db_for_learning():
    """Get database session for learning service (bypasses RLS)."""
    # Uses app_learning_service role
    db = LearningSessionLocal()
    try:
        yield db
    finally:
        db.close()
```

### 5.3 Update Route Dependencies

Update all routes to use new tenant context:

```python
@router.get("/campaigns")
async def get_campaigns(
    org_context: Tuple[Organization, bool] = Depends(get_current_organization),
    db: Session = Depends(get_db)
):
    org, is_superadmin = org_context

    # Set RLS context
    db.execute(text(f"SET app.current_org_id = '{org.id}'"))
    db.execute(text(f"SET app.is_platform_superadmin = {is_superadmin}"))

    # Query automatically filtered by RLS
    campaigns = db.query(CampaignPerformance).all()
    return campaigns
```

### 5.4 Remove Legacy Filtering

Remove from routes:
- `filter_campaigns_by_user()` function
- Manual `allowed_campaign_ids` filtering
- Manual `allowed_customer_ids` filtering

**Files to modify:**
- `app/core/security.py`
- `app/db/session.py`
- `app/routes/analytics_api.py`
- `app/routes/data_api.py`
- `app/routes/llm_api.py`
- `app/routes/meta_analyst_api.py`
- All other route files

---

## Phase 6: Database Consolidation

**Goal:** Merge both databases into `clarion_postgres`.

**Decision:** Use existing `clarion_postgres` as the unified database (less migration work, keeps existing data in place).

### 6.1 Migration Strategy

1. Create all app tables (`users`, `conversations`, `notifications`, etc.) in `clarion_postgres`
2. Migrate data from `clearpath_app_db` → `clarion_postgres`
3. Update connection config to single DATABASE_URI pointing to `clarion_postgres`
4. Remove dual-database logic from session.py
5. Deprecate `clearpath_app_db` (keep as backup initially)

### 6.2 Update Configuration

Modify `app/core/config.py`:
- Single `DATABASE_URI` instead of two
- Remove `APP_DATABASE_URI`

### 6.3 Update Session Factory

Modify `app/db/session.py`:
- Single engine and SessionLocal
- Remove `get_marketing_db()` and `get_app_db()` distinction
- Keep `get_db()` as single entry point

**Files to modify:**
- `app/core/config.py`
- `app/db/session.py`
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
   - [ ] Local PostgreSQL container starts
   - [ ] Both databases created
   - [ ] Migrations run successfully

2. **Organization Creation**
   - [ ] ClearPath organization created
   - [ ] Existing users linked as members
   - [ ] Superadmin can see all data

3. **RLS Verification**
   - [ ] Client user only sees their org's data
   - [ ] Superadmin sees all organizations
   - [ ] Direct SQL query respects RLS
   - [ ] Learning service can aggregate across orgs

4. **API Testing**
   - [ ] Auth endpoints work
   - [ ] Analytics endpoints filter correctly
   - [ ] No cross-tenant data leakage

5. **Data Integrity**
   - [ ] All existing data has organization_id
   - [ ] Foreign keys valid
   - [ ] No orphaned records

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

## Feature Testing Checklist

Before production deployment, verify ALL of these work:

### Authentication & Users
- [ ] User registration
- [ ] User login
- [ ] Password reset
- [ ] User profile update

### Organization & Multi-Tenancy
- [ ] ClearPath superadmin sees all orgs' data
- [ ] ClearPath admin sees all orgs' data
- [ ] ClearPath member sees only ClearPath data
- [ ] Client user sees only their org's data
- [ ] Direct SQL query respects RLS

### Analytics & Dashboards
- [ ] KPI dashboard loads
- [ ] Campaign list filtered by org
- [ ] Keyword performance filtered by org
- [ ] Search term analysis works

### AI Features
- [ ] AI Analyst queries work
- [ ] Conversations save/load
- [ ] Message history persists

### Meta Ads
- [ ] Meta accounts list by org
- [ ] Meta campaign sync
- [ ] Meta insights display

### B.E.N. (Insurance Eligibility)
- [ ] Patient creation (uses org's NPI/taxonomy)
- [ ] Eligibility checks work
- [ ] Benefits display correctly

### Power Dialer
- [ ] Leads list by org
- [ ] Lead assignment
- [ ] Call tracking

### Notifications & Alerts
- [ ] Notifications display
- [ ] Campaign alerts trigger
- [ ] Email preferences save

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

**Last Updated:** 2026-01-23
**Status:** Planning Complete - Ready for Implementation
