# ClearPath Staging Environment Setup

> **Goal:** Create an isolated staging environment so changes can be validated before deploying to production.

**Created:** 2026-02-12
**Updated:** 2026-02-12
**Status:** Ready to deploy
**Estimated Added Cost:** ~$56/month (or $0 when scaled to 0)
**Setup Script:** `scripts/setup-staging-environment.sh`

---

## What's Already In Place

| Resource | Status | Details |
|----------|--------|---------|
| DNS | Done | `staging.clarionlabs.ai` CNAME → `clearpath-alb` |
| ALB | Done | `clearpath-alb` with HTTPS listener + ACM wildcard cert (`*.clarionlabs.ai`) |
| Target Group | Done | `clearpath-backend-tg` (ARN: `...targetgroup/clearpath-backend-tg/07b076e45f5aa828`) |
| VPC / Subnets | Done | Same private subnets as production |
| Security Groups | Done | Same ECS SG as production |
| ECR Repos | Done | Hold `:staging` tagged images alongside `:latest` |
| EFS (ML Models) | Done | Shared with production (read-only models) |
| Task Definitions | Done | 4 JSON files in `ecs-task-defs/` |
| Dockerfile.nginx | Done | Parameterized with `FRONTEND_HOST` build arg |

---

## Architecture: Staging vs Production Isolation

```
Production                          Staging
──────────                          ───────
clarionlabs.ai                      staging.clarionlabs.ai
  → Old ALB (retargeted)              → clearpath-alb
    → clearpath-prod-tg                  → clearpath-backend-tg
      → ECS backend (nginx+backend)       → ECS backend-staging (nginx+backend)
        → frontend.clearpath.local          → frontend-staging.clearpath.local
        → clarion_postgres                   → clarion_postgres_staging
        → Redis DB 0                        → Redis DB 1
        → /ecs/clearpath-backend            → /ecs/clearpath-backend-staging
```

**Shared resources** (no extra cost): RDS instance, ElastiCache Redis, EFS, ECR repos, VPC/subnets/SGs, IAM roles.

**Isolated per environment:** Database name, Redis DB number, CloudWatch log groups, Cloud Map service discovery, ECS services, Secrets Manager secret.

---

## Key Differences from Production

| Setting | Production | Staging |
|---------|-----------|---------|
| Image tags | `:latest` | `:staging` |
| `ENVIRONMENT` | `production` | `staging` |
| `POSTGRES_DB` / `APP_DB_NAME` | `clarion_postgres` | `clarion_postgres_staging` |
| Redis DB | `/0` | `/1` |
| `ALLOWED_ORIGINS` | `clarionlabs.ai,www.clarionlabs.ai,staging.clarionlabs.ai` | `staging.clarionlabs.ai` |
| `FRONTEND_URL` | `https://www.clarionlabs.ai` | `https://staging.clarionlabs.ai` |
| `TWILIO_WEBHOOK_BASE_URL` | `https://www.clarionlabs.ai/api/v1/outbound-calling` | `https://staging.clarionlabs.ai/api/v1/outbound-calling` |
| Secrets | `clearpath/prod/env` | `clearpath/staging/env` |
| Backend CPU/Memory | 1 vCPU / 2 GB | 0.5 vCPU / 1 GB |
| `DB_POOL_SIZE` | 5 | 3 (backend) / 2 (celery) |
| Log groups | `/ecs/clearpath-*` | `/ecs/clearpath-*-staging` |
| Service discovery | `frontend.clearpath.local` | `frontend-staging.clearpath.local` |
| Nginx sidecar | `FRONTEND_HOST=frontend.clearpath.local` | `FRONTEND_HOST=frontend-staging.clearpath.local` |

---

## Setup Script

The setup script handles all 10 steps automatically:

```bash
chmod +x scripts/setup-staging-environment.sh
./scripts/setup-staging-environment.sh
```

**What the script does:**

| Step | Action | Notes |
|------|--------|-------|
| 1 | Create staging database | Prompts you to run `CREATE DATABASE` via ECS Exec or psql |
| 2 | Create staging secrets | Clones prod secret, overrides `APP_DB_NAME` |
| 3 | Create CloudWatch log groups | 5 groups with 14-day retention |
| 4 | Create Cloud Map service discovery | `frontend-staging.clearpath.local` |
| 5 | Build and push `:staging` images | All 4 images (backend, nginx, celery, frontend) |
| 6 | Register task definitions | Injects actual secret ARN into task defs |
| 7 | Clean staging target group | Verifies staging TG is ready |
| 8 | Create ECS services | 4 services with ECS Exec enabled |
| 9 | Run Alembic migrations | One-off task against staging DB |
| 10 | Verify | Checks service health + endpoint |

**Prerequisites:**
- AWS CLI v2 configured with appropriate permissions
- Docker running locally
- `jq` installed (`brew install jq`)
- Staging database created (step 1 prompts for this)

---

## Task Definitions

4 staging task definitions in `ecs-task-defs/`:

