#!/bin/bash
# ClearPath ECS Deploy Script
# Builds, pushes, and deploys backend + celery to ECS Fargate.
#
# Frontend deploys are owned by scripts/deploy-frontend.sh — this script
# will NOT touch S3 or CloudFront. The split exists because a full
# deploy from this script previously rebuilt the frontend bundle from
# the local working tree as a side effect, which occasionally clobbered
# a teammate's just-deployed frontend with a stale bundle from another
# developer's checkout. Frontend deploys must now be invoked explicitly
# via deploy-frontend.sh so that side effect is impossible.
#
# Usage:
#   ./scripts/deploy-ecs.sh --env staging              # Deploy backend + celery to staging
#   ./scripts/deploy-ecs.sh --env production           # Deploy backend + celery to production
#   ./scripts/deploy-ecs.sh --env staging --service backend  # Deploy only backend
#   ./scripts/deploy-ecs.sh --env staging --skip-build # Force new deployment without rebuilding
#   ./scripts/deploy-ecs.sh --env staging --wait       # Wait for services to stabilize
#
# For frontend:
#   ./scripts/deploy-frontend.sh --env production

set -euo pipefail

ECR="101248947959.dkr.ecr.us-east-2.amazonaws.com"
REGION="us-east-2"
CLUSTER="clearpath-prod"
ENV=""
SERVICE="all"
SKIP_BUILD=false
WAIT=false

while [[ $# -gt 0 ]]; do
  case $1 in
    --env)       ENV="$2"; shift 2 ;;
    --service)   SERVICE="$2"; shift 2 ;;
    --skip-build) SKIP_BUILD=true; shift ;;
    --wait)      WAIT=true; shift ;;
    --help)
      echo "Usage: $0 --env <staging|production> [--service <all|backend|celery>] [--skip-build] [--wait]"
      echo ""
      echo "Frontend deploys are owned by scripts/deploy-frontend.sh."
      exit 0 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [[ -z "$ENV" ]]; then
  echo "Error: --env is required (staging or production)"
  exit 1
fi

# Reject frontend explicitly so anyone reaching for the old --service frontend
# flag gets a clear pointer to the right script instead of a silent no-op.
if [[ "$SERVICE" == "frontend" ]]; then
  echo "Error: frontend deploys are owned by scripts/deploy-frontend.sh."
  echo "Run: ./scripts/deploy-frontend.sh --env $ENV"
  exit 1
fi

if [[ "$SERVICE" != "all" && "$SERVICE" != "backend" && "$SERVICE" != "celery" ]]; then
  echo "Error: --service must be one of: all, backend, celery (got: $SERVICE)"
  exit 1
fi

if [[ "$ENV" == "production" ]]; then
  TAG="latest"
  SUFFIX=""
else
  TAG="staging"
  SUFFIX="-staging"
fi

echo "=== Deploying to $ENV (tag: $TAG, services: $SERVICE) ==="

# Login to ECR
aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $ECR

if [[ "$SKIP_BUILD" == "false" ]]; then
  # Use BuildKit for inline layer caching — pulls previous image as cache source
  # so dependency layers (poetry install) are reused across builds.
  export DOCKER_BUILDKIT=1

  if [[ "$SERVICE" == "all" || "$SERVICE" == "backend" ]]; then
    echo "--- Pulling cache for backend ---"
    docker pull $ECR/clearpath/backend:$TAG 2>/dev/null || true
    echo "--- Building backend (with cache) ---"
    docker build --platform linux/amd64 \
      --cache-from $ECR/clearpath/backend:$TAG \
      --build-arg BUILDKIT_INLINE_CACHE=1 \
      -t $ECR/clearpath/backend:$TAG -f Dockerfile .
    echo "--- Building nginx sidecar ---"
    docker build --platform linux/amd64 -t $ECR/clearpath/nginx:$TAG -f Dockerfile.nginx .
    docker push $ECR/clearpath/backend:$TAG
    docker push $ECR/clearpath/nginx:$TAG
  fi

  if [[ "$SERVICE" == "all" || "$SERVICE" == "celery" ]]; then
    echo "--- Pulling cache for celery ---"
    docker pull $ECR/clearpath/celery-worker:$TAG 2>/dev/null || true
    echo "--- Building celery (with cache) ---"
    docker build --platform linux/amd64 \
      --cache-from $ECR/clearpath/celery-worker:$TAG \
      --build-arg BUILDKIT_INLINE_CACHE=1 \
      -t $ECR/clearpath/celery-worker:$TAG -f Dockerfile.celery .
    docker push $ECR/clearpath/celery-worker:$TAG
  fi

  # Frontend builds intentionally do NOT happen here — see scripts/deploy-frontend.sh.
