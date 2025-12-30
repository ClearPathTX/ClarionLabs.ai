#!/bin/bash

# Complete deployment script for ClearPath ML Analytics to AWS
# Syncs ALL required files including dependencies and Docker configs

set -e  # Exit on error

# Configuration - use arguments or defaults
AWS_HOST="${1:-}"
AWS_USER="${2:-ubuntu}"
SSH_KEY="${3:-$HOME/.ssh/clearpath-prod-key.pem}"
REMOTE_DIR="${4:-/opt/clearpath-ml-analytics}"

# Validate required parameters
if [ -z "$AWS_HOST" ]; then
    echo "❌ Error: AWS host is required"
    echo ""
    echo "Usage: $0 <aws-host> [aws-user] [ssh-key] [remote-dir]"
    echo ""
    echo "Examples:"
    echo "  $0 3.15.24.114"
    echo "  $0 3.15.24.114 ubuntu ~/.ssh/clearpath-prod-key.pem /opt/clearpath-ml-analytics"
    echo ""
    exit 1
fi

# Detect LOCAL_DIR (current script location)
LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

echo "🚀 Complete Deployment to AWS Production Server"
echo "Server: $AWS_HOST"
echo "User: $AWS_USER"
echo "Remote Dir: $REMOTE_DIR"
echo "Local Dir: $LOCAL_DIR"
echo "SSH Key: $SSH_KEY"
echo "================================================"
echo ""

# Verify SSH key exists
if [ ! -f "$SSH_KEY" ]; then
    echo "❌ Error: SSH key not found at $SSH_KEY"
    exit 1
fi

# Step 1: Sync all backend files INCLUDING dependencies
echo "📦 Step 1/5: Syncing ALL backend files to AWS..."
rsync -avz --progress \
  -e "ssh -i $SSH_KEY" \
  --exclude 'node_modules' \
  --exclude 'dist' \
  --exclude '.venv' \
  --exclude 'venv' \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '.env' \
  --exclude 'logs/*' \
  --exclude '.git' \
  --exclude 'Test' \
  --exclude 'docs' \
  --exclude 'md_files' \
  --exclude 'data' \
  --include 'app/***' \
  --include 'alembic/***' \
  --include 'migrations/***' \
  --include 'scripts/***' \
  --include 'models/***' \
  --include 'pyproject.toml' \
  --include 'requirements.txt' \
  --include 'alembic.ini' \
  --include 'Dockerfile*' \
  --include 'docker-compose.yml' \
  --include '.dockerignore' \
  --exclude '*' \
  "$LOCAL_DIR/" \
  "$AWS_USER@$AWS_HOST:$REMOTE_DIR/"

echo ""

# Step 2: Build frontend locally
echo "🏗️  Step 2/5: Building production frontend..."
if [ ! -d "$LOCAL_DIR/Front_End_UI/clearpath-ui" ]; then
    echo "❌ Error: Frontend directory not found at $LOCAL_DIR/Front_End_UI/clearpath-ui"
    exit 1
fi

cd "$LOCAL_DIR/Front_End_UI/clearpath-ui"
rm -rf node_modules/.vite dist
npm run build

echo ""

# Step 3: Sync frontend to AWS
echo "📦 Step 3/5: Syncing frontend to AWS..."
rsync -avz --progress \
  -e "ssh -i $SSH_KEY" \
  --exclude 'node_modules' \
  --exclude '.env' \
  "$LOCAL_DIR/Front_End_UI/" \
  "$AWS_USER@$AWS_HOST:$REMOTE_DIR/Front_End_UI/"

echo ""

# Step 4: Copy .env file if exists (do this securely)
echo "🔐 Step 4/5: Checking for environment files..."
if [ -f "$LOCAL_DIR/.env" ]; then
  echo "Syncing .env file..."
  scp -i "$SSH_KEY" "$LOCAL_DIR/.env" "$AWS_USER@$AWS_HOST:$REMOTE_DIR/.env"
  echo "✅ .env file synced"
else
  echo "⚠️  No .env file found locally - make sure it exists on AWS server!"
fi

echo ""

# Step 5: Rebuild and restart Docker containers
echo "🐳 Step 5/5: Rebuilding Docker containers on AWS..."
ssh -i "$SSH_KEY" "$AWS_USER@$AWS_HOST" << ENDSSH
cd $REMOTE_DIR

echo "Current directory contents:"
ls -la

echo ""
echo "Stopping existing containers..."
docker-compose down || true

echo ""
echo "Removing old images..."
docker rmi -f clearpath-ml-analytics-backend clearpath-ml-analytics-frontend clearpath-ml-analytics-celery 2>/dev/null || echo "No old images to remove"

echo ""
echo "Building new images (this may take a few minutes)..."
docker-compose build --no-cache

echo ""
echo "Starting services..."
docker-compose up -d

echo ""
echo "Waiting for services to start..."
sleep 15

echo ""
echo "Container status:"
docker-compose ps

echo ""
echo "Checking logs for any immediate errors..."
docker-compose logs --tail=20
ENDSSH

echo ""
echo "🎉 Deployment Complete!"
echo "================================================"
echo ""
echo "🌐 Application URLs:"
echo "   Frontend: http://$AWS_HOST/"
echo "   Backend API: http://$AWS_HOST:8000/health"
echo ""
echo "📊 Useful commands:"
echo "   View backend logs: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose logs -f backend'"
echo "   View frontend logs: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose logs -f frontend'"
echo "   Check status: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose ps'"
echo ""
echo "⏭️  Next: Run ./verify_deployment.sh to check health"
echo ""
