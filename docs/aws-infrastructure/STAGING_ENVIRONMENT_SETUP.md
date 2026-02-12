# ClearPath Staging Environment Setup

> **Goal:** Create an isolated staging environment so changes can be validated before deploying to production.

**Created:** 2026-02-12
**Status:** Not Started
**Estimated Time:** 2-3 hours
**Estimated Added Cost:** ~$60-70/month

---

## What's Already In Place

| Resource | Status | Details |
|----------|--------|---------|
| DNS | Done | `staging.clarionlabs.ai` CNAME → `clearpath-alb` |
| ALB | Done | `clearpath-alb` with HTTPS listener + ACM wildcard cert (`*.clarionlabs.ai`) |
| Target Group | Done | `clearpath-backend-tg` (currently pointing to prod services) |
| VPC / Subnets | Done | Same private subnets as production |
| Security Groups | Done | Same ECS SG as production |
| ECR Repos | Done | Can hold `:staging` tagged images alongside `:latest` |
| Secrets Manager | Partial | `clearpath/prod/env` exists; need a staging copy |

---

## What Needs To Be Created

### 1. Staging Database

Create a separate database on the same RDS instance (no extra cost):

```bash
# Connect to RDS via ECS Exec or psql
psql -h clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com -U postgres

CREATE DATABASE clearpath_app_db_staging OWNER postgres;
```

Then run migrations against it:
```bash
aws ecs run-task \
  --cluster clearpath-prod \
  --task-definition clearpath-backend-staging \
  --overrides '{"containerOverrides":[{"name":"backend","command":["alembic","upgrade","head"]},{"name":"nginx","command":["echo","skip"]}]}' \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}"
```

> **Note:** The marketing database (`clarion_postgres`) can be shared between prod and staging since it's read-only from the app's perspective.

---

### 2. Staging Secrets

Create a copy of the production secret with staging-specific values:

```bash
# Export current prod secret (redact/modify as needed)
aws secretsmanager get-secret-value \
  --secret-id clearpath/prod/env \
  --query SecretString --output text | python3 -c "
import json, sys
s = json.load(sys.stdin)
# Override DB to staging
s['APP_DB_NAME'] = 'clearpath_app_db_staging'
print(json.dumps(s))
" > /tmp/staging-secrets.json

# Create staging secret
aws secretsmanager create-secret \
  --name clearpath/staging/env \
  --secret-string file:///tmp/staging-secrets.json \
  --region us-east-2

# Clean up
rm /tmp/staging-secrets.json
```

---

### 3. Staging Task Definitions

Create 4 staging task definitions. They mirror production but with:
- Image tags: `:staging` instead of `:latest`
- Secrets: `clearpath/staging/env` instead of `clearpath/prod/env`
- Smaller resource allocation (cost savings)
- `ALLOWED_ORIGINS` includes `https://staging.clarionlabs.ai`

**Files to create in `ecs-task-defs/`:**

| File | Family | CPU | Memory | Notes |
|------|--------|-----|--------|-------|
| `clearpath-backend-staging.json` | `clearpath-backend-staging` | 512 | 1024 | Backend + nginx sidecar, `:staging` images |
| `clearpath-celery-staging.json` | `clearpath-celery-staging` | 512 | 1024 | FARGATE (not SPOT for reliability) |
| `clearpath-celery-beat-staging.json` | `clearpath-celery-beat-staging` | 256 | 512 | Exactly 1 task |
| `clearpath-frontend-staging.json` | `clearpath-frontend-staging` | 256 | 512 | `:staging` image |

Key differences from production task definitions:
```
Image tags:       :staging (not :latest)
Secrets ARN:      clearpath/staging/env (not clearpath/prod/env)
ALLOWED_ORIGINS:  https://staging.clarionlabs.ai
ENVIRONMENT:      staging
DB_POOL_SIZE:     3 (smaller)
DB_MAX_OVERFLOW:  5 (smaller)
```

---

### 4. Staging ECS Services

Create 4 services in the same `clearpath-prod` cluster:

```bash
# Backend (register with staging target group)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-backend-staging \
  --task-definition clearpath-backend-staging \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}" \
  --load-balancers "targetGroupArn=arn:aws:elasticloadbalancing:us-east-2:101248947959:targetgroup/clearpath-backend-tg/07b076e45f5aa828,containerName=nginx,containerPort=80" \
  --deployment-configuration "maximumPercent=200,minimumHealthyPercent=100"

# Celery worker (1 task, no auto-scaling)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-celery-staging \
  --task-definition clearpath-celery-staging \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}"

# Celery beat (exactly 1)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-celery-beat-staging \
  --task-definition clearpath-celery-beat-staging \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}"

# Frontend (with service discovery - needs separate registration)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-frontend-staging \
  --task-definition clearpath-frontend-staging \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}" \
  --service-registries "registryArn=<staging-service-discovery-arn>"
```

