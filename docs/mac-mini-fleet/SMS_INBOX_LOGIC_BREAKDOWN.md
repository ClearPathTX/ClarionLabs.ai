# SMS Inbox App - Logic Breakdown

> Complete technical breakdown of the two-way iMessage messaging system built on a Mac Mini fleet with geographic routing.

**Last Updated:** 2026-02-17

---

## Table of Contents

- [System Overview](#system-overview)
- [Architecture Diagram](#architecture-diagram)
- [Component Map](#component-map)
- [Message Flow: Outbound](#message-flow-outbound)
- [Message Flow: Inbound](#message-flow-inbound)
- [Message Flow: Welcome (Auto-Send)](#message-flow-welcome-auto-send)
- [Geographic Routing Logic](#geographic-routing-logic)
- [Conversation Pinning](#conversation-pinning)
- [Mac Mini Agent Daemon](#mac-mini-agent-daemon)
- [Device API (Agent ↔ Backend)](#device-api-agent--backend)
- [Messenger API (Frontend ↔ Backend)](#messenger-api-frontend--backend)
- [Database Models](#database-models)
- [Celery Background Tasks](#celery-background-tasks)
- [Frontend (SMSInbox.tsx)](#frontend-smsinboxtsx)
- [Health Monitoring](#health-monitoring)
- [Remote Command System](#remote-command-system)
- [Notification System](#notification-system)
- [Fleet Configuration](#fleet-configuration)
- [Key Design Decisions](#key-design-decisions)

---

## System Overview

The SMS Inbox is a **queue-based, two-way iMessage messaging platform** that enables reps to send and receive messages with leads. Instead of a traditional SMS API (like Twilio SMS), it uses a **fleet of 5 physical Mac Mini devices** running macOS Messages.app to send/receive iMessages natively.

Each Mac Mini runs a lightweight Python **agent daemon** that:
1. Reads inbound messages from the local `chat.db` (Messages.app SQLite database)
2. Sends outbound messages via AppleScript (`osascript`)
3. Communicates with the backend over HTTPS

The backend **queues messages** in PostgreSQL and the agents **poll** for work — there are no SSH tunnels or push notifications to the devices.

---

## Architecture Diagram

```
┌──────────────────────────────────────────────────────────────────────┐
│                         FRONTEND (React)                             │
│                        SMSInbox.tsx                                   │
│  ┌──────────────┐  ┌────────────────────┐  ┌─────────────────────┐  │
│  │ Conversation  │  │  Message Thread     │  │  Stats Dashboard    │  │
│  │ List (Left)   │  │  (Right Panel)      │  │  (Header)           │  │
│  │ - Search      │  │  - Chat bubbles     │  │  - Sent today       │  │
│  │ - Filters     │  │  - Send composer    │  │  - Replies today    │  │
│  │ - Unread      │  │  - Mark read        │  │  - Active convos    │  │
│  └──────────────┘  └────────────────────┘  └─────────────────────┘  │
└──────────────────────────────────────────────────────────────────────┘
                              │ HTTP (polls every 10s)
                              ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    BACKEND (FastAPI)                                  │
│                                                                      │
│  ┌─────────────────────┐    ┌──────────────────────┐                │
│  │  messenger_api.py    │    │   device_api.py       │                │
│  │  (Rep-facing)        │    │   (Agent-facing)      │                │
│  │                      │    │                       │                │
│  │  GET /conversations  │    │  POST /inbound-msgs   │                │
│  │  GET /messages       │    │  GET  /outbound-queue  │                │
│  │  POST /send          │    │  POST /send-result     │                │
│  │  POST /read          │    │  POST /heartbeat       │                │
│  │  GET /stats          │    │  GET  /commands         │                │
│  │  GET /leads          │    │  POST /command-result   │                │
│  └─────────┬───────────┘    └──────────┬───────────┘                │
│            │                            │                            │
│  ┌─────────▼────────────────────────────▼───────────┐               │
│  │          mac_mini_fleet_service.py                 │               │
│  │  - Device selection (geographic / pinned / RR)     │               │
│  │  - Fleet status tracking                           │               │
│  │  - SSH connection pool (legacy, still available)   │               │
│  └──────────────────────┬───────────────────────────┘               │
│                          │                                           │
│  ┌───────────────────────▼──────────────────────────┐               │
│  │          location_service.py                       │               │
│  │  - Phone area code → state (95% confidence)        │               │
│  │  - Address parsing → state (85% confidence)        │               │
│  │  - Form responses → state (80% confidence)         │               │
│  │  - Haversine distance calculation                  │               │
│  └──────────────────────────────────────────────────┘               │
└──────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    POSTGRESQL (AWS RDS)                               │
│                                                                      │
│  lead_messages          │  mac_mini_devices    │  mac_mini_health_log │
│  mac_mini_commands      │  power_dialer_leads  │  notifications       │
└──────────────────────────────────────────────────────────────────────┘
                              │
                    HTTPS (polls every 15s)
                              │
┌──────────────────────────────────────────────────────────────────────┐
│                    MAC MINI FLEET (5 devices)                        │
│                                                                      │
│  ┌───────────────┐ ┌───────────────┐ ┌───────────────┐             │
│  │ Device 1 (IL) │ │ Device 2 (CA) │ │ Device 3 (FL) │             │
│  │ 312-805-4995  │ │ 424-522-2712  │ │ 561-936-9640  │             │
│  │ 10.1.10.206   │ │ 10.1.10.111   │ │ 10.1.10.39    │             │
│  └───────────────┘ └───────────────┘ └───────────────┘             │
│  ┌───────────────┐ ┌───────────────┐                                │
│  │ Device 4 (NY) │ │ Device 5 (FL) │  Each runs:                   │
│  │ 917-565-1372  │ │ 561-938-5869  │  - mac_mini_agent.py          │
│  │ 10.1.10.137   │ │ 10.1.10.9     │  - Messages.app               │
│  └───────────────┘ └───────────────┘  - send_message.scpt           │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Component Map

| Component | File | Purpose |
|---|---|---|
| Fleet Manager (singleton) | `app/services/mac_mini_fleet_service.py` | Device selection, rotation queue, SSH pool, fleet status |
| Location Service | `app/services/location_service.py` | Detect lead state from phone/address/form, distance calc |
| Messenger API | `app/routes/messenger_api.py` | Rep-facing endpoints: conversations, send, read, stats |
| Device API | `app/routes/device_api.py` | Agent-facing endpoints: inbound, outbound queue, heartbeat, commands |
| Celery Workers | `app/workers/mac_mini_polling_tasks.py` | Health checks, log cleanup, welcome messages |
| Agent Daemon | `scripts/mac-mini/mac_mini_agent.py` | Runs on each Mac Mini: read chat.db, send via AppleScript, heartbeat |
| DB Models | `app/models/sqlalchemy_models.py` (lines ~2150-2311) | LeadMessage, MacMiniDevice, MacMiniHealthLog, MacMiniCommand |
| Pydantic Schemas | `app/models/messenger_schemas.py` | Request/response models for messenger API |
| Provider Exceptions | `app/services/message_provider_exceptions.py` | Custom exception classes for fleet errors |
| Frontend Page | `Front_End_UI/clearpath-ui/src/pages/SMSInbox.tsx` | React inbox UI with conversation list, thread view, stats |

---

## Message Flow: Outbound

When a rep clicks "Send" in the SMS Inbox UI:

```
Step 1: Frontend
───────────────────────────────────────────────────
POST /messenger/conversations/{lead_id}/send
Body: { content: "Hey, following up...", media_url: null }


Step 2: messenger_api.py → send_message()
───────────────────────────────────────────────────
a) Verify lead exists and belongs to the rep's organization
b) Verify lead has a phone number
c) Create LeadMessage record:
   - direction = 'outbound'
   - status = 'pending'
   - to_phone = lead.phone_number

d) CONVERSATION PINNING CHECK:
   Query: Find the most recent outbound message for this lead
          that was sent/queued and has a mac_mini_device_id
   If found → pinned_device_id = that device's ID

e) LOCATION DETECTION:
   Call LocationService.detect_lead_location(
     lead_phone, lead_address, form_responses, lead_city
   )
   Returns: LeadLocation { state, confidence, source } or None

f) DEVICE SELECTION:
   Call fleet.select_device(lead_location, pinned_device_id)
   Returns: { device_id, from_phone, routing_type, device_state, distance_miles }

g) UPDATE MESSAGE:
   - status = 'queued'
   - mac_mini_device_id = selected device
   - mac_mini_phone_number = device's phone
   - routing_type, routing_state, routing_source, routing_distance_miles
   - Commit to DB

h) Return SendMessageResponse to frontend


Step 3: Mac Mini Agent (within ~15 seconds)
───────────────────────────────────────────────────
a) Agent polls: GET /device/outbound-queue/{device_id}
   → Backend returns: [{ message_id, phone_number, content }]
   → Only messages with status='queued' for this device

b) Agent sends each message:
   subprocess.run(["osascript", "send_message.scpt", phone, content])
   → 30-second timeout
   → 1-second pause between sends (rate limiting)

c) Agent reports result: POST /device/send-result
   → { message_id, success: true/false, error: "..." }

d) Backend updates LeadMessage:
   → success: status = 'sent', sent_at = now()
   → failure: status = 'failed', error_message = "..."
```

---

## Message Flow: Inbound

When a lead replies to an iMessage:

```
Step 1: Message arrives in Messages.app on Mac Mini
───────────────────────────────────────────────────
Stored in ~/Library/Messages/chat.db (SQLite)
The agent reads from a mirror at ~/chat_db_mirror/chat.db


Step 2: Mac Mini Agent reads chat.db (every ~15 seconds)
───────────────────────────────────────────────────
a) Query SQLite:
   SELECT ROWID, text, date, handle.id AS phone_number, is_from_me
   FROM message JOIN handle ON message.handle_id = handle.ROWID
   WHERE ROWID > {last_seen_rowid}
     AND is_from_me = 0           -- inbound only
     AND handle.id NOT LIKE '%@%' -- exclude email-based iMessages
     AND text IS NOT NULL
   ORDER BY ROWID ASC
   LIMIT 100

b) Track progress:
   - last_seen_rowid stored in ~/.clarion_agent_last_rowid
   - Only new messages (ROWID > last seen) are processed
   - Updated ONLY after successful POST to backend


Step 3: Agent pushes to backend
───────────────────────────────────────────────────
POST /device/inbound-messages
Body: {
  device_id: 3,
  messages: [
    { phone_number: "+15551234567", text: "Yes I'm interested",
      apple_timestamp: 789012345678901234, rowid: 4567 }
  ]
}


Step 4: device_api.py → receive_inbound_messages()
───────────────────────────────────────────────────
For each message in the batch:

a) NORMALIZE PHONE: Strip non-digits, add +1 if needed

b) CONVERT TIMESTAMP:
   Apple epoch = January 1, 2001
   message_date = apple_epoch + (apple_timestamp / 1,000,000,000) seconds

c) FIND LEAD:
   Query PowerDialerLead where phone_number matches (normalized)
   OR phone_raw matches (original format)
   Ordered by created_at DESC (most recent lead wins)
   If no lead found → skip (logged as warning)

d) DEDUPLICATION:
   Check if a LeadMessage already exists with:
   - Same lead_id
   - Same from_phone
   - direction = 'inbound'
   - created_at within ±5 seconds of message_date
   If duplicate found → skip, increment duplicates counter

e) CREATE LEADMESSAGE:
   - direction = 'inbound'
   - status = 'received'
   - message_provider = 'mac_mini'
   - message_provider_id = 'mac_mini_{device_id}_{rowid}'
   - is_read = False

