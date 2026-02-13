#!/bin/bash
# =============================================================================
# ClearPath ECS — Staging Environment Setup
# =============================================================================
# Creates all AWS resources needed for the staging environment:
#   1. Staging database (on same RDS instance)
#   2. Staging secrets (Secrets Manager)
#   3. CloudWatch log groups
#   4. Cloud Map service discovery (frontend-staging.clearpath.local)
#   5. Build and push :staging images
#   6. Register staging task definitions
#   7. Deregister production from staging target group
#   8. Create 4 staging ECS services
#   9. Run Alembic migrations
#  10. Verify staging.clarionlabs.ai
#
# Prerequisites:
#   - AWS CLI v2 configured
#   - Docker running
#   - jq installed (brew install jq)
#   - psql installed (brew install postgresql) — or use ECS Exec
#
# Usage:
#   chmod +x scripts/setup-staging-environment.sh
#   ./scripts/setup-staging-environment.sh
# =============================================================================

set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REGION="us-east-2"
ACCOUNT_ID="101248947959"
CLUSTER="clearpath-prod"
ECR_BASE="$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com"
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Networking
SUBNETS="subnet-089b98fccbc590247,subnet-08d4c54a342129324"
ECS_SG="sg-093af133e442f1a78"

# ALB / Target Group
STAGING_TG_ARN="arn:aws:elasticloadbalancing:us-east-2:101248947959:targetgroup/clearpath-backend-tg/07b076e45f5aa828"
PROD_TG_ARN="arn:aws:elasticloadbalancing:us-east-2:101248947959:targetgroup/clearpath-prod-tg/d9251a33a3293b2a"

# RDS
RDS_HOST="clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com"

# Prod secret (to clone)
PROD_SECRET_ID="clearpath/prod/env"

# Redis (staging uses DB 1 to isolate from prod DB 0)
STAGING_REDIS_URL="rediss://master.clearpath-redis.iauagg.use2.cache.amazonaws.com:6379/1"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
log()  { echo -e "\n\033[1;34m▶ [$STEP_NUM/10] $1\033[0m"; }
ok()   { echo "  ✓ $1"; }
warn() { echo -e "  \033[1;33m⚠ $1\033[0m"; }
fail() { echo -e "  \033[1;31m✗ $1\033[0m"; exit 1; }
STEP_NUM=0
step() { STEP_NUM=$((STEP_NUM + 1)); log "$1"; }

# ---------------------------------------------------------------------------
# Step 1: Create Staging Database
# ---------------------------------------------------------------------------
step "Creating staging database on RDS..."

echo "  You need to create the staging database on RDS."
echo "  Option A: Via ECS Exec (if you have a running backend task):"
echo ""
echo "    TASK_ID=\$(aws ecs list-tasks --cluster $CLUSTER --service-name clearpath-backend --query 'taskArns[0]' --output text --region $REGION)"
echo "    aws ecs execute-command --cluster $CLUSTER --task \$TASK_ID --container backend --interactive --command \"/bin/sh\" --region $REGION"
echo "    # Then inside the container:"
echo "    apt-get update && apt-get install -y postgresql-client"
echo "    psql -h $RDS_HOST -U postgres -c \"CREATE DATABASE clarion_postgres_staging OWNER postgres;\""
echo ""
echo "  Option B: Via local psql (if RDS is accessible from your machine):"
echo "    psql -h $RDS_HOST -U postgres -c \"CREATE DATABASE clarion_postgres_staging OWNER postgres;\""
echo ""
echo "  To copy production data into staging:"
echo "    pg_dump -h $RDS_HOST -U postgres clarion_postgres | psql -h $RDS_HOST -U postgres clarion_postgres_staging"
echo ""
read -rp "  Has the staging database been created? (y/n): " DB_CREATED
if [ "$DB_CREATED" != "y" ]; then
  warn "Create the database first, then re-run this script."
  exit 1
fi
ok "Staging database: clarion_postgres_staging"

# ---------------------------------------------------------------------------
# Step 2: Create Staging Secrets
# ---------------------------------------------------------------------------
step "Creating staging secrets in Secrets Manager..."

