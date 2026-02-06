# Salesforce "Keep in Dialer" Toggle Setup (SIMPLIFIED)

This guide explains the **simplified** approach to set up a Salesforce checkbox that allows reps to manually control whether leads are callable by the auto-dialer.

**Key Advantage**: This approach uses query parameters instead of JSON body, making Salesforce Flow configuration **much simpler**.

---

## Overview

When reps check/uncheck the "Keep in Dialer" checkbox in a Salesforce Lead record, a Flow will trigger and call our API to update the `keep_in_dialer` field in the PowerDialerLead database.

**Key Requirement**: The Flow must trigger **every time** the checkbox changes, not just once.

---

## Part 1: Create Custom Field

1. Go to **Setup → Object Manager → Lead → Fields & Relationships**

2. Click **New**

3. Configure the field:
   - **Data Type**: Checkbox
   - **Field Label**: `Keep in Dialer`
   - **Default Value**: **Checked** (leads are in dialer by default)
   - **API Name**: Will auto-generate (e.g., `Keep_In_Dialer_Clarion__c`)
   - **Description**: "Controls whether this lead should be called by the auto-dialer. Uncheck to temporarily remove from dialing queue."
   - **Help Text**: "Uncheck this if you're manually working this lead and don't want the auto-dialer calling them."

4. Set field-level security (make visible to all relevant profiles)

5. Add to Lead page layouts so reps can see and toggle it

**IMPORTANT**: Note the exact API name that Salesforce auto-generates (e.g., `Keep_In_Dialer_Clarion__c`). You'll need this in Part 3.

---

## Part 2: Register External Service

### Step 1: Upload OpenAPI Spec

1. Download the OpenAPI spec file: [`keep-in-dialer-simple-api.json`](../keep-in-dialer-simple-api.json)

2. **CRITICAL**: Edit the file and update the server URL:
   - Change `https://makhi-imitable-pathognomonically.ngrok-free.dev`
   - To your actual API URL (e.g., `https://www.clarionlabs.ai`)

3. Go to **Setup → External Services → Add an External Service**

4. Configure:
   - **External Service Name**: `ClarionLabsKeepInDialer`
   - **Service Schema**: Upload the edited `keep-in-dialer-simple-api.json` file

5. Click **Next**

### Step 2: Select Operations

1. You'll see the available operation: `updateKeepInDialerSimple`

2. Check the box next to it

3. Click **Done**

---

## Part 3: Create Named Credential

### Step 1: Create External Credential

1. Go to **Setup → Named Credentials → External Credentials → New**

2. Configure:
   - **Label**: `ClarionLabs API`
   - **Name**: `ClarionLabs_API` (auto-generated)

3. Under **Principals → Default Principal**, click **Edit**

4. Under **Authentication Parameters**, add a parameter:
   - Click **Add Parameter**
   - **Parameter Name**: `secret`
   - **Value**: `YOUR_SALESFORCE_WEBHOOK_SECRET` (from your .env file)
   - This is the same value as `SALESFORCE_WEBHOOK_SECRET` in your backend

5. Click **Save**

### Step 2: Create Named Credential

1. Go to **Setup → Named Credentials → Named Credentials → New**

2. Select **New Legacy**

3. Configure:
   - **Label**: `ClarionLabs API`
   - **Name**: `ClarionLabs_API`
   - **URL**: `https://www.clarionlabs.ai` (your actual API base URL)
   - **Identity Type**: Named Principal
   - **Authentication Protocol**: Custom
   - **External Credential**: Select `ClarionLabs_API` (from Step 1)

4. Under **Callout Options**:
   - Check **Allow Formulas in HTTP Body**
   - Check **Allow Formulas in HTTP Header**

5. Click **Save**

---

## Part 4: Create Record-Triggered Flow

### Step 1: Create Flow

1. Go to **Setup → Flows → New Flow**

2. Select **Record-Triggered Flow**

### Step 2: Configure Trigger

**CRITICAL**: Configure trigger to fire **every time** the field changes:

1. **Object**: Lead

2. **Trigger the Flow When**:
   - Select: **A record is updated**

3. **Condition Requirements**:
   - Select: **Custom Condition Logic is Met**
   - Add condition:
     ```
     [Your Field API Name] Is Changed = True
     ```
   - **Example**: `Keep_In_Dialer_Clarion__c Is Changed = True`
   - **Important**: Use "Is Changed" operator, NOT "equals"

4. **Optimize the Flow For**:
   - Select: **Fast Field Updates** (this ensures it triggers every time)

5. **Run Asynchronously**: Checked (recommended for external callouts)

### Step 3: Add External Service Action

1. Click **+** to add element

2. Select **Action**

3. Search for **ClarionLabsKeepInDialer** (the External Service you registered)

4. Select **updateKeepInDialerSimple**

5. Configure the action:
   - **Label**: `Update Keep in Dialer`
   - **API Name**: `Update_Keep_in_Dialer`

