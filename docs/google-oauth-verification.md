# Google OAuth Verification — Scope Justification & Video Guide

## Scope Justification (1000 char limit)

ClarionLabs.ai is a marketing analytics platform for behavioral health organizations. We use auth/adwords to call GoogleAdsService.SearchStream for read-only retrieval of campaign performance metrics (impressions, clicks, conversions, cost) on a daily sync, and CustomerService.ListAccessibleCustomers for account discovery. We use auth/analytics to call GA4 Data API runReport for read-only retrieval of website traffic metrics (sessions, users, page views, traffic sources) and Admin API listAccountSummaries for property discovery. We never create, modify, or delete any resources. The Google Ads API has no read-only scope — auth/adwords is the only option. For GA4, auth/analytics.readonly lacks Admin API access needed for property discovery. OAuth tokens are encrypted at rest with tenant-isolated storage. Users can disconnect anytime to revoke access.

---

## YouTube Video Guide

### Requirements
- Must demonstrate how the app uses data from both scopes (auth/adwords and auth/analytics)
- Must include ALL OAuth clients assigned to the GCP project
- Upload as **unlisted** on YouTube (Google reviewers need the link, but it doesn't need to be public)

### Before Recording

1. **Check OAuth clients**: Go to Google Auth Platform → Clients in the GCP console. Note every OAuth 2.0 client ID listed — you must show each one being used in the video. Currently we have one web client used for both Google Ads and GA4 connections.

2. **Prepare a test account**: Have a Google account ready that has access to at least one Google Ads account (ideally an MCC with sub-accounts) and at least one GA4 property. This is the account you'll use to demonstrate the OAuth flow.

3. **Log into ClarionLabs.ai**: Make sure you're logged into the platform with a user account that has an organization set up but NO existing Google Ads or GA4 connections — so you can show the full connect-from-scratch flow.

4. **Screen recording tool**: Use QuickTime (Mac) or OBS. Record at 1080p minimum. Include your microphone for narration.

### Video Script & Walkthrough

**Total target length: 3-5 minutes**

---

#### Scene 1: Introduction (15-20 seconds)

**Narration:**
"This is a demonstration of how ClarionLabs.ai uses Google OAuth scopes to access Google Ads and Google Analytics data for marketing analytics purposes."

**On screen:**
- Show the ClarionLabs.ai home page (https://www.clarionlabs.ai/home.html)
- Briefly show the login page

---

#### Scene 2: Log in and navigate to Connections (15-20 seconds)

**Narration:**
"I'll log into our platform and navigate to the Connections page where users manage their third-party integrations."

**On screen:**
- Log in with your credentials
- Navigate to the SaaS dashboard
- Click on "Connections" in the sidebar
- Show the connections page with Google Ads and GA4 cards visible (both showing as not connected)

---

#### Scene 3: Connect Google Ads — OAuth Flow (45-60 seconds)

**Narration:**
"First, I'll connect a Google Ads account. When I click Connect, the user is redirected to Google's OAuth consent screen requesting the auth/adwords scope."

**On screen:**
1. Click the **"Connect"** button on the Google Ads card
2. Google's OAuth consent screen appears — **pause here and clearly show**:
   - The app name "ClarionLabs.ai" (or whatever is configured)
   - The scope being requested: "See, edit, create, and delete your Google Ads accounts and data"
   - The Google account being used
3. Click **"Continue"** / **"Allow"** to grant access
4. Show the redirect back to ClarionLabs.ai
5. Show the discovery status banner (if it appears — "Discovering accounts...")
6. Show the Google Ads card now showing as **connected** with the account(s) listed

**Narration while showing connected state:**
"After authorization, we use the scope to discover accessible accounts via the ListAccessibleCustomers API, then begin syncing campaign performance data on a daily schedule."

---

#### Scene 4: Show Google Analytics Auto-Connection (30-40 seconds)

**Narration:**
"Google Analytics is automatically connected as part of the same OAuth flow. When a user authorizes Google Ads, both the auth/adwords and auth/analytics scopes are requested together in a single consent screen, so GA4 is ready to use immediately."

**On screen:**
1. Show the GA4 card on the Connections page now showing as **connected** (no separate connect step needed)
2. Show the GA4 property/properties that were discovered

**Narration:**
"We use the auth/analytics scope to discover GA4 properties via the Admin API's listAccountSummaries endpoint, and then retrieve website traffic reports using the Data API's runReport method."

---

#### Scene 5: Show Data Usage — Google Ads Dashboard (30-45 seconds)

**Narration:**
"Now I'll show how the synced Google Ads data is used within our platform. This is the campaign analytics dashboard showing performance metrics retrieved through the auth/adwords scope."

**On screen:**
- Navigate to the Dashboard page
- Show campaign performance charts (impressions, clicks, conversions, cost over time)
- Show the campaign list with metrics
- If available, show the AI Analyst giving insights about campaign performance
- Scroll through to show different data visualizations

**Narration:**
"All of this data — impressions, clicks, conversions, cost, CTR, and CPC — is retrieved read-only from the Google Ads API using SearchStream queries. We never modify any campaigns or settings."

---

#### Scene 6: Show Data Usage — Google Analytics Data (30-45 seconds)

**Narration:**
"Here's how we use the Google Analytics data. Our dashboards combine GA4 metrics with advertising data for cross-channel analysis."

**On screen:**
- Show GA4 data in the dashboard (sessions, users, page views, traffic sources)
- Show any cross-channel reports that combine Ads + Analytics data
- Show traffic source breakdowns if available

**Narration:**
"We retrieve sessions, users, page views, bounce rate, and traffic source data through the GA4 Data API's runReport endpoint. This is displayed alongside advertising metrics to help our users understand the full customer journey from ad click to website conversion."

---

#### Scene 7: Show Disconnect Capability (15-20 seconds)

**Narration:**
"Users maintain full control over their connected accounts. They can disconnect at any time, which revokes the OAuth token and immediately stops all data syncing."

**On screen:**
- Go back to the Connections page
- Show the disconnect option on one of the connected services
- (Optional) Click disconnect and show the confirmation

---

#### Scene 8: Closing (10 seconds)

**Narration:**
"That concludes the demonstration of how ClarionLabs.ai uses the Google Ads and Google Analytics OAuth scopes for read-only marketing analytics."

---

### After Recording

1. **Edit** the video if needed — trim dead air, ensure all scope screens are clearly visible
2. **Upload to YouTube** as **Unlisted** (not Private — Google reviewers need access via link)
3. Copy the YouTube URL
4. Go back to Google Auth Platform → Verification Center → paste the YouTube link
5. Submit the scope justification text (from the top of this document)
6. Submit for review

### Tips for Approval
- Make sure the OAuth consent screen is clearly visible and readable in the video — zoom in if needed
- Show EVERY OAuth client ID in the project (check Clients page in GCP console)
- Emphasize read-only usage throughout
- Show real data in the dashboards if possible (blur sensitive info like phone numbers or names)
- Keep the video focused and concise — reviewers watch many of these
- If you have multiple OAuth clients (e.g., separate ones for web and mobile), demonstrate each one
