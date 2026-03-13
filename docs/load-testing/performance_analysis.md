# Production Load Test — Performance Analysis Report

**Date**: 2026-03-02
**Target**: https://api.clarionlabs.ai (production)
**Tool**: Locust 2.43.3
**Branch**: testing/load-and-performance-test-suite

---

## Executive Summary

Load tests were run against the **production API** in two modes: individual scenarios
(isolating each workload) and a combined full-suite run (all scenarios competing for
resources). Individual scenarios show the API handles most workloads adequately in
isolation, but the **combined full-suite run collapsed to 80% failure rate** with
widespread 504 Gateway Timeouts — confirming backend worker starvation under realistic
mixed-traffic conditions.

The LLM/AI Analyst endpoints are completely non-functional under any load (100% timeout),
and the `/fb-messenger/conversations` route returns 404 on production.

---

## Test Results Summary

### Individual Scenario Runs (50 users each, 3 min)

| Scenario | Requests | Failures | Fail % | Median | P95 | Max | Status |
|----------|----------|----------|--------|--------|-----|-----|--------|
| Dashboard | 2,302 | 0 | 0.0% | 310ms | 630ms | 1,109ms | PASS |
| CRM Leads | 3,156 | 0 | 0.0% | 740ms | 1,000ms | 1,641ms | WARN |
| Messenger | 1,383 | 443 | 32.0% | 160ms | 390ms | 890ms | FAIL* |
| AI Analyst | 157 | 157 | 100.0% | 30,000ms | 30,000ms | 30,240ms | FAIL |
| Webhooks (9 users) | 1,528 | 255 | 16.7% | 860ms | 1,200ms | 2,871ms | FAIL |

*Messenger failures are entirely from `/fb-messenger/conversations` returning 404.

### Combined Full-Suite Run (50 users, 5 min)

| Endpoint | Requests | Failures | Fail % | Primary Error |
|----------|----------|----------|--------|---------------|
| /analytics/kpis | 28 | 21 | 75.0% | 504 Gateway Timeout |
| /analytics/campaigns | 20 | 15 | 75.0% | 504 Gateway Timeout |
| /analytics/timeseries | 21 | 17 | 81.0% | 504 Gateway Timeout |
| /analytics/facilities | 4 | 4 | 100.0% | 504 Gateway Timeout |
| /crm/leads [list] | 36 | 31 | 86.1% | 504 Gateway Timeout |
| /crm/leads [create] | 16 | 15 | 93.8% | 504 Gateway Timeout |
| /crm/leads/{id} [detail] | 2 | 1 | 50.0% | 504 Gateway Timeout |
| /messenger/conversations | 41 | 28 | 68.3% | 504 Gateway Timeout |
| /fb-messenger/conversations | 34 | 34 | 100.0% | 404 Not Found |
| /llm/insights | 11 | 10 | 90.9% | ReadTimeout (30s) |
| /meta-analyst/insights | 13 | 13 | 100.0% | ReadTimeout (30s) |
| /llm/health | 3 | 0 | 0.0% | N/A (avg 132s response) |
| /meta-leads/sync | 15 | 12 | 80.0% | >1s threshold (up to 239s) |
| /health | 7 | 1 | 14.3% | Connection broken |
| **Aggregated** | **260** | **208** | **80.0%** | — |

**Key observation**: Only 260 requests completed in 5 minutes with 50 users. Under
individual scenarios, the same user count produced 1,500-3,000+ requests in 3 minutes.
The combined load causes near-total request starvation.

---

## Issues Identified

### CRITICAL — Backend Cannot Handle Mixed Concurrent Load

**Symptom**: 80% failure rate under combined 50-user load; endpoints that work fine
individually (Dashboard: 0%, CRM: 0%) show 75-94% failure when running together.

**Root Cause**: Worker starvation. The production backend likely runs with limited
Uvicorn workers. When slow endpoints (LLM at 30s+, webhooks at 1-2s) hold workers,
all other endpoints queue and hit the 60-second ALB/nginx gateway timeout.

**Evidence**: `/health` (a trivial `SELECT 1`) hit 102-second response times in the
full suite — this is impossible if workers are available and confirms infrastructure-level
exhaustion, not slow queries.

