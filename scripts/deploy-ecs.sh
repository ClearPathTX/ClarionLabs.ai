#!/bin/bash
# ClearPath ECS Deploy Script
# Builds, pushes, and deploys to ECS Fargate.
# Frontend deploys to S3 + CloudFront (not ECS).
#
# Usage:
#   ./scripts/deploy-ecs.sh --env staging              # Deploy all services to staging
#   ./scripts/deploy-ecs.sh --env production            # Deploy all services to production
#   ./scripts/deploy-ecs.sh --env staging --service backend   # Deploy only backend
#   ./scripts/deploy-ecs.sh --env staging --skip-build  # Force new deployment without rebuilding
#   ./scripts/deploy-ecs.sh --env staging --wait        # Wait for services to stabilize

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
      echo "Usage: $0 --env <staging|production> [--service <all|backend|celery|frontend>] [--skip-build] [--wait]"
      exit 0 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [[ -z "$ENV" ]]; then
  echo "Error: --env is required (staging or production)"
  exit 1
fi

if [[ "$ENV" == "production" ]]; then
  TAG="latest"
  VITE_API_URL="https://api.clarionlabs.ai"
  S3_BUCKET="clearpath-frontend-prod"
  CF_DISTRIBUTION="E1LWSDOK3PHD72"
  SUFFIX=""
else
  TAG="staging"
  VITE_API_URL="https://api-staging.clarionlabs.ai"
  S3_BUCKET="clarionlabs-frontend-staging"
  CF_DISTRIBUTION="E2UMW7QS1UDH23"
  SUFFIX="-staging"
fi

# Read VITE_API_KEY from environment or .env file
if [[ -z "${VITE_API_KEY:-}" ]]; then
  VITE_API_KEY=$(grep '^API_KEY=' .env 2>/dev/null | cut -d'=' -f2 || echo "")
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

  if [[ "$SERVICE" == "all" || "$SERVICE" == "frontend" ]]; then
    echo "--- Building and deploying frontend to S3 ---"
    cd Front_End_UI/clearpath-ui
    npm ci
    VITE_API_URL=$VITE_API_URL VITE_API_KEY=$VITE_API_KEY npm run build

    # Two-pass deploy to avoid the "Failed to fetch dynamically imported module"
    # error during deploys. A user holding a cached index.html that references
    # the previous build's chunk hashes must still be able to load those chunks
    # for ~15 minutes after deploy, otherwise lazy route imports break.
    #
    # Old chunks left behind by Pass 1 are cleaned up by an S3 lifecycle rule
    # that expires anything under assets/ after 7 days. The rule is defined in
    # scripts/frontend-lifecycle.json and applied to both clearpath-frontend-prod
    # and clarionlabs-frontend-staging. Reapply with:
    #   aws s3api put-bucket-lifecycle-configuration \
    #     --bucket <bucket> --lifecycle-configuration \
    #     file://scripts/frontend-lifecycle.json --region us-east-1
    #
    # Pass 1: upload hashed assets (long-cache, immutable) WITHOUT --delete so
    # the prior build's chunks remain reachable for in-flight sessions.
    echo "--- Pass 1: upload hashed assets (no --delete, long cache) ---"
    aws s3 sync dist/assets/ "s3://$S3_BUCKET/assets/" \
      --cache-control "public,max-age=31536000,immutable" \
      --region us-east-1

    # Pass 2: sync everything else (index.html, favicon, etc) WITH --delete
    # but exclude assets/ so we don't nuke the previous build's chunks. HTML
    # gets no-cache so the next page load picks up the new bundle hashes.
    echo "--- Pass 2: sync html shell with --delete (excludes assets/) ---"
    aws s3 sync dist/ "s3://$S3_BUCKET" \
      --delete --exclude "assets/*" \
      --cache-control "public,max-age=0,must-revalidate" \
      --region us-east-1

    # Invalidate the html shell via /* — hashed assets don't need invalidation
    # because their filenames change per build, but re-invalidating them is
    # harmless. The previous two-path form `--paths "/" "/index.html"` was
    # rejected by the AWS CLI as InvalidArgument on every run since the
    # two-pass deploy landed; using /* is the form the script had before the
    # regression and works on every CLI version.
    aws cloudfront create-invalidation --distribution-id "$CF_DISTRIBUTION" \
      --paths "/*" --region us-east-1
    cd ../..
    echo "--- Frontend deployed: prior build chunks retained for in-flight sessions ---"
  fi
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
