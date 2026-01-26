# SaaS Development Branch Documentation

## Overview

The **SaaS_development** branch represents a major architectural transformation of the CPTS backend from an internal/monolithic system to a **multi-tenant SaaS platform**. This branch adds complete OAuth-based user authentication, user-scoped data isolation, and enables individual customers to connect their own Google Ads, GA4, and Salesforce accounts through industry-standard OAuth flows.

---

## Table of Contents

1. [Branch Summary](#branch-summary)
2. [Key Features](#key-features)
3. [New API Endpoints](#new-api-endpoints)
   - [Authentication Endpoints](#authentication-endpoints)
   - [OAuth Endpoints](#oauth-endpoints)
   - [User Data Endpoints](#user-data-endpoints)
   - [Google Ads Data Pull Endpoints](#google-ads-data-pull-endpoints)
   - [GA4 Endpoints](#ga4-endpoints)
   - [Connection Management Endpoints](#connection-management-endpoints)
4. [Database Migrations](#database-migrations)
5. [New Files Added](#new-files-added)
6. [Configuration Changes](#configuration-changes)
7. [Completion Status](#completion-status)

---

## Branch Summary

| Metric | Value |
|--------|-------|
| Total Commits | 7 |
| Files Added | 27 |
| Files Modified | 12 |
| Lines Added | ~10,008 |
| Lines Deleted | ~213 |
| Date Range | January 12 - January 26, 2026 |

### Key Commits

1. **Updated terraform file** (Jan 12) - Infrastructure configuration updates
2. **Adding OAuth google ads flow** (Jan 22) - Major SaaS infrastructure and OAuth implementation
3. **Merge with origin/main** (Jan 22) - Synced with main branch
4. **Update GA4 internal pull to include User_ID** (Jan 22-26) - Three related commits refining GA4 data pull

---

## Key Features

### 1. Multi-Tenant User Management System
- New database models: `User`, `UserConnection`, `UserSession`, `UserGoogleAdsCustomer`, `UserGA4Property`
- Subscription management (tier, status, trial tracking)
- User-scoped data isolation via composite/foreign keys

### 2. OAuth Authentication System
- **No external JWT library** - uses Python built-in HMAC for tokens
- **PBKDF2 password hashing** (100,000 iterations with random salt)
- **Redis-backed OAuth state** for CSRF protection
- Supports OAuth flows for Google Ads, GA4, and Salesforce

### 3. User-Scoped Data Discovery & Sync
- Auto-discovery of connected accounts through OAuth tokens
- Background task processing via Celery
- Comprehensive data pull services for Google Ads and GA4

### 4. Backward Compatibility
- Internal system continues to work unchanged
- All SaaS functionality isolated under `/saas` path prefix
- `internal_user` flag distinguishes SaaS users from internal system users

---

## New API Endpoints

### Authentication Endpoints

Located in: `app/routes/saas_oauth_api.py`

#### `POST /saas/register`
Register a new SaaS user.

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "securepassword",
  "company_name": "Acme Corp",
  "first_name": "John",
  "last_name": "Doe"
}
```

**Response:**
```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "user_id": "uuid-string",
  "expires_in": 1800
}
```

**Validation:**
- Email must be unique
- Password must be at least 8 characters
- Creates user with 14-day free trial

---

#### `POST /saas/login`
Authenticate an existing user.

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "securepassword"
}
```

**Response:**
```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "user_id": "uuid-string",
  "expires_in": 1800
}
```

**Notes:**
- Updates `last_login_at` timestamp
- Returns 401 for invalid credentials or inactive users

---

#### `GET /saas/profile`
Get current user profile.

**Authentication:** Required (Bearer token)

**Response:**
```json
{
  "user_id": "uuid-string",
  "email": "user@example.com",
  "company_name": "Acme Corp",
  "first_name": "John",
  "last_name": "Doe",
  "subscription_tier": "free",
  "subscription_status": "trialing",
  "trial_ends_at": "2026-02-09T12:00:00Z",
  "is_trial_active": true,
  "has_valid_subscription": true,
  "created_at": "2026-01-26T12:00:00Z",
  "last_login_at": "2026-01-26T12:00:00Z"
}
```

---

### OAuth Endpoints

#### `GET /saas/oauth/google-ads/authorize`
Get Google Ads OAuth authorization URL.

**Authentication:** Required

**Query Parameters:**
- `redirect_after` (optional): URL to redirect to after OAuth completion

**Response:**
```json
{
  "auth_url": "https://accounts.google.com/o/oauth2/v2/auth?..."
}
```

**Notes:**
- Creates state token stored in Redis (1 hour expiry)
- Uses CSRF protection via state parameter

---

#### `GET /saas/oauth/google-ads/callback`
Handle Google Ads OAuth callback.

**Query Parameters:**
- `code`: Authorization code from Google
- `state`: State token for CSRF validation
- `error` (optional): Error message if OAuth failed

**Response:**
```json
{
  "message": "Google Ads connected successfully",
  "service": "google_ads",
  "connected": true,
  "automation_status": "Discovery and data pull started in background"
}
```

**Notes:**
- Exchanges code for tokens
- Automatically triggers customer discovery
- Starts background data pull (last 5 days)

---

#### `GET /saas/oauth/ga4/authorize`
Get GA4 OAuth authorization URL.

**Authentication:** Required

**Query Parameters:**
- `redirect_after` (optional): URL to redirect to after OAuth completion

**Response:**
```json
{
  "auth_url": "https://accounts.google.com/o/oauth2/v2/auth?..."
}
```

---

#### `GET /saas/oauth/ga4/callback`
Handle GA4 OAuth callback.

**Query Parameters:**
- `code`: Authorization code from Google
- `state`: State token for CSRF validation
- `error` (optional): Error message if OAuth failed

**Response:**
```json
{
  "message": "GA4 connected successfully",
  "service": "ga4",
  "connected": true,
  "automation_status": "Property discovery and data pull started in background"
}
```

**Notes:**
- Triggers property discovery in background
- Starts initial data pull (last 7 days)

---

#### `GET /saas/oauth/salesforce/authorize`
Get Salesforce OAuth authorization URL.

**Authentication:** Required

**Query Parameters:**
- `redirect_after` (optional): URL to redirect to after OAuth completion

**Response:**
```json
{
  "auth_url": "https://login.salesforce.com/services/oauth2/authorize?..."
}
```

---

#### `GET /saas/oauth/salesforce/callback`
Handle Salesforce OAuth callback.

**Query Parameters:**
- `code`: Authorization code from Salesforce
- `state`: State token for CSRF validation
- `error` (optional): Error message if OAuth failed

**Response:**
```json
{
  "message": "Salesforce connected successfully",
  "service": "salesforce",
  "connected": true
}
```

---

#### `GET /saas/oauth/google-ads/automation-status`
Get Google Ads automation status for the current user.

**Authentication:** Required

**Response:**
```json
{
  "user_id": "uuid-string",
  "google_ads_connected": true,
  "customers_discovered": 5,
  "customers": [
    {
      "customer_id": "1234567890",
      "customer_name": "My Business",
      "last_data_sync": "2026-01-26T12:00:00Z"
    }
  ]
}
```

---

### User Data Endpoints

Located in: `app/routes/saas_user_api.py`

#### `POST /saas/user/discovery/run`
Trigger customer and property discovery for the authenticated user.

**Authentication:** Required

**Response:**
```json
{
  "message": "Discovery completed",
  "user_id": "uuid-string",
  "google_ads_customers": {
    "discovered": 5,
    "new": 3,
    "updated": 2
  },
  "ga4_properties": {
    "discovered": 2,
    "new": 1,
    "updated": 1
  }
}
```

---

#### `GET /saas/user/customers`
List Google Ads customers for the authenticated user.

**Authentication:** Required

**Response:**
```json
{
  "user_id": "uuid-string",
  "customers": [
    {
      "customer_id": "1234567890",
      "customer_name": "My Business",
      "currency_code": "USD",
      "time_zone": "America/New_York",
      "is_manager_account": false,
      "sync_enabled": true,
      "discovered_via_api": true,
      "discovered_from_ga4": false,
      "last_verified": "2026-01-26T12:00:00Z",
      "campaigns_count": 10,
      "last_30_days_spend": 5000.00
    }
  ]
}
```

---

#### `POST /saas/user/customers/{customer_id}/sync/enable`
Enable sync for a specific customer.

**Authentication:** Required

**Path Parameters:**
- `customer_id`: The Google Ads customer ID

**Response:**
```json
{
  "message": "Sync enabled for customer 1234567890"
}
```

---

#### `POST /saas/user/customers/{customer_id}/sync/disable`
Disable sync for a specific customer.

**Authentication:** Required

**Path Parameters:**
- `customer_id`: The Google Ads customer ID

**Response:**
```json
{
  "message": "Sync disabled for customer 1234567890"
}
```

---

#### `GET /saas/user/ga4/properties`
List GA4 properties for the authenticated user.

**Authentication:** Required

**Response:**
```json
{
  "user_id": "uuid-string",
  "properties": [
    {
      "property_id": "123456789",
      "property_name": "My Website",
      "account_id": "987654321",
      "website_url": "https://example.com",
      "currency_code": "USD",
      "time_zone": "America/New_York",
      "google_ads_customer_id": "1234567890",
      "google_ads_link_id": "link-id",
      "sync_enabled": true,
      "last_verified": "2026-01-26T12:00:00Z",
      "data_retention_months": 14
    }
  ]
}
```

---

#### `POST /saas/user/ga4/properties/{property_id}/sync/enable`
Enable sync for a specific GA4 property.

**Authentication:** Required

**Path Parameters:**
- `property_id`: The GA4 property ID

**Response:**
```json
{
  "message": "Sync enabled for property 123456789"
}
```

---

#### `POST /saas/user/ga4/properties/{property_id}/sync/disable`
Disable sync for a specific GA4 property.

**Authentication:** Required

**Path Parameters:**
- `property_id`: The GA4 property ID

**Response:**
```json
{
  "message": "Sync disabled for property 123456789"
}
```

---

### Google Ads Data Pull Endpoints

Located in: `app/routes/saas_google_ads_data_pull_api.py`

#### `POST /saas/google-ads-data/google-ads/pull`
Trigger a full Google Ads data pull (background/async).

**Authentication:** Required

**Request Body:**
```json
{
  "days_back": 30,
  "customer_ids": null,
  "data_types": ["campaign_performance", "keyword_performance"]
}
```

**Response:**
```json
{
  "status": "started",
  "message": "Data pull started for 5 customer accounts",
  "days_back": 30,
  "data_types": ["campaign_performance", "keyword_performance"],
  "customer_ids": "all accessible"
}
```

**Available Data Types:**
- `campaign_performance` - Campaign-level metrics
- `ad_group_performance` - Ad group-level metrics
- `ad_performance` - Individual ad metrics
- `geographic_performance` - Location-segmented data
- `search_term_performance` - Search terms that triggered ads
- `audience_performance` - Audience segment metrics
- `conversion_actions` - Conversion action definitions
- `keyword_performance` - Keyword-level metrics with quality scores
- `change_events` - Account change history
- `change_status` - Current status of changed resources

---

#### `POST /saas/google-ads-data/google-ads/pull/sync`
Trigger a synchronous Google Ads data pull (waits for completion).

**Authentication:** Required

**Request Body:**
```json
{
  "days_back": 7,
  "customer_ids": ["1234567890"],
  "data_types": null
}
```

**Notes:**
- Use for smaller data pulls or testing
- For large pulls, use the async `/pull` endpoint

---

#### `GET /saas/google-ads-data/google-ads/customers`
Get all Google Ads customers for the authenticated user.

**Authentication:** Required

**Response:**
```json
{
  "user_id": "uuid-string",
  "total_customers": 5,
  "customers": [
    {
      "customer_id": "1234567890",
      "customer_name": "My Business",
      "is_manager_account": false,
      "has_access": true,
      "sync_enabled": true,
      "access_level": "direct",
      "last_data_sync": "2026-01-26T12:00:00Z",
      "total_records_synced": 15000
    }
  ]
}
```

---

#### `POST /saas/google-ads-data/google-ads/customers/{customer_id}/pull`
Pull data for a specific Google Ads customer account.

**Authentication:** Required

**Path Parameters:**
- `customer_id`: The Google Ads customer ID

**Request Body:**
```json
{
  "days_back": 30,
  "data_types": ["campaign_performance"]
}
```

**Response:**
```json
{
  "status": "started",
  "message": "Data pull started for customer 1234567890 (My Business)",
  "customer_id": "1234567890",
  "days_back": 30,
  "data_types": ["campaign_performance"]
}
```

---

#### `GET /saas/google-ads-data/google-ads/data-types`
Get list of available data types that can be pulled.

**Authentication:** Required

**Response:**
```json
{
  "data_types": [
    {
      "name": "campaign_performance",
      "description": "Campaign-level performance metrics including clicks, impressions, cost, conversions"
    },
    {
      "name": "ad_group_performance",
      "description": "Ad group-level performance metrics"
    }
  ]
}
```

---

#### `GET /saas/google-ads-data/google-ads/summary`
Get a summary of synced Google Ads data for the user.

**Authentication:** Required

**Response:**
```json
{
  "user_id": "uuid-string",
  "data_counts": {
    "campaign_performance": 500,
    "ad_group_performance": 2000,
    "keyword_performance": 5000,
    "search_term_performance": 10000
  },
  "date_range": {
    "earliest": "2025-12-01",
    "latest": "2026-01-26"
  },
  "total_records": 17500
}
```

---

### GA4 Endpoints

Located in: `app/routes/saas_oauth_api.py`

#### `GET /saas/ga4/properties`
Get all GA4 properties for the current user.

**Authentication:** Required

**Query Parameters:**
- `active_only` (default: true): Only return active properties

**Response:**
```json
{
  "user_id": "uuid-string",
  "properties_count": 2,
  "properties": [...]
}
```

---

#### `POST /saas/ga4/discover`
Trigger GA4 property discovery for the current user.

**Authentication:** Required

**Response:**
```json
{
  "status": "success",
  "properties_found": 3,
  "properties_stored": 2,
  "errors": []
}
```

---

#### `POST /saas/ga4/pull`
Trigger GA4 data pull for the current user.

**Authentication:** Required

**Query Parameters:**
- `days_back` (default: 30, max: 365): Days of historical data
- `property_ids` (optional): Comma-separated property IDs

**Response:**
```json
{
  "message": "GA4 data pull started",
  "user_id": "uuid-string",
  "days_back": 30,
  "property_ids": null,
  "status": "running_in_background"
}
```

---

#### `POST /saas/ga4/properties/{property_id}/toggle`
Enable or disable sync for a specific GA4 property.

**Authentication:** Required

**Path Parameters:**
- `property_id`: The GA4 property ID

**Query Parameters:**
- `enabled`: Boolean to enable/disable sync

**Response:**
```json
{
  "property_id": "123456789",
  "sync_enabled": true,
  "message": "Sync enabled for property 123456789"
}
```

---

#### `GET /saas/ga4/status`
Get GA4 connection status for the current user.

**Authentication:** Required

**Response:**
```json
{
  "connected": true,
  "token_expired": false,
  "connected_at": "2026-01-20T12:00:00Z",
  "last_refresh": "2026-01-26T12:00:00Z",
  "total_properties": 3,
  "active_properties": 2,
  "properties": [
    {
      "property_id": "123456789",
      "property_name": "My Website",
      "is_active": true,
      "sync_enabled": true,
      "last_data_sync": "2026-01-26T12:00:00Z"
    }
  ]
}
```

---

### Connection Management Endpoints

#### `GET /saas/connections/status`
Get connection status for all services.

**Authentication:** Required

**Response:**
```json
{
  "google_ads": {
    "connected": true,
    "connected_at": "2026-01-20T12:00:00Z",
    "token_expires": "2026-01-26T13:00:00Z"
  },
  "ga4": {
    "connected": true,
    "connected_at": "2026-01-21T12:00:00Z",
    "token_expires": "2026-01-26T13:00:00Z"
  },
  "salesforce": {
    "connected": false
  },
  "ctm": {
    "connected": false
  }
}
```

---

#### `POST /saas/connections/{service}/test`
Test connection health for a specific service.

**Authentication:** Required

**Path Parameters:**
- `service`: One of `google_ads`, `ga4`, `salesforce`, `ctm`

**Response:**
```json
{
  "service": "google_ads",
  "healthy": true,
  "latency_ms": 250,
  "details": {
    "accounts_accessible": 5
  }
}
```

---

#### `DELETE /saas/connections/{service}`
Disconnect a service (remove tokens).

**Authentication:** Required

**Path Parameters:**
- `service`: One of `google_ads`, `ga4`, `salesforce`, `ctm`

**Response:**
```json
{
  "message": "google_ads disconnected successfully"
}
```

---

#### `POST /saas/connections/ctm`
Connect Call Tracking Metrics using API key.

**Authentication:** Required

**Request Body:**
```json
{
  "api_key": "your-api-key",
  "account_id": "your-account-id"
}
```

**Response:**
```json
{
  "message": "CTM connected successfully",
  "healthy": true
}
```

---

#### `GET /saas/state/stats`
Get OAuth state statistics (for monitoring).

**Authentication:** Required

**Response:**
```json
{
  "active_states": 5,
  "user_id": "uuid-string"
}
```

---

## Database Migrations

### Migration 1: Add Multi-Tenant Support
**File:** `2026_01_12_1643-0f5b8fb8c9cb_add_multi_tenant_support.py`
**Revision:** `0f5b8fb8c9cb`
**Lines:** 578

This is the foundational migration that creates the multi-tenant SaaS infrastructure.

#### New Tables Created

##### `users`
Core SaaS user accounts table.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `email` | String(255) | Unique email address |
| `password_hash` | String(255) | PBKDF2-hashed password |
| `company_name` | String(255) | User's company name |
| `first_name` | String(100) | User's first name |
| `last_name` | String(100) | User's last name |
| `subscription_tier` | String(50) | Subscription level (free, pro, enterprise) |
| `subscription_status` | String(20) | Status (trialing, active, cancelled, past_due) |
| `trial_ends_at` | DateTime | Trial expiration timestamp |
| `subscription_started_at` | DateTime | When subscription started |
| `created_at` | DateTime | Account creation timestamp |
| `updated_at` | DateTime | Last update timestamp |
| `last_login_at` | DateTime | Last login timestamp |
| `is_active` | Boolean | Whether account is active |
| `email_verified` | Boolean | Whether email is verified |
| `email_verification_token` | String(255) | Token for email verification |
| `email_verification_expires` | DateTime | Verification token expiry |
| `password_reset_token` | String(255) | Token for password reset |
| `password_reset_expires` | DateTime | Reset token expiry |
| `last_data_sync` | DateTime | Last data sync timestamp |
| `total_api_calls` | Integer | Total API calls made |

**Indexes:**
- `ix_users_email` (unique)
- `ix_users_id`
- `ix_users_is_active`

---

##### `user_connections`
Stores OAuth tokens and API credentials for each user.

| Column | Type | Description |
|--------|------|-------------|
| `user_id` | UUID | Foreign key to users (primary key) |
| `google_ads_access_token` | Text | Google Ads OAuth access token |
| `google_ads_refresh_token` | Text | Google Ads OAuth refresh token |
| `google_ads_token_expires` | DateTime | Token expiration |
| `google_ads_connected_at` | DateTime | When connection was established |
| `google_ads_last_refresh` | DateTime | Last token refresh |
| `google_ads_scope` | String(500) | OAuth scopes granted |
| `ga4_access_token` | Text | GA4 OAuth access token |
| `ga4_refresh_token` | Text | GA4 OAuth refresh token |
| `ga4_token_expires` | DateTime | Token expiration |
| `ga4_connected_at` | DateTime | When connection was established |
| `ga4_last_refresh` | DateTime | Last token refresh |
| `ga4_scope` | String(500) | OAuth scopes granted |
| `salesforce_access_token` | Text | Salesforce OAuth access token |
| `salesforce_refresh_token` | Text | Salesforce OAuth refresh token |
| `salesforce_instance_url` | String(255) | Salesforce instance URL |
| `salesforce_connected_at` | DateTime | When connection was established |
| `salesforce_last_refresh` | DateTime | Last token refresh |
| `salesforce_org_id` | String(20) | Salesforce organization ID |
| `ctm_api_key` | Text | Call Tracking Metrics API key |
| `ctm_account_id` | String(50) | CTM account ID |
| `ctm_connected_at` | DateTime | When connection was established |
| `ctm_last_test` | DateTime | Last connection test |
| `connections_health` | JSON | Health status for all connections |
| `last_health_check` | DateTime | Last health check timestamp |
| `health_check_failures` | Integer | Consecutive health check failures |
| `created_at` | DateTime | Record creation timestamp |
| `updated_at` | DateTime | Last update timestamp |

---

##### `user_google_ads_customers`
User-scoped Google Ads customer accounts.

| Column | Type | Description |
|--------|------|-------------|
| `user_id` | UUID | Foreign key to users |
| `customer_id` | String(20) | Google Ads Customer ID (composite PK) |
| `customer_name` | String(255) | Account name |
| `currency_code` | String(10) | Currency (USD, EUR, etc.) |
| `time_zone` | String(50) | Account timezone |
| `is_manager_account` | Boolean | Whether this is an MCC |
| `is_test_account` | Boolean | Whether this is a test account |
| `auto_tagging_enabled` | Boolean | Auto-tagging setting |
| `discovered_via_api` | Boolean | Found via OAuth API |
| `discovered_from_data` | Boolean | Found in existing data |
| `discovered_from_ga4` | Boolean | Found via GA4 links |
| `discovered_from_config` | Boolean | Found in config |
| `manually_added` | Boolean | Manually added |
| `campaigns_count` | Integer | Number of campaigns |
| `active_campaigns_count` | Integer | Active campaigns count |
| `last_30_days_spend` | Numeric(12,2) | Recent spend |
| `conversion_tracking_id` | String(50) | Conversion tracking ID |
| `discovered_at` | DateTime | Discovery timestamp |
| `last_verified` | DateTime | Last verification |
| `last_data_sync` | DateTime | Last data sync |
| `is_active` | Boolean | Whether account is active |
| `has_access` | Boolean | Whether user has access |
| `sync_enabled` | Boolean | Whether sync is enabled |
| `access_level` | String(20) | Access level (direct, via_mcc) |
| `oauth_scopes` | String(500) | Granted OAuth scopes |
| `last_oauth_refresh` | DateTime | Last OAuth refresh |
| `total_records_synced` | Integer | Total synced records |
| `last_discovery_date` | DateTime | Last discovery date |
| `notes` | Text | Admin notes |

**Indexes:**
- `idx_google_ads_customer_lookup` (customer_id)
- `idx_user_google_ads_active` (user_id, is_active)
- `idx_user_google_ads_sync` (user_id, sync_enabled)
- `ix_user_google_ads_customers_is_active`
- `ix_user_google_ads_customers_is_manager_account`

---

##### `user_ga4_properties`
User-scoped GA4 properties.

| Column | Type | Description |
|--------|------|-------------|
| `user_id` | UUID | Foreign key to users |
| `property_id` | String(20) | GA4 Property ID (composite PK) |
| `property_name` | String(255) | Property name |
| `website_url` | String(500) | Website URL |
| `account_id` | String(20) | GA4 Account ID |
| `currency_code` | String(10) | Currency |
| `time_zone` | String(50) | Timezone |
| `google_ads_customer_id` | String(20) | Linked Google Ads ID |
| `google_ads_link_id` | String(100) | Google Ads link ID |
| `data_retention_months` | Integer | Data retention period |
| `earliest_data_date` | Date | Earliest available data |
| `discovered_at` | DateTime | Discovery timestamp |
| `last_verified` | DateTime | Last verification |
| `last_data_sync` | DateTime | Last data sync |
| `is_active` | Boolean | Whether property is active |
| `has_access` | Boolean | Whether user has access |
| `sync_enabled` | Boolean | Whether sync is enabled |
| `access_level` | String(20) | Access level |
| `oauth_scopes` | String(500) | Granted OAuth scopes |

**Indexes:**
- `idx_ga4_property_lookup` (property_id)
- `idx_ga4_google_ads_link` (google_ads_customer_id)
- `idx_user_ga4_active` (user_id, is_active)
- `idx_user_ga4_sync` (user_id, sync_enabled)

---

##### `user_sessions`
User session management.

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID | Primary key |
| `user_id` | UUID | Foreign key to users |
| `session_token` | String(255) | Unique session token |
| `refresh_token` | String(255) | Unique refresh token |
| `ip_address` | String(45) | Client IP address |
| `user_agent` | Text | Client user agent |
| `created_at` | DateTime | Session creation |
| `expires_at` | DateTime | Session expiration |
| `last_activity` | DateTime | Last activity timestamp |
| `is_active` | Boolean | Whether session is active |
| `logout_at` | DateTime | Logout timestamp |

**Indexes:**
- `idx_user_sessions_active` (user_id, is_active)
- `idx_user_sessions_token` (session_token)

---

#### Existing Tables Modified

The migration adds a `user_id` column to **all existing data tables** for multi-tenant isolation:

| Table | Changes |
|-------|---------|
| `ad_group_performance` | Added `user_id`, updated unique constraints |
| `ads_performance` | Added `user_id`, updated unique constraints |
| `audience_performance` | Added `user_id`, updated unique constraints |
| `call_level_data` | Added `user_id` |
| `campaign_performance` | Added `user_id`, updated unique constraints |
| `conversion_actions` | Added `user_id`, updated unique constraints |
| `crm_enhancement` | Added `user_id` |
| `ga4_acquisition_daily` | Added `user_id`, updated unique constraints |
| `ga4_content_groups_daily` | Added `user_id`, updated unique constraints |
| `ga4_devices_daily` | Added `user_id`, updated unique constraints |
| `ga4_events_daily` | Added `user_id`, updated unique constraints |
| `ga4_file_downloads_daily` | Added `user_id`, updated unique constraints |
| `ga4_geo_daily` | Added `user_id`, updated unique constraints |
| `ga4_google_ads_daily` | Added `user_id`, updated unique constraints |
| `ga4_hourly_patterns_daily` | Added `user_id`, updated unique constraints |
| `ga4_landing_pages_extended_daily` | Added `user_id` |
| `ga4_languages_daily` | Added `user_id` |
| `ga4_outbound_clicks_daily` | Added `user_id`, updated unique constraints |
| `ga4_pages_daily` | Added `user_id`, updated unique constraints |
| `ga4_property_mapping` | Added `user_id` |
| `ga4_referrers_daily` | Added `user_id`, updated unique constraints |
| `ga4_scroll_depth_daily` | Added `user_id`, updated unique constraints |
| `ga4_site_search_daily` | Added `user_id`, updated unique constraints |
| `ga4_summary_daily` | Added `user_id`, updated unique constraints |
| `ga4_sync_log` | Added `user_id` |
| `ga4_traffic_daily` | Added `user_id`, updated unique constraints |
| `ga4_user_types_daily` | Added `user_id`, updated unique constraints |
| `ga4_video_engagement_daily` | Added `user_id`, updated unique constraints |
| `geographic_performance` | Added `user_id`, updated unique constraints |
| `google_ads_change_events` | Added `user_id` |
| `google_ads_change_status` | Added `user_id`, updated unique constraints |
| `google_ads_customer_accounts` | Added `user_id` |
| `google_ads_data` | Added `user_id` |
| `keyword_performance` | Added `user_id`, updated unique constraints |
| `search_term_performance` | Added `user_id`, updated unique constraints |

---

### Migration 2: Remove User Constraint
**File:** `2026_01_19_1030-18f8e8a72e28_remove_user_constraint.py`
**Revision:** `18f8e8a72e28`
**Lines:** 91

**Purpose:** Fixes problematic unique constraints that only allowed ONE customer per user to be active/sync-enabled.

#### Changes Made

1. **Dropped problematic unique indexes:**
   - `idx_user_google_ads_active` (was unique)
   - `idx_user_google_ads_sync` (was unique)

2. **Recreated as regular (non-unique) indexes:**
   - These indexes still help with query performance
   - Now allows users to have multiple active/sync-enabled customers

3. **Added proper unique constraint:**
   - `idx_user_google_ads_customer_unique` on `(user_id, customer_id)`
   - Ensures a user can't have duplicate entries for the same customer

---

### Migration 3: Update Google Ads Change Event Constraint
**File:** `2026_01_20_1640-ba485a8a6146_updating_google_ads_change_event_.py`
**Revision:** `ba485a8a6146`
**Lines:** 73

**Purpose:** Updates unique constraints on change tracking tables to include `user_id` for proper multi-tenant data isolation.

#### Changes Made

1. **Updated `google_ads_change_events` constraint:**
   - Old: `['customer_id', 'resource_name', 'change_date_time']`
   - New: `['customer_id', 'resource_name', 'change_date_time', 'user_id']`

2. **Updated `google_ads_change_status` constraint:**
   - Old: `['customer_id', 'resource_name', 'last_change_date_time']`
   - New: `['customer_id', 'resource_name', 'last_change_date_time', 'user_id']`

---

### Migration 4: Add Internal User Boolean
**File:** `2026_01_20_2151-a4a4aedc0af8_adding_internal_user_boolean_to_user_.py`
**Revision:** `a4a4aedc0af8`
**Lines:** 370

**Purpose:**
1. Adds `internal_user` flag to distinguish SaaS users from internal system users
2. Makes `user_id` column NOT NULL on all data tables (enforcing multi-tenancy)
3. Fixes GA4 property constraints to be non-unique (allowing multiple properties per user)

#### Changes Made

1. **Added to `users` table:**
   - Column: `internal_user` (Boolean, default: false)
   - Index: `ix_users_internal_user`

2. **Made `user_id` NOT NULL on all data tables:**
   - All 30+ data tables now require `user_id`
   - Enforces that all data must be associated with a user

3. **Renamed indexes** (removed `_table_` from names):
   - `idx_*_table_user_column` → `idx_*_user_column`

4. **Fixed GA4 property constraints:**
   - `idx_user_ga4_active` changed from unique to non-unique
   - `idx_user_ga4_sync` changed from unique to non-unique
   - Allows users to have multiple active/sync-enabled GA4 properties

5. **Added proper unique constraint for user_google_ads_customers:**
   - `idx_user_google_ads_customer_unique` on `(user_id, customer_id)`

---

### Migration 5: Fix GA4 Constraints for User ID
**File:** `2026_01_22_1613-45c64858d7ac_fixing_ga4_constraints_for_user_id.py`
**Revision:** `45c64858d7ac`
**Lines:** 82

**Purpose:** Adds `user_id` to remaining GA4 unique constraints that were missed in earlier migrations.

#### Changes Made

1. **Fixed `ga4_languages_daily` constraint:**
   - Old: `['property_mapping_id', 'date', 'language_code']`
   - New: `['property_mapping_id', 'date', 'language_code', 'user_id']`

2. **Fixed `ga4_landing_pages_extended_daily` unique index:**
   - Old: `['property_mapping_id', 'date', 'landing_page', 'page_referrer']`
   - New: `['property_mapping_id', 'date', 'landing_page', 'page_referrer', 'user_id']`

---

## New Files Added

| File | Lines | Purpose |
|------|-------|---------|
| `app/routes/saas_oauth_api.py` | 1,406 | OAuth and authentication endpoints |
| `app/routes/saas_user_api.py` | 220 | User data access endpoints |
| `app/routes/saas_google_ads_data_pull_api.py` | 362 | Data pull management endpoints |
| `app/services/saas_oauth_service.py` | 558 | OAuth flow implementation |
| `app/services/saas_google_ads_data_pull_service.py` | ~2,000 | Google Ads data pull service |
| `app/services/saas_ga4_data_pull_service.py` | 832 | GA4 data pull service |
| `app/services/saas_user_discovery_service.py` | 521 | User account discovery |
| `app/services/saas_ga4_user_discovery_service.py` | 393 | GA4 property discovery |
| `app/services/redis_oauth_service.py` | 202 | Redis OAuth state management |
| `app/core/saas_celery_tasks.py` | 404 | Background task definitions |
| `scripts/data_migration_script.py` | 245 | Data migration utility |

---

## Configuration Changes

### New Environment Variables

```bash
# SaaS JWT Settings
SAAS_JWT_SECRET=your-secret-key
SAAS_JWT_ALGORITHM=HS256
SAAS_ACCESS_TOKEN_EXPIRE_MINUTES=30
SAAS_BASE_URL=https://your-saas-domain.com

# SaaS Google OAuth
SAAS_GOOGLE_OAUTH_CLIENT_ID=your-client-id
SAAS_GOOGLE_OAUTH_CLIENT_SECRET=your-client-secret

# SaaS Salesforce OAuth
SAAS_SALESFORCE_CLIENT_ID=your-client-id
SAAS_SALESFORCE_CLIENT_SECRET=your-client-secret

# SaaS Feature Flags
SAAS_REGISTRATION_ENABLED=true
SAAS_FREE_TRIAL_DAYS=14
SAAS_MAX_CUSTOMERS_FREE=1
SAAS_MAX_PROPERTIES_FREE=1

# Redis OAuth Settings
REDIS_OAUTH_DB=1
OAUTH_STATE_EXPIRY_MINUTES=60
```

---

## Completion Status

| Status | Items |
|--------|-------|
| **Complete** | Multi-tenant schema, user auth, Google Ads OAuth, GA4 OAuth, discovery services, data pull services, Celery tasks, API endpoints |
| **Partially Complete** | Salesforce OAuth (boilerplate ready), CTM integration (boilerplate ready) |
| **Future Work** | Email system, Stripe billing integration, team management |

---

## Security Features

1. **Password Hashing:** PBKDF2-HMAC with SHA256 (100,000 iterations) and random salt
2. **Token Generation:** HMAC-SHA256 based secure tokens (no external JWT library)
3. **OAuth State Management:** Redis-backed state validation for CSRF protection
4. **Token Refresh:** Automatic token refresh for long-lived integrations
5. **Connection Health Monitoring:** Tracks failed authentications

---

## Backward Compatibility

- Internal system continues to use existing data tables
- `internal_user` flag distinguishes SaaS users from internal system users
- Existing routes and APIs remain unchanged
- New SaaS functionality isolated under `/saas` path prefix
