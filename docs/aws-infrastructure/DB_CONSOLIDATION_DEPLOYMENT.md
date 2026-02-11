# Database Consolidation: Production Deployment & Rollback Plan

**Branch:** `feature/multi-tenant-migration`
**Date:** 2026-02-09
**Risk Level:** Medium — data migration involved, but rollback is clean

---

## What Changed

Consolidated two PostgreSQL databases on the same RDS instance into one:

| Before | After |
|--------|-------|
| `clarion_postgres` — marketing tables (~54) | `clarion_postgres` — ALL tables (~93) |
| `clearpath_app_db` — app tables (~30) | `clearpath_app_db` — unchanged (kept as fallback) |
| Dual engines, dual sessions | Single engine, single session |
| `APP_DB_*` env vars required | Only `POSTGRES_*` env vars needed |

**Key code changes:**
- `app/db/session.py` — single engine/session, removed all dual-DB aliases
- `app/core/config.py` — removed `APP_DB_*` configuration
- `docker-compose.prod.yml` / `docker-compose.yml` — removed `APP_DB_*` env vars
- ~40 route/service/worker files — `get_marketing_db`/`get_app_db` → `get_db`
- New migrations: 032 (consolidate tables), 033 (organization models), 034 (schema alignment)
- New script: `scripts/migrate_data.py` (copies data from old DB to new)

---

## Pre-Deployment Checklist

```
[ ] 1. RDS snapshot of both databases taken
[ ] 2. Note current alembic version: should be at 031_merge_heads_and_add_security
[ ] 3. SSH into EC2 instance
[ ] 4. Pull latest code from feature/multi-tenant-migration branch
[ ] 5. Verify .env has POSTGRES_* pointing to clarion_postgres on RDS
[ ] 6. APP_DB_* env vars still present (needed for data migration script)
```

---

## Deployment Steps

### Step 1: Take RDS Snapshots (5 min)

```bash
# From your local machine (with AWS CLI configured)
aws rds create-db-snapshot \
  --db-instance-identifier YOUR_RDS_INSTANCE \
  --db-snapshot-identifier pre-consolidation-$(date +%Y%m%d-%H%M%S)

# Wait for snapshot to complete
aws rds wait db-snapshot-available \
  --db-snapshot-identifier pre-consolidation-$(date +%Y%m%d-%H%M%S)
```

### Step 2: Stop the Application (1 min)

```bash
# On EC2 instance
cd /path/to/ClarionLabs.ai
docker-compose -f docker-compose.prod.yml down
```

### Step 3: Pull Latest Code

```bash
git fetch origin
git checkout feature/multi-tenant-migration
git pull origin feature/multi-tenant-migration
```

### Step 4: Run Alembic Migrations (2 min)

The production `clarion_postgres` already has tables from migrations 001-031. Migrations 032-034 add the app tables and fix schema mismatches.

```bash
# Verify current migration state
docker-compose -f docker-compose.prod.yml run --rm backend \
  alembic current

# Should show: 031_merge_heads_and_add_security (head)

# Run new migrations
docker-compose -f docker-compose.prod.yml run --rm backend \
  alembic upgrade head

# Should apply: 032, 033, 034
```

If running alembic outside Docker:
```bash
# Set environment so alembic can connect
export $(grep -E '^POSTGRES_' .env | xargs)
alembic upgrade head
```

### Step 5: Run Data Migration (5-15 min depending on data volume)

This copies all data from `clearpath_app_db` into `clarion_postgres`. The script is idempotent — it skips tables that already have data in the target.

```bash
# Dry run first — see what would be copied
docker-compose -f docker-compose.prod.yml run --rm backend \
  python scripts/migrate_data.py --dry-run

# Review output, then execute
docker-compose -f docker-compose.prod.yml run --rm backend \
  python scripts/migrate_data.py
```

