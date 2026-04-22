# Meta App Review Screencast Plan

## Status

| Permission | Status | Notes |
|---|---|---|
| `pages_show_list` | **Approved** | Approved April 6, 2026 |
| `pages_manage_metadata` | **Approved** | Approved April 6, 2026 |
| `pages_manage_ads` | **Approved** | Approved April 6, 2026 |
| `business_management` | **Approved** | Approved April 6, 2026 |
| `pages_read_engagement` | **Approved** | Approved April 6, 2026 |
| `leads_retrieval` | **Approved** | Approved April 6, 2026 |
| `ads_management` | **Approved** | Approved April 6, 2026 |
| `ads_read` | **Rejected** | "Screencast Not Aligned with Use Case Details" — resubmission needed |

### `ads_read` Rejection Feedback (April 6, 2026 — first rejection, and April 2026 second rejection with identical text)

> Developer Policy 1.6 - Build a Trustworthy Product
> We have determined that your apps' use case is allowed, however, the submitted screencast fails to demonstrate the end-to-end experience of the use case described in the submission notes, hence the requested permission/feature is rejected.

Meta requires the resubmission screencast to show:
1. The complete Meta login flow
2. A user granting app access to the permission/feature
3. The end-to-end experience of the use case for the requested permission/feature
4. Best practices from the Screen Recording Guide: English UI, captions/tooltips, explain buttons and UI elements
5. If server-to-server or system user token: state that explicitly in the screencast

### Post-Mortem: Why the Second Submission Was Also Rejected

The second screencast failed for the same reason as the first — Meta never saw the consent screen granting `ads_read`. Root cause: the test Facebook account had previously authorized ClarionLabs.AI, and disconnecting inside ClarionLabs only deletes the locally-stored token. **Meta's side still remembered the prior authorization**, so on the re-connect during recording, the OAuth flow short-circuited (either skipped the consent screen entirely or showed a stripped-down "you've already approved this" screen that did not list `ads_read`).

From the reviewer's perspective: they saw data appear in a dashboard with no proof the user ever consented to `ads_read`. That fails Meta's requirements #1 and #2 regardless of how good the rest of the screencast was.

**The third submission MUST force a fresh consent screen — see the CRITICAL section below.**

---

## App Details
- **App ID**: `939439972419910`
- **App Name**: ClarionLabs.AI
- **App Type**: Business (Facebook Login for Business)

---

# PART 1 — `ads_read` Resubmission Screencast (CURRENT PRIORITY)

This is a focused screencast **only for `ads_read`**. The other 7 permissions are already approved.

## Recording Requirements

| Requirement | Details |
|---|---|
| Resolution | 1080p or better. Set browser to 1440px width for readability |
| Audio | **No audio** — reviewers won't listen to it |
| Language | English UI |
| Format | MP4 (use OBS, Camtasia, Snagit, or similar) |
| Length | **3-5 minutes** (single permission, but must show full end-to-end flow) |
| Captions | Add text captions throughout explaining every step. Label the permission being demonstrated |

## CRITICAL: Force a Fresh Consent Screen BEFORE Recording

This is the #1 reason both previous submissions were rejected. Disconnecting inside ClarionLabs is **not enough** — Meta remembers prior authorizations against your Facebook account, and will skip or shorten the consent screen on re-connect. You MUST force Meta to re-show the full consent screen with `ads_read` listed. Pick one of these three approaches (option 1 is the minimum, option 3 is belt-and-suspenders):

### Option 1 — Revoke the app on Meta's side (REQUIRED minimum)

1. Go to https://www.facebook.com/settings?tab=applications
2. Find **ClarionLabs.AI** under "Active" apps
3. Click **Remove** / **View and edit → Remove app**
4. Confirm removal — this wipes Meta's memory of all prior authorizations for your account
5. Also disconnect the Meta connection inside ClarionLabs (`/saas/settings?tab=connections` → Disconnect)
6. **Verify**: before hitting record, do a dry run of the OAuth flow and confirm the full permission consent screen appears listing all scopes including `ads_read`. If it does not, repeat step 1-4.

### Option 2 — Use a fresh Meta Test User (cleanest for reviewers)

