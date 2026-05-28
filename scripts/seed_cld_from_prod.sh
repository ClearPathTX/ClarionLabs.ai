#!/usr/bin/env bash
# Seed local call_level_data from prod for the internal organization.
#
# The local DB clone (created 2026-05-19) deliberately excludes the giant
# fact tables — call_level_data is one of them — so the Settings →
# Facilities → CTM section shows an empty state locally. This script pulls
# a slice of call_level_data from prod RDS, restores it into the local
# clarion-postgres-local container, and prints a summary of the distinct
# tracking_sources now available.
#
# Usage:
#   ./scripts/seed_cld_from_prod.sh                 # default: last 90 days
#   ./scripts/seed_cld_from_prod.sh 30              # last 30 days
#   ./scripts/seed_cld_from_prod.sh 365 <org_id>    # custom org
#
# Requirements:
#   - .env.prod.backup at repo root with POSTGRES_SERVER / POSTGRES_USER /
#     POSTGRES_PASSWORD / POSTGRES_DB pointing at prod RDS.
#   - pg_dump binary on PATH. Major version should match prod (Postgres 14+).
#   - clarion-postgres-local docker container running.
#
# Safety:
#   - Prod creds are read from .env.prod.backup and exported only into the
#     child pg_dump process — never echoed or logged.
#   - Reads only. No writes to prod.
#   - Local table is TRUNCATEd before restore so re-runs are idempotent.

set -euo pipefail

DAYS="${1:-90}"
ORG_ID="${2:-00000000-0000-4000-a000-000000000001}"
# Prefer .env.prod.backup when present (the documented pattern); fall
# back to .env when the user has already swapped prod creds into the
# main env file.
if [[ -f ".env.prod.backup" ]]; then
  ENV_FILE=".env.prod.backup"
elif [[ -f ".env" ]]; then
  ENV_FILE=".env"
else
  ENV_FILE=".env.prod.backup"  # will fail the existence check below
fi
LOCAL_CONTAINER="clarion-crm-postgres-local"
LOCAL_DB="clarion_postgres"
LOCAL_USER="postgres"
DUMP_FILE="/tmp/cld_seed_$(date +%Y%m%d_%H%M%S).sql"

# ---------------------------------------------------------------------------
# Pre-flight checks
# ---------------------------------------------------------------------------

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: $ENV_FILE not found. Create it with the prod RDS connection." >&2
  exit 1
fi

if ! docker ps --format '{{.Names}}' | grep -q "^${LOCAL_CONTAINER}$"; then
  echo "ERROR: container '$LOCAL_CONTAINER' is not running." >&2
  echo "  docker-compose up -d" >&2
  exit 1
fi

# Validate DAYS is a positive integer (prevents SQL injection into --where).
if ! [[ "$DAYS" =~ ^[0-9]+$ ]] || [[ "$DAYS" -le 0 ]]; then
  echo "ERROR: days argument must be a positive integer (got '$DAYS')." >&2
  exit 1
fi

# Validate ORG_ID looks like a UUID (prevents SQL injection).
if ! [[ "$ORG_ID" =~ ^[0-9a-f-]{36}$ ]]; then
  echo "ERROR: org_id must be a UUID (got '$ORG_ID')." >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# Read prod creds from .env.prod.backup
# ---------------------------------------------------------------------------