> **Note:** The staging frontend needs its own Cloud Map service discovery registration (e.g., `frontend-staging.clearpath.local`) so the staging nginx sidecar routes to the staging frontend, not production.

---

### 5. Retarget Staging ALB

Currently the staging target group (`clearpath-backend-tg`) is registered with production backend tasks. After creating the staging backend service (step 4), **deregister production** from the staging TG and let the staging service register itself.

Update the production backend service to remove the staging TG:
```bash
aws ecs update-service \
  --cluster clearpath-prod \
  --service clearpath-backend \
  --load-balancers "[{\"targetGroupArn\":\"arn:aws:elasticloadbalancing:us-east-2:101248947959:targetgroup/clearpath-prod-tg/d9251a33a3293b2a\",\"containerName\":\"nginx\",\"containerPort\":80}]"
```

---

### 6. Staging Service Discovery

Create a separate service discovery entry for the staging frontend:

```bash
aws servicediscovery create-service \
  --name frontend-staging \
  --namespace-id <clearpath.local-namespace-id> \
  --dns-config "NamespaceId=<ns-id>,DnsRecords=[{Type=A,TTL=10}]" \
  --health-check-custom-config FailureThreshold=1
```

The staging nginx sidecar Dockerfile needs to point to `frontend-staging.clearpath.local` instead of `frontend.clearpath.local`.

---

## Deploy Workflow

Once staging is set up, the deploy-before-production workflow is:

```
1. Build images with changes
2. Tag as :staging, push to ECR
3. Update staging task definitions → ECS rolls out new tasks
4. Test at staging.clarionlabs.ai
5. If good: re-tag :staging as :latest, push to ECR
6. Update production task definitions → ECS rolls out new tasks
```

### Quick Deploy Commands

```bash
# --- Deploy to Staging ---
# Build
docker build -t 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:staging -f Dockerfile .
docker build -t 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/nginx:staging -f Dockerfile.nginx .
docker build -t 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:staging -f Dockerfile.celery .
# Frontend built separately (see deploy.sh)

# Push
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:staging
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/nginx:staging
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:staging

# Force new deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-backend-staging --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-celery-staging --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-celery-beat-staging --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-frontend-staging --force-new-deployment

# --- Promote to Production ---
# Re-tag staging images as latest
docker pull 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:staging
docker tag 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:staging 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest
# Repeat for nginx, celery-worker, frontend

# Force new deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-backend --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-celery --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-celery-beat --force-new-deployment
aws ecs update-service --cluster clearpath-prod --service clearpath-frontend --force-new-deployment
```

---

## Cost Breakdown (Staging Addition)

| Service | Specs | Monthly Cost |
|---------|-------|-------------|
| Backend + Nginx (staging) | 1 task, 0.5 vCPU, 1GB | ~$18 |
| Celery Worker (staging) | 1 task, 0.5 vCPU, 1GB | ~$18 |
| Celery Beat (staging) | 1 task, 0.25 vCPU, 0.5GB | ~$10 |
| Frontend (staging) | 1 task, 0.25 vCPU, 0.5GB | ~$10 |
| Database | Same RDS, separate DB | $0 |
| Redis | Shared ElastiCache | $0 |
| **Total** | | **~$56/month** |

> **Cost optimization:** Scale staging services to 0 when not in use (`aws ecs update-service --desired-count 0`). Only spin up when deploying/testing changes.

---

## Checklist

- [ ] Create `clearpath_app_db_staging` database on RDS
- [ ] Create `clearpath/staging/env` secret in Secrets Manager
- [ ] Create staging service discovery entry (`frontend-staging.clearpath.local`)
- [ ] Create staging nginx Dockerfile variant (points to `frontend-staging.clearpath.local`)
- [ ] Build and push `:staging` tagged images (backend, nginx, celery-worker, frontend)
- [ ] Create 4 staging task definitions (in `ecs-task-defs/`)
- [ ] Register staging task definitions
- [ ] Deregister production from staging target group
- [ ] Create 4 staging ECS services
- [ ] Run Alembic migrations against staging DB
- [ ] Verify `staging.clarionlabs.ai` loads correctly
- [ ] Test full deploy workflow (staging → production promotion)

---

## Key Resource IDs

| Resource | ID / ARN |
|----------|----------|
| ECS Cluster | `clearpath-prod` |
| Staging ALB | `clearpath-alb` |
| Staging TG | `clearpath-backend-tg` (ARN: `...targetgroup/clearpath-backend-tg/07b076e45f5aa828`) |
| Prod TG | `clearpath-prod-tg` (ARN: `...targetgroup/clearpath-prod-tg/d9251a33a3293b2a`) |
| Private Subnets | `subnet-089b98fccbc590247`, `subnet-08d4c54a342129324` |
| ECS SG | `sg-093af133e442f1a78` |
| Secrets (prod) | `clearpath/prod/env-Sw2Iqp` |
| Secrets (staging) | `clearpath/staging/env` (to be created) |
| Service Discovery NS | `clearpath.local` |