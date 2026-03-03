# Load & Performance Test Suite

End-to-end load testing for the ClearPath backend using [Locust](https://locust.io/), with Prometheus + Grafana observability and infrastructure metrics collection.

## Directory Structure

```
tests/load/
├── locust.conf                     # Default Locust settings (users, spawn rate, run time)
├── seed_data.py                    # Seed DB with load-test user & org
├── INFRA_METRICS.md                # Deep-dive on infra metrics collection
│
├── common/                         # Shared utilities
│   ├── config.py                   # Thresholds, env-aware URLs, credentials
│   ├── auth.py                     # Thread-safe JWT authentication mixin
│   ├── checks.py                   # Response validation helpers
│   └── payloads.py                 # Realistic payload generators
│
├── scenarios/                      # Locust user classes
│   ├── dashboard.py                # Dashboard analytics browsing
│   ├── ai_analyst.py               # LLM-powered insights queries
│   ├── crm_leads.py                # CRM lead list / detail / create
│   ├── webhooks.py                 # Meta Lead Ads webhook simulation
│   ├── messenger.py                # Messenger conversation activity
│   ├── infra_metrics.py            # Background infra metrics collector
│   └── full_suite.py               # Combined runner with weighted distribution
│
├── reports/                        # Generated outputs (git-ignored except .gitkeep)
│   └── generate_infra_report.py    # Markdown report generator
│
docker-compose.load-test.yml        # Locust master + workers (project root)
docker-compose.monitoring.yml       # Prometheus + Grafana (project root)
monitoring/                         # Prometheus & Grafana configs (project root)
.github/workflows/load-test.yml     # CI pipeline
```

## Quick Start

### Prerequisites

- Python 3.11+ with dependencies installed (`poetry install`)
- Backend running locally or via Docker
- (Optional) Docker Desktop for containerised Locust / monitoring

### 1. Seed Test Data

```bash
LOAD_TEST_USER_PASSWORD=<your-password> python -m tests.load.seed_data
```

Creates a `loadtest@clarionlabs.ai` user and org in the database. The password is read from the `LOAD_TEST_USER_PASSWORD` env var (or `.env` file) — it is not hardcoded.

### 2. Start the Backend with Metrics Enabled

```bash
ENABLE_INTERNAL_METRICS=true uvicorn app.main:app --host 0.0.0.0 --port 8000
```

This exposes two metrics endpoints (both require API key auth via `Authorization: Bearer <API_KEY>`):
- `GET /internal/metrics` — JSON format (polled by the Locust infra collector)
- `GET /metrics` — Prometheus text format (scraped by Prometheus)

### 3. Run a Load Test

**Single scenario:**
```bash
PYTHONPATH=. locust -f tests/load/scenarios/dashboard.py \
  --headless --host http://localhost:8000 \
  --users 50 --spawn-rate 5 --run-time 5m
```

**Full suite (all scenarios, weighted):**
```bash
PYTHONPATH=. locust -f tests/load/scenarios/full_suite.py \
  --headless --host http://localhost:8000 \
  --users 50 --spawn-rate 5 --run-time 5m
```

**With Locust Web UI:**
```bash
PYTHONPATH=. locust -f tests/load/scenarios/full_suite.py --host http://localhost:8000
# Open http://localhost:8089
```

### 4. Generate Infrastructure Report

After a test run completes:

```bash
python -m tests.load.reports.generate_infra_report
```

Outputs `tests/load/reports/infra_metrics_report.md` with DB pool, Redis, and Celery analysis.

## Scenarios

| Scenario | File | Target | Key Threshold |
|----------|------|--------|---------------|
| Dashboard Analytics | `dashboard.py` | 100 concurrent users | p95 < 500ms, full load < 2s |
| AI Analyst (LLM) | `ai_analyst.py` | 50 concurrent users | p95 < 10s |
| CRM Leads | `crm_leads.py` | 1,000 queries | p95 < 500ms |
| Meta Webhooks | `webhooks.py` | 500 events/min | Processing < 1s |
| Messenger | `messenger.py` | 200 concurrent users | p95 < 500ms |
| Infra Metrics | `infra_metrics.py` | 1 instance (background) | Polls every 15s |

### Running Individual Ticket Targets

The full suite uses weighted distribution for mixed-traffic testing. To reproduce the exact concurrency targets from the ticket, run each scenario individually:

```bash
# 100 concurrent dashboard users (p95 < 500ms)
PYTHONPATH=. locust -f tests/load/scenarios/dashboard.py --headless --host http://localhost:8000 \
  --users 100 --spawn-rate 10 --run-time 5m

# 50 concurrent AI analyst queries (p95 < 10s)
PYTHONPATH=. locust -f tests/load/scenarios/ai_analyst.py --headless --host http://localhost:8000 \
  --users 50 --spawn-rate 5 --run-time 5m

# 500 webhook events/min (~9 users x 1 req/sec)
PYTHONPATH=. locust -f tests/load/scenarios/webhooks.py --headless --host http://localhost:8000 \
  --users 9 --spawn-rate 3 --run-time 5m

# 200 concurrent messenger users
PYTHONPATH=. locust -f tests/load/scenarios/messenger.py --headless --host http://localhost:8000 \
  --users 200 --spawn-rate 20 --run-time 5m

# CRM: 1000 queries (run with moderate users, accumulates over time)
PYTHONPATH=. locust -f tests/load/scenarios/crm_leads.py --headless --host http://localhost:8000 \
  --users 50 --spawn-rate 10 --run-time 5m
```

### Full Suite Weights

The `full_suite.py` runner imports all scenarios with weights that model real traffic:

| User Class | Weight | Rationale |
|------------|--------|-----------|
| DashboardUser | 10 | Most common activity |
| CRMLeadUser | 8 | Frequent lead operations |
| MessengerUser | 6 | Active messaging |
| MetaWebhookUser | 5 | Steady webhook ingestion |
| AIAnalystUser | 3 | Expensive LLM calls |
| InfraMetricsCollector | 0 | Background only, not weighted |

## Docker Compose

### Locust (distributed load generation)

```bash
docker-compose -f docker-compose.yml -f docker-compose.load-test.yml up --scale locust-worker=4
```

- **Locust Web UI:** http://localhost:8089
- Automatically sets `ENABLE_INTERNAL_METRICS=true`

### Prometheus + Grafana (performance dashboard)

```bash
docker-compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

- **Grafana:** http://localhost:3001 (admin / clarion-loadtest)
- **Prometheus:** http://localhost:9090

The Grafana dashboard ("ClearPath Load Test Overview") is pre-provisioned with 15 panels across 5 rows:

| Row | Panels |
|-----|--------|
| HTTP Performance | Request rate, latency p50/p95/p99, error rate %, in-progress requests |
| DB Connection Pool | Connections checked out, pool exhaustion % gauge, pool overview (stacked) |
| Redis Cache | Hit rate % gauge, ops/sec, memory usage, connected clients |
| Celery Workers | Worker count, active tasks, reserved tasks |
| Top Endpoints | Table of slowest endpoints by p95 latency |

### Full Stack (backend + Locust + monitoring)

```bash
# Start backend + monitoring
docker-compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d

# Start Locust workers
docker-compose -f docker-compose.yml -f docker-compose.load-test.yml up --scale locust-worker=4
```

## CI/CD Integration

The GitHub Actions workflow (`.github/workflows/load-test.yml`) runs the full suite against staging on demand or on schedule. It:

1. Seeds test data
2. Runs the full suite with infrastructure metrics collection
3. Generates HTML and infrastructure reports
4. Uploads reports as build artifacts

## Performance Thresholds

All thresholds are defined in `tests/load/common/config.py`:

### Response Time

| Metric | Threshold |
|--------|-----------|
| General API p95 | < 500ms |
| Dashboard full load | < 2,000ms |
| AI Analyst (LLM) p95 | < 10,000ms |
| Webhook processing | < 1,000ms |

### Infrastructure

| Metric | Alert When |
|--------|------------|
| DB pool exhaustion | > 80% |
| Redis hit rate | < 90% |
| Celery queue depth | > 50 tasks |

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LOAD_TEST_ENV` | `local` | Target environment (`local` or `staging`) |
| `LOAD_TEST_LOCAL_URL` | `http://localhost:8000` | Local backend URL |
| `LOAD_TEST_STAGING_URL` | `https://api-staging.clarionlabs.ai` | Staging backend URL |
| `LOAD_TEST_USER_EMAIL` | `loadtest@clarionlabs.ai` | Test user email |
| `LOAD_TEST_USER_PASSWORD` | — | Test user password |
| `LOAD_TEST_API_KEY` | — | API key for webhook endpoints |
| `ENABLE_INTERNAL_METRICS` | `false` | Enables `/metrics` and `/internal/metrics` endpoints |

### locust.conf Defaults

The `locust.conf` file provides defaults that can be overridden via CLI flags:
- 50 users, 5/sec spawn rate, 5-minute run time
- HTML report + CSV stats output to `tests/load/reports/`

## Architecture Notes

- **Shared JWT token:** All Locust users share a single JWT via `AuthMixin` to avoid triggering login rate limits. Token refresh is thread-safe.
- **Payload diversity:** `payloads.py` generates randomised but realistic data (names, phone numbers, LLM queries) to exercise varied code paths while keeping LLM costs low.
- **Graceful 429 handling:** AI analyst scenarios treat HTTP 429 (rate limited) as success — rate limiting working correctly is a pass.
- **Zero production impact:** All metrics endpoints and middleware are gated behind `ENABLE_INTERNAL_METRICS`. The monitoring Docker Compose is an override file that doesn't touch the main compose.