**Fix**:
1. Increase Uvicorn workers (`--workers 4` minimum, ideally `2 * CPU + 1`)
2. Requires moving in-memory dialer state to Redis (current single-worker constraint)
3. Consider separate worker pools for LLM (long-running) vs API (fast) endpoints

---

### CRITICAL — LLM Endpoints 100% Timeout (30s)

**Affected endpoints**:
- `POST /llm/insights` — 100% timeout at 30s
- `POST /meta-analyst/insights` — 100% timeout at 30s
- `GET /llm/health` — Responds but at 107-149 seconds avg

**Symptom**: Every single LLM request hits the 30-second client timeout. This is
consistent across both isolated and combined runs, meaning the LLM backend is
non-functional even under minimal load (5 concurrent users in full suite).

**Likely Root Causes**:
- LLM provider (Claude API) calls are timing out or queuing
- No request timeout configured server-side, so requests hang indefinitely
- `/llm/health` responding at 132s avg suggests the entire LLM service path is
  backed up, not just the inference call

**Fix**:
1. Add server-side timeout for LLM calls (e.g., 25s) with graceful error response
2. Investigate LLM provider connectivity from production (latency, rate limits)
3. Add circuit breaker pattern — if LLM provider is down, fail fast instead of
   holding workers for 30+ seconds
4. Verify rate limit configuration (20 req/min per user) is being enforced correctly

---

### HIGH — `/fb-messenger/conversations` Returns 404 on Production

**Symptom**: 100% of requests to `/fb-messenger/conversations` return 404 Not Found.
The route exists in source code (`app/routes/fb_messenger_api.py`, prefix `/fb-messenger`)
but is not reachable on production.

**Likely Root Causes**:
- Router not registered in production app (conditional include based on feature flag or env var)
- Route was removed or renamed in a deployment after the code was written
- Nginx/ALB not forwarding the `/fb-messenger/*` path

**Fix**: Verify the fb-messenger router is included in `app/main.py` for the production
build and that nginx forwards the path correctly.

---

### MODERATE — Webhook Processing Exceeds 1-Second Threshold

**Symptom**: 16.7% of webhook requests exceed the 1-second processing target in isolation.
In full suite, webhooks degrade catastrophically (up to 239 seconds).

**Individual scenario stats** (9 users, ~500 events/min target):
- Median: 860ms (borderline)
- P95: 1,200ms (exceeds 1s target)
- P99: 2,300ms
- Throughput achieved: 8.51 req/s (511/min — on target)

**Fix**:
1. Optimize the `/meta-leads/sync` handler — median 860ms is too close to the 1s ceiling
2. Move heavy processing to async (Celery task) and return 202 Accepted immediately
3. Under combined load, the same worker starvation issue applies — fixing worker count
   will help significantly

---

### MODERATE — CRM Lead Operations Slow Under Load

**Individual scenario**: 0% failure but P95 at 1,000ms (exceeds 500ms API threshold).

| Endpoint | Median | P95 | Max |
|----------|--------|-----|-----|
| /crm/leads [list] | 720ms | 930ms | 1,400ms |
| /crm/leads/{id} [detail] | 720ms | 960ms | 1,300ms |
| /crm/leads [create] | 880ms | 1,200ms | 1,600ms |

**Fix**:
1. Add pagination query optimization (indexes on commonly filtered columns)
2. Lead creation at 880ms median suggests synchronous side-effects (webhooks, notifications)
   that could be deferred to background tasks

---

### LOW — Dashboard P95 Exceeds 500ms Threshold

**Individual scenario**: 0% failure, functional, but P95 at 630ms (target: 500ms).

| Endpoint | Median | P95 | Max |
|----------|--------|-----|-----|
| /analytics/kpis | 330ms | 630ms | 1,000ms |
| /analytics/campaigns | 320ms | 650ms | 1,100ms |
| /analytics/timeseries | 320ms | 640ms | 1,000ms |
| /analytics/facilities | 320ms | 640ms | 1,000ms |
| /health | 170ms | 370ms | 480ms |

**Fix** (from existing 504_analysis.md):
1. Fix N+1 query in timeseries (31 queries per request → 1 JOIN)
2. Cache `/analytics/timeseries` and `/analytics/facilities` (currently uncached)
3. Consolidate KPI queries (10 serial queries → 2-3 with CASE expressions)