f) COMMIT all new messages


Step 5: Notifications
───────────────────────────────────────────────────
For each new inbound message:
a) Query all active Users with email matching @clearpathtx.com
b) Create in-app Notification record for each user
c) Send HTML email notification with:
   - Lead name and phone
   - Message content
   - "View Conversation" button linking to /messenger/{lead_id}


Step 6: Frontend picks up (within 10 seconds)
───────────────────────────────────────────────────
a) Frontend polls GET /messenger/conversations every 10 seconds
b) Unread badge appears on the lead's conversation
c) Rep clicks → sees message → POST /conversations/{lead_id}/read
   → Marks all inbound messages as read (is_read=True, read_at=now)
```

---

## Message Flow: Welcome (Auto-Send)

When a new lead arrives via Meta webhook:

```
Step 1: Meta webhook creates lead → triggers Celery task
───────────────────────────────────────────────────
send_welcome_message.delay(
  lead_id, phone_number, full_name, facility_name, organization_id
)


Step 2: Celery worker executes task
───────────────────────────────────────────────────
a) DETECT LOCATION from phone area code:
   LocationService.extract_state_from_phone(phone_number)
   → Returns state code (e.g., "FL") or None
   → If found, create LeadLocation with state center coordinates

b) CHECK BUSINESS HOURS:
   Convert UTC → Eastern time
   Business hours: 10 AM – 6 PM EST
   (Message is sent regardless — just logged for reference)

