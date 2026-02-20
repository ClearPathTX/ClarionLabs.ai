# Salesforce SMS Trigger - Debug Status

**Date:** 2026-02-19
**Branch:** `feature/sms-inbox-v2-time-aware-templates`
**Goal:** When a user checks the "Send SMS" checkbox on a Lead in Salesforce, it triggers an HTTP callout to our API which sends a welcome SMS via the Mac Mini iMessage fleet.

---

## Architecture

```
Salesforce Lead (Send SMS checkbox)
    → Record-Triggered Flow (async path)
        → HTTP Callout via Named Credential
            → ngrok tunnel (local dev) / api.clarionlabs.ai (prod)
                → POST /messenger/salesforce-trigger?secret=...
                    → Creates lead + queues iMessage via Mac Mini
```

## Salesforce Setup (Completed)

| Component | Status | Details |
|-----------|--------|---------|
| **Send SMS checkbox field** | Done | Custom checkbox on Lead object |
| **External Credential** | Done | `ClarionLabs_NoAuth` - No Authentication protocol |
| **Named Credential** | Done | `ClarionLabs_Ngrok` → `https://millard-interpectoral-carlena.ngrok-free.dev` |
| **Principal** | Done | `ClarionLabsNoAuthPrincipal` - Configured |
| **Permission Set** | Done | `ClarionLabs API Access` with External Credential Principal Access |
| **Permission Set Assignment** | Done | Assigned to Ben's user |
| **Flow: Send SMS on Checkbox** | Active (V3) | Record-triggered on Lead update |

## Flow Configuration (V3 - Current)

**Trigger:**
- Object: Lead
- Trigger: A record is updated
- Condition: `Send_SMS__c` Equals `True`
- When to run: Only when a record is updated to meet the condition requirements (unchecked → checked)
- Optimize for: Actions and Related Records
- Asynchronous Path: Enabled

**Async Path (in order):**
1. **Set Request Body** (Assignment) - Maps Lead fields to request body variables:
   - `requestBody.lead_phone` = Triggering Lead > Phone
   - `requestBody.facility_name` = Triggering Lead > Company
   - `requestBody.salesforce_lead_id` = Triggering Lead > Lead ID
   - `requestBody.lead_name` = Triggering Lead > First Name
2. **Send Welcome SMS** (Action) - HTTP Callout to Named Credential
3. End

## Backend API Endpoint (Working)

- **Endpoint:** `POST /messenger/salesforce-trigger`
- **Auth:** Query param `secret` matching `SALESFORCE_WEBHOOK_SECRET`
- **Tested via curl:** Successfully returns `{"success":true,...}` through ngrok tunnel
- **Server logs confirm:** 200 OK response

## Current Issue

**The flow is NOT firing at all.**

- ngrok shows 0 requests from Salesforce (only the manual curl test)
- Paused and Failed Flow Interviews: 0 items (no errors logged)
- The flow appears active but the trigger never executes

## Debugging Done

1. Confirmed ngrok tunnel is online and API endpoint works via curl test
2. Fixed flow element order (Set Request Body was AFTER Send Welcome SMS - moved it before)
3. Fixed trigger condition (Value field was empty - set to `True`)
4. Created Permission Set with External Credential Principal Access
5. Assigned Permission Set to user
6. Verified flow is Active (V3)
7. Checked Paused and Failed Flow Interviews - empty

## Next Steps

- [ ] Inspect the "Send Welcome SMS" action configuration - verify it points to the correct Named Credential and URL path
- [ ] Verify the flow version that's active is actually V3 (the fixed version)
- [ ] Try using Debug Logs to trace flow execution
- [ ] Check if there's a different active version overriding V3
- [ ] Verify the Send SMS field API name matches exactly what the flow references
