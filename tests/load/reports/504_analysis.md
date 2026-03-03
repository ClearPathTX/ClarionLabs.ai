# 504 Gateway Timeout Analysis Report

**Date**: 2026-03-02
**Test**: Dashboard scenario — 50 users, 5-minute run, localhost
**Result**: 376 of 1,168 requests timed out (32.2% failure rate)

---

## Executive Summary

All 504 errors hit the 60-second gateway timeout ceiling across every endpoint,
including `/health`. This confirms **worker starvation** — the server cannot
process requests fast enough, so they queue until the upstream timeout fires.
The root cause is a combination of a single Uvicorn worker, synchronous
blocking DB calls, and an N+1 query pattern in the timeseries endpoint.

---

## Test Data

| Endpoint | Requests | 504s | Failure % | Median | Max |
|---|---|---|---|---|---|
| /analytics/kpis | 400 | 124 | 31.0% | 2.3s | 60s |
| /analytics/campaigns | 247 | 80 | 32.4% | 2.4s | 60s |
| /analytics/timeseries | 243 | 77 | 31.7% | 2.3s | 60s |
| /analytics/facilities | 177 | 60 | 33.9% | 2.3s | 60s |
| /health | 101 | 35 | 34.7% | 1.5s | 92s |
| **Aggregated** | **1,168** | **376** | **32.2%** | **2.3s** | **92s** |

Key observation: `/health` (a single `SELECT 1`) has the same ~34% failure rate
as complex analytics endpoints. This rules out slow queries as the sole cause
and points to infrastructure-level exhaustion.

---

## Root Causes (ranked by severity)

### 1. Single Uvicorn Worker

**File**: `Dockerfile:70`
```
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

No `--workers` flag — defaults to **1 worker**. A single async event loop
serves all 50 concurrent users. Since the analytics endpoints make synchronous
(blocking) DB calls, each request monopolises the event loop until the query
returns. Subsequent requests queue behind it.

**Why it's single-worker**: `docker-compose.yml:161` notes
*"single worker, required for in-memory dialer state"* — the auto-dialer
holds state in process memory, preventing multi-worker deployment.

**Impact**: Primary cause of 504s. At 50 concurrent users with ~2 s average
response time, the queue grows faster than it drains.

### 2. Synchronous Database Access Blocking the Event Loop

**File**: `app/routes/analytics_api.py`

All analytics routes are declared `async def` but execute synchronous
SQLAlchemy queries via `db.query(...)`. In a single-worker Uvicorn process this
blocks the event loop — no other request can be processed while a query is
in-flight.

Endpoint query counts per request (uncached):
- `/analytics/kpis`: 10+ serial queries (leads, VOB, admissions, ads, trends)
- `/analytics/campaigns`: 8+ queries (aggregation + sub-queries)
- `/analytics/timeseries`: 12+ queries (see N+1 below)
- `/analytics/facilities`: 1 main query + in-memory grouping

### 3. N+1 Query Pattern in Timeseries

**File**: `app/routes/analytics_api.py` (approx. lines 792–806)
```python
results = query.all()          # 1 query — fetch date rows
for row in results:
    cost_query = db.query(     # N queries — one per date!
        func.sum(KeywordPerformance.cost_micros)
    ).filter(...)
