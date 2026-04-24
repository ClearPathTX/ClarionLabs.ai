# Async AMD Migration Plan (`DetectMessageEnd`)

**Status:** Proposed — not implemented
**Owner:** TBD
**Related code:** [`app/services/auto_dialer_service.py`](../app/services/auto_dialer_service.py), [`app/routes/auto_dialer/webhooks.py`](../app/routes/auto_dialer/webhooks.py)

---

## Motivation

Today the auto-dialer uses Twilio's **synchronous** Answering Machine Detection (`machine_detection: "Enable"`). Twilio holds the `answered` webhook until AMD produces a verdict, which takes 2–4 seconds. During that window the lead has picked up and is hearing **dead air** before the transfer message plays.

Symptoms this causes:
- Leads say "hello... hello?" and hang up before our transfer message begins.
- Real humans occasionally get misclassified as voicemail because their extended greeting trips `machine_detection_speech_threshold` (observed on a test call 2026-04-09: lead answered, AMD flagged as voicemail after ~3s of speech, call terminated).
- Perceived latency degrades connect rate.

Switching to `DetectMessageEnd` mode makes AMD **asynchronous**: the `answered` webhook fires immediately on pickup and AMD continues analyzing in the background, pushing its verdict to a separate callback URL. The lead hears our transfer message within ~200ms instead of 2–4s.

---

## Current Flow (Synchronous `Enable`)

```
Twilio places call
  ↓
Lead picks up (t=0)
  ↓
Twilio analyzes audio (t=0 … t=3.5s)   ← lead hears silence
  ↓
AMD verdict: human | machine_* | unknown
  ↓
Twilio POSTs /auto-dialer/webhook/answered with AnsweredBy=<verdict>
  ↓
webhook_answered() branches:
  - human     → play transfer message, <Dial> CTM
  - machine_* → hang up, schedule retry
  - unknown   → (treated as human in current code)
```

Key call params (auto_dialer_service.py, around line 2338):
```python
"machine_detection": "Enable",
"machine_detection_timeout": 3500,
"machine_detection_speech_threshold": 2200,
"machine_detection_speech_end_threshold": 800,
"machine_detection_silence_timeout": 3500,
```

The `/webhook/answered` handler assumes `AnsweredBy` is already populated when it runs.

---

## Proposed Flow (Async `DetectMessageEnd`)

```
Twilio places call
  ↓
Lead picks up (t=0)
  ↓
Twilio POSTs /auto-dialer/webhook/answered IMMEDIATELY with AnsweredBy=unknown
  ↓
webhook_answered() returns TwiML that:
  - plays the transfer message
  - <Dial> to CTM (async leg)
  ↓
Lead hears transfer message within ~200ms of pickup
  ↓
Meanwhile, Twilio continues analyzing the audio
  ↓
Twilio POSTs /auto-dialer/webhook/amd-result (NEW) with final AnsweredBy
  ↓
amd-result handler branches:
  - human            → no-op (already transferring)
  - machine_start    → cancel Dial, hang up, mark lead as voicemail, schedule retry
  - machine_end_*    → same as machine_start
  - fax              → cancel, mark as bad number
  - unknown          → no-op (default optimistic)
```

The key change: **the dialer bets on "human" by default** and only cancels if AMD later says otherwise. This is optimistic but matches Twilio's recommended pattern for low-latency transfers.

---

## Required Code Changes

### 1. Twilio call params (auto_dialer_service.py)

```python
"machine_detection": "DetectMessageEnd",          # was "Enable"
"async_amd": "true",                               # NEW — opts into async
"async_amd_status_callback": f"{webhook_base}/auto-dialer/webhook/amd-result",
"async_amd_status_callback_method": "POST",
# speech/silence thresholds can stay as-is — they still govern when AMD
# completes, just not whether the call is held.
```

Remove or keep `machine_detection_timeout` (3500ms): it still applies as the max time AMD will analyze before giving up with `unknown`.

### 2. New webhook endpoint: `POST /auto-dialer/webhook/amd-result`

Twilio will POST with these fields (subset):
- `CallSid`
- `AnsweredBy` — `human` | `machine_start` | `machine_end_beep` | `machine_end_silence` | `machine_end_other` | `fax` | `unknown`
- `MachineDetectionDuration`

Handler logic:

```python
@router.post("/webhook/amd-result")
async def webhook_amd_result(
    CallSid: str = Form(...),
    AnsweredBy: str = Form(None),
    MachineDetectionDuration: str = Form(None),
):
    # Look up the call via Redis (cross-instance safe)
    call = get_call_from_redis(CallSid)
    if not call:
        return Response(status_code=200)  # call already cleaned up

    rep_id, call_record = call

    if AnsweredBy == "human" or AnsweredBy == "unknown":
        # Optimistic path was correct — no action
        return Response(status_code=200)

    if AnsweredBy and AnsweredBy.startswith("machine"):
        # Voicemail — cancel the transfer if still in progress
        await _cancel_transfer_to_voicemail(rep_id, call_record, reason=AnsweredBy)
        return Response(status_code=200)

    if AnsweredBy == "fax":
        await _cancel_transfer_to_bad_number(rep_id, call_record)
        return Response(status_code=200)

    return Response(status_code=200)
```

### 3. Transfer cancellation logic (NEW helper in auto_dialer_service.py)

`_cancel_transfer_to_voicemail()` needs to handle three states:

| State at time of AMD verdict | Action |
|---|---|
| Lead call still ringing CTM (no answer yet) | Twilio REST API: update call with `status=completed`, update child Dial leg to hang up |
| CTM has answered, rep is on the line | Hang up the rep leg (apologize in logs), mark lead for retry. This IS a negative outcome — the rep wasted ~5–10 seconds on a voicemail |
| Call already ended | No-op |

The implementation needs to use the Twilio REST API to update the parent CallSid:
```python
client.calls(call_sid).update(status="completed")
```
This hangs up both legs.

Then update the lead state:
- `call_record.status = CallOutcome.VOICEMAIL`
- `lead.status = 'voicemail'`
- schedule retry via existing `_schedule_retry()`
- broadcast `call_ended` event via the rep WebSocket so the UI clears the dialing banner
- update CTM call record to reflect "voicemail — transfer aborted" (optional, for admin visibility)

### 4. Update `/webhook/answered` handler

Currently branches on `AnsweredBy`. In async mode, the first call to this endpoint will have `AnsweredBy=unknown` (or empty). Change the default branch:

```python
if answered_by in ("human", "unknown", "", None):
    # Optimistic transfer — AMD will confirm via /webhook/amd-result
    return _build_transfer_twiml(...)
elif answered_by.startswith("machine"):
    # Rare — AMD finished fast enough to classify before answered webhook
    return _build_voicemail_twiml(...)
```

Keep the existing `machine_*` fast-path for the case where AMD is confident enough to classify in under ~500ms.

### 5. CTM handshake timing (ctm_service.py)

The CTM pending transfer is stored at the moment we build the `<Dial>` TwiML. That still works — it happens before the Dial is actually placed. No change needed.

**However**, the match window (`MATCH_WINDOW = 60s` in ctm_service.py) should remain generous because the CTM inbound webhook arrives after CTM receives the transfer, which could be up to ~10s after the pickup.

### 6. Metrics / observability

Add counters:
- `dialer.amd.verdict.human` — humans confirmed
- `dialer.amd.verdict.machine_*` — each machine variant
- `dialer.amd.verdict.unknown` — AMD gave up
- `dialer.amd.transfer_aborted` — we started a transfer and had to cancel
- `dialer.amd.transfer_to_voicemail` — **critical**: we connected a rep to an active voicemail before AMD caught it

The last one is the key business metric. If it's >5% of connects, async AMD is making rep experience worse even if lead-side latency is better.

---

## Risks and Tradeoffs

### Risk 1: Transfer message plays into voicemails
**Impact:** Every voicemail will hear 1–3 seconds of our greeting before `/webhook/amd-result` fires and we hang up. This is cosmetically bad but not functionally broken — voicemails already got some audio from us in the current system too (the `ringing` phase has no audio, but once the machine answers we also played audio briefly).

**Mitigation:** Make the transfer message intro deliberately neutral ("Connecting your call...") so it sounds fine if a voicemail records it. Avoid anything PHI-adjacent in the first second.

### Risk 2: Rep connected to active voicemail
**Impact:** If CTM answers the transfer leg and connects the rep BEFORE AMD fires its verdict, the rep ends up on the line with a voicemail prompt. They hang up, get a wasted interaction, and the lead is marked voicemail.

**Likelihood:** Moderate. CTM's Twilio queue usually answers in 1–3 seconds; AMD usually resolves in 2–4 seconds. Real-world overlap is ~1 second of exposure per call.

**Mitigation:**
- Increase the minimum transfer latency by adding a small `<Pause length="1">` before `<Dial>`. Gives AMD a 1-second head start.
- Monitor `dialer.amd.transfer_to_voicemail` — if it climbs above an acceptable threshold, roll back.
- Alternative: do a `<Gather>` for 1 beep before bridging, so AMD has more time. But this reintroduces perceived latency.