# Pull only the keys we need — never echo PASSWORD.
# dotenv convention: when the same key appears twice the LAST one wins.
# Use `tail -1` so a file with both local + prod entries (the user's
# `.env` after swapping prod creds in) picks up prod.
PROD_HOST=$(grep -E '^POSTGRES_SERVER=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '"')
PROD_USER=$(grep -E '^POSTGRES_USER=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '"')
PROD_DB=$(grep -E '^POSTGRES_DB=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '"')
PROD_PORT=$(grep -E '^POSTGRES_PORT=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '"')
PROD_PORT="${PROD_PORT:-5432}"
PROD_PW=$(grep -E '^POSTGRES_PASSWORD=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d '"')

if [[ -z "$PROD_HOST" || -z "$PROD_USER" || -z "$PROD_DB" || -z "$PROD_PW" ]]; then
  echo "ERROR: $ENV_FILE missing one of POSTGRES_SERVER / POSTGRES_USER / POSTGRES_DB / POSTGRES_PASSWORD." >&2
  exit 1
fi

# Don't seed from a non-prod host accidentally.
if [[ "$PROD_HOST" == *localhost* || "$PROD_HOST" == *clarion-postgres-local* ]]; then
  echo "ERROR: $ENV_FILE POSTGRES_SERVER points at a local host ($PROD_HOST). Aborting." >&2
  exit 1
fi

echo "→ Source:      ${PROD_USER}@${PROD_HOST}:${PROD_PORT}/${PROD_DB}"
echo "→ Window:      last $DAYS days"
echo "→ Org:         $ORG_ID"
echo "→ Target:      ${LOCAL_CONTAINER} (${LOCAL_DB})"
echo "→ Dump file:   $DUMP_FILE"
echo

# ---------------------------------------------------------------------------
# Dump from prod (data-only, filtered)
# ---------------------------------------------------------------------------

WHERE_CLAUSE="organization_id='$ORG_ID' AND call_datetime > NOW() - INTERVAL '$DAYS days'"
CONTAINER_DUMP_PATH="/tmp/cld_seed.csv"

# Run psql via the local Postgres container — saves installing a client
# on the Mac. The container can reach prod RDS via its public hostname.
echo "→ Dumping call_level_data from prod (WHERE $WHERE_CLAUSE)…"
docker exec -e PGPASSWORD="$PROD_PW" "$LOCAL_CONTAINER" psql \
  -h "$PROD_HOST" \
  -p "$PROD_PORT" \
  -U "$PROD_USER" \
  -d "$PROD_DB" \
  -c "\\copy (SELECT * FROM call_level_data WHERE $WHERE_CLAUSE) TO '$CONTAINER_DUMP_PATH' WITH CSV"

# Copy the dump back to the host so the row count + filesize summary works.
docker cp "$LOCAL_CONTAINER:$CONTAINER_DUMP_PATH" "$DUMP_FILE"
ROW_COUNT=$(wc -l < "$DUMP_FILE" | tr -d ' ')
echo "  wrote $DUMP_FILE ($ROW_COUNT rows)"

# ---------------------------------------------------------------------------
# Restore into local
# ---------------------------------------------------------------------------

echo "→ Truncating local call_level_data…"
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d "$LOCAL_DB" \
  -c "TRUNCATE call_level_data" >/dev/null

echo "→ Restoring rows from $CONTAINER_DUMP_PATH (already in container)…"
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d "$LOCAL_DB" \
  -c "\\copy call_level_data FROM '$CONTAINER_DUMP_PATH' WITH CSV" >/dev/null

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

echo
echo "→ Summary:"
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d "$LOCAL_DB" -c "
SELECT
  COUNT(*) AS rows,
  COUNT(DISTINCT tracking_source) AS distinct_sources,
  MIN(call_datetime) AS earliest_call,
  MAX(call_datetime) AS latest_call
FROM call_level_data
WHERE organization_id = '$ORG_ID';
"

echo "→ Top 10 tracking_sources:"
docker exec "$LOCAL_CONTAINER" psql -U "$LOCAL_USER" -d "$LOCAL_DB" -c "
SELECT
  tracking_source,
  COUNT(*) AS calls,
  MAX(call_datetime) AS last_call
FROM call_level_data
WHERE organization_id = '$ORG_ID'
  AND tracking_source IS NOT NULL
  AND tracking_source <> ''
GROUP BY tracking_source
ORDER BY calls DESC
LIMIT 10;
"

# Cleanup local dump file (in-container /tmp/cld_seed.csv stays for debugging).
rm -f "$DUMP_FILE"

echo
echo "✓ Done. Refresh Settings → Facilities → CTM to see the sources."
