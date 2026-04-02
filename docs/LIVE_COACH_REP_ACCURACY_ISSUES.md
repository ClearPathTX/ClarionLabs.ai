# Live Call Coach — Rep Identification & Accuracy Issues

> Deep-dive investigation into every place where the system can misidentify which rep is on a call,
> misattribute speaker labels in the transcript, or send coaching to the wrong person.
> All line numbers reference `app/routes/live_coach_api.py` unless noted.

---

## How Rep Identity Flows Through the System

There are **three separate identity chains** that must all agree for accurate coaching:

```
1. ROUTING  — Which Clarion user_id does this CTM call belong to?
              Email → CTM agent_id → user_id (WS connect time)
              CTM webhook agent_id → _agent_to_rep → user_id (call time)

2. DIARIZATION — Which speaker in the CTM post-call transcript is the rep?
                 CTM outline[n].speaker (real name) vs rep_display_name (CTM agent.name)
                 → _speaker_matches_rep() → "agent" or "caller" label

3. COACHING CONTEXT — Does Claude know who said what?
                      transcript_segments[n].speaker → "REP:" or "PATIENT:" prefix
```

Each chain has independent failure modes documented below.

---

## Chain 1: Rep Routing

### Issue 1.1 — `ctm_agent_id` type mismatch: integer stored, string looked up (SILENT MISS every time)

**Severity: Critical**

`_lookup_ctm_agent_id_by_email()` returns the raw value from the CTM JSON API response:

```python
# line 510-517
agent_id = u.get("id")          # ← integer from JSON: 98765
...
return agent_id                  # ← returns int
```

This integer is immediately stored as the `_agent_to_rep` dict key:

```python
# line 639
_agent_to_rep[ctm_agent_id] = user_id   # key = int 98765
```

But every webhook handler converts to string before lookup:

```python
# line 968 (call-start webhook)
ctm_agent_id = str(payload.get("agent_id", payload.get("user_id", ""))).strip()
# ctm_agent_id = "98765"  ← string

# line 1035 (_resolve_and_notify_call)
rep_id = _agent_to_rep.get(agent_id)    # lookup "98765" in {98765: user_id} → None !!
```

Same mismatch in `call-end` webhook:

```python
# line 1387-1389
agent_id = str(payload.get("agent_id", ...)).strip()   # "98765"
rep_id = _agent_to_rep.get(agent_id)                   # None — key is int not str
```

**Result:** The in-memory fast path for webhook routing **always misses**. Every call falls through to the CTM API slow path (3 attempts × 1-3s each), adding 1-9 seconds of delay before the rep sees the call. If CTM doesn't return the agent_id on those retries (common at call-start), the call silently goes unrouted.

Redis is unaffected because `r.setex(cache_key, ..., str(agent_id))` stores a string and `r.get(...)` retrieves a string — consistent throughout. So cross-ECS routing via Redis works. Only the in-memory path is broken.

**Fix:** normalize to string at storage time:
```python
_agent_to_rep[str(ctm_agent_id)] = user_id
```

---

### Issue 1.2 — CTM email ≠ Clarion login email → falls to account-wide fallback polling

**Severity: High**

`_lookup_ctm_agent_id_by_email()` matches by exact email (case-insensitive):

```python
# line 509
if (u.get("email") or "").lower() == email.lower():
```

If a rep's CTM account was created with a different email address than their Clarion login (e.g., CTM uses `jesse@clearpathtx.com`, Clarion uses `jesse@clarionlabs.ai`), the lookup returns `None`. The rep drops to `_poll_all_active_calls()`, which assigns **any unowned call on the account** to them.

In a multi-rep environment, Rep A's call can be assigned to Rep B if Rep B's fallback poller fires first.

There is no UI feedback distinguishing "agent linked" (targeted poll) from "fallback active" beyond a yellow warning badge — reps may not notice or understand the implication.

---

### Issue 1.3 — CTM agent_id absent at call-start is common, not exceptional

**Severity: Medium**

The call-start webhook fires immediately when a call connects, before CTM has assigned it to an agent. `agent_id` is often empty at that moment:

```python
# line 968
ctm_agent_id = str(payload.get("agent_id", payload.get("user_id", ""))).strip()
# → "" for the majority of inbound calls
```

When empty, `_resolve_and_notify_call` falls to the slow path and polls CTM API 3 times (at 1s, 4s, 7s) to get the agent_id. If CTM hasn't assigned the call yet by t+7s (e.g. the phone is still ringing), the call stays unrouted. The poller picks it up 0-15s later — but by then 10-20s of audio have already been sent to the Realtime session without a valid `rep_id` in `_active_calls`. The coaching from those early turns has nowhere to go.

---

### Issue 1.4 — `rep_display_name` never stored on the fast path

**Severity: High** (affects post-call diarization)

In `_resolve_and_notify_call`, the fast path (agent_id already in `_agent_to_rep`) calls `_notify` with an empty `agent_name`:

```python
# line 1054
await _notify(webhook_agent_id, "", rep_id, 0)   # agent_name = ""
```

```python
# line 1012-1013
if agent_name:
    _active_calls[ctm_call_id]["rep_display_name"] = agent_name   # ← never runs
```

So `rep_display_name` is **only stored when the slow path fires** (CTM API lookup). For all calls where agent_id is already cached (the expected normal case), `rep_display_name` is absent from `_active_calls`.

This directly breaks post-call diarization (Issue 2.1 below).

---

### Issue 1.5 — `User.full_name` is never used for rep identification

**Severity: Medium**

The `User` model has `full_name`, `first_name`, `last_name` columns. These are never read for speaker diarization. The system relies entirely on `call_data.get("agent").get("name")` from the CTM postback payload — which is CTM's display name for the agent, and may differ from the Clarion account name.

There is no mechanism to reconcile them. If a rep registered in CTM as "J. Smith" but is "Jessica Smith" in Clarion, `_speaker_matches_rep` will never produce a confident match.

---

## Chain 2: Speaker Diarization (Post-Call CTM Transcript)

> **This only affects the post-call CTM transcript path.** Real-time OpenAI transcription uses separate `RealtimeSession` instances with `speaker="agent"` and `speaker="caller"` hard-coded at creation time — speaker is assigned by which mic the audio came from, not by name matching.

### Issue 2.1 — `rep_name` is empty for most calls → every speaker labeled "caller"

**Severity: Critical**

```python
# line 1315
rep_name = (call_data.get("agent") or {}).get("name", "")
```

`rep_name` is empty when:
- Fast path webhook (Issue 1.4 — most calls)
- CTM postback `agent` field is null or missing
- Call was detected by poller on a different ECS task

With `rep_name = ""`, `_speaker_matches_rep` returns `False` for all inputs:

```python
# line 465-466
if not speaker_name or not rep_display_name:
    return False                    # ← always hits this
```

Then the diarization logic:
```python
# line 1322-1328
if _speaker_matches_rep(speaker_name, rep_name):   # False
    speaker = "agent"
elif speaker_name:                                  # True (CTM always provides names)
    speaker = "caller"                              # ← every speaker = caller
else:
    speaker = "unknown"
```

**Every speaker in the post-call transcript gets labeled "caller".** Claude sees:

```
PATIENT: Hi, I'm calling about treatment options
PATIENT: What insurance do you accept?
PATIENT: Let me pull up your file right now
PATIENT: Are you in California?
```

All lines are PATIENT. Claude's context is completely wrong. Post-call coaching is meaningless.

---

### Issue 2.2 — `_speaker_matches_rep` false positives on common first names

**Severity: High**

```python
# line 472-473
rep_first = r.split()[0] if r.split() else ""
if rep_first and s.startswith(rep_first):
    return True
```

If the rep's first name is common — `Maria`, `Chris`, `Ana`, `Alex`, `Carlos` — any caller with that first name is misidentified as the rep:

| Rep name | CTM speaker name | Result |
|---|---|---|
| `Maria Lopez` | `Maria Rodriguez` | ✅ `startswith("maria")` → labeled **agent** |
| `Chris Park` | `Christina Thomas` | ✅ `startswith("chris")` → labeled **agent** |
| `Ana Torres` | `Ana-Maria Gonzalez` | ✅ `startswith("ana")` → labeled **agent** |

The containment check is even more aggressive:

```python
# line 476
return s in r or r in s
```

- Rep `"Al"` would match caller `"Albert"` since `"al" in "albert"` is True
- Rep `"Kim"` matches `"Kimberly"`, `"Jaime"` matches `"Jaimelee"`

In behavioral health, many callers share first names with staff. A misidentified caller segment is fed to Claude as `REP: "I've been drinking every day for two years"` — the coaching system then gives advice on how the rep should respond to their own statement.

---

### Issue 2.3 — CTM diarization names are not always real names

**Severity: Medium**

CTM's transcription `outline` returns speaker names after their own identification pass. Before that pass completes, they may appear as:
- `"Speaker 1"` / `"Speaker 2"`
- The tracking phone number
- `""` (empty)

When `speaker_name = "Speaker 1"` and `rep_name = "Jesse Peterson"`:
- `_speaker_matches_rep` returns False
- `speaker_name` is truthy → speaker labeled "caller"

Both speakers become "caller". There is no fallback to use call direction or position to infer who's who when names aren't resolved.

---

### Issue 2.4 — Post-call `rep_name` comes from CTM postback only, never from Clarion DB

**Severity: Medium**

The entire post-call diarization accuracy depends on this one field:

```python
rep_name = (call_data.get("agent") or {}).get("name", "")
```

There is no fallback to:
- `_active_calls[ctm_call_id].get("rep_display_name")` — would work when slow path ran
- DB lookup of `User.full_name` for the resolved `rep_id`
- CTM API call to get agent name by the resolved `ctm_agent_id`

