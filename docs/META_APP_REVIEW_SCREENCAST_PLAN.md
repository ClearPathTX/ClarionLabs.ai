# Meta App Review Screencast Plan

## Goal
Record **one screencast** that covers all three permissions needed for Advanced Access:
- `ads_read`
- `ads_management`
- `business_management`

Submit to Meta App Review so any external tenant can connect via OAuth (not just app testers).

## App Details
- **App ID**: `1590484125710545`
- **App Name**: ClarionDB
- **App Type**: Business (Facebook Login for Business)

---

## Recording Requirements (from Meta docs)

| Requirement | Details |
|---|---|
| Resolution | 1080p or better. Lower monitor to 1440px width for readability |
| Audio | **No audio** — reviewers won't listen to it |
| Language | English UI |
| Format | MP4 (use OBS, Camtasia, Snagit, or similar) |
| Length | Not specified, aim for 3-5 minutes |
| Captions | Add text annotations/captions to explain what's happening |

---

## Pre-Recording Checklist

Before recording, verify:
- [ ] App is set to **Live** mode
- [ ] Privacy Policy URL is set in Settings → Basic
- [ ] App icon (1024x1024) is uploaded in Settings → Basic
- [ ] At least one successful API call has been made using each permission within the last 30 days (your test connection already covers this)
- [ ] Test account is an **Admin/Developer** on the app (so OAuth works during recording)
- [ ] Use the Flagler Test org or a demo org with real Meta ad data visible

---

## Screencast Flow (Scene by Scene)

### Scene 1: Show the App (30 sec)
**What to show**: The ClarionLabs.ai platform landing/dashboard

1. Open `www.clarionlabs.ai` and log in
2. Navigate to the **Connections** page (`/saas/settings`)
3. **Caption**: "ClarionLabs.ai is a marketing analytics platform for behavioral health facilities. Clients connect their Meta Ads accounts to view campaign performance, sync leads, and generate AI-powered insights."

### Scene 2: Start OAuth Connection — `business_management` (30 sec)
**What to show**: Initiating the Meta OAuth flow

1. Click **"Connect"** on the Meta Ads card
2. The modal appears showing the OAuth option (recommended)
3. Click **"Sign in with Meta"**
4. **Caption**: "The user clicks Connect to authorize ClarionLabs.ai to access their Meta Ads data via OAuth."
5. The browser redirects to Facebook's login/authorization page
6. Show the **permission consent screen** — it will display the scopes being requested
7. **Caption**: "The app requests ads_read, ads_management, and business_management permissions. business_management allows the app to access the user's ad accounts across their business portfolio."
8. Authorize the app

### Scene 3: Account Selection — `business_management` (30 sec)
**What to show**: Selecting which ad account(s) to connect

1. After OAuth callback, the app redirects to the **account selection page** (`/saas/meta-accounts`)
2. Show the list of ad accounts discovered (these come from `business_management` — accessing business assets)
3. **Caption**: "The business_management permission allows the app to discover all ad accounts in the user's business portfolio. The user selects which account to connect."
4. Select an ad account and confirm

### Scene 4: Campaign Data — `ads_read` (45 sec)
**What to show**: Reading campaign/ad performance data

1. Navigate to the **Meta Ads dashboard** or analytics page that shows campaign data
2. Show campaigns, ad sets, and ads synced from the connected account
3. Show performance metrics: spend, impressions, clicks, reach, CTR, CPC, conversions
4. **Caption**: "ads_read allows the app to read campaign structure (campaigns, ad sets, ads) and performance metrics (spend, impressions, clicks, conversions) for analytics and reporting."
5. If available, show a chart or report generated from Meta data
6. Show the AI Analyst insights if any are generated from Meta data

### Scene 5: Lead Sync — `ads_management` (45 sec)
**What to show**: Accessing lead form data and syncing leads