```

For a 30-day date range this fires 31 queries. Under load with 50 users this
becomes ~1,500 queries per second just from timeseries.

### 4. DB Connection Pool Saturation

**File**: `app/db/session.py:21-28`
```python
POOL_SETTINGS = {
    "pool_size": 20,       # idle connections
    "max_overflow": 30,    # burst connections
    "pool_timeout": 10,    # seconds to wait for a connection
}
```

Total capacity: 50 connections. At 50 concurrent users with 10+ queries each,
connections are held longer than new requests arrive. When the pool is
exhausted, threads block for up to 10 s on `pool_timeout` before raising, which
further compounds the event-loop stall.

### 5. Middleware Overhead on Every Request

**File**: `app/middleware/activity_tracking.py`

Every request traverses:
1. **IP block check** — `is_ip_blocked()` (Redis call)
2. **Rate-limit check** — multiple Redis calls per bucket
3. **Presence update** — `redis_client.setex()` + `sadd()` (synchronous)
4. **Activity queue** — Celery task submission

These add 20–100 ms per request. At 50 concurrent users this totals
1–5 s of accumulated overhead per second, reducing effective throughput.

### 6. Missing Nginx Timeouts for Analytics

**File**: `nginx/nginx.conf:121-131`
```nginx
location ~ ^/analytics/(.+)$ {
    proxy_pass http://backend;
    # NO proxy_read_timeout — falls through to 60 s default
}
```

Other endpoints set explicit timeouts (e.g., prospector: 600 s, meta: 60 s),
but analytics relies on the nginx default. The ALB layer returns 504 at 60 s.

### 7. Uncached Expensive Endpoints

- `/analytics/kpis` — cached (5 min TTL)
- `/analytics/campaigns` — cached (10 min TTL)
- `/analytics/timeseries` — **NOT cached**
- `/analytics/facilities` — **NOT cached**

Under load-test conditions with uniform parameters, the uncached endpoints
take the full DB hit on every request.

---

## Recommendations

### Critical — implement first

| # | Change | File | Expected Impact |
|---|---|---|---|
| 1 | **Add `--workers 4`** to Uvicorn CMD | `Dockerfile:70` | Reduces 504 rate from ~32% to <5%. Requires resolving in-memory dialer state (move to Redis). |
| 2 | **Fix N+1 in timeseries** — single JOIN instead of loop | `analytics_api.py:792-806` | 70-80% latency reduction for timeseries; ~30 queries → 1. |
| 3 | **Set `proxy_read_timeout 30s`** on analytics locations | `nginx/nginx.conf:121-131`, `nginx-ecs.conf:111-120` | Fail fast at 30 s instead of waiting 60 s. Surfaces issues sooner. |

### High Priority — week 1

| # | Change | File | Expected Impact |
|---|---|---|---|
| 4 | **Cache timeseries & facilities** (5-10 min TTL) | `analytics_api.py` | Eliminates repeated heavy queries under sustained load. |
| 5 | **Increase pool to `pool_size=40, max_overflow=60`** | `app/db/session.py:21-28` | Doubles connection headroom. Verify RDS `max_connections` supports it. |
| 6 | **Make presence update async** — push to Celery instead of inline Redis | `activity_tracking.py:95-96` | Removes 20-50 ms of synchronous Redis per request. |

### Medium Priority — week 2-3

| # | Change | Expected Impact |
|---|---|---|
| 7 | Consolidate KPI queries using `CASE` expressions (10 queries → 2-3) | 60-70% fewer DB round-trips per KPI request. |
| 8 | Add composite indexes on `(organization_id, date)` for analytics tables | Faster scans for date-range aggregation. |
| 9 | Cache JWT decode result per request in middleware | Removes repeated crypto overhead. |

### Architectural — longer term

| # | Change | Expected Impact |
|---|---|---|
| 10 | **Move dialer state to Redis** so backend can run multiple workers | Removes the single-worker constraint entirely. |
| 11 | **Switch to async SQLAlchemy + asyncpg** | Non-blocking DB I/O; single worker can handle 100+ concurrent users. |
| 12 | Add request batching endpoint (`/analytics/dashboard`) that returns kpis + campaigns + timeseries in one call | Reduces HTTP overhead and connection churn from frontend. |

---

## Quick-Win Estimates

Implementing items 1-3 alone should bring the failure rate from **32% → <2%**
and the median latency from **2.3 s → <500 ms** at 50 concurrent users.

Adding items 4-6 provides headroom to support the full target of
**100 concurrent dashboard users** with p95 < 500 ms.