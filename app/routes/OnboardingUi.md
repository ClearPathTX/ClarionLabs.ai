# SaaS Marketing Data Platform
## Frontend Developer Guide
### User Authentication & OAuth Onboarding Flow

**Version:** 1.0  
**Last Updated:** 2026-01-19

---

## Overview

This document defines the complete frontend-facing technical specification for **user authentication** and **OAuth onboarding** within the SaaS Marketing Data Platform.

> **Environment Note**
>
>- Local / Dev Base URL: `http://127.0.0.1:8000/saas`
>- **Production Base URL (App Runner):**
>  `https://e3z9nxkuet.us-east-2.awsapprunner.com/saas`
>
> ⚠️ Only the **base URL changes** between environments. **All routes, payloads, and flows remain identical.**

The platform integrates with:
- Google Ads API (MCC supported)
- Google Analytics 4 (GA4)
- Salesforce CRM
- Call Tracking Metrics (CTM)

Key capabilities:
- Secure JWT-based user authentication
- OAuth 2.0 onboarding for external services
- Automated post-OAuth data discovery
- Connection health monitoring

---

## Authentication Architecture

### 1. SaaS User Authentication

Primary authentication layer for accessing the platform.

| Component | Value |
|--------|------|
| Base URL | `/saas` |
| Token Type | Bearer JWT |
| Token Expiry | 30 minutes |
| Password Hashing | PBKDF2 |
| Token Signing | HMAC-SHA256 |

JWTs are returned on registration and login and must be attached to all authenticated requests.

---

### 2. OAuth Service Integration

Secondary authentication layer used to connect third‑party services.

- OAuth 2.0 authorization code flow
- Offline access with refresh tokens
- Per-service onboarding pipelines
- Background automation triggered after successful connection

---

## User Registration & Login Flow

### Registration

**Endpoint**
```
POST /saas/register
```

**Request Body**
```json
{
  "email": "user@company.com",
  "password": "SecurePass123!",
  "company_name": "Acme Marketing Inc",
  "first_name": "John",
  "last_name": "Smith"
}
```

**Behavior**
- Email uniqueness validation
- Minimum 8‑character password
- 14‑day trial creation
- Immediate JWT issuance

**Response – 201 Created**
```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "user_id": "uuid",
  "expires_in": 1800
}
```

---

### Login

**Endpoint**
```
POST /saas/login
```

**Request Body**
```json
{
  "email": "user@company.com",
  "password": "SecurePass123!"
}
```

**Response – 200 OK**
```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "user_id": "uuid",
  "expires_in": 1800
}
```

---

### User Profile

**Endpoint**
```
GET /saas/profile
```

**Headers**
```
Authorization: Bearer <access_token>
```

**Response**
```json
{
  "user_id": "uuid",
  "email": "user@company.com",
  "company_name": "Acme Marketing Inc",
  "subscription_tier": "free",
  "subscription_status": "trialing",
  "trial_ends_at": "2026-01-30T20:44:01Z",
  "created_at": "2026-01-16T20:44:01Z"
}
```

---

## OAuth Onboarding Flow

### Flow Overview

1. Frontend requests OAuth authorization URL
2. User is redirected to provider
3. User grants permissions
4. Provider redirects back with authorization code
5. Backend exchanges code for tokens
6. Background automation discovers and syncs data

---

### Google Ads OAuth

**Authorization URL**
```
GET /saas/oauth/google-ads/authorize
```

**Headers**
```
Authorization: Bearer <access_token>
```

**Optional Query Params**
- `redirect_after` – frontend route after completion

**Response**
```json
{ "auth_url": "https://accounts.google.com/o/oauth2/..." }
```

**Callback**
```
GET /saas/oauth/google-ads/callback
```

**Callback Response**
```json
{
  "message": "Google Ads connected successfully",
  "service": "google_ads",
  "connected": true,
  "automation": "queued"
}
```

---

### Google Analytics 4 OAuth

- **Authorize:** `GET /saas/oauth/ga4/authorize`
- **Callback:** `GET /saas/oauth/ga4/callback`
- **Scopes:** `analytics.readonly`, `analytics`

---

### Salesforce OAuth

- **Authorize:** `GET /saas/oauth/salesforce/authorize`
- **Callback:** `GET /saas/oauth/salesforce/callback`
- **Scopes:** `api`, `refresh_token`, `offline_access`

---

## Connection Status Monitoring

**Endpoint**
```
GET /saas/connections/status
```

**Response**
```json
{
  "google_ads": { "connected": true, "healthy": true },
  "ga4": { "connected": false, "healthy": false },
  "salesforce": { "connected": false, "healthy": false },
  "ctm": { "connected": false, "healthy": false }
}
```

---

## API Route Reference

### Authentication
- `POST /saas/register`
- `POST /saas/login`
- `GET /saas/profile`

### OAuth Authorization
- `GET /saas/oauth/google-ads/authorize`
- `GET /saas/oauth/ga4/authorize`
- `GET /saas/oauth/salesforce/authorize`

### OAuth Callbacks (Backend)
- `GET /saas/oauth/google-ads/callback`
- `GET /saas/oauth/ga4/callback`
- `GET /saas/oauth/salesforce/callback`

### Connection Management
- `GET /saas/connections/status`
- `POST /saas/connections/{service}/test`
- `DELETE /saas/connections/{service}`
- `POST /saas/connections/ctm`

---

## Data Models

### User
```ts
interface User {
  id: string;
  email: string;
  company_name: string;
  subscription_tier: "free" | "basic" | "pro" | "enterprise";
  subscription_status: "trialing" | "active" | "canceled" | "past_due";
  trial_ends_at?: string;
  created_at: string;
}
```

### Token Response
```ts
interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  user_id: string;
  expires_in: number;
}
```

### Connection Status
```ts
interface ServiceConnection {
  connected: boolean;
  healthy: boolean;
  connected_at?: string;
  last_refresh?: string;
  error_message?: string;
}
```

---

## Error Handling

### HTTP Status Codes

| Code | Meaning |
|----|-------|
| 200 | OK |
| 201 | Created |
| 400 | Bad Request |
| 401 | Unauthorized |
| 404 | Not Found |
| 429 | Rate Limited |
| 500 | Server Error |

### Error Format
```json
{ "detail": "Error message" }
```

### Best Practices
- Always check response codes
- Display user‑friendly messages
- Handle token expiration gracefully
- Retry transient failures
- Log errors securely

---

**End of Document**

