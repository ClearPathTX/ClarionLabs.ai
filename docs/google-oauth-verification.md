# Google OAuth Verification — Scope Justification & Video Guide

## Scope Justification (1000 char limit)

ClarionLabs.ai is a marketing analytics platform for behavioral health organizations. We use auth/adwords to call GoogleAdsService.SearchStream for read-only retrieval of campaign performance metrics (impressions, clicks, conversions, cost) on a daily sync, and CustomerService.ListAccessibleCustomers for account discovery. We use auth/analytics to call GA4 Data API runReport for read-only retrieval of website traffic metrics (sessions, users, page views, traffic sources) and Admin API listAccountSummaries for property discovery. We never create, modify, or delete any resources. The Google Ads API has no read-only scope — auth/adwords is the only option. For GA4, auth/analytics.readonly lacks Admin API access needed for property discovery. OAuth tokens are encrypted at rest with tenant-isolated storage. Users can disconnect anytime to revoke access.

---

## YouTube Video Guide

### Requirements
- Must demonstrate how the app uses data from both scopes (auth/adwords and auth/analytics)
- Must include ALL OAuth clients assigned to the GCP project
- Upload as **unlisted** on YouTube (Google reviewers need the link, but it doesn't need to be public). **NOT private** — reviewers cannot access private videos.

### CRITICAL: Force a Fresh Consent Screen BEFORE Recording

This is the same lesson we learned twice from Meta rejections: if the Google test account has already authorized ClarionLabs, the OAuth consent screen will be skipped or shown in a truncated form, and Google reviewers will reject the submission for not demonstrating "a user granting app access to the permission/feature." Disconnecting inside ClarionLabs is **not enough** — Google remembers prior authorizations at the account level.

You MUST force Google to re-show the full consent screen listing `auth/adwords` and `auth/analytics`. Pick one:

#### Option 1 — Revoke the app on Google's side (REQUIRED minimum)

1. Go to https://myaccount.google.com/permissions
2. Find **ClarionLabs.ai** under "Third-party apps with account access"
3. Click it → **Remove Access**
4. Also disconnect the Google Ads / GA4 connections inside ClarionLabs (`/saas/settings?tab=connections` → Disconnect)
5. **Verify**: before hitting record, do a dry run of the OAuth flow and confirm the full permission consent screen appears listing **both** `auth/adwords` and `auth/analytics`. If it does not, repeat steps 1-4.

#### Option 2 — Use a fresh Google test account (cleanest)

Use a Google account that has never authorized ClarionLabs. Make sure it has access to at least one Google Ads account and at least one GA4 property so the flow has real data to show.

#### Note: `prompt=consent` is already enabled in the OAuth URL

As a backend safeguard, `prompt=consent` is already appended to both Google Ads and GA4 authorize URLs (see `app/routes/saas_api.py` lines 1050 and 1650). This forces Google to re-show the consent screen even when the user has previously authorized. This reduces the risk of a cached-authorization rejection — but you should still revoke at the account level to be safe.

### Before Recording

1. **App revoked on Google side** — confirmed per CRITICAL section above (non-negotiable).

2. **Dry run confirms the full consent screen appears** listing both `auth/adwords` and `auth/analytics` along with any other scopes.

3. **Check OAuth clients**: Go to Google Auth Platform → Clients in the GCP console. Note every OAuth 2.0 client ID listed — **you must show each one being used in the video, or the submission will be rejected for missing coverage**. Currently the app uses one web client for both Google Ads and GA4 connections. If you see more than one client ID in the console, the plan below needs additional scenes demonstrating the other clients. Confirm the count before recording.

4. **Prepare a test account**: Have a Google account ready that has access to at least one Google Ads account (ideally an MCC with sub-accounts so the account picker has something meaningful to show) and at least one GA4 property. This is the account you'll use to demonstrate the OAuth flow.

5. **Log into ClarionLabs.ai**: Make sure you're logged into the platform with a user account that has an organization set up but NO existing Google Ads or GA4 connections — so you can show the full connect-from-scratch flow. The Flagler Test org or Wellness Haven org both work.

6. **Screen recording tool**: Use QuickTime (Mac), OBS, Camtasia, or Snagit. Record at 1080p minimum. Include microphone narration (unlike Meta, Google reviewers DO watch with audio).

7. **PII blur plan**: Behavioral health is high-sensitivity. Before recording, identify any on-screen elements that could reveal patient-adjacent data — campaign names mentioning specific conditions, lead names/phone numbers in dashboards, GA4 property names that include client identifiers. Plan to blur or crop these in post. When in doubt, blur.

### Video Script & Walkthrough

**Total target length: 4-6 minutes** (longer than original plan to accommodate both scopes + two account pickers)

> **Important**: this walkthrough reflects the **current** app behavior (as of 2026-04-20). Google Ads and GA4 OAuth now have separate authorize flows and each presents its own account/property picker modal after OAuth callback. The previous "GA4 auto-connects with Google Ads" behavior is no longer how the app works — reviewers will see two separate flows.

---

#### Scene 1: Introduction (15-20 seconds)

**Narration:**
"This is a demonstration of how ClarionLabs.ai, a marketing analytics platform for behavioral health organizations, uses the Google Ads and Google Analytics OAuth scopes to read campaign and website analytics data on behalf of our clients."

**On screen:**
- Show the ClarionLabs.ai home page (https://www.clarionlabs.ai/home.html)
- Briefly show the login page

---

#### Scene 2: Log in and navigate to Connections (15-20 seconds)

**Narration:**
"I'll log into our platform and navigate to the Connections page, where users manage their third-party integrations."

**On screen:**
- Log in with your credentials
- Navigate to the SaaS dashboard
- Click on "Connections" in the sidebar (or go to `/saas/settings?tab=connections`)
- Show the connections page with **both** Google Ads and GA4 cards visible in a **not connected** state

---

#### Scene 3: Connect Google Ads — OAuth Consent + Account Picker (60-75 seconds)

**Goal**: Show the full Google Ads OAuth flow end-to-end, including the account selection step that proves user consent is per-account.

**Narration:**
"First, I'll connect a Google Ads account. When I click Connect, I'm redirected to Google's OAuth consent screen requesting the `https://www.googleapis.com/auth/adwords` scope, which is required to read campaign data."

**On screen:**
1. Click the **"Connect"** button on the Google Ads card
2. Google's OAuth consent screen appears — **PAUSE FOR 7-10 SECONDS** and clearly show:
   - The app name "ClarionLabs.ai"
   - The Google account being used
   - The scope being requested: "See, edit, create, and delete your Google Ads accounts and data"
3. **Annotate or circle the `auth/adwords` scope on screen** while paused
4. Click **"Continue"** / **"Allow"** to grant access
5. Browser redirects back to ClarionLabs.ai (`/saas/settings?tab=connections&google_ads=connected`)
6. A **"Discovering accounts..."** banner appears briefly while the background task runs
7. The **Google Ads account picker modal** opens automatically, listing all accessible accounts (MCCs + standalone accounts)

**Narration during picker:**
"After authorization, the app uses `ListAccessibleCustomers` to discover which accounts the user has access to. The user then selects which specific accounts to sync — this gives the user fine-grained control over what data enters our platform."

8. Select one or two accounts in the picker (checkbox them)
9. Click **"Activate N Accounts"**
10. Modal closes, Google Ads card now shows as **Active** with the selected account(s) listed

---

#### Scene 4: Connect GA4 — OAuth Consent + Property Picker (60-75 seconds)

**Goal**: Show that GA4 has its own separate OAuth flow and its own property picker. Important to demonstrate BOTH scopes are being used, since the submission covers both.

**Narration:**
"Next, I'll connect Google Analytics 4. GA4 uses a separate OAuth flow with the `https://www.googleapis.com/auth/analytics` scope, which is required to discover properties via the Admin API and retrieve traffic metrics via the Data API."

**On screen:**
1. Back on the Connections page, click **"Connect"** on the Google Analytics 4 card
2. Google's OAuth consent screen appears — **PAUSE FOR 7-10 SECONDS** and clearly show:
   - The app name "ClarionLabs.ai"
   - The scope being requested: "View and manage your Google Analytics data" (or similar, depending on Google's UI)
3. **Annotate or circle the `auth/analytics` scope on screen** while paused
4. Click **"Continue"** / **"Allow"** to grant access
5. Browser redirects back to ClarionLabs.ai (`/saas/settings?tab=connections&ga4=connected`)
6. A **"Discovering accounts..."** banner appears briefly
7. The **GA4 property picker modal** opens automatically, listing all discovered properties grouped by GA4 account

**Narration during picker:**
"Similarly for GA4, the user sees every property they have access to and explicitly chooses which ones to sync. We don't auto-sync everything — the user stays in control."

8. Select one or two properties in the picker
9. Click **"Activate N Properties"**
10. Modal closes, GA4 card now shows as **Active** with the selected property(ies) listed

---

#### Scene 5: Show Data Usage — Google Ads Dashboard (30-45 seconds)

**Goal**: Show the `auth/adwords` scope producing value for the user.

**Narration:**
"Now I'll show how the synced Google Ads data is used within the platform. This is the campaign analytics dashboard showing performance metrics retrieved through the `auth/adwords` scope."

**On screen:**
- Navigate to the Dashboard page or the Google Ads analytics view
- Show campaign performance charts (impressions, clicks, conversions, cost over time)
- Show the campaign list with metrics
- Optionally show the AI Analyst giving insights about campaign performance
- Scroll through different visualizations so reviewers see the data actually rendering

**Narration:**
"All of this data — impressions, clicks, conversions, cost, CTR, and CPC — is retrieved read-only from the Google Ads API using `GoogleAdsService.SearchStream` queries. We never create, modify, or delete any campaigns, ad groups, or settings."

**PII note**: If any campaign names reference specific behavioral health conditions or client identifiers, blur them in post-production.

---

#### Scene 6: Show Data Usage — Google Analytics Data (30-45 seconds)

**Goal**: Show the `auth/analytics` scope producing value for the user.

**Narration:**
"Here's how we use the Google Analytics data. Our dashboards combine GA4 metrics with advertising data for cross-channel analysis."

**On screen:**
- Show GA4 data in the dashboard (sessions, users, page views, traffic sources)
- Show any cross-channel reports that combine Ads + Analytics data
- Show traffic source breakdowns if available

**Narration:**
"We retrieve sessions, users, page views, bounce rate, and traffic-source data through the GA4 Data API's `runReport` endpoint. This is displayed alongside advertising metrics to help our users understand the full customer journey from ad click to website conversion. All access is read-only."

**PII note**: GA4 property names and URLs may expose client identifiers — blur as needed.

---

#### Scene 7: Server-Side Data Sync Disclosure (15-20 seconds)

**Goal**: Address Google's requirement #5 (same as Meta's) — disclose that the app uses the token server-side.

**Narration:**
"A note on data handling: after the user authorizes the app, the OAuth refresh token is stored encrypted at rest and used server-side by a scheduled background process to sync the selected accounts and properties daily. All API calls are made on behalf of the authenticated user using their token. The app does not use a system user or service account token, and the user's credentials are never exposed client-side or shared with third parties."

**On screen (caption overlay while narrating):**
"Server-side token usage — refresh tokens encrypted at rest, used by scheduled background sync, tenant-isolated, never shared with third parties."

---

#### Scene 8: Show Disconnect Capability (15-20 seconds)

**Narration:**
"Users maintain full control over their connected accounts. They can disconnect at any time, which revokes the OAuth token in our database and immediately stops all data syncing."

**On screen:**
- Go back to the Connections page
- Show the **Disconnect** (trash icon) button on the Google Ads card
- Show the **Disconnect** button on the GA4 card
- (Optional) Click disconnect on one of them and show the confirmation prompt, then confirm — the card should return to the not-connected state

---

#### Scene 9: Closing (10 seconds)

**Narration:**
"That concludes the demonstration of how ClarionLabs.ai uses the `auth/adwords` and `auth/analytics` scopes for read-only marketing analytics, with explicit user consent for each account and property, and the ability to disconnect at any time."

---

### After Recording

1. **Edit** the video if needed — trim dead air, blur any PHI-adjacent data, ensure both consent screens are clearly visible for 7+ seconds each
2. **Upload to YouTube** as **Unlisted** (not Private — Google reviewers cannot access private videos)
3. Copy the YouTube URL
4. Go back to Google Auth Platform → Verification Center → paste the YouTube link
5. Submit the scope justification text (from the top of this document)
6. Submit for review

### Key Mistakes to Avoid

Based on what we learned from the two Meta rejections (same failure modes apply to Google):

1. **Consent screen MUST be fully visible with `auth/adwords` and `auth/analytics` listed** — If your Google account has prior authorization, the consent screen gets skipped or truncated and the reviewer will reject. Revoke the app on Google's side first (see CRITICAL section). If the consent screen doesn't appear or is truncated in your dry run, STOP and fix it before recording.

2. **Don't rush through the OAuth flow** — Pause on each consent screen (Google Ads AND GA4) for at least 7-10 seconds. Annotate the specific scope being requested.

3. **Show the account/property picker for BOTH services** — This is a strong privacy signal to reviewers (user chooses what to sync). Skipping the picker or blowing past it weakens the submission.

4. **Cover BOTH scopes in the video** — The submission is for both `auth/adwords` and `auth/analytics`. The video must demonstrate real data usage for BOTH. Don't just show Google Ads and hand-wave GA4.

5. **Show every OAuth client ID in the GCP project** — Check Google Auth Platform → Clients BEFORE recording. If there's more than one, each must be demonstrated. Currently one web client is expected.

6. **Include server-side usage disclosure (Scene 7)** — Google's review guidelines explicitly require this. 15 seconds. Don't skip it.

7. **Emphasize read-only usage throughout** — Say "read-only" and "we never modify or delete" multiple times in narration. This is what unlocks the "sensitive scope for read-only analytics" use case.

8. **Blur PHI-adjacent data** — Behavioral health is high-sensitivity. Campaign names, lead names, GA4 URLs containing clinic names → blur in post.

9. **Unlisted, not Private** — Private YouTube videos block reviewers. Unlisted is what they need. Double-check before submitting.

10. **Upload in 1080p** — Consent screens must be readable. Lower resolutions get rejected as unreadable.

### Tips for Approval
- Narration is allowed (unlike Meta). Use clear English and explain each scope as it's being granted.
- Show real campaign data and real GA4 traffic data — empty dashboards get rejected as "unable to verify usage."
- If using a test Google account, make sure it has access to at least one real Google Ads account with active campaigns AND at least one GA4 property with real traffic.
- Keep the video focused — 4-6 minutes total. Reviewers watch many submissions and lose patience with long-winded demos.
- Consent screens must be large enough to read. Zoom in if needed or record at higher resolution.