| File | Family | CPU | Memory | Key Config |
|------|--------|-----|--------|------------|
| `clearpath-backend-staging.json` | `clearpath-backend-staging` | 0.5 vCPU | 1 GB | Backend + nginx sidecar, EFS mount, staging secrets |
| `clearpath-celery-staging.json` | `clearpath-celery-staging` | 0.5 vCPU | 1 GB | FARGATE (not SPOT), `stopTimeout: 120` |
| `clearpath-celery-beat-staging.json` | `clearpath-celery-beat-staging` | 0.25 vCPU | 0.5 GB | Beat command override, exactly 1 task |
| `clearpath-frontend-staging.json` | `clearpath-frontend-staging` | 0.25 vCPU | 0.5 GB | Built with `VITE_API_URL=https://staging.clarionlabs.ai` |

---

## Nginx Sidecar: FRONTEND_HOST Build Arg

The `Dockerfile.nginx` accepts a build arg to control which frontend service to proxy to:

```bash
# Production (default)
docker build -f Dockerfile.nginx .

# Staging
docker build --build-arg FRONTEND_HOST=frontend-staging.clearpath.local -f Dockerfile.nginx .
```

This ensures the staging nginx sidecar routes to `frontend-staging.clearpath.local` instead of `frontend.clearpath.local`, so staging traffic never hits the production frontend.

---

## Deploy Workflow

### Option A: GitHub Actions (Recommended)

Go to **Actions > Deploy to ECS** in GitHub and click **Run workflow**:

| Input | Staging | Production |
|-------|---------|------------|
| Environment | `staging` | `production` |
| Services | `all` (or `backend`, `celery`, `frontend`) | `all` |
| Skip build | `false` (builds new images) | `false` |

The workflow builds images, pushes to ECR with the correct tag (`:staging` or `:latest`), forces new ECS deployments, waits for stabilization, and runs a health check.

### Option B: Local Deploy Script

For emergencies or debugging when GitHub Actions is unavailable:

```bash
# Deploy all services to staging
./scripts/deploy-ecs.sh --env staging

# Deploy only backend to staging, then wait for stabilization
./scripts/deploy-ecs.sh --env staging --service backend --wait

# Deploy to production
./scripts/deploy-ecs.sh --env production

# Skip build (just force new deployment with existing images)
./scripts/deploy-ecs.sh --env staging --skip-build
```

> **Note:** The frontend and nginx images bake in environment-specific URLs at build time (`VITE_API_URL` and `FRONTEND_HOST`), so each environment gets its own build. Backend and celery images use runtime environment variables.

---

## Cost Savings: Scale to Zero

Scale staging services to 0 when not in use (reduces cost to $0):

```bash
# Scale down (saves ~$56/month)
for svc in clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging clearpath-frontend-staging; do
  aws ecs update-service --cluster clearpath-prod --service $svc --desired-count 0 --region us-east-2
done

# Scale back up
for svc in clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging clearpath-frontend-staging; do
  aws ecs update-service --cluster clearpath-prod --service $svc --desired-count 1 --region us-east-2
done
```

---

## Cost Breakdown

| Service | Specs | Monthly Cost |
|---------|-------|-------------|
| Backend + Nginx (staging) | 1 task, 0.5 vCPU, 1GB | ~$18 |
| Celery Worker (staging) | 1 task, 0.5 vCPU, 1GB | ~$18 |
| Celery Beat (staging) | 1 task, 0.25 vCPU, 0.5GB | ~$10 |
| Frontend (staging) | 1 task, 0.25 vCPU, 0.5GB | ~$10 |
| Database | Same RDS, separate DB | $0 |
| Redis | Shared ElastiCache, DB 1 | $0 |
| CloudWatch Logs | 14-day retention | ~$1 |
| **Total (always on)** | | **~$57/month** |
| **Total (scaled to 0)** | | **~$0/month** |

---

## Checklist

- [x] Create `clarion_postgres_staging` database on RDS
- [x] Copy production data to staging (`pg_dump | psql`)
- [ ] Create `clearpath/staging/env` secret in Secrets Manager
- [ ] Create CloudWatch log groups (5 staging groups, 14-day retention)
- [ ] Create staging Cloud Map entry (`frontend-staging.clearpath.local`)
- [ ] Build and push `:staging` tagged images (backend, nginx, celery-worker, frontend)
- [ ] Register 4 staging task definitions
- [ ] Create 4 staging ECS services
- [ ] Run Alembic migrations against staging DB
- [ ] Verify `staging.clarionlabs.ai` loads correctly
- [ ] Test deploy workflow (staging → production promotion)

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
| Secrets (staging) | `clearpath/staging/env` (created by setup script) |
| Service Discovery NS | `clearpath.local` |
| Service Discovery (prod) | `frontend.clearpath.local` |
| Service Discovery (staging) | `frontend-staging.clearpath.local` (created by setup script) |
| Redis (prod) | `rediss://master.clearpath-redis....:6379/0` |
| Redis (staging) | `rediss://master.clearpath-redis....:6379/1` |