### Risk 3: Cancel race condition
**Impact:** Twilio's `calls(sid).update(status="completed")` is not instant. If AMD fires at t=3.2s and we call the update, but CTM has already bridged at t=3.0s and the rep already said "Hello, this is Sarah", we've exposed the rep to a voicemail.

**Mitigation:** Track a `transfer_phase` in Redis per call: `dialing → cta_ringing → cta_answered → rep_bridged`. If `amd-result` arrives before `cta_answered`, cancel cleanly. If after, count it as `transfer_to_voicemail` and rely on the rep to hang up. Don't try to forcibly disconnect the rep mid-sentence.

### Risk 4: Changes the meaning of the `answered` webhook
**Impact:** Other code paths that introspect `AnsweredBy` assume it's populated. Need to audit:
- `handle_call_status` (webhooks.py)
- Any analytics that tracks `AnsweredBy`
- The `call_transferred` WebSocket broadcast payload

**Mitigation:** Grep for `AnsweredBy` and `answered_by` across the codebase before starting work. Add `amd_pending: bool` to the in-Redis call record so downstream code can tell whether `AnsweredBy` is final.

### Risk 5: Third-party integration surprises
**Impact:** CTM's inbound webhook, Salesforce call logging, LiveCoach transcription, and any BI dashboards may see more "short calls" because we're aborting some transfers mid-ring.

**Mitigation:** Document that `DetectMessageEnd` will generate more sub-5-second call records in CTM. Pre-communicate to anyone watching those dashboards.

---

## Rollout Plan

1. **Feature flag:** Gate the new behavior behind `settings.DIALER_USE_ASYNC_AMD` (default `False`). Both code paths coexist during rollout.
2. **Build new endpoint:** Implement `/auto-dialer/webhook/amd-result` behind the flag but with metrics always on.
3. **Dev test:** Call a test line from the dialer, answer with different greeting lengths, verify the async callback fires and classifications match expectations.
4. **Single-rep canary:** Enable for one specific rep (e.g., `REP_ID=33` test account) via a rep-level flag. Run for ~200 calls.
5. **Metrics review:** Check `transfer_to_voicemail` rate. Acceptable if <3%. Review rep feedback.
6. **Org canary:** Enable for one small facility for a day. Review CTM records for transfer aborts.
7. **Full rollout:** Flip the global flag. Keep the rollback flag in place for 30 days.
8. **Cleanup:** Remove the old `"Enable"` code path after 30 days of stability.

---

## Estimated Scope

| Task | Approx. size |
|---|---|
| New `/webhook/amd-result` endpoint | Small |
| `_cancel_transfer_to_voicemail()` helper + Twilio REST call | Medium |
| `transfer_phase` tracking in Redis | Small |
| Update `/webhook/answered` default branch | Small |
| Feature flag plumbing | Small |
| Metrics / CloudWatch dashboards | Small |
| Tests (mocked Twilio) | Medium |
| Dev + canary testing | Medium |
| Documentation update ([DIALER_SCALING_PLAN.md](./DIALER_SCALING_PLAN.md), CLAUDE.md) | Small |

No new dependencies. No database migrations. No frontend changes (the dialer UI already handles `call_ended` events from the existing rep WebSocket).

---

## Open Questions

1. **Is a 1–3% "rep connected to voicemail" rate acceptable?** Need product input. Current sync mode is effectively 0% because AMD decides before transfer.
2. **Should the transfer message be rewritten** to sound neutral when recorded by a voicemail? Current message mentions "Behavioral Health program" which is PHI-adjacent.
3. **Do we also want to experiment with `DetectMessageEnd` + the CTM `<Pause>` trick** to get the best of both worlds? Needs spike.
4. **What's the expected uplift in connect rate?** Should define a success metric before implementing, e.g., "+5% answer-to-transfer conversion".

---

## Alternative: Stay Synchronous with Tuned Thresholds

Before committing to this migration, consider just tuning the existing synchronous AMD parameters:

```python
"machine_detection_speech_threshold": 2800,   # was 2200
"machine_detection_speech_end_threshold": 1200, # was 800
"machine_detection_silence_timeout": 4500,    # was 3500
"machine_detection_timeout": 4500,            # was 3500
```

This is a 4-line change with no new endpoints, no race conditions, and no risk of playing transfer messages into voicemails. It fixes the specific false positive observed on 2026-04-09 without any architectural change.

**Only pursue async AMD if:**
- Tuning doesn't meaningfully reduce false positives, AND
- Lead-side dead air is measurably hurting connect rate, AND
- We have bandwidth to manage the added operational complexity.
