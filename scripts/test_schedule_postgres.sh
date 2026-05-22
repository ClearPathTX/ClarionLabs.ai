#!/usr/bin/env bash
# Run the Schedule module test suite against a real Postgres instance.
#
# Use this before deploying the schedule module to production to catch
# Postgres-specific issues SQLite tests miss:
#   - Partial unique indexes (schedule_drop_requests "one pending per slot")
#   - SELECT … FOR UPDATE concurrency on claim_slot
#   - JSONB semantics on schedule_event_logs.payload
#   - Real FK CASCADE / SET NULL behavior under deletes
#
# Usage:
#   SCHEDULE_TEST_PG_URL='postgresql://user:pass@host:5432/scratch_db' \
#     ./scripts/test_schedule_postgres.sh
#
# The script targets a SCRATCH database — it will drop/recreate the
# schedule tables on every test. NEVER point it at production or staging
# data. Use a dedicated empty DB.

set -euo pipefail

: "${SCHEDULE_TEST_PG_URL:?Set SCHEDULE_TEST_PG_URL to a Postgres URL of a scratch DB}"

echo "→ Running schedule test suite against:  ${SCHEDULE_TEST_PG_URL%@*}@<host>"
echo

# Reuse the existing test runner inside the backend container so we get
# the same Python env / dependencies as production.
docker exec -w /app \
    -e SCHEDULE_TEST_DB_URL="${SCHEDULE_TEST_PG_URL}" \
    clearpath-backend \
    python -m pytest \
        tests/test_schedule_service.py \
        tests/test_schedule_recurrence.py \
        --no-header -q

echo
echo "✓ Schedule suite passes against the Postgres target. Safe to deploy."
