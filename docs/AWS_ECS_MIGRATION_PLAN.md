# ClearPath AWS ECS Migration Plan

> **Goal:** Migrate from single EC2 instance to scalable ECS Fargate architecture to eliminate disk space issues and enable auto-scaling.

**Created:** 2026-01-23
**Status:** Planning
**Priority:** Medium (not urgent, but sooner is better)

---

## Table of Contents

1. [Current Architecture](#current-architecture)
2. [Target Architecture](#target-architecture)
3. [Migration Phases](#migration-phases)
4. [Phase 1: Immediate Cleanup](#phase-1-immediate-cleanup)
5. [Phase 2: AWS Infrastructure Setup](#phase-2-aws-infrastructure-setup)
6. [Phase 3: Containerize & Deploy to ECS](#phase-3-containerize--deploy-to-ecs)
7. [Phase 4: Cutover & Cleanup](#phase-4-cutover--cleanup)
8. [Cost Estimate](#cost-estimate)
9. [Rollback Plan](#rollback-plan)
10. [Checklist](#checklist)

---

## Current Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     EC2 Instance (Single)                    │
│                     18.224.18.240                            │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  Docker Compose                                      │    │
│  │  ├── FastAPI Backend (app)                          │    │
│  │  ├── React Frontend (nginx)                         │    │
│  │  ├── Celery Worker                                  │    │
│  │  ├── Celery Beat                                    │    │
│  │  └── Redis                                          │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                              │
│  Issues:                                                     │
│  - Docker images accumulating (eating disk space)           │
│  - Logs growing unbounded                                   │
│  - Single point of failure                                  │
│  - Manual scaling only (increase EBS size)                  │
│  - Deployments require SSH + manual steps                   │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
                 ┌─────────────────────────┐
                 │   AWS RDS PostgreSQL    │
                 │   (Already External)    │
                 │   clarion-postgres      │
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

---

## Target Architecture

```
                         ┌──────────────────┐
                         │   Route 53       │
                         │   clarionlabs.ai │
                         └────────┬─────────┘
                                  │
                         ┌────────▼─────────┐
                         │   CloudFront     │
                         │   (CDN + SSL)    │
                         │   (Optional)     │
                         └────────┬─────────┘
                                  │
                         ┌────────▼─────────┐
                         │       ALB        │
                         │ (Load Balancer)  │
                         └────────┬─────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ▼                         ▼                         ▼
┌───────────────┐        ┌───────────────┐        ┌───────────────┐
│ ECS Fargate   │        │ ECS Fargate   │        │ ECS Fargate   │
│ Backend Task  │        │ Backend Task  │        │ Celery Worker │
│ (Auto-scales) │        │ (Auto-scales) │        │ (Auto-scales) │
└───────┬───────┘        └───────┬───────┘        └───────┬───────┘
        │                         │                         │
        └─────────────────────────┼─────────────────────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ▼                         ▼                         ▼
┌───────────────┐        ┌───────────────┐        ┌───────────────┐
│ RDS Postgres  │        │ ElastiCache   │        │      S3       │
│ (Already have)│        │   (Redis)     │        │ (Logs/Media)  │
└───────────────┘        └───────────────┘        └───────────────┘
                                  │
                                  ▼
                         ┌───────────────┐
                         │  CloudWatch   │
                         │    Logs       │
                         └───────────────┘
```

### Benefits of Target Architecture

| Benefit | Description |
|---------|-------------|
| No disk space issues | Images in ECR, logs in CloudWatch, media in S3 |
| Auto-scaling | Scale backend from 1-10 tasks based on load |
| High availability | Multiple tasks across availability zones |
| Zero-downtime deploys | Rolling deployments with health checks |
| Better observability | CloudWatch dashboards, alarms, log insights |
| Simplified deployments | Push to ECR → ECS auto-deploys |

---

## Migration Phases

| Phase | Description | Duration | Risk |
|-------|-------------|----------|------|
| **Phase 1** | Immediate cleanup on current EC2 | 1-2 hours | Low |
| **Phase 2** | Set up AWS infrastructure (ECR, ECS, ALB, etc.) | 1 day | Low |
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

Or use the AWS Console for easier configuration with VPC settings.

### 2.4 Create S3 Bucket for Logs/Media

```bash
aws s3 mb s3://clearpath-logs-prod --region us-east-2
aws s3 mb s3://clearpath-media-prod --region us-east-2
```

### 2.5 Create CloudWatch Log Groups

```bash
aws logs create-log-group --log-group-name /ecs/clearpath-backend --region us-east-2
aws logs create-log-group --log-group-name /ecs/clearpath-frontend --region us-east-2
aws logs create-log-group --log-group-name /ecs/clearpath-celery --region us-east-2

# Set retention (30 days)
aws logs put-retention-policy --log-group-name /ecs/clearpath-backend --retention-in-days 30
aws logs put-retention-policy --log-group-name /ecs/clearpath-frontend --retention-in-days 30
aws logs put-retention-policy --log-group-name /ecs/clearpath-celery --retention-in-days 30
```

### 2.6 Create Application Load Balancer

This is easier via AWS Console:

1. Go to EC2 → Load Balancers → Create
2. Choose "Application Load Balancer"
3. Name: `clearpath-alb`
4. Scheme: Internet-facing
5. Listeners: HTTPS (443)
6. VPC: Same as RDS
7. Create target groups for backend (port 8000) and frontend (port 80)

### 2.7 Create IAM Roles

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
        "arn:aws:s3:::clearpath-logs-prod/*"
      ]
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

### 2.8 Store Secrets in AWS Secrets Manager

```bash
# Store all sensitive env vars
aws secretsmanager create-secret \
  --name clearpath/prod/env \
  --secret-string file://secrets.json \
  --region us-east-2
```

Where `secrets.json` contains:
```json
{
  "POSTGRES_PASSWORD": "...",
  "SECRET_KEY": "...",
  "ANTHROPIC_API_KEY": "...",
  "META_ACCESS_TOKEN": "...",
  "TWILIO_AUTH_TOKEN": "...",
  ...
}
```

---

## Phase 3: Containerize & Deploy to ECS

> **Goal:** Build images, push to ECR, create task definitions, deploy services.

### 3.1 Update Dockerfiles (if needed)

Ensure Dockerfiles are production-ready:

**Backend Dockerfile:**
```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/ ./app/
COPY alembic/ ./alembic/
COPY alembic.ini .

# Run with gunicorn for production
CMD ["gunicorn", "app.main:app", "-w", "4", "-k", "uvicorn.workers.UvicornWorker", "-b", "0.0.0.0:8000"]
```

**Celery Worker Dockerfile:**
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

CMD ["celery", "-A", "app.workers.celery_app", "worker", "--loglevel=info"]
```

### 3.2 Build and Push Images

```bash
# Login to ECR
aws ecr get-login-password --region us-east-2 | docker login --username AWS --password-stdin <account-id>.dkr.ecr.us-east-2.amazonaws.com

# Build and push backend
docker build -t clearpath/backend:latest -f Dockerfile .
docker tag clearpath/backend:latest <account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest
docker push <account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest

# Build and push celery worker
docker build -t clearpath/celery-worker:latest -f Dockerfile.celery .
docker tag clearpath/celery-worker:latest <account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:latest
docker push <account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:latest

# Build and push frontend
cd Front_End_UI/clearpath-ui
docker build -t clearpath/frontend:latest .
docker tag clearpath/frontend:latest <account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/frontend:latest
docker push <account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/frontend:latest
```

### 3.3 Create ECS Task Definitions

**Backend Task Definition (`ecs-task-backend.json`):**
```json
{
  "family": "clearpath-backend",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "arn:aws:iam::<account-id>:role/ecsTaskExecutionRole",
  "taskRoleArn": "arn:aws:iam::<account-id>:role/clearpathTaskRole",
  "containerDefinitions": [
    {
      "name": "backend",
      "image": "<account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/backend:latest",
      "portMappings": [
        {
          "containerPort": 8000,
          "protocol": "tcp"
        }
      ],
      "environment": [
        {"name": "ENVIRONMENT", "value": "production"},
        {"name": "POSTGRES_SERVER", "value": "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com"},
        {"name": "POSTGRES_DB", "value": "clarion_postgres"},
        {"name": "REDIS_URL", "value": "redis://clearpath-redis.xxxxx.cache.amazonaws.com:6379/0"}
      ],
      "secrets": [
        {
          "name": "POSTGRES_PASSWORD",
          "valueFrom": "arn:aws:secretsmanager:us-east-2:<account-id>:secret:clearpath/prod/env:POSTGRES_PASSWORD::"
        },
        {
          "name": "SECRET_KEY",
          "valueFrom": "arn:aws:secretsmanager:us-east-2:<account-id>:secret:clearpath/prod/env:SECRET_KEY::"
        },
        {
          "name": "ANTHROPIC_API_KEY",
          "valueFrom": "arn:aws:secretsmanager:us-east-2:<account-id>:secret:clearpath/prod/env:ANTHROPIC_API_KEY::"
        }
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

**Celery Worker Task Definition (`ecs-task-celery.json`):**
```json
{
  "family": "clearpath-celery",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "arn:aws:iam::<account-id>:role/ecsTaskExecutionRole",
  "taskRoleArn": "arn:aws:iam::<account-id>:role/clearpathTaskRole",
  "containerDefinitions": [
    {
      "name": "celery-worker",
      "image": "<account-id>.dkr.ecr.us-east-2.amazonaws.com/clearpath/celery-worker:latest",
      "environment": [
        {"name": "CELERY_BROKER_URL", "value": "redis://clearpath-redis.xxxxx.cache.amazonaws.com:6379/0"}
      ],
      "secrets": [
        {
          "name": "POSTGRES_PASSWORD",
          "valueFrom": "arn:aws:secretsmanager:us-east-2:<account-id>:secret:clearpath/prod/env:POSTGRES_PASSWORD::"
        }
      ],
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

### 3.4 Register Task Definitions

```bash
aws ecs register-task-definition --cli-input-json file://ecs-task-backend.json
aws ecs register-task-definition --cli-input-json file://ecs-task-celery.json
```

### 3.5 Create ECS Services

```bash
# Backend service (with ALB)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-backend \
  --task-definition clearpath-backend \
  --desired-count 2 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-xxx,subnet-yyy],securityGroups=[sg-xxx],assignPublicIp=ENABLED}" \
  --load-balancers "targetGroupArn=arn:aws:elasticloadbalancing:...,containerName=backend,containerPort=8000"

# Celery worker service (no ALB needed)
aws ecs create-service \
  --cluster clearpath-prod \
  --service-name clearpath-celery \
  --task-definition clearpath-celery \
  --desired-count 1 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-xxx,subnet-yyy],securityGroups=[sg-xxx],assignPublicIp=ENABLED}"
```

### 3.6 Configure Auto-Scaling

```bash
# Register scalable target
aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id service/clearpath-prod/clearpath-backend \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity 1 \
  --max-capacity 10

# Create scaling policy (CPU-based)
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id service/clearpath-prod/clearpath-backend \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name cpu-scaling \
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

---

## Phase 4: Cutover & Cleanup

> **Goal:** Switch traffic to ECS, verify, decommission EC2.

### 4.1 Test ECS Deployment

1. Access ALB DNS directly to test backend: `http://clearpath-alb-xxx.us-east-2.elb.amazonaws.com`
2. Run smoke tests against all critical endpoints
3. Verify Celery tasks are running (check CloudWatch logs)
4. Test webhook endpoints (Meta leads, Twilio)

### 4.2 Update DNS

In Route 53, update `clarionlabs.ai`:

```
Type: A (Alias)
Alias Target: clearpath-alb-xxx.us-east-2.elb.amazonaws.com
```

Or if using CloudFront:
```
Type: A (Alias)
Alias Target: dxxxxx.cloudfront.net
```

### 4.3 Monitor

Watch for 24-48 hours:
- CloudWatch metrics (CPU, memory, request count)
- Error rates in logs
- Application behavior

### 4.4 Decommission EC2

Once confident:

```bash
# Stop the EC2 instance first (keep for 1 week just in case)
aws ec2 stop-instances --instance-ids i-xxxxxxxxx

# After 1 week, terminate
aws ec2 terminate-instances --instance-ids i-xxxxxxxxx
```

### 4.5 Clean Up

- Remove old security groups
- Delete unused EBS volumes
- Update documentation

---

## Cost Estimate

| Service | Specs | Monthly Cost (Est.) |
|---------|-------|---------------------|
| ECS Fargate (Backend) | 2 tasks, 0.5 vCPU, 1GB | ~$30 |
| ECS Fargate (Celery) | 1 task, 0.5 vCPU, 1GB | ~$15 |
| ElastiCache Redis | cache.t3.micro | ~$12 |
| ALB | Per hour + LCU | ~$20 |
| CloudWatch Logs | 10GB/month | ~$5 |
| ECR | Image storage | ~$1 |
| **Total** | | **~$83/month** |

Compare to current EC2 (t3.medium + EBS): ~$40-60/month

**Net increase:** ~$20-40/month for auto-scaling, HA, and no disk management.

---

## Rollback Plan

If issues occur during migration:

1. **DNS Rollback:** Point `clarionlabs.ai` back to EC2 IP `18.224.18.240`
2. **EC2 is still running:** Just restart Docker Compose
3. **Data is safe:** RDS is external, no data migration needed

---

## Checklist

### Phase 1: Cleanup
- [ ] SSH into EC2
- [ ] Run `docker system prune -a --volumes -f`
- [ ] Truncate large log files
- [ ] Set up Docker log rotation
- [ ] Add weekly prune cron job
- [ ] Verify disk space freed

### Phase 2: Infrastructure
- [ ] Create ECR repositories
- [ ] Create ECS cluster
- [ ] Create ElastiCache Redis cluster
- [ ] Create S3 buckets
- [ ] Create CloudWatch log groups
- [ ] Create ALB + target groups
- [ ] Create IAM roles
- [ ] Store secrets in Secrets Manager

### Phase 3: Deploy
- [ ] Update Dockerfiles if needed
- [ ] Build and push images to ECR
- [ ] Create task definitions
- [ ] Register task definitions
- [ ] Create ECS services
- [ ] Configure auto-scaling
- [ ] Test all endpoints via ALB

### Phase 4: Cutover
- [ ] Update DNS to ALB
- [ ] Monitor for 24-48 hours
- [ ] Stop EC2 instance
- [ ] Wait 1 week
- [ ] Terminate EC2 instance
- [ ] Clean up unused resources
- [ ] Update documentation

---

## Notes

- **WebSocket Support:** ALB supports WebSockets natively. Ensure sticky sessions are configured if needed for the voice calling feature.
- **Celery Beat:** Only run 1 instance of Celery Beat to avoid duplicate scheduled tasks. Use a separate task definition or ECS service with `desired-count=1`.
- **Database Migrations:** Run Alembic migrations as a one-off ECS task before deploying new versions.
- **Secrets Rotation:** Consider setting up automatic rotation for sensitive credentials in Secrets Manager.

---

## References

- [AWS ECS Developer Guide](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/)
- [Fargate Pricing](https://aws.amazon.com/fargate/pricing/)
- [ECS Task Definitions](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definitions.html)
- [CloudWatch Logs](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/)