1. Navigate to a page that shows **Meta Lead Ads** data (leads synced from lead forms)
2. Show the list of lead forms discovered across pages
3. Show leads that have been synced with their field data (name, phone, etc.)
4. **Caption**: "ads_management enables access to lead ad forms and lead data. The app syncs leads from Meta Lead Forms into the CRM for follow-up by the client's team."
5. Show a lead detail or the CRM view where Meta leads appear
6. If the auto-dialer or lead management interface shows Meta-sourced leads, show that

### Scene 6: Data in Action (30 sec)
**What to show**: How the data benefits the end user

1. Show any **dashboard, report, or insight** that combines Meta data
2. Could be: campaign performance trends, cost-per-lead analysis, AI recommendations
3. **Caption**: "The platform uses Meta Ads data to provide real-time analytics, AI-powered campaign insights, and automated lead management — helping behavioral health facilities optimize their marketing spend."

### Scene 7: Disconnect Flow (15 sec)
**What to show**: User can revoke access

1. Go back to **Connections** page
2. Show the **Disconnect** option on the Meta connection
3. **Caption**: "Users can disconnect their Meta account at any time, which revokes access and removes the stored token."

---

## Permission Descriptions (for the text fields in App Review)

### `ads_read` — Description
> ClarionLabs.ai is a marketing analytics platform for behavioral health facilities. We use ads_read to sync our clients' Meta Ads campaign data — including campaigns, ad sets, ads, and performance metrics (spend, impressions, clicks, reach, conversions) — into our analytics dashboard. This data powers real-time performance reporting, cost-per-lead analysis, and AI-generated campaign optimization insights. Without ads_read, our clients would not be able to view or analyze their Meta Ads performance within our platform.

### `ads_management` — Description
> ClarionLabs.ai uses ads_management to access our clients' Meta Lead Ad forms and retrieve leads submitted through those forms. We sync lead data (name, phone, email, form responses) from Meta Lead Forms into our integrated CRM and auto-dialer system, enabling our clients' admissions teams to follow up on leads in real-time. We do not create, modify, or delete any ads or campaigns — our access is read-only for lead retrieval purposes. Without ads_management, we would be unable to sync leads from Meta Lead Forms into our CRM.

### `business_management` — Description
> ClarionLabs.ai uses business_management to discover and access ad accounts within our clients' Meta Business portfolios during the OAuth onboarding flow. When a client connects their Meta account, we use this permission to list their available ad accounts so they can select which account(s) to connect to our platform. This is essential for our multi-tenant architecture where each client organization connects their own business assets. Without business_management, we would not be able to programmatically discover which ad accounts belong to the connecting user's business.

---

## Tips for Approval

1. **Show real data** — Use a test account with actual Meta ad campaigns and leads, not empty states
2. **Keep it simple** — Don't over-explain. Show the flow naturally with clear captions
3. **One permission per scene** — Make it obvious which permission enables each feature
4. **Don't show code** — Meta wants to see the user-facing app, not the backend
5. **Don't rush** — Pause on each screen long enough for reviewers to read captions and see the data
6. **Unique descriptions** — Do NOT copy-paste between permission descriptions (Meta flags this)
7. **Make API calls first** — Ensure at least one successful API call per permission within 30 days of submission

---

## After Submission

- Expect review within **1-7 business days**
- If rejected, Meta provides specific feedback on what to fix
- Once approved, all three permissions get Advanced Access and any Meta user can connect via OAuth
- Apps with Advanced Access require **Ongoing Review** (annual), but Facebook Login for Business apps have reduced compliance requirements

---

## References

- [App Review Sample Submission — Marketing API](https://developers.facebook.com/docs/app-review/resources/sample-submissions/marketing-api/)
- [App Review Screen Recordings Guide](https://developers.facebook.com/docs/app-review/submission-guide/screen-recordings/)
- [Facebook Login for Business Requirements](https://developers.facebook.com/docs/facebook-login/facebook-login-for-business/)