c) BUILD WELCOME MESSAGE:
   "Hey this is James, thank you for reaching out to {facility_name}
    and taking the first step toward your recovery. That takes real
    courage, and we're honored you contacted us.

    Our team is available Monday–Friday, 10 AM–6 PM EST. One of our
    admissions specialists will try calling soon. Is there a best time
    to reach you?

    You can reply to this message anytime, and someone will follow up
    shortly. We're here to help."

d) CONVERSATION PINNING CHECK:
   If this is a re-send, find prior outbound message's device_id

e) SELECT DEVICE:
   fleet.select_device(lead_location, pinned_device_id)

f) QUEUE MESSAGE:
   Create LeadMessage with status='queued'

g) UPDATE LEAD:
   lead.welcome_message_sent_at = now
   lead.welcome_message_status = 'queued'


Step 3: Mac Mini agent picks up and sends (same as outbound flow)
```

---

## Geographic Routing Logic

**File:** `app/services/location_service.py`

The system routes messages through the Mac Mini device that is geographically closest to the lead, creating the illusion of a local area code.

### Location Detection Priority

```
Priority 1: Phone Number Area Code (95% confidence)
──────────────────────────────────────────────────
Extract area code from lead's phone number.
Map area code → state using lookup table.

Covered area codes:
  CA: 415, 510, 650, 707, 909, 424, 818, 408, 559, 661, 760, 831
  NY: 212, 347, 646, 718, 917, 929
  FL: 305, 407, 561, 813, 954, 239, 352, 386, 727, 772, 863
  IL: 312, 773, 630, 815, 217, 331, 224, 779, 847, 708


