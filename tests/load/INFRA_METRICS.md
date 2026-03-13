# Infrastructure Metrics Collection

Observability into backend internals (DB pool, Redis, Celery) during load test runs.

## How It Works

1. **Backend endpoint** (`GET /internal/metrics`) exposes real-time stats
2. **Locust collector** polls that endpoint every 15s during a load test
3. **Report generator** turns the collected time-series into a markdown summary

## Enabling the Endpoint

The metrics endpoint is gated behind an env var and disabled by default:

```bash
ENABLE_INTERNAL_METRICS=true
```

This is already set in `docker-compose.load-test.yml` and `.github/workflows/load-test.yml`. For local development:

```bash
ENABLE_INTERNAL_METRICS=true uvicorn app.main:app --reload
curl http://127.0.0.1:8000/internal/metrics
```

## What Gets Collected

| Section | Metrics | Source |
|---------|---------|--------|
| DB Pool | `checked_out`, `checked_in`, `overflow`, `pool_exhaustion_pct` | `engine.pool` (in-memory, zero I/O) |
| Redis | `hit_rate_pct`, `keyspace_hits/misses`, `ops_per_sec`, `used_memory`, `connected_clients`, `evicted_keys` | `client.info(section=...)` |
| Celery | `worker_count`, `total_active`, `total_reserved`, per-worker breakdown | `celery_app.control.inspect()` (cached 10s TTL) |

## Files

| File | Purpose |
|------|---------|
| `app/routes/internal_metrics_api.py` | `GET /internal/metrics` endpoint |
| `tests/load/scenarios/infra_metrics.py` | Locust collector (`fixed_count=1`, `weight=0`) |
| `tests/load/reports/generate_infra_report.py` | Markdown report generator |
| `tests/load/common/config.py` | Alert thresholds (`DB_POOL_EXHAUSTION_WARNING_PCT`, etc.) |

## Running a Load Test with Metrics

```bash
# 1. Start the backend with metrics enabled
ENABLE_INTERNAL_METRICS=true uvicorn app.main:app

# 2. Run the full suite (collector is included automatically)
PYTHONPATH=. locust -f tests/load/scenarios/full_suite.py \
  --headless --host http://127.0.0.1:8000 \
  --users 10 --spawn-rate 5 --run-time 1m

# 3. Generate the report
python -m tests.load.reports.generate_infra_report
```

Output:
- `tests/load/reports/infra_metrics.json` — raw time-series snapshots
- `tests/load/reports/infra_metrics_report.md` — formatted summary with alerts

## Alert Thresholds

| Metric | Threshold | Defined In |
|--------|-----------|------------|
| DB pool exhaustion | > 80% | `config.py`, `generate_infra_report.py` |
| Redis hit rate | < 90% | `config.py`, `generate_infra_report.py` |
| Celery queue depth | > 50 | `config.py` |
