# Live Call Coach — Complete Issues Report

> Full audit of `app/routes/live_coach_api.py` (1,645 lines) and
> `Front_End_UI/clearpath-ui/src/pages/LiveCallCoach.tsx` (957 lines).
> All line numbers reference those files unless noted.

---

## Severity Legend

| Symbol | Meaning |
|---|---|
| 🔴 Critical | Breaks core functionality or is a data/security risk |
| 🟠 High | Significant degradation under normal conditions |
| 🟡 Medium | Edge-case failures or cost/reliability risk |
| 🟢 Low | Minor, cosmetic, or latent issues |

---

## Table of Contents

1. [Security Issues](#1-security-issues)
2. [Critical Runtime Bugs](#2-critical-runtime-bugs)
3. [Data Privacy](#3-data-privacy)
4. [Rep Routing Accuracy](#4-rep-routing-accuracy)
5. [Speaker Diarization Accuracy](#5-speaker-diarization-accuracy)
6. [Coaching Quality](#6-coaching-quality)
7. [Reliability & Resilience](#7-reliability--resilience)
8. [Performance & Cost](#8-performance--cost)
9. [Frontend Bugs](#9-frontend-bugs)
10. [Deployment & Infrastructure](#10-deployment--infrastructure)
11. [Minor / Latent Issues](#11-minor--latent-issues)
12. [Fix Priority Matrix](#12-fix-priority-matrix)

---

## 1. Security Issues

### 🔴 1.1 — JWT Token Exposed in nginx Access Logs

**File:** `live_coach_api.py:614`, `LiveCallCoach.tsx:407`

The WebSocket URL includes the JWT token as a query parameter:

```
wss://api.clarionlabs.ai/live-coach/ws?token=eyJhbGciOiJIUzI1NiJ9...
```

nginx logs the full URL by default. Every rep's 7-day JWT is written to nginx access logs in plaintext. Anyone with ECS log access (CloudWatch Logs) can extract valid tokens and impersonate any rep.

**Fix:** Pass the token in the first WebSocket message after connection (e.g. an `auth` frame), or use a short-lived one-time token exchanged over HTTPS before the upgrade.

---

### 🟠 1.2 — `/debug` and `/status` Endpoints Are Not Rate-Limited

**File:** `live_coach_api.py:1423, 1468`

Both endpoints accept any valid JWT and return the full internal state of the system — active reps, call IDs, caller phone numbers, lead names:

```python
@router.get("/debug")
async def live_coach_debug(token: str = Query(...)):
    if not _get_user_id_from_token(token):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return {
        "connected_reps": ...,
        "agent_to_rep": ...,
        "active_calls": { ..., "caller_number": ..., "lead_name": ... }
    }
```

Any authenticated user — including SaaS clients — can poll this endpoint continuously. There is no superuser or admin-role check, no rate limiting, and no scrubbing of PII before returning.

**Fix:** Require `is_superuser=True` or `role="clearpath_employee"`. Scrub `caller_number` and `lead_name` from the response.

---

### 🟠 1.3 — CTM Credentials in Module-Level Constant at Import Time

**File:** `live_coach_api.py:480`

```python
_CTM_AUTH = settings.CTM_BASIC_AUTH_TOKEN
_CTM_ACCOUNT_ID = settings.CTM_ACCOUNT_ID
```

These are evaluated once at module import. If credentials are rotated in Secrets Manager and the ECS task is not restarted, the module continues using the old (now invalid) credentials silently. Failed API calls return 401 errors that are swallowed in generic `except Exception` blocks.

---

## 2. Critical Runtime Bugs

### 🔴 2.1 — `_lookup_lead()` Blocks the Entire Event Loop

**File:** `live_coach_api.py:976, 831, 910, 1349`

`_lookup_lead()` opens a synchronous `SessionLocal()` and queries PostgreSQL using the blocking SQLAlchemy ORM. It is called directly from async contexts — the `webhook_call_start` route handler, both polling loops, and `_transcribe_and_coach_recording`:

```python
# line 976 — inside async route handler
lead_info = _lookup_lead(caller_number)   # ← blocks event loop
```

Each call holds the entire FastAPI event loop hostage for the DB round-trip (~2-20ms). During that time, no WebSocket reads, no other HTTP requests, no background task callbacks can execute. Under concurrent calls this compounds — three simultaneous call-starts each block for their own DB query serially.

The same codebase wraps other sync DB calls correctly:
```python
# line 566 — correct pattern used elsewhere
return await loop.run_in_executor(None, _get_user_email_blocking, user_id)
```

**Fix:** Wrap `_lookup_lead` the same way:
```python
lead_info = await loop.run_in_executor(None, _lookup_lead, caller_number)
```

---

### 🔴 2.2 — Duplicate `call_started` Can Wipe Live Transcript Mid-Call

**File:** `live_coach_api.py:972, 829, 864`

The webhook writes a stub entry to `_active_calls` with `rep_id=None`, then asynchronously resolves the rep (up to 7s delay). In that window, the poller fires on its 15s cycle:

```python
# poll path
if call_id not in seen_calls and call_id not in _active_calls:
    # ← stub IS in _active_calls, so this is skipped
elif call_id in _active_calls:
    _active_calls[call_id]["rep_id"] = rep_id   # ← rep assigned silently
```

After the poller assigns `rep_id`, the webhook's `_resolve_and_notify_call` also resolves the rep (via its own retries) and fires a second `call_started` event to the rep.

On the frontend, every `call_started` resets:
```tsx
// LiveCallCoach.tsx:499-509
setCoachingCards([])
setTranscript([])
setCallStartTime(new Date())
```

A second `call_started` arriving 5-10 seconds into a live call **clears the transcript and all coaching cards** already on screen. The rep loses everything said up to that point.

---

### 🔴 2.3 — `ctm_agent_id` Integer/String Type Mismatch — Webhook Routing Always Misses

**File:** `live_coach_api.py:510, 517, 639, 968, 1035, 1387`

`_lookup_ctm_agent_id_by_email()` returns the raw integer from the CTM JSON response:

```python
agent_id = u.get("id")    # int: 98765
return agent_id            # ← returns int
```

Stored as integer dict key:
```python
_agent_to_rep[ctm_agent_id] = user_id   # {98765: user_id}
```

Every webhook converts to string before lookup:
```python
ctm_agent_id = str(payload.get("agent_id", ...)).strip()   # "98765"
rep_id = _agent_to_rep.get(agent_id)   # lookup "98765" in {98765: ...} → None
```

**The in-memory fast path never resolves a rep.** Every call falls to the slow CTM API retry chain (1-9 second delay). This is why call routing feels delayed even when everything is configured correctly.

Redis is consistent (always stores as string) so cross-ECS routing via Redis works. Only the in-memory same-task path is broken.

**Fix:** One line: `_agent_to_rep[str(ctm_agent_id)] = user_id`

---

### 🔴 2.4 — `_ws_pubsub_task` Silently Dies — Rep Gets No Events for Rest of Session

**File:** `live_coach_api.py:107-140`

The Redis pub/sub task exits on any exception and is never restarted:

```python
except Exception as e:
    logger.warning(f"[LiveCoach] Pub/sub error for rep {user_id}: {e}")
# ← falls through to finally, task is done
```

If the Redis connection drops mid-call (brief network blip, Redis restart, ElastiCache failover), the pub/sub task exits. The rep's WebSocket stays connected and the browser shows a green "Connected" badge, but **zero events are delivered for the rest of the session** — no transcripts, no coaching cards, no call-end notification. The rep has no indication that coaching is dead.

**Fix:** Wrap the `async for` loop in a retry with backoff:
```python
while True:
    try:
        async for message in pubsub.listen():
            ...
    except asyncio.CancelledError:
        return
    except Exception:
        await asyncio.sleep(2)   # reconnect and retry
```

---

### 🟠 2.5 — `_get_redis()` Singleton Has TOCTOU Race Condition

**File:** `live_coach_api.py:54-65`

```python
def _get_redis():
    global _redis_client
    if _redis_client is not None:      # ← no lock
        return _redis_client
    ...
    _redis_client = client             # ← two tasks may both reach here
```

Multiple async tasks can pass the `is not None` check simultaneously (both see `None`), create two separate Redis connection pools, and the second one overwrites the first — permanently leaking the first pool's connections. Under load this silently exhausts the Redis connection limit.

---

### 🟠 2.6 — `_get_aioredis()` Opens a New TCP Connection Per Event

**File:** `live_coach_api.py:74-83, 86-104`

`_redis_publish()` calls `_get_aioredis()` on every invocation, which creates a new TCP connection, pings Redis, publishes one message, and closes the connection:

```python
async def _redis_publish(user_id, message):
    r = await _get_aioredis()    # new TCP connection every time
    if r:
        await r.publish(...)
        await r.aclose()         # closed immediately
```

During a live call with real-time transcription, this is called for every transcript delta (~2-5 per second), every coaching card, and every call state event — potentially 10+ times per second per active call. Redis default connection limit is 128. With multiple concurrent calls this exhausts the pool entirely, causing all subsequent publishes to fail silently.

**Fix:** Use a persistent async connection pool initialized at startup, not a per-call fresh connection.

---

## 3. Data Privacy

### 🔴 3.1 — Realtime Chunk Handler Broadcasts to ALL Reps When `rep_id` Unknown

**File:** `live_coach_api.py:1225-1229`

```python
async def _send(msg):
    if rep_id:
        await _redis_publish(rep_id, msg)
    else:
        await coach_manager.broadcast(msg)   # ← sends to every connected rep
```

When a real-time chunk arrives before the call is associated with a specific rep (race condition during call routing), the transcript and coaching card are broadcast to every rep connected to the system. In a multi-rep environment, Rep B receives Rep A's patient conversation — including the patient's name, phone number, insurance information, and what they're saying about their addiction or mental health situation.

This is a **HIPAA-relevant data exposure** for a behavioral health application.

**Fix:** Never broadcast patient transcript data. If `rep_id` is unknown, queue the event for up to 5s and discard if unresolved.

---

### 🟠 3.2 — Patient Phone Numbers and Names in Logs

**File:** `live_coach_api.py:969, 863, 938`

```python
logger.info(f"[LiveCoach] Call start: id={ctm_call_id} caller={caller_number} agent_id='{ctm_agent_id}'")
logger.info(f"[LiveCoach] Poll detected call {call_id} for rep {rep_id} (...)")
```

`caller_number` (patient phone number) and lead name appear in unmasked loguru log output which goes to CloudWatch. PII masking via `app.core.pii_masking` is imported but only used in the email path — not for phone numbers or caller info in these log lines.

---

## 4. Rep Routing Accuracy

### 🔴 4.1 — `rep_display_name` Never Stored on Fast Path

**File:** `live_coach_api.py:1010-1013, 1054`

The fast path for call routing (agent_id already in `_agent_to_rep` or Redis) calls `_notify` with empty `agent_name`:

```python
await _notify(webhook_agent_id, "", rep_id, 0)   # agent_name = ""
```

```python
async def _notify(agent_id, agent_name, rep_id, attempt):
    if agent_name:
        _active_calls[ctm_call_id]["rep_display_name"] = agent_name   # never runs
```

`rep_display_name` is only stored when the slow CTM API retry path runs. For all calls that route successfully on the fast path (the expected normal case), `rep_display_name` is absent from `_active_calls`. This directly causes post-call diarization failure (Issue 5.1).

---

### 🟠 4.2 — CTM Email ≠ Clarion Login Email Falls to Account-Wide Fallback Polling

**File:** `live_coach_api.py:484-523`

`_lookup_ctm_agent_id_by_email()` matches by exact email. If the rep's CTM account was created with a different address than their Clarion login (`jesse@clearpathtx.com` vs `jesse@clarionlabs.ai`), lookup returns `None` and the rep enters `_poll_all_active_calls()` — which assigns any unowned call on the account to them. In a multi-rep environment, one rep's fallback poller can claim another rep's call.

There is no mechanism to manually configure a CTM agent_id per Clarion user, and no UI feedback explains the underlying reason for the fallback.

---

### 🟡 4.3 — `agent_id` Absent at Call-Start Is Common, Not Edge Case

**File:** `live_coach_api.py:968`

CTM fires the call-start webhook before the call is assigned to an agent (phone still ringing). `agent_id` is typically empty for inbound calls. The slow-path retries at 1s, 4s, 7s — if CTM still hasn't assigned the call, routing fails and falls to the poller. By then 7-22s of live audio have already streamed to the Realtime session without a `rep_id` to attach coaching output to.

---

### 🟡 4.4 — `User.full_name` Never Used for Rep Identification

**File:** `live_coach_api.py:1315`, `sqlalchemy_models.py:33`

The `User` model has `full_name`, `first_name`, `last_name` columns (all encrypted). These are never read to establish the rep's name for diarization. The system relies entirely on CTM's `agent.name` from the postback payload — which may differ in formatting from the Clarion account name and is missing entirely in many flows.

---

## 5. Speaker Diarization Accuracy

> Applies to the **post-call CTM transcript path only**. Real-time OpenAI transcription assigns speaker by which microphone the audio came from — structurally correct and unaffected by these issues.

### 🔴 5.1 — `rep_name` Empty → Every Speaker Labeled "caller"

**File:** `live_coach_api.py:1315, 1322-1328`

```python
rep_name = (call_data.get("agent") or {}).get("name", "")
```

When `rep_name = ""` (caused by Issue 4.1 or CTM omitting the agent object):

```python
def _speaker_matches_rep(speaker_name, rep_display_name):
    if not speaker_name or not rep_display_name:
        return False    # ← always hits this when rep_name = ""
```

Then:
```python
if _speaker_matches_rep(speaker_name, rep_name):   # always False
    speaker = "agent"
elif speaker_name:                                  # always True
    speaker = "caller"                              # ← every line is "caller"
```

Claude receives an all-`PATIENT:` transcript. Post-call coaching is entirely wrong.

---

### 🟠 5.2 — First-Name Collision Misidentifies Callers as Rep

**File:** `live_coach_api.py:472-476`

```python
rep_first = r.split()[0] if r.split() else ""
if rep_first and s.startswith(rep_first):
    return True
return s in r or r in s
```

| Rep | CTM Speaker | Match? | Wrong? |
|---|---|---|---|
| `Maria Lopez` | `Maria Rodriguez` | ✅ startswith("maria") | ❌ caller labeled agent |
| `Chris Park` | `Christina Thomas` | ✅ startswith("chris") | ❌ caller labeled agent |
| `Ana Torres` | `Ana-Maria Gonzalez` | ✅ startswith("ana") | ❌ caller labeled agent |
| `Al Smith` | `Albert Johnson` | ✅ "al" in "albert" | ❌ caller labeled agent |

A misidentified caller segment becomes `REP: "I've been drinking every day for two years"`. Claude then generates coaching to respond to something the rep said themselves.

---

### 🟡 5.3 — CTM Diarization Returns "Speaker 1" / "Speaker 2" Before Identification Completes

**File:** `live_coach_api.py:1317-1328`

CTM's transcription pipeline diarizes speaker names in a second pass. If the postback fires before that pass completes, `outline[n]["speaker"]` may be `"Speaker 1"`, a phone number, or an empty string. `_speaker_matches_rep("speaker 1", "Jesse Peterson")` returns False → both speakers labeled "caller". There is no fallback heuristic (e.g. call direction: first speaker on an inbound call = caller).

---

### 🟡 5.4 — `"unknown"` Speaker Treated as Caller in Claude Context

**File:** `live_coach_api.py:1610`

```python
f"{'PATIENT' if s['speaker'] in ('caller', 'unknown') else 'REP'}: {s['text']}"
```

When CTM provides no speaker name for a segment, it is labeled `"unknown"` internally and then formatted as `PATIENT:` for Claude. If the rep spoke that turn, Claude attributes the rep's words to the patient and generates advice to respond to them.

---

### 🟡 5.5 — No Fallback Source for `rep_name`

**File:** `live_coach_api.py:1315`

The post-call diarization has exactly one source for the rep's name:
```python
rep_name = (call_data.get("agent") or {}).get("name", "")
```

No fallback to:
- `_active_calls[ctm_call_id].get("rep_display_name")` — set by slow-path routing
- `User.full_name` DB lookup using the resolved `rep_id`
- CTM API call using resolved `ctm_agent_id`

If the CTM postback omits the `agent` object, diarization fully fails regardless of what data is available elsewhere in the system.

---

## 6. Coaching Quality

### 🟠 6.1 — No Rate Limiting on Claude API Calls — Cost Explosion Risk

**File:** `live_coach_api.py:380, 1244, 1350`

`_generate_coaching()` is called after every single completed speech turn. With OpenAI's VAD set to 800ms silence, a fast conversation generates a turn every 1-3 seconds. A 20-minute call can produce 100+ Claude API calls at `claude-sonnet-4-6` pricing (~$3-15/call depending on context length). With multiple reps on simultaneous calls, costs multiply linearly with no ceiling.

There is no debouncing, cooldown period, minimum turn gap, or maximum coaching frequency setting.

---

### 🟡 6.2 — Coaching Generated with Wrong or Missing Context

**File:** `live_coach_api.py:1601-1626`

`_generate_coaching()` receives `transcript_segments` and `lead_info`. It does not receive:
- Rep's name or role
- Call direction (inbound vs outbound)
- Call duration so far
- Whether this is a test call
- Organization/facility context

All coaching is generated with the same behavioral-health-generic prompt regardless of which facility the rep works for, what the call type is, or what stage of the intake process they're in.

---

### 🟡 6.3 — Post-Call Coaching Fires Even After Rep Closes the Page

**File:** `live_coach_api.py:1266-1366`

`_transcribe_and_coach_recording` runs as a `create_task` and publishes to Redis. If the rep navigates away from `/live-coach` after the call ends, their WebSocket disconnects. The pub/sub task exits. The post-call coaching card is published to Redis but the subscriber is gone. The event is silently dropped — the rep never receives the post-call coaching summary they would see if they stayed on the page.

---

## 7. Reliability & Resilience

### 🟠 7.1 — Audio Leaks on WebSocket Reconnect — Double Audio Streams

**File:** `LiveCallCoach.tsx:427-437, 311-392`

When the WebSocket disconnects mid-call (network blip, ECS restart), `scheduleReconnect()` calls `connect()`. The frontend does NOT stop mic capture on disconnect:

```tsx
ws.onclose = () => {
    setWsConnected(false)
    wsRef.current = null
    scheduleReconnect()    // ← no stopMicCapture()
}
```

The `AudioWorklet` + `AudioContext` from the original call keep running. On reconnect, the server sends `call_started` again, and `startMicCapture(callId)` is called — creating a second audio pipeline. Two pipelines send audio simultaneously. `stopMicCapture()` at the top of `startMicCapture` stops the track but `AudioContext.close()` is async, so there's a window where both are active. Whisper receives doubled/overlapping audio, breaking transcription quality.

---

### 🟠 7.2 — Global In-Memory State Not Consistent Across ECS Tasks

**File:** `live_coach_api.py:207-216`

```python
_agent_to_rep: Dict[str, int] = {}
_active_calls: Dict[str, Dict[str, Any]] = {}
_active_realtime_sessions: Dict[str, "RealtimeSession"] = {}
_active_caller_sessions: Dict[str, "RealtimeSession"] = {}
```

These module-level dicts exist per-process. ECS runs 2 backend tasks. Key failure modes:
- A `call_end` webhook hitting Task B pops from Task B's `_active_calls`, but Task A still has the call in memory → transcript segments accumulate forever on Task A
- `_stop_realtime_session` on Task B cannot stop the OpenAI WS session living on Task A → OpenAI sessions leak until the next ECS deployment
- `seen_calls` in the polling loops is also per-process, so both tasks may independently detect the same new call and both fire `call_started`

---

### 🟠 7.3 — OpenAI Realtime Sessions Orphaned on ECS Task Replace

**File:** `live_coach_api.py:440-454`

When ECS replaces a task during a deploy, all `RealtimeSession` objects on the old task are destroyed. The rep's browser is still connected (to the new task via load balancer) and still streaming audio. The new task receives audio chunks, lazy-inits a new Realtime session, and starts transcribing — but the first 15-30 seconds of audio streamed to the old task's OpenAI session are permanently lost. The rep sees transcription start from the middle of the call with no explanation.

---

### 🟡 7.4 — Redis Down Silently Drops ~50% of Events in Multi-Task Setup

**File:** `live_coach_api.py:103-104`

```python
# Fallback: direct send (works only if WS is on this task)
await coach_manager.send_to_rep(user_id, message)
```

When Redis is unavailable, the fallback tries in-memory delivery, which only works if the WebSocket connection and the event source are on the same ECS task. In a 2-task deployment, ~50% of events (those originating from the other task) are silently dropped. No alert, no error escalation, no log at ERROR level.

---

### 🟡 7.5 — Poller Fires First Time After 15s Sleep — Call Detection Delay

**File:** `live_coach_api.py:806-807, 889-890`

Both polling loops start with `await asyncio.sleep(15)` before their first check:

```python
async def _poll_rep_calls(rep_id, ctm_agent_id):
    while True:
        await asyncio.sleep(15)    # ← 15s before first check
        ...
```

When a rep connects via WebSocket, the earliest the poller can detect a call already in progress is 15 seconds later. For outbound calls (which don't fire the call-start webhook) started before WS connect, the rep waits up to 15 seconds before seeing the call on screen.

**Fix:** Add an immediate first poll before the sleep loop.

---

### 🟡 7.6 — `_transcribe_and_coach_recording` Has No Timeout Beyond the Polling Window

**File:** `live_coach_api.py:1288-1311`

The function polls CTM for 60 seconds (12 attempts × 5s). If CTM never returns a transcript (server error, transcription disabled, quota exceeded), the function silently returns and the rep receives no post-call coaching card and no indication of why. There is no fallback to use the real-time transcript already accumulated in `_active_calls[ctm_call_id]["transcript_segments"]`.

---

## 8. Performance & Cost

### 🟠 8.1 — Every CTM Call Paginates the Entire User List

**File:** `live_coach_api.py:497-520`

`_lookup_ctm_agent_id_by_email` paginates through ALL CTM users:

```python
while True:
    resp = await client.get("/users", params={"page": page})
    ...
    if page >= data.get("total_pages", 1):
        break
    page += 1
```

For an account with 100+ users, this may make 5-10 API calls just to find one rep at WS connect time. The result is cached in Redis for 1 hour, but the first lookup per rep per hour is expensive and blocking (it runs inside the 3-retry WS connect flow with a 2s sleep between retries).

---

### 🟡 8.2 — 200ms Audio Batching Creates Worst-Case 200ms + Network Latency to First Word

**File:** `LiveCallCoach.tsx:338-348`

```tsx
const BATCH_SAMPLES = 4800   // 200ms @ 24kHz
```

Audio is held in a local buffer until 4800 samples accumulate. First transcription cannot begin until 200ms of audio have been collected. For VAD detection the relevant silence is 800ms, so the batching adds meaningful startup latency. Smaller batches (100ms = 2400 samples) would reduce first-word latency without significantly increasing WS message rate.

---

### 🟡 8.3 — Base64 Encoding Overhead on Every Audio Chunk

**File:** `LiveCallCoach.tsx:361-368`

Audio is converted Float32 → Int16 → Uint8 → binary string → Base64 before being JSON-serialized and sent. Base64 adds ~33% overhead over the raw PCM. At 24kHz mono PCM16, 200ms = 9,600 bytes raw → 12,800 bytes Base64 → ~13,000 bytes JSON. Using a binary WebSocket frame would eliminate the overhead entirely.

---

## 9. Frontend Bugs

### 🟠 9.1 — `callDuration` Displayed Is Off By Up to 15s for Polled Calls

**File:** `LiveCallCoach.tsx:185-191, 517`

```tsx
// callStartTime is set when call_started is received
setCallStartTime(new Date())
```

For polling-detected calls, `call_started` arrives up to 15 seconds after the actual call start. The on-screen timer starts from WS notification time, not actual call time. A 5-minute call detected 12s late shows 4:48 at hangup.

The fallback in `call_ended` makes it worse:
```tsx
setEndedDuration(msg.duration_seconds as number || callDuration)
```
If CTM sends `duration=0` (dropped calls), it falls back to the under-counted client timer.

---

### 🟠 9.2 — Partial Transcript Lines from Two Speakers Conflict on Slow Connections

**File:** `LiveCallCoach.tsx:551-565`

Partial lines are keyed by `partial-${speaker}`:

```tsx
const partialId = `partial-${speaker}`
```

This means there can only be one partial line per speaker at a time. If the agent and caller are both speaking simultaneously (crosstalk) or if a `transcript_delta` from one speaker arrives while the other speaker's partial is being displayed, the second partial overwrites the first. Words that never got finalized into a `transcript_chunk` are lost with no indication to the user.

---

### 🟡 9.3 — WebSocket URL Construction Falls Back to Hard-Coded Port 8000

**File:** `LiveCallCoach.tsx:402-406`

```tsx
const wsBase = import.meta.env.VITE_WS_BASE_URL ||
  (import.meta.env.VITE_API_URL
    ? import.meta.env.VITE_API_URL.replace(/^https/, 'wss')...
    : window.location.origin.replace(/^http/, 'ws').replace(':5173', ':8000'))
```

The last fallback strips port 5173 and replaces it with 8000. This works for local Vite dev. If the dev server ever runs on a different port (5174, 5175 — common when multiple instances are open), the fallback produces a broken WebSocket URL with no port replacement. The connection fails silently at the OS level, not triggering the `ws.onerror` handler until the connection times out.

---

### 🟡 9.4 — Unused State Variables Cause Extra Re-Renders

**File:** `LiveCallCoach.tsx:158, 162`

```tsx
const [, setPollingMode] = useState<string | null>(null)      // set but never read
const [, setCurrentCallId] = useState<string | null>(null)    // set but never read
```

`currentCallId` state is set on every `call_started` but only `currentCallIdRef.current` is used for synchronous access. The state write triggers an unnecessary re-render during the most latency-sensitive moment of the call (when coaching cards and transcript are also updating).

---

### 🟢 9.5 — `response.cancel` Has No Error Handling

**File:** `live_coach_api.py:397-400`

```python
elif event_type == "response.created":
    try:
        await self._ws.send(json.dumps({"type": "response.cancel"}))
    except Exception:
        pass   # ← silently ignored
```

If the cancel fails, the OpenAI model generates a full text response. The current session config uses `modalities: ["text"]` with the system instruction "Transcribe only. Do not generate any response text." — but this is an instruction to the model, not a hard constraint. A failed cancel on a busy model can inject unexpected generated text into the transcription event stream.

---

## 10. Deployment & Infrastructure

### 🟠 10.1 — `pcm-processor.js` Not Included in CloudFront Invalidation

**File:** `LiveCallCoach.tsx:334, 252`

```tsx
audioContext.audioWorklet.addModule('/pcm-processor.js')
```

This file lives in `public/` and is served at the root path. When the frontend is deployed to S3 + CloudFront, if the CloudFront invalidation only targets `/assets/*` (the Vite build output), `pcm-processor.js` retains its cached version indefinitely. A bug fix to the audio processor could be deployed but reps would continue receiving the old version until their CloudFront edge TTL expires (default 24h-7d).

---

### 🟡 10.2 — `/diag` Endpoint Should Be Removed

Per the existing memory notes, this endpoint was added for debugging and should be removed once the system is confirmed working. It remains in production.

---

### 🟡 10.3 — CTM `post_back_url` Not Yet Configured in CTM UI

Per memory notes: the CTM UI has not been updated with the post_back_url webhook. Post-call transcription and post-call coaching cards are therefore **non-functional in production**. The code is deployed and correct; only the CTM configuration is missing.

---

### 🟡 10.4 — Frontend Build Not Synced to S3/CloudFront

Per memory notes: the frontend was built locally but the S3 sync + CloudFront invalidation was not completed (AWS SSO expired). Reps in production are running the previous frontend version, which does not include the layout and layout-locking fixes from the last commit.

---

## 11. Minor / Latent Issues

### 🟢 11.1 — `_OPENAI_REALTIME_URL` Hard-Coded — No Config Override

**File:** `live_coach_api.py:218`

```python
_OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview-2024-12-17"
```

The model version is pinned in the URL. When OpenAI releases a new realtime model, this requires a code change and deploy rather than an env var update. Should be `settings.OPENAI_REALTIME_MODEL` embedded in a configurable base URL.

---

### 🟢 11.2 — `_AUDIO_QUEUE_MAX = 500` Can Hold ~100 Seconds of Audio

**File:** `live_coach_api.py:219`

If the OpenAI WebSocket takes more than ~100 seconds to connect (network issue, OpenAI outage), the audio queue fills and starts dropping chunks silently. Early call audio is lost permanently. The queue cap has no logging — there is no indication that audio was dropped.

---

### 🟢 11.3 — `manual_call_end` Sends `duration_seconds: 0`

**File:** `live_coach_api.py:774`

```python
"duration_seconds": 0,
```

Test call endings always show 0:00 in the "ended" UI state. The actual duration is available from `datetime.utcnow() - started_at` but is never calculated.

---

### 🟢 11.4 — `segment_count` Diverges from `len(transcript_segments)`

**File:** `live_coach_api.py:368-371`

```python
call_state["transcript_segments"].append(segment)
if len(call_state["transcript_segments"]) > 200:
    call_state["transcript_segments"] = call_state["transcript_segments"][-200:]
call_state["segment_count"] += 1
```

`segment_count` increments on every turn. `transcript_segments` is capped at 200. After 200 segments, `len(transcript_segments)` stays at 200 while `segment_count` continues growing. The status endpoint reports `segment_count` which becomes meaningless, and the `/debug` endpoint shows the two values diverging for long calls with no explanation.

---

## 12. Fix Priority Matrix

| # | Issue | Severity | Effort |
|---|---|---|---|
| 3.1 | Broadcast transcript to all reps | 🔴 Critical | Low |
| 2.2 | Duplicate `call_started` wipes transcript | 🔴 Critical | Medium |
| 2.1 | `_lookup_lead` blocks event loop | 🔴 Critical | Low |
| 2.3 | `ctm_agent_id` int/str type mismatch | 🔴 Critical | Trivial |
| 2.4 | Pub/sub silently dies, no reconnect | 🔴 Critical | Low |
| 5.1 | `rep_name` empty → all speakers "caller" | 🔴 Critical | Medium |
| 1.1 | JWT in WebSocket URL → nginx logs | 🔴 Critical | High |
| 4.1 | `rep_display_name` never stored on fast path | 🔴 Critical | Low |
| 9.1 | Audio leak on WS reconnect | 🟠 High | Low |
| 7.2 | Global state not cross-ECS consistent | 🟠 High | High |
| 5.2 | First-name collision misidentifies callers | 🟠 High | Low |
| 2.6 | New Redis connection per event | 🟠 High | Medium |
| 5.5 | No fallback source for `rep_name` | 🟠 High | Medium |
| 4.2 | CTM email mismatch → fallback polling | 🟠 High | Medium |
| 1.2 | `/debug` endpoint no access control | 🟠 High | Trivial |
| 6.1 | No Claude rate limiting | 🟡 Medium | Low |
| 7.5 | Poller 15s delay on first check | 🟡 Medium | Trivial |
| 5.3 | CTM returns "Speaker 1" | 🟡 Medium | Medium |
| 7.4 | Redis-down 50% event drop | 🟡 Medium | Low |
| 7.6 | No fallback to live transcript on timeout | 🟡 Medium | Low |
| 6.2 | Coaching lacks facility/org context | 🟡 Medium | Medium |
| 6.3 | Post-call coaching fires after rep leaves | 🟡 Medium | Low |
| 9.2 | Crosstalk drops partial lines | 🟡 Medium | Medium |
| 4.3 | agent_id absent at call-start | 🟡 Medium | Medium |
| 7.3 | Realtime sessions orphaned on deploy | 🟡 Medium | High |
| 10.1 | pcm-processor.js CloudFront cache | 🟡 Medium | Low |
| 8.1 | User list fully paginated each WS connect | 🟡 Medium | Low |
| 10.3 | CTM post_back_url not configured | 🟡 Medium | Trivial (config) |
| 10.4 | Frontend not deployed to S3 | 🟡 Medium | Trivial (ops) |
| 9.3 | WS URL fallback broken on port ≠5173 | 🟢 Low | Low |
| 9.4 | Unused state causes extra re-renders | 🟢 Low | Trivial |
| 9.5 | `response.cancel` unhandled | 🟢 Low | Trivial |
| 11.1 | Realtime model URL hard-coded | 🟢 Low | Trivial |
| 11.2 | Audio queue overflow silent | 🟢 Low | Low |
| 11.3 | Test call shows 0:00 duration | 🟢 Low | Trivial |
| 11.4 | `segment_count` diverges from segment list | 🟢 Low | Trivial |
| 2.5 | Redis singleton TOCTOU race | 🟢 Low | Low |

---

*Generated: 2026-03-24 — based on full read of `app/routes/live_coach_api.py` (1,645 lines) and `Front_End_UI/clearpath-ui/src/pages/LiveCallCoach.tsx` (957 lines)*
