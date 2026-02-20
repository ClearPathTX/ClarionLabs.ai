# Clarion Frontend Integration Guide

> **Backend Base URL (local):** `https://127.0.0.1:8000`
> **Backend Base URL (production):** Configured via `SAAS_BASE_URL` env var
> **API Prefix:** All SaaS endpoints live under `/saas`
> **Auth method:** Bearer token in `Authorization` header

---

## Table of Contents

1. [Authentication Flow](#1-authentication-flow)
2. [Token Management](#2-token-management)
3. [Email Verification](#3-email-verification)
4. [OAuth Connection Flows](#4-oauth-connection-flows)
5. [Connection Management](#5-connection-management)
6. [Google Ads Data](#6-google-ads-data)
7. [GA4 Data](#7-ga4-data)
8. [Salesforce Data](#8-salesforce-data)
9. [CTM (Call Tracking Metrics) Data](#9-ctm-call-tracking-metrics-data)
10. [User Discovery & Sync Control](#10-user-discovery--sync-control)
11. [Admin Endpoints](#11-admin-endpoints)
12. [Error Handling Reference](#12-error-handling-reference)
13. [Rate Limiting](#13-rate-limiting)
14. [Security Headers](#14-security-headers)
15. [CORS Configuration](#15-cors-configuration)

---

## 1. Authentication Flow

### 1.1 Register

```
POST /saas/register
```

**Rate limit:** 3 registrations per hour per IP

**Request body:**
```json
{
  "email": "user@example.com",
  "password": "SecureP@ssw0rd!23",
  "company_name": "Acme Corp",
  "first_name": "John",
  "last_name": "Doe"
}
```

**Password requirements (all must be met):**
- Minimum 12 characters
- At least one uppercase letter (A-Z)
- At least one lowercase letter (a-z)
- At least one number (0-9)
- At least one special character (`!@#$%^&*()_+-=[]{}|;:,.<>?`)
- Not in common passwords list
- No more than 3 sequential characters (e.g. "1234" rejected)
- No more than 3 repeated characters (e.g. "aaaa" rejected)
- Cannot contain the email username

**Success response (200):**
```json
{
  "access_token": "eyJhbGciOi...",
  "refresh_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "expires_in": 1800
}
```

> After registration the user is **not email-verified**. They can authenticate but any endpoint using the standard `get_current_user` dependency will return **403** until they verify. See [Email Verification](#3-email-verification).

**Error responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 400 | Email already taken | `{"detail": "Email already registered"}` |
| 400 | Weak password | `{"detail": {"error": "weak_password", "message": "Password does not meet security requirements", "requirements": ["..."], "strength": 1}}` |
| 429 | Rate limited | `{"error": "rate_limit_exceeded", "message": "Too many attempts...", "retry_after": 3600}` |

---

### 1.2 Login

```
POST /saas/login
```

**Rate limit:** 5 attempts per 5 min per IP, 10 attempts per 15 min per email

**Request body:**
```json
{
  "email": "user@example.com",
  "password": "SecureP@ssw0rd!23"
}
```

**Success response (200):**
```json
{
  "access_token": "eyJhbGciOi...",
  "refresh_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "expires_in": 1800
}
```

**Error responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 401 | Bad credentials | `{"detail": {"error": "invalid_credentials", "message": "Incorrect email or password. 7 attempts remaining before lockout.", "attempts": 3, "remaining_attempts": 7}}` |
| 403 | Account locked | `{"detail": {"error": "account_locked", "message": "Account locked due to too many failed login attempts...", "locked_until": "2026-02-16T12:30:00Z", "remaining_minutes": 8, "remaining_seconds": 480}}` |
| 429 | Rate limited | See rate limit response format |

> The backend does **not** reveal whether an email exists. Both "wrong email" and "wrong password" return the same error shape.

---

### 1.3 Logout

```
POST /saas/auth/logout
Authorization: Bearer <access_token>
```

**Request body (optional):**
```json
{
  "refresh_token": "eyJhbGciOi..."
}
```

> Always send the refresh token if you have it so it gets blacklisted server-side.

**Response (200):**
```json
{
  "message": "Successfully logged out",
  "status": "success",
  "tokens_revoked": true
}
```

### 1.4 Logout All Devices

```
POST /saas/auth/logout-all
Authorization: Bearer <access_token>
```

Revokes every active session for the user. Use this for "sign out everywhere" functionality.

**Response (200):**
```json
{
  "message": "Successfully logged out from all devices",
  "status": "success",
  "all_tokens_revoked": true
}
```

---

## 2. Token Management

### 2.1 Token Anatomy

| Token | Lifetime | Signing Key | Purpose |
|-------|----------|-------------|---------|
| Access token | 30 minutes | `SAAS_JWT_SECRET` | API request authentication |
| Refresh token | 30 days | `SAAS_REFRESH_SECRET` | Obtain new access tokens |

Both tokens use the format `base64url(payload).hmac_sha256_signature`.

**Access token payload:**
```json
{
  "sub": "user-uuid",
  "exp": 1708099200.0,
  "iat": 1708097400.0
}
```

**Refresh token payload:**
```json
{
  "sub": "user-uuid",
  "type": "refresh",
  "jti": "unique-token-id",
  "exp": 1710691200.0,
  "iat": 1708099200.0
}
```

### 2.2 Refresh Access Token

```
POST /saas/auth/refresh
```

**Rate limit:** 30 refreshes per hour per user

**Request body:**
```json
{
  "refresh_token": "eyJhbGciOi..."
}
```

**Success response (200):**
```json
{
  "access_token": "new_access_token_here",
  "token_type": "bearer",
  "expires_in": 1800
}
```

**Error responses:**

| Status | Condition | Body |
|--------|-----------|------|
| 401 | Expired | `{"detail": "Refresh token expired - please log in again"}` |
| 401 | Revoked | `{"detail": {"error": "token_revoked", "message": "This refresh token has been revoked..."}}` |
| 401 | All sessions terminated | `{"detail": {"error": "all_tokens_revoked", "message": "All sessions have been terminated..."}}` |
| 401 | Invalid | `{"detail": "Invalid refresh token"}` |

### 2.3 Recommended Frontend Token Strategy

```
1. Store access_token in memory (NOT localStorage)
2. Store refresh_token in httpOnly cookie or secure storage
3. On every API call, attach: Authorization: Bearer <access_token>
4. If any call returns 401:
   a. Call POST /saas/auth/refresh with the refresh token
   b. If refresh succeeds → retry original request with new access token
   c. If refresh returns 401 → redirect to login page
5. On logout → call POST /saas/auth/logout with refresh_token in body
6. Clear all local token state on logout
```

### 2.4 Authenticated Request Pattern

Every endpoint (except register, login, refresh, verify-email callback) requires:

```
Authorization: Bearer <access_token>
```

The backend extracts the user from this token. There is no need to pass `user_id` in requests — the backend scopes all data to the authenticated user automatically.

---

## 3. Email Verification

After registration, the user's `email_verified` is `false`. The backend sends a verification email automatically.

### 3.1 Behavior When Not Verified

Any endpoint using `get_current_user` (most endpoints) returns **403**:

```json
{
  "detail": {
    "error": "email_not_verified",
    "message": "Please verify your email address before accessing this resource.",
    "email": "user@example.com"
  }
}
```

**Endpoints that work WITHOUT verification:**
- `POST /saas/auth/logout`
- `POST /saas/auth/logout-all`
- `POST /saas/auth/resend-verification`
- `GET /saas/auth/check-verification`
- `POST /saas/security/report-compromise`

### 3.2 Resend Verification Email

```
POST /saas/auth/resend-verification
```

**Rate limit:** 3 resend requests per hour per IP

**Request body:**
```json
{
  "email": "user@example.com"
}
```

**Response (200):**
```json
{
  "message": "If an account with that email exists, a verification email has been sent.",
  "status": "success"
}
```

> Response is intentionally vague — does not reveal whether the email exists.

### 3.3 Verify Email (Backend handles redirect)

The verification email contains a link:
```
{SAAS_BASE_URL}/saas/auth/verify-email?token={verification_token}
```

This is a **GET** endpoint the user clicks in their email. The backend processes it and **redirects** the browser to:

| Outcome | Redirect to |
|---------|-------------|
| Verified successfully | `{SAAS_BASE_URL}/verification-success?status=verified` |
| Already verified | `{SAAS_BASE_URL}/verification-success?status=already_verified` |
| Token invalid/expired | Returns 400 error (no redirect) |

> The Clarion frontend needs a `/verification-success` page that reads the `status` query param.

### 3.4 Check Verification Status

```
GET /saas/auth/check-verification
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "email": "user@example.com",
  "email_verified": false,
  "verification_required": true
}
```

> Use this to poll or check on page load whether the user has verified yet.

---

## 4. OAuth Connection Flows

Users connect their external accounts (Google Ads, GA4, Salesforce, CTM) via OAuth. The flow is the same pattern for Google Ads, GA4, and Salesforce. CTM uses API key auth instead (see [section 9](#9-ctm-call-tracking-metrics-data)).

### 4.1 General OAuth Flow (Google Ads / GA4 / Salesforce)

```
┌──────────┐         ┌──────────┐         ┌──────────────┐         ┌──────────┐
│  Clarion  │         │  Backend │         │ Provider     │         │  Backend │
│ Frontend  │         │  (CPTS)  │         │ (Google/SF)  │         │ Callback │
└────┬─────┘         └────┬─────┘         └──────┬───────┘         └────┬─────┘
     │                     │                      │                      │
     │ 1. GET /saas/oauth/{provider}/authorize    │                      │
     │────────────────────>│                      │                      │
     │                     │                      │                      │
     │ 2. Returns auth_url │                      │                      │
     │<────────────────────│                      │                      │
     │                     │                      │                      │
     │ 3. window.location = auth_url              │                      │
     │───────────────────────────────────────────>│                      │
     │                     │                      │                      │
     │                     │   4. User consents    │                      │
     │                     │                      │                      │
     │                     │   5. Redirect with code + state             │
     │                     │                      │─────────────────────>│
     │                     │                      │                      │
     │                     │   6. Backend exchanges code for tokens      │
     │                     │                      │                      │
     │ 7. Redirect back to frontend (redirect_after URL)                 │
     │<──────────────────────────────────────────────────────────────────│
     │                     │                      │                      │
     │ 8. Frontend shows success, starts using data endpoints            │
```

### 4.2 Google Ads OAuth

**Step 1 — Get authorization URL:**
```
GET /saas/oauth/google-ads/authorize?redirect_after=https://app.clarionapp.com/connections
Authorization: Bearer <access_token>
```

**Rate limit:** 10 OAuth attempts per hour

**Response (200):**
```json
{
  "auth_url": "https://accounts.google.com/o/oauth2/v2/auth?client_id=...&redirect_uri=...&scope=https://www.googleapis.com/auth/adwords&response_type=code&state=abc123&access_type=offline&prompt=consent"
}
```

**Step 2 — Redirect the user:**
```javascript
window.location.href = response.auth_url;
```

**Step 3 — After consent, backend handles callback at:**
```
GET /saas/oauth/google-ads/callback?code=...&state=...
```

The backend:
1. Validates the state parameter (CSRF protection)
2. Exchanges the auth code for access + refresh tokens
3. Encrypts and stores tokens in the database
4. Triggers background discovery (finds all accessible Google Ads customer accounts)
5. Triggers initial data pull (last 5 days)
6. Redirects to the `redirect_after` URL with `?google_ads=connected` appended

**The Clarion frontend should:**
- Read the `google_ads=connected` query param on the redirect page
- Show a success toast/notification
- Refresh the connections status

### 4.3 GA4 OAuth

```
GET /saas/oauth/ga4/authorize?redirect_after=https://app.clarionapp.com/connections
Authorization: Bearer <access_token>
```

**Scopes requested:** `analytics.readonly`, `analytics`

Same flow as Google Ads. After successful callback:
- Backend discovers all GA4 properties the user has access to
- Triggers initial data pull (last 7 days)
- Redirects with `?ga4=connected`

### 4.4 Salesforce OAuth

```
GET /saas/oauth/salesforce/authorize?redirect_after=https://app.clarionapp.com/connections
Authorization: Bearer <access_token>
```

**Scopes requested:** `api`, `refresh_token`, `offline_access`

Same flow pattern. After successful callback:
- Backend stores access token, refresh token, instance URL, and org ID
- Triggers discovery of Salesforce objects and fields
- Runs auto-mapping of fields to standard names (gclid, utm_source, etc.)
- Redirects with `?salesforce=connected`

### 4.5 OAuth Error Handling

If the user denies consent or an error occurs during OAuth, the callback redirects to:
```
{redirect_after}?error=access_denied&provider=google_ads
```

Or if no `redirect_after` was provided, returns JSON:
```json
{
  "error": "access_denied",
  "detail": "User denied access"
}
```

---

## 5. Connection Management

### 5.1 Get All Connection Statuses

```
GET /saas/connections/status
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "google_ads": {
    "connected": true,
    "connected_at": "2026-02-10T14:30:00Z",
    "last_refresh": "2026-02-16T08:00:00Z",
    "token_expires": "2026-02-16T09:00:00Z",
    "scope": "https://www.googleapis.com/auth/adwords"
  },
  "ga4": {
    "connected": true,
    "connected_at": "2026-02-10T14:32:00Z",
    "last_refresh": "2026-02-16T08:00:00Z",
    "token_expires": "2026-02-16T09:00:00Z",
    "scope": "https://www.googleapis.com/auth/analytics.readonly https://www.googleapis.com/auth/analytics"
  },
  "salesforce": {
    "connected": false,
    "connected_at": null,
    "instance_url": null,
    "org_id": null
  },
  "ctm": {
    "connected": false,
    "connected_at": null,
    "account_id": null
  }
}
```

### 5.2 Test a Connection

```
POST /saas/connections/{service}/test
Authorization: Bearer <access_token>
```

Where `{service}` is one of: `google_ads`, `ga4`, `salesforce`, `ctm`

**Response (200):**
```json
{
  "healthy": true,
  "service": "google_ads"
}
```

Or if unhealthy:
```json
{
  "healthy": false,
  "service": "salesforce",
  "error": "Token expired or revoked"
}
```

### 5.3 Disconnect a Service

```
DELETE /saas/connections/{service}
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "message": "google_ads disconnected successfully"
}
```

This clears all stored tokens for that service. The user will need to re-authorize to use it again.

---

## 6. Google Ads Data

### 6.1 List Discovered Customers

```
GET /saas/google-ads-data/google-ads/customers
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "total_customers": 3,
  "customers": [
    {
      "customer_id": "1234567890",
      "customer_name": "Acme Corp - Main",
      "currency_code": "USD",
      "time_zone": "America/New_York",
      "is_manager_account": false,
      "is_active": true,
      "sync_enabled": true,
      "campaigns_count": 12,
      "active_campaigns_count": 5,
      "last_30_days_spend": 4523.50,
      "last_data_sync": "2026-02-16T08:00:00Z"
    }
  ]
}
```

### 6.2 Trigger Data Pull (async)

```
POST /saas/google-ads-data/google-ads/pull
Authorization: Bearer <access_token>
```

**Request body:**
```json
{
  "days_back": 30,
  "customer_ids": ["1234567890"],
  "data_types": ["campaigns", "ad_groups", "ads", "keywords"]
}
```

All fields are optional. Defaults: `days_back=30`, all customers, all data types.

**Response (200):**
```json
{
  "status": "started",
  "message": "Google Ads data pull started in background",
  "days_back": 30,
  "data_types": ["campaigns", "ad_groups", "ads", "keywords"],
  "customer_ids": ["1234567890"]
}
```

### 6.3 Trigger Data Pull (synchronous)

```
POST /saas/google-ads-data/google-ads/pull/sync
Authorization: Bearer <access_token>
```

Same request body. Waits for completion and returns full results. Use for smaller pulls or when you need immediate results.

### 6.4 Pull Single Customer

```
POST /saas/google-ads-data/google-ads/customers/{customer_id}/pull
Authorization: Bearer <access_token>
```

### 6.5 Available Data Types

```
GET /saas/google-ads-data/google-ads/data-types
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "data_types": [
    {"name": "campaigns", "description": "Campaign performance metrics"},
    {"name": "ad_groups", "description": "Ad group performance metrics"},
    {"name": "ads", "description": "Ad creative performance"},
    {"name": "keywords", "description": "Keyword performance and quality scores"},
    {"name": "search_terms", "description": "Search term performance"}
  ]
}
```

### 6.6 Data Summary

```
GET /saas/google-ads-data/google-ads/summary
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "data_counts": {
    "campaigns": 145,
    "ad_groups": 890,
    "ads": 2340,
    "keywords": 5600
  },
  "date_range": {
    "earliest": "2026-01-17",
    "latest": "2026-02-16"
  },
  "total_records": 8975
}
```

---

## 7. GA4 Data

### 7.1 List Properties

```
GET /saas/ga4/properties?active_only=true
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "properties_count": 2,
  "properties": [
    {
      "property_id": "123456789",
      "property_name": "Acme Corp Website",
      "website_url": "https://acmecorp.com",
      "time_zone": "America/New_York",
      "is_active": true,
      "sync_enabled": true,
      "last_data_sync": "2026-02-16T08:00:00Z",
      "google_ads_customer_id": "1234567890"
    }
  ]
}
```

### 7.2 Toggle Property Sync

```
POST /saas/ga4/properties/{property_id}/toggle?enabled=true
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "property_id": "123456789",
  "sync_enabled": true,
  "message": "Sync enabled for property 123456789"
}
```

### 7.3 Discover Properties

```
POST /saas/ga4/discover
Authorization: Bearer <access_token>
```

Re-runs discovery to find any new GA4 properties. Runs in background.

### 7.4 Trigger GA4 Data Pull

```
POST /saas/ga4/pull
Authorization: Bearer <access_token>
```

**Request body:**
```json
{
  "days_back": 30,
  "property_ids": ["123456789"],
  "report_types": ["summary_daily", "traffic_daily", "pages_daily"]
}
```

All fields optional. Defaults: 30 days, all properties, all report types.

### 7.5 Available Report Types

```
GET /saas/ga4/report-types
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "report_types": [
    "summary_daily",
    "traffic_daily",
    "pages_daily",
    "geo_daily",
    "devices_daily",
    "events_daily",
    "acquisition_daily",
    "user_types_daily",
    "hourly_patterns",
    "google_ads_keywords_daily",
    "site_search_terms",
    "scroll_engagement",
    "file_downloads",
    "outbound_links",
    "video_performance",
    "landing_pages_detailed",
    "content_performance",
    "user_languages",
    "referrer_analysis"
  ]
}
```

### 7.6 GA4 Connection Status

```
GET /saas/ga4/status
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "connected": true,
  "token_expired": false,
  "connected_at": "2026-02-10T14:32:00Z",
  "last_refresh": "2026-02-16T08:00:00Z",
  "total_properties": 3,
  "active_properties": 2,
  "properties": [
    {
      "property_id": "123456789",
      "property_name": "Acme Website",
      "sync_enabled": true,
      "last_data_sync": "2026-02-16T08:00:00Z"
    }
  ]
}
```

---

## 8. Salesforce Data

### 8.1 List Discovered Objects

```
GET /saas/salesforce/objects?sync_enabled_only=false
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "objects_count": 5,
  "objects": [
    {
      "object_api_name": "Lead",
      "object_label": "Lead",
      "is_custom": false,
      "record_count": 1523,
      "sync_enabled": true,
      "last_sync_at": "2026-02-16T08:00:00Z",
      "last_sync_status": "success"
    },
    {
      "object_api_name": "Opportunity",
      "object_label": "Opportunity",
      "is_custom": false,
      "record_count": 890,
      "sync_enabled": true,
      "last_sync_at": "2026-02-16T08:00:00Z",
      "last_sync_status": "success"
    }
  ]
}
```

### 8.2 Toggle Object Sync

```
POST /saas/salesforce/objects/{object_name}/toggle?enabled=true
Authorization: Bearer <access_token>
```

### 8.3 View Fields for an Object

```
GET /saas/salesforce/objects/{object_name}/fields?mapped_only=false
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "object_name": "Lead",
  "fields_count": 45,
  "fields": [
    {
      "field_api_name": "GCLID__c",
      "field_label": "Google Click ID",
      "field_type": "string",
      "is_custom": true,
      "mapped_to_standard": "gclid",
      "is_auto_mapped": true,
      "mapping_confidence": 0.95,
      "sync_enabled": true
    },
    {
      "field_api_name": "Email",
      "field_label": "Email",
      "field_type": "string",
      "is_custom": false,
      "mapped_to_standard": "email",
      "is_auto_mapped": true,
      "mapping_confidence": 1.0,
      "sync_enabled": true
    }
  ]
}
```

### 8.4 Get All Field Mappings

```
GET /saas/salesforce/field-mappings
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "total_mappings": 28,
  "mappings_by_object": {
    "Lead": [
      {"field": "GCLID__c", "mapped_to": "gclid", "confidence": 0.95},
      {"field": "Email", "mapped_to": "email", "confidence": 1.0}
    ],
    "Opportunity": [
      {"field": "Amount", "mapped_to": "amount", "confidence": 1.0}
    ]
  }
}
```

### 8.5 Update Field Mapping (Manual Override)

```
PUT /saas/salesforce/objects/{object_name}/fields/{field_name}/mapping
Authorization: Bearer <access_token>
```

**Request body:**
```json
{
  "salesforce_field": "My_Custom_GCLID__c",
  "standard_field": "gclid"
}
```

### 8.6 Trigger Salesforce Discovery

```
POST /saas/salesforce/discover
Authorization: Bearer <access_token>
```

Re-runs object and field discovery. Useful after org changes.

### 8.7 Trigger Data Pull

```
POST /saas/salesforce/pull
Authorization: Bearer <access_token>
```

**Request body:**
```json
{
  "days_back": 30,
  "object_names": ["Lead", "Opportunity"],
  "incremental": true
}
```

All fields optional. `incremental=true` (default) only pulls records changed since last sync.

### 8.8 Salesforce Connection Status

```
GET /saas/salesforce/status
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "connected": true,
  "instance_url": "https://acme.my.salesforce.com",
  "org_id": "00D5f000000XXXX",
  "connected_at": "2026-02-10T15:00:00Z",
  "last_refresh": "2026-02-16T08:00:00Z",
  "total_objects_discovered": 12,
  "sync_enabled_objects": 3,
  "last_sync": "2026-02-16T08:00:00Z",
  "objects": [
    {"name": "Lead", "sync_enabled": true, "record_count": 1523},
    {"name": "Opportunity", "sync_enabled": true, "record_count": 890}
  ]
}
```

### 8.9 Data Summary

```
GET /saas/salesforce/summary
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "user_id": "550e8400-...",
  "data_counts": {
    "leads": 1523,
    "opportunities": 890
  },
  "attribution_stats": {
    "leads_with_gclid": 342,
    "leads_with_utm": 567
  },
  "opportunity_stats": {
    "total_value": 2340000.00,
    "won_value": 890000.00
  },
  "date_range": {
    "earliest": "2025-12-01",
    "latest": "2026-02-16"
  },
  "total_records": 2413
}
```

### 8.10 Get Salesforce Records (Paginated)

```
GET /saas/salesforce/data/{object_name}?limit=100&offset=0
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "object_name": "Lead",
  "total": 1523,
  "limit": 100,
  "offset": 0,
  "records": [
    {
      "salesforce_id": "00Q5f00000XXXX",
      "first_name": "Jane",
      "last_name": "Smith",
      "email": "jane@example.com",
      "company": "Widget Co",
      "status": "New",
      "lead_source": "Google Ads",
      "gclid": "EAIaIQob...",
      "created_date": "2026-02-15T10:30:00Z"
    }
  ]
}
```

### 8.11 Supported Objects

```
GET /saas/salesforce/supported-objects
Authorization: Bearer <access_token>
```

---

## 9. CTM (Call Tracking Metrics) Data

CTM uses **API key authentication** instead of OAuth. The user provides their CTM credentials directly.

### 9.1 Connect CTM

```
POST /saas/ctm/connect
Authorization: Bearer <access_token>
```

**Request body:**
```json
{
  "account_id": "12345",
  "access_key": "ctm_access_key_here",
  "secret_key": "ctm_secret_key_here"
}
```

**Response (200):**
```json
{
  "success": true,
  "message": "CTM connected successfully",
  "account_id": "12345",
  "is_agency": false,
  "accounts_found": 1
}
```

After connection, background discovery automatically begins (finds tracking sources, numbers).

### 9.2 Disconnect CTM

```
DELETE /saas/ctm/disconnect
Authorization: Bearer <access_token>
```

### 9.3 CTM Status

```
GET /saas/ctm/status
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "connected": true,
  "account_id": "12345",
  "connected_at": "2026-02-10T16:00:00Z",
  "last_sync": "2026-02-16T08:00:00Z",
  "tracking_sources_count": 5,
  "tracking_numbers_count": 12,
  "total_calls_synced": 3456
}
```

### 9.4 List Tracking Sources

```
GET /saas/ctm/sources
Authorization: Bearer <access_token>
```

**Response (200):**
```json
[
  {
    "id": 1,
    "ctm_source_id": "src_12345",
    "source_name": "Google Ads",
    "is_online": true,
    "tracking_numbers_count": 3,
    "total_calls": 456,
    "sync_enabled": true
  }
]
```

### 9.5 Toggle Source Sync

```
POST /saas/ctm/sources/{source_id}/toggle
Authorization: Bearer <access_token>
```

### 9.6 List Tracking Numbers

```
GET /saas/ctm/numbers?source_id=src_12345
Authorization: Bearer <access_token>
```

### 9.7 Run CTM Discovery

```
POST /saas/ctm/discover          (async)
POST /saas/ctm/discover/sync     (synchronous)
Authorization: Bearer <access_token>
```

### 9.8 Pull CTM Call Data

```
POST /saas/ctm/pull
Authorization: Bearer <access_token>
```

**Request body:**
```json
{
  "days_back": 30,
  "include_outbound": false
}
```

### 9.9 Call Data Summary

```
GET /saas/ctm/summary?days=30
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "total_calls": 3456,
  "calls_with_gclid": 1234,
  "calls_with_fbclid": 0,
  "gclid_coverage_percent": 35.7,
  "inbound_calls": 3200,
  "outbound_calls": 256,
  "avg_duration_seconds": 185.5,
  "unique_callers": 2100,
  "calls_by_source": {
    "Google Ads": 1234,
    "Organic": 890,
    "Direct": 567
  }
}
```

### 9.10 Get Call Records (Paginated)

```
GET /saas/ctm/calls?days=30&source=Google+Ads&has_gclid=true&direction=inbound&page=1&page_size=50
Authorization: Bearer <access_token>
```

**Response (200):**
```json
{
  "total": 1234,
  "page": 1,
  "page_size": 50,
  "total_pages": 25,
  "calls": [
    {
      "call_id": "call_abc123",
      "caller_phone": "+15551234567",
      "tracking_number": "+15559876543",
      "source_name": "Google Ads",
      "direction": "inbound",
      "duration_seconds": 245,
      "gclid": "EAIaIQob...",
      "call_datetime": "2026-02-15T14:30:00Z"
    }
  ]
}
```

---

## 10. User Discovery & Sync Control

### 10.1 Run Full Discovery (All Connected Platforms)

```
POST /saas/user/discovery/run
Authorization: Bearer <access_token>
```

Discovers all accounts/properties across connected platforms.

**Response (200):**
```json
{
  "message": "Discovery completed",
  "user_id": "550e8400-...",
  "google_ads_customers": {
    "discovered": 3,
    "new": 1,
    "updated": 2
  },
  "ga4_properties": {
    "discovered": 2,
    "new": 0,
    "updated": 2
  }
}
```

### 10.2 List Google Ads Customers

```
GET /saas/user/customers
Authorization: Bearer <access_token>
```

### 10.3 Enable/Disable Customer Sync

```
POST /saas/user/customers/{customer_id}/sync/enable
POST /saas/user/customers/{customer_id}/sync/disable
Authorization: Bearer <access_token>
```

### 10.4 List GA4 Properties

```
GET /saas/user/ga4/properties
Authorization: Bearer <access_token>
```

### 10.5 Enable/Disable Property Sync

```
POST /saas/user/ga4/properties/{property_id}/sync/enable
POST /saas/user/ga4/properties/{property_id}/sync/disable
Authorization: Bearer <access_token>
```

---

## 11. Admin Endpoints

These require `internal_user=True` on the user record. Regular users get **403**.

### 11.1 Unlock Account

```
POST /saas/admin/unlock-account?email=locked@example.com&reason=User+requested
Authorization: Bearer <admin_access_token>
```

### 11.2 List Locked Accounts

```
GET /saas/admin/locked-accounts
Authorization: Bearer <admin_access_token>
```

**Response (200):**
```json
{
  "count": 2,
  "locked_accounts": [
    {
      "email": "user@example.com",
      "locked_until": "2026-02-16T12:30:00Z",
      "failed_attempts": 10,
      "lockout_reason": "Too many failed login attempts"
    }
  ]
}
```

### 11.3 Revoke User Tokens (Force Logout)

```
POST /saas/admin/revoke-user-tokens?email=user@example.com&reason=Security+concern
Authorization: Bearer <admin_access_token>
```

### 11.4 Blacklist Stats

```
GET /saas/admin/blacklist-stats
Authorization: Bearer <admin_access_token>
```

### 11.5 Audit Log Management

```
POST /saas/admin/audit-logs/archive?dry_run=true
DELETE /saas/admin/audit-logs/archive/old?dry_run=true
GET /saas/admin/audit-logs/retention-stats
Authorization: Bearer <admin_access_token>
```

---

## 12. Error Handling Reference

### 12.1 Standard Error Format

All errors follow the FastAPI HTTPException format:

```json
{
  "detail": "Error message string"
}
```

Or for structured errors:

```json
{
  "detail": {
    "error": "error_code",
    "message": "Human-readable description",
    ...additional_fields
  }
}
```

### 12.2 Error Code Reference

| HTTP Status | Error Code | Meaning | Frontend Action |
|-------------|-----------|---------|-----------------|
| 400 | — | Bad request / validation error | Show error message to user |
| 401 | `invalid_credentials` | Wrong email/password | Show error, note remaining attempts |
| 401 | `token_revoked` | Token was explicitly revoked | Clear tokens, redirect to login |
| 401 | `all_tokens_revoked` | All sessions terminated | Clear tokens, redirect to login |
| 401 | — (Token expired) | Access token expired | Attempt refresh, then redirect to login |
| 403 | `account_locked` | Too many failed attempts | Show lockout timer UI |
| 403 | `email_not_verified` | Email not verified yet | Show verification prompt UI |
| 403 | — (internal_user check) | Not an admin | Hide admin UI elements |
| 404 | — | Resource not found | Show appropriate empty state |
| 429 | `rate_limit_exceeded` | Too many requests | Show retry message with countdown |
| 500 | — | Server error | Show generic error, allow retry |

### 12.3 Handling 401 in the Frontend (Token Refresh Flow)

```javascript
async function apiCall(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      ...options.headers,
      'Authorization': `Bearer ${getAccessToken()}`,
      'Content-Type': 'application/json'
    }
  });

  if (response.status === 401) {
    const error = await response.json();
    const errorCode = error.detail?.error;

    // Token revoked or all sessions terminated — go to login
    if (errorCode === 'token_revoked' || errorCode === 'all_tokens_revoked') {
      clearAllTokens();
      window.location.href = '/login';
      return;
    }

    // Try refresh
    const refreshResult = await refreshAccessToken();
    if (refreshResult.success) {
      // Retry original request with new token
      return fetch(url, {
        ...options,
        headers: {
          ...options.headers,
          'Authorization': `Bearer ${refreshResult.access_token}`,
          'Content-Type': 'application/json'
        }
      });
    }

    // Refresh failed — go to login
    clearAllTokens();
    window.location.href = '/login';
  }

  if (response.status === 403) {
    const error = await response.json();
    if (error.detail?.error === 'email_not_verified') {
      // Show email verification UI
      showVerificationPrompt(error.detail.email);
      return;
    }
    if (error.detail?.error === 'account_locked') {
      showLockoutTimer(error.detail.remaining_seconds);
      return;
    }
  }

  return response;
}
```

---

## 13. Rate Limiting

### 13.1 Limits by Endpoint

| Endpoint | Limit | Window | Key |
|----------|-------|--------|-----|
| `POST /saas/register` | 3 | 1 hour | IP |
| `POST /saas/login` | 5 | 5 min | IP |
| `POST /saas/login` | 10 | 15 min | Email |
| `POST /saas/auth/refresh` | 30 | 1 hour | User |
| `GET /saas/oauth/*/authorize` | 10 | 1 hour | User |
| `POST /saas/auth/resend-verification` | 3 | 1 hour | IP |

### 13.2 Rate Limit Response (429)

```json
{
  "error": "rate_limit_exceeded",
  "message": "Too many attempts. Please try again in 245 seconds.",
  "retry_after": 245
}
```

**Response headers:**
```
Retry-After: 245
X-RateLimit-Limit: 5
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1708099200
```

---

## 14. Security Headers

The backend adds these headers to every response:

```
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
X-XSS-Protection: 1; mode=block
Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; ...
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: geolocation=(), microphone=(), camera=()
```

---

## 15. CORS Configuration

**Allowed origins:**
```
http://localhost:3000
https://localhost:3000
http://localhost:8000
https://127.0.0.1:8000
https://clarionapp.com
https://www.clarionapp.com
https://app.clarionapp.com
```

**Allowed methods:** `GET, POST, PUT, DELETE, PATCH, OPTIONS`

**Credentials:** Allowed (`allow_credentials=True`)

---

## Appendix A: Frontend Pages Required

Based on the API, the Clarion frontend should have these pages/views:

| Page | Purpose | Key Endpoints Used |
|------|---------|-------------------|
| `/register` | User registration | `POST /saas/register` |
| `/login` | User login | `POST /saas/login` |
| `/verify-email` | Prompt to check email | `POST /saas/auth/resend-verification`, `GET /saas/auth/check-verification` |
| `/verification-success` | Landing after email link click | Reads `?status=` query param |
| `/dashboard` | Main overview | Connection statuses, data summaries |
| `/connections` | Manage integrations | OAuth authorize URLs, connection status/test/disconnect |
| `/connections/google-ads` | Google Ads detail | Customers list, sync toggles, data pull trigger |
| `/connections/ga4` | GA4 detail | Properties list, sync toggles, data pull trigger |
| `/connections/salesforce` | Salesforce detail | Objects, fields, mappings, data pull trigger |
| `/connections/ctm` | CTM detail | Connect form, sources, numbers, call data |
| `/settings` | Account settings | Profile, logout all, report compromise |
| `/admin` | Admin panel | Locked accounts, unlock, token revocation, audit logs |

## Appendix B: Typical User Onboarding Flow

```
1. User registers → POST /saas/register
   ├── Receives access_token + refresh_token
   ├── Backend sends verification email
   └── Frontend stores tokens, redirects to /verify-email

2. User verifies email → clicks link in email
   ├── Backend processes GET /saas/auth/verify-email?token=...
   ├── Redirects to /verification-success?status=verified
   └── Frontend shows success, redirects to /dashboard

3. User connects Google Ads → clicks "Connect" on /connections
   ├── Frontend calls GET /saas/oauth/google-ads/authorize?redirect_after=...
   ├── Frontend redirects to auth_url
   ├── User consents on Google
   ├── Backend callback stores tokens, kicks off discovery
   └── User redirected back to /connections?google_ads=connected

4. User connects GA4 → same flow with /saas/oauth/ga4/authorize

5. User connects Salesforce → same flow with /saas/oauth/salesforce/authorize

6. User connects CTM → fills form on /connections/ctm
   ├── Frontend calls POST /saas/ctm/connect with API keys
   └── Backend validates, stores, kicks off discovery

7. Data flows automatically via background tasks
   ├── User can also trigger manual pulls
   └── Dashboard shows data summaries from all sources
```

## Appendix C: Environment Variables Required (Backend)

For reference, these environment variables must be configured on the backend for the SaaS features to work:

```bash
# Authentication
SAAS_JWT_SECRET=<strong-random-secret>
SAAS_REFRESH_SECRET=<strong-random-secret>
SAAS_ACCESS_TOKEN_EXPIRE_MINUTES=30

# Encryption
TOKEN_ENCRYPTION_KEY=<strong-random-key>

# OAuth - Google (used for both Google Ads and GA4)
TEST_SAAS_CLIENT_ID=<google-oauth-client-id>
TEST_SAAS_CLIENT_SECRET=<google-oauth-client-secret>

# OAuth - Salesforce
SAAS_SALESFORCE_CONSUMER_KEY=<salesforce-connected-app-key>
SAAS_SALESFORCE_CONSUMER_SECRET=<salesforce-connected-app-secret>

# URLs
SAAS_BASE_URL=https://app.clarionapp.com

# Email
SMTP_HOST=<smtp-server>
SMTP_PORT=587
SMTP_USER=<smtp-username>
SMTP_PASSWORD=<smtp-password>
FROM_EMAIL=noreply@clarionapp.com
FROM_NAME=Clarion

# Redis
CELERY_BROKER_URL=redis://<redis-host>:6379/0

# Feature Flags
SAAS_REGISTRATION_ENABLED=true
SAAS_FREE_TRIAL_DAYS=14

# Account Security
ACCOUNT_LOCKOUT_ENABLED=true
ACCOUNT_LOCKOUT_MAX_ATTEMPTS=10
ACCOUNT_LOCKOUT_DURATION_MINUTES=10
```
