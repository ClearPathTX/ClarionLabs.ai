# Disaster Recovery Runbook

**Last Updated:** 2026-02-24
**Owner:** ClearPath Engineering Team
**AWS Account:** 101248947959 (us-east-2)

---

## 1. Infrastructure Overview

### RDS Instances

| Instance | Database | Engine | Class | Storage | Purpose |
|---|---|---|---|---|---|
| `clarion-postgres` | `clarion_postgres` | Postgres 15.12 | db.r6g.large | 20 GB gp2 | **Primary production** — all app data |
| `clarionarv` | — | Postgres 17.4 | db.t4g.micro | 20 GB gp2 | Secondary/staging |

### Backup Configuration

| Setting | `clarion-postgres` | `clarionarv` |
|---|---|---|
| Automated Backups | Enabled | Enabled |
| Retention Period | 30 days | 7 days |
| Backup Window | 03:00–04:00 UTC | 03:16–03:46 UTC |
| Encryption | Yes (at rest) | Yes (at rest) |
| Deletion Protection | ON | OFF |
| Multi-AZ | OFF | OFF |
| Cross-Region Replication | None | None |

### ECS Services (cluster: `clearpath-prod`)

| Service | Purpose |
|---|---|
| `clearpath-backend` | FastAPI application |
| `clearpath-celery` | Celery workers |
| `clearpath-celery-beat` | Celery scheduler |
| `clearpath-backend-staging` | Staging backend |
| `clearpath-celery-staging` | Staging workers |
| `clearpath-celery-beat-staging` | Staging scheduler |
| `meta-ads-worker` | Meta Ads data sync |
| `meta-ads-beat` | Meta Ads scheduler |

---

## 2. RTO & RPO Targets

| Metric | Target | Current Status |
|---|---|---|
| **RPO** (Recovery Point Objective) | < 5 minutes | **MET** — RDS continuous backup, latest restorable ~5 min |
| **RTO** (Recovery Time Objective) | < 1 hour | **Estimated 15–30 min** — PITR restore + ECS repoint |

---

## 3. Recovery Procedures

### 3.1 Point-in-Time Recovery (PITR)

Use this when you need to restore the database to a specific moment (e.g., after accidental data deletion or corruption).

**Prerequisites:** IAM user with `rds:RestoreDBInstanceToPointInTime`, `rds:DescribeDBInstances`

```bash
# Step 1: Check latest restorable time
aws rds describe-db-instances \
  --db-instance-identifier clarion-postgres \
  --query 'DBInstances[0].LatestRestorableTime' \
  --output text

# Step 2: Restore to a specific point in time
# Replace TIMESTAMP with ISO 8601 format (e.g., 2026-02-24T20:00:00Z)
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier clarion-postgres \
  --target-db-instance-identifier clarion-postgres-recovery \
  --restore-time TIMESTAMP \
  --db-instance-class db.r6g.large \
  --no-multi-az \
  --publicly-accessible

# Step 3: Wait for instance to become available (~10-15 min)
aws rds wait db-instance-available \
  --db-instance-identifier clarion-postgres-recovery

# Step 4: Get the new endpoint
aws rds describe-db-instances \
  --db-instance-identifier clarion-postgres-recovery \
  --query 'DBInstances[0].Endpoint.Address' \
  --output text

# Step 5: Verify data integrity (connect and spot-check)
psql -h <NEW_ENDPOINT> -U postgres -d clarion_postgres -c "
  SELECT COUNT(*) FROM users;
  SELECT COUNT(*) FROM power_dialer_leads;
  SELECT COUNT(*) FROM organizations;
"

# Step 6: Update application to use new endpoint
# Option A: Update .env POSTGRES_SERVER and redeploy ECS services
# Option B: Rename the instances (swap endpoints)

# Step 7: Clean up old instance (once verified)
aws rds delete-db-instance \
  --db-instance-identifier clarion-postgres-recovery \
  --skip-final-snapshot
```

**Previous PITR Test:** Successfully executed on 2026-02-11 (restored `clarion-postgres` to 21:45:00, verified, then deleted recovery instance).