If the CTM postback omits the `agent` object (which happens for some call types), `rep_name = ""` and diarization completely fails regardless of what data is available elsewhere.

---

## Chain 3: Coaching Context

### Issue 3.1 — `_generate_coaching` is called with no knowledge of who the rep is

**Severity: Medium**

```python
# line 1601-1626
async def _generate_coaching(transcript_segments, lead_info):
    recent_segments = transcript_segments[-12:]
    transcript_text = "\n".join(
        f"{'PATIENT' if s['speaker'] in ('caller', 'unknown') else 'REP'}: {s['text']}"
        for s in recent_segments
    )
```

The function doesn't receive the rep's name, role, or any contextual identity. Claude's system prompt says the rep is "an intake rep" but gives no name-based anchor. If diarization is wrong (Issues 2.1–2.3), Claude never has a way to detect it — the mislabeled context is fed as ground truth.

---

### Issue 3.2 — `"unknown"` speaker is treated as caller in coaching

```python
# line 1610
f"{'PATIENT' if s['speaker'] in ('caller', 'unknown') else 'REP'}: {s['text']}"
```

When CTM can't diarize a segment (empty speaker_name → `"unknown"`), it's formatted as `PATIENT:`. If the rep spoke that turn, Claude sees patient words attributed to the patient and generates coaching to respond to something the rep said themselves.

---

### Issue 3.3 — Real-time coaching has no speaker accuracy issue, but post-call coaching is fully unreliable

For **real-time** transcription (OpenAI Realtime API path):
- Speaker is determined by which `RealtimeSession` the audio came from (mic = agent, system audio = caller)
- This is structurally correct and name-independent ✅

For **post-call** CTM transcript:
- Issues 2.1 through 2.3 mean speaker labels are wrong for most calls
- Post-call coaching card sent to the rep is based on broken diarization
- If every speaker is "caller", Claude's coaching reads the rep's own words as patient words and generates advice that's the opposite of what's needed ❌

---

## Combined Failure Scenario (Most Likely Real-World Path)

1. Inbound call. CTM webhook fires with no `agent_id` (common).
2. Webhook writes stub with `rep_id=None`. Slow path polls CTM API 3×.
3. CTM returns `agent_id=98765` (integer). `_agent_to_rep.get("98765")` misses (Issue 1.1).
4. System tries `_redis_lookup_rep("98765")` — finds the string key from WS connect, this actually works.
5. `_notify` is called with `agent_name=""` from the fast path → `rep_display_name` not stored (Issue 1.4).
6. Call ends. CTM postback fires. `call_data["agent"]["name"] = "Jesse Peterson"`.
7. `_transcribe_and_coach_recording` runs. `rep_name = "Jesse Peterson"`. CTM transcript has `"Speaker 1"` and `"Speaker 2"`.
8. `_speaker_matches_rep("speaker 1", "jesse peterson")` → False. Both speakers → "caller" (Issue 2.1 + 2.3).
9. Post-call coaching card is generated from an all-PATIENT transcript. Claude tells the rep to ask about insurance when it was the rep who asked.

---

## Fix Priority

| # | Issue | Severity | Fix |
|---|---|---|---|
| 1.1 | `ctm_agent_id` int/str mismatch | 🔴 Critical | `str()` normalize at storage: `_agent_to_rep[str(ctm_agent_id)] = user_id` |
| 2.1 | `rep_name` empty → all speakers "caller" | 🔴 Critical | Fallback chain: `_active_calls[id].get("rep_display_name")` → DB `User.full_name` → skip diarization |
| 1.4 | `rep_display_name` never stored on fast path | 🔴 Critical | Always fetch agent name from CTM API (or from `_agent_to_rep` lookup → DB) and store it |
| 2.2 | First-name collision false positives | 🟠 High | Require full name match or first+last initial; remove pure `startswith` match |
| 2.4 | `rep_name` only from CTM postback, no fallback | 🟠 High | Multi-source fallback: postback → `_active_calls` → DB lookup by resolved `rep_id` |
| 1.2 | Email mismatch → fallback polling | 🟠 High | Add `ctm_agent_id` field to `User` or org settings; allow manual override |
| 2.3 | CTM speaker = "Speaker 1" not matched | 🟡 Medium | Use call direction heuristic: first speaker on inbound = caller, second = agent |
| 1.3 | agent_id absent at call-start | 🟡 Medium | Extend retry window or rely entirely on poller for routing; don't race |
| 3.2 | `unknown` speaker treated as caller | 🟡 Medium | Keep as `unknown` in Claude context: `f"[UNKNOWN]: {text}"` |
| 1.5 | `User.full_name` never used | 🟡 Medium | Include as fallback in `rep_display_name` resolution |

---

*Generated: 2026-03-24 — based on `app/routes/live_coach_api.py` (1,645 lines) and `Front_End_UI/clearpath-ui/src/pages/LiveCallCoach.tsx` (957 lines)*
