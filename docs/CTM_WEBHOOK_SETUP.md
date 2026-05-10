# CTM Webhook Setup Guide

This guide walks through configuring CallTrackingMetrics (CTM) to send real-time call and form data to your ClarionLabs CRM.

---

## Prerequisites

- A CTM account with admin access
- ClarionLabs CRM with CTM connected (Settings > Integrations > Connections)
- Admin role in your ClarionLabs organization

---

## Step 1: Enable Webhook in ClarionLabs

1. Go to **Settings > CTM Integration** in your ClarionLabs dashboard
2. Enter your **CTM Account ID** (found in CTM under Settings > Account > Account ID)
3. Click **Enable Webhook**
4. **Copy the Signing Secret** immediately — it is shown only once
5. **Copy the Webhook URL**: `https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook`

---

## Step 2: Configure Webhooks in CTM

In your CTM dashboard, go to **Settings > Integrations > Webhooks** (or **Flows > Global Automation > Webhooks** on Sales Engage/Connect plans).

Create **4 webhooks**, all pointing to the same URL:

### Webhook 1: Call Started / Received
- **URL**: `https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook`
- **Method**: POST
- **Format**: JSON
- **Trigger**: Call Started / Call Received
- **Purpose**: Gets the lead into CRM within 2 seconds (speed-to-lead)

### Webhook 2: Call Completed
- **URL**: `https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook`
- **Method**: POST
- **Format**: JSON
- **Trigger**: Call Completed
- **Purpose**: Adds call duration, outcome, and disposition

### Webhook 3: Post-Processing Complete
- **URL**: `https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook`
- **Method**: POST
- **Format**: JSON
- **Trigger**: Post-Processing Complete
- **Purpose**: Backfills transcript, PPC attribution (GCLID), and call recording URL

### Webhook 4: Form Submission / SMS
- **URL**: `https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook`
- **Method**: POST
- **Format**: JSON
- **Trigger**: Form Submission, SMS/Chat Received
- **Purpose**: Captures form fills and text messages as CRM leads

### Authentication

For each webhook, configure the signing secret:
- **Header Name**: `X-CTM-Signature` (CTM adds this automatically when a signing secret is set)
- **Signing Secret**: Paste the secret you copied from ClarionLabs

CTM will automatically include `X-CTM-Signature` and `X-CTM-Time` headers on every webhook request.

---

## Step 3: Map Tracking Numbers

Back in ClarionLabs (Settings > CTM Integration > Tracking Number Management):

1. Click **Discover from CTM** to auto-pull your tracking numbers
2. For each number, set:
   - **Source Label**: e.g., "Google Ads - Brand", "Organic - Website", "Facebook"
   - **Campaign Label** (optional): e.g., "Brand Campaign 2026"
   - **Facility** (optional, for multi-facility orgs): Which location this number is for
3. Save your mappings

This ensures every incoming lead is attributed to the correct marketing source.

---

## Step 4: Configure Lead Routing

In the **Lead Routing Rules** section:

1. Click **Add Rule** to create routing rules
2. Configure match conditions:
   - **Tracking Number**: Route by specific CTM number
   - **Source**: Route by source label (e.g., "Google Ads" to senior reps)
   - **Facility**: Route to that facility's intake team
   - **Time of Day**: Route after-hours calls to an overnight queue
   - **Any**: Catch-all default rule
3. Set the assignment:
   - **Round Robin**: Distribute evenly across all active intake reps
   - **Specific User**: Always assign to a named rep
   - **Leave Unassigned**: For manual triage
4. Use **Test Rules** to verify your configuration

A default "Round Robin" catch-all rule is created automatically.

---

## Step 5: Verify

1. Click **Test Webhook** in ClarionLabs — you should see a green checkmark
2. Place a test call to one of your CTM tracking numbers
3. Within 5 seconds, the lead should appear in **CRM > Prospects**
4. Verify the source attribution, assignment, and facility are correct

---

## How It Works

```
Call/Form → CTM → Webhook → ClarionLabs API
                                    │
                                    ├── Verify HMAC-SHA1 signature
                                    ├── Resolve org from CTM account ID
                                    ├── Enrich from tracking number mapping
                                    ├── Dedup by phone hash
                                    ├── Create/update CRM prospect
                                    ├── Apply routing rules
                                    └── Fire workflow automations
```

**Three webhooks per call** ensures speed-to-lead:
1. **Call Started**: Lead appears in CRM immediately (~2s)
2. **Call Completed**: Outcome and duration are added
3. **Post-Processing**: Transcript and PPC data backfilled

All three upsert the same lead record (matched by CTM call ID).

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Status shows "Signature Failed" | Signing secret mismatch | Regenerate secret in ClarionLabs, update in CTM |
| Status shows "No webhooks received" | CTM webhook not firing | Check CTM webhook is enabled and pointing to correct URL |
| Leads appear but with no source | Tracking numbers not mapped | Map numbers in Settings > CTM Integration |
| Leads not assigned to anyone | No routing rules configured | Add routing rules or check the default catch-all |
| Duplicate leads appearing | Phone number format issue | Ensure CTM sends E.164 format (+1XXXXXXXXXX) |

---

## Security

- Webhooks are authenticated with **HMAC-SHA1** signatures (industry standard for webhook verification)
- Signing secrets are **encrypted at rest** (AES-128-CBC via Fernet)
- **Replay protection**: Timestamps older than 5 minutes are rejected
- All lead PII is **encrypted** with searchable HMAC-SHA256 hashes
- Data isolation enforced by **PostgreSQL Row-Level Security**