6. **Set Input Values**:

   - **meta_lead_id**:
     - Type: `{!$Record.Meta_Lead_ID__c}`
     - This sends the Lead's Meta Lead ID for unique identification

   - **keep_in_dialer**:
     - Type: `{!$Record.[Your Field API Name]}`
     - **Example**: `{!$Record.Keep_In_Dialer_Clarion__c}`
     - This sends the checkbox value (true/false)

   - **secret**:
     - Type: `$Credential.ClarionLabs_API.secret`
     - **IMPORTANT**: Do NOT use curly braces `{!}` for this one
     - Just type exactly: `$Credential.ClarionLabs_API.secret`

### Step 4: Save and Activate

1. Click **Save**
   - Flow Label: `Keep in Dialer Sync`
   - Flow API Name: `Keep_in_Dialer_Sync`

2. Click **Activate**

---

## Part 5: Testing

### Test 1: Check → Uncheck

1. Open any Lead record with a phone number that exists in the Power Dialer
2. **Uncheck** "Keep in Dialer"
3. Save the record
4. Check backend logs - should see:
   ```
   [SF-KEEP-IN-DIALER-SIMPLE] Updated lead {id} ({phone}): keep_in_dialer=false
   ```
5. Verify in database: lead should NOT be called by dialer

### Test 2: Uncheck → Check

1. **Check** "Keep in Dialer" on the same record
2. Save the record
3. Check backend logs - should see:
   ```
   [SF-KEEP-IN-DIALER-SIMPLE] Updated lead {id} ({phone}): keep_in_dialer=true
   ```
4. Verify in database: lead should be callable again

### Test 3: Repeated Toggles

1. Toggle the checkbox **multiple times** (check → uncheck → check → uncheck)
2. Each toggle should trigger the Flow and update the database
3. This confirms the Flow triggers **every time**, not just once

---

## Troubleshooting

### Flow Not Triggering

**Problem**: Flow only runs once, then stops
- **Solution**: Make sure you selected "Is Changed" operator, NOT "equals"
- **Solution**: Check "Optimize for Fast Field Updates" is selected
- **Solution**: Ensure "Run Asynchronously" is checked

### External Service Action Fails

**Problem**: Flow runs but External Service action fails
- Check Named Credential is configured correctly
- Verify `secret` field uses `$Credential.ClarionLabs_API.secret` (without `{!}`)
- Check backend logs for authentication errors
- Verify the server URL in the OpenAPI spec matches your actual API URL

### Lead Not Found in Database

**Problem**: Flow runs, API returns "No leads found"
- Verify the Lead's phone number exists in `power_dialer_leads` table
- Check phone format matches (API normalizes both E.164 and 10-digit)
- Ensure lead was ingested via Zapier webhook first

### Authentication Errors

**Problem**: Getting 401 Unauthorized errors
- Verify `SALESFORCE_WEBHOOK_SECRET` in .env matches the secret in External Credential
- Check that the secret parameter is correctly set in the External Credential
- Ensure Named Credential is using the correct External Credential

---

## API Endpoint Details

**Endpoint**: `GET /salesforce/keep-in-dialer-simple`

**Authentication**: Query parameter `?secret=YOUR_SALESFORCE_WEBHOOK_SECRET`

**Query Parameters**:
- `phone`: Phone number (any format)
- `keep_in_dialer`: `true` or `false`
- `secret`: Webhook authentication secret

**Example URL**:
```
GET /salesforce/keep-in-dialer-simple?phone=2392706650&keep_in_dialer=true&secret=YOUR_SECRET
```

**Response**:
```json
{
  "success": true,
  "updated_count": 1,
  "message": "1 lead(s) added to dialer queue"
}
```

---

## Database Impact

When toggled:
- Updates `power_dialer_leads.keep_in_dialer` to `true` or `false`
- Updates `power_dialer_leads.updated_at` to current timestamp
- Auto-dialer service filters by `keep_in_dialer = true` when selecting leads to call

---

## Notes

- The Flow triggers **every time** the checkbox changes (both check and uncheck)
- Multiple leads with the same phone number will all be updated
- This is independent of the Status-based sync (they work together)
- Reps can use this to temporarily pause calling a lead without changing their Status
- When the dialer service refreshes its queue, leads with `keep_in_dialer = false` are automatically excluded
- This simplified approach eliminates all JSON body construction issues in Salesforce Flows

---

## Comparison with Previous Approach

### Old Approach (Complex)
- Used POST with JSON body
- Required complex formula construction in Flow
- Caused "incorrect format" errors in Salesforce
- Required multiple troubleshooting attempts

### New Approach (Simple)
- Uses GET with query parameters
- No JSON construction needed
- Fields map directly: `{!$Record.Phone}` → `phone` parameter
- Works first time, every time

---

## What Changed?

If you previously attempted the complex JSON body approach:

1. **New Backend Endpoint**: `/salesforce/keep-in-dialer-simple` (GET instead of POST)
2. **New OpenAPI Spec**: `keep-in-dialer-simple-api.json` (query parameters instead of JSON body)
3. **Simpler Flow Configuration**: Direct field mapping, no formulas needed
4. **Same Database Impact**: Both approaches update the same `keep_in_dialer` field

You can keep the old endpoint and OpenAPI spec for reference, or delete them if you prefer. They won't interfere with the new approach.