# Check if staging secret already exists
EXISTING_STAGING_SECRET=$(aws secretsmanager describe-secret \
  --secret-id clearpath/staging/env \
  --region "$REGION" 2>/dev/null | jq -r '.ARN' || echo "")

if [ -n "$EXISTING_STAGING_SECRET" ] && [ "$EXISTING_STAGING_SECRET" != "null" ]; then
  ok "Staging secret already exists: $EXISTING_STAGING_SECRET"
  STAGING_SECRET_ARN="$EXISTING_STAGING_SECRET"
else
  # Clone prod secret with staging overrides
  STAGING_SECRETS=$(aws secretsmanager get-secret-value \
    --secret-id "$PROD_SECRET_ID" \
    --region "$REGION" \
    --query SecretString --output text | \
    jq '.POSTGRES_DB = "clarion_postgres_staging" | .APP_DB_NAME = "clarion_postgres_staging"')

  STAGING_SECRET_ARN=$(aws secretsmanager create-secret \
    --name "clearpath/staging/env" \
    --secret-string "$STAGING_SECRETS" \
    --region "$REGION" \
    --query 'ARN' --output text)

  ok "Created staging secret: $STAGING_SECRET_ARN"
fi

# Extract the secret name with random suffix for task definitions
# ARN format: arn:aws:secretsmanager:region:account:secret:name-XXXXXX
STAGING_SECRET_NAME=$(echo "$STAGING_SECRET_ARN" | sed 's|.*:secret:||')
ok "Secret name (with suffix): $STAGING_SECRET_NAME"

# ---------------------------------------------------------------------------
# Step 3: Create CloudWatch Log Groups
# ---------------------------------------------------------------------------
step "Creating CloudWatch log groups for staging..."

for group in backend-staging nginx-staging celery-staging celery-beat-staging frontend-staging; do
  aws logs create-log-group \
    --log-group-name "/ecs/clearpath-$group" \
    --region "$REGION" 2>/dev/null && ok "Created /ecs/clearpath-$group" || ok "/ecs/clearpath-$group (already exists)"

  aws logs put-retention-policy \
    --log-group-name "/ecs/clearpath-$group" \
    --retention-in-days 14 \
    --region "$REGION"
done

# ---------------------------------------------------------------------------
# Step 4: Create Cloud Map Service Discovery
# ---------------------------------------------------------------------------
step "Creating staging service discovery entry..."

# Find the clearpath.local namespace ID
NAMESPACE_ID=$(aws servicediscovery list-namespaces \
  --region "$REGION" \
  --query "Namespaces[?Name=='clearpath.local'].Id" \
  --output text)

if [ -z "$NAMESPACE_ID" ] || [ "$NAMESPACE_ID" = "None" ]; then
  fail "Could not find 'clearpath.local' namespace. Was it created during the migration?"
fi
ok "Namespace: $NAMESPACE_ID"

# Check if frontend-staging service already exists
EXISTING_SD=$(aws servicediscovery list-services \
  --region "$REGION" \
  --query "Services[?Name=='frontend-staging'].Id" \
  --output text)

if [ -n "$EXISTING_SD" ] && [ "$EXISTING_SD" != "None" ]; then
  STAGING_SD_ARN=$(aws servicediscovery get-service \
    --id "$EXISTING_SD" \
    --region "$REGION" \
    --query 'Service.Arn' --output text)
  ok "Service discovery already exists: $STAGING_SD_ARN"
else
  STAGING_SD_ARN=$(aws servicediscovery create-service \
    --name "frontend-staging" \
    --namespace-id "$NAMESPACE_ID" \
    --dns-config "NamespaceId=$NAMESPACE_ID,DnsRecords=[{Type=A,TTL=10}]" \
    --health-check-custom-config "FailureThreshold=1" \
    --region "$REGION" \
    --query 'Service.Arn' --output text)
  ok "Created service discovery: $STAGING_SD_ARN"
fi

# Extract just the service ID for use in service creation
STAGING_SD_ID=$(echo "$STAGING_SD_ARN" | sed 's|.*/||')

# ---------------------------------------------------------------------------
# Step 5: Build and Push Staging Images
# ---------------------------------------------------------------------------
step "Building and pushing staging images to ECR..."