fi

# Register task definitions and deploy (backend + celery only, not frontend)
BACKEND_TASK_DEF=""
CELERY_TASK_DEF=""
CELERY_BEAT_TASK_DEF=""

if [[ "$SERVICE" == "all" || "$SERVICE" == "backend" ]]; then
  echo "--- Registering backend task definition ---"
  BACKEND_TASK_DEF=$(aws ecs register-task-definition \
    --cli-input-json file://ecs-task-defs/clearpath-backend${SUFFIX}.json \
    --region $REGION \
    --query 'taskDefinition.taskDefinitionArn' \
    --output text)
  echo "Registered: $BACKEND_TASK_DEF"
fi

if [[ "$SERVICE" == "all" || "$SERVICE" == "celery" ]]; then
  echo "--- Registering celery worker task definition ---"
  CELERY_TASK_DEF=$(aws ecs register-task-definition \
    --cli-input-json file://ecs-task-defs/clearpath-celery${SUFFIX}.json \
    --region $REGION \
    --query 'taskDefinition.taskDefinitionArn' \
    --output text)
  echo "Registered: $CELERY_TASK_DEF"

  echo "--- Registering celery beat task definition ---"
  CELERY_BEAT_TASK_DEF=$(aws ecs register-task-definition \
    --cli-input-json file://ecs-task-defs/clearpath-celery-beat${SUFFIX}.json \
    --region $REGION \
    --query 'taskDefinition.taskDefinitionArn' \
    --output text)
  echo "Registered: $CELERY_BEAT_TASK_DEF"
fi

SERVICES_TO_UPDATE=()
if [[ "$SERVICE" == "all" || "$SERVICE" == "backend" ]]; then
  SERVICES_TO_UPDATE+=("clearpath-backend${SUFFIX}")
fi
if [[ "$SERVICE" == "all" || "$SERVICE" == "celery" ]]; then
  SERVICES_TO_UPDATE+=("clearpath-celery${SUFFIX}" "clearpath-celery-beat${SUFFIX}")
fi

if [[ ${#SERVICES_TO_UPDATE[@]} -gt 0 ]]; then
  for svc in "${SERVICES_TO_UPDATE[@]}"; do
    echo "--- Deploying: $svc ---"
    TASK_DEF_ARG=""
    if [[ "$svc" == *"backend"* && -n "$BACKEND_TASK_DEF" ]]; then
      TASK_DEF_ARG="--task-definition $BACKEND_TASK_DEF"
    elif [[ "$svc" == "clearpath-celery-beat"* && -n "$CELERY_BEAT_TASK_DEF" ]]; then
      TASK_DEF_ARG="--task-definition $CELERY_BEAT_TASK_DEF"
    elif [[ "$svc" == "clearpath-celery"* && -n "$CELERY_TASK_DEF" ]]; then
      TASK_DEF_ARG="--task-definition $CELERY_TASK_DEF"
    fi
    aws ecs update-service --cluster $CLUSTER --service $svc $TASK_DEF_ARG --force-new-deployment --region $REGION --no-cli-pager
  done

  if [[ "$WAIT" == "true" ]]; then
    echo "--- Waiting for services to stabilize ---"
    aws ecs wait services-stable --cluster $CLUSTER --services "${SERVICES_TO_UPDATE[@]}" --region $REGION
    echo "All services stable!"
  fi
fi

echo "=== Deploy to $ENV complete ==="