Priority 2: Street Address (85% confidence)
──────────────────────────────────────────────────
Regex for 2-letter state abbreviation at end of address.
Pattern: /\b([A-Z]{2})\b\s*(\d{5})?$/
Example: "123 Main St, San Francisco, CA 94110" → "CA"


Priority 3: Form Responses (80% confidence)
──────────────────────────────────────────────────
Search form_responses dict for keys:
  "state", "State", "address", "Address", "location", "Location"
Then apply address extraction regex on the value.


Priority 4: No Location Detected → None
──────────────────────────────────────────────────
Falls back to round-robin device selection.
```

### Device Selection Priority

**File:** `app/services/mac_mini_fleet_service.py` → `select_device()`

```
Priority 1: Conversation Pinning
──────────────────────────────────────────────────
If pinned_device_id is set AND that device is healthy:
  → Use the pinned device
  → routing_type = "conversation_pinned"

Why: Lead always sees the same phone number across the conversation.


Priority 2: Geographic Routing (if MAC_MINI_USE_GEOGRAPHIC_ROUTING=true)
──────────────────────────────────────────────────
Only healthy devices are considered.

  Strategy A: Exact State Match
  If lead state == device state → use that device
  → routing_type = "exact_state_match"
  → distance_miles = 0.0

  Strategy B: Closest by Distance
  Calculate Haversine distance between lead coordinates and
  each device's coordinates. Pick the closest one.
  → routing_type = "closest_distance"
  → distance_miles = calculated value

  Strategy C: Fallback
  No state match and no coordinates available.
  Use first available healthy device.
  → routing_type = "fallback"


Priority 3: Round-Robin
──────────────────────────────────────────────────
Pick first healthy device from rotation queue (deque).
→ routing_type = "round_robin"


Priority 4: No Healthy Devices
──────────────────────────────────────────────────
All devices unhealthy. Default to first device anyway.
Agent will retry when device comes back online.
→ routing_type = "fallback_no_healthy"
```

### Haversine Distance Formula

```python
R = 3959  # Earth radius in miles

dlat = radians(lat2 - lat1)
dlon = radians(lon2 - lon1)

a = sin(dlat/2)^2 + cos(lat1) * cos(lat2) * sin(dlon/2)^2
c = 2 * atan2(sqrt(a), sqrt(1-a))

distance = R * c  # in miles
```

### State Center Coordinates (for distance calc)

| State | City | Latitude | Longitude |
|---|---|---|---|
| CA | Los Angeles | 34.0522 | -118.2437 |
| FL | West Palm Beach | 26.7153 | -80.0534 |
| NY | New York City | 40.7128 | -74.0060 |
| IL | Chicago | 41.8781 | -87.6298 |

---

## Conversation Pinning

Once a lead has received a message from a specific device, **all future messages to that lead are sent from the same device**. This prevents the lead from seeing messages from different phone numbers.

### How it works

```python
# In messenger_api.py → send_message()
prior_message = db.query(LeadMessage).filter(
    LeadMessage.lead_id == lead_id,
    LeadMessage.direction == 'outbound',
    LeadMessage.status.in_(['sent', 'queued']),
    LeadMessage.mac_mini_device_id.isnot(None),
).order_by(LeadMessage.created_at.desc()).first()