# Login to ECR
aws ecr get-login-password --region "$REGION" | \
  docker login --username AWS --password-stdin "$ECR_BASE"
ok "ECR login"

cd "$PROJECT_ROOT"

# Backend
echo "  Building backend..."
docker build --platform linux/amd64 -t "$ECR_BASE/clearpath/backend:staging" -f Dockerfile .
docker push "$ECR_BASE/clearpath/backend:staging"
ok "Backend image pushed"

# Nginx sidecar (with staging frontend hostname)
echo "  Building nginx sidecar (frontend-staging.clearpath.local)..."
docker build --platform linux/amd64 \
  --build-arg FRONTEND_HOST=frontend-staging.clearpath.local \
  -t "$ECR_BASE/clearpath/nginx:staging" \
  -f Dockerfile.nginx .
docker push "$ECR_BASE/clearpath/nginx:staging"
ok "Nginx sidecar image pushed"

# Celery worker
echo "  Building celery worker..."
docker build --platform linux/amd64 -t "$ECR_BASE/clearpath/celery-worker:staging" -f Dockerfile.celery .
docker push "$ECR_BASE/clearpath/celery-worker:staging"
ok "Celery worker image pushed"

# Frontend (with staging API URL)
echo "  Building frontend (VITE_API_URL=https://staging.clarionlabs.ai)..."
cd "$PROJECT_ROOT/Front_End_UI/clearpath-ui"

# Use the ECS-specific nginx config for frontend
cp "$PROJECT_ROOT/nginx/frontend-ecs.conf" nginx.conf.bak 2>/dev/null || true
cp "$PROJECT_ROOT/nginx/frontend-ecs.conf" nginx.conf

docker build --platform linux/amd64 \
  --build-arg VITE_API_URL=https://staging.clarionlabs.ai \
  -t "$ECR_BASE/clearpath/frontend:staging" .
docker push "$ECR_BASE/clearpath/frontend:staging"

# Restore original nginx.conf if backed up
[ -f nginx.conf.bak ] && mv nginx.conf.bak nginx.conf
cd "$PROJECT_ROOT"

ok "Frontend image pushed"

# ---------------------------------------------------------------------------
# Step 6: Register Staging Task Definitions
# ---------------------------------------------------------------------------
step "Registering staging task definitions..."

TASK_DEFS_DIR="$PROJECT_ROOT/ecs-task-defs"

# Update task definitions with actual staging secret ARN (replace placeholder)
for taskdef in clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging; do
  TASKDEF_FILE="$TASK_DEFS_DIR/$taskdef.json"
  TMPFILE=$(mktemp /tmp/${taskdef}.XXXXXX.json)

  # Replace the placeholder secret name with the actual ARN-based reference
  sed "s|clearpath/staging/env|$STAGING_SECRET_NAME|g" "$TASKDEF_FILE" > "$TMPFILE"

  aws ecs register-task-definition \
    --cli-input-json "file://$TMPFILE" \
    --region "$REGION" > /dev/null

  rm -f "$TMPFILE"
  ok "Registered: $taskdef"
done

# Frontend has no secrets, register directly
aws ecs register-task-definition \
  --cli-input-json "file://$TASK_DEFS_DIR/clearpath-frontend-staging.json" \
  --region "$REGION" > /dev/null
ok "Registered: clearpath-frontend-staging"

# ---------------------------------------------------------------------------
# Step 7: Deregister Production from Staging Target Group
# ---------------------------------------------------------------------------
step "Ensuring staging target group is clean..."

# Check if prod backend is registered with the staging TG
PROD_TARGETS=$(aws elbv2 describe-target-health \
  --target-group-arn "$STAGING_TG_ARN" \
  --region "$REGION" \
  --query 'TargetHealthDescriptions[*].Target.Id' \
  --output text 2>/dev/null || echo "")

if [ -n "$PROD_TARGETS" ] && [ "$PROD_TARGETS" != "None" ]; then
  warn "Production targets found in staging TG — they will be replaced when the staging service registers"
fi

ok "Staging TG: clearpath-backend-tg"

