#!/bin/bash
# ClearPath ECS Deploy Script
# Builds, pushes, and deploys to ECS Fargate.
# Mirrors the GitHub Actions workflow for local/emergency use.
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
  FRONTEND_HOST="frontend.clearpath.local"
  VITE_API_URL="https://www.clarionlabs.ai"
  SUFFIX=""
else
  TAG="staging"
  FRONTEND_HOST="frontend-staging.clearpath.local"
  VITE_API_URL="https://staging.clarionlabs.ai"
  SUFFIX="-staging"
fi

echo "=== Deploying to $ENV (tag: $TAG, services: $SERVICE) ==="

# Login to ECR
aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $ECR

if [[ "$SKIP_BUILD" == "false" ]]; then
  if [[ "$SERVICE" == "all" || "$SERVICE" == "backend" ]]; then
    echo "--- Building backend ---"
    docker build --platform linux/amd64 -t $ECR/clearpath/backend:$TAG -f Dockerfile .
    echo "--- Building nginx sidecar ---"
    docker build --platform linux/amd64 --build-arg FRONTEND_HOST=$FRONTEND_HOST -t $ECR/clearpath/nginx:$TAG -f Dockerfile.nginx .
    docker push $ECR/clearpath/backend:$TAG
    docker push $ECR/clearpath/nginx:$TAG
  fi

  if [[ "$SERVICE" == "all" || "$SERVICE" == "celery" ]]; then
    echo "--- Building celery ---"
    docker build --platform linux/amd64 -t $ECR/clearpath/celery-worker:$TAG -f Dockerfile.celery .
    docker push $ECR/clearpath/celery-worker:$TAG
  fi

  if [[ "$SERVICE" == "all" || "$SERVICE" == "frontend" ]]; then
    echo "--- Building frontend ---"
    cd Front_End_UI/clearpath-ui
    cp ../../nginx/frontend-ecs.conf nginx.conf
    docker build --platform linux/amd64 --build-arg VITE_API_URL=$VITE_API_URL -t $ECR/clearpath/frontend:$TAG .
    docker push $ECR/clearpath/frontend:$TAG
    cd ../..
  fi
fi

# Force new deployments
SERVICES_TO_UPDATE=()
if [[ "$SERVICE" == "all" || "$SERVICE" == "backend" ]]; then
  SERVICES_TO_UPDATE+=("clearpath-backend${SUFFIX}")
fi
if [[ "$SERVICE" == "all" || "$SERVICE" == "celery" ]]; then
  SERVICES_TO_UPDATE+=("clearpath-celery${SUFFIX}" "clearpath-celery-beat${SUFFIX}")
fi
if [[ "$SERVICE" == "all" || "$SERVICE" == "frontend" ]]; then
  SERVICES_TO_UPDATE+=("clearpath-frontend${SUFFIX}")
fi

for svc in "${SERVICES_TO_UPDATE[@]}"; do
  echo "--- Forcing new deployment: $svc ---"
  aws ecs update-service --cluster $CLUSTER --service $svc --force-new-deployment --region $REGION --no-cli-pager
done

if [[ "$WAIT" == "true" ]]; then
  echo "--- Waiting for services to stabilize ---"
  aws ecs wait services-stable --cluster $CLUSTER --services "${SERVICES_TO_UPDATE[@]}" --region $REGION
  echo "All services stable!"
fi

echo "=== Deploy to $ENV complete ==="