### 3.2 Snapshot Restore

Use this when restoring from a specific daily backup snapshot.

```bash
# Step 1: List available snapshots
aws rds describe-db-snapshots \
  --db-instance-identifier clarion-postgres \
  --snapshot-type automated \
  --query 'DBSnapshots[*].[DBSnapshotIdentifier,SnapshotCreateTime,Status]' \
  --output table

# Step 2: Restore from snapshot
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier clarion-postgres-from-snapshot \
  --db-snapshot-identifier rds:clarion-postgres-2026-02-24-03-14 \
  --db-instance-class db.r6g.large \
  --no-multi-az \
  --publicly-accessible

# Step 3: Wait and verify (same as PITR steps 3-7)
```

### 3.3 Alembic Migration Rollback

Use this when a bad migration was applied to production.

```bash
# Step 1: Check current migration version
PGPASSWORD=<password> psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com \
  -U postgres -d clarion_postgres \
  -c "SELECT version_num FROM alembic_version;"

# Step 2: Downgrade one step
alembic downgrade -1

# Step 3: Or downgrade to a specific revision
alembic downgrade <revision_id>

# Step 4: Verify
alembic current
```

### 3.4 ECS Service Recovery

Use this when backend services are down or misbehaving.

```bash
# Force redeploy all services with latest image
aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-celery --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-celery-beat --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service meta-ads-worker --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service meta-ads-beat --force-new-deployment

# Check service status
aws ecs describe-services --cluster clearpath-prod \
  --services clearpath-backend clearpath-celery \
  --query 'services[*].[serviceName,status,runningCount,desiredCount]' \
  --output table
```

---

## 4. Monthly Backup Drill Checklist

Perform this drill on the **first Monday of each month**.

- [ ] Verify automated backups are running (check RDS events for last 7 days)
- [ ] Confirm backup retention periods are correct (30 days for production)
- [ ] Perform PITR restore to a test instance
- [ ] Connect to restored instance and verify data integrity:
  - [ ] Row counts match production (within 24 hours)
  - [ ] Sample queries return expected data
  - [ ] No schema drift (compare table list)
- [ ] Delete test restore instance
- [ ] Document drill results and any issues found
- [ ] Update this runbook if procedures have changed

```bash
# Quick drill commands
aws rds describe-events --source-type db-instance --duration 10080 \
  --query 'Events[?contains(Message, `Backing up`) || contains(Message, `Finished DB Instance backup`)].[Date,SourceIdentifier,Message]' \
  --output table
```

---

## 5. Known Gaps & Deferred Items

| Gap | Risk | Decision |
|---|---|---|
| No Multi-AZ | Single-AZ failure = downtime during failover | Deferred — cost vs. current traffic volume |
| No cross-region replication | Regional outage = extended downtime | Deferred — us-east-2 regional risk accepted |
| Both instances publicly accessible | Network attack surface | Acceptable for dev workflow; lock down via security groups |
| `clarionarv` deletion protection OFF | Accidental deletion risk | **Fix immediately** (see Section 6) |
| `clarionarv` 7-day retention | Limited recovery window | **Fix immediately** (see Section 6) |
| No CloudWatch backup alarms | Silent backup failures | **Recommended** — add monitoring |

---

## 6. Recommended Fixes

### Enable deletion protection on `clarionarv`
```bash
aws rds modify-db-instance \
  --db-instance-identifier clarionarv \
  --deletion-protection \
  --apply-immediately
```

### Increase `clarionarv` backup retention to 30 days
```bash
aws rds modify-db-instance \
  --db-instance-identifier clarionarv \
  --backup-retention-period 30 \
  --apply-immediately
```

---

## 7. Escalation

| Severity | Contact | Method |
|---|---|---|
| P1 — Production down | Kevin Rodriguez (Owner) | kevin@clearpathtx.com |
| P2 — Data integrity issue | Benjamin Castro (Engineering) | benjamin@clearpathtx.com |
| P3 — Non-critical degradation | Engineering team | ClickUp task |