pinned_device_id = prior_message.mac_mini_device_id if prior_message else None
```

- Looks for the most recent outbound message that was sent or queued
- If found, passes that `device_id` to `select_device()` as `pinned_device_id`
- `select_device()` checks if the pinned device is healthy before using it
- If unhealthy, falls back to geographic routing or round-robin

---

## Mac Mini Agent Daemon

**File:** `scripts/mac-mini/mac_mini_agent.py`

A lightweight Python script that runs as a LaunchAgent on each Mac Mini. It communicates with the backend purely over HTTPS.

### Main Loop (every 15 seconds)

```
┌─────────────────────────────────────────────┐
│              Agent Main Loop                 │
│                                              │
│  1. step_push_inbound()                      │
│     Read chat.db → POST /device/inbound-msgs │
│                                              │
│  2. step_process_outbound()                  │
│     GET /device/outbound-queue/{id}          │
│     osascript send_message.scpt              │
│     POST /device/send-result                 │
│                                              │
│  3. step_poll_commands()                     │
│     GET /device/commands/{id}                │
│     Execute command                          │
│     POST /device/command-result              │
│                                              │
│  4. step_heartbeat()                         │
│     POST /device/heartbeat                   │
│                                              │
│  sleep(15)                                   │
└─────────────────────────────────────────────┘
```

### Configuration

Loaded from environment variables or `~/.clarion_agent.json`:

| Variable | Default | Purpose |
|---|---|---|
| `CLARION_API_URL` | `https://api.clarionlabs.ai` | Backend URL |
| `CLARION_DEVICE_KEY` | (required) | Shared secret for `X-Device-Key` header |
| `CLARION_DEVICE_ID` | `1` | This device's ID (1-5) |
| `POLL_INTERVAL` | `15` | Seconds between cycles |
| `CHAT_DB_PATH` | `~/chat_db_mirror/chat.db` | Path to Messages DB mirror |
| `APPLESCRIPT_PATH` | `~/Phone farm/send_message.scpt` | Path to send script |

### State Tracking

- `~/.clarion_agent_last_rowid` — File containing the last processed message ROWID
- Only updated after a successful POST to the backend (prevents message loss)

### Logging

- Log file: `~/Library/Logs/ClarionAgent/agent.log`
- Also outputs to stdout/stderr

---

## Device API (Agent ↔ Backend)

**File:** `app/routes/device_api.py`
**Prefix:** `/device`
**Auth:** `X-Device-Key` header (shared secret, defaults to `SECRET_KEY`)

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/inbound-messages` | Agent pushes new inbound messages from chat.db |
| `GET` | `/outbound-queue/{device_id}` | Agent polls for messages to send (limit 10) |
| `POST` | `/send-result` | Agent reports success/failure of sending |
| `POST` | `/heartbeat` | Agent reports health status |
| `POST` | `/commands` | Create a remote command for a device |
| `GET` | `/commands/{device_id}` | Agent polls for pending commands |
| `POST` | `/command-result` | Agent reports command execution result |

### Inbound Messages - Deduplication Logic

```
For each message in the batch:
  1. Normalize phone number to E.164 (+1XXXXXXXXXX)
  2. Convert Apple timestamp (nanoseconds since 2001-01-01) to datetime
  3. Find lead by phone_number OR phone_raw
  4. Check for existing message within ±5 second window:
     - Same lead_id
     - Same from_phone
     - Same direction ('inbound')
     - created_at within 5 seconds
  5. If no duplicate → create LeadMessage
  6. If duplicate → skip, increment counter
```

### Outbound Queue - Query Logic

```sql
SELECT * FROM lead_messages
WHERE status = 'queued'
  AND mac_mini_device_id = {device_id}
  AND direction = 'outbound'
ORDER BY created_at ASC
LIMIT 10
```

---

## Messenger API (Frontend ↔ Backend)

**File:** `app/routes/messenger_api.py`
**Prefix:** `/messenger`
**Auth:** Tenant context (organization-scoped)

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/conversations` | List conversations (leads with message history) |
| `GET` | `/stats` | Dashboard statistics |
| `GET` | `/conversations/{lead_id}/messages` | Full message thread for a lead |
| `POST` | `/conversations/{lead_id}/send` | Send message to a lead |
| `POST` | `/conversations/{lead_id}/read` | Mark all inbound messages as read |
| `GET` | `/leads` | List ALL leads (including those without messages) |
| `POST` | `/send-direct` | Send to a phone number directly (creates lead if needed) |

### Conversation List Logic

The `/conversations` endpoint uses 3 subqueries:

1. **Latest message subquery** — `MAX(created_at)` grouped by `lead_id`
2. **Unread count subquery** — `COUNT(*)` where `direction='inbound' AND is_read=false`
3. **Total count subquery** — `COUNT(*)` grouped by `lead_id`

Results are joined to `power_dialer_leads` and ordered by latest message (most recent first).

### Leads List Logic (`/leads`)

The `/leads` endpoint shows ALL leads (even those without messages) and supports filters:

