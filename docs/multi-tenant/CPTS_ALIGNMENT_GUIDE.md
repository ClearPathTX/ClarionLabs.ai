# CPTS Backend Alignment Guide

**Date:** 2026-02-18
**Branch:** `SaaS_development`
**Context:** ClarionLabs.ai now handles ALL OAuth flows for all 5 platforms (Google Ads, GA4, Salesforce, CTM, Meta Ads). CPTS Backend becomes a **worker-only** codebase — Celery workers that pull data from external APIs. No tenant-facing API endpoints remain.

**How it works now:**
1. Tenant connects a platform via ClarionLabs.ai OAuth (or CTM API key connect)
2. ClarionLabs.ai stores encrypted tokens in `organization_oauth_connections`
3. ClarionLabs.ai runs account/property discovery and writes to `organization_google_ads_accounts` / `organization_ga4_accounts` / `organization_meta_ads_accounts`
4. ClarionLabs.ai creates `data_sync_jobs` records with `status='pending'`
5. CPTS `process_pending_backfills` polls every 5 min, picks up pending jobs, runs data pulls
6. CPTS fan-out dispatchers run on schedule for ongoing daily syncs

**This document covers everything that needs to change in CPTS `SaaS_development` before deployment.**

---

## 1. Encryption Alignment (CRITICAL)

### Problem

ClarionLabs.ai encrypts OAuth tokens using the `ENCRYPTION_KEY` env var **directly** as a pre-generated Fernet key:

```python
# ClarionLabs.ai — app/core/encryption.py
from cryptography.fernet import Fernet
fernet = Fernet(settings.ENCRYPTION_KEY.encode())
```

CPTS derives the Fernet key via SHA-256 hashing:

```python
# CPTS — app/core/encryption_service.py (current)
import hashlib, base64
key_bytes = hashlib.sha256(encryption_key.encode()).digest()
fernet_key = base64.urlsafe_b64encode(key_bytes)
self._fernet = Fernet(fernet_key)
```

**Result:** Tokens encrypted by ClarionLabs.ai CANNOT be decrypted by CPTS. This breaks all data pulls.

### Fix

Update CPTS `encryption_service.py` to use the key directly (no hashing):

```python
# BEFORE (broken):
key_bytes = hashlib.sha256(encryption_key.encode()).digest()
fernet_key = base64.urlsafe_b64encode(key_bytes)
self._fernet = Fernet(fernet_key)

# AFTER (aligned):
self._fernet = Fernet(encryption_key.encode())
```

### Env Var Change

- The env var name in CPTS is currently `TOKEN_ENCRYPTION_KEY`
- ClarionLabs.ai uses `ENCRYPTION_KEY`
- **Action:** Either rename `TOKEN_ENCRYPTION_KEY` → `ENCRYPTION_KEY` in CPTS config, OR add `ENCRYPTION_KEY` as an alias that takes priority
- **The value must be the same** as ClarionLabs.ai's `ENCRYPTION_KEY` — a pre-generated Fernet-compatible key (44 chars, base64url-encoded)
- This value will be provided when deploying; find it in AWS Secrets Manager under `clearpath/prod/env` → `ENCRYPTION_KEY`

### Verification

After the change, verify that CPTS can decrypt a token encrypted by ClarionLabs.ai:
```python
from cryptography.fernet import Fernet
key = "THE_ENCRYPTION_KEY_VALUE"
f = Fernet(key.encode())
# Test: f.decrypt(some_encrypted_token_from_organization_oauth_connections)
```

### Key Rotation Support

ClarionLabs.ai supports key rotation via `ENCRYPTION_KEY_PREVIOUS`. If CPTS has similar logic, align it the same way. If not, it's fine — just ensure the primary key matches.

---

## 2. Google Ads Table Alignment

### Problem

CPTS `SaaS_development` uses `organization_google_ads_customers` but the production database has `organization_google_ads_accounts`.

### Fix

Find and replace ALL references across the CPTS codebase:

| Find | Replace With |
|------|-------------|
| `organization_google_ads_customers` | `organization_google_ads_accounts` |
| `OrganizationGoogleAdsCustomer` | `OrganizationGoogleAdsAccount` |

