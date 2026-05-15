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

# Two-pass deploy to avoid the "Failed to fetch dynamically imported module"
# error during deploys. A user holding a cached index.html that references
# the previous build's chunk hashes must still be able to load those chunks
# for ~15 minutes after deploy, otherwise lazy route imports break.
#
# Old chunks left behind by Pass 1 are cleaned up by an S3 lifecycle rule
# (scripts/frontend-lifecycle.json) that expires assets/ after 7 days.

echo "--- Pass 1: upload hashed assets (no --delete, long cache) ---"
aws s3 sync dist/assets/ "s3://$S3_BUCKET/assets/" \
  --cache-control "public,max-age=31536000,immutable" \
  --region us-east-1

echo "--- Pass 2: sync html shell with --delete (excludes assets/) ---"
aws s3 sync dist/ "s3://$S3_BUCKET" \
  --delete --exclude "assets/*" \
  --cache-control "public,max-age=0,must-revalidate" \
  --region us-east-1

echo "--- Invalidating CloudFront cache ---"
# Use /* (single wildcard) — the previous "/" "/index.html" two-path form
# was rejected by the AWS CLI as InvalidArgument on every run since
# 128d8ca5, leaving CloudFront serving stale html shells until the
# distribution's TTL refreshed naturally. /* covers the html shell
# (the only mutable path; hashed assets are immutable so re-invalidating
# them is harmless) and is the form deploy-frontend.sh used before the
# regression.
aws cloudfront create-invalidation \
  --distribution-id "$CF_DISTRIBUTION" \
  --paths "/*" \
  --region us-east-1

cd ../..

echo "=== Frontend deploy to $ENV complete ==="