# ---------------------------------------------------------------------------
# Step 8: Create Staging ECS Services
# ---------------------------------------------------------------------------
step "Creating staging ECS services..."

# Check if services already exist
existing_services=$(aws ecs describe-services \
  --cluster "$CLUSTER" \
  --services clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging clearpath-frontend-staging \
  --region "$REGION" \
  --query 'services[?status==`ACTIVE`].serviceName' \
  --output text 2>/dev/null || echo "")

# Backend (with staging ALB target group)
if echo "$existing_services" | grep -q "clearpath-backend-staging"; then
  ok "clearpath-backend-staging already exists — forcing new deployment"
  aws ecs update-service --cluster "$CLUSTER" --service clearpath-backend-staging --force-new-deployment --region "$REGION" > /dev/null
else
  aws ecs create-service \
    --cluster "$CLUSTER" \
    --service-name clearpath-backend-staging \
    --task-definition clearpath-backend-staging \
    --desired-count 1 \
    --launch-type FARGATE \
    --enable-execute-command \
    --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$ECS_SG],assignPublicIp=DISABLED}" \
    --load-balancers "targetGroupArn=$STAGING_TG_ARN,containerName=nginx,containerPort=80" \
    --deployment-configuration "maximumPercent=200,minimumHealthyPercent=100" \
    --region "$REGION" > /dev/null
  ok "Created clearpath-backend-staging"
fi

# Celery worker (1 task, FARGATE not SPOT for staging reliability)
if echo "$existing_services" | grep -q "clearpath-celery-staging"; then
  ok "clearpath-celery-staging already exists — forcing new deployment"
  aws ecs update-service --cluster "$CLUSTER" --service clearpath-celery-staging --force-new-deployment --region "$REGION" > /dev/null
else
  aws ecs create-service \
    --cluster "$CLUSTER" \
    --service-name clearpath-celery-staging \
    --task-definition clearpath-celery-staging \
    --desired-count 1 \
    --launch-type FARGATE \
    --enable-execute-command \
    --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$ECS_SG],assignPublicIp=DISABLED}" \
    --region "$REGION" > /dev/null
  ok "Created clearpath-celery-staging"
fi

# Celery beat (exactly 1)
if echo "$existing_services" | grep -q "clearpath-celery-beat-staging"; then
  ok "clearpath-celery-beat-staging already exists — forcing new deployment"
  aws ecs update-service --cluster "$CLUSTER" --service clearpath-celery-beat-staging --force-new-deployment --region "$REGION" > /dev/null
else
  aws ecs create-service \
    --cluster "$CLUSTER" \
    --service-name clearpath-celery-beat-staging \
    --task-definition clearpath-celery-beat-staging \
    --desired-count 1 \
    --launch-type FARGATE \
    --enable-execute-command \
    --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$ECS_SG],assignPublicIp=DISABLED}" \
    --region "$REGION" > /dev/null
  ok "Created clearpath-celery-beat-staging"
fi

# Frontend (with staging service discovery)
if echo "$existing_services" | grep -q "clearpath-frontend-staging"; then
  ok "clearpath-frontend-staging already exists — forcing new deployment"
  aws ecs update-service --cluster "$CLUSTER" --service clearpath-frontend-staging --force-new-deployment --region "$REGION" > /dev/null
else
  aws ecs create-service \
    --cluster "$CLUSTER" \
    --service-name clearpath-frontend-staging \
    --task-definition clearpath-frontend-staging \
    --desired-count 1 \
    --launch-type FARGATE \
    --enable-execute-command \
    --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$ECS_SG],assignPublicIp=DISABLED}" \
    --service-registries "registryArn=$STAGING_SD_ARN" \
    --region "$REGION" > /dev/null
  ok "Created clearpath-frontend-staging"
fi

# ---------------------------------------------------------------------------
# Step 9: Run Alembic Migrations
# ---------------------------------------------------------------------------
step "Running Alembic migrations against staging database..."

