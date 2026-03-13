# Power Dialer - Complete Function Reference

> **Last Updated:** 2026-01-20
> **Purpose:** Detailed breakdown of every function in the Power Dialer system

---

## Table of Contents

1. [AutoDialerService Core Functions](#autodalerservice-core-functions)
2. [Session Management Functions](#session-management-functions)
3. [Lead Database Operations](#lead-database-operations)
4. [Call Lifecycle Functions](#call-lifecycle-functions)
5. [Retry & Scheduling Functions](#retry--scheduling-functions)
6. [Webhook Handler Functions](#webhook-handler-functions)
7. [API Route Functions](#api-route-functions)
8. [Age-Based Cadence Functions](#age-based-cadence-functions)
9. [Facility Management Functions](#facility-management-functions)
10. [Utility & Helper Functions](#utility--helper-functions)

---

## AutoDialerService Core Functions

**File:** `app/services/auto_dialer_service.py`

### `__init__(self, rep_id: int, rep_name: Optional[str])`

**Purpose:** Initialize a new AutoDialerService instance for a specific rep.

**Parameters:**
- `rep_id`: Unique identifier for the sales rep
- `rep_name`: Display name for the rep (optional)

**Key Operations:**
1. Initialize state objects (`_state`, `_config`)
2. Set up data structures:
   - `_lead_queue`: deque for in-memory leads
   - `_active_calls`: dict tracking active Twilio calls
   - `_call_history`: list of completed calls
   - `_blocked_numbers`: dict of DNC phone numbers
   - `_facility_assignments`: dict mapping facilities to reps
3. Load facility assignments from database
4. Load blocked numbers from database
5. Initialize Twilio client (lazy)

---

### `async start(self, config: Optional[DialerConfig]) -> DialerState`

**Purpose:** Start the auto-dialer for this rep's session.

**Flow:**
```
1. Update config if provided
2. Call _cleanup_stuck_leads() to recover any leads stuck in 'calling'/'queued' status
3. Check if already running (return early if so)
4. Reload facility assignments from database
5. Verify rep has at least one facility assigned (raise ValueError if not)
6. Set state to RUNNING, rep_available=True
7. Persist session to database (RepDialerSessionDB)
8. Create asyncio task for _dialing_loop()
9. Return current state
```

**Raises:** `ValueError` if rep has no facilities assigned

---

### `async stop(self) -> DialerState`

**Purpose:** Stop the auto-dialer gracefully.

**Flow:**
```
1. Set status to STOPPED
2. Cancel the dialing task if running
3. Update persisted session in database
4. Close database session
5. Return current state
```

---

### `async pause(self) -> DialerState`

**Purpose:** Pause dialing (keeps session alive but stops placing calls).

**Flow:**
```
1. Set _state.is_paused = True
2. Update persisted session
3. Return state
```

---

### `async resume(self) -> DialerState`

**Purpose:** Resume dialing after pause.

**Flow:**
```
1. Set _state.is_paused = False
2. If dialing task died, restart it
3. Update persisted session
4. Return state
```

---

### `async _dialing_loop(self)`

**Purpose:** Main dialing loop - runs continuously while dialer is active.

**Flow (infinite loop):**
```
1. Check if stopped/paused → sleep and continue
2. Check rep availability → if not available, wait
3. Check if awaiting decision → if yes, wait for rep to claim/keep
4. Check active call limit (1 per rep) → if at limit, wait
5. Get next lead from database (get_next_leads_from_db)
6. If no lead available → log and sleep 5s
7. Place call to lead (_place_call)
8. If call placed successfully:
   - Store call record in _active_calls
   - Update _last_called_lead_id (for round-robin)
   - Schedule timeout handler
9. Sleep inter-call delay (default 2s)
10. Continue loop
```

**Sleep Intervals:**
- Paused: 1s
- No leads: 5s
- Between calls: 2s
- Waiting for rep: 0.5s

---

### `async _place_call(self, lead: DialerLead) -> Optional[DialerCall]`

**Purpose:** Place an outbound call via Twilio to a lead.

**Flow:**
```
1. Get transfer number from lead's facility or config
2. Select from_number using local presence matching (_select_from_number)
3. Build Twilio webhook URLs (intro, status)
4. Get Twilio client
5. Call client.calls.create() with:
   - to: lead.phone_number
   - from_: selected_from_number
   - url: intro webhook (for iPhone screening bypass)
   - status_callback: status webhook
   - machine_detection: 'DetectMessageEnd' (AMD enabled)
   - machine_detection_timeout: 10s
   - machine_detection_speech_threshold: 3000ms
6. Create DialerCall record with:
   - call_sid, lead_id, from/to numbers
   - facility info, form responses, campaign data
   - agent tracking (agent_id, agent_name, retry_step)
7. Store in _active_calls and _lead_lookup
8. Increment lead.attempts
9. Update database (increment_attempts=True, dialer_status='calling')
10. Schedule timeout handler (20s)
11. Update stats (last_call_at)
12. Return DialerCall
```

**Error Handling:**
- Twilio errors logged, lead not marked as failed (will retry)
- Returns None on failure

---

### `_select_from_number(self, lead: DialerLead) -> str`

**Purpose:** Select the best caller ID for a lead based on HIPAA compliance and local presence.

**Priority Order:**
```
1. Test call override (lead._test_from_phone) - for testing
2. HIPAA-compliant number (always use if configured)
3. Exact area code match from area_code_numbers mapping
4. Area code match from from_numbers pool
5. Same-state fallback (any number from same state)
6. Default from_number
```

**Local Presence Logic:**
```python
# Extract lead's area code from phone number
lead_phone = "+15551234567"  # → area_code = "555"

# Check area_code_numbers mapping
area_code_numbers = {"954": "+19543028437", "707": "+17077026936"}
# If "555" in mapping → use that number

# Otherwise check state mapping
AREA_CODE_TO_STATE = {"954": "FL", "707": "CA"}
# Find any number from same state
```

---

### `async set_rep_available(self, available: bool)`

**Purpose:** Set whether rep is available to receive transferred calls.

**Effects:**
- `available=True`: Dialer will place calls and transfer to rep
- `available=False`: Dialer pauses placing new calls

---

### `set_awaiting_decision(self, lead_id: str)`

**Purpose:** Mark that dialer is waiting for rep to make claim/keep decision.

**Effects:**
- Sets `_awaiting_decision = True`
- Sets `_pending_decision_lead_id = lead_id`
- Dialer loop will not place new calls until decision is made

---

### `clear_pending_decision(self)`

**Purpose:** Clear the awaiting decision state (called after rep clicks Claim or Keep).

**Effects:**
- Sets `_awaiting_decision = False`
- Sets `_pending_decision_lead_id = None`
- Dialer loop resumes placing calls

---

### `is_awaiting_decision(self) -> bool`

**Returns:** True if waiting for rep decision on a connected call.

---

### `get_pending_decision_lead_id(self) -> Optional[str]`

**Returns:** The lead_id waiting for decision, or None.

---

## Session Management Functions

### `RepDialerSessionManager` (Singleton)

**File:** `app/services/auto_dialer_service.py`

#### `@classmethod get_instance() -> RepDialerSessionManager`

**Purpose:** Get the singleton session manager instance (async).

#### `@classmethod get_instance_sync() -> RepDialerSessionManager`

**Purpose:** Get the singleton session manager instance (sync - for FastAPI DI).

#### `async get_session(rep_id: int, rep_name: str) -> AutoDialerService`

**Purpose:** Get or create a dialer session for a specific rep.

**Flow:**
```
1. Check if rep_id in _sessions dict
2. If not, create new AutoDialerService(rep_id, rep_name)
3. Store in _sessions dict
4. Return session
```

#### `get_session_sync(rep_id: int, rep_name: str) -> AutoDialerService`

**Purpose:** Synchronous version for FastAPI dependency injection.

#### `find_session_by_call_sid(call_sid: str) -> Optional[AutoDialerService]`

**Purpose:** Find which rep's session owns a specific Twilio call.

**Used By:** Twilio webhooks to route events to correct session.

**Flow:**
```
1. Search all sessions' _active_calls for call_sid
2. If found, return that session
3. Also search _call_history (race condition fix)
4. Return None if not found
```

#### `get_all_sessions_status() -> List[dict]`

**Purpose:** Get status snapshots of all sessions for admin dashboard.

**Returns:** List of `{rep_id, status, is_available, active_calls, ...}`

---

### Module-Level Functions

#### `get_rep_dialer_session(rep_id, rep_name) -> AutoDialerService`

**Purpose:** Convenience async function to get a rep's session.

#### `get_rep_dialer_session_sync(rep_id, rep_name) -> AutoDialerService`

**Purpose:** Convenience sync function for FastAPI routes.

#### `get_service_for_call(call_sid) -> Optional[AutoDialerService]`

**Purpose:** Find service that owns a call (used by webhooks).

---

## Lead Database Operations

**File:** `app/services/auto_dialer_service.py`

### `get_next_leads_from_db(self, count: int = 1) -> List[DialerLead]`

**Purpose:** Get leads for calling based on rep's selected age group.

**Query Filters:**
```sql
-- Must be callable status
(dialer_status IN ('new', 'retry')
 OR (dialer_status = 'scheduled' AND next_retry_at <= NOW()))

-- Must be ready to call
(attempts = 0 OR next_retry_at IS NULL OR next_retry_at <= NOW())

-- Must not have exhausted attempts for age group
(attempts < max_attempts_for_age OR attempts IS NULL)

-- Must still be in dialer
keep_in_dialer = TRUE

-- Age group filter (if not 'all')
created_at BETWEEN min_age_boundary AND max_age_boundary

-- Rep's assigned facilities only
facility_name IN (rep's assigned facilities)

-- Rep assignment filter
(assigned_rep_id = rep_id OR assigned_rep_id IS NULL)
```

**Ordering:**
```sql
ORDER BY
  -- Assigned leads first
  CASE WHEN assigned_rep_id = rep_id THEN 0 ELSE 1 END,
  -- Immediate retries first (next_retry_at in past)
  COALESCE(next_retry_at, NOW() + 1 day) ASC,
  -- Then newest first
  created_at DESC
```

**Row Locking:** `FOR UPDATE SKIP LOCKED` (prevents race conditions)

**Post-Query Filtering:**
1. Skip blocked phone numbers (in-memory DNC check)
2. Skip leads outside calling hours (timezone check)
3. Skip last-called lead (round-robin prevention)

**Status Update:**
- Only leads actually returned are marked `dialer_status='queued'`

---

### `get_next_lead_from_db(self) -> Optional[DialerLead]`

**Purpose:** Legacy function - gets single next lead (used by `get_next_lead()`).

**Similar to `get_next_leads_from_db(1)` but with slightly different logic.**

---

### `_convert_db_lead_to_dialer_lead(self, db_lead: PowerDialerLead) -> DialerLead`

**Purpose:** Convert SQLAlchemy model to Pydantic schema.

**Mappings:**
```python
# Status mapping
'new'/'queued' → LeadStatus.PENDING
'calling' → LeadStatus.IN_PROGRESS
'connected'/'contacted' → LeadStatus.CONTACTED
'do_not_call'/'invalid' → LeadStatus.BLOCKED

# Extract area code
"+15551234567" → area_code="555"

# Calculate age group info
lead_age_hours = (now - created_at).total_seconds() / 3600
age_group = get_age_group_for_lead(lead_age_hours)  # 'new', 'recent', 'older', 'stale'
retry_step = _get_retry_step_description(lead_age_hours, attempts)
```

---

### `_update_lead_status_in_db(self, lead_id: str, dialer_status: str) -> bool`

**Purpose:** Simple status update in database.

**Parameters:**
- `lead_id`: Database ID (converted to int)
- `dialer_status`: One of: new, queued, calling, connected, contacted, do_not_call, qualified, not_interested, invalid, duplicate

---

### `_update_lead_in_db(self, lead_id, ...)`

**Purpose:** Comprehensive lead update with multiple fields.

**Parameters:**
```python
lead_id: str
dialer_status: Optional[str] = None
outcome: Optional[str] = None  # 'no-answer', 'busy', 'answered', 'failed'
increment_attempts: bool = False
next_retry_at: Optional[datetime] = None
blocked: bool = False
blocked_reason: Optional[str] = None
```

---

### `_claim_lead_atomically(self, lead_id: str) -> bool`

**Purpose:** Atomically claim a lead for calling (prevents race conditions).

**SQL:**
```sql
UPDATE power_dialer_leads
SET dialer_status = 'calling', updated_at = NOW()
WHERE id = :lead_id
  AND dialer_status IN ('new', 'retry', 'queued', 'scheduled')
```

**Returns:** True if claim successful (rowcount=1), False if already claimed.

---

## Call Lifecycle Functions

### `handle_call_answered(self, call_sid: str, play_intro: bool = False) -> VoiceResponse`

**Purpose:** Handle when a human answers the call. Generate transfer TwiML.

**Flow:**
```
1. Find call record in _active_calls (or _call_history for race condition)
2. Get rep's transfer number
3. Build dynamic facility message: "This is {facility_name}. Please hold..."
4. Generate TwiML:
   <Response>
     <Say>"This is Forward Recovery. Please hold..."</Say>
     <Pause length="1"/>
     <Dial timeout="30" action="/webhook/dial-status">
       <Number>rep_phone_number</Number>
     </Dial>
   </Response>
5. Mark call as was_transferred=True
6. Increment transferred_today
7. Set rep_available=False (rep will be on this call)
8. Call set_awaiting_decision(lead_id)
9. Broadcast call_transferred event via WebSocket
10. Return TwiML
```

---

### `async handle_call_status(self, call_sid: str, status: str, duration: Optional[int])`

**Purpose:** Handle Twilio status webhook updates.

**Status Handling:**

| Status | Action |
|--------|--------|
| `in-progress` | Mark call as ANSWERED, wait for AMD result |
| `completed` | Mark call complete, check if contacted (duration >= 50s + transferred), move to history, set rep_available=True |
| `no-answer` / `canceled` | Detect iPhone screening (answered but hung up < 15s), schedule retry, set rep_available=True |
| `busy` | Schedule retry, set rep_available=True |
| `failed` | Mark lead as invalid, set rep_available=True |

**iPhone Screening Detection:**
```python
if status == "canceled" and call.status == ANSWERED and duration < 15:
    # iPhone screening detected - schedule immediate retry
    lead.last_outcome = CallOutcome.SCREENING
    self._schedule_retry(lead)
```

**DNC Auto-Add:**
```python
if call.was_transferred and duration >= 50 and self._config.auto_dnc_on_contact:
    lead.status = LeadStatus.CONTACTED
    self._blocked_numbers[lead.phone_number] = "contacted"
```

---

### `async _handle_ring_timeout(self, call_sid: str, lead: DialerLead, timeout_seconds: int)`

**Purpose:** Cancel calls that ring too long (prevents voicemail).

**Flow:**
```
1. Wait timeout_seconds (default 20s)
2. Check if call still in _active_calls
3. Fetch current status from Twilio API
4. If still 'ringing'/'queued'/'initiated':
   - Cancel via Twilio API
   - Add to _timeout_handled_calls set (prevent double processing)
   - Clean up call state
   - Schedule retry for lead
   - Set rep_available=True
```

---

### `get_queue_wait_twiml(self) -> VoiceResponse`

**Purpose:** Generate TwiML for caller waiting in Twilio queue.

**Output:**
```xml
<Response>
  <Say>"Thank you for holding..."</Say>
  <Play>hold_music_url</Play>
</Response>
```

---

### `dequeue_call(self) -> VoiceResponse`

**Purpose:** Generate TwiML for rep to connect to queued caller.

**Output:**
```xml
<Response>
  <Dial>
    <Queue>dialer_queue</Queue>
  </Dial>
</Response>
```

---

## Retry & Scheduling Functions

### `_schedule_retry(self, lead: DialerLead)`

**Purpose:** Schedule next retry based on lead's current age and attempt count.

**Flow:**
```
1. Calculate lead age in hours
2. Get age group (new/recent/older/stale)
3. Get max_attempts for this age group
4. Check if exhausted:
   - If attempts >= max_attempts → mark as 'not_interested', return
5. Get retry cadence for age group
6. Calculate delay based on attempt index:
   - attempt_index = min(attempts - 1, len(cadence) - 1)
   - delay_minutes = cadence[attempt_index]
7. Add jitter (0-30 seconds random)
8. Set next_retry_at = now + delay + jitter
9. Update database: dialer_status='scheduled', next_retry_at=time
10. Add to _scheduled_leads list (legacy)
```

**Example (New Lead, 0-24h):**
```
Attempt 1 → Initial call
Attempt 2 → 2 min delay
Attempt 3 → 15 min delay
Attempt 4 → 30 min delay
Attempt 5 → 60 min delay
Attempt 6 → 240 min delay (4h)
Attempt 7 → 1440 min delay (24h)
```

---

### `_get_age_group_for_lead(self, age_hours: float) -> str`

**Purpose:** Determine age group based on lead age.

**Groups:**
| Age Range | Group |
|-----------|-------|
| 0-24 hours | `new` |
| 24-72 hours | `recent` |
| 72-168 hours | `older` |
| 168+ hours | `stale` |

---

### `_get_max_attempts_for_age(self, age_hours: float) -> int`

**Purpose:** Get max attempts allowed for lead's age group.

| Group | Max Attempts |
|-------|-------------|
| new | 7 |
| recent | 3 |
| older | 3 |
| stale | 2 |

---

### `_get_retry_cadence_for_age(self, age_hours: float) -> List[int]`

**Purpose:** Get retry delay schedule (in minutes) for age group.

| Group | Cadence (minutes) |
|-------|-------------------|
| new | [2, 15, 30, 60, 240, 1440] |
| recent | [180, 240] |
| older | [180, 240] |
| stale | [360] (randomized 3-12h) |

---

### `_get_retry_step_description(self, lead_age_hours, attempts) -> str`

**Purpose:** Get human-readable description of current retry step.

**Examples:**
- "Ready: Not yet called"
- "Next: IMMEDIATE callback (0 min)"
- "Next: +15 minutes"
- "Next: +4 hours"
- "Exhausted: 7 attempts completed"

---

### `get_scheduled_leads(self) -> List[DialerLead]`

**Purpose:** Get all leads scheduled for retry (in-memory list).

---

## Webhook Handler Functions

**File:** `app/routes/auto_dialer_api.py`

### `POST /webhook/intro`

**Purpose:** Play intro message before AMD (iPhone screening bypass).

**Request:**
```
CallSid: CA1234...
```

**Response TwiML:**
```xml
<Response>
  <Say voice="Polly.Joanna">
    "This is {facility_name}. We're calling about your recent Facebook submission."
  </Say>
  <Pause length="1"/>
  <Gather input="speech dtmf" timeout="2" action="/webhook/gather-response">
    <Say>"If interested, press 1 or say yes."</Say>
  </Gather>
  <Redirect>/webhook/answered?intro_played=true</Redirect>
</Response>
```

---

### `POST /webhook/gather-response`

**Purpose:** Handle human response to intro gather.

**Request:**
```
CallSid: CA1234...
Digits: "1"
SpeechResult: "yes"
```

**Logic:**
```python
if Digits == "1" or "yes" in SpeechResult.lower():
    # Human confirmed → skip AMD, transfer immediately
    return service.handle_call_answered(CallSid)
else:
    # No clear response → redirect to AMD
    return Redirect("/webhook/answered?intro_played=true")
```

---

### `POST /webhook/answered`

**Purpose:** Handle AMD result and transfer to rep.

**Request:**
```
CallSid: CA1234...
AnsweredBy: human | machine_start | machine_end_beep | ...
intro_played: "true"
```

**Logic:**
```python
machine_detected = AnsweredBy in ["machine_start", "machine_end_beep", "machine_end_silence", "fax"]

if machine_detected:
    # Voicemail → hang up, schedule retry
    service.clear_pending_decision()
    await service.handle_call_status(CallSid, "no-answer", 0)
    return <Hangup/>
else:
    # Human → transfer
    return service.handle_call_answered(CallSid)
```

---

### `POST /webhook/status`

**Purpose:** Handle Twilio call status updates.

**Request:**
```
CallSid: CA1234...
CallStatus: initiated | ringing | in-progress | completed | busy | no-answer | failed
CallDuration: "45"
```

**Delegates to:** `service.handle_call_status(CallSid, CallStatus, duration)`

---

### `POST /webhook/dial-status`

**Purpose:** Handle dial (transfer to rep) completion status.

**Request:**
```
CallSid: CA1234...  (original call to lead)
DialCallStatus: completed | no-answer | busy | canceled | failed
DialCallSid: CA5678...  (dial leg to rep)
DialCallDuration: "120"
```

**Logic:**
```python
if DialCallStatus == "completed" and duration > 0:
    # Rep actually answered and talked to lead
    call_record.rep_connected = True
    call_record.rep_connected_at = now
else:
    # Rep never connected (iPhone screening, no answer, etc.)
    call_record.rep_connected = False
    service.clear_pending_decision()
    service._schedule_retry(lead)  # Retry the lead
```

---

### `POST /webhook/queue-wait`

**Purpose:** TwiML for caller waiting in queue.

**Response:**
```xml
<Response>
  <Say>"Please hold while we connect you."</Say>
  <Play>hold_music.mp3</Play>
</Response>
```

---

### `POST /webhook/inbound`

**Purpose:** Handle inbound calls to Twilio numbers.

**Flow:**
```
1. Log inbound call (From, To, CallSid)
2. Play message: "Thank you for calling back..."
3. Dial rep phone number
4. Return TwiML
```

---

### `POST /webhook/inbound-status`

**Purpose:** Handle inbound call dial completion.

**If rep doesn't answer:** Play voicemail message and record.

---

### `POST /dequeue`

**Purpose:** TwiML for rep to connect to queued caller.

**Response:**
```xml
<Response>
  <Dial>
    <Queue>dialer_queue</Queue>
  </Dial>
</Response>
```

---

## API Route Functions

**File:** `app/routes/auto_dialer_api.py`

### Per-Rep Session Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/my/start` | POST | Start dialer for current rep |
| `/my/stop` | POST | Stop dialer |
| `/my/pause` | POST | Pause/resume dialer |
| `/my/available` | POST | Set rep availability |
| `/my/status` | GET | Get dialer state |
| `/my/config` | GET/PUT | Get/update dialer config |
| `/my/queue` | GET/POST | Get lead queue / Add leads |
| `/my/calls` | GET | Get call history |
| `/my/test-call` | POST | Make single test call |
| `/my/block` | POST | Block lead (DNC) |
| `/my/blocked` | GET | Get blocked numbers |
| `/my/reset-lead` | POST | Reset lead attempts |
| `/my/age-group` | GET/POST | Get/set age group selection |
| `/my/age-group-stats` | GET | Get lead counts by age |
| `/my/lead-decision` | POST | Submit claim/keep decision |
| `/my/pending-decision` | GET | Check for pending decision |
| `/my/leads` | GET | Get assigned leads |
| `/my/facilities` | GET | Get rep's facilities |
| `/my/stats` | GET | Get dialer statistics |
| `/my/debug` | GET | Get debug info |

---

### Admin Endpoints (rep_admin role required)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/admin/reps/status` | GET | All reps dashboard |
| `/admin/leads/assign` | POST | Assign leads to rep |
| `/admin/leads/unassign` | POST | Unassign leads |
| `/admin/leads/unassigned` | GET | Unassigned leads summary |
| `/admin/leads/by-rep/{rep_id}` | GET | Rep's lead summary |

---

### Facility Management Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/facilities/all` | GET | List all facilities |
| `/facilities/create` | POST | Create facility |
| `/facilities/{id}` | PUT | Update facility |
| `/facilities/{id}/assign-reps` | POST | Assign reps to facility |
| `/facilities/{id}/reps` | GET | Get facility's reps |
| `/facilities/{id}/reps/{rep_id}` | DELETE | Remove rep from facility |

---

### Key Route Function Details

#### `POST /my/lead-decision`

**Purpose:** Submit claim or keep_in_dialer decision after connected call.

**Request:**
```json
{
  "lead_id": "123",
  "decision": "claim" | "keep_in_dialer"
}
```

**Logic (Claim):**
```python
lead.claimed_at = now
lead.claimed_by_rep_id = current_user.id
lead.keep_in_dialer = False
lead.dialer_status = 'claimed'
lead.blocked_at = now
lead.blocked_reason = 'claimed'
service.clear_pending_decision()
service._state.rep_available = True
```

**Logic (Keep in Dialer):**
```python
lead.keep_in_dialer = True
lead.last_connected_rep_id = current_user.id
lead.dialer_status = 'scheduled'
lead.dial_attempts += 1
service.clear_pending_decision()
service._state.rep_available = True
service._schedule_retry(lead)  # Schedule next call
```

---

#### `GET /my/age-group-stats`

**Purpose:** Get lead counts per age group for rep's facilities.

**Response:**
```json
{
  "stats": {
    "new": 15,
    "recent": 8,
    "older": 12,
    "stale": 45,
    "all": 80
  },
  "total": 80
}
```

**Query Logic:**
```sql
-- For each age group, count leads in rep's facilities
SELECT COUNT(*) FROM power_dialer_leads
WHERE facility_name IN (rep's facilities)
  AND keep_in_dialer = TRUE
  AND created_at BETWEEN age_min_boundary AND age_max_boundary
```

---

## Age-Based Cadence Functions

**File:** `app/config/agent_cadences.py`

### Configuration

```python
AGE_GROUP_CONFIGS = {
    "new": {
        "age_min_hours": 0,
        "age_max_hours": 24,
        "max_attempts": 7,
        "cadence_minutes": [2, 15, 30, 60, 240, 1440],
        "description": "Fresh leads (0-24h) - aggressive same-day calling"
    },
    "recent": {
        "age_min_hours": 24,
        "age_max_hours": 72,
        "max_attempts": 3,
        "cadence_minutes": [180, 240],
        "description": "Recent leads (1-3 days) - moderate follow-up"
    },
    "older": {
        "age_min_hours": 72,
        "age_max_hours": 168,
        "max_attempts": 3,
        "cadence_minutes": [180, 240],
        "description": "Older leads (3-7 days) - moderate follow-up"
    },
    "stale": {
        "age_min_hours": 168,
        "age_max_hours": float('inf'),
        "max_attempts": 2,
        "cadence_minutes": [360],  # Randomized in practice
        "description": "Stale leads (7+ days) - minimal calling"
    }
}

VALID_AGE_GROUPS = ['all', 'new', 'recent', 'older', 'stale']
```

### Functions

#### `get_age_group_for_lead(lead_age_hours: float) -> str`

**Returns:** Age group name based on lead age.

#### `get_max_attempts_for_age_group(age_group: str) -> int`

**Returns:** Maximum call attempts allowed for age group.

#### `get_retry_cadence_for_age_group(age_group: str) -> List[int]`

**Returns:** List of retry delays in minutes.

---

## Facility Management Functions

### `_load_facility_assignments_from_db(self)`

**Purpose:** Load all facility-rep assignments from database into memory.

**Query:**
```sql
SELECT * FROM facility_rep_assignments WHERE is_active = TRUE
```

**Stores in:** `_facility_assignments: Dict[str, List[FacilityRepAssignment]]`

---

### `_load_blocked_numbers_from_db(self)`

**Purpose:** Load all blocked/DNC phone numbers from database.

**Query:**
```sql
SELECT * FROM power_dialer_leads
WHERE blocked_at IS NOT NULL
   OR dialer_status IN ('do_not_call', 'contacted')
```

**Stores in:** `_blocked_numbers: Dict[str, str]` (phone → reason)

---

### `get_all_facilities(self) -> List[Facility]`

**Purpose:** Get all facilities with lead counts and assigned reps.

**Query:**
```sql
SELECT facility_name, COUNT(*), MAX(facility_transfer_number)
FROM power_dialer_leads
WHERE facility_name IS NOT NULL
GROUP BY facility_name
```

---

### `assign_rep_to_facility(self, facility_name, rep_id, rep_name) -> bool`

**Purpose:** Assign a rep to handle leads from a facility.

**Flow:**
```
1. Check if assignment exists
2. If exists and inactive → reactivate
3. If not exists → create new FacilityRepAssignmentDB
4. Reload _facility_assignments cache
```

---

### `remove_rep_from_facility(self, facility_name, rep_id) -> bool`

**Purpose:** Remove rep from facility (soft delete).

**Flow:**
```
1. Delete from FacilityRepAssignmentDB
2. Reload _facility_assignments cache
```

---

### `get_facilities_for_rep(self, rep_id: int) -> List[str]`

**Purpose:** Get list of facility names assigned to a rep.

**Used By:** `get_next_leads_from_db()` to filter leads by facility.

---

## Utility & Helper Functions

### `block_lead(self, lead_id: str, reason: str) -> bool`

**Purpose:** Add lead to DNC list.

**Flow:**
```
1. Find lead (in memory or database)
2. Mark as LeadStatus.BLOCKED
3. Add to _blocked_numbers dict
4. Update database status to 'do_not_call'
```

---

### `unblock_lead(self, phone_number: str) -> bool`

**Purpose:** Remove phone from DNC list.

**Flow:**
```
1. Remove from _blocked_numbers dict
2. Update database status to 'new'
```

---

### `reset_lead(self, lead_id: int) -> bool`

**Purpose:** Reset lead's attempts and scheduling.

**Database Update:**
```python
lead.attempts = 0
lead.next_retry_at = None
lead.dialer_status = 'new'
lead.last_outcome = None
```

---

### `_cleanup_stuck_leads(self) -> int`

**Purpose:** Reset leads stuck in 'calling'/'queued' status.

**Called:** At dialer start to recover from crashes.

**Query:**
```sql
-- Stuck in 'calling' > 5 minutes
UPDATE power_dialer_leads SET dialer_status = 'new'
WHERE dialer_status = 'calling' AND updated_at < NOW() - 5 minutes

-- Stuck in 'scheduled' past retry time
WHERE dialer_status = 'scheduled' AND next_retry_at <= NOW()

-- Stuck in 'queued' > 5 minutes
WHERE dialer_status = 'queued' AND updated_at < NOW() - 5 minutes
```

---

### `get_calling_hours_info(state: str) -> dict`

**Purpose:** Check if current time is within calling hours for a state.

**Returns:**
```python
{
    "can_call": True,
    "reason": "Within calling hours",
    "local_hour": 14,
    "timezone": "ET"
}
```

**Calling Hours:** 10 AM - 6 PM local time

**Timezone Mapping:**
```python
STATE_TO_TIMEZONE = {"FL": "ET", "CA": "PT", "TX": "CT", ...}
TIMEZONE_OFFSET_FROM_ET = {"ET": 0, "CT": -1, "MT": -2, "PT": -3}
```

---

### `_append_to_call_history(self, call: DialerCall)`

**Purpose:** Add call to history with size limiting.

**Max Size:** 1000 calls (trims 10% when exceeded)

---

### `get_recent_calls(self, limit: int = 50) -> List[DialerCall]`

**Purpose:** Get recent call history including active calls.

---

### `get_stats(self) -> Dict[str, Any]`

**Purpose:** Get dialer statistics.

**Returns:**
```python
{
    "status": "running",
    "is_paused": False,
    "active_calls": 1,
    "queued_leads": 45,
    "completed_today": 87,
    "transferred_today": 23,
    "no_answers_today": 64,
    "started_at": "2026-01-20T09:00:00Z",
    "last_call_at": "2026-01-20T15:45:00Z"
}
```

---

### `reset_daily_stats(self)`

**Purpose:** Reset daily counters (call at midnight).

---

### `make_test_call(self, to_phone, from_phone, message, transfer_to) -> DialerCall`

**Purpose:** Make a single test call (not from queue).

**Flow:**
```
1. Create temporary DialerLead with test data
2. Set lead._test_from_phone if custom from number
3. Set lead._retry_transfer_to if custom transfer number
4. Call _place_call(lead)
5. Return DialerCall record
```

---

### `_generate_elevenlabs_audio(self, text, voice_id) -> Optional[bytes]`

**Purpose:** Generate TTS audio using ElevenLabs API.

**Caching:** MD5 hash of voice_id + text → audio bytes

---

### `get_cached_audio(self, text, voice_id) -> Optional[bytes]`

**Purpose:** Get or generate cached audio for a message.

---

### `_db_session_scope(self)` (context manager)

**Purpose:** Provide database session with automatic cleanup.

**Usage:**
```python
with self._db_session_scope() as session:
    # do database operations
    # auto-commits on success, rollback on exception
```

---

*Documentation generated: 2026-01-20*
