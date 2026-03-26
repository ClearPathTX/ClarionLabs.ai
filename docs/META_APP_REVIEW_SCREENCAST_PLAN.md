# Meta App Review Screencast Plan

## Goal
Record **one screencast** that covers all eight permissions needed for Advanced Access:
- `pages_read_engagement`
- `pages_manage_metadata`
- `pages_manage_ads`
- `pages_show_list`
- `leads_retrieval`
- `ads_read`
- `ads_management`
- `business_management`

Submit to Meta App Review so any external tenant can connect via OAuth (not just app testers), and so webhook delivery (leadgen events) works reliably in production.

## App Details
- **App ID**: `939439972419910`
- **App Name**: ClarionLabs.AI
- **App Type**: Business (Facebook Login for Business)

---

## Recording Requirements (from Meta docs)

| Requirement | Details |
|---|---|
| Resolution | 1080p or better. Lower monitor to 1440px width for readability |
| Audio | **No audio** — reviewers won't listen to it |
| Language | English UI |
| Format | MP4 (use OBS, Camtasia, Snagit, or similar) |
| Length | Aim for 5-7 minutes (8 permissions need slightly more time) |
| Captions | Add text annotations/captions to explain what's happening |

---

## Pre-Recording Checklist

Before recording, verify:
- [ ] App is set to **Live** mode
- [ ] Privacy Policy URL is set in Settings → Basic
- [ ] App icon (1024x1024) is uploaded in Settings → Basic
- [ ] At least one successful API call has been made using each permission within the last 30 days (your existing connection + polling sync covers this)
- [ ] Test account is an **Admin/Developer** on the app (so OAuth works during recording)
- [ ] Use the Flagler Test org or a demo org with real Meta ad data and leads visible
- [ ] Confirm the webhook endpoint is live (`GET https://api.clarionlabs.ai/meta-leads-webhook/webhook` returns 403)
- [ ] Have at least one connected page with leadgen forms and recent leads

---

## Screencast Flow (Scene by Scene)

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

## Permission-to-Scene Mapping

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