If running outside Docker (needs both DB connection strings):
```bash
python scripts/migrate_data.py \
  --source "postgresql://USER:PASS@HOST:5432/clearpath_app_db" \
  --target "postgresql://USER:PASS@HOST:5432/clarion_postgres"
```

**Expected output:** Each table shows row count copied and verification. Tables already in `clarion_postgres` (marketing tables) will be skipped.

### Step 6: Rebuild and Start Application (5 min)

```bash
# Rebuild with new code (no APP_DB_* vars needed anymore)
docker-compose -f docker-compose.prod.yml build --no-cache backend celery

# Start everything
docker-compose -f docker-compose.prod.yml up -d
```

### Step 7: Verify (5 min)

```bash
# Health check
curl -f https://www.clarionlabs.ai/api/health

# Check logs for errors
docker logs clearpath-backend --tail 100

# Verify all services are healthy
docker-compose -f docker-compose.prod.yml ps
```

**Manual verification:**
- [ ] Login works (Users table in consolidated DB)
- [ ] Dashboard loads Google Ads data (marketing tables)
- [ ] Auto-dialer lead list loads (power_dialer_leads table)
- [ ] CRM data visible
- [ ] Celery tasks running (check celery logs)

---

## Rollback Plan

The old `clearpath_app_db` database is **NOT deleted** during this migration. All original data remains intact. Rollback is clean.

### Quick Rollback (< 5 min)

If something goes wrong after deployment:

```bash
# 1. Stop the app
docker-compose -f docker-compose.prod.yml down

# 2. Switch back to main branch (pre-consolidation code)
git checkout main
git pull origin main

# 3. Rebuild and restart
docker-compose -f docker-compose.prod.yml build --no-cache backend celery
docker-compose -f docker-compose.prod.yml up -d
```

**Why this works:** The `main` branch still has dual-DB code with `APP_DB_*` config. As long as `clearpath_app_db` is untouched (which it is — we only copied FROM it, never modified it), the old code will work exactly as before. The `.env` file on the server still has `APP_DB_*` vars.

### Full Rollback from RDS Snapshot

If the migration corrupted `clarion_postgres` data:

```bash
# 1. Stop the app
docker-compose -f docker-compose.prod.yml down

# 2. Restore RDS from snapshot (via AWS Console or CLI)
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier YOUR_RDS_INSTANCE-restored \
  --db-snapshot-identifier pre-consolidation-TIMESTAMP

# 3. Update .env to point to restored instance (if endpoint changed)
# 4. Switch to main branch and restart
git checkout main
docker-compose -f docker-compose.prod.yml up -d
```

### Rollback Alembic Only

If you need to keep the new code but undo the migrations:

```bash
# Downgrade back to 031 (removes 032, 033, 034 tables)
docker-compose -f docker-compose.prod.yml run --rm backend \
  alembic downgrade 031_merge_heads_and_add_security
```

Note: This drops the newly-created tables in `clarion_postgres` but does NOT undo the data migration. The copied data would be lost. The original data in `clearpath_app_db` remains safe.

---

## Post-Deployment Cleanup (After Validation Period)

After 1-2 weeks of stable production with the consolidated DB:

1. **Remove `APP_DB_*` from `.env`** — no longer needed
2. **Merge branch to main** — `feature/multi-tenant-migration` → `main`
3. **Consider dropping `clearpath_app_db`** — only after thorough validation
   ```sql
   -- DON'T DO THIS until fully validated
   -- DROP DATABASE clearpath_app_db;
   ```
4. **Take a fresh RDS snapshot** as new baseline

---

## Migration Summary

| Component | Status |
|-----------|--------|
| Local dev docker-compose | Tested |
| Single engine/session refactor | Complete |
| Alembic migrations (032-034) | Tested locally |
| Data migration script | Tested locally |
| Docker image build | Tested |
| App startup (586 endpoints) | Verified |
| Health check | Verified |
| Rollback procedure | Documented |
| `clearpath_app_db` preserved | Yes — untouched |