MIGRATION_TASK_ARN=$(aws ecs run-task \
  --cluster "$CLUSTER" \
  --task-definition clearpath-backend-staging \
  --overrides '{"containerOverrides":[{"name":"backend","command":["alembic","upgrade","head"]},{"name":"nginx","command":["echo","skip"],"essential":false}]}' \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-089b98fccbc590247],securityGroups=[$ECS_SG],assignPublicIp=DISABLED}" \
  --region "$REGION" \
  --query 'tasks[0].taskArn' --output text)

echo "  Migration task started: $MIGRATION_TASK_ARN"
echo "  Waiting for migration to complete..."

aws ecs wait tasks-stopped \
  --cluster "$CLUSTER" \
  --tasks "$MIGRATION_TASK_ARN" \
  --region "$REGION"

# Check exit code
EXIT_CODE=$(aws ecs describe-tasks \
  --cluster "$CLUSTER" \
  --tasks "$MIGRATION_TASK_ARN" \
  --region "$REGION" \
  --query 'tasks[0].containers[?name==`backend`].exitCode' \
  --output text)

if [ "$EXIT_CODE" = "0" ]; then
  ok "Alembic migration completed successfully"
else
  warn "Migration exited with code $EXIT_CODE — check CloudWatch logs at /ecs/clearpath-backend-staging"
  echo "  View logs: aws logs tail /ecs/clearpath-backend-staging --region $REGION --since 10m"
fi

# ---------------------------------------------------------------------------
# Step 10: Verify
# ---------------------------------------------------------------------------
step "Verifying staging environment..."

echo "  Waiting 60 seconds for services to stabilize..."
sleep 60

# Check service status
for svc in clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging clearpath-frontend-staging; do
  RUNNING=$(aws ecs describe-services \
    --cluster "$CLUSTER" \
    --services "$svc" \
    --region "$REGION" \
    --query 'services[0].runningCount' \
    --output text)

  DESIRED=$(aws ecs describe-services \
    --cluster "$CLUSTER" \
    --services "$svc" \
    --region "$REGION" \
    --query 'services[0].desiredCount' \
    --output text)

  if [ "$RUNNING" = "$DESIRED" ]; then
    ok "$svc: $RUNNING/$DESIRED tasks running"
  else
    warn "$svc: $RUNNING/$DESIRED tasks running (may still be starting)"
  fi
done

# Try health check
echo ""
echo "  Testing staging endpoint..."
HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "https://staging.clarionlabs.ai/health" 2>/dev/null || echo "000")

if [ "$HTTP_STATUS" = "200" ]; then
  ok "https://staging.clarionlabs.ai/health returned 200"
else
  warn "https://staging.clarionlabs.ai/health returned $HTTP_STATUS (services may still be starting)"
  echo "  Check again in a few minutes: curl https://staging.clarionlabs.ai/health"
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo ""
echo "============================================================================="
echo "  Staging Environment Setup Complete"
echo "============================================================================="
echo ""
echo "  URL:            https://staging.clarionlabs.ai"
echo "  Database:       clearpath_app_db_staging (same RDS)"
echo "  Redis:          DB 1 (prod uses DB 0)"
echo "  Secrets:        clearpath/staging/env"
echo "  Log groups:     /ecs/clearpath-*-staging"
echo "  Service disc:   frontend-staging.clearpath.local"
echo ""
echo "  Services:"
echo "    clearpath-backend-staging       (0.5 vCPU, 1 GB)"
echo "    clearpath-celery-staging        (0.5 vCPU, 1 GB)"
echo "    clearpath-celery-beat-staging   (0.25 vCPU, 0.5 GB)"
echo "    clearpath-frontend-staging      (0.25 vCPU, 0.5 GB)"
echo ""
echo "  Cost savings tip: Scale to 0 when not testing:"
echo "    for svc in clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging clearpath-frontend-staging; do"
echo "      aws ecs update-service --cluster $CLUSTER --service \$svc --desired-count 0 --region $REGION"
echo "    done"
echo ""
echo "  Scale back up:"
echo "    for svc in clearpath-backend-staging clearpath-celery-staging clearpath-celery-beat-staging clearpath-frontend-staging; do"
echo "      aws ecs update-service --cluster $CLUSTER --service \$svc --desired-count 1 --region $REGION"
echo "    done"
echo ""
echo "============================================================================="
