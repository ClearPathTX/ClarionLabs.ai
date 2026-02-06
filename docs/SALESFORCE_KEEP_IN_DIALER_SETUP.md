# Salesforce "Keep in Dialer" Toggle Setup

This guide explains how to set up a Salesforce checkbox that allows reps to manually control whether leads are callable by the auto-dialer, independent of their Status field.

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
   - **API Name**: `Keep_in_Dialer__c` (auto-generated)
   - **Description**: "Controls whether this lead should be called by the auto-dialer. Uncheck to temporarily remove from dialing queue."
   - **Help Text**: "Uncheck this if you're manually working this lead and don't want the auto-dialer calling them."

4. Set field-level security (make visible to all relevant profiles)

5. Add to Lead page layouts so reps can see and toggle it

---

## Part 2: Create Named Credential (for Authentication)

1. Go to **Setup → Named Credentials → New**

2. Configure:
   - **Label**: `ClarionLabs API`
   - **Name**: `ClarionLabs_API`
   - **URL**: `https://www.clarionlabs.ai`
   - **Identity Type**: Named Principal
   - **Authentication Protocol**: Custom
   - **Authentication Parameters**:
     - Name: `secret`
     - Value: `YOUR_SALESFORCE_WEBHOOK_SECRET` (same as in .env)

3. Save

---

## Part 3: Create Record-Triggered Flow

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
     Keep_in_Dialer__c Is Changed = True
     ```
   - **Important**: Use "Is Changed" operator, NOT "equals"

4. **Optimize the Flow For**:
   - Select: **Fast Field Updates** (this ensures it triggers every time)

5. **Run Asynchronously**: Checked (recommended for external callouts)

### Step 3: Add HTTP Callout Action

1. Click **+** to add element

2. Select **Action**

3. Search for "HTTP" and select **HTTP Callout** (if you don't see this, you may need to install it from AppExchange or use Apex)

4. Configure the callout:
   - **Label**: `Update Keep in Dialer`
   - **API Name**: `Update_Keep_in_Dialer`
   - **HTTP Method**: `POST`
   - **Endpoint URL**:
     ```
     {!$Credential.ClarionLabs_API}/salesforce/keep-in-dialer?secret={!$Credential.ClarionLabs_API.secret}
     ```
   - **Request Body** (JSON):
     ```json
     {
       "phone": "{!$Record.Phone}",
       "keep_in_dialer": {!$Record.Keep_in_Dialer__c}
     }
     ```
   - **Content-Type**: `application/json`
   - **Timeout**: 120000 (120 seconds)

### Step 4: Save and Activate

1. Click **Save**
   - Flow Label: `Keep in Dialer Sync`
   - Flow API Name: `Keep_in_Dialer_Sync`

2. Click **Activate**

---

## Part 4: Testing

### Test 1: Check → Uncheck

1. Open any Lead record with a phone number that exists in the Power Dialer
2. **Uncheck** "Keep in Dialer"
3. Save the record
4. Check backend logs - should see:
   ```
   [SF-KEEP-IN-DIALER] Updated lead {id} ({phone}): keep_in_dialer=false
   ```
5. Verify in database: lead should NOT be called by dialer

### Test 2: Uncheck → Check

1. **Check** "Keep in Dialer" on the same record
2. Save the record
3. Check backend logs - should see:
   ```
   [SF-KEEP-IN-DIALER] Updated lead {id} ({phone}): keep_in_dialer=true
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

### HTTP Callout Fails

**Problem**: Flow runs but HTTP callout fails
- Check Named Credential is configured correctly
- Verify webhook secret matches .env file
- Check backend logs for authentication errors

### Lead Not Found in Database

**Problem**: Flow runs, API returns "No leads found"
- Verify the Lead's phone number exists in `power_dialer_leads` table
- Check phone format matches (API normalizes both E.164 and 10-digit)
- Ensure lead was ingested via Zapier webhook first

---

## API Endpoint Details

**Endpoint**: `POST /salesforce/keep-in-dialer`

**Authentication**: Query parameter `?secret=YOUR_SALESFORCE_WEBHOOK_SECRET`

**Request Body**:
```json
{
  "phone": "2392706650",
  "keep_in_dialer": true
}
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