| Filter | Behavior |
|---|---|
| `new` | Leads with zero messages |
| `replied` | Leads that have at least one inbound message |
| `no_reply` | Leads we messaged but who haven't replied |
| `facility_name` | Filter by facility |
| `search` | Search by name or phone (ILIKE) |

Sorted by: unread replies first, then latest activity.

---

## Database Models

**File:** `app/models/sqlalchemy_models.py`

### LeadMessage (table: `lead_messages`)

The core message record.

| Column | Type | Purpose |
|---|---|---|
| `id` | Integer PK | Auto-increment |
| `lead_id` | FK → PowerDialerLead | Which lead this message belongs to |
| `organization_id` | String | Tenant isolation |
| `direction` | String | `'inbound'` or `'outbound'` |
| `content` | Text | Message body |
| `media_url` | String | Optional attachment URL |
| `message_provider` | String | `'mac_mini'` or `'sendblue'` (legacy) |
| `message_provider_id` | String | Provider-specific message ID |
| `status` | String | `pending` → `queued` → `sent` / `failed` / `received` |
| `error_message` | Text | Error details if failed |
| `mac_mini_device_id` | Integer | Which device (1-5) sent/received |
| `mac_mini_phone_number` | String | Phone number of the device used |
| `routing_type` | String | `geographic`, `round_robin`, `conversation_pinned`, `closest_distance`, `exact_state_match` |
| `routing_state` | String | Detected lead state (`CA`, `FL`, etc.) |
| `routing_source` | String | How state was detected: `phone_number`, `address`, `form_responses` |
| `routing_distance_miles` | Float | Distance between lead and device |
| `from_phone` | String | Sender phone (for inbound) |
| `to_phone` | String | Recipient phone |
| `is_read` | Boolean | Whether a rep has read this message (default: false) |
| `read_at` | DateTime | When it was marked read |
| `read_by_user_id` | Integer | Who marked it read |
| `sent_by_user_id` | Integer | Who sent it (for outbound) |
| `created_at` | DateTime | When the message was created/received |
| `sent_at` | DateTime | When it was actually delivered |

**Indexes:**
- `(lead_id, created_at)` — Conversation thread queries
- `(direction, status)` — Queue and filter queries
- `(is_read, direction)` — Unread message queries
- `(message_provider, mac_mini_device_id)` — Device-specific queries

### Message Status Lifecycle

```
OUTBOUND:  pending → queued → sent
                         └──→ failed

INBOUND:   received (created directly with this status)
```

### MacMiniDevice (table: `mac_mini_devices`)

| Column | Type | Purpose |
|---|---|---|
| `id` | Integer PK | Device ID (1-5) |
| `device_name` | String | e.g., "Device 1" |
| `hostname` | String | SSH target IP |
| `phone_number` | String | Unique phone for this device |
| `is_active` | Boolean | Whether device accepts new messages |
| `is_healthy` | Boolean | Last known health status |
| `last_health_check` | DateTime | Last heartbeat timestamp |
| `last_used_at` | DateTime | Last time a message was sent |
| `total_messages_sent` | Integer | Lifetime send counter |
| `total_messages_failed` | Integer | Lifetime failure counter |
| `organization_id` | String | Tenant isolation |

### MacMiniHealthLog (table: `mac_mini_health_log`)

| Column | Type | Purpose |
|---|---|---|
| `id` | Integer PK | Auto-increment |
| `device_id` | FK → MacMiniDevice | Which device |
| `check_type` | String | `heartbeat`, `heartbeat_check`, `ssh`, `applescript`, `database` |
| `status` | String | `success`, `failed`, `degraded` |
| `error_message` | Text | Error details if failed |
| `response_time_ms` | Integer | Response time |
| `checked_at` | DateTime (indexed) | When the check occurred |

### MacMiniCommand (table: `mac_mini_commands`)

| Column | Type | Purpose |
|---|---|---|
| `id` | Integer PK | Auto-increment |
| `device_id` | FK → MacMiniDevice | Target device |
| `command_type` | String | `restart_messages_app`, `reboot`, `run_diagnostic` |
| `status` | String | `pending` → `executing` → `completed` / `failed` |
| `payload` | JSON | Command parameters |
| `result` | JSON | Execution output |
| `error_message` | Text | Error if failed |
| `started_at` | DateTime | When agent picked it up |
| `completed_at` | DateTime | When execution finished |

---

## Celery Background Tasks

**File:** `app/workers/mac_mini_polling_tasks.py`

| Task | Schedule | Purpose |
|---|---|---|
| `poll_incoming_messages` | Every 30s | Legacy — now handled by Mac Mini agents. Task registered but no-ops. |
| `health_check_fleet` | Every 60s | Check last heartbeat for each device. Mark unhealthy if no heartbeat in 90s. |
| `cleanup_old_health_logs` | Daily | Delete health logs older than 7 days. |
| `send_welcome_message` | On-demand | Send personalized welcome message to new leads from Meta. |