---

## Recommended Fix Priority

### Phase 1 — Unblock Production Scalability (Critical)

| # | Change | Impact |
|---|--------|--------|
| 1 | **Move dialer state to Redis** and increase Uvicorn to 4+ workers | Eliminates worker starvation; 80% failure → estimated <5% |
| 2 | **Add server-side timeout + circuit breaker for LLM endpoints** | Prevents LLM calls from holding workers for 30+ seconds |
| 3 | **Deploy /fb-messenger routes** to production (or remove from test if intentionally excluded) | Resolves 404 |

### Phase 2 — Meet Performance Thresholds (High)

| # | Change | Impact |
|---|--------|--------|
| 4 | Fix N+1 query in `/analytics/timeseries` | 70-80% latency reduction |
| 5 | Cache timeseries and facilities endpoints (5-10 min TTL) | Eliminates repeated heavy queries |
| 6 | Async webhook processing (return 202, process in Celery) | Webhook median from 860ms to <100ms |
| 7 | Increase DB connection pool (`pool_size=40, max_overflow=60`) | More headroom under concurrent load |

### Phase 3 — Optimization (Medium)

| # | Change | Impact |
|---|--------|--------|
| 8 | Consolidate KPI queries with CASE expressions | 60-70% fewer DB round-trips |
| 9 | Add composite indexes on `(organization_id, date)` | Faster analytics scans |
| 10 | Make middleware presence updates async (Celery) | -20-50ms per request |
| 11 | Set explicit `proxy_read_timeout 30s` on analytics in nginx | Fail fast, surface issues sooner |

### Phase 4 — Architectural (Longer Term)

| # | Change | Impact |
|---|--------|--------|
| 12 | Switch to async SQLAlchemy + asyncpg | Non-blocking DB I/O; single worker handles 100+ users |
| 13 | Add dashboard batch endpoint (`/analytics/dashboard`) | 4 HTTP calls → 1 |
| 14 | Separate worker pools (LLM vs API) via process group or service split | Isolate slow LLM from fast API traffic |

---

## Performance Targets vs Actual

| Metric | Target | Actual (isolated) | Actual (combined) | Status |
|--------|--------|-------------------|-------------------|--------|
| Dashboard P95 | <500ms | 630ms | 60,000ms | FAIL |
| Dashboard load | <2,000ms | 1,109ms max | 60,000ms | PASS isolated / FAIL combined |
| API P95 | <500ms | 1,000ms (CRM) | 60,000ms | FAIL |
| AI Analyst P95 | <10,000ms | 30,000ms | 30,000ms | FAIL |
| Webhook processing | <1,000ms | 860ms median | 239,000ms | BORDERLINE isolated / FAIL combined |
| Failure rate | <1% | 0% (dashboard) | 80% | PASS isolated / FAIL combined |

---

## Test Suite Fixes Applied (This Branch)

The following issues were found and fixed in the test suite itself:

1. **Messenger scenario produced 0 requests** — `_fetch_conversation_leads()` could crash
   `on_start()` on connection errors, preventing all tasks from running. Wrapped in
   try/except and added 15s timeout.

2. **AI Analyst `/llm/health` stats conflated with Dashboard `/health`** — Both used
   `name="/health"` in Locust stats. Renamed to `name="/llm/health"`.

3. **AI Analyst `/llm/health` missing auth header** — Endpoint requires JWT but the
   test wasn't sending it. Added `headers=self.auth_headers`.

4. **GitHub Actions workflow missing dependencies** — `python-dotenv` not installed
   (required by `config.py`), and `PYTHONPATH` not set for `tests.load.*` imports.

---

## Appendix: Test Configuration

- **Users**: 50 (individual scenarios) / 50 (full suite)
- **Spawn rate**: 5 users/second
- **Duration**: 3 min (individual) / 5 min (full suite)
- **Webhook users**: 9 (targeting 500 events/min)
- **User distribution** (full suite): Dashboard 16, CRM 12, Messenger 9, Webhooks 8, AI 5
- **Reports**: HTML + CSV per scenario, stored in `tests/load/reports/`
