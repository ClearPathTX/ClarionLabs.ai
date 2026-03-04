# Dialer Scaling Plan: Multi-Worker / Horizontal Scaling

**Date:** 2026-03-03
**Status:** Planning (not yet implemented)
**Goal:** Enable the backend to run multiple Uvicorn workers or multiple ECS tasks without breaking the auto-dialer.

---

## Problem Statement

The backend runs a single Uvicorn worker on 1 vCPU / 2 GB RAM. Under load testing (30+ concurrent req/s), the single worker saturates — requests queue up, DB pool exhausts, health checks fail, ECS replaces the task, and alarms fire.

We attempted `--workers 3` but it immediately broke the dialer: reps saw the dialer glitching (stopping/starting by itself, not progressing through the call queue). The root cause is that dialer REST endpoints look up sessions from an **in-memory dict** (`RepDialerSessionManager._sessions`). With multiple workers, each worker has its own dict — requests hitting a different worker create a blank session instead of finding the running one.

---

## Current Architecture

### What's IN Redis (already cross-instance)
| Redis Key | Purpose | Synced When |
|-----------|---------|-------------|
| `dialer:active_reps` | SET of rep IDs with active sessions | `start()` / `stop()` |
| `dialer:session:{rep_id}:state` | Full `DialerState` hash (status, counters, timestamps) | Every ~10s from dialing loop, on start/stop/pause/resume |
| `dialer:session:{rep_id}:meta` | Rep name, org ID, age group, CTM number, decision state | Same as state |
| `dialer:session:{rep_id}:config` | `DialerConfig` JSON blob | `start()` |
| `dialer:session:{rep_id}:owner` | Instance ID with 30s TTL lease | Every ~10s from dialing loop |
| `dialer:call:{call_sid}` | Call record (rep_id, lead_id, call JSON) — 2h TTL | When call placed |
| `dialer:session:{rep_id}:active_calls` | SET of call SIDs | When call placed/completed |
| `dialer:session:{rep_id}:lead:{lead_id}` | Lead JSON — 2h TTL | When call placed |
| `dialer:session:{rep_id}:history` | List of recent calls (max 50) | When call completes |
| `dialer:events` | Pub/sub channel for admin dashboard broadcasts | On status changes |

### What's NOT in Redis (in-memory only, per-worker)
| In-Memory Field | Type | Impact if Missing |
|-----------------|------|-------------------|
| `RepDialerSessionManager._sessions` | `Dict[int, AutoDialerService]` | **REST endpoints create blank sessions instead of finding running ones** |
| `AutoDialerService._dialing_task` | `asyncio.Task` | The actual loop placing calls — tied to one worker's event loop |
| `AutoDialerService._active_calls` | `Dict[str, DialerCall]` | Webhook handlers can't find call objects locally |
| `AutoDialerService._lead_queue` | `deque[DialerLead]` | Leads queried from DB each iteration anyway (not a real concern) |
| `AutoDialerService._lead_lookup` | `Dict[str, DialerLead]` | Lead context for webhook handlers |
| `AutoDialerService._blocked_numbers` | `Dict[str, str]` | Loaded from DB on init (not a real concern) |
| `AutoDialerService._state` | `DialerState` | **REST returns this directly** — won't match Redis snapshot |
| `INSTANCE_ID` | `str(uuid4())` | Each worker gets its own — used for lease ownership |

### What's Partially Working
- **Webhook routing**: `find_session_by_call_sid()` falls back to Redis when the call isn't in local memory, and `webhooks.py` has a `_handle_answered_via_redis()` fallback path.
- **Admin dashboard**: `get_all_sessions_status()` merges local sessions with Redis snapshots for cross-instance visibility.
- **Startup recovery**: `startup_dialer_recovery()` detects orphaned sessions (expired owner lease) and claims them — but does NOT restart the dialing loop.

### ALB Sticky Sessions (Configured But Broken)
The ALB target group `clearpath-backend-tg` has sticky sessions configured:
- **Type:** `app_cookie`
- **Cookie:** `CLEARPATH_STICKY`
- **Duration:** 86400s (24h)
- **Status:** `stickiness.enabled = true`