### Health Check Logic

```
For each device in fleet:
  1. Query latest heartbeat from mac_mini_health_log
     WHERE device_id = X AND check_type = 'heartbeat' AND status = 'success'
     ORDER BY checked_at DESC LIMIT 1

  2. threshold = now() - 90 seconds

  3. is_healthy = (last_heartbeat exists AND checked_at >= threshold)

  4. Update in-memory device.is_healthy flag

  5. Log a 'heartbeat_check' entry in health log
```

---

## Frontend (SMSInbox.tsx)

**File:** `Front_End_UI/clearpath-ui/src/pages/SMSInbox.tsx`

### Layout

```
┌──────────────────────────────────────────────────────┐
│  STATS BAR: Sent Today | Replies Today | Active | Pending │
├────────────────────┬─────────────────────────────────┤
│  CONVERSATION LIST │  MESSAGE THREAD                 │
│                    │                                 │
│  [Search box]      │  Lead: John Smith               │
│  [Facility filter] │  Phone: (561) 555-1234          │
│  [Unread filter]   │  Facility: Forward Recovery      │
│                    │                                 │
│  ┌──────────────┐  │  ┌─────────────────────────┐   │
│  │ John Smith   │  │  │ Hey this is James...    │←──│── outbound (right-aligned)
│  │ Last: 2m ago │  │  │ 10:15 AM · Sent         │   │
│  │ ● 1 unread   │  │  └─────────────────────────┘   │
│  └──────────────┘  │                                 │
│  ┌──────────────┐  │  ┌─────────────────────────┐   │
│  │ Jane Doe     │  │  │ Yes I'm interested      │←──│── inbound (left-aligned)
│  │ Last: 1h ago │  │  │ 10:20 AM · Received     │   │
│  └──────────────┘  │  └─────────────────────────┘   │
│                    │                                 │
│                    │  ┌─────────────────────────────┐│
│                    │  │ Type a message...        [➤]││
│                    │  └─────────────────────────────┘│
└────────────────────┴─────────────────────────────────┘
```

### Polling

- Conversations list: refreshes every **10 seconds**
- Stats: refreshes every **10 seconds**
- Messages thread: refreshes when conversation is selected

### Features

- **Search** — By lead name or phone number
- **Filter by facility** — Dropdown of facility names
- **Filter by unread** — Show only leads with unread replies
- **Filter by type** — New (no messages), Replied, No Reply
- **Click-to-copy phone** — Phone numbers have a copy button
- **Lead info modal** — Click lead name to see full details (state, platform, campaign, form responses, etc.)
- **Mark as read** — Automatic when conversation is opened

---

## Health Monitoring

### How it works

```
Mac Mini Agent (every 15s)           Backend (every 60s)
────────────────────────────         ─────────────────────
POST /device/heartbeat    ────→      Celery: health_check_fleet
  - device_id
  - messages_app_running             For each device:
  - disk_free_gb                       Check last heartbeat timestamp
         │                             If > 90s ago → mark unhealthy
         ▼                             If Messages.app not running → degraded
  MacMiniHealthLog entry
  MacMiniDevice.is_healthy updated   Unhealthy devices are skipped
  In-memory device health updated    during device selection
```

### Device considered unhealthy when:
- No heartbeat received within 90 seconds
- Messages.app is not running (status = "degraded")

### Unhealthy device behavior:
- Skipped during geographic routing and round-robin selection
- If ALL devices unhealthy, first device is used as fallback
- Agent continues retrying on next cycle

---

## Remote Command System

Commands can be sent to Mac Minis remotely via the API:

| Command | What it does |
|---|---|
| `restart_messages_app` | Quit Messages.app → wait 5s → relaunch → verify running |
| `reboot` | Reboot the entire Mac Mini |
| `run_diagnostic` | Collect: Messages.app status, disk space, uptime, chat.db access, AppleScript test |

### Flow

```
Admin POSTs: POST /device/commands { device_id: 3, command_type: "restart_messages_app" }
  → Creates MacMiniCommand with status = 'pending'

Agent polls: GET /device/commands/3
  → Returns pending commands, marks them as 'executing'

Agent executes the command locally

Agent reports: POST /device/command-result { command_id: 7, success: true, result: {...} }
  → MacMiniCommand updated to 'completed' or 'failed'
  → If restart_messages_app succeeds: device auto re-enabled (is_healthy=true, is_active=true)
```

---

## Notification System

When a new inbound message is received:

1. **In-app notification** — `Notification` record created for each active `@clearpathtx.com` user
   - Type: `lead_reply`
   - Links to `/messenger/{lead_id}`

2. **Email notification** — Sent via AWS SES
   - Styled HTML email with lead name, phone, message preview
   - "View Conversation" button linking to the messenger page

### Recipient filtering

```python
recipients = db.query(User).filter(
    User.is_active == True,
    User.email.like(f"%@{settings.INBOUND_MESSAGE_NOTIFY_DOMAIN}")
).all()
```

Only active users with email addresses matching the configured domain receive notifications.

---

## Fleet Configuration

### Environment Variables (per device)

```bash
# Device N (where N = 1-5)
MAC_MINI_DEVICE_{N}_HOST=10.1.10.xxx      # LAN IP address
MAC_MINI_DEVICE_{N}_PHONE=+1XXXXXXXXXX    # Unique phone number
MAC_MINI_DEVICE_{N}_STATE=XX               # 2-letter state code
MAC_MINI_DEVICE_{N}_AREA_CODE=XXX          # 3-digit area code
MAC_MINI_DEVICE_{N}_LAT=XX.XXXX           # Latitude
MAC_MINI_DEVICE_{N}_LON=-XX.XXXX          # Longitude
MAC_MINI_DEVICE_{N}_SSH_USER=username      # macOS username
MAC_MINI_DEVICE_{N}_SCRIPT_PATH=/path/to/send_message.scpt
MAC_MINI_DEVICE_{N}_DB_PATH=/path/to/chat.db
```

### Global Settings

```bash
MAC_MINI_ENABLED=true                       # Master enable/disable
MAC_MINI_USE_GEOGRAPHIC_ROUTING=true        # Enable geo routing
MAC_MINI_SSH_KEY_PATH=/path/to/ssh/key      # Shared SSH key
MAC_MINI_SSH_TIMEOUT=10                     # SSH timeout in seconds
MAC_MINI_POLL_INTERVAL=30                   # Legacy polling interval
MAC_MINI_POLL_LOOKBACK=120                  # Legacy lookback seconds
MAC_MINI_MAX_RETRY_ATTEMPTS=3              # Max device retries
```

### Current Fleet

| Device | State | City | Phone | IP |
|---|---|---|---|---|
| 1 | IL | Chicago | 312-805-4995 | 10.1.10.206 |
| 2 | CA | Los Angeles | 424-522-2712 | 10.1.10.111 |
| 3 | FL | West Palm Beach | 561-936-9640 | 10.1.10.39 |
| 4 | NY | Manhattan | 917-565-1372 | 10.1.10.137 |
| 5 | FL | West Palm Beach | 561-938-5869 | 10.1.10.9 |

---

## Key Design Decisions

### 1. Queue-Based Architecture (Not Push)

Messages are queued in the database with `status='queued'`. Agents poll the outbound queue every 15 seconds. This is more resilient than push-based delivery because:
- Agents can go offline and catch up when they reconnect
- No need for persistent WebSocket connections to each Mac Mini
- Messages survive backend restarts

### 2. HTTPS Agent Communication (Not SSH Tunnels)

Agents call the backend API over HTTPS with a shared `X-Device-Key`. This replaced the earlier SSH tunnel approach because:
- Simpler to deploy behind NAT/firewalls
- No SSH tunnel maintenance or reconnection logic
- Backend doesn't need to initiate connections to devices

### 3. Conversation Pinning

Once a lead receives a message from Device 1, all future messages go through Device 1. This:
- Prevents leads from seeing different phone numbers
- Builds trust (consistent sender identity)
- Falls back to other devices if the pinned device is unhealthy

### 4. Geographic Routing

Messages are routed through the device with the closest area code to the lead. This:
- Makes messages appear to come from a local number
- Increases response rates (leads are more likely to reply to local numbers)
- Falls back gracefully if location can't be detected

### 5. Deduplication via 5-Second Window

Inbound messages are deduplicated by checking if an identical message (same lead, same phone, same direction) exists within ±5 seconds. This prevents:
- Duplicate messages from agent retry cycles
- Messages appearing twice if the agent restarts mid-batch

### 6. Multi-Tenant Isolation

All tables include an `organization_id` column. All queries are scoped by the tenant context from the authenticated user's JWT. This allows:
- Multiple organizations to use the same system
- Data isolation at the database level

### 7. Health Monitoring via Heartbeat

Rather than the backend probing devices, devices report their own health. A device is considered healthy if:
- It sent a heartbeat within the last 90 seconds
- Messages.app is running

This is simpler and more reliable than SSH-based health checks, especially across network boundaries.
