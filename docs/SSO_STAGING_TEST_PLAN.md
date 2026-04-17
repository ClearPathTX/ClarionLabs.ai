# SSO/SAML Staging Test Plan

**Ticket:** 86e00fxe7 — Implement SSO/SAML Authentication (Enterprise)
**Branch:** `feat/sso-saml-authentication-86e00fxe7`
**Date:** 2026-03-25

---

## Pre-Deployment Checks

### 1. Docker Build
- [ ] `docker-compose build` succeeds (new `libxmlsec1-dev` dependency)
- [ ] No import errors on container startup (`python3-saml`, `authlib` installed)
- [ ] Backend health check passes: `GET /health` returns 200

### 2. Database Migration
- [ ] Migration `098_add_sso_fields` runs cleanly on staging
- [ ] Verify columns exist: `users.sso_provider`, `users.sso_subject_id`, `users.sso_linked_at`
- [ ] Verify column exists: `organizations.sso_config`
- [ ] Existing users/orgs unaffected (new columns are nullable)

---

## Regression Tests (Existing Features)

These are the highest-risk areas because files were modified.

### 3. Login Page — Normal Password Login (Login.tsx was modified)
- [ ] Navigate to `/login`
- [ ] Page loads with email, password fields, "Access Platform" button visible
- [ ] Enter a valid SaaS email + password → login succeeds, splash animation plays, redirects to `/saas/dashboard`
- [ ] Enter invalid password → "Invalid email or password" error shows
- [ ] Enter invalid email → "Invalid email or password" error shows
- [ ] "Forgot password?" link opens modal
- [ ] "Sign Up for ClarionLabs" button navigates to `/saas/register`
- [ ] "Try Interactive Demo" button works (demo login flow)
- [ ] Password field is visible immediately (no SSO detection for non-SSO email)
- [ ] Typing in email field and tabbing to password field does NOT cause any visual glitch or delay (the SSO check fires on blur but should be invisible for non-SSO domains)

### 4. Login Page — Email Domain SSO Check (New behavior)
- [ ] Enter a non-SSO email (e.g., `user@gmail.com`) and tab out → password field stays visible, no SSO banner appears
- [ ] If the `/sso/check-domain` API is slow or fails, login still works normally (graceful degradation)
- [ ] No console errors during normal login flow

### 5. Admin Console (SaaSAdminConsole.tsx was modified)
- [ ] Navigate to `/saas/admin`
- [ ] All existing tabs load correctly: Overview, Team, Connections, Billing, Settings
- [ ] New "SSO" tab appears between Billing and Settings
- [ ] Clicking each non-SSO tab still shows correct content
- [ ] Overview tab shows correct org info, subscription, member count
- [ ] Team tab shows members, invite flow works
- [ ] Connections tab shows OAuth connections
- [ ] Billing tab shows plan details
- [ ] Settings tab shows timezone, notifications, branding (loads without error)
- [ ] Tab switching preserves state (e.g., unsaved settings warning still works)

### 6. SaaS API Login Endpoint (saas_api.py was modified)
- [ ] Normal SaaS password login via API still returns tokens
- [ ] Email verification enforcement still works (unverified users get 403)
- [ ] Inactive user login still returns 401
- [ ] Legacy password hash upgrade still works (if applicable)

### 7. App Routing (App.tsx was modified)
- [ ] All existing routes still work: `/login`, `/saas/dashboard`, `/saas/admin`, `/saas/register`, `/saas/profile`, `/saas/team`, etc.
- [ ] Unauthenticated access redirects to `/login`
- [ ] `/saas/login` still redirects to `/login`
- [ ] New route `/sso/callback` is accessible (shows loading spinner when hit directly)

### 8. API Service (saasApi.ts was modified)
- [ ] `saasApi.login()` still works (used by login page)
- [ ] `saasApi.getProfile()` still works (used after login)
- [ ] `saasApi.demoLogin()` still works (used by demo button)
- [ ] Token refresh flow still works (leave session idle, then interact)

---

## New SSO Feature Tests

### 9. SSO Admin Config (No IdP needed)
- [ ] Navigate to Admin Console → SSO tab
- [ ] Page shows "Single Sign-On (SSO)" heading with "Enable SSO" toggle
- [ ] Toggle is OFF by default (no config exists yet)
- [ ] Enable SSO toggle → provider type dropdown, email domains input appear
- [ ] Provider type defaults to "SAML 2.0"
- [ ] Switch to "OpenID Connect" → OIDC fields appear (Client ID, Secret, Discovery URL)
- [ ] Switch back to "SAML 2.0" → SAML fields appear (Entity ID, SSO URL, Certificate, Metadata URL)
- [ ] Enter test config:
  - Allowed domains: `testcompany.com`
  - IdP Entity ID: `https://test-idp.example.com`
  - IdP SSO URL: `https://test-idp.example.com/saml/sso`
  - IdP Certificate: paste a dummy PEM certificate