**Problem:** `app_cookie` type requires the **application** to set the cookie. The FastAPI backend never sets `CLEARPATH_STICKY`, so the ALB never has a cookie to route on. Sticky sessions are effectively dead.

---

## Recommended Approach: Hybrid (Redis State + ALB Sticky Sessions)

Pure Redis-backed sessions (fully stateless workers) would be the ideal long-term solution, but it requires a massive refactor of `AutoDialerService` since the `_dialing_loop()` asyncio task, Twilio client, active call tracking, and lead lookup are all deeply tied to in-memory state.

Instead, we recommend a **hybrid approach** that's much less invasive:

1. **Fix ALB sticky sessions** so a rep's requests always hit the same worker/task
2. **Make `get_state()` read from Redis** as a fallback when the local session doesn't own the dialing loop
3. **Scale via ECS `desired_count`** (multiple tasks) rather than Uvicorn `--workers` (multiple processes in one task)

### Why ECS Tasks > Uvicorn Workers
| Factor | Uvicorn Workers | ECS Tasks |
|--------|----------------|-----------|
| ALB routing | Not possible — workers share one port inside the container | ALB routes to different container IPs — sticky sessions work |
| Failure isolation | Worker crash kills the whole task (shared process group) | One task dies, others continue serving |
| Memory isolation | Workers share 2 GB limit, OOM kills everything | Each task gets its own 2 GB |
| Health checks | Single health check endpoint shared by all workers | Independent health checks per task |
| Sticky sessions | Impossible (OS kernel round-robins connections to workers on same port) | ALB `CLEARPATH_STICKY` cookie routes to same task |
| WebSocket affinity | Broken — WS connects to one worker, REST hits another | Sticky cookie keeps WS and REST on same task |

**Key insight:** Uvicorn `--workers` is designed for stateless APIs. The dialer is stateful (asyncio loop, in-memory call tracking). The correct scaling mechanism for stateful services is **horizontal scaling with session affinity** (multiple ECS tasks + ALB sticky sessions).

---

## Implementation Plan

### Phase 1: Fix ALB Sticky Sessions (Low Risk, High Value)

**Goal:** Make the `CLEARPATH_STICKY` cookie work so ALB routes a client's requests to the same ECS task.

**Files to modify:**
- `app/main.py` — Add middleware to set `CLEARPATH_STICKY` cookie

**Changes:**

Add a middleware that sets the `CLEARPATH_STICKY` cookie on every response if the client doesn't already have it. The cookie value should be the `INSTANCE_ID` (unique per process/task).

```python
# In app/main.py, after app creation
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

class StickySessionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        # Set sticky session cookie if not already present
        if "CLEARPATH_STICKY" not in request.cookies:
            response.set_cookie(
                key="CLEARPATH_STICKY",
                value=INSTANCE_ID,  # from auto_dialer_service
                max_age=86400,  # 24 hours (matches ALB config)
                httponly=True,
                secure=True,
                samesite="none",  # Required for cross-origin (api.clarionlabs.ai -> www.clarionlabs.ai)
            )
        return response

app.add_middleware(StickySessionMiddleware)
```

**How it works:**
1. First request from a client → no cookie → middleware sets `CLEARPATH_STICKY=<instance_id>` on response
2. Subsequent requests from same client → browser sends cookie → ALB reads it and routes to the same target
3. If the target task dies → cookie still present but target is gone → ALB picks a new target → middleware sets new cookie value

**Verification:**
- `curl -v https://api.clarionlabs.ai/health` — should see `Set-Cookie: CLEARPATH_STICKY=...` header
- Subsequent requests with that cookie should consistently hit the same backend (check logs for matching instance IDs)

**Note:** This is valuable even with `desired_count=1` — it prepares the infrastructure for scaling without any dialer code changes.

### Phase 2: Redis Fallback for `get_state()` (Medium Risk, Medium Value)

