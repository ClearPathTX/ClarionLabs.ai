# Power Dialer System - Complete Architecture Documentation

> **Last Updated:** 2026-01-20
> **Version:** 2.0 (Single-Agent Per-Rep Model)

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Architecture Diagram](#architecture-diagram)
3. [Core Components](#core-components)
4. [File Map & Locations](#file-map--locations)
5. [Data Models](#data-models)
6. [Call Flow](#call-flow)
7. [Age-Based Priority System](#age-based-priority-system)
8. [Retry Cadence Logic](#retry-cadence-logic)
9. [Lead Lifecycle](#lead-lifecycle)
10. [Twilio Webhooks](#twilio-webhooks)
11. [WebSocket Real-Time Updates](#websocket-real-time-updates)
12. [Frontend Components](#frontend-components)
13. [API Endpoints Reference](#api-endpoints-reference)
14. [Configuration](#configuration)
15. [TCPA Compliance](#tcpa-compliance)

---

## System Overview

The **ClearPath Power Dialer** is a single-agent-per-rep auto-dialing system designed for behavioral health facility lead management. It automatically dials leads from Meta Ads campaigns (via Google Sheets/Zapier), detects human answers vs voicemails, and transfers connected calls to sales reps.

### Key Characteristics

| Feature | Description |
|---------|-------------|
| **Model** | Single-agent per rep (one call at a time) |
| **Lead Source** | Meta Ads → Google Sheets → Zapier Webhook |
| **Dialing** | Twilio with AMD (Answering Machine Detection) |
| **iPhone Bypass** | Voice intro plays before AMD for screening detection |
| **Local Presence** | Caller ID matches lead's state (49 states covered) |
| **Age-Based Priority** | 4 age groups with different retry cadences |
| **Multi-Tenant** | Facility-based lead assignment and rep access control |
| **Real-Time Dashboard** | WebSocket-powered admin monitoring |
| **HIPAA Compliant** | HIPAA-eligible Twilio numbers, local transcript storage |

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           LEAD INGESTION FLOW                                │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   Meta Ads         Google Sheets         Zapier              ClearPath      │
│   Lead Form   →    (Per Facility)   →    Webhook    →    power_dialer_leads │
│                                                                              │
│   - FB/IG Forms    - Forward Recovery    POST /webhook    - Normalize phone  │
│   - Contact info   - Wellness Haven      X-Webhook-Secret - Detect duplicates│
│   - Form answers   - Maple Moon          JSON payload     - Auto-create      │
│                                                            facility          │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│                           DIALING ARCHITECTURE                               │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌──────────────┐     ┌──────────────────┐     ┌──────────────────────────┐ │
│  │   Rep UI     │     │  AutoDialerService│     │      Twilio              │ │
│  │  (React)     │────▶│  (per-rep instance)│────▶│   Programmable Voice    │ │
│  │              │     │                   │     │                          │ │
│  │ - Start/Stop │     │ - Lead queue      │     │ - Outbound calls         │ │
│  │ - Pause      │     │ - Retry scheduler │     │ - AMD detection          │ │
│  │ - Claim/Keep │     │ - Call tracking   │     │ - Local presence         │ │
│  │ - Age filter │     │ - State machine   │     │ - HIPAA numbers          │ │
│  └──────────────┘     └──────────────────┘     └──────────────────────────┘ │
│         │                      │                          │                  │
│         │                      │                          │                  │
│         ▼                      ▼                          ▼                  │
│  ┌──────────────┐     ┌──────────────────┐     ┌──────────────────────────┐ │
│  │  WebSocket   │     │   PostgreSQL     │     │    Twilio Webhooks       │ │
│  │  (Real-time) │     │   (Dual DB)      │     │                          │ │
│  │              │     │                   │     │ /webhook/intro           │ │
│  │ - Rep status │     │ clarion_postgres: │     │ /webhook/gather-response │ │
│  │ - Call events│     │   - leads        │     │ /webhook/answered        │ │
│  │ - Admin dash │     │   - sessions     │     │ /webhook/status          │ │
│  │              │     │   - assignments  │     │ /webhook/queue-wait      │ │
│  │              │     │                   │     │ /dequeue                 │ │
│  │              │     │ clearpath_app_db: │     │                          │ │
│  │              │     │   - users        │     │                          │ │
│  │              │     │   - facilities   │     │                          │ │
│  └──────────────┘     └──────────────────┘     └──────────────────────────┘ │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│                            CALL FLOW SEQUENCE                                │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  1. Rep clicks START           5. If human: Transfer to rep queue            │
│         ↓                              ↓                                     │
│  2. Service fetches lead       6. Rep's phone rings (or browser)             │
│         ↓                              ↓                                     │
│  3. Twilio places call         7. Rep answers, talks to lead                 │
│         ↓                              ↓                                     │
│  4. Intro plays → AMD          8. Rep clicks CLAIM or KEEP IN DIALER         │
│         ↓                              ↓                                     │
│  (Machine? Hang up, retry)     9. Lead status updated, next lead queued      │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Core Components

### 1. AutoDialerService (`app/services/auto_dialer_service.py`)

The central orchestrator for the dialing system. **Each rep gets their own instance**.

**Key Responsibilities:**
- Manages the dialing loop (one call at a time per rep)
- Fetches leads from database based on age group and facility assignment
- Places outbound calls via Twilio
- Handles AMD (Answering Machine Detection) results
- Schedules retries based on age-based cadence
- Tracks call state, statistics, and blocked numbers
- Syncs session state to database for persistence
- Broadcasts status updates via WebSocket

**Key Methods:**
| Method | Purpose |
|--------|---------|
| `start()` | Start the dialer, clean up stuck leads, begin dialing loop |
| `stop()` | Stop dialer gracefully |
| `pause()` / `resume()` | Temporarily halt dialing |
| `get_next_leads_from_db()` | Fetch leads based on age group and rep's facilities |
| `handle_call_answered()` | Process answered calls, generate transfer TwiML |
| `handle_call_status()` | Process Twilio status callbacks |
| `_schedule_retry()` | Calculate and schedule next retry time |
| `set_awaiting_decision()` / `clear_pending_decision()` | Track claim/keep decision state |

### 2. RepDialerSessionManager (Singleton)

Manages all active rep dialer sessions.

**Key Methods:**
| Method | Purpose |
|--------|---------|
| `get_instance()` / `get_instance_sync()` | Get singleton instance |
| `get_or_create_session()` | Get or create a rep's dialer session |
| `get_all_sessions_status()` | Get status of all active sessions for admin dashboard |
| `get_session_for_call()` | Find which rep's session owns a specific call |

### 3. Age-Based Cadence Configuration (`app/config/agent_cadences.py`)

Defines retry strategies based on lead age.

```python
AGE_GROUP_CONFIGS = {
    "new": {
        "age_min_hours": 0, "age_max_hours": 24,
        "max_attempts": 7,
        "cadence_minutes": [2, 15, 30, 60, 240, 1440]  # Aggressive same-day
    },
    "recent": {
        "age_min_hours": 24, "age_max_hours": 72,
        "max_attempts": 3,
        "cadence_minutes": [180, 240]  # 3-4 hours between
    },
    "older": {
        "age_min_hours": 72, "age_max_hours": 168,
        "max_attempts": 3,
        "cadence_minutes": [180, 240]
    },
    "stale": {
        "age_min_hours": 168, "age_max_hours": infinity,
        "max_attempts": 2,
        "cadence_minutes": [360]  # Randomized 3-12 hours
    }
}
```

---

## File Map & Locations

### Backend - Core Services

| File | Path | Purpose |
|------|------|---------|
| **AutoDialerService** | `app/services/auto_dialer_service.py` | Main dialer orchestration (39K+ lines) |
| **Age Cadences** | `app/config/agent_cadences.py` | Age group retry configuration |

### Backend - API Routes

| File | Path | Purpose |
|------|------|---------|
| **Auto-Dialer API** | `app/routes/auto_dialer_api.py` | All dialer endpoints, Twilio webhooks |
| **Power Dialer Leads API** | `app/routes/power_dialer_leads_api.py` | Lead ingestion, Zapier webhook |
| **Admin WebSocket API** | `app/routes/admin_ws_api.py` | Real-time dashboard WebSocket |

### Backend - Data Models

| File | Path | Purpose |
|------|------|---------|
| **SQLAlchemy Models** | `app/models/sqlalchemy_models.py` | Database models (PowerDialerLead, Facility, etc.) |
| **Auto-Dialer Schemas** | `app/models/auto_dialer_schemas.py` | Pydantic request/response schemas |
| **Power Dialer Schemas** | `app/models/power_dialer_schemas.py` | Lead ingestion schemas |

### Backend - Twilio/Voice Services

| File | Path | Purpose |
|------|------|---------|
| **Twilio OpenAI Service** | `app/services/twilio_openai_service.py` | AI voice integration |
| **Media Stream Handler** | `app/services/twilio_media_stream_handler.py` | Twilio ↔ OpenAI bridge |
| **ElevenLabs Handler** | `app/services/elevenlabs_media_handler.py` | Alternative voice synthesis |

### Backend - Supporting

| File | Path | Purpose |
|------|------|---------|
| **Lead Column Mapper** | `app/services/lead_column_mapper.py` | Normalize Zapier payload columns |
| **Core Config** | `app/core/config.py` | Twilio credentials, settings |

### Frontend

| File | Path | Purpose |
|------|------|---------|
| **AutoDialer Page** | `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx` | Main dialer UI (5,600+ lines) |

### Database Migrations

| File | Path | Purpose |
|------|------|---------|
| **Migration 015** | `alembic/versions/015_add_power_dialer_leads_table.py` | Create leads table |
| **Migration 016** | `alembic/versions/016_add_dialer_accounts_tables.py` | Create facility tables |
| **Migration 017** | `alembic/versions/017_add_per_rep_dialer_sessions.py` | Create session table |

### Scripts

| File | Path | Purpose |
|------|------|---------|
| **Import CSV Leads** | `scripts/import_csv_leads.py` | Bulk lead import |
| **Purchase Numbers** | `scripts/purchase_50_state_numbers.py` | Buy Twilio local numbers |
| **Test Outbound Call** | `scripts/test_outbound_call.py` | Test call functionality |

---

## Data Models

### PowerDialerLead (clarion_postgres)

Main lead table storing all leads from Meta Ads.

```sql
TABLE power_dialer_leads (
    -- Identity
    id                   SERIAL PRIMARY KEY,
    meta_lead_id         VARCHAR(50),      -- From Meta Ads (stripped l: prefix)
    form_id              VARCHAR(50),      -- From Meta Ads (stripped f: prefix)

    -- Campaign Attribution
    ad_id                VARCHAR(50),
    adset_id             VARCHAR(50),
    campaign_id          VARCHAR(50),
    ad_name              VARCHAR(500),
    adset_name           VARCHAR(500),
    campaign_name        VARCHAR(500),
    form_name            VARCHAR(500),

    -- Contact Info
    full_name            VARCHAR(500),
    phone_number         VARCHAR(50) NOT NULL,  -- E.164 format
    phone_raw            VARCHAR(100),           -- Original from sheet
    state                VARCHAR(50),            -- 2-letter code

    -- Lead Metadata
    created_time         TIMESTAMPTZ,      -- From Meta Ads
    platform             VARCHAR(20),       -- 'fb' or 'ig'
    is_organic           BOOLEAN DEFAULT FALSE,

    -- Facility/Source
    sheet_name           VARCHAR(255) NOT NULL,
    facility_name        VARCHAR(255),
    facility_transfer_number VARCHAR(20),

    -- Dialer Status
    dialer_status        VARCHAR(50) DEFAULT 'new',
    -- Values: new, queued, calling, scheduled, contacted, claimed,
    --         not_interested, invalid, duplicate

    -- Call Tracking
    attempts             INTEGER DEFAULT 0,
    max_attempts         INTEGER DEFAULT 6,
    last_call_at         TIMESTAMPTZ,
    next_retry_at        TIMESTAMPTZ,      -- NULL = call now
    last_outcome         VARCHAR(50),       -- no-answer, busy, answered, failed

    -- Blocking/DNC
    blocked_at           TIMESTAMPTZ,
    blocked_reason       VARCHAR(50),       -- contacted, manual, opt-out

    -- Form Responses (custom questions)
    form_responses       JSONB,

    -- Deduplication
    is_duplicate         BOOLEAN DEFAULT FALSE,
    duplicate_of_id      INTEGER REFERENCES power_dialer_leads(id),

    -- Rep Assignment
    assigned_rep_id      INTEGER,

    -- Claim Tracking
    claimed_at           TIMESTAMPTZ,
    claimed_by_rep_id    INTEGER,
    claim_reason         VARCHAR(50),       -- 'connected', 'manual'
    keep_in_dialer       BOOLEAN DEFAULT TRUE,
    last_connected_rep_id INTEGER,

    -- Timestamps
    created_at           TIMESTAMP DEFAULT NOW(),
    updated_at           TIMESTAMP DEFAULT NOW()
);
```

### RepDialerSessionDB (clarion_postgres)

Tracks per-rep dialer session state for persistence across restarts.

```sql
TABLE rep_dialer_sessions (
    id                   SERIAL PRIMARY KEY,
    rep_id               INTEGER NOT NULL UNIQUE,
    rep_name             VARCHAR(255),
    status               VARCHAR(20) DEFAULT 'stopped',  -- running, paused, stopped
    is_available         BOOLEAN DEFAULT FALSE,
    transfer_phone       VARCHAR(20),
    active_calls         INTEGER DEFAULT 0,
    selected_age_group   VARCHAR(20) DEFAULT 'all',

    -- Daily Stats (reset at midnight)
    completed_today      INTEGER DEFAULT 0,
    transferred_today    INTEGER DEFAULT 0,
    no_answers_today     INTEGER DEFAULT 0,

    -- Timing
    started_at           TIMESTAMPTZ,
    paused_at            TIMESTAMPTZ,
    last_call_at         TIMESTAMPTZ,
    created_at           TIMESTAMP DEFAULT NOW(),
    updated_at           TIMESTAMP DEFAULT NOW()
);
```

### FacilityRepAssignmentDB (clarion_postgres)

Links reps to facilities they can dial.

```sql
TABLE facility_rep_assignments (
    id                   SERIAL PRIMARY KEY,
    facility_name        VARCHAR(255) NOT NULL,
    rep_id               INTEGER NOT NULL,
    rep_name             VARCHAR(255),
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMP DEFAULT NOW(),
    updated_at           TIMESTAMP DEFAULT NOW(),

    UNIQUE(facility_name, rep_id)
);
```

### Facility (clearpath_app_db)

Facility master table with transfer numbers and NPI.

```sql
TABLE facilities (
    id                   UUID PRIMARY KEY,
    name                 VARCHAR(255) NOT NULL UNIQUE,
    transfer_number      VARCHAR(20),
    npi                  VARCHAR(10),
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMP DEFAULT NOW(),
    updated_at           TIMESTAMP DEFAULT NOW(),
    created_by           INTEGER
);
```

### FacilityRep (clearpath_app_db)

Junction table for facility-rep assignments in app database.

```sql
TABLE facility_reps (
    id                   SERIAL PRIMARY KEY,
    facility_id          UUID REFERENCES facilities(id),
    rep_id               INTEGER NOT NULL,
    assigned_by          INTEGER,
    assigned_at          TIMESTAMP DEFAULT NOW(),
    is_active            BOOLEAN DEFAULT TRUE
);
```

---

## Call Flow

### Outbound Call Sequence

```
1. DIALER LOOP
   ├── Rep clicks "Start" in UI
   ├── AutoDialerService.start() called
   ├── Cleanup stuck leads ('calling'/'queued' > 5 min old)
   └── Begin _dialing_loop():

2. LEAD SELECTION
   ├── get_next_leads_from_db() called
   ├── Filter by:
   │   ├── Age group selection (new/recent/older/stale/all)
   │   ├── Rep's assigned facilities
   │   ├── Dialer status (new, retry, scheduled with time passed)
   │   ├── keep_in_dialer = TRUE
   │   ├── attempts < max_attempts for age
   │   └── Timezone calling hours (10 AM - 6 PM local)
   ├── Priority: Immediate retries → new leads (created_at DESC)
   ├── Atomic claim with FOR UPDATE SKIP LOCKED
   └── Return DialerLead object

3. OUTBOUND CALL
   ├── Select caller ID (local presence by lead state)
   ├── Twilio client.calls.create():
   │   ├── to: lead.phone_number
   │   ├── from_: local_presence_number
   │   ├── url: /webhook/intro (iPhone screening bypass)
   │   ├── status_callback: /webhook/status
   │   └── machine_detection: 'DetectMessageEnd'
   └── Track call in _active_calls dict

4. WEBHOOK: /webhook/intro (Call Answered)
   ├── Play facility intro message (TwiML <Say>)
   │   └── "This is {facility_name}. We're calling about..."
   ├── <Gather> for human response (speech/DTMF)
   │   └── "If interested, press 1 or say yes"
   └── Redirect to /webhook/answered

5. WEBHOOK: /webhook/gather-response (Human Response)
   ├── If Digits=="1" or speech contains affirmative:
   │   └── Skip AMD, proceed to transfer
   └── Else: Redirect to /webhook/answered for AMD

6. WEBHOOK: /webhook/answered (AMD Result)
   ├── AnsweredBy values: human, machine_start, machine_end_beep, etc.
   ├── If machine detected:
   │   ├── Log as no-answer
   │   ├── Schedule retry based on age cadence
   │   ├── Return TwiML <Hangup>
   │   └── Clear rep_available = True
   └── If human (or unknown):
       ├── Return TwiML to transfer
       ├── <Dial> to rep phone OR <Enqueue> to Twilio queue
       ├── Set awaiting_decision = True
       └── Broadcast call_transferred via WebSocket

7. REP INTERACTION
   ├── Rep's phone rings with lead info displayed
   ├── Rep talks to lead
   └── After call ends, rep sees decision modal

8. LEAD DECISION (Rep clicks button)
   ├── POST /my/lead-decision
   ├── If "Claim":
   │   ├── claimed_at = NOW()
   │   ├── claimed_by_rep_id = current_user.id
   │   ├── keep_in_dialer = FALSE
   │   ├── dialer_status = 'claimed'
   │   └── Lead exits dialer permanently
   └── If "Keep in Dialer":
       ├── keep_in_dialer = TRUE
       ├── dialer_status = 'scheduled'
       ├── dial_attempts += 1
       └── _schedule_retry() → next_retry_at set

9. WEBHOOK: /webhook/status (Call Status Updates)
   ├── Track: initiated → ringing → in-progress → completed
   ├── On completed/failed/no-answer/busy:
   │   ├── Update call record
   │   ├── If not transferred: schedule retry
   │   └── Set rep_available = True
   └── Proceed to next lead in loop
```

### Inbound Call Flow

```
1. Lead calls back one of our Twilio numbers
2. WEBHOOK: /webhook/inbound
   ├── Play thank you message
   ├── <Dial> to rep phone
   └── Caller ID = our Twilio number
3. WEBHOOK: /webhook/inbound-status
   ├── If no-answer: Play "not available" message
   └── Offer voicemail recording
```

---

## Age-Based Priority System

The dialer uses **4 age groups** with different calling strategies:

### Age Group Definitions

| Group | Age Range | Max Attempts | Retry Cadence | Strategy |
|-------|-----------|--------------|---------------|----------|
| **New** | 0-24 hours | 7 | 2m, 15m, 30m, 60m, 4h, 24h | Aggressive same-day |
| **Recent** | 1-3 days | 3 | 3h, 4h | Moderate follow-up |
| **Older** | 3-7 days | 3 | 3h, 4h | Moderate follow-up |
| **Stale** | 7+ days | 2 | 6h (randomized 3-12h) | Minimal calling |

### Rep Age Group Selection

Reps can filter which leads to call:
- **All**: Call any age group (immediate retries first, then newest)
- **New**: Only 0-24 hour leads
- **Recent**: Only 1-3 day leads
- **Older**: Only 3-7 day leads
- **Stale**: Only 7+ day leads

### Lead Priority Within Group

1. **Immediate retries** (next_retry_at <= NOW) come first
2. **New leads** (never called) sorted by created_at DESC (newest first)
3. **Round-robin** prevention: Skip the lead just called if others exist

---

## Retry Cadence Logic

### How Retries Work

```python
def _schedule_retry(self, lead: DialerLead):
    """Schedule next retry based on lead age and attempt count."""

    # 1. Calculate lead age in hours
    lead_age_hours = (now - lead.created_at).total_seconds() / 3600

    # 2. Get age group
    age_group = get_age_group_for_lead(lead_age_hours)

    # 3. Get max attempts for this age
    max_attempts = get_max_attempts_for_age_group(age_group)

    # 4. Check if exhausted
    if lead.attempts >= max_attempts:
        # Mark as not_interested, remove from queue
        return

    # 5. Get retry cadence for this age
    cadence = get_retry_cadence_for_age_group(age_group)
    # e.g., [2, 15, 30, 60, 240, 1440] for "new"

    # 6. Calculate delay based on attempt number
    attempt_index = min(lead.attempts - 1, len(cadence) - 1)
    delay_minutes = cadence[attempt_index]

    # 7. Set next_retry_at
    lead.next_retry_at = now + timedelta(minutes=delay_minutes)
    lead.dialer_status = 'scheduled'
```

### Retry Cadence Examples

**New Lead (0-24h old):**
| Attempt | Delay | Next Call |
|---------|-------|-----------|
| 1 | Initial | Immediately |
| 2 | +2 min | 2 min later |
| 3 | +15 min | 17 min total |
| 4 | +30 min | 47 min total |
| 5 | +60 min | 1h 47m total |
| 6 | +240 min | 5h 47m total |
| 7 | +1440 min | ~29h total |

**Stale Lead (7+ days old):**
| Attempt | Delay | Next Call |
|---------|-------|-----------|
| 1 | Initial | Immediately |
| 2 | 3-12h (random) | Same day or next day |

---

## Lead Lifecycle

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         LEAD STATUS FLOW                                 │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│   Zapier Webhook                                                         │
│        │                                                                 │
│        ▼                                                                 │
│   ┌─────────┐                                                            │
│   │   NEW   │  ◄─── Lead ingested from Google Sheets                    │
│   └────┬────┘                                                            │
│        │ Dialer fetches lead                                             │
│        ▼                                                                 │
│   ┌─────────┐                                                            │
│   │ QUEUED  │  ◄─── Lead claimed by dialer (atomic lock)               │
│   └────┬────┘                                                            │
│        │ Twilio call placed                                              │
│        ▼                                                                 │
│   ┌─────────┐                                                            │
│   │ CALLING │  ◄─── Call in progress                                    │
│   └────┬────┘                                                            │
│        │                                                                 │
│        ├─────────────┬─────────────────────────────────┐                │
│        │             │                                 │                │
│        ▼             ▼                                 ▼                │
│   ┌─────────┐   ┌──────────┐                    ┌───────────┐          │
│   │ NO-ANS  │   │ CONNECTED│                    │  FAILED   │          │
│   │  /BUSY  │   │          │                    │  /INVALID │          │
│   └────┬────┘   └────┬─────┘                    └───────────┘          │
│        │             │                                                  │
│        │             │ Rep decides                                      │
│        │             │                                                  │
│        │        ┌────┴────────────────┐                                │
│        │        │                     │                                │
│        │        ▼                     ▼                                │
│        │   ┌─────────┐          ┌───────────┐                          │
│        │   │ CLAIMED │          │ SCHEDULED │                          │
│        │   │         │          │ (RETRY)   │                          │
│        │   │ Exits   │          │           │                          │
│        │   │ dialer  │          │ Stays in  │                          │
│        │   └─────────┘          │ dialer    │                          │
│        │                        └─────┬─────┘                          │
│        │                              │                                │
│        │        ◄─────────────────────┘                                │
│        │        (when next_retry_at passes)                            │
│        │                                                               │
│        └──────► RETRY ───► QUEUED ───► CALLING ───► ...               │
│                                                                        │
│   Until: max_attempts reached OR claimed OR blocked                    │
│                                                                        │
└─────────────────────────────────────────────────────────────────────────┘

DIALER STATUS VALUES:
• new          - Fresh lead, never called
• queued       - Claimed by dialer, about to call
• calling      - Call in progress
• scheduled    - Waiting for retry time
• retry        - Ready to retry (legacy, maps to 'scheduled')
• contacted    - Human answered (deprecated, use 'claimed')
• claimed      - Rep claimed, exits dialer
• not_interested - Max attempts exhausted
• invalid      - Bad phone number
• duplicate    - Duplicate of another lead
```

---

## Twilio Webhooks

All webhooks are at `/auto-dialer/webhook/*` (no auth required - Twilio signature validation).

### /webhook/intro (POST)

**Trigger:** Call answered (before AMD)

**Purpose:** Play intro message for iPhone screening bypass

**Request (Twilio form data):**
```
CallSid: CA1234567890abcdef
```

**Response (TwiML):**
```xml
<Response>
  <Say voice="Polly.Joanna">
    This is Forward Recovery. We're calling about your recent Facebook submission.
  </Say>
  <Pause length="1"/>
  <Gather input="speech dtmf" timeout="2" action="/webhook/gather-response">
    <Say>If you're interested, press 1 or say yes.</Say>
  </Gather>
  <Redirect>/webhook/answered?intro_played=true</Redirect>
</Response>
```

### /webhook/gather-response (POST)

**Trigger:** Human responds to intro gather

**Request:**
```
CallSid: CA1234567890abcdef
Digits: 1
SpeechResult: "yes"
```

**Response:** Transfer TwiML or redirect to AMD

### /webhook/answered (POST)

**Trigger:** AMD result available (or intro redirected here)

**Request:**
```
CallSid: CA1234567890abcdef
AnsweredBy: human | machine_start | machine_end_beep | ...
intro_played: true
```

**Response (Human):**
```xml
<Response>
  <Say>Please hold while I transfer you to a live representative.</Say>
  <Dial timeout="30" action="/webhook/status">
    <Number>+18447079193</Number>
  </Dial>
</Response>
```

**Response (Machine):**
```xml
<Response>
  <Hangup/>
</Response>
```

### /webhook/status (POST)

**Trigger:** Call status change

**Request:**
```
CallSid: CA1234567890abcdef
CallStatus: initiated | ringing | in-progress | completed | busy | no-answer | failed
CallDuration: 45
```

**Response:** Empty (200 OK)

### /webhook/queue-wait (POST)

**Trigger:** Caller waiting in Twilio queue

**Response:**
```xml
<Response>
  <Say>Please hold while we connect you.</Say>
  <Play>https://com.twilio.sounds.music.s3.amazonaws.com/MARKOVICHAMP-B9.mp3</Play>
</Response>
```

### /webhook/inbound (POST)

**Trigger:** Inbound call to our Twilio number

**Request:**
```
CallSid: CA1234567890abcdef
From: +12025551234
To: +19543028437
```

**Response:** Forward to rep phone

---

## WebSocket Real-Time Updates

### Admin Dashboard WebSocket

**Endpoint:** `wss://clarionlabs.ai/admin/ws/dashboard?token=<jwt>`

**Auth:** JWT token with `rep_admin` role

**Events Received:**

```json
// Initial state on connect
{
  "type": "initial_state",
  "timestamp": "2026-01-20T15:30:00Z",
  "reps": [
    {
      "rep_id": 1,
      "rep_name": "James",
      "is_online": true,
      "dialer_status": "running",
      "is_available": true,
      "active_calls": 0,
      "completed_today": 15,
      "transferred_today": 8,
      "no_answers_today": 7
    }
  ]
}

// Rep status change
{
  "type": "rep_status_update",
  "timestamp": "2026-01-20T15:31:00Z",
  "rep_id": 1,
  "dialer_status": "paused",
  "is_available": false
}

// Call started
{
  "type": "call_started",
  "rep_id": 1,
  "call_sid": "CA1234...",
  "lead_name": "John Doe",
  "facility_name": "Forward Recovery",
  "phone_number": "+12025551234"
}

// Call transferred (human answered)
{
  "type": "call_transferred",
  "rep_id": 1,
  "call_sid": "CA1234...",
  "lead_id": "123",
  "lead_name": "John Doe",
  "lead_phone": "+12025551234",
  "facility_name": "Forward Recovery",
  "lead_state": "FL",
  "form_responses": {"insurance": "BlueCross"},
  "campaign_name": "Detox Campaign",
  "attempts": 2,
  "last_outcome": "no_answer"
}

// Call ended
{
  "type": "call_ended",
  "rep_id": 1,
  "call_sid": "CA1234...",
  "outcome": "transferred",
  "duration_seconds": 45
}
```

### Rep Calls WebSocket

**Endpoint:** `wss://clarionlabs.ai/rep/ws/calls?token=<jwt>`

**Auth:** JWT token with `rep` or `rep_admin` role

**Events Received:**

```json
// Call transferred to this rep
{
  "type": "call_transferred",
  "timestamp": "2026-01-20T15:30:00Z",
  "rep_id": 1,
  "call_sid": "CA1234...",
  "lead_id": "123",
  "lead_name": "John Doe",
  "lead_phone": "+12025551234",
  "facility_name": "Forward Recovery",
  "lead_state": "FL",
  "form_responses": {"insurance": "BlueCross", "treatment_type": "Detox"}
}

// Heartbeat
{
  "type": "heartbeat",
  "timestamp": "2026-01-20T15:30:30Z"
}
```

---

## Frontend Components

### AutoDialer.tsx Key Sections

**Location:** `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

| Component | Purpose |
|-----------|---------|
| `CallTimer` | Shows elapsed time since call started |
| `CountdownTimer` | Shows time until next scheduled call |
| `CopyablePhone` | Phone display with click-to-copy |
| `DialerControlPanel` | Start/Stop/Pause buttons |
| `AgeGroupSelector` | Filter by lead age group |
| `CurrentCallCard` | Shows active call with lead info |
| `ClaimModal` | Decision buttons after connected call |
| `QueuePanel` | List of scheduled leads with countdown |
| `CallHistoryTable` | Recent calls with outcomes |
| `FacilitiesTab` | Admin facility management |
| `AdminDashboard` | Admin view of all reps |

### Key State Variables

```typescript
interface DialerState {
  status: 'running' | 'paused' | 'stopped'
  is_paused: boolean
  rep_available: boolean
  active_calls: number
  queued_leads: number
  completed_today: number
  transferred_today: number
  no_answers_today: number
}

interface ClaimModalData {
  lead_id: string
  call_sid: string
  lead_name: string
  lead_phone: string
  facility_name: string
  form_responses: Record<string, any>
  attempts: number
}
```

---

## API Endpoints Reference

### Per-Rep Session Endpoints (JWT Required)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/auto-dialer/my/start` | Start dialer |
| POST | `/auto-dialer/my/stop` | Stop dialer |
| POST | `/auto-dialer/my/pause` | Pause/resume |
| POST | `/auto-dialer/my/available` | Set availability |
| GET | `/auto-dialer/my/status` | Get current state |
| GET | `/auto-dialer/my/config` | Get config |
| PUT | `/auto-dialer/my/config` | Update config |
| GET | `/auto-dialer/my/queue` | Get lead queue |
| GET | `/auto-dialer/my/calls` | Get call history |
| POST | `/auto-dialer/my/block` | Block lead (DNC) |
| GET | `/auto-dialer/my/blocked` | Get blocked numbers |
| POST | `/auto-dialer/my/age-group` | Set age group filter |
| GET | `/auto-dialer/my/age-group-stats` | Get counts per age |
| POST | `/auto-dialer/my/lead-decision` | Submit claim/keep |
| GET | `/auto-dialer/my/pending-decision` | Check for pending |

### Admin Endpoints (rep_admin Role Required)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/auto-dialer/admin/reps/status` | All reps dashboard |
| POST | `/auto-dialer/admin/leads/assign` | Assign leads to rep |
| POST | `/auto-dialer/admin/leads/unassign` | Unassign leads |
| GET | `/auto-dialer/admin/leads/unassigned` | Unassigned summary |
| GET | `/auto-dialer/facilities/all` | List all facilities |
| POST | `/auto-dialer/facilities/create` | Create facility |
| PUT | `/auto-dialer/facilities/{id}` | Update facility |
| POST | `/auto-dialer/facilities/{id}/assign-reps` | Assign reps |
| DELETE | `/auto-dialer/facilities/{id}/reps/{rep_id}` | Remove rep |

### Lead Ingestion Endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/power-dialer-leads/webhook` | Zapier single lead |
| POST | `/power-dialer-leads/webhook/bulk` | Bulk import |
| GET | `/power-dialer-leads/` | List leads |
| GET | `/power-dialer-leads/stats` | Lead statistics |
| PATCH | `/power-dialer-leads/{id}/status` | Update status |

### Twilio Webhooks (No Auth)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/auto-dialer/webhook/intro` | Call intro (iPhone bypass) |
| POST | `/auto-dialer/webhook/gather-response` | Human response |
| POST | `/auto-dialer/webhook/answered` | AMD result |
| POST | `/auto-dialer/webhook/status` | Call status |
| POST | `/auto-dialer/webhook/queue-wait` | Hold music |
| POST | `/auto-dialer/webhook/inbound` | Inbound calls |
| POST | `/auto-dialer/dequeue` | Rep dequeue |

---

## Configuration

### Environment Variables

```env
# Twilio
TWILIO_ACCOUNT_SID=AC260a702740e92ddbf73a4cd0b2968a4d
TWILIO_AUTH_TOKEN=<token>
TWILIO_WEBHOOK_BASE_URL=https://www.clarionlabs.ai

# Voice (optional)
ELEVENLABS_API_KEY=<key>
ELEVENLABS_VOICE_ID=MF3mGyEYCl7XYWbV9V6O

# Zapier Webhook Security
ZAPIER_WEBHOOK_SECRET=<secret>
```

### Local Presence Phone Numbers

The system has Twilio numbers for 49 states (Alaska & New Hampshire unavailable).

Configured in `DialerConfig.area_code_numbers`:

```python
area_code_numbers = {
    "954": "+19543028437",  # Florida
    "707": "+17077026936",  # California
    "315": "+13153558852",  # New York
    # ... 46 more states
}
default_from_number = "+19543028437"
```

### Calling Hours (TCPA Compliance)

- **Start:** 10:00 AM local time
- **End:** 6:00 PM local time
- **Timezone mapping:** State → timezone → calculate local hour

---

## TCPA Compliance

The dialer implements several TCPA compliance measures:

1. **Calling Hours:** Only call 10 AM - 6 PM in the lead's local timezone
2. **DNC List:** Blocked numbers are never called
3. **Auto-DNC on Contact:** Option to auto-add contacted leads to DNC
4. **Single Call at a Time:** One call per rep (no predictive dialing)
5. **Call Recording Disclosure:** Rep can disclose recording at start
6. **Max Attempts:** Age-based limits prevent harassment

### Timezone Logic

```python
STATE_TO_TIMEZONE = {
    'FL': 'ET', 'CA': 'PT', 'TX': 'CT', 'AZ': 'MT', ...
}

TIMEZONE_OFFSET_FROM_ET = {
    'ET': 0, 'CT': -1, 'MT': -2, 'PT': -3, 'AK': -4, 'HI': -5
}

def is_within_calling_hours(state, current_et_hour):
    tz = STATE_TO_TIMEZONE.get(state, 'ET')
    offset = TIMEZONE_OFFSET_FROM_ET[tz]
    local_hour = current_et_hour + offset
    return 10 <= local_hour < 18
```

---

## Quick Reference

### Starting the Dialer

1. Rep logs in to UI
2. Select age group (or leave as "All")
3. Click "Start Dialer"
4. Dialer begins calling leads from assigned facilities

### Claiming a Lead

1. Call connects to human
2. Rep talks to lead
3. Decision modal appears
4. Click "Claim" → Lead exits dialer
5. Click "Keep in Dialer" → Scheduled for retry

### Adding Facilities

1. Admin goes to Facilities tab
2. Click "Create Facility"
3. Enter name, transfer number, NPI
4. Assign reps to facility
5. Leads from that facility will go to assigned reps

### Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| "No facilities assigned" | Rep not assigned to any facilities | Admin assigns facilities |
| Lead stuck in "calling" | Server crash mid-call | Auto-reset after 5 min, or manual reset |
| Not calling leads | Outside calling hours | Wait for local 10 AM |
| Duplicate leads | Same phone + facility | Marked as duplicate, not called |

---

*Documentation generated: 2026-01-20*