- [ ] Click "Save Configuration" → success (no error)
- [ ] Reload page → SSO tab shows saved config (certificate shows as "configured")
- [ ] "SP Metadata URL" link appears and points to `/sso/saml/metadata/{slug}`
- [ ] Role mapping section: enter admin groups, change default role
- [ ] "Enforce SSO-only Login" toggle appears with yellow warning when enabled
- [ ] Click "Test Configuration" → shows result (may fail with dummy config, but should not crash)
- [ ] Click "Remove SSO" → confirmation dialog → config is cleared

### 10. SSO Domain Check API
- [ ] `GET /sso/check-domain?email=user@nonexistent.com` → `{"sso_enabled": false, "provider_type": null, "org_slug": null}`
- [ ] Configure SSO on a staging org with `allowed_domains: ["testdomain.com"]`
- [ ] `GET /sso/check-domain?email=user@testdomain.com` → `{"sso_enabled": true, "provider_type": "saml", "org_slug": "<slug>"}`

### 11. SSO Login Flow on Login Page (Requires configured SSO org)
- [ ] On login page, enter an email with an SSO-configured domain (e.g., `user@testdomain.com`)
- [ ] Tab out of email field → "Your organization uses Single Sign-On" banner appears
- [ ] Password field is hidden, replaced by "Sign in with SSO" button with Shield icon
- [ ] "Use password instead" link appears below SSO button
- [ ] Click "Use password instead" → password field reappears
- [ ] Click "Sign in with SSO" → browser navigates to `/sso/saml/login/{slug}` (will fail with dummy IdP, but should redirect or show error, not crash)

### 12. SSO-Only Enforcement (Requires configured SSO org)
- [ ] Configure SSO on staging org with `enforce_sso: true`
- [ ] Attempt password login with a user from that org → 403 "This organization requires SSO login"
- [ ] Attempt password login with a superuser from that org → login succeeds (bypass)
- [ ] Disable enforcement (`enforce_sso: false`) → password login works again

### 13. SP Metadata Endpoint
- [ ] `GET /sso/saml/metadata/{org_slug}` returns XML with Content-Type `application/xml`
- [ ] XML contains correct `entityID` and `AssertionConsumerService` URL
- [ ] Non-existent slug returns 404
- [ ] Org without SSO configured returns 400

### 14. SSO Callback Page
- [ ] Navigate to `/sso/callback` directly → shows loading spinner briefly, then error ("Missing authentication token")
- [ ] "Back to Login" button returns to `/login`
- [ ] Navigate to `/sso/callback#token=fake&refresh=fake&user_id=1` → attempts to store tokens and redirect (will fail at profile fetch, but should handle gracefully)

---

## End-to-End SSO Flow (Requires Real IdP)

If you have access to a test Okta/Azure AD instance:

### 15. Full SAML Flow
- [ ] Configure real IdP metadata in Admin Console SSO tab
- [ ] "Test Configuration" returns success
- [ ] On login page, enter SSO email domain → SSO button appears
- [ ] Click "Sign in with SSO" → redirects to IdP login page
- [ ] Authenticate at IdP → redirected back to `/sso/callback`
- [ ] Token is stored, user profile is loaded, redirected to `/saas/dashboard`
- [ ] New user: check that JIT provisioning created user + org membership
- [ ] Existing user: check that `sso_provider` and `sso_subject_id` were set
- [ ] Check audit log for "sso_login" entry

### 16. Full OIDC Flow (Google Workspace)
- [ ] Configure OIDC with Google OAuth client in Admin Console
- [ ] On login page, enter Google Workspace email → SSO button appears
- [ ] Click "Sign in with SSO" → redirects to Google login
- [ ] Authenticate → redirected back, tokens stored, dashboard loads

---

## Edge Cases

### 17. Concurrent/Multi-org
- [ ] User belongs to Org A (no SSO) and Org B (SSO enabled) → login page shows SSO only if email domain matches Org B
- [ ] Two orgs claim same email domain → first match is returned (no crash)

### 18. Error Handling
- [ ] Backend down during SSO check → login page falls back to password silently
- [ ] Invalid SAML response from IdP → redirected to `/login?sso_error=...`, error displayed
- [ ] OIDC state mismatch → redirected to login with error
- [ ] Expired SAML request ID → rejection (if >10 minutes between AuthnRequest and Response)

---

## Sign-Off

| Area | Tested By | Date | Pass/Fail | Notes |
|------|-----------|------|-----------|-------|
| Docker build | | | | |
| Migration | | | | |
| Normal login (regression) | | | | |
| Admin console tabs (regression) | | | | |
| SSO admin config UI | | | | |
| SSO domain detection (login page) | | | | |
| SSO enforcement | | | | |
| SP metadata endpoint | | | | |
| Full SAML flow (if IdP available) | | | | |