1. In Meta App Dashboard (App ID `939439972419910`) → **Roles** → **Test Users** → **Add**
2. Create a new test user with no prior authorization history
3. Use this test user's credentials in the screencast
4. Bonus: reviewers prefer seeing test users because it proves the flow works for non-admins

### Option 3 — Add `auth_type=reauthorize` to the OAuth URL (code-level fix, belt-and-suspenders)

Append `&auth_type=reauthorize` to the Meta OAuth authorization URL in the codebase. This forces Meta to re-show the consent screen even when the user has previously authorized. This is worth adding to the OAuth flow **permanently** — it guarantees reviewers always see the consent screen on any future screencast and costs nothing for real users (they just see the consent screen again, which is the normal behavior anyway after a disconnect).

Search for the Meta OAuth URL construction in the codebase (likely in `app/services/meta_oauth*` or `app/routes/meta*`) and append the parameter to the authorization redirect.

---

## Pre-Recording Checklist

Before recording, verify:
- [ ] **App revoked on Meta side** (see CRITICAL section above — this is non-negotiable)
- [ ] **Dry run confirms the full consent screen appears** listing `ads_read` along with other scopes
- [ ] App is set to **Live** mode
- [ ] Privacy Policy URL is set in Settings → Basic
- [ ] App icon (1024x1024) is uploaded in Settings → Basic
- [ ] At least one successful `ads_read` API call within the last 30 days (confirm Meta Ads Pipeline has synced recently)
- [ ] Test account is an **Admin/Developer** on the app (so OAuth works during recording)
- [ ] Use the Flagler Test org or a demo org with **real Meta ad campaigns running and real spend/performance data visible**
- [ ] Meta Ads dashboard (`/saas/meta`) loads correctly with data across all tabs (summary, campaigns, audience, creative)
- [ ] AI Analyst (`/saas/analyst`) is working and can answer Meta Ads questions
- [ ] Meta connection is disconnected inside ClarionLabs (in addition to being revoked on Meta's side)
- [ ] Persistent on-screen overlay prepared reading **"Demonstrating: ads_read"** for the entire recording (addresses Meta requirement #4)

## Screencast Flow (Scene by Scene)

### Scene 1: Introduce the App (30 sec)
**Goal**: Establish context — what the app does and why it needs `ads_read`

1. Open `www.clarionlabs.ai` and log in to the SaaS platform
2. **Caption**: "ClarionLabs.ai is a marketing analytics platform for behavioral health facilities. Clients connect their Meta Ads accounts to view campaign performance and generate AI-powered optimization insights."
3. **Caption**: "This screencast demonstrates the ads_read permission, which allows the app to read campaign structure and performance metrics from the Meta Marketing API."
4. Navigate to the **Connections** page (`/saas/settings?tab=connections`)
5. Show the Meta Ads card in a **disconnected** state
6. **Caption**: "The user starts on the Connections page, where they can connect external advertising platforms. The Meta Ads integration is currently disconnected."

### Scene 2: Complete Meta Login Flow & Grant Permission (45 sec) — MOST IMPORTANT SCENE
**Goal**: Show the full OAuth flow — Meta's requirement #1 and #2. **Both previous rejections were caused by failures in this scene.**

**Before hitting record**: Confirm the app has been revoked on Meta's side per the CRITICAL section above. If the consent screen does not appear in full during your dry run, STOP and fix it before recording.

1. Click **"Connect"** on the Meta Ads card
2. **Caption**: "The user clicks Connect to begin the Meta OAuth authorization flow."
3. Click **"Sign in with Meta"** in the connection modal
4. The browser redirects to Facebook's login page
5. **Enter credentials** — show the full login screen (do not use an already-logged-in browser session; reviewers want to see the login happen)
6. **PAUSE ON THE PERMISSION CONSENT SCREEN for at least 7-10 seconds** — this is the single most important moment of the entire screencast
7. **Annotate `ads_read` with a visible arrow, circle, or highlight** pointing directly at it in the permission list
8. **Caption (on screen during the pause)**: "The Meta OAuth consent screen displays all requested permissions. The ads_read permission (highlighted here) allows the app to read the user's ad account data, including campaigns, ad sets, ads, and performance metrics."
9. Click **Authorize** / **Continue**
10. **Caption**: "The user grants the app access. The app receives an access token that is stored securely server-side."

**If the consent screen does not list `ads_read` or is shown in a truncated/shortened form, STOP RECORDING.** Meta's prior authorization is still cached — go back to the CRITICAL section and fully revoke the app before re-attempting.

### Scene 3: Select Ad Account (30 sec)
**Goal**: Show the account selection step that precedes data access

1. After OAuth callback, the app redirects to the **account selection page** (`/saas/meta-accounts`)
2. Show the list of ad accounts discovered
3. **Caption**: "After authorization, the app discovers the user's ad accounts. The user selects which account(s) to connect for analytics."
4. Select an ad account (e.g., the Flagler test account)
5. Click confirm/continue
6. Complete any remaining setup steps (page selection) to reach the dashboard
7. **Caption**: "The selected ad account's campaign data will now be synced using the ads_read permission via the Meta Marketing API."

### Scene 4: Campaign Data Synced via `ads_read` — Executive Summary (60 sec)
**Goal**: Show the primary use case — campaign analytics powered by `ads_read`. This is the core of the screencast.

1. Navigate to the **Meta Ads dashboard** (`/saas/meta?tab=summary`)
2. **Caption**: "Permission: ads_read — The Meta Ads dashboard displays campaign data retrieved via the Marketing API using the ads_read permission."
3. **Pause on the KPI cards** at the top — show spend, impressions, clicks, leads, CPL, CTR
4. **Caption**: "Key performance metrics — total spend, impressions, clicks, leads, cost per lead, and click-through rate — are all read from the Meta Marketing API using ads_read."
5. Scroll down to the **conversion funnel chart**
6. **Caption**: "The conversion funnel visualizes the user's ad performance from impressions through clicks to leads, helping identify drop-off points."
7. Show the **time-series performance chart** (daily spend/impressions/clicks over time)
8. **Caption**: "Daily performance trends are synced from the Marketing API insights endpoint, which requires ads_read to access campaign-level metrics broken down by date."
9. Show the **Top 5 campaigns table**
10. **Caption**: "Campaign-level data including names, statuses, spend, and lead counts are read using ads_read."

### Scene 5: Campaign Data — Campaigns & Ads Tab (45 sec)
**Goal**: Show deeper campaign/ad structure data that requires `ads_read`

1. Click the **"Campaigns & Ads"** tab (`/saas/meta?tab=campaigns`)
2. **Caption**: "Permission: ads_read — The Campaigns & Ads tab shows detailed campaign structure and ad-level performance."
3. Show the **campaign table** with spend, leads, clicks per campaign
4. **Caption**: "Each campaign's structure (campaigns → ad sets → ads) and associated metrics are read via the Marketing API."
5. Scroll to **Top Ads by Leads** and **Top Ads by Efficiency** sections
6. **Caption**: "Ad-level performance data — including which individual ads drive the most leads and which are most cost-efficient — requires ads_read to access."
7. Show the **Problem Ads** section if visible
8. **Caption**: "The platform identifies underperforming ads by analyzing spend-to-lead ratios and quality rankings, all sourced from ads_read."
9. Show **Campaign Pacing** if visible (budget vs. spend)
10. **Caption**: "Budget pacing compares actual spend against campaign budgets to flag over- or under-delivery."

### Scene 6: Campaign Data — Audience & Creative Tabs (45 sec)
**Goal**: Show demographic and creative analytics powered by `ads_read`

1. Click the **"Audience Analysis"** tab (`/saas/meta?tab=audience`)
2. **Caption**: "Permission: ads_read — Audience analysis shows performance broken down by demographics, interests, and geography."
3. Show **age/gender performance heatmap** or breakdown
4. **Caption**: "Demographic breakdowns (age and gender) with spend, impressions, clicks, and leads per segment are read from the Marketing API insights endpoint using ads_read."
5. Show **geographic performance** (state/city/DMA) if visible
6. Click the **"Creative Analysis"** tab (`/saas/meta?tab=creative`)
7. **Caption**: "Permission: ads_read — Creative analysis shows which ad creatives and CTAs drive the best results."
8. Show **CTA performance**, **quality rankings**, or **image gallery with performance**
9. **Caption**: "Creative metadata, quality rankings, and per-creative performance metrics are all accessed through ads_read."

### Scene 7: AI Analyst Using `ads_read` Data (45 sec)
**Goal**: Show the end-user value — AI insights built on `ads_read` data

1. Navigate to the **AI Analyst** (`/saas/analyst`)
2. **Caption**: "Permission: ads_read — The AI Analyst uses campaign data retrieved via ads_read to generate natural-language insights and recommendations."
3. Type a question like: **"How are my Meta Ads campaigns performing this month?"**
4. Wait for the response to generate
5. **Caption**: "The AI analyzes campaign spend, impressions, clicks, leads, CPL, and performance trends — all sourced from the Marketing API via ads_read — to provide actionable recommendations."
6. Show the AI response with the data summary (spend, leads, top campaigns, etc.)
7. Optionally ask a follow-up: **"Which campaigns should I increase budget on?"**
8. **Caption**: "This demonstrates the end-to-end value of ads_read: campaign data flows from the Meta Marketing API into analytics dashboards and AI-powered optimization insights."

### Scene 8: Server-Side Data Sync Disclosure (15 sec)
**Goal**: Address Meta's requirement #5 — disclose server-to-server usage

1. **Caption**: "Note: This app uses the user's OAuth access token server-side to periodically sync campaign data from the Meta Marketing API. The token is stored encrypted and used by a background sync process to keep dashboard data up to date. There is no system user token — all API calls are made on behalf of the authenticated user."

### Scene 9: Disconnect Flow (15 sec)
**Goal**: Show the user can revoke access

1. Navigate back to **Connections** page (`/saas/settings?tab=connections`)
2. Show the Meta connection in a **connected** state
3. **Caption**: "The user can disconnect their Meta account at any time, which revokes the stored access token and stops all data syncing."
4. Show the **Disconnect** button (do not click it — just show it exists)

---

## Key Mistakes to Avoid (Based on First AND Second Rejections)

1. **Consent screen MUST be fully visible with `ads_read` listed** — This killed both previous submissions. Disconnecting inside ClarionLabs is NOT enough. Revoke the app on Meta's side first (see CRITICAL section). If the consent screen doesn't appear or is truncated, the reviewer will reject again regardless of how good the rest of the video is.
2. **Don't rush through the OAuth flow** — Pause on the consent screen for at least 7-10 seconds with `ads_read` visibly annotated.
3. **Don't skip to the dashboard** — Show every step: login → consent → account selection → data appears. The "end-to-end experience" means the full journey.
4. **Don't show multiple permissions** — This screencast is ONLY about `ads_read`. Don't spend time on leads, page subscriptions, or other features.
5. **Caption every screen with the literal text "Permission: ads_read"** — Every scene caption should include this string. Consider a persistent corner overlay reading "Demonstrating: ads_read" for the entire video.
6. **Show real data** — Empty dashboards or mock data will get rejected. Use an org with active campaigns and real spend.
7. **Disclose server-side usage** — Meta specifically asked about this (requirement #5). Add the server-side sync caption in Scene 8.
8. **Don't show code or API calls** — Meta wants to see the user-facing product, not the backend.
9. **Don't cut scenes to save time** — `ads_read` feeds multiple dashboard views (Summary, Campaigns, Audience, Creative, AI Analyst). Showing only one weakens the "end-to-end" demonstration that Meta requires.

---

# PART 2 — Original All-Permissions Screencast Plan (Reference)

The plan below was used for the initial submission (April 6, 2026). Seven of eight permissions were approved. Kept here for reference.

## Original Recording Requirements

| Requirement | Details |
|---|---|
| Resolution | 1080p or better. Lower monitor to 1440px width for readability |
| Audio | **No audio** — reviewers won't listen to it |
| Language | English UI |
| Format | MP4 (use OBS, Camtasia, Snagit, or similar) |
| Length | Aim for 5-7 minutes (8 permissions need slightly more time) |
| Captions | Add text annotations/captions to explain what's happening |

## Original Pre-Recording Checklist

Before recording, verify:
- [ ] App is set to **Live** mode
- [ ] Privacy Policy URL is set in Settings → Basic
- [ ] App icon (1024x1024) is uploaded in Settings → Basic
- [ ] At least one successful API call has been made using each permission within the last 30 days (your existing connection + polling sync covers this)
- [ ] Test account is an **Admin/Developer** on the app (so OAuth works during recording)
- [ ] Use the Flagler Test org or a demo org with real Meta ad data and leads visible
- [ ] Confirm the webhook endpoint is live (`GET https://api.clarionlabs.ai/meta-leads-webhook/webhook` returns 403)
- [ ] Have at least one connected page with leadgen forms and recent leads

## Original Screencast Flow (Scene by Scene)

### Scene 1: Show the App (30 sec)
**What to show**: The ClarionLabs.ai platform landing/dashboard
**Permissions demonstrated**: _(none — establishes context)_

1. Open `www.clarionlabs.ai` and log in
2. Navigate to the **Connections** page (`/saas/settings`)
3. **Caption**: "ClarionLabs.ai is a marketing analytics platform for behavioral health facilities. Clients connect their Meta Ads accounts to view campaign performance, sync leads from lead forms, and generate AI-powered insights."

### Scene 2: Start OAuth Connection — `business_management` (30 sec)
**What to show**: Initiating the Meta OAuth flow
**Permissions demonstrated**: `business_management`

1. Click **"Connect"** on the Meta Ads card
2. The modal appears showing the OAuth option (recommended)
3. Click **"Sign in with Meta"**
4. **Caption**: "The user clicks Connect to authorize ClarionLabs.ai to access their Meta Ads and Pages data via OAuth."
5. The browser redirects to Facebook's login/authorization page
6. Show the **permission consent screen** — it will display all scopes being requested
7. **Caption**: "The app requests ads_read, ads_management, business_management, pages_read_engagement, pages_manage_metadata, pages_manage_ads, pages_show_list, and leads_retrieval permissions to sync campaign data, page insights, and lead form submissions."
8. Authorize the app

### Scene 3: Account & Page Selection — `business_management`, `pages_show_list`, `pages_manage_metadata` (45 sec)
**What to show**: Selecting which ad account(s) and page(s) to connect
**Permissions demonstrated**: `business_management`, `pages_show_list`, `pages_manage_metadata`

1. After OAuth callback, the app redirects to the **account selection page** (`/saas/meta-accounts`)
2. Show the list of ad accounts discovered (these come from `business_management` — accessing business assets)
3. **Caption**: "business_management allows the app to discover all ad accounts in the user's business portfolio. The user selects which account to connect."
4. Select an ad account and confirm
5. Navigate to the **page selection** step (or show it as part of the same flow)
6. Show the list of Facebook Pages available for connection
7. **Caption**: "pages_show_list allows the app to list all Facebook Pages the user manages. pages_manage_metadata allows the app to subscribe the selected pages to leadgen webhooks, so new leads are delivered in real-time."
8. Select a page (e.g., Flagler Health & Wellness) and confirm
9. Show the confirmation that the page is now subscribed for lead notifications

### Scene 4: Campaign Data — `ads_read` (45 sec)
**What to show**: Reading campaign/ad performance data
**Permissions demonstrated**: `ads_read`

1. Navigate to the **Meta Ads dashboard** or analytics page that shows campaign data
2. Show campaigns, ad sets, and ads synced from the connected account
3. Show performance metrics: spend, impressions, clicks, reach, CTR, CPC, conversions
4. **Caption**: "ads_read allows the app to read campaign structure (campaigns, ad sets, ads) and performance metrics (spend, impressions, clicks, conversions) for analytics and reporting."
5. If available, show a chart or report generated from Meta data
6. Show the AI Analyst insights if any are generated from Meta data

### Scene 5: Page Insights & Engagement — `pages_read_engagement` (30 sec)
**What to show**: Reading page-level data and engagement metrics
**Permissions demonstrated**: `pages_read_engagement`

1. Show any page-level data visible in the dashboard — page info, follower count, or engagement metrics
2. If the connected pages list shows page details (name, category, follower count), highlight this
3. **Caption**: "pages_read_engagement allows the app to read page metadata and engagement data. This is used to display connected page information and verify page identity during the connection flow."
4. Show the connected pages list with page details

### Scene 6: Lead Sync & Retrieval — `leads_retrieval`, `ads_management`, `pages_manage_ads` (60 sec)
**What to show**: Lead forms, synced leads, and real-time lead delivery
**Permissions demonstrated**: `leads_retrieval`, `ads_management`, `pages_manage_ads`

1. Navigate to the **Meta Leads** page that shows leads synced from lead forms
2. Show the list of lead forms discovered across connected pages
3. **Caption**: "pages_manage_ads and ads_management enable access to lead ad forms on connected pages. leads_retrieval allows the app to read the actual lead data submitted through those forms — name, phone, email, and form responses."
4. Show leads that have been synced with their field data (name, phone, etc.)
5. Show lead detail view with the full form submission data
6. **Caption**: "Leads are synced both via real-time webhook delivery (using the leadgen subscription from pages_manage_metadata) and periodic polling (using leads_retrieval). This ensures no leads are missed."
7. If the CRM or auto-dialer interface shows Meta-sourced leads, show that view
8. Show a lead being promoted to the auto-dialer or CRM pipeline

### Scene 7: Data in Action (30 sec)
**What to show**: How the data benefits the end user
**Permissions demonstrated**: _(all — shows combined value)_

1. Show any **dashboard, report, or insight** that combines Meta data
2. Could be: campaign performance trends, cost-per-lead analysis, AI recommendations
3. **Caption**: "The platform combines Meta Ads data, page insights, and lead form submissions to provide real-time analytics, AI-powered campaign insights, and automated lead management — helping behavioral health facilities optimize their marketing spend and respond to leads faster."

### Scene 8: Disconnect Flow (15 sec)
**What to show**: User can revoke access
**Permissions demonstrated**: _(none — shows data governance)_

1. Go back to **Connections** page
2. Show the **Disconnect** option on the Meta connection
3. **Caption**: "Users can disconnect their Meta account at any time, which revokes access, unsubscribes webhooks, and removes the stored token."

---

## Original Permission-to-Scene Mapping

| Permission | Primary Scene(s) | What to Show |
|---|---|---|
| `business_management` | Scene 2, 3 | OAuth consent screen, ad account discovery |
| `pages_show_list` | Scene 3 | Listing Facebook Pages the user manages |
| `pages_manage_metadata` | Scene 3 | Page selection, webhook subscription confirmation |
| `ads_read` | Scene 4 | Campaign/ad set/ad data, performance metrics |
| `pages_read_engagement` | Scene 5 | Connected page details, page metadata |
| `leads_retrieval` | Scene 6 | Lead data from forms (name, phone, email) |
| `ads_management` | Scene 6 | Lead form structure, form discovery |
| `pages_manage_ads` | Scene 6 | Access to lead ad forms on connected pages |

---

## Permission Descriptions (for the text fields in App Review)

### `pages_read_engagement` — Description
> ClarionLabs.ai is a marketing analytics platform for behavioral health facilities. We use pages_read_engagement to read page-level metadata and engagement information for Facebook Pages connected by our clients. This allows us to display page identity (name, category, follower count) in our dashboard, verify page ownership during the connection flow, and provide page-level analytics alongside campaign performance data. Without pages_read_engagement, we would be unable to display basic page information or verify which pages belong to the connecting user.

### `pages_manage_metadata` — Description
> ClarionLabs.ai uses pages_manage_metadata to subscribe our clients' Facebook Pages to leadgen webhooks during the onboarding flow. When a client connects a page, we call the subscribed_apps API to register for real-time lead notifications — so when a potential patient submits a lead form on Facebook, our platform receives the event instantly and routes it to the client's CRM and auto-dialer for immediate follow-up. We do not modify any page content, settings, or metadata — our use is limited to managing webhook subscriptions for lead delivery. Without pages_manage_metadata, we would be unable to receive real-time lead notifications and would have to rely solely on delayed polling.

### `pages_manage_ads` — Description
> ClarionLabs.ai uses pages_manage_ads to access lead ad forms associated with our clients' Facebook Pages. When a client connects a page, we use this permission to discover and read leadgen forms attached to that page — including form names, field configurations, and submission endpoints. This is essential for our lead sync pipeline, which maps form fields to our CRM schema and retrieves submitted leads for immediate follow-up by the client's admissions team. We do not create, modify, or delete any ads — our access is read-only for lead form discovery on connected pages. Without pages_manage_ads, we would be unable to discover lead forms on connected pages or sync lead submissions.

### `pages_show_list` — Description
> ClarionLabs.ai uses pages_show_list to retrieve the list of Facebook Pages managed by our clients during the OAuth onboarding flow. After a user authenticates, we call the /me/accounts endpoint to display all pages they manage, allowing them to select which page(s) to connect to our platform for lead form syncing and webhook subscriptions. This is a prerequisite step before we can subscribe pages to leadgen webhooks or access lead forms. Without pages_show_list, we would be unable to present the user with their available pages during the connection flow.

### `leads_retrieval` — Description
> ClarionLabs.ai uses leads_retrieval to read lead data submitted through our clients' Meta Lead Ad forms. When a potential patient fills out a lead form on Facebook or Instagram, we retrieve the submitted field data (name, phone number, email, and custom form responses) and sync it into our integrated CRM and auto-dialer system. This enables our clients' admissions teams to contact leads within minutes of submission — which is critical in behavioral health where timely outreach significantly impacts patient outcomes. Without leads_retrieval, we would be unable to access the actual lead submission data from Meta's lead forms.

### `ads_read` — Description
> ClarionLabs.ai is a marketing analytics platform for behavioral health facilities. We use ads_read to sync our clients' Meta Ads campaign data — including campaigns, ad sets, ads, and performance metrics (spend, impressions, clicks, reach, conversions) — into our analytics dashboard. This data powers real-time performance reporting, cost-per-lead analysis, and AI-generated campaign optimization insights. Without ads_read, our clients would not be able to view or analyze their Meta Ads performance within our platform.

### `ads_management` — Description
> ClarionLabs.ai uses ads_management to access our clients' Meta Lead Ad forms and retrieve the form structure (form names, fields, questions) across their connected pages. This allows us to discover which lead forms exist, display them in our dashboard, and map form fields to our CRM schema for proper lead data ingestion. We do not create, modify, or delete any ads or campaigns — our access is read-only for lead form discovery purposes. Without ads_management, we would be unable to discover and display lead form structure or properly map form fields during lead sync.

### `business_management` — Description
> ClarionLabs.ai uses business_management to discover and access ad accounts within our clients' Meta Business portfolios during the OAuth onboarding flow. When a client connects their Meta account, we use this permission to list their available ad accounts so they can select which account(s) to connect to our platform. This is essential for our multi-tenant architecture where each client organization connects their own business assets. Without business_management, we would not be able to programmatically discover which ad accounts belong to the connecting user's business.

---

## Tips for Approval

1. **Show real data** — Use a test account with actual Meta ad campaigns and leads, not empty states
2. **Keep it simple** — Don't over-explain. Show the flow naturally with clear captions
3. **One permission per scene** — Make it obvious which permission enables each feature. Use the permission-to-scene mapping above
4. **Don't show code** — Meta wants to see the user-facing app, not the backend
5. **Don't rush** — Pause on each screen long enough for reviewers to read captions and see the data
6. **Unique descriptions** — Do NOT copy-paste between permission descriptions (Meta flags this). Each description above is unique
7. **Make API calls first** — Ensure at least one successful API call per permission within 30 days of submission
8. **Label permissions on screen** — Consider adding a text overlay naming the permission being demonstrated in each scene (e.g., "Permission: leads_retrieval" in the corner)
9. **Show the webhook subscription** — When connecting a page, pause on the success confirmation to show that webhook subscription was established (this demonstrates `pages_manage_metadata` usage)

---

## After Submission

- Expect review within **1-7 business days**
- If rejected, Meta provides specific feedback on what to fix
- Once approved, all eight permissions get Advanced Access and any Meta user can connect via OAuth
- **Critical**: Advanced Access on `leads_retrieval` is likely required for Meta to deliver leadgen webhook events to our endpoint — this is the primary motivation for this submission
- Apps with Advanced Access require **Ongoing Review** (annual), but Facebook Login for Business apps have reduced compliance requirements

---

## References

- [App Review Sample Submission — Marketing API](https://developers.facebook.com/docs/app-review/resources/sample-submissions/marketing-api/)
- [App Review Screen Recordings Guide](https://developers.facebook.com/docs/app-review/submission-guide/screen-recordings/)
- [Facebook Login for Business Requirements](https://developers.facebook.com/docs/facebook-login/facebook-login-for-business/)