**Goal:** When a REST endpoint hits a worker that doesn't own the dialer session, return the **Redis state snapshot** instead of a blank session's state.

**Files to modify:**
- `app/services/auto_dialer_service.py` — Modify `get_session_sync()` and `get_state()`

**Changes to `RepDialerSessionManager.get_session_sync()`:**

Currently, if `rep_id` is not in `_sessions`, it creates a blank `AutoDialerService`. Instead, check Redis first:

```python
def get_session_sync(self, rep_id: int, rep_name=None, organization_id=None):
    if rep_id not in self._sessions:
        # Check if this rep has an active session on ANOTHER instance
        store = get_dialer_store()
        owner = store.get_session_owner(rep_id)
        if owner and owner != INSTANCE_ID:
            # Session is running on another instance — create a proxy
            service = AutoDialerService(rep_id=rep_id, rep_name=rep_name, organization_id=organization_id)
            service._is_remote_proxy = True  # New flag
            # Hydrate state from Redis snapshot
            redis_state = store.get_state(rep_id)
            if redis_state:
                service._state = redis_state
            self._sessions[rep_id] = service
            return service

        # No active session anywhere — create fresh (existing behavior)
        service = AutoDialerService(rep_id=rep_id, rep_name=rep_name, organization_id=organization_id)
        self._sessions[rep_id] = service
    else:
        if organization_id and not self._sessions[rep_id]._organization_id:
            self._sessions[rep_id]._organization_id = organization_id
    return self._sessions[rep_id]
```

**Changes to `AutoDialerService.get_state()`:**

When this instance is a "remote proxy" (the dialing loop is on another instance), read state from Redis:

```python
def get_state(self) -> DialerState:
    if getattr(self, '_is_remote_proxy', False):
        redis_state = self._store.get_state(self._rep_id)
        if redis_state:
            return redis_state
    self._state.queued_leads = len(self._lead_queue)
    self._state.active_calls = len(self._active_calls)
    return self._state
```

**Changes to `start()`, `stop()`, `pause()`, `resume()`:**

When called on a remote proxy, forward the command via Redis pub/sub instead of executing locally:

```python
async def stop(self) -> DialerState:
    if getattr(self, '_is_remote_proxy', False):
        # Publish stop command via Redis — the owning instance will handle it
        self._store.publish_event("dialer_command", {
            "command": "stop",
            "rep_id": self._rep_id,
        }, source_instance=self._instance_id)
        # Return current Redis state (will update when owner processes command)
        return self.get_state()

    # ... existing local stop logic ...
```

The owning instance's pub/sub listener picks up the command and executes it locally on the actual session.

