#!/bin/bash
# ClearPath Frontend Deploy Script
# Builds React app and deploys to S3 + CloudFront.
# Much faster than the full deploy-ecs.sh for frontend-only changes.
#
# Usage:
#   ./scripts/deploy-frontend.sh --env staging
#   ./scripts/deploy-frontend.sh --env production

set -euo pipefail

ENV=""

while [[ $# -gt 0 ]]; do
  case $1 in
    --env) ENV="$2"; shift 2 ;;
    --help)
      echo "Usage: $0 --env <staging|production>"
      exit 0 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [[ -z "$ENV" ]]; then
  echo "Error: --env is required (staging or production)"
  exit 1
fi

if [[ "$ENV" == "production" ]]; then
  VITE_API_URL="https://api.clarionlabs.ai"
  S3_BUCKET="clearpath-frontend-prod"
  CF_DISTRIBUTION="E1LWSDOK3PHD72"
else
  VITE_API_URL="https://api-staging.clarionlabs.ai"
  S3_BUCKET="clarionlabs-frontend-staging"
  CF_DISTRIBUTION="E2UMW7QS1UDH23"
fi

# Read VITE_API_KEY from environment or .env file
if [[ -z "${VITE_API_KEY:-}" ]]; then
  VITE_API_KEY=$(grep '^API_KEY=' .env 2>/dev/null | cut -d'=' -f2 || echo "")
fi

# Read VITE_STRIPE_PUBLISHABLE_KEY from environment or .env file
if [[ -z "${VITE_STRIPE_PUBLISHABLE_KEY:-}" ]]; then
  VITE_STRIPE_PUBLISHABLE_KEY=$(grep '^VITE_STRIPE_PUBLISHABLE_KEY=' .env 2>/dev/null | cut -d'=' -f2 || echo "")
fi

echo "=== Deploying frontend to $ENV ==="
echo "    API URL: $VITE_API_URL"
echo "    S3 bucket: $S3_BUCKET"

cd Front_End_UI/clearpath-ui

echo "--- Installing dependencies ---"
npm ci

echo "--- Building React app ---"
VITE_API_URL=$VITE_API_URL VITE_API_KEY=$VITE_API_KEY VITE_STRIPE_PUBLISHABLE_KEY=$VITE_STRIPE_PUBLISHABLE_KEY npm run build

echo "--- Syncing to S3 ---"
aws s3 sync dist/ "s3://$S3_BUCKET" --delete --region us-east-1

echo "--- Invalidating CloudFront cache ---"
aws cloudfront create-invalidation \
  --distribution-id "$CF_DISTRIBUTION" \
  --paths "/index.html" \
  --region us-east-1

cd ../..

echo "=== Frontend deploy to $ENV complete ==="
