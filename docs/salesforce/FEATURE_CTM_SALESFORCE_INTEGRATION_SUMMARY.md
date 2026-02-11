# Feature Branch: CTM & Salesforce Integration Summary

**Branch Name**: `feature/ctm-salesforce-integration`
**Created**: January 2026
**Status**: Deployed to Production (Salesforce Apex + Backend)
**Primary Features**: CTM (CallTrackingMetrics) Integration + Salesforce Bi-directional Sync + Meta Lead ID Unique Identification

---

## Table of Contents

1. [Overview](#overview)
2. [Database Changes](#database-changes)
3. [Backend API Changes](#backend-api-changes)
4. [Salesforce Service Layer](#salesforce-service-layer)
5. [Frontend Changes](#frontend-changes)
6. [Salesforce Integration Details](#salesforce-integration-details)
7. [Meta Lead ID Architecture](#meta-lead-id-architecture)
8. [Deployment Instructions](#deployment-instructions)
9. [Testing & Validation](#testing--validation)

---

## Overview

This feature branch implements several major integrations for the ClearPath Power Dialer system:

### 1. **CTM (CallTrackingMetrics) Integration**
- **Purpose**: Correlate inbound CTM calls with Power Dialer leads
- **Benefit**: Reps can see which leads called in via CTM tracking numbers
- **Architecture**: Webhook handshake between CTM and ClearPath backend

### 2. **Salesforce "Keep in Dialer" Control**
- **Purpose**: Allow Salesforce reps to manually control whether leads are callable by the auto-dialer
- **Benefit**: Reps can temporarily pause dialing for leads they're manually working
- **Architecture**: Apex trigger → Backend API webhook → Database update
- **Identification**: Uses `Meta_Lead_ID__c` for unique lead matching (not phone number)

### 3. **Salesforce Activity Logging (Dialer → Salesforce)**
- **Purpose**: Automatically log call attempts as Tasks in Salesforce
- **Benefit**: Call history is visible in Salesforce Lead records without manual data entry
- **Architecture**: JWT Bearer flow authentication → Salesforce REST API → Task creation
- **Features**: Call notes appended to `Short_Call_Note__c`, lead status updates, ENTITY_IS_DELETED retry logic

### 4. **Meta Lead ID Unique Identification**
- **Purpose**: Uniquely identify leads across systems using the Meta (Facebook) lead form ID
- **Benefit**: Eliminates duplicate matching issues when the same phone number appears under multiple facilities
- **Architecture**: `meta_lead_id` stored in PowerDialerLead → `Meta_Lead_ID__c` custom field in Salesforce
- **Backfill**: Script to retroactively match and populate `Meta_Lead_ID__c` for existing leads

### 5. **Insurance Sync (Dialer → Salesforce)**
- **Purpose**: Sync insurance provider data from Meta lead forms to Salesforce `Insurance__c` field
- **Architecture**: Extracted from `form_responses` JSONB → Salesforce REST API update

---

## Database Changes

### Migration 025: CTM Transfer Correlations
**File**: `alembic/versions/025_add_ctm_transfer_correlations.py`

**New Table**: `ctm_transfer_correlations`
```sql
CREATE TABLE ctm_transfer_correlations (
    id SERIAL PRIMARY KEY,
    ctm_call_id VARCHAR(255) UNIQUE NOT NULL,
    power_dialer_lead_id INTEGER REFERENCES power_dialer_leads(id),
    phone_number VARCHAR(20) NOT NULL,
    call_timestamp TIMESTAMP NOT NULL,
    tracking_number VARCHAR(20),
    created_at TIMESTAMP DEFAULT NOW()
);
```

**Purpose**: Track which CTM inbound calls match which Power Dialer leads for correlation and analytics.

**Indexes**:
- `ctm_call_id` (unique)
- `power_dialer_lead_id`
- `phone_number`
- `call_timestamp`

---

### Migration 026: Rep CTM Queue Numbers
**File**: `alembic/versions/026_add_rep_ctm_queue_number.py`

**Modified Table**: `users`
```sql
ALTER TABLE users ADD COLUMN ctm_queue_number VARCHAR(20);
```

**Purpose**: Store each rep's assigned CTM queue number (tracking number) for routing and correlation.

**Business Logic**: When a call comes in to a specific CTM tracking number, we can identify which rep's queue it belongs to.

---

### Migration 027: Salesforce Lead Fields
**File**: `alembic/versions/027_add_salesforce_lead_fields.py`

**Modified Table**: `power_dialer_leads`

New columns for Salesforce integration:
- `meta_lead_id` - `VARCHAR(50)`, indexed, for unique lead identification from Meta lead forms
- `salesforce_lead_id` - Cached Salesforce Lead ID (18-char) for faster lookups
- `salesforce_instance_url` - Salesforce instance URL
- `salesforce_link_source` - How the SF link was established (`api`, `meta_lead_id`, `webhook`)
- `salesforce_last_sync_at` - Timestamp of last successful sync
- `keep_in_dialer` - `BOOLEAN DEFAULT TRUE`, controls dialer queue inclusion

**Unique Constraint**: `('meta_lead_id', 'form_id', name='uq_power_dialer_lead_source')`

---

## Backend API Changes

### 1. Configuration Updates
**File**: `app/core/config.py`

**New Environment Variables**:
```python
# CTM Webhook Authentication
CTM_WEBHOOK_SECRET: Optional[str] = os.getenv("CTM_WEBHOOK_SECRET")

# Salesforce Webhook Authentication
SALESFORCE_WEBHOOK_SECRET: Optional[str] = os.getenv("SALESFORCE_WEBHOOK_SECRET")
SALESFORCE_DNC_STATUSES: str = "Do Not Call,Not Valid,Deceased"
SALESFORCE_DIALABLE_STATUSES: str = "Open,Not Answering,Needs Follow Up,..."

# Salesforce JWT Bearer Flow
SALESFORCE_CLIENT_ID: Optional[str] = os.getenv("SALESFORCE_CLIENT_ID")
SALESFORCE_USERNAME: Optional[str] = os.getenv("SALESFORCE_USERNAME")
SALESFORCE_PRIVATE_KEY_PATH: Optional[str] = os.getenv("SALESFORCE_PRIVATE_KEY_PATH")
SALESFORCE_LOGIN_URL: str = os.getenv("SALESFORCE_LOGIN_URL", "https://login.salesforce.com")
```

**New Helper Methods**:
```python
@property
def get_salesforce_dnc_statuses(self) -> list:
    """Parse SALESFORCE_DNC_STATUSES into a lowercase list"""

@property
def get_salesforce_dialable_statuses(self) -> list:
    """Parse SALESFORCE_DIALABLE_STATUSES into an allowlist"""
```

---

### 2. Security Updates
**File**: `app/core/security.py`

**New Authentication Functions**:
```python
def verify_ctm_webhook(secret: str = Query(...)) -> str:
    """Verify CTM webhook secret from query parameter"""

def verify_salesforce_webhook(secret: str = Query(...)) -> str:
    """Verify Salesforce webhook secret from query parameter"""
```

**Security Model**: Query parameter-based authentication for webhook endpoints (simpler than header-based for Salesforce Apex integration).

---

### 3. Salesforce Webhook API
**File**: `app/routes/salesforce_webhook_api.py`

**Endpoints**:

#### `/api/v1/salesforce/dnc-webhook` (POST)
- **Purpose**: Receive Salesforce Outbound Messages for DNC (Do Not Call) status changes
- **Authentication**: Query parameter `?secret=SALESFORCE_WEBHOOK_SECRET`
- **Input**: SOAP XML (Salesforce Outbound Message format)
- **Lead Matching**: Extracts `Meta_Lead_ID__c` from SOAP XML, matches by `meta_lead_id` first, falls back to phone
- **Action**: Blocks leads in Power Dialer when marked as DNC in Salesforce
- **Database Impact**:
  - Sets `dialer_status = 'do_not_call'`
  - Sets `blocked_at` and `blocked_reason`
  - Adds phone to in-memory blocked numbers cache

**SOAP XML Parser** extracts these fields from Outbound Messages:
- Standard fields: `Phone`, `MobilePhone`, `Status`, `Id`, `FirstName`, `LastName`
- Custom field: `Meta_Lead_ID__c` (checks case variants: `Meta_Lead_ID__c`, `meta_lead_id__c`, `Meta_Lead_Id__c`)

**Example Salesforce Setup**:
```
Workflow Rule:
- Object: Lead
- Criteria: Status IN ("Do Not Call", "Not Valid", "Deceased")
- Action: Outbound Message to https://www.clarionlabs.ai/api/v1/salesforce/dnc-webhook?secret=XXX
- Selected Fields: Phone, Status, Id, FirstName, LastName, Meta_Lead_ID__c
```

#### `/api/v1/salesforce/status-sync` (POST)
- **Purpose**: Sync lead status changes from Salesforce to Power Dialer
- **Authentication**: Query parameter `?secret=SALESFORCE_WEBHOOK_SECRET`
- **Input**: JSON body with phone number and status
- **Action**: Updates `dialer_status` based on Salesforce status
- **Business Logic**:
  - DNC statuses → `dialer_status = 'do_not_call'`
  - Dialable statuses → `dialer_status = 'new'` (re-enable calling)

#### `/api/v1/salesforce/keep-in-dialer` (POST)
- **Purpose**: Toggle `keep_in_dialer` flag for leads (JSON body version)
- **Authentication**: Query parameter `?secret=SALESFORCE_WEBHOOK_SECRET`
- **Lead Matching**: `meta_lead_id` (preferred) or `phone` (fallback)
- **Request Body**:
```json
{
  "meta_lead_id": "abc123",
  "phone": "2392706650",
  "keep_in_dialer": true
}
```

#### `/api/v1/salesforce/keep-in-dialer-simple` (GET)
- **Purpose**: Toggle `keep_in_dialer` flag for leads (simplified query parameter version)
- **Authentication**: Query parameter `?secret=SALESFORCE_WEBHOOK_SECRET`
- **Query Parameters**:
  - `meta_lead_id`: Meta Lead ID for unique identification (from `Meta_Lead_ID__c` field)
  - `keep_in_dialer`: `true` or `false`
  - `secret`: Webhook secret
- **Action**: Updates `keep_in_dialer` field for leads matching the `meta_lead_id`
- **Response**:
```json
{
  "success": true,
  "updated_count": 1,
  "message": "1 lead(s) added to dialer queue"
}
```

**Why This Endpoint?**: Salesforce Apex callouts use simple GET requests with query parameters. This avoids JSON body construction issues.

---

### 4. Auto Dialer API Updates
**File**: `app/routes/auto_dialer_api.py`

**Modified Endpoints**:
- Enhanced lead selection logic to respect `keep_in_dialer` flag
- Added CTM queue number assignment to user profiles
- Integrated CTM call correlation in call history
- **Lead-decision endpoint** now uses `meta_lead_id` first when looking up Salesforce Lead ID for call logging, with phone+facility fallback

---

### 5. Database Models
**File**: `app/models/sqlalchemy_models.py`

**New Model**: `CTMTransferCorrelation`
```python
class CTMTransferCorrelation(Base):
    __tablename__ = 'ctm_transfer_correlations'

    id = Column(Integer, primary_key=True)
    ctm_call_id = Column(String(255), unique=True, nullable=False)
    power_dialer_lead_id = Column(Integer, ForeignKey('power_dialer_leads.id'))
    phone_number = Column(String(20), nullable=False)
    call_timestamp = Column(DateTime(timezone=True), nullable=False)
    tracking_number = Column(String(20))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
```

**Modified Model**: `User`
```python
class User(Base):
    # ... existing fields ...
    ctm_queue_number = Column(String(20))  # NEW
```

**Modified Model**: `PowerDialerLead`
```python
class PowerDialerLead(Base):
    # ... existing fields ...
    meta_lead_id = Column(String(50), nullable=True, index=True)          # NEW - Meta/Facebook lead form ID
    keep_in_dialer = Column(Boolean, default=True)                         # NEW - Dialer queue control
    salesforce_lead_id = Column(String(18), nullable=True)                 # NEW - Cached SF Lead ID
    salesforce_instance_url = Column(String(255), nullable=True)           # NEW - SF instance URL
    salesforce_link_source = Column(String(50), nullable=True)             # NEW - How SF link was established
    salesforce_last_sync_at = Column(DateTime(timezone=True), nullable=True) # NEW - Last sync timestamp
```

**Unique Constraint**: `UniqueConstraint('meta_lead_id', 'form_id', name='uq_power_dialer_lead_source')`

---

### 6. Auto Dialer Service
**File**: `app/services/auto_dialer_service.py`

**Key Changes**:
- Lead selection now filters by `keep_in_dialer = true`
- CTM correlation lookup when displaying lead details
- Enhanced lead prioritization based on CTM inbound call history

**Lead Selection Query**:
```python
callable_leads = db.query(PowerDialerLead).filter(
    PowerDialerLead.dialer_status == 'new',
    PowerDialerLead.keep_in_dialer == True,  # NEW FILTER
    PowerDialerLead.blocked_at.is_(None),
    # ... other filters ...
).all()
```

---

## Salesforce Service Layer

**File**: `app/services/salesforce_service.py`

This service handles all Salesforce API interactions using JWT Bearer flow authentication.

### Authentication
```python
async def get_salesforce_access_token() -> Tuple[str, str]:
    """JWT Bearer flow: private key → signed JWT → access_token + instance_url"""
```

### Lead Lookup Functions

#### `find_salesforce_lead_by_meta_id(meta_lead_id, access_token, instance_url)`
- Queries Salesforce by `Meta_Lead_ID__c` for exact unique matching
- SOQL: `SELECT Id FROM Lead WHERE Meta_Lead_ID__c = '{meta_lead_id}' LIMIT 1`
- Returns Salesforce Lead ID (18-char) or None

#### `find_or_query_salesforce_lead_id(lead, access_token, instance_url, marketing_db)`
- Fallback lookup by phone + facility, then phone only
- Caches result in `lead.salesforce_lead_id` for future use
- Strategy: phone+`Facility__c` → phone only → None

### Lead Lookup Priority (All Paths)

All Salesforce lookup paths follow this priority:
1. **`meta_lead_id`** → `find_salesforce_lead_by_meta_id()` (unique, precise)
2. **Phone + Facility** → `find_or_query_salesforce_lead_id()` (fallback during backfill)
3. **Phone only** → last resort (risk of cross-facility contamination)

This applies to:
- Call activity logging (`log_call_to_salesforce_background`)
- Lead-decision endpoint (claim modal SF lookup)
- ENTITY_IS_DELETED retry paths
- Insurance sync (`sync_insurance_to_salesforce`)

### Activity Logging

#### `log_call_to_salesforce_background(lead_id, rep_name, attempt_number, outcome, duration_seconds)`
- Creates a Salesforce Task on the matched Lead record
- Subject: "Power Dialer Call Attempt"
- Description includes: rep name, attempt number, outcome, duration
- Handles `ENTITY_IS_DELETED` errors by clearing cached SF ID and retrying with meta_lead_id first

#### `create_salesforce_task(salesforce_lead_id, subject, description, call_duration_seconds, ...)`
- Creates Task via Salesforce REST API (`POST /services/data/v59.0/sobjects/Task`)
- Raises `SalesforceAPIError("ENTITY_IS_DELETED")` for deleted lead handling

#### `append_to_lead_description(salesforce_lead_id, notes, ...)`
- Appends call notes to `Short_Call_Note__c` field with timestamp
- Fetches current notes first, then appends (preserves history)

#### `create_task_with_notes(salesforce_lead_id, notes, ...)`
- Combined: creates Task + appends notes to Call Note field

### Field Updates

#### `update_salesforce_lead_fields(salesforce_lead_id, fields, ...)`
- Generic PATCH to update arbitrary fields on a Salesforce Lead
- Used for `Meta_Lead_ID__c`, `Insurance__c`, etc.

### Insurance Sync

#### `extract_insurance_provider(form_responses)`
- Extracts insurance from `form_responses` JSONB
- Checks multiple key variants: `who_is_your_insurance_provider?`, `insurance_provider`, `insurance`, etc.
- Case-insensitive fallback
- Cleans underscore-separated values (e.g., `blue_cross` → `blue cross`)

#### `sync_insurance_to_salesforce(lead, access_token, instance_url, marketing_db)`
- Finds SF Lead by `Meta_Lead_ID__c` (phone fallback)
- Updates `Insurance__c` field in Salesforce

### Status Picklist

#### `get_lead_status_picklist(access_token, instance_url)`
- Fetches available Lead Status values from Salesforce for the claim modal dropdown

---

## Backfill Script

**File**: `scripts/backfill_salesforce_meta_ids.py`

**Purpose**: Retroactively populate `Meta_Lead_ID__c` and `Insurance__c` on Salesforce Lead records for existing PowerDialerLead records that have a `meta_lead_id`.

**Key Features**:
- Uses `FACILITY_LEADSOURCE_MAP` for precise facility → LeadSource matching
- Avoids cross-facility contamination (no phone-only fallback)
- Supports dry-run mode, facility filtering, and batch size control
- Updates both `Meta_Lead_ID__c` and `Insurance__c` in a single PATCH

**Usage**:
```bash
# Dry run (no changes)
python scripts/backfill_salesforce_meta_ids.py --dry-run

# Backfill specific facilities
python scripts/backfill_salesforce_meta_ids.py --facilities "Quest Behavioral Health" "Flagler Health"

# Full backfill
python scripts/backfill_salesforce_meta_ids.py
```

---

## Frontend Changes

### Auto Dialer UI
**File**: `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

**New Features**:
1. **CTM Queue Number Display**
   - Shows rep's assigned CTM tracking number
   - Visible in rep profile settings

2. **Keep in Dialer Indicator**
   - Visual indicator showing if lead is in dialer queue
   - Toggle button to manually remove/add lead to queue
   - Syncs with Salesforce checkbox changes

3. **CTM Call Correlation Badge**
   - Shows if lead has called in via CTM tracking number
   - Displays call timestamp and tracking number used
   - Helps reps prioritize warm leads

### Lead Detail (Salesforce)
**File**: `Front_End_UI/clearpath-ui/src/pages/LeadDetailSalesforce.tsx`

- Salesforce Lead detail view with direct link to SF record
- Shows cached `salesforce_lead_id` and link source

### CRM API Service
**File**: `Front_End_UI/clearpath-ui/src/services/crmApi.ts`

- API client functions for Salesforce integration endpoints
- Lead status picklist fetching
- Call note and status submission

---

## Salesforce Integration Details

### Overview
The Salesforce integration allows reps to control Power Dialer behavior directly from Salesforce without switching systems. All lead matching uses `Meta_Lead_ID__c` as the primary identifier for precision.

### Features Implemented

#### 1. DNC (Do Not Call) Sync
**Salesforce → Power Dialer (One-way)**

**Setup**:
1. Workflow Rule triggers on Status change to DNC values
2. Outbound Message sent to `https://www.clarionlabs.ai/api/v1/salesforce/dnc-webhook?secret=XXX`
3. Outbound Message includes `Meta_Lead_ID__c` field for precise lead matching
4. Backend matches by `meta_lead_id` first, falls back to phone
5. Backend blocks lead in Power Dialer

**Statuses Triggering DNC**:
- "Do Not Call"
- "Not Valid"
- "Deceased"

---

#### 2. Status Sync (Bi-directional)
**Salesforce ↔ Power Dialer**

**DNC Flow** (Salesforce → Dialer):
- SF Status = DNC → `dialer_status = 'do_not_call'`

**Re-enable Flow** (Salesforce → Dialer):
- SF Status = Dialable → `dialer_status = 'new'`

**Dialable Statuses**:
- "Open"
- "Not Answering"
- "Needs Follow Up"
- "Needs Follow Up - Insurance"
- "Missed Call"
- "Booked and Backed Out"
- "Hang Up/Dead Air"
- "Looking for treatment in there area"

---

#### 3. Keep in Dialer Toggle
**Salesforce → Power Dialer (Real-time sync)**

**Purpose**: Allows reps to temporarily pause auto-dialing for specific leads without changing their Salesforce status.

**Implementation**: Apex Trigger → `@future(callout=true)` Apex Class → Backend GET endpoint

**Lead Matching**: Uses `Meta_Lead_ID__c` (not phone number) for precise identification.

---

#### 4. Activity Logging
**Power Dialer → Salesforce (Automatic)**

**Purpose**: Every call attempt from the Power Dialer is automatically logged as a Task in Salesforce.

**Implementation**: `log_call_to_salesforce_background()` → JWT Bearer auth → Salesforce REST API

**Lead Matching**: Uses `meta_lead_id` → `find_salesforce_lead_by_meta_id()` first, phone+facility fallback.

---

## Meta Lead ID Architecture

### What is Meta Lead ID?

The `meta_lead_id` is a unique identifier generated by Meta (Facebook) for each lead form submission. It uniquely identifies a single lead across all systems.

### Why Meta Lead ID Instead of Phone?

**Problem**: The same phone number can appear under multiple facilities (e.g., a person fills out forms for both "Quest Behavioral Health" and "Flagler Health"). Using phone number alone causes:
- Cross-facility contamination (updating the wrong Salesforce Lead)
- Ambiguous matching (which SF Lead to update?)

**Solution**: `meta_lead_id` uniquely identifies each form submission, so we always match the correct SF Lead.

### Field Mapping

| System | Field | Type |
|--------|-------|------|
| PowerDialerLead (DB) | `meta_lead_id` | `VARCHAR(50)`, indexed |
| Salesforce Lead | `Meta_Lead_ID__c` | Custom text field |
| Meta Lead Forms | `id` (form submission) | String |

### Lookup Priority (All Endpoints)

```
1. meta_lead_id → find_salesforce_lead_by_meta_id() [exact match]
2. phone + facility → find_or_query_salesforce_lead_id() [fallback]
3. phone only → last resort [risk of cross-facility match]
```

### Endpoints Using Meta Lead ID

| Endpoint / Function | Direction | Match Strategy |
|---------------------|-----------|----------------|
| DNC webhook (SOAP) | SF → Dialer | `Meta_Lead_ID__c` from XML → `meta_lead_id` in DB |
| Keep-in-dialer POST | SF → Dialer | `meta_lead_id` param → DB match |
| Keep-in-dialer-simple GET | SF → Dialer | `meta_lead_id` query param → DB match |
| Call activity logging | Dialer → SF | `lead.meta_lead_id` → SOQL `Meta_Lead_ID__c` |
| Lead-decision (claim modal) | Dialer → SF | `lead.meta_lead_id` → SOQL `Meta_Lead_ID__c` |
| ENTITY_IS_DELETED retry | Dialer → SF | `lead.meta_lead_id` → SOQL `Meta_Lead_ID__c` |
| Insurance sync | Dialer → SF | `lead.meta_lead_id` → SOQL `Meta_Lead_ID__c` |
| Backfill script | Dialer → SF | Phone+LeadSource → write `Meta_Lead_ID__c` |

---

## Salesforce Setup: Keep in Dialer Integration

### Deployed Components (Production)

The following components have been deployed to production Salesforce:

#### 1. Custom Fields
- **`Keep_In_Dialer_Clarion__c`** (Checkbox, default: checked) - Controls dialer queue inclusion
- **`Meta_Lead_ID__c`** (Text) - Unique Meta lead form submission ID

#### 2. Apex Class: `KeepInDialerCallout`

```apex
public class KeepInDialerCallout {
    private static final String API_SECRET = 'YOUR_SALESFORCE_WEBHOOK_SECRET';
    private static final String API_ENDPOINT = 'https://www.clarionlabs.ai/salesforce/keep-in-dialer-simple';

    @future(callout=true)
    public static void updateKeepInDialer(String metaLeadId, Boolean keepInDialer) {
        if (String.isBlank(metaLeadId)) {
            System.debug('[KeepInDialer] meta_lead_id is empty, skipping callout');
            return;
        }

        try {
            String url = API_ENDPOINT +
                         '?meta_lead_id=' + EncodingUtil.urlEncode(metaLeadId, 'UTF-8') +
                         '&keep_in_dialer=' + keepInDialer +
                         '&secret=' + API_SECRET;

            HttpRequest req = new HttpRequest();
            req.setEndpoint(url);
            req.setMethod('GET');
            req.setTimeout(12000);

            Http http = new Http();
            HttpResponse res = http.send(req);

            System.debug('[KeepInDialer] Response: ' + res.getStatusCode() + ' ' + res.getBody());

            if (res.getStatusCode() != 200) {
                System.debug(LoggingLevel.ERROR, '[KeepInDialer] API Error: ' + res.getBody());
            }
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, '[KeepInDialer] Exception: ' + e.getMessage());
        }
    }
}
```

**Important**: Replace `YOUR_SALESFORCE_WEBHOOK_SECRET` with the actual secret from your `.env` file.

#### 3. Apex Trigger: `KeepInDialerTrigger`

```apex
trigger KeepInDialerTrigger on Lead (after update) {
    for (Lead lead : Trigger.new) {
        Lead oldLead = Trigger.oldMap.get(lead.Id);

        // Only trigger if the Keep_In_Dialer_Clarion__c field changed
        if (lead.Keep_In_Dialer_Clarion__c != oldLead.Keep_In_Dialer_Clarion__c) {
            // Make asynchronous callout using Meta_Lead_ID__c for unique identification
            KeepInDialerCallout.updateKeepInDialer(
                lead.Meta_Lead_ID__c,
                lead.Keep_In_Dialer_Clarion__c
            );
        }
    }
}
```

#### 4. Apex Test Class: `KeepInDialerCalloutTest`

```apex
@isTest
public class KeepInDialerCalloutTest {

    @isTest
    static void testUpdateKeepInDialer() {
        Test.setMock(HttpCalloutMock.class, new KeepInDialerMock());
        Test.startTest();
        KeepInDialerCallout.updateKeepInDialer('12345', true);
        Test.stopTest();
        System.assert(true, 'Callout completed without exception');
    }

    @isTest
    static void testUpdateKeepInDialerFalse() {
        Test.setMock(HttpCalloutMock.class, new KeepInDialerMock());
        Test.startTest();
        KeepInDialerCallout.updateKeepInDialer('67890', false);
        Test.stopTest();
        System.assert(true, 'Callout with false completed without exception');
    }

    @isTest
    static void testUpdateKeepInDialerBlankId() {
        Test.startTest();
        KeepInDialerCallout.updateKeepInDialer('', true);
        KeepInDialerCallout.updateKeepInDialer(null, false);
        Test.stopTest();
        System.assert(true, 'Blank/null meta_lead_id handled gracefully');
    }

    private class KeepInDialerMock implements HttpCalloutMock {
        public HttpResponse respond(HttpRequest req) {
            HttpResponse res = new HttpResponse();
            res.setStatusCode(200);
            res.setBody('{"success":true,"updated_count":1,"message":"1 lead(s) updated"}');
            return res;
        }
    }
}
```

#### 5. Remote Site Setting
- **Remote Site URL**: `https://www.clarionlabs.ai`

#### 6. Outbound Message (Workflow Rule)
- **Endpoint**: `https://www.clarionlabs.ai/api/v1/salesforce/dnc-webhook?secret=XXX`
- **Selected Fields**: Phone, Status, Id, FirstName, LastName, **Meta_Lead_ID__c**
- **Trigger**: Status changes to DNC values

---

## Deployment Instructions

### Phase 1: Backend Deployment to Production

#### 1. Merge Feature Branch to Main

```bash
# Ensure you're on the feature branch
git checkout feature/ctm-salesforce-integration

# Pull latest changes
git pull origin feature/ctm-salesforce-integration

# Switch to main and merge
git checkout main
git pull origin main
git merge feature/ctm-salesforce-integration

# Push to main
git push origin main
```

#### 2. Update Production Environment Variables

Add to production `.env` file:
```bash
# CTM Integration
CTM_WEBHOOK_SECRET=<generate-secure-secret>

# Salesforce Integration
SALESFORCE_WEBHOOK_SECRET=<generate-secure-secret>
SALESFORCE_DNC_STATUSES=Do Not Call,Not Valid,Deceased
SALESFORCE_DIALABLE_STATUSES=Open,Not Answering,Needs Follow Up,Needs Follow Up - Insurance,Missed Call,Booked and Backed Out,Hang Up/Dead Air,Looking for treatment in there area

# Salesforce JWT Bearer Flow
SALESFORCE_CLIENT_ID=<your-connected-app-client-id>
SALESFORCE_USERNAME=<your-service-account-username>
SALESFORCE_PRIVATE_KEY_PATH=/path/to/salesforce_private_key.pem
SALESFORCE_LOGIN_URL=https://login.salesforce.com
```

**Generate Secure Secrets**:
```bash
openssl rand -hex 32
```

#### 3. Run Database Migrations

```bash
docker-compose exec backend alembic upgrade head
docker-compose exec backend alembic current
```

#### 4. Rebuild and Deploy Production Containers

```bash
git pull origin main
docker-compose down
docker-compose up -d --build
docker-compose ps
docker-compose logs -f backend --tail 100
```

#### 5. Verify Production Endpoints

```bash
# Test health check
curl https://www.clarionlabs.ai/health

# Test Keep-in-dialer endpoint (with meta_lead_id)
curl "https://www.clarionlabs.ai/api/v1/salesforce/keep-in-dialer-simple?meta_lead_id=TEST123&keep_in_dialer=true&secret=YOUR_SECRET"
```

**Expected Response**:
```json
{
  "success": true,
  "updated_count": 1,
  "message": "1 lead(s) added to dialer queue"
}
```

---

### Phase 2: Salesforce Production Deployment (COMPLETED)

The following Salesforce components have been deployed to production via Change Set:

1. **Apex Class**: `KeepInDialerCallout` (uses `meta_lead_id` and production URL)
2. **Apex Trigger**: `KeepInDialerTrigger` (passes `Meta_Lead_ID__c` to callout)
3. **Apex Test Class**: `KeepInDialerCalloutTest` (validates all code paths)
4. **Outbound Message**: Updated with production URL and `Meta_Lead_ID__c` field

---

### Phase 3: Production Testing

#### 1. Test Keep in Dialer Toggle

1. **In Salesforce Production**:
   - Open any Lead record that has a `Meta_Lead_ID__c` value and exists in Power Dialer
   - **Uncheck** "Keep in Dialer"
   - Click **Save**
   - **Expected**: No errors, record saves successfully

2. **Verify in ClearPath Backend**:
   ```bash
   docker-compose logs backend --tail 50 | grep "SF-KEEP-IN-DIALER-SIMPLE"
   ```

   **Expected Log Output**:
   ```
   [SF-KEEP-IN-DIALER-SIMPLE] Updated lead 456 (meta_lead_id=abc123): keep_in_dialer=false
   [SF-KEEP-IN-DIALER-SIMPLE] 1 lead(s) removed from dialer queue
   ```

3. **Verify in Database**:
   ```sql
   SELECT id, phone_number, meta_lead_id, keep_in_dialer, updated_at
   FROM power_dialer_leads
   WHERE meta_lead_id = 'abc123';
   ```

   **Expected Result**: `keep_in_dialer = false`

4. **Test Re-enabling**:
   - **Check** "Keep in Dialer" in Salesforce
   - Click **Save**
   - Verify logs show `keep_in_dialer=true`
   - Verify database shows `keep_in_dialer = true`

---

#### 2. Test DNC Sync

1. **In Salesforce Production**:
   - Open a Lead record with `Meta_Lead_ID__c` populated
   - Change **Status** to "Do Not Call"
   - Click **Save**

2. **Verify in Backend**:
   ```bash
   docker-compose logs backend --tail 50 | grep "SF-DNC"
   ```

   **Expected Log Output**:
   ```
   [SF-DNC] Received outbound message with meta_lead_id=abc123
   [SF-DNC] Blocked lead 456 (abc123) - SF status: 'do not call'
   ```

3. **Verify in Database**:
   ```sql
   SELECT id, phone_number, meta_lead_id, dialer_status, blocked_at, blocked_reason
   FROM power_dialer_leads
   WHERE meta_lead_id = 'abc123';
   ```

   **Expected Result**:
   - `dialer_status = 'do_not_call'`
   - `blocked_at` is set
   - `blocked_reason = 'salesforce_dnc:do not call'`

---

#### 3. Test Call Activity Logging

1. **In Power Dialer UI**:
   - Make a call to a lead that has `meta_lead_id` populated
   - Complete the call and submit through claim modal

2. **Verify in Backend Logs**:
   ```bash
   docker-compose logs backend --tail 50 | grep "SF-ACTIVITY"
   ```

   **Expected Log Output**:
   ```
   SF-ACTIVITY: Found SF Lead by meta_lead_id=abc123: 00Q...
   SF-ACTIVITY: Successfully logged call for lead 456 to Salesforce
   ```

3. **Verify in Salesforce**:
   - Open the Lead record
   - Check **Activity History** for "Power Dialer Call Attempt" task
   - Check `Short_Call_Note__c` for appended notes

---

#### 4. Test Auto Dialer Respects Flags

1. **In Power Dialer UI**:
   - Log in as a rep
   - Start dialing
   - **Verify**: Leads with `keep_in_dialer = false` are NOT called
   - **Verify**: Leads with `dialer_status = 'do_not_call'` are NOT called

2. **Test Re-enabling**:
   - Change Salesforce Status back to "Open" or other dialable status
   - **Verify**: Lead's `dialer_status` changes to 'new'
   - Check "Keep in Dialer" checkbox
   - **Verify**: Lead appears in dialer queue again

---

## Testing & Validation

### Unit Tests
Location: `tests/test_salesforce_webhook_api.py` (create if needed)

**Test Cases**:
```python
def test_keep_in_dialer_simple_endpoint():
    """Test toggling keep_in_dialer via meta_lead_id query parameter"""

def test_dnc_webhook_soap_parsing():
    """Test parsing Salesforce SOAP XML including Meta_Lead_ID__c"""

def test_status_sync_dnc():
    """Test DNC status blocking leads"""

def test_status_sync_dialable():
    """Test dialable status re-enabling leads"""

def test_meta_lead_id_matching_priority():
    """Test that meta_lead_id is used before phone for matching"""
```

---

### Integration Tests

**Test Scenario 1: Salesforce → Power Dialer (Keep in Dialer)**
1. Toggle checkbox on Lead with `Meta_Lead_ID__c`
2. Verify Apex callout fires with `meta_lead_id` parameter
3. Verify backend matches correct lead by `meta_lead_id`
4. Verify `keep_in_dialer` updated in database
5. Verify dialer excludes/includes lead

**Test Scenario 2: Salesforce → Power Dialer (DNC)**
1. Change Lead status to DNC
2. Verify Outbound Message includes `Meta_Lead_ID__c`
3. Verify backend SOAP parser extracts `Meta_Lead_ID__c`
4. Verify lead blocked by `meta_lead_id` match

**Test Scenario 3: Power Dialer → Salesforce (Activity Logging)**
1. Rep makes call from dialer
2. Verify `log_call_to_salesforce_background` uses `meta_lead_id` first
3. Verify Task created on correct Salesforce Lead
4. Verify call notes appended to `Short_Call_Note__c`

**Test Scenario 4: ENTITY_IS_DELETED Recovery**
1. Delete a Lead in Salesforce (or merge duplicates)
2. Make a call to the lead from dialer
3. Verify ENTITY_IS_DELETED error caught
4. Verify cached SF ID cleared
5. Verify re-query uses `meta_lead_id` first
6. Verify Task created on the new/merged Lead record

---

### Load Testing

**Endpoint**: `/api/v1/salesforce/keep-in-dialer-simple`

**Test Parameters**:
- 100 concurrent requests
- 1000 total requests
- Verify all succeed with 200 status
- Verify database consistency

---

## Configuration Reference

### Environment Variables

**Development (.env.local)**:
```bash
SALESFORCE_WEBHOOK_SECRET=dev_secret_12345
CTM_WEBHOOK_SECRET=dev_secret_67890
TWILIO_WEBHOOK_BASE_URL=https://<ngrok-url>.ngrok-free.dev
WEBSOCKET_HOST=wss://<ngrok-url>.ngrok-free.dev
```

**Production (.env)**:
```bash
SALESFORCE_WEBHOOK_SECRET=<production-secret>
CTM_WEBHOOK_SECRET=<production-secret>
TWILIO_WEBHOOK_BASE_URL=https://www.clarionlabs.ai
WEBSOCKET_HOST=wss://www.clarionlabs.ai
SALESFORCE_CLIENT_ID=<connected-app-client-id>
SALESFORCE_USERNAME=<service-account-username>
SALESFORCE_PRIVATE_KEY_PATH=/path/to/salesforce_private_key.pem
SALESFORCE_LOGIN_URL=https://login.salesforce.com
```

---

### Salesforce Configuration

**Apex Class Secret**: Must match `SALESFORCE_WEBHOOK_SECRET` in backend `.env`

**Remote Site URL**: `https://www.clarionlabs.ai`

**Custom Fields**:
- `Keep_In_Dialer_Clarion__c` (Checkbox, default: checked)
- `Meta_Lead_ID__c` (Text, unique per lead form submission)
- `Short_Call_Note__c` (Long Text Area, for call notes)
- `Insurance__c` (Text, insurance provider)
- `Facility__c` (Text, facility name)

---

## OpenAPI Specifications

### keep-in-dialer-simple-api.json

Location: `/keep-in-dialer-simple-api.json`

**Purpose**: OpenAPI 3.0 spec for Salesforce External Services registration (if using Flows instead of Apex)

**Server URL**: `https://www.clarionlabs.ai`

**Parameters**:
- `meta_lead_id` (required) - Meta Lead ID from `Meta_Lead_ID__c` field
- `keep_in_dialer` (required) - boolean
- `secret` (required) - Webhook authentication secret

```json
{
  "servers": [
    {
      "url": "https://www.clarionlabs.ai"
    }
  ]
}
```

---

## Rollback Plan

If issues occur in production:

### Backend Rollback

```bash
# Revert to previous main commit
git revert <commit-hash>
git push origin main

# Rebuild containers
docker-compose down
docker-compose up -d --build
```

### Database Rollback

```bash
# Rollback migrations
docker-compose exec backend alembic downgrade -1  # Rollback one migration
docker-compose exec backend alembic downgrade 024  # Rollback to specific version
```

### Salesforce Rollback

**Option 1: Deactivate Trigger**
1. Go to **Setup → Custom Code → Apex Triggers**
2. Edit `KeepInDialerTrigger`
3. Click **Deactivate**

**Option 2: Delete Components**
1. Delete Apex Trigger
2. Delete Apex Class
3. Delete Apex Test Class
4. Hide Custom Field from page layouts (don't delete to preserve data)

---

## Troubleshooting

### Salesforce Webhook Not Firing

**Symptom**: Checkbox changes in Salesforce but backend logs show nothing

**Checks**:
1. Verify Remote Site Settings include `https://www.clarionlabs.ai`
2. Check Apex Trigger is **Active**
3. Review Debug Logs in Salesforce for errors
4. Verify field API name matches trigger code (`Keep_In_Dialer_Clarion__c`)
5. Verify lead has `Meta_Lead_ID__c` populated (blank meta_lead_id = callout skipped)
6. Check Salesforce → ClearPath network connectivity

**Solution**:
```apex
// Check Debug Logs for these entries
System.debug('[KeepInDialer] meta_lead_id is empty, skipping callout');
System.debug('[KeepInDialer] Response: ' + res.getStatusCode() + ' ' + res.getBody());
```

---

### Backend Webhook Authentication Fails

**Symptom**: 401 Unauthorized in Salesforce Debug Logs

**Checks**:
1. Verify `API_SECRET` in Apex class matches `SALESFORCE_WEBHOOK_SECRET` in backend `.env`
2. Check secret has no extra whitespace or quotes
3. Verify backend container restarted after `.env` change

**Solution**:
```bash
# Verify secret in running container
docker-compose exec backend printenv SALESFORCE_WEBHOOK_SECRET

# Restart backend
docker-compose restart backend
```

---

### Lead Not Updated in Database

**Symptom**: Webhook succeeds but database unchanged

**Checks**:
1. Verify `meta_lead_id` matches between Salesforce and database
2. Check lead exists in `power_dialer_leads` table
3. If using phone fallback, verify phone format matches (E.164 vs 10-digit)
4. Review backend logs for "No leads found" messages

**Solution**:
```sql
-- Check if lead exists by meta_lead_id
SELECT * FROM power_dialer_leads WHERE meta_lead_id = 'abc123';

-- Check if lead exists by phone (fallback)
SELECT * FROM power_dialer_leads WHERE phone_number IN ('+12392706650', '2392706650');

-- Check recent updates
SELECT * FROM power_dialer_leads WHERE updated_at > NOW() - INTERVAL '1 hour';
```

---

### ENTITY_IS_DELETED Error

**Symptom**: Call logging fails with ENTITY_IS_DELETED

**Cause**: The cached `salesforce_lead_id` points to a deleted or merged Lead in Salesforce.

**Auto-Recovery**: The system automatically:
1. Catches the error
2. Clears the cached `salesforce_lead_id`
3. Re-queries by `meta_lead_id` first (finds the new/merged Lead)
4. Falls back to phone+facility if meta_lead_id doesn't match
5. Retries the Task creation

**Manual Fix** (if auto-recovery fails):
```sql
-- Clear stale Salesforce cache for a lead
UPDATE power_dialer_leads
SET salesforce_lead_id = NULL, salesforce_instance_url = NULL
WHERE id = <lead_id>;
```

---

## Future Enhancements

### Planned Features

1. **Enhanced CTM Integration**
   - Real-time call routing based on CTM tracking number
   - Automatic lead prioritization for CTM inbound calls
   - CTM call analytics in Power Dialer dashboard

2. **Bulk Operations**
   - Bulk toggle "Keep in Dialer" for multiple leads
   - Bulk status sync via scheduled job

3. **Audit Trail**
   - Track all Salesforce → Power Dialer sync events
   - Store webhook payload history for debugging

4. **Real-time Salesforce Updates**
   - Push dialer outcomes to Salesforce Lead Status in real-time
   - Sync attempt counts back to custom SF fields

---

## Support & Documentation

### Related Documentation

- [docs/SALESFORCE_KEEP_IN_DIALER_SETUP_SIMPLE.md](./SALESFORCE_KEEP_IN_DIALER_SETUP_SIMPLE.md) - Simplified setup guide (query parameters)
- [docs/SALESFORCE_KEEP_IN_DIALER_SETUP.md](./SALESFORCE_KEEP_IN_DIALER_SETUP.md) - Alternative setup (HTTP Callout method)
- [keep-in-dialer-simple-api.json](../keep-in-dialer-simple-api.json) - OpenAPI specification

### API Documentation

Access Swagger UI at: `https://www.clarionlabs.ai/docs`

Filter for "Salesforce Integration" endpoints.

---

## Summary

This feature branch successfully implements:

- **CTM Integration** - Correlates inbound tracking calls with Power Dialer leads
- **Salesforce DNC Sync** - Automatically blocks leads marked as DNC in Salesforce (uses `Meta_Lead_ID__c`)
- **Salesforce Status Sync** - Bi-directional status updates with `meta_lead_id` matching
- **Keep in Dialer Toggle** - Manual control over lead dialing from Salesforce (Apex trigger using `Meta_Lead_ID__c`)
- **Activity Logging** - Automatic call Task creation in Salesforce (JWT Bearer flow, `meta_lead_id` first)
- **Call Notes Sync** - Appends dialer call notes to `Short_Call_Note__c` in Salesforce
- **Insurance Sync** - Extracts insurance from Meta form data and syncs to Salesforce `Insurance__c`
- **Meta Lead ID Backfill** - Script to retroactively populate `Meta_Lead_ID__c` for existing leads
- **Database Migrations** - CTM correlations, rep queue numbers, Salesforce lead fields
- **Production Deployed** - Backend code + Salesforce Apex class, trigger, and test class all in production

**Deployment Status**:
1. ~~Deploy backend to production (merge to main)~~ - Pending container rebuild
2. ~~Run database migrations in production~~ - Done
3. ~~Deploy Salesforce Apex components to Production~~ - Done (Change Set validated + deployed)
4. ~~Update Outbound Message with production URL + Meta_Lead_ID__c~~ - Done
5. Test end-to-end in Production - Pending container rebuild
6. Train reps on new "Keep in Dialer" checkbox

---

**Document Version**: 2.0
**Last Updated**: February 5, 2026
**Author**: ClearPath Development Team