**Considerations:**
- The Redis state is synced every ~10s from the dialing loop — so status polling may lag by up to 10s
- Commands (stop/pause/resume) via pub/sub add ~50ms latency vs direct in-memory calls
- This is acceptable for the dialer use case (reps don't need sub-second status accuracy)

### Phase 3: Scale to Multiple ECS Tasks (Low Risk, High Value)

**Goal:** Run `desired_count=2` (or more) for the backend ECS service.

**Prerequisites:** Phase 1 (sticky sessions) must be deployed first.

**Changes:**
- Update `desired_count` in ECS service configuration
- Adjust DB pool size: with 2 tasks × 1 worker each, `pool_size=10, max_overflow=20` per task = 60 total connections (well within RDS limits)
- Keep Uvicorn at 1 worker per task (the dialing loop requires single-process affinity)

```bash
# Scale to 2 tasks
AWS_PROFILE=AdministratorAccess-101248947959 aws ecs update-service \
  --cluster clearpath-prod \
  --service clearpath-backend \
  --desired-count 2 \
  --region us-east-2
```

**How sessions distribute:**
- Rep A starts dialer → request hits Task-1 (sticky cookie set) → dialing loop runs on Task-1
- Rep B starts dialer → request hits Task-2 (sticky cookie set) → dialing loop runs on Task-2
- Rep A's subsequent requests → ALB routes to Task-1 (cookie match) → finds local session
- Admin dashboard → whichever task → merges local + Redis snapshots from all tasks

**Failure handling:**
- Task-1 dies → Rep A's cookie still points to Task-1 → ALB detects unhealthy target → routes to Task-2
- Rep A's next request creates new session on Task-2 → `startup_dialer_recovery()` on Task-2 claims orphaned session from Redis
- Rep A may need to click "Start" again (dialing loop was on Task-1's event loop and is lost)

### Phase 4 (Future): Full Redis-Backed Dialer (High Effort, Long-Term)

**Not recommended for now.** This would involve:
- Moving the `_dialing_loop()` out of FastAPI into a Celery task or dedicated worker
- Making ALL state reads go through Redis (not in-memory)
- Implementing proper distributed locking for call placement
- Handling Twilio webhook routing entirely through Redis (already partially done)

This is a much larger refactor (~2-4 weeks) and is only needed if:
- You need 5+ concurrent reps on the dialer with automatic failover
- You need the dialing loop to survive task replacements without rep intervention
- You need zero-downtime deployments with active dialer sessions

---

## Implementation Priority

| Phase | Effort | Risk | Value | Prerequisite |
|-------|--------|------|-------|--------------|
| **1. Fix ALB sticky sessions** | Small (1 middleware) | Low | High — enables horizontal scaling | None |
| **2. Redis fallback for get_state()** | Medium (~200 lines) | Medium — touches core dialer | Medium — graceful degradation when request hits wrong task | None (but Phase 1 makes it rarely needed) |
| **3. Scale to 2 ECS tasks** | Tiny (CLI command) | Low | High — doubles capacity | Phase 1 |
| **4. Full Redis-backed dialer** | Large (2-4 weeks) | High | High — true HA | Phases 1-3 |

**Recommended order:** Phase 1 → Phase 3 → Phase 2 → Phase 4 (only if needed)

Phase 1 + 3 together give you 2x capacity with minimal code changes. Phase 2 adds resilience for edge cases where sticky sessions fail (task replacement, cookie expiry). Phase 4 is only needed for enterprise-grade HA.

---

## DB Connection Pool Sizing

| Config | Tasks | Workers/Task | Pool/Worker | Max Total | Notes |
|--------|-------|-------------|-------------|-----------|-------|
| Current | 1 | 1 | 10+20=30 | 30 | Exhausts under load |
| Phase 3 (2 tasks) | 2 | 1 | 10+20=30 | 60 | 2x capacity, within RDS limits |
| Phase 3 (3 tasks) | 3 | 1 | 7+13=20 | 60 | Same total, more distributed |

RDS `db.t3.medium` supports ~80 max connections. With Celery workers also connecting (~5-10 connections), keep total backend connections under 60.

---

## Monitoring

After scaling, monitor these CloudWatch metrics:
- **ALB `RequestCount` per target** — verify requests are balanced across tasks
- **ALB `StickySession` metrics** — verify cookie-based routing is working
- **ECS `CPUUtilization` per task** — verify load is distributed
- **RDS `DatabaseConnections`** — ensure total connections stay under limit
- **Custom: `dialer:active_reps` cardinality** — number of concurrent dialer sessions

---

## Files Reference

| File | Role in Scaling |
|------|----------------|
| `app/main.py` | Sticky session middleware (Phase 1), startup recovery |
| `app/services/auto_dialer_service.py` | Session manager, Redis proxy (Phase 2) |
| `app/services/dialer_redis_store.py` | Already complete — no changes needed |
| `app/routes/auto_dialer/my.py` | REST endpoints — uses `get_rep_dialer_session_sync()` |
| `app/routes/auto_dialer/webhooks.py` | Already has Redis fallback for cross-instance calls |
| `app/routes/admin_ws_api.py` | Already has Redis pub/sub for cross-instance broadcasts |
| `ecs-task-defs/clearpath-backend.json` | DB pool tuning for multi-task |
| `nginx/nginx-ecs.conf` | No changes needed — proxies to localhost:8000 |
