# ClearPath AWS ECS Migration Plan

> **Goal:** Migrate from single EC2 instance to scalable ECS Fargate architecture to eliminate disk space issues and enable auto-scaling.

**Created:** 2026-01-23
**Updated:** 2026-02-16
**Status:** Complete (Production live on ECS, EC2 terminated, all cleanup done)
**Completed:** 2026-02-12
**Cluster ARN:** `arn:aws:ecs:us-east-2:101248947959:cluster/clearpath-prod`

---

## Table of Contents

1. [Migration Scope](#migration-scope)
2. [Current Architecture](#current-architecture)
3. [Target Architecture](#target-architecture)
4. [Critical Issues & Resolutions](#critical-issues--resolutions)
5. [Migration Phases](#migration-phases)
6. [Phase 1: Immediate Cleanup](#phase-1-immediate-cleanup)
7. [Phase 2: AWS Infrastructure Setup](#phase-2-aws-infrastructure-setup)
8. [Phase 3: Containerize & Deploy to ECS](#phase-3-containerize--deploy-to-ecs)
9. [Phase 4: Cutover & Cleanup](#phase-4-cutover--cleanup)
10. [RDS Database Scaling Plan](#rds-database-scaling-plan)
11. [Cost Estimate](#cost-estimate)
12. [Rollback Plan](#rollback-plan)
13. [Verification Plan](#verification-plan)
14. [Checklist](#checklist)
15. [Post-Migration Follow-ups](#post-migration-follow-ups)

---

## Migration Scope

**In scope:** Main EC2 instance only (`18.188.30.46`) running Docker Compose with:
- FastAPI Backend
- React Frontend (nginx)
- Celery Workers (x2 replicas)
- Celery Beat
- Redis
- Nginx reverse proxy

**Out of scope (not affected):**
- **CPTS Backend ECS container** -- separate repo, separate Redis broker, separate codebase. No changes needed.
- **Meta Ads Celery Worker EC2** -- separate Redis broker, separate codebase. No changes needed.
- **AWS RDS PostgreSQL** -- already external, but **requires scaling** (see [RDS Database Scaling Plan](#rds-database-scaling-plan)). Instance is currently experiencing OOM kills and swap thrashing.

All three systems use **separate Redis brokers** and **separate codebases**, so migrating the main EC2 has zero impact on the others.

---

## Current Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     EC2 Instance (Single)                    │
│                     18.188.30.46                            │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  Docker Compose                                      │    │
│  │  ├── Nginx Reverse Proxy (SSL, ~30 location blocks) │    │
│  │  ├── FastAPI Backend (uvicorn, single worker)        │    │
│  │  ├── React Frontend (nginx serving static)           │    │
│  │  ├── Celery Worker x2 (concurrency=4 each)          │    │
│  │  ├── Celery Beat (scheduler)                         │    │
│  │  └── Redis (password-protected)                      │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                              │
│  Volumes:                                                    │
│  - ./logs:/app/logs (log files)                             │
│  - ./models:/app/models (8 ML model directories)            │
│  - ./nginx/ssl:/etc/nginx/ssl (SSL certificates)            │
│  - redis_data (persistent Redis AOF)                        │
│                                                              │
│  Issues:                                                     │
│  - Docker images accumulating (eating disk space)           │
│  - Logs growing unbounded                                   │
│  - Single point of failure                                  │
│  - Manual scaling only (increase EBS size)                  │
│  - Deployments require SSH + manual steps                   │
│  - In-memory auto-dialer state prevents multi-worker        │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
                 ┌─────────────────────────┐
                 │   AWS RDS PostgreSQL    │
                 │   (Already External)    │
                 │   clarion-postgres      │
                 │   ├── clarion_postgres  │
                 │   └── clearpath_app_db  │
                 └─────────────────────────┘
```

### Current Pain Points

| Issue | Impact |
|-------|--------|
| Docker images pile up | Disk fills up, requires manual cleanup or EBS resize |
| Logs stored locally | Disk fills up, hard to search/analyze |
| Single EC2 instance | No redundancy, downtime during deploys |
| Fixed resources | Can't scale up during high load |
| Manual deployments | Time-consuming, error-prone |
| In-memory dialer state | Backend locked to single worker; can't horizontally scale |
| ML models on local disk | 8 model directories loaded via joblib; lost on container restart |

---

## Target Architecture

```
                         ┌──────────────────┐
                         │   Route 53       │
                         │   clarionlabs.ai │
                         └────────┬─────────┘
                                  │
                         ┌────────▼─────────┐
                         │       ALB        │
                         │ (Load Balancer)  │
                         │ (ACM SSL Cert)   │
                         └────────┬─────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ▼                         ▼                         ▼
┌───────────────┐        ┌───────────────┐        ┌───────────────┐
│ ECS Fargate   │        │ ECS Fargate   │        │ ECS Fargate   │
│ Backend Task  │        │ Celery Worker │        │ Celery Beat   │
│ (nginx sidecar│        │ (x2 tasks)    │        │ (exactly 1)   │
│  + backend)   │        │               │        │               │
└───────┬───────┘        └───────┬───────┘        └───────┬───────┘
        │                         │                         │
        └─────────────────────────┼─────────────────────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ▼                         ▼                         ▼
┌───────────────┐        ┌───────────────┐        ┌───────────────┐
│ RDS Postgres  │        │ ElastiCache   │        │     EFS       │
│ (Already have)│        │   (Redis)     │        │ (ML Models)   │
└───────────────┘        └───────────────┘        └───────────────┘
                                  │
                         ┌────────┼────────┐
                         │                 │
                         ▼                 ▼
                 ┌───────────────┐ ┌───────────────┐
                 │  CloudWatch   │ │      S3       │
                 │    Logs       │ │ (Logs/Media)  │
                 └───────────────┘ └───────────────┘
```

### Benefits of Target Architecture

| Benefit | Description |
|---------|-------------|
| No disk space issues | Images in ECR, logs in CloudWatch, media in S3, models on EFS |
| Zero-downtime deploys | Rolling deployments with health checks |
| Better observability | CloudWatch dashboards, alarms, log insights |
| Simplified deployments | Push to ECR, ECS auto-deploys |
| Managed SSL | ACM auto-renewing certificates on ALB (no more manual cert files) |
| Persistent ML models | EFS mount shared across all tasks, survives restarts |

> **Note on auto-scaling:** ~~Backend auto-scaling was deferred until dialer state migration to Redis.~~ **Dialer state migrated to Redis (2026-02-13).** Backend can now scale horizontally (`desiredCount > 1`). Celery workers scale independently via CPU-based auto-scaling.

---

## Critical Issues & Resolutions

These issues were identified through codebase analysis and **must be addressed** for a successful migration.

### Issue 1: In-Memory Auto-Dialer State — RESOLVED (2026-02-13)

**File:** `app/services/auto_dialer_service.py`, `app/services/dialer_redis_store.py`

The `RepDialerSessionManager` previously held all active rep dialer sessions **entirely in memory**. Each `AutoDialerService` instance held lead queues, active calls, call history, config, and more.

**Why this broke with multiple tasks:** Twilio webhooks routed to a different ECS task than the one holding the session would lose the call event.

**Resolution (applied 2026-02-13, commit `de20649`):** All dialer state migrated to Redis via `dialer_redis_store.py`. Webhook handlers in `webhooks.py` perform Redis O(1) lookup (`get_call_from_redis`) for cross-instance call routing. When a webhook arrives at an instance that doesn't own the call in memory, it falls back to Redis-only handlers (`_handle_answered_via_redis`, `_handle_status_via_redis`, `_handle_dial_status_via_redis`) that read/write state directly.

**This unblocks:**
- Horizontal backend scaling (`desiredCount > 1`)
- Safe rolling deploys with no session loss
- ALB can route webhooks to any instance

---

### Issue 2: ML Models Loaded from Disk (BLOCKER for Fargate)

**8 ML model directories** under `./models/` are loaded via `joblib.load()`:

| Model | Directory | Loaded By |
|-------|-----------|-----------|
| Call Prediction | `./models/call_prediction/` | `app/ml/call_prediction.py` |
| Lead Prediction | `./models/lead_prediction/` | `app/ml/lead_prediction.py` |
| Meta Lead Prediction | `./models/meta_lead_prediction/` | `app/ml/meta_lead_prediction.py` |
| Meta Anomaly Detection | `./models/meta_anomaly_detection/` | `app/ml/meta_anomaly_detection.py` |
| Meta Demographic Optimizer | `./models/meta_demographic_optimizer/` | `app/ml/meta_demographic_optimizer.py` |
| Meta Creative Prediction | `./models/meta_creative_prediction/` | `app/ml/meta_creative_prediction.py` |
| Meta Fatigue Detection | `./models/meta_fatigue_detection/` | `app/ml/meta_fatigue_detection.py` |
| Model Versioning Metadata | `./models/metadata/` | `app/ml/model_versioning.py` |

Fargate has **no persistent disk**. Models disappear on container restart.

**Resolution: Use EFS (Elastic File System) mounted at `/app/models`.** Persistent shared filesystem across all ECS tasks. Models survive restarts. Celery workers that retrain models write to the same filesystem. Cost: ~$1-2/month for ~1GB.

---

### Issue 3: Log File Writes

Only **one file** writes to disk: `app/workers/call_note_analysis_tasks.py` (lines 18-21) writes to `logs/call_note_analysis.log` via loguru. All other logging goes to stdout.

**Resolution:** Remove the `logger.add("logs/...")` call before deployment. CloudWatch captures all stdout/stderr automatically.

---

### Issue 4: Nginx Routing Complexity

The `nginx/nginx.conf` has **~30 location blocks** with features ALB cannot replicate:
- Regex-based routing (`/crm/(.+)$` goes to backend, `/crm` goes to frontend)
- Method-based routing (`GET /tasks` serves frontend, `POST /tasks` goes to backend)
- WebSocket upgrade for 3 endpoints (`/ws`, `/admin/ws/dashboard`, `/rep/ws/calls`)
- Custom timeouts per route (60s to 600s)
- Security headers (CSP, HSTS, X-Frame-Options, Permissions-Policy)

**Resolution: Keep nginx as a sidecar container in the backend ECS task definition.** ALB does SSL termination only, forwards all traffic to nginx on port 80. Nginx routes to `localhost:8000` (backend) or to the frontend service. Preserves all existing routing logic exactly as-is.

**Backend task structure:**
```
Task: clearpath-backend
├── Container: nginx (port 80, ALB target)
│   └── Custom nginx image with baked-in nginx.conf
├── Container: backend (port 8000, reachable by nginx via localhost)
│   └── EFS volume at /app/models
└── Shared: awsvpc networking, CloudWatch logs
```

---

### Issue 5: WebSocket Sticky Sessions

Three WebSocket endpoints: `/ws`, `/admin/ws/dashboard`, `/rep/ws/calls`.

**Resolution:** Not an immediate problem with `desiredCount=1`. When scaling later, enable ALB sticky sessions (`stickiness.enabled=true` on the target group) so WebSocket connections stay on the same task.

---

### Issue 6: SSL Certificate Management

Currently nginx mounts `./nginx/ssl/` with manually managed cert files.

**Resolution:** Use **AWS Certificate Manager (ACM)** for free auto-renewing SSL certificates on the ALB. No more manual cert renewal. Request cert for `clarionlabs.ai` and `*.clarionlabs.ai` during Phase 2.

---

### Issue 7: ~60 Environment Variables

The backend and celery services have ~60 environment variables (see `docker-compose.prod.yml`).

**Resolution:**
- **One JSON secret in Secrets Manager** containing all sensitive values (API keys, passwords, tokens)
- **Plain environment vars in task definition** for non-sensitive config (hostnames, regions, feature flags)
- Reference individual keys from the single secret ARN using `valueFrom` in container definitions

---

### Issue 8: Resource Sizing

The original plan suggested 0.5 vCPU / 1GB. The actual `docker-compose.prod.yml` reserves `cpus=1, memory=2G` with limits of `cpus=2, memory=4G`.

**Resolution:** Use realistic sizing based on current resource reservations (see updated Cost Estimate).

---

### Issue 9: RDS Instance Under-Provisioned (ACTIVE — requires immediate action)

**Instance:** `clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com`

AWS is actively reporting OOM kills and excessive swapping on the RDS instance. This single instance hosts **both** databases (`clarion_postgres` and `clearpath_app_db`) and is the shared backbone for the backend, all Celery workers, and the CPTS backend ECS container.

**Why this is critical for the migration roadmap:**

1. **Multi-tenant architecture (in progress)** adds `organization_id` columns + indexes to every tenant-scoped table, new RLS policies evaluated per-row, new tables (organizations, audit_log), and write-heavy audit logging — all increasing memory pressure on an already failing instance.
2. **Tenant onboarding automation (next)** multiplies data volume per tenant: 3 years of Google Ads + 37 months of Meta Ads historical data per new tenant, plus daily incremental syncs. At 5-10 tenants, data volume scales 5-10x.
3. **ECS migration itself** enables Celery worker auto-scaling, which means more concurrent database connections hammering the same RDS instance.

**Resolution: Upgrade RDS before or during the ECS migration.** See the dedicated [RDS Database Scaling Plan](#rds-database-scaling-plan) section below for the immediate fix and long-term scaling roadmap.

---

### Issue 10: Network Security — Public IPs on All Tasks

The original plan used `assignPublicIp=ENABLED` on all ECS services, giving every task (including Celery workers and Beat) a public IP address. These services have no reason to be internet-reachable. A misconfigured security group rule would expose them directly to the internet.

**Resolution: Use private subnets + NAT Gateway.** Place all ECS tasks in private subnets. Only the ALB is internet-facing. Tasks reach external services (ECR, Twilio, external APIs) via a NAT Gateway. This adds ~$32/month but is standard for production workloads and provides defense-in-depth.

---

### Issue 11: FARGATE_SPOT Graceful Shutdown for Celery Workers

FARGATE_SPOT can terminate tasks with a **2-minute warning** (SIGTERM). If a Celery worker is mid-task when interrupted, the task may be lost or duplicated on retry. Without proper configuration, spot interruptions cause silent task failures.

**Resolution:**
- Set `stopTimeout: 120` in the Celery worker task definition (matches the 2-minute SPOT warning)
- Ensure Celery tasks use `acks_late=True` so interrupted tasks are retried by another worker
- Set `worker_prefetch_multiplier=1` to avoid pre-fetching tasks that would be lost on termination
- For long-running tasks (ML model training, bulk data syncs), implement checkpointing or use FARGATE (non-SPOT) capacity

---

### Issue 12: SQLAlchemy Connection Pool Configuration — RESOLVED (2026-02-13)

The RDS scaling plan covers `max_connections` at the instance level but doesn't address SQLAlchemy pool settings in the application. Each Celery worker runs `--concurrency=4` (prefork), creating 4 child processes, each with its own connection pool (default: `pool_size=5`, `max_overflow=10` = up to 15 connections per process).

**Math:** 2 Celery workers x 4 processes x 15 max connections = **120 connections** from Celery alone, plus the backend's pool. With auto-scaling to 5 workers, that's **300+ connections** — approaching the `db.t3.medium` limit of 342.

**Resolution (applied 2026-02-13):**
- Pool settings in `app/db/session.py` updated to `pool_size=20, max_overflow=30` (env-configurable via `DB_POOL_SIZE`/`DB_MAX_OVERFLOW`)
- `pool_timeout=10` (fail-fast instead of 30s default — prevents cascading failures)
- `pool_pre_ping=True` to handle stale connections after network hiccups
- Added pool monitoring via SQLAlchemy `checkout`/`checkin` event listeners — logs warnings when overflow is active
- Health check endpoint (`/health`) made resilient to pool exhaustion — returns 200 with `"database": "degraded"` instead of 503
- **Root cause fix:** Refactored endpoints that held DB connections during slow external HTTP calls (Salesforce, Meta API). Key pattern: expunge ORM objects, release connection, make HTTP calls, use short-lived `SessionLocal()` for updates
- Monitor connection count via RDS Performance Insights
- Consider RDS Proxy or PgBouncer sidecar if connection count becomes a bottleneck at scale

---

### Issue 13: Redis TLS Compatibility

Switching from `redis://` (local) to `rediss://` (ElastiCache with TLS) isn't just a URL change. Both the application Redis client and Celery's broker transport need explicit SSL configuration.

**Resolution:**
- Verify the `redis` Python package version supports SSL (v4.0+ recommended)
- Add Celery broker SSL settings in the app configuration:
  ```python
  import ssl
  broker_use_ssl = {'ssl_cert_reqs': ssl.CERT_REQUIRED}
  ```
- Test Redis TLS connectivity from a container in the same VPC before deploying all services
- Update both `REDIS_URL` and `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` to use `rediss://`

---

### Issue 14: Pre-Cutover Testing Strategy (Webhooks + CORS)

**Webhook testing:** External services (Twilio, Salesforce, Meta, Zapier) are configured to send webhooks to `https://clarionlabs.ai/...`. They won't reach the ALB DNS during pre-cutover testing without reconfiguration.

**CORS testing:** The backend's `ALLOWED_ORIGINS` is set to `https://clarionlabs.ai`. Browser requests from the ALB DNS (`clearpath-alb-xxx.elb.amazonaws.com`) will fail CORS checks.

**Resolution:**
- **Test subdomain:** Create a CNAME `ecs-test.clarionlabs.ai` pointed at the ALB for pre-cutover testing. The ACM wildcard cert (`*.clarionlabs.ai`) already covers it.
- **Webhooks:** Configure test webhook URLs in Twilio/Salesforce dev consoles pointing to the test subdomain. Do NOT modify production webhook URLs until DNS cutover.
- **CORS:** Temporarily add `https://ecs-test.clarionlabs.ai` to `ALLOWED_ORIGINS` during testing. Remove after DNS cutover.
- **Frontend:** Build a test version of the frontend image pointing to the test subdomain API URL for pre-cutover QA. Rebuild with the production URL before DNS cutover.

---

## Migration Phases

| Phase | Description | Duration | Risk |
|-------|-------------|----------|------|
| **Phase 1** | Immediate cleanup on current EC2 | 1-2 hours | Low |
| **Phase 2** | Set up AWS infrastructure (ECR, ECS, ALB, EFS, etc.) | 1 day | Low |
| **Phase 3** | Containerize, test, deploy to ECS | 1-2 days | Medium |
| **Phase 4** | Cutover DNS, decommission EC2 | 1 hour | Medium |

**Total Estimated Time:** 3-5 days (non-rushed)

---

## Phase 1: Immediate Cleanup

> **Goal:** Free up disk space on current EC2 to buy time for migration.

### 1.1 Prune Docker Images

SSH into the server and run:

```bash
# See current disk usage
df -h

# See Docker disk usage
docker system df

# Remove unused images, containers, volumes, networks
docker system prune -a --volumes -f

# Remove images older than 7 days
docker image prune -a --filter "until=168h" -f
```

### 1.2 Clean Up Logs

```bash
# Find large log files
find /var/log -type f -size +100M 2>/dev/null
find /home/ubuntu -name "*.log" -size +100M 2>/dev/null

# Truncate large logs (keeps file but empties it)
sudo truncate -s 0 /var/log/syslog
sudo truncate -s 0 /var/log/docker.log

# Clear old journal logs
sudo journalctl --vacuum-time=3d
```

### 1.3 Set Up Log Rotation (Temporary)

Create `/etc/docker/daemon.json`:

```json
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "50m",
    "max-file": "3"
  }
}
```

Then restart Docker:
```bash
sudo systemctl restart docker
```

### 1.4 Add Cron for Weekly Cleanup

```bash
# Add to crontab
0 3 * * 0 docker system prune -a -f --filter "until=168h" >> /var/log/docker-prune.log 2>&1
```

---

## Phase 2: AWS Infrastructure Setup

> **Goal:** Create all AWS resources needed for ECS deployment.

### 2.1 Create ECR Repositories

```bash
# Backend API
aws ecr create-repository \
  --repository-name clearpath/backend \
  --region us-east-2

# Frontend
aws ecr create-repository \
  --repository-name clearpath/frontend \
  --region us-east-2

# Celery Worker
aws ecr create-repository \
  --repository-name clearpath/celery-worker \
  --region us-east-2

# Nginx sidecar (custom image with baked-in config)
aws ecr create-repository \
  --repository-name clearpath/nginx \
  --region us-east-2
```

### 2.2 Create ECS Cluster

```bash
aws ecs create-cluster \
  --cluster-name clearpath-prod \
  --capacity-providers FARGATE FARGATE_SPOT \
  --default-capacity-provider-strategy capacityProvider=FARGATE,weight=1 \
  --region us-east-2
```

### 2.3 Create ElastiCache Redis Cluster

```bash
aws elasticache create-cache-cluster \
  --cache-cluster-id clearpath-redis \
  --cache-node-type cache.t3.micro \
  --engine redis \
  --num-cache-nodes 1 \
  --region us-east-2
```

**Important:** Must be in the **same VPC** as RDS. Enable auth token and encryption in transit (TLS). Redis URLs change from `redis://:password@redis:6379/0` to `rediss://:auth-token@master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379/0` (note `rediss://` for TLS).

### 2.4 Create EFS Filesystem (NEW)

```bash
# Create filesystem
aws efs create-file-system \
  --performance-mode generalPurpose \
  --throughput-mode bursting \
  --encrypted \
  --tags Key=Name,Value=clearpath-models \
  --region us-east-2

# Create mount targets in each subnet (same VPC as RDS)
aws efs create-mount-target \
  --file-system-id fs-0ec76e6e345b8fbd8 \
  --subnet-id subnet-xxx \
  --security-groups sg-efs-xxx

aws efs create-mount-target \
  --file-system-id fs-0ec76e6e345b8fbd8 \
  --subnet-id subnet-yyy \
  --security-groups sg-efs-xxx
```

Then copy models from EC2:
```bash
# Prerequisites: install EFS utilities on EC2
sudo apt-get install -y amazon-efs-utils   # or: sudo yum install -y amazon-efs-utils

# Ensure EC2 is in the same AZ as at least one EFS mount target
# and the EC2 security group allows outbound NFS (port 2049) to clearpath-efs-sg

# Mount EFS and copy models
sudo mkdir -p /mnt/efs
sudo mount -t efs fs-0ec76e6e345b8fbd8:/ /mnt/efs
sudo cp -r /home/ubuntu/ClarionLabs.ai/models/* /mnt/efs/

# Verify
ls -la /mnt/efs/
```

### 2.5 Request ACM SSL Certificate (NEW)

```bash
aws acm request-certificate \
  --domain-name clarionlabs.ai \
  --subject-alternative-names "*.clarionlabs.ai" \
  --validation-method DNS \
  --region us-east-2
```

Validate via Route 53 DNS records. Certificate auto-renews.

### 2.6 Create Private Subnets, NAT Gateway & Security Groups (NEW)

**All ECS tasks run in private subnets** (no public IPs). Only the ALB is internet-facing. Tasks reach external services (ECR, Twilio, external APIs) via a NAT Gateway. This prevents direct internet access to backend, Celery, and Redis containers.

```bash
# Create 2 private subnets in the RDS VPC (one per AZ for ALB requirement)
aws ec2 create-subnet --vpc-id vpc-0f8a106444adaf243 --cidr-block 10.0.10.0/24 --availability-zone us-east-2a
aws ec2 create-subnet --vpc-id vpc-0f8a106444adaf243 --cidr-block 10.0.11.0/24 --availability-zone us-east-2b

# Create NAT Gateway (in a PUBLIC subnet with an Elastic IP)
aws ec2 allocate-address --domain vpc   # Note the AllocationId
aws ec2 create-nat-gateway --subnet-id subnet-public-xxx --allocation-id eipalloc-xxx

# Create route table for private subnets → NAT Gateway
aws ec2 create-route-table --vpc-id vpc-0f8a106444adaf243
aws ec2 create-route --route-table-id rtb-xxx --destination-cidr-block 0.0.0.0/0 --nat-gateway-id nat-xxx
aws ec2 associate-route-table --route-table-id rtb-xxx --subnet-id subnet-089b98fccbc590247
aws ec2 associate-route-table --route-table-id rtb-xxx --subnet-id subnet-private-2b
```

Create 4 security groups in the RDS VPC:

| Security Group | Inbound Rules |
|---------------|---------------|
| `clearpath-alb-sg` | 80/443 from 0.0.0.0/0 |
| `clearpath-ecs-sg` | 8000 from ALB SG, 80 from ALB SG |
| `clearpath-redis-sg` | 6379 from ECS SG |
| `clearpath-efs-sg` | 2049 (NFS) from ECS SG |

Update existing RDS security group: allow inbound 5432 from `clearpath-ecs-sg`.

### 2.7 Create S3 Bucket for Logs/Media

```bash
aws s3 mb s3://clearpath-logs-prod --region us-east-2
aws s3 mb s3://clearpath-media-prod --region us-east-2
```

### 2.8 Create CloudWatch Log Groups

```bash
aws logs create-log-group --log-group-name /ecs/clearpath-backend --region us-east-2
aws logs create-log-group --log-group-name /ecs/clearpath-nginx --region us-east-2
aws logs create-log-group --log-group-name /ecs/clearpath-frontend --region us-east-2
aws logs create-log-group --log-group-name /ecs/clearpath-celery --region us-east-2
aws logs create-log-group --log-group-name /ecs/clearpath-celery-beat --region us-east-2

# Set retention (30 days)
for group in backend nginx frontend celery celery-beat; do
  aws logs put-retention-policy --log-group-name /ecs/clearpath-$group --retention-in-days 30
done
```

### 2.9 Create Application Load Balancer

Via AWS Console or CLI:

1. Create ALB: `clearpath-alb`, internet-facing, in RDS VPC subnets
2. Listener: HTTPS (443) with ACM certificate from step 2.5
3. HTTP (80) listener redirecting to HTTPS
4. Target group: `clearpath-backend-tg`, port 80, health check path `/health`
5. Attach `clearpath-alb-sg` security group

> **Note:** Only one target group needed. ALB forwards everything to the nginx sidecar on port 80, which handles all routing internally.

### 2.10 Create IAM Roles

**ECS Task Execution Role:**
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecr:GetAuthorizationToken",
        "ecr:BatchCheckLayerAvailability",
        "ecr:GetDownloadUrlForLayer",
        "ecr:BatchGetImage",
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "secretsmanager:GetSecretValue"
      ],
      "Resource": "arn:aws:secretsmanager:us-east-2:*:secret:clearpath/*"
    }
  ]
}
```

**ECS Task Role (for app to access AWS services):**
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject"
      ],
      "Resource": [
        "arn:aws:s3:::clearpath-media-prod/*",
        "arn:aws:s3:::clearpath-logs-prod/*",
        "arn:aws:s3:::clarion-meta-ads-media/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "elasticfilesystem:ClientMount",
        "elasticfilesystem:ClientWrite"
      ],
      "Resource": "arn:aws:elasticfilesystem:us-east-2:*:file-system/fs-0ec76e6e345b8fbd8"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ssmmessages:CreateControlChannel",
        "ssmmessages:CreateDataChannel",
        "ssmmessages:OpenControlChannel",
        "ssmmessages:OpenDataChannel"
      ],
      "Resource": "*"
    }
  ]
}
```

> **SSM permissions** are required for ECS Exec (see 2.12). Remove after migration if interactive debugging is no longer needed.

### 2.11 Store Secrets in AWS Secrets Manager

```bash
# Store all sensitive env vars as a single JSON secret
aws secretsmanager create-secret \
  --name clearpath/prod/env \
  --secret-string file://secrets.json \
  --region us-east-2
```

Where `secrets.json` contains all sensitive values:
```json
{
  "POSTGRES_PASSWORD": "...",
  "SECRET_KEY": "...",
  "API_KEY": "...",
  "ANTHROPIC_API_KEY": "...",
  "OPENAI_API_KEY": "...",
  "TWILIO_AUTH_TOKEN": "...",
  "TWILIO_ACCOUNT_SID": "...",
  "META_ACCESS_TOKEN": "...",
  "FIREFLIES_API_KEY": "...",
  "STEDI_API_KEY": "...",
  "REDIS_PASSWORD": "...",
  "SMTP_PASSWORD": "...",
  "ZAPIER_WEBHOOK_SECRET": "...",
  "SALESFORCE_WEBHOOK_SECRET": "...",
  "SALESFORCE_PRIVATE_KEY_CONTENT": "...",
  "SALESFORCE_CONSUMER_KEY": "...",
  "SALESFORCE_CLIENT_SECRET": "...",
  "GOOGLE_ADS_CLIENT_SECRET": "...",
  "GOOGLE_ADS_REFRESH_TOKEN": "...",
  "GITHUB_TOKEN": "...",
  "VERCEL_TOKEN": "...",
  "RUNWAY_API_KEY": "...",
  "ELEVENLABS_API_KEY": "...",
  "FREEPIK_API_KEY": "..."
}
```

### 2.12 Enable ECS Exec for Debugging

Enable `ecs exec` on services to allow SSH-like access into running containers for debugging during migration:

```bash
# Usage (after services are created with --enable-execute-command in Phase 3.6):
aws ecs execute-command \
  --cluster clearpath-prod \
  --task <task-id> \
  --container backend \
  --interactive \
  --command "/bin/sh"
```

> **Note:** ECS Exec requires the SSM permissions added to the task role in 2.10. Enable `--enable-execute-command` on each service when creating them (see Phase 3.6).

---

## Phase 3: Containerize & Deploy to ECS

> **Goal:** Build images, push to ECR, create task definitions, deploy services.

### 3.1 Code Changes Before Deployment

**Remove disk-based log file (1 line):**
In `app/workers/call_note_analysis_tasks.py`, remove:
```python
logger.add("logs/call_note_analysis.log", rotation="1 MB", retention="7 days")
```

**Verify ML model paths:** Confirm all `app/ml/*.py` files use `./models/` (relative) which will resolve to the EFS mount at `/app/models`.

**Configure Redis TLS for ElastiCache:**
Verify the `redis` Python package version supports SSL (v4.0+ recommended). Add Celery broker SSL settings:
```python
# In celery configuration (app/worker.py or equivalent)
import ssl
broker_use_ssl = {'ssl_cert_reqs': ssl.CERT_REQUIRED}
result_backend_transport_options = {'ssl_cert_reqs': ssl.CERT_REQUIRED}
```
Update all Redis connection strings to use `rediss://` (double-s for TLS). Test connectivity from a container in the same VPC before deploying.

**Configure SQLAlchemy connection pools (DONE 2026-02-13):**
In `app/db/session.py`:
```python
POOL_SETTINGS = {
    "poolclass": QueuePool,
    "pool_size": int(os.environ.get("DB_POOL_SIZE", "20")),
    "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", "30")),
    "pool_timeout": 10,        # Fail fast instead of blocking 30s
    "pool_recycle": 1800,
    "pool_pre_ping": True,
}
```
Pool monitoring events log warnings when overflow connections are active. Health check (`/health`) returns 200 with degraded DB status instead of 503 when pool is exhausted.

**Add CORS flexibility for pre-cutover testing:**
Ensure `ALLOWED_ORIGINS` is read from an environment variable (not hardcoded). During testing, temporarily include `https://ecs-test.clarionlabs.ai`. Remove after DNS cutover.

### 3.2 Dockerfiles

Existing Dockerfiles are already well-structured. Key notes:

- **`Dockerfile` (backend):** Multi-stage build with Poetry. Uses non-root user. Health check included. Keep `uvicorn` single worker (required for in-memory dialer state). Copies `area_code_to_state_mapping.py` to root (required).
- **`Dockerfile.celery` (worker):** Poetry-based. Runs `celery -A app.worker worker --concurrency=4`.
- **`Front_End_UI/clearpath-ui/Dockerfile` (frontend):** Multi-stage Node build, serves via nginx:alpine.

**New: Nginx sidecar Dockerfile (`Dockerfile.nginx`):**
```dockerfile
FROM nginx:alpine
COPY nginx/nginx.conf /etc/nginx/nginx.conf
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=5s --retries=3 \
    CMD wget --no-verbose --tries=1 --spider http://127.0.0.1/health || exit 1
CMD ["nginx", "-g", "daemon off;"]
```

> **Note:** The nginx.conf will need minor edits for ECS: change `upstream frontend { server frontend:80; }` to point to the frontend ECS service's service discovery DNS name, and change `upstream backend { server backend:8000; }` to `server 127.0.0.1:8000;` (since backend is a sidecar on localhost).

### 3.3 Build and Push Images

```bash
# Login to ECR
aws ecr get-login-password --region us-east-2 | docker login --username AWS --password-stdin 101248947959.dkr.ecr.us-east-2.amazonaws.com

# Build and push backend
docker build -t clearpath/backend:latest -f Dockerfile .
docker tag clearpath/backend:latest 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest

# Build and push nginx sidecar
docker build -t clearpath/nginx:latest -f Dockerfile.nginx .
docker tag clearpath/nginx:latest 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/nginx:latest
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/nginx:latest

# Build and push celery worker
docker build -t clearpath/celery-worker:latest -f Dockerfile.celery .
docker tag clearpath/celery-worker:latest 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:latest
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:latest

# Build and push frontend
cd Front_End_UI/clearpath-ui
docker build -t clearpath/frontend:latest .
docker tag clearpath/frontend:latest 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/frontend:latest
docker push 101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/frontend:latest
```

### 3.4 Create ECS Task Definitions

**4 task definitions required:**

#### Backend + Nginx Sidecar (`ecs-task-backend.json`)

```json
{
  "family": "clearpath-backend",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "1024",
  "memory": "2048",
  "executionRoleArn": "arn:aws:iam::101248947959:role/clearpath-ecs-execution-role",
  "taskRoleArn": "arn:aws:iam::101248947959:role/clearpath-ecs-task-role",
  "volumes": [
    {
      "name": "models",
      "efsVolumeConfiguration": {
        "fileSystemId": "fs-0ec76e6e345b8fbd8",
        "transitEncryption": "ENABLED"
      }
    }
  ],
  "containerDefinitions": [
    {
      "name": "nginx",
      "image": "101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/nginx:latest",
      "essential": true,
      "portMappings": [
        { "containerPort": 80, "protocol": "tcp" }
      ],
      "dependsOn": [
        { "containerName": "backend", "condition": "HEALTHY" }
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/clearpath-nginx",
          "awslogs-region": "us-east-2",
          "awslogs-stream-prefix": "ecs"
        }
      }
    },
    {
      "name": "backend",
      "image": "101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest",
      "essential": true,
      "portMappings": [
        { "containerPort": 8000, "protocol": "tcp" }
      ],
      "mountPoints": [
        { "sourceVolume": "models", "containerPath": "/app/models" }
      ],
      "environment": [
        {"name": "ENVIRONMENT", "value": "production"},
        {"name": "POSTGRES_SERVER", "value": "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com"},
        {"name": "POSTGRES_DB", "value": "clarion_postgres"},
        {"name": "POSTGRES_USER", "value": "postgres"},
        {"name": "POSTGRES_PORT", "value": "5432"},
        {"name": "REDIS_URL", "value": "rediss://:AUTH_TOKEN@master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379/0"},
        {"name": "CELERY_BROKER_URL", "value": "rediss://:AUTH_TOKEN@master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379/0"},
        {"name": "CELERY_RESULT_BACKEND", "value": "rediss://:AUTH_TOKEN@master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379/0"},
        {"name": "ALLOWED_ORIGINS", "value": "https://clarionlabs.ai,https://www.clarionlabs.ai"},
        {"name": "FRONTEND_URL", "value": "https://www.clarionlabs.ai"},
        {"name": "AWS_REGION", "value": "us-east-2"},
        {"name": "S3_META_ADS_BUCKET", "value": "clarion-meta-ads-media"}
      ],
      "secrets": [
        {"name": "POSTGRES_PASSWORD", "valueFrom": "arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp:POSTGRES_PASSWORD::"},
        {"name": "SECRET_KEY", "valueFrom": "arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp:SECRET_KEY::"},
        {"name": "API_KEY", "valueFrom": "arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp:API_KEY::"},
        {"name": "ANTHROPIC_API_KEY", "valueFrom": "arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp:ANTHROPIC_API_KEY::"},
        {"name": "TWILIO_AUTH_TOKEN", "valueFrom": "arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp:TWILIO_AUTH_TOKEN::"},
        {"name": "TWILIO_ACCOUNT_SID", "valueFrom": "arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp:TWILIO_ACCOUNT_SID::"}
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/clearpath-backend",
          "awslogs-region": "us-east-2",
          "awslogs-stream-prefix": "ecs"
        }
      },
      "healthCheck": {
        "command": ["CMD-SHELL", "curl -f http://localhost:8000/health || exit 1"],
        "interval": 30,
        "timeout": 5,
        "retries": 3,
        "startPeriod": 60
      }
    }
  ]
}
```

> **Note:** Full env vars and secrets lists are abbreviated above. See `docker-compose.prod.yml` for complete list. All `*_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD` vars go into `secrets`. Everything else goes into `environment`.

#### Celery Worker (`ecs-task-celery.json`)

```json
{
  "family": "clearpath-celery",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "1024",
  "memory": "2048",
  "executionRoleArn": "arn:aws:iam::101248947959:role/clearpath-ecs-execution-role",
  "taskRoleArn": "arn:aws:iam::101248947959:role/clearpath-ecs-task-role",
  "volumes": [
    {
      "name": "models",
      "efsVolumeConfiguration": {
        "fileSystemId": "fs-0ec76e6e345b8fbd8",
        "transitEncryption": "ENABLED"
      }
    }
  ],
  "containerDefinitions": [
    {
      "name": "celery-worker",
      "image": "101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:latest",
      "stopTimeout": 120,
      "mountPoints": [
        { "sourceVolume": "models", "containerPath": "/app/models" }
      ],
      "environment": [
        "... same DB, Redis, API vars as backend ...",
        {"name": "CELERY_WORKER_PREFETCH_MULTIPLIER", "value": "1"}
      ],
      "secrets": ["... same secrets as backend ..."],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/clearpath-celery",
          "awslogs-region": "us-east-2",
          "awslogs-stream-prefix": "ecs"
        }
      }
    }
  ]
}
```

> **FARGATE_SPOT graceful shutdown:** `stopTimeout: 120` gives Celery 2 minutes (matching the SPOT termination warning) to finish in-progress tasks before being killed. Combined with `acks_late=True` on tasks and `prefetch_multiplier=1`, interrupted tasks are automatically retried by another worker. For long-running tasks (ML training, bulk syncs), consider using FARGATE (non-SPOT) or implementing task checkpointing.

#### Celery Beat (`ecs-task-celery-beat.json`)

Same as celery worker but with command override:
```json
{
  "family": "clearpath-celery-beat",
  "containerDefinitions": [
    {
      "name": "celery-beat",
      "command": ["celery", "-A", "app.worker", "beat", "--loglevel=info"],
      "... same image, env, secrets as celery worker ..."
    }
  ]
}
```

> **CRITICAL:** Celery Beat must run as **exactly 1 task**. Never scale. Duplicate beat instances cause duplicate scheduled tasks.

#### Frontend (`ecs-task-frontend.json`)

```json
{
  "family": "clearpath-frontend",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "256",
  "memory": "512",
  "containerDefinitions": [
    {
      "name": "frontend",
      "image": "101248947959.dkr.ecr.us-east-2.amazonaws.com/clearpath/frontend:latest",
      "portMappings": [
        { "containerPort": 80, "protocol": "tcp" }
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/clearpath-frontend",
          "awslogs-region": "us-east-2",
          "awslogs-stream-prefix": "ecs"
        }
      },
      "healthCheck": {
        "command": ["CMD-SHELL", "wget --no-verbose --tries=1 --spider http://127.0.0.1/health || exit 1"],
        "interval": 30,
        "timeout": 3,
        "retries": 3,
        "startPeriod": 10
      }
    }
  ]
}
```

### 3.5 Enable ECS Service Discovery (for nginx to find frontend)

```bash
# Create private DNS namespace
aws servicediscovery create-private-dns-namespace \
  --name clearpath.local \
  --vpc vpc-0f8a106444adaf243 \
  --region us-east-2
```

Register the frontend service so nginx can resolve `frontend.clearpath.local` to reach it.

> **DNS TTL:** Cloud Map defaults to 60s TTL. If the frontend task restarts, nginx may cache a stale IP for up to 60s. Set a low TTL (e.g., 10s) on the service discovery record and add `resolver 169.254.169.253 valid=10s;` to nginx.conf to respect it.

### 3.6 Create ECS Services

> **Note:** All services use **private subnets** (`assignPublicIp=DISABLED`). ECS tasks reach external services via the NAT Gateway created in Phase 2.6. ECS Exec is enabled on all services for debugging during migration.

```bash
# Backend service (with ALB) -- desiredCount=1 due to in-memory dialer state
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-backend \
  --task-definition clearpath-backend \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}" \
  --load-balancers "targetGroupArn=arn:aws:elasticloadbalancing:...,containerName=nginx,containerPort=80" \
  --deployment-configuration "maximumPercent=200,minimumHealthyPercent=100"

# Celery worker service (no ALB, can use FARGATE_SPOT)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-celery \
  --task-definition clearpath-celery \
  --desired-count 2 \
  --enable-execute-command \
  --capacity-provider-strategy "capacityProvider=FARGATE_SPOT,weight=1" \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}"

# Celery beat service (exactly 1, never scale)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-celery-beat \
  --task-definition clearpath-celery-beat \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}"

# Frontend service (with service discovery)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-frontend \
  --task-definition clearpath-frontend \
  --desired-count 1 \
  --launch-type FARGATE \
  --enable-execute-command \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247,subnet-08d4c54a342129324],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}" \
  --service-registries "registryArn=arn:aws:servicediscovery:..."
```

### 3.7 Configure Auto-Scaling (Celery Workers Only)

> **Note:** Backend auto-scaling is deferred until dialer state is migrated to Redis.

```bash
# Register celery workers as scalable target
aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id service/clearpath-prod/clearpath-celery \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity 1 \
  --max-capacity 5

# CPU-based scaling for celery workers
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id service/clearpath-prod/clearpath-celery \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name celery-cpu-scaling \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration '{
    "TargetValue": 70.0,
    "PredefinedMetricSpecification": {
      "PredefinedMetricType": "ECSServiceAverageCPUUtilization"
    },
    "ScaleInCooldown": 300,
    "ScaleOutCooldown": 60
  }'
```

### 3.8 Database Migrations

Run Alembic as a one-off ECS task before deploying new versions:

```bash
aws ecs run-task \
  --cluster clearpath-prod \
  --task-definition clearpath-backend \
  --overrides '{"containerOverrides":[{"name":"backend","command":["alembic","upgrade","head"]}]}' \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247],securityGroups=[sg-093af133e442f1a78],assignPublicIp=DISABLED}"
```

---

## Phase 4: Cutover & Cleanup

> **Goal:** Switch traffic to ECS, verify, decommission EC2.

### 4.1 Pre-Cutover Testing Strategy

**Set up test subdomain:** Create a CNAME record `ecs-test.clarionlabs.ai` → ALB DNS in Route 53. The ACM wildcard cert (`*.clarionlabs.ai`) already covers it. This gives you a real domain for testing without touching production DNS.

**Temporary CORS config:** Add `https://ecs-test.clarionlabs.ai` to `ALLOWED_ORIGINS` env var in the backend task definition. Remove after DNS cutover.

**Frontend test build:** Build a frontend image with `REACT_APP_API_URL=https://ecs-test.clarionlabs.ai` (or equivalent) for testing. Rebuild with the production URL before DNS cutover.

### 4.2 Test ECS Deployment

1. Access via test subdomain: `https://ecs-test.clarionlabs.ai`
2. Run smoke tests against all critical API endpoints
3. Verify Celery tasks are running (check CloudWatch logs)
4. **Test webhook endpoints using test subdomain:**
   - Configure Twilio **dev/test** webhook URLs to `https://ecs-test.clarionlabs.ai/auto-dialer/webhook/call-status` (do NOT change production webhook URLs yet)
   - Send test payloads to Salesforce DNC/status webhooks (`/salesforce/...`)
   - Send test payloads to Meta Lead Ads webhooks (`/meta-leads/...`)
   - Send test payloads to Zapier power-dialer-leads webhook (`/power-dialer-leads/...`)
5. **Test WebSocket connections:**
   - Admin dashboard (`/admin/ws/dashboard`)
   - Rep call notifications (`/rep/ws/calls`)
   - General notifications (`/ws`)
6. **Test auto-dialer session** for a test rep -- verify calls connect and webhooks route back via test subdomain
7. **Test ML model loading** -- hit prediction endpoints to confirm EFS mount works
8. **Test Redis TLS connectivity** -- verify both app Redis client and Celery broker connect successfully

### 4.3 Update DNS

In Route 53, update `clarionlabs.ai`:

```
Type: A (Alias)
Alias Target: clearpath-alb-xxx.us-east-2.elb.amazonaws.com
```

### 4.4 Monitor

Watch for 24-48 hours:
- CloudWatch metrics (CPU, memory, request count)
- Error rates in logs
- Application behavior
- Auto-dialer call quality
- Celery Beat scheduled task execution

### 4.5 Decommission EC2

Once confident:

```bash
# Stop the EC2 instance first (keep for 1 week just in case)
aws ec2 stop-instances --instance-ids i-06a9e44306bdcfe66

# After 1 week, terminate
aws ec2 terminate-instances --instance-ids i-06a9e44306bdcfe66
```

### 4.6 Clean Up

- Remove old security groups
- Delete unused EBS volumes
- Remove old SSL certificate files from repo
- Remove test subdomain DNS record (`ecs-test.clarionlabs.ai`)
- Remove test subdomain from `ALLOWED_ORIGINS`
- Rebuild frontend image with production API URL (if not done during cutover)
- Update Twilio production webhook URLs to production domain
- Update documentation

---

## RDS Database Scaling Plan

> **Status:** AWS is actively reporting OOM kills and excessive swapping. This must be addressed **before or during** the ECS migration — not after.

The RDS instance is the one piece of infrastructure shared across **all three planned initiatives** (multi-tenant architecture, tenant onboarding, and ECS migration). Scaling compute (ECS) without scaling the database creates a bottleneck that worsens as tenants are added.

### Current State

- **Instance:** `clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com` (us-east-2)
- **Databases:** `clarion_postgres` (marketing) + `clearpath_app_db` (app) — same RDS instance
- **Symptoms:** OOM kills, excessive swap (os.memory.swap.in/out > 10 KB sustained for 1+ hours)
- **Impact:** Slow queries, connection drops, degraded application performance

### Step 1: Immediate Upgrade (Do Now)

Check the current instance class in the RDS Console (Instance → Configuration → DB Instance Class), then upgrade:

| Current Instance | RAM | Upgrade To | New RAM | Monthly Cost Delta |
|-----------------|-----|-----------|---------|-------------------|
| `db.t3.micro` | 1 GB | `db.t3.medium` | 4 GB | +~$37/mo |
| `db.t3.small` | 2 GB | `db.t3.medium` | 4 GB | +~$25/mo |
| `db.t3.medium` | 4 GB | `db.t3.large` | 8 GB | +~$50/mo |

**How to apply:**
1. RDS Console → Select instance → **Modify**
2. Change DB instance class
3. Choose **Apply immediately** (causes ~5-10 min downtime for single-AZ) or schedule for maintenance window
4. Consider doing this during off-peak hours

**Minimum recommendation:** `db.t3.medium` (4 GB) to stabilize current single-tenant workload + multi-tenant migration work.

### Step 2: Enable Performance Insights (Do Now, Free)

Enable **Performance Insights** on the RDS instance to identify the queries consuming the most memory and CPU. This is free for 7 days of retention.

```bash
aws rds modify-db-instance \
  --db-instance-identifier clarion-postgres \
  --enable-performance-insights \
  --performance-insights-retention-period 7 \
  --apply-immediately
```

Use this data to identify and optimize heavy queries before adding more tenants.

### Step 3: Scaling Roadmap by Milestone

| Milestone | Tenants | Recommended Instance | RAM | Est. Monthly Cost | Why |
|-----------|---------|---------------------|-----|-------------------|-----|
| **Now** (OOM fix) | 1 | `db.t3.medium` | 4 GB | ~$50 | Stop OOM kills, support multi-tenant migration work |
| **Multi-tenant live** | 1-2 | `db.t3.large` | 8 GB | ~$100 | RLS policies + new indexes + audit logging adds memory overhead |
| **Tenant onboarding active** | 3-5 | `db.r6g.large` | 16 GB | ~$165 | Historical data imports (3yr Google + 37mo Meta per tenant), daily syncs, 5x data volume |
| **Full scale** | 5-10 | `db.r6g.xlarge` | 32 GB | ~$330 | 10x data volume, concurrent tenant syncs, full RLS, auto-scaling celery workers |

**Why `db.r6g` at 3+ tenants:** The `t3` family is burstable — it has CPU credits that deplete under sustained load (e.g., bulk historical data imports). The `r6g` (Graviton2) family is memory-optimized with consistent baseline performance, no credit exhaustion, and better price/performance for database workloads.

### Step 4: Connection Pool Sizing

As Celery workers scale on ECS, each worker opens database connections. Without limits, auto-scaling to 5 workers could exhaust RDS `max_connections`:

| Instance Class | Default max_connections | Safe Limit |
|---------------|------------------------|------------|
| `db.t3.micro` | ~87 | Not enough |
| `db.t3.small` | ~171 | Tight at 2+ workers |
| `db.t3.medium` | ~342 | OK for 1-3 tenants |
| `db.t3.large` | ~683 | OK for 3-5 tenants |
| `db.r6g.large` | ~1365 | Comfortable for 5-10 tenants |

**Recommendation:** Add a connection pooler (PgBouncer as a sidecar or RDS Proxy) if connection count becomes an issue before upgrading the instance further.

### Step 5: Multi-AZ (When Ready for Production SLA)

Currently single-AZ (one availability zone). Upgrading to Multi-AZ provides:
- Automatic failover (< 60 seconds) if the primary fails
- Near-zero downtime for future instance class upgrades (failover-based)
- Required for production SLA guarantees

**Cost:** Doubles the instance cost (standby replica in another AZ). Recommend enabling this after the ECS migration is stable and before onboarding paying tenants.

### Query Optimization Checklist

Before scaling the instance, investigate these likely memory hogs:

- [ ] **Enable Performance Insights** and identify top 5 queries by wait time
- [ ] Check for missing indexes on frequently filtered columns (`customer_id`, `campaign_id`, `account_id`, `created_at`)
- [ ] Review analytics endpoints (`analytics_api.py`, `meta_analyst_api.py`) for unbounded aggregation queries
- [ ] Check `auto_dialer_service.py` for N+1 query patterns in lead loading
- [ ] Review Celery tasks (`rep_analytics_tasks.py`, `search_term_tasks.py`) for large result sets held in memory
- [ ] Add `LIMIT` clauses to any query that could return unbounded results
- [ ] Consider `EXPLAIN ANALYZE` on slow queries visible in Performance Insights

---

## Cost Estimate

| Service | Specs | Monthly Cost (Est.) |
|---------|-------|---------------------|
| ECS Fargate (Backend + Nginx) | 1 task, 1 vCPU, 2GB | ~$35 |
| ECS Fargate (Celery Workers) | 2 tasks, 1 vCPU, 2GB each (SPOT) | ~$50 |
| ECS Fargate (Celery Beat) | 1 task, 0.25 vCPU, 0.5GB | ~$10 |
| S3 + CloudFront (Frontend) | Static SPA, CDN edge caching | ~$1 |
| ElastiCache Redis | cache.t3.micro | ~$12 |
| ALB | Per hour + LCU | ~$20 |
| EFS | ~1GB storage | ~$1 |
| CloudWatch Logs | ~10GB/month | ~$5 |
| ECR | Image storage | ~$1 |
| ACM | SSL certificate | Free |
| NAT Gateway | Per hour + data transfer | ~$32 |
| **RDS Upgrade** | **db.t3.medium → db.t3.large** | **+~$50** |
| **Total** | | **~$217/month** |

Compare to current EC2 (t3.medium + EBS) + current RDS: ~$90-110/month

**Net increase:** ~$115-135/month for managed ECS infra + ~$50/month for RDS scaling. Total investment provides: private network security, CloudWatch observability, no disk space management, and a database that won't OOM under multi-tenant load.

> **Cost optimization:** Using FARGATE_SPOT for celery workers saves ~$20/month. Frontend moved to S3+CloudFront (~$1/month vs $10 on ECS, completed 2026-02-16).

> **RDS cost scales with tenants:** At 3-5 tenants, expect to move to `db.r6g.large` (~$165/mo). At 5-10 tenants, `db.r6g.xlarge` (~$330/mo). See [RDS Database Scaling Plan](#rds-database-scaling-plan) for the full roadmap.

---

## Implementation Deviations from Original Plan

> These document where the actual migration differed from the plan above.

### DNS Cutover: ALB Retarget Instead of Route 53 Change

**Planned:** Update Route 53 A record to point to the new `clearpath-alb`.

**Actual:** Discovered GoDaddy DNS had **locked A records** (GoDaddy proxy IPs `15.197.225.128`, `3.33.251.168`) that cannot be edited or deleted, plus a `www` CNAME pointing to the old ALB (`ClarionLabs-lb-ssl-certificate`). Instead of changing DNS, we **retargeted the old ALB's HTTPS listener** to a new target group (`clearpath-prod-tg`, ARN: `arn:aws:elasticloadbalancing:us-east-2:101248947959:targetgroup/clearpath-prod-tg/d9251a33a3293b2a`) pointing at ECS. This achieved instant cutover with zero DNS propagation.

**Result:** Production uses the old ALB (old ALB SG: `sg-0418310652d34f87f`), staging uses the new ALB (`clearpath-alb`, SG: `sg-01158472f94cd29dd`). Both ALB security groups are in the ECS SG inbound rules.

### Alembic Migration Branch Fix (044/045)

**Planned:** Straightforward `alembic upgrade head` from 041.

**Actual:** Production DB had migration `044_add_tiered_learning` applied (from an orphaned git commit `d07078f` by BKClear22), but the codebase only had 042→043 branching from 041. This caused "Can't locate revision" errors. Fixed by:
1. Restoring `044_add_tiered_learning.py` from the orphaned commit
2. Creating merge migration `045_merge_043_and_044.py`
3. Applied 042 → 043 → 045 successfully

### 042 RLS Migration Fix

**Planned:** 042 creates RLS policies on all 81 listed tables.

**Actual:** The `contacts` table didn't have an `organization_id` column yet, causing `column "organization_id" does not exist` error. Fixed by adding a column existence check before creating each policy.

### Frontend Nginx Config

**Planned:** Frontend uses the existing `Front_End_UI/clearpath-ui/nginx.conf`.

**Actual:** That config had backend proxy references (`proxy_pass http://backend`) which crashed the standalone frontend container. Created a new `nginx/frontend-ecs.conf` (static-only, no backend references) and rebuilt the frontend image.

### Nginx Sidecar DNS Resolution

**Planned:** Simple `sed` to change `upstream frontend { server frontend:80; }` to Cloud Map hostname.

**Actual:** Nginx resolves `upstream` blocks at startup. If the frontend service isn't up yet, nginx crashes with "host not found". Rewrote `Dockerfile.nginx` to remove the `upstream frontend` block entirely and use variable-based `proxy_pass $frontend_url` with VPC DNS resolver (`169.254.169.253`) for lazy resolution at request time.

### ECS Security Group Self-Reference

**Planned:** Not anticipated.

**Actual:** Nginx sidecar couldn't reach the frontend service — both were in the same security group but there was no inbound rule allowing the SG to access itself. Added a self-referencing rule on `sg-093af133e442f1a78` for port 80.

### Celery Worker Count

**Planned:** `desiredCount=2` for celery workers.

**Actual:** Started with `desiredCount=1` with auto-scaling (1→4 tasks, 70% CPU target). FARGATE_SPOT capacity provider.

### Connection Pool Exhaustion Fix (2026-02-13)

**Problem:** With a single user, `submit_lead_decision` caused a complete 504 outage (`QueuePool limit of size 5 overflow 10 reached`). The endpoint held a DB connection for ~50 seconds while making 5 sequential Salesforce HTTP calls. Combined with aggressive frontend polling (3 requests every 2s), the pool was exhausted instantly.

**Fixes applied (commit `d2d9470`):**

1. **Backend — Release DB before external HTTP calls:**
   - `app/routes/auto_dialer/my.py`: `submit_lead_decision` now expunges ORM objects and uses short-lived `SessionLocal()` for post-HTTP updates
   - `app/services/salesforce_service.py`: `find_or_query_salesforce_lead_id()` no longer accepts a DB session — callers handle caching
   - `app/routes/saas_meta_api.py`: Removed unused `db: Session = Depends(get_db)` from 4 Meta API endpoints

2. **Backend — Pool capacity and monitoring:**
   - `app/db/session.py`: `pool_size=20, max_overflow=30, pool_timeout=10` (env-configurable)
   - Added `checkout`/`checkin` event listeners that log warnings when overflow is active

3. **Backend — Resilient health check:**
   - `app/main.py`: `/health` no longer uses `Depends(get_db)` — manually creates a session with try/except, returns 200 with `"database": "degraded"` on pool exhaustion (prevents ALB killing containers)

4. **Frontend — Reduce polling aggression:**
   - `AutoDialer.tsx`: Poll interval increased from 2s to 5s
   - Added `visibilitychange` listener — all polling pauses when browser tab is hidden
   - WebSocket reconnection uses exponential backoff (3s→6s→12s→...→60s max)

---

## Rollback Plan

> **Post-migration note:** EC2 `i-06a9e44306bdcfe66` was **terminated** on 2026-02-16. The old EC2 target group (`clarionlabs-tg`) and security group (`clearpath-sg-prod`) have also been deleted. EC2 rollback is no longer possible. ECS is the sole production environment.

**Current rollback strategy (ECS-only):**

1. **Service rollback:** Update ECS service to previous task definition revision (`aws ecs update-service --force-new-deployment --task-definition clearpath-backend:N`)
2. **Image rollback:** ECR retains previous image tags — redeploy the last known-good tag
3. **Data is safe:** RDS is external and not affected by ECS rollbacks
4. **Database rollback:** Run `alembic downgrade -1` as a one-off ECS task if a migration causes issues

---

## Verification Plan

After ECS deployment, **before DNS cutover** (use `ecs-test.clarionlabs.ai` test subdomain):

| # | Test | How |
|---|------|-----|
| 1 | API smoke tests | Hit test subdomain with requests to all major route prefixes |
| 2 | Redis TLS | Verify app Redis client and Celery broker both connect to ElastiCache over TLS |
| 3 | Auto-dialer session | Start a dialer session, make a test call, verify webhook callbacks via test subdomain |
| 4 | Celery Beat | Check CloudWatch logs for scheduled task output |
| 5 | ML models | Hit `/ml/` prediction endpoints, verify models load from EFS |
| 6 | Salesforce webhook | Send test payload to `/salesforce/webhook/...` via test subdomain |
| 7 | WebSocket connections | Connect to `/admin/ws/dashboard` and `/rep/ws/calls` via test subdomain |
| 8 | CloudWatch logs | Verify all 5 log groups are receiving data |
| 9 | Frontend routing | Navigate all major SPA routes, check no broken API calls (test build) |
| 10 | File uploads | Upload media via `/media/` endpoint, verify S3 storage |
| 11 | Auth flow | Login, token refresh, password reset email |
| 12 | ECS Exec | Verify `aws ecs execute-command` works for debugging access |

---

## Checklist

### Phase 1: Cleanup
- [x] SSH into EC2
- [x] Run `docker system prune -a --volumes -f`
- [x] Truncate large log files
- [x] Set up Docker log rotation (`daemon.json`)
- [x] Add weekly prune cron job
- [x] Verify disk space freed

### RDS Scaling (Do Before or During Phase 2)
- [x] Check current RDS instance class in AWS Console
- [x] Enable Performance Insights (free, 7-day retention)
- [x] Upgrade RDS instance to at least `db.t3.medium` (4 GB RAM)
- [x] Verify application reconnects after upgrade (test all endpoints)
- [x] Review top queries in Performance Insights, add missing indexes if needed — Added 7 composite indexes in migration `046_add_analytics_composite_indexes` (2026-02-16). Refactored N+1 trend loop in `analytics_api.py` (42 queries → 2 batch queries).

### Phase 2: Infrastructure
- [x] Create ECR repositories (4: backend, nginx, celery-worker, frontend)
- [x] Create ECS cluster (`clearpath-prod`)
- [x] Create ElastiCache Redis cluster (same VPC as RDS, auth + TLS enabled) — `master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379`
- [x] Create EFS filesystem + mount targets (same VPC) — `fs-0ec76e6e345b8fbd8`
- [x] Install `amazon-efs-utils` on EC2, mount EFS, copy models from EC2
- [x] Request ACM SSL certificate (clarionlabs.ai + *.clarionlabs.ai) — `arn:aws:acm:us-east-2:101248947959:certificate/8f42d70d-908c-4f27-82f2-6e2698036166`
- [x] Create private subnets (2 AZs) + NAT Gateway with route tables — `subnet-089b98fccbc590247` (2a), `subnet-08d4c54a342129324` (2b), `nat-0d9411b5fdee1f37a`
- [x] Create security groups (ALB, ECS, Redis, EFS) — ALB: `sg-01158472f94cd29dd`, ECS: `sg-093af133e442f1a78`, Redis: `sg-0bc7fa15112c38b5f`, EFS: `sg-0942c570845a755e1`
- [x] Update RDS security group (allow from ECS SG)
- [x] Create S3 buckets
- [x] Create CloudWatch log groups (5 groups, 30-day retention)
- [x] Create ALB + target group + HTTPS listener with ACM cert — `clearpath-alb` + `clearpath-backend-tg`
- [x] Create IAM roles (execution + task, include SSM permissions for ECS Exec) — `clearpath-ecs-execution-role`, `clearpath-ecs-task-role`
- [x] Store secrets in Secrets Manager (single JSON secret) — `clearpath/prod/env-Sw2Iqp`
- [x] Create service discovery namespace (`clearpath.local`) — `srv-zftd5wdkr6dd7dll`
- [x] Create test subdomain (`ecs-test.clarionlabs.ai` → ALB DNS) — later renamed to `staging.clarionlabs.ai`

### Phase 3: Deploy
- [x] Remove `logger.add("logs/...")` from `call_note_analysis_tasks.py`
- [x] Configure Redis TLS (`rediss://` URLs + Celery `broker_use_ssl` settings)
- [x] Configure SQLAlchemy connection pools (`pool_size=20`, `max_overflow=30`, `pool_timeout=10`, `pool_pre_ping=True`) — env-configurable, pool monitoring events added (2026-02-13)
- [x] Ensure `ALLOWED_ORIGINS` reads from env var (include test subdomain for testing)
- [x] Create `Dockerfile.nginx` with baked-in config — rewrote with variable-based `proxy_pass` for lazy DNS resolution
- [x] Update nginx.conf for ECS (backend = localhost, frontend = service discovery, add `resolver` directive for low TTL)
- [x] Build and push all 4 images to ECR (including test frontend build for pre-cutover QA)
- [x] Create 4 task definitions (backend+nginx, celery with `stopTimeout: 120`, celery-beat, frontend) — backend:2, celery:1, beat:1, frontend:1
- [x] Run Alembic migration as one-off ECS task — applied 042→043→045 (see deviation notes below)
- [x] Create ECS services with `--enable-execute-command` in private subnets (backend desiredCount=1, celery=1, beat=1, frontend=1)
- [x] Configure auto-scaling for celery workers only — 1→4 tasks, 70% CPU target tracking
- [x] Test Redis TLS connectivity from an ECS task
- [x] Test all endpoints via test subdomain (`ecs-test.clarionlabs.ai`)

### Phase 4: Cutover
- [x] Test all webhook endpoints via test subdomain (Twilio dev/test, Salesforce, Meta, Zapier)
- [x] Test WebSocket connections via test subdomain (admin dashboard, rep calls)
- [x] Test auto-dialer session end-to-end (deploy during off-hours, no active sessions)
- [x] Test ML model predictions via EFS
- [x] Verify ECS Exec works for debugging access
- [x] Rebuild frontend image with production API URL
- [x] Update `ALLOWED_ORIGINS` to remove test subdomain — staging kept in ALLOWED_ORIGINS
- [x] ~~Update DNS to ALB (Route 53)~~ — **Deviation:** Retargeted old ALB listener instead (see notes)
- [x] Update Twilio production webhook URLs to production domain — verified hitting ECS correctly (2026-02-13)
- [x] Monitor for 24-48 hours
- [x] Stop EC2 instance — `i-06a9e44306bdcfe66` stopped 2026-02-12
- [x] Wait 1 week — then terminate
- [x] Terminate EC2 instance — terminated 2026-02-16
- [x] Clean up: deleted 30 obsolete EC2-era files (2 old workflows, 18 deployment docs, 9 deployment scripts, `docker-compose.prod.yml`)
- [x] Clean up (2026-02-16): Deleted `clarionlabs-tg` target group (orphaned, 0 targets, no ALB) and `clearpath-sg-prod` SG (`sg-06aa58cab4919da34`, orphaned, 0 ENIs). No unused EBS volumes found. SSL cert files already removed from repo. Both ACM certs in use (one per ALB). All other SGs in active use.
- [x] Clean up (2026-02-16): Deleted frontend ECS services (`clearpath-frontend`, `clearpath-frontend-staging`), Cloud Map services (`frontend.clearpath.local`, `frontend-staging.clearpath.local`), and ECR repo (`clearpath/frontend`). Frontend now on S3+CloudFront.

---

## Post-Migration Follow-ups

These are separate projects to pursue after the migration is stable:

| Priority | Project | Status | Benefit |
|----------|---------|--------|---------|
| ~~**Critical**~~ | ~~**CloudWatch alarms and dashboard**~~ | **Complete** (2026-02-12) | 19 alarms (ALB, ECS, RDS, Redis) + dashboard deployed via `scripts/setup-cloudwatch-alarms.sh`. SNS topic active. |
| ~~High~~ | ~~Staging environment~~ | **Complete** (2026-02-12) | All 4 staging services running on ECS. DB: `clarion_postgres_staging`. URL: `https://staging.clarionlabs.ai`. See [`STAGING_ENVIRONMENT_SETUP.md`](STAGING_ENVIRONMENT_SETUP.md) |
| ~~Medium~~ | ~~CI/CD pipeline~~ | **Complete** (2026-02-12) | GitHub Actions workflow (`.github/workflows/deploy-ecs.yml`) with manual trigger, env selection, service selection. Local fallback: `scripts/deploy-ecs.sh`. IAM user + GitHub secrets configured. |
| ~~High~~ | ~~Migrate auto-dialer state to Redis~~ | **Complete** (2026-02-13, commit `de20649`) | Dialer state (active calls, config, counters, lead queues) stored in Redis via `dialer_redis_store.py`. Webhook handlers (`webhooks.py`) do Redis O(1) lookup for cross-instance call routing. Enables horizontal backend scaling (`desiredCount > 1`) and safe rolling deploys with no session loss. |
| Medium | Tenant onboarding automation | Not started | See `docs/TENANT_ONBOARDING_AUTOMATION.md`. **Prerequisite:** finalize multi-tenant `organizations` table |
| ~~Medium~~ | ~~Move frontend to S3 + CloudFront~~ | **Complete** (2026-02-16) | Subdomain split: `www` → CloudFront → S3, `api` → ALB. S3 buckets (`clearpath-frontend-prod`, `clarionlabs-frontend-staging`), CloudFront (`E1LWSDOK3PHD72` prod, `E2UMW7QS1UDH23` staging), OAC, ACM cert (us-east-1), CI/CD updated, DNS live at GoDaddy. Deploy: `scripts/deploy-frontend.sh`. |
| ~~Low~~ | ~~Replace AWS access keys with IAM task role~~ | **Complete** (2026-02-16) | Task role updated with `clarion-meta-ads-media` bucket. `s3_meta_media.py` uses default credential chain. `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` removed from all ECS task defs. |

---

## Notes

- **WebSocket Support:** ALB supports WebSockets natively. Sticky sessions needed when scaling backend beyond 1 task.
- **Celery Beat:** Only run 1 instance. Use a separate task definition/service with `desired-count=1` and **never auto-scale**.
- **Database Migrations:** Run Alembic migrations as a one-off ECS task before deploying new versions.
- **Secrets Rotation:** Consider setting up automatic rotation for sensitive credentials in Secrets Manager.
- **Dialer State in Redis (2026-02-13):** Auto-dialer state fully migrated to Redis (`dialer_redis_store.py`). Backend can now scale horizontally (`desiredCount > 1`). Twilio webhooks use Redis O(1) lookup for cross-instance routing. Rolling deploys no longer disrupt active dialer sessions.
- **EFS Performance:** General Purpose mode with bursting throughput is sufficient for ML model loading. Models are read-heavy, write-infrequent.
- **FARGATE_SPOT:** Use for celery workers (tolerant of interruption with `stopTimeout: 120` and `acks_late=True`). Do NOT use for backend or celery beat.
- **NAT Gateway:** All ECS tasks run in private subnets without public IPs. The NAT Gateway provides outbound internet access for ECR image pulls, external API calls, etc. This is a security best practice for production workloads.
- **Connection Pools:** SQLAlchemy pools set to `pool_size=20, max_overflow=30` with `pool_timeout=10` (fail-fast). Pool monitoring events log warnings when overflow is active. Endpoints that make slow external HTTP calls (Salesforce, Meta API, Claude Vision) release DB connections before the HTTP call and use short-lived sessions for updates. Health check is resilient to pool exhaustion. Monitor via Performance Insights and `[POOL]` log messages in CloudWatch.
- **Staging Environment:** Fully operational as of 2026-02-12. Three ECS services (`clearpath-backend-staging`, `clearpath-celery-staging`, `clearpath-celery-beat-staging`) running on `clearpath-prod` cluster. Frontend served via S3+CloudFront (`clarionlabs-frontend-staging` → `staging.clarionlabs.ai`). Uses `clarion_postgres_staging` DB (copied from prod), Redis DB 1 (prod uses DB 0), and separate Secrets Manager key (`clearpath/staging/env`). Frontend ECS service and Cloud Map entry deleted 2026-02-16.
- **CI/CD Pipeline:** GitHub Actions workflow at `.github/workflows/deploy-ecs.yml` with `workflow_dispatch` trigger. Supports environment selection (staging/production), service selection (all/backend/celery/frontend), and skip-build option. IAM user `github-actions-deployer` with minimum-privilege ECR + ECS permissions. Secrets stored as GitHub repository secrets. Local fallback script at `scripts/deploy-ecs.sh` for emergency deploys. GitHub runners include disk cleanup step to prevent space exhaustion during multi-image builds.
- **Tenant Onboarding Compatibility:** The onboarding automation plan (`TENANT_ONBOARDING_AUTOMATION.md`) is fully compatible with this ECS architecture. Celery worker auto-scaling handles bulk historical syncs, ElastiCache Redis supports API rate limiting, and new OAuth secrets go into the existing Secrets Manager JSON. Key prerequisite: the `organizations` table must exist before implementing onboarding. **RDS must be scaled** to handle multi-tenant data volume — see [RDS Database Scaling Plan](#rds-database-scaling-plan) for instance sizing by tenant count.
- **RDS is the shared bottleneck:** The database is the one resource shared by all compute services (backend, celery workers, CPTS backend). Scaling ECS without scaling RDS moves the bottleneck, it doesn't remove it. Always upgrade RDS ahead of adding tenants or scaling workers.

---

## AWS Resource IDs (Production)

| Resource | ID / ARN |
|----------|----------|
| **Account** | `101248947959` |
| **Region** | `us-east-2` |
| **VPC** | `vpc-0f8a106444adaf243` |
| **Private Subnets** | `subnet-089b98fccbc590247` (2a), `subnet-08d4c54a342129324` (2b) |
| **Public Subnets** | `subnet-0639ac3a0d48fa993` (2a), `subnet-0fd6dc602d3aa440e` (2b), `subnet-03fdb706f66262fd7` (2c) |
| **NAT Gateway** | `nat-0d9411b5fdee1f37a` |
| **ECS Cluster** | `clearpath-prod` |
| **Prod ALB** | `ClarionLabs-lb-ssl-certificate` (old, retargeted to ECS) |
| **Staging ALB** | `clearpath-alb` |
| **Prod TG** | `clearpath-prod-tg` (`arn:...targetgroup/clearpath-prod-tg/d9251a33a3293b2a`) |
| **Staging TG** | `clearpath-backend-tg` (`arn:...targetgroup/clearpath-backend-tg/07b076e45f5aa828`) |
| **Old EC2 TG** | `clarionlabs-tg` — **DELETED** 2026-02-16 |
| **ALB SG (prod/old)** | `sg-0418310652d34f87f` |
| **ALB SG (staging/new)** | `sg-01158472f94cd29dd` |
| **ECS SG** | `sg-093af133e442f1a78` |
| **Redis SG** | `sg-0bc7fa15112c38b5f` |
| **EFS SG** | `sg-0942c570845a755e1` |
| **EFS** | `fs-0ec76e6e345b8fbd8` |
| **Redis** | `master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379` |
| **ACM Cert** | `arn:aws:acm:us-east-2:101248947959:certificate/8f42d70d-908c-4f27-82f2-6e2698036166` |
| **Execution Role** | `arn:aws:iam::101248947959:role/clearpath-ecs-execution-role` |
| **Task Role** | `arn:aws:iam::101248947959:role/clearpath-ecs-task-role` |
| **Secrets** | `arn:aws:secretsmanager:us-east-2:101248947959:secret:clearpath/prod/env-Sw2Iqp` |
| **Service Discovery** | `clearpath.local` namespace (Cloud Map). Frontend entries **deleted** 2026-02-16. |
| **EC2 (terminated)** | `i-06a9e44306bdcfe66` — terminated 2026-02-16 |
| **Task Defs (prod)** | `clearpath-backend:4`, `clearpath-celery:5`, `clearpath-celery-beat:5` |
| **Task Defs (staging)** | `clearpath-backend-staging:2`, `clearpath-celery-staging:2`, `clearpath-celery-beat-staging:2` |
| **Staging DB** | `clarion_postgres_staging` (same RDS instance) |
| **Staging Secrets** | `clearpath/staging/env` |
| **S3 Frontend (prod)** | `clearpath-frontend-prod` (us-east-1) |
| **S3 Frontend (staging)** | `clarionlabs-frontend-staging` (us-east-1) |
| **CloudFront (prod)** | `E1LWSDOK3PHD72` → `dyini7ajcuyv4.cloudfront.net` (www.clarionlabs.ai) |
| **CloudFront (staging)** | `E2UMW7QS1UDH23` → `d1rvgrpthmjov.cloudfront.net` (staging.clarionlabs.ai) |
| **CloudFront OAC** | `E3VB5K4EDZUJEW` |
| **ACM Cert (us-east-1)** | `arn:aws:acm:us-east-1:101248947959:certificate/fd81fd28-e3b0-4587-ada4-05e869cb0d0c` |
| **GitHub Actions IAM User** | `github-actions-deployer` (ECR push + ECS deploy + S3 sync + CF invalidation) |
| **GitHub Actions Workflow** | `.github/workflows/deploy-ecs.yml` (manual trigger) |
| **Local Deploy Script** | `scripts/deploy-ecs.sh` (emergency/local fallback) |
| **Frontend Deploy Script** | `scripts/deploy-frontend.sh` (S3 sync + CloudFront invalidation) |
| **DB Migration Head** | `046_add_analytics_composite_indexes` |

---

## References

- [AWS ECS Developer Guide](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/)
- [Fargate Pricing](https://aws.amazon.com/fargate/pricing/)
- [ECS Task Definitions](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definitions.html)
- [CloudWatch Logs](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/)
- [EFS with ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/efs-volumes.html)
- [ACM Certificate Manager](https://docs.aws.amazon.com/acm/latest/userguide/)
- [ECS Service Discovery](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-discovery.html)