### Production Table Schema

The table `organization_google_ads_accounts` in production has these columns:

```
id                          VARCHAR(36) PK (UUID)
organization_id             VARCHAR(36) FK → organizations.id (CASCADE)
customer_id                 BIGINT NOT NULL
customer_name               VARCHAR(255)
refresh_token               TEXT (encrypted — legacy, may not be used)
access_token                TEXT (encrypted — legacy, may not be used)
connected_at                TIMESTAMP
last_sync                   TIMESTAMP
is_active                   BOOLEAN DEFAULT true

-- Sync tracking columns (added by migration 048):
sync_enabled                BOOLEAN DEFAULT true
last_sync_at                TIMESTAMP
last_sync_status            VARCHAR(50)
last_sync_error             TEXT
historical_sync_status      VARCHAR(50) DEFAULT 'pending'
historical_sync_completed_at TIMESTAMP
consecutive_failures        INTEGER DEFAULT 0
```

**Unique constraint:** `uq_org_gads_org_customer` on `(organization_id, customer_id)`
**Index:** on `organization_id`

### Model Update

Update the CPTS model to match this schema exactly. Key differences from what CPTS `SaaS_development` may have:
- Column `customer_id` is `BigInteger`, NOT `String`
- The table name is `organization_google_ads_accounts`, NOT `organization_google_ads_customers`
- Sync tracking columns exist (if CPTS's `_update_sync_tracking()` helper writes to these, make sure it matches)

### Where to check

Search the entire CPTS codebase for:
- `organization_google_ads_customers` (table name)
- `OrganizationGoogleAdsCustomer` (model class name)
- Any SQLAlchemy model definition for this table
- Any raw SQL or query referencing this table
- Import statements

All must be updated.

---

## 3. Add `OrganizationGA4Account` Model

### Background

ClarionLabs.ai migration 049 creates a new `organization_ga4_accounts` table. CPTS workers need a matching SQLAlchemy model to:
- Know which GA4 properties to pull data for
- Update sync tracking after each job (`_update_sync_tracking()`)

### Table Schema

```sql
CREATE TABLE organization_ga4_accounts (
    id                          VARCHAR(36) PRIMARY KEY,
    organization_id             VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    property_id                 VARCHAR(50) NOT NULL,
    property_name               VARCHAR(255),
    account_id                  VARCHAR(50),
    account_name                VARCHAR(255),
    connected_at                TIMESTAMP DEFAULT NOW(),
    is_active                   BOOLEAN DEFAULT true,

    -- Sync tracking
    sync_enabled                BOOLEAN DEFAULT true,
    last_sync_at                TIMESTAMP,
    last_sync_status            VARCHAR(50),
    last_sync_error             TEXT,
    historical_sync_status      VARCHAR(50) DEFAULT 'pending',
    historical_sync_completed_at TIMESTAMP,
    consecutive_failures        INTEGER DEFAULT 0
);

-- Indexes
CREATE INDEX ix_ga4_accounts_org ON organization_ga4_accounts(organization_id);
CREATE UNIQUE INDEX uq_org_ga4_org_property ON organization_ga4_accounts(organization_id, property_id);
```

### SQLAlchemy Model

Add this model to wherever CPTS defines its organization models:

```python
class OrganizationGA4Account(Base):
    __tablename__ = "organization_ga4_accounts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id = Column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    property_id = Column(String(50), nullable=False)
    property_name = Column(String(255), nullable=True)
    account_id = Column(String(50), nullable=True)
    account_name = Column(String(255), nullable=True)
    connected_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)

    # Sync tracking
    sync_enabled = Column(Boolean, default=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_sync_status = Column(String(50), nullable=True)
    last_sync_error = Column(Text, nullable=True)
    historical_sync_status = Column(String(50), default='pending')
    historical_sync_completed_at = Column(DateTime, nullable=True)
    consecutive_failures = Column(Integer, default=0)

    __table_args__ = (
        UniqueConstraint('organization_id', 'property_id', name='uq_org_ga4_org_property'),
    )
```

### Update `_update_sync_tracking()`

If CPTS has a helper that updates sync tracking after jobs complete, add GA4 support:

```python
# In the sync tracking helper:
if platform == "ga4":
    account = db.query(OrganizationGA4Account).filter(
        OrganizationGA4Account.organization_id == organization_id,
        OrganizationGA4Account.property_id == account_id,
    ).first()
    if account:
        account.last_sync_at = datetime.utcnow()
        account.last_sync_status = status  # 'completed' or 'failed'
        account.last_sync_error = error_message if status == 'failed' else None
        if status == 'completed':
            account.consecutive_failures = 0
        else:
            account.consecutive_failures = (account.consecutive_failures or 0) + 1
```

### Update `process_pending_backfills()`

Ensure this task handles `platform='ga4'` jobs. It likely already does if it dispatches by platform generically, but verify.

---

## 4. Remove OAuth Routes

### Why

ClarionLabs.ai now handles all OAuth flows. CPTS OAuth routes are dead code that could cause confusion or security issues if accidentally called.

### Routes to Remove

| Route | Method | Purpose (now in ClarionLabs.ai) |
|-------|--------|--------------------------------|
| `/saas/oauth/google-ads/authorize` | GET | Google Ads OAuth start |
| `/saas/oauth/google-ads/callback` | GET | Google Ads OAuth callback |
| `/saas/oauth/ga4/authorize` | GET | GA4 OAuth start |
| `/saas/oauth/ga4/callback` | GET | GA4 OAuth callback |
| `/saas/oauth/salesforce/authorize` | GET | Salesforce OAuth start |
| `/saas/oauth/salesforce/callback` | GET | Salesforce OAuth callback |
| `/saas/ctm/connect` | POST | CTM API key connect |

### How to Remove

1. Find the route file(s) that define these endpoints
2. Delete the route functions (or the entire file if it only contains OAuth routes)
3. Remove the router import/include from `main.py`
4. Delete any OAuth-specific service classes that are no longer needed:
   - `SaaSOAuthService` (or similar — handles OAuth URL generation / token exchange)
   - `RedisOAuthService` (or similar — handles CSRF state)
5. Remove `saas_auth.py` / `get_current_saas_user` if no other routes use it

### What to Keep

- **All data pull services** — `SaaSAdGroupPerformancePullService`, `SaaSGA4DataPullService`, `SaasSalesforceDataPullService`, `SaasCTMDataPullService`
- **All Celery tasks** — `process_pending_backfills`, fan-out dispatchers, data pull tasks
- **Organization models** — needed by workers to read tokens and accounts
- **Token decryption** — `encryption_service.py` (after fix from Section 1)

---

## 5. Remove JWT Validation

### Why

CPTS no longer serves any tenant-facing API endpoints. There is nothing for a JWT to protect.

### What to Remove

- `app/core/saas_auth.py` (or equivalent) — the `get_current_saas_user` dependency that validates ClarionLabs.ai-issued JWTs
- The `SAAS_JWT_SECRET` env var can be removed from CPTS config (but leave it in Secrets Manager since ClarionLabs.ai still uses it)

### What if CPTS has non-OAuth routes that use JWT auth?

If there are any remaining API routes (health check, internal admin, etc.) that use `get_current_saas_user`, either:
- Remove the auth requirement if they're internal-only
- Or keep `saas_auth.py` for just those routes

The goal is to remove JWT validation only where it was supporting the now-deleted OAuth routes.

---

## 6. Verify `organization_oauth_connections` Model

### Why

CPTS workers read tokens from this table. The model must match what ClarionLabs.ai writes.

### Key Columns CPTS Must Have in Its Model

```python
class OrganizationOAuthConnection(Base):
    __tablename__ = "organization_oauth_connections"

    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    connected_by_user_id = Column(Integer, nullable=True)
    service = Column(String(50), nullable=False)  # 'google_ads', 'ga4', 'salesforce', 'ctm', 'meta_ads'
    access_token_encrypted = Column(Text, nullable=True)
    refresh_token_encrypted = Column(Text, nullable=True)
    token_expires_at = Column(DateTime, nullable=True)
    account_id = Column(String(255), nullable=True)
    account_name = Column(String(255), nullable=True)
    scopes = Column(JSON, nullable=True)
    is_connected = Column(Boolean, default=False)
    is_healthy = Column(Boolean, default=True)
    connected_at = Column(DateTime, nullable=True)
    last_refresh_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=True)
```

### Token Access Methods

ClarionLabs.ai stores tokens using helper methods that encrypt automatically:

```python
def set_access_token(self, token: str):
    self.access_token_encrypted = encrypt_token(token)

def get_access_token(self) -> str:
    if is_encrypted(self.access_token_encrypted):
        return decrypt_token(self.access_token_encrypted)
    return self.access_token_encrypted

def set_refresh_token(self, token: str):
    self.refresh_token_encrypted = encrypt_token(token)

def get_refresh_token(self) -> str:
    if is_encrypted(self.refresh_token_encrypted):
        return decrypt_token(self.refresh_token_encrypted)
    return self.refresh_token_encrypted
```

CPTS should have matching helper methods (or equivalent decrypt logic in its services).

### Token Format

All tokens are encrypted with Fernet. The encrypted format starts with `gAAAAA` (base64 Fernet token prefix). The `is_encrypted()` check looks for this prefix. If a token doesn't match, it's treated as plaintext (legacy/fallback).

---

## 7. Verify `data_sync_jobs` Model

### Why

ClarionLabs.ai creates jobs. CPTS reads and updates them. The model must match.

### Key Columns

```python
class DataSyncJob(Base):
    __tablename__ = "data_sync_jobs"

    id = Column(String(36), primary_key=True)
    organization_id = Column(String(36), ForeignKey("organizations.id"), nullable=False)
    platform = Column(String(50), nullable=False)       # 'google_ads', 'ga4', 'salesforce', 'ctm', 'meta_ads'
    job_type = Column(String(50), nullable=False)        # 'historical_backfill', 'manual', 'daily'
    account_id = Column(String(255), nullable=True)      # Platform-specific account ID
    status = Column(String(50), default='pending')       # 'pending', 'running', 'completed', 'failed'
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    processed_items = Column(Integer, default=0)
    total_items = Column(Integer, nullable=True)
    failed_items = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    error_details = Column(JSON, nullable=True)
    progress_details = Column(JSON, nullable=True)
    date_start = Column(Date, nullable=True)
    date_end = Column(Date, nullable=True)
    retry_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)
    worker_codebase = Column(String(50), nullable=True)  # 'cpts' or 'meta_pipeline'
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=True)
```

### Worker Codebase Filter

When CPTS picks up jobs in `process_pending_backfills`, filter by:
```python
DataSyncJob.worker_codebase == 'cpts'
```

ClarionLabs.ai sets `worker_codebase='cpts'` for Google Ads, GA4, Salesforce, and CTM jobs. Meta Ads jobs are set to `worker_codebase='meta_pipeline'`.

If CPTS currently doesn't filter on `worker_codebase`, add this filter to avoid picking up Meta Ads jobs.

---

## 8. Env Var Summary

### Remove (no longer needed)

| Var | Reason |
|-----|--------|
| `SAAS_JWT_SECRET` | No JWT validation needed |
| `TEST_SAAS_CLIENT_ID` | OAuth now in ClarionLabs.ai |
| `TEST_SAAS_CLIENT_SECRET` | OAuth now in ClarionLabs.ai |
| `GOOGLE_ADS_DEVELOPER_TOKEN` | Only needed for OAuth/discovery (in ClarionLabs.ai). Workers use the token from `organization_oauth_connections`. **WAIT** — check if CPTS data pull services need the developer token for API calls. If `GoogleAdsClient` requires it for data pulls too, KEEP it. |

### Rename / Align

| Current CPTS Var | New Var | Value Source |
|-----------------|---------|-------------|
| `TOKEN_ENCRYPTION_KEY` | `ENCRYPTION_KEY` | Same value as ClarionLabs.ai (from Secrets Manager `clearpath/prod/env`) |

### Keep (still needed by workers)

| Var | Used By |
|-----|---------|
| `DATABASE_URL` | All models/queries |
| `REDIS_URL` / `CELERY_BROKER_URL` | Celery workers |
| `GOOGLE_ADS_DEVELOPER_TOKEN` | **Only if** `GoogleAdsClient` requires it for data pull queries (not just OAuth). Check this. |
| `GOOGLE_ADS_LOGIN_CUSTOMER_ID` | **Only if** needed for MCC-based queries during data pulls |

---

## 9. Migration Policy

### DO NOT create new migrations in CPTS

ClarionLabs.ai owns all database migrations via Alembic. CPTS must never create tables or alter schema. The `SaaS_development` branch already had its 11 conflicting migrations deleted.

### Verify: No auto-migrate on startup

Ensure `main.py` does NOT call `Base.metadata.create_all()` or any Alembic commands on startup. This was already fixed but double-check.

---

## 10. Verification Checklist

After making all changes, verify:

- [ ] `encryption_service.py` uses direct Fernet key (no SHA-256 hashing)
- [ ] No references to `organization_google_ads_customers` anywhere in codebase
- [ ] `OrganizationGoogleAdsAccount` model matches production schema (BigInteger `customer_id`, sync tracking columns)
- [ ] `OrganizationGA4Account` model exists with correct schema
- [ ] `_update_sync_tracking()` handles `ga4` platform
- [ ] `process_pending_backfills()` handles `ga4` platform and filters by `worker_codebase='cpts'`
- [ ] All OAuth routes removed (google-ads, ga4, salesforce, ctm authorize/callback)
- [ ] OAuth service classes removed (`SaaSOAuthService`, `RedisOAuthService`, etc.)
- [ ] JWT validation removed or limited to non-OAuth routes only
- [ ] `organization_oauth_connections` model has `get_access_token()` / `get_refresh_token()` methods that decrypt using aligned encryption
- [ ] `data_sync_jobs` model matches schema (especially `worker_codebase` column)
- [ ] No `Base.metadata.create_all()` in `main.py`
- [ ] No new Alembic migrations created
- [ ] `GOOGLE_ADS_DEVELOPER_TOKEN` availability confirmed for data pull services (if needed)

---

## Appendix: How ClarionLabs.ai Creates Jobs

For reference, here's what ClarionLabs.ai writes to `data_sync_jobs` after each OAuth flow:

### Google Ads (after MCC discovery)
```python
DataSyncJob(
    organization_id=org_id,
    platform="google_ads",
    job_type="historical_backfill",
    account_id=str(customer_id),  # e.g., "1234567890"
    status="pending",
    date_start=date.today() - timedelta(days=3 * 365),
    date_end=date.today(),
    worker_codebase="cpts",
)
```
One job per discovered customer account.

### GA4 (after property discovery)
```python
DataSyncJob(
    organization_id=org_id,
    platform="ga4",
    job_type="historical_backfill",
    account_id=property_id,  # e.g., "123456789" (GA4 property ID)
    status="pending",
    date_start=date.today() - timedelta(days=14 * 30),  # ~14 months
    date_end=date.today(),
    worker_codebase="cpts",
)
```
One job per discovered GA4 property.

### Salesforce
```python
DataSyncJob(
    organization_id=org_id,
    platform="salesforce",
    job_type="historical_backfill",
    account_id=instance_url,  # e.g., "https://mycompany.my.salesforce.com"
    status="pending",
    date_start=date.today() - timedelta(days=3 * 365),
    date_end=date.today(),
    worker_codebase="cpts",
)
```

### CTM
```python
DataSyncJob(
    organization_id=org_id,
    platform="ctm",
    job_type="historical_backfill",
    account_id=account_id,  # CTM account ID
    status="pending",
    date_start=date.today() - timedelta(days=2 * 365),
    date_end=date.today(),
    worker_codebase="cpts",
)
```

### CTM Token Format

CTM doesn't use OAuth. ClarionLabs.ai stores `base64(access_key:secret_key)` as the encrypted access token in `organization_oauth_connections` with `service='ctm'`. CPTS workers should decrypt it and base64-decode to get `access_key:secret_key`, then split on `:` to get the individual credentials for the CTM API.
