#!/bin/bash

# ============================================================================
# ClearPath ML Analytics - Optimized AWS Deployment Script
# ============================================================================
# Features:
# - Smart Docker layer caching (5-10x faster)
# - Automatic dependency change detection
# - Health check verification
# - Deployment timing
# - Multiple deployment modes
# ============================================================================

set -e  # Exit on error

# Parse flags
FULL_REBUILD=false
SKIP_FRONTEND=false
SKIP_BACKEND=false
CODE_ONLY=false
POSITIONAL_ARGS=()

while [[ $# -gt 0 ]]; do
  case $1 in
    --full-rebuild)
      FULL_REBUILD=true
      shift
      ;;
    --skip-frontend)
      SKIP_FRONTEND=true
      shift
      ;;
    --skip-backend)
      SKIP_BACKEND=true
      shift
      ;;
    --code-only)
      CODE_ONLY=true
      SKIP_FRONTEND=true
      shift
      ;;
    --help)
      echo "Usage: $0 <aws-host> [aws-user] [ssh-key] [remote-dir] [options]"
      echo ""
      echo "Options:"
      echo "  --full-rebuild    Force complete Docker rebuild (slow, use when dependencies change)"
      echo "  --skip-frontend   Skip frontend build and sync (backend only)"
      echo "  --skip-backend    Skip backend sync (frontend only)"
      echo "  --code-only       FASTEST: Sync code + restart containers (no Docker build)"
      echo "  --help           Show this help message"
      echo ""
      echo "Examples:"
      echo "  # Fast deploy (uses Docker cache)"
      echo "  $0 <your-server-ip>  # Legacy EC2 - production now on ECS Fargate"
      echo ""
      echo "  # Full rebuild (after adding npm/pip packages)"
      echo "  $0 <your-server-ip> --full-rebuild"
      echo ""
      echo "  # Backend only (code changes)"
      echo "  $0 <your-server-ip> --skip-frontend"
      echo ""
      echo "  # Code-only deploy (FASTEST - just sync and restart)"
      echo "  $0 <your-server-ip> --code-only"
      echo ""
      echo "  # Frontend only (UI changes)"
      echo "  $0 <your-server-ip> --skip-backend"
      exit 0
      ;;
    -*)
      echo "Unknown option: $1"
      echo "Use --help for usage information"
      exit 1
      ;;
    *)
      POSITIONAL_ARGS+=("$1")
      shift
      ;;
  esac
done

# Restore positional parameters
set -- "${POSITIONAL_ARGS[@]}"

# Configuration - use arguments or defaults
AWS_HOST="${1:-}"
AWS_USER="${2:-ubuntu}"
SSH_KEY="${3:-$HOME/Documents/ssh/clearpath-prod-key.pem}"
REMOTE_DIR="${4:-/opt/clearpath-ml-analytics}"

# Validate required parameters
if [ -z "$AWS_HOST" ]; then
    echo "❌ Error: AWS host is required"
    echo ""
    echo "Usage: $0 <aws-host> [aws-user] [ssh-key] [remote-dir] [options]"
    echo "Use --help for full options"
    echo ""
    exit 1
fi

# Detect LOCAL_DIR (current script location)
LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Start deployment timer
DEPLOY_START_TIME=$(date +%s)

# Smart dependency change detection (skip if CODE_ONLY or forced)
DEPS_CHANGED=false
if [ "$CODE_ONLY" = true ]; then
    echo "🚀 Code-only mode - skipping dependency check and Docker build"
elif [ "$FULL_REBUILD" = false ]; then
    echo "🔍 Checking for dependency changes..."
    # Check all commits not yet on origin/main (handles multiple local commits)
    if git diff origin/main --name-only 2>/dev/null | grep -q -E "(requirements\.txt|package\.json|package-lock\.json|Dockerfile)"; then
        DEPS_CHANGED=true
        echo "⚠️  Dependency files changed - will force full rebuild"
        FULL_REBUILD=true
    else
        echo "✅ No dependency changes detected - using Docker cache"
    fi
fi

echo ""
echo "🚀 ClearPath ML Analytics - AWS Deployment"
echo "================================================"
echo "Server:       $AWS_HOST"
echo "User:         $AWS_USER"
echo "Remote Dir:   $REMOTE_DIR"
echo "Local Dir:    $LOCAL_DIR"
echo "SSH Key:      $SSH_KEY"
if [ "$CODE_ONLY" = true ]; then
    echo "Mode:         CODE-ONLY (sync + restart) 🚀"
elif [ "$FULL_REBUILD" = true ]; then
    echo "Mode:         FULL REBUILD 🐌"
else
    echo "Mode:         FAST (Docker cached) ⚡"
fi
echo "Backend:      $([ "$SKIP_BACKEND" = true ] && echo "SKIPPED" || echo "ENABLED")"
echo "Frontend:     $([ "$SKIP_FRONTEND" = true ] && echo "SKIPPED" || echo "ENABLED")"
echo "================================================"
echo ""

# Verify SSH key exists
if [ ! -f "$SSH_KEY" ]; then
    echo "❌ Error: SSH key not found at $SSH_KEY"
    exit 1
fi

# Verify we're on main branch (safety check)
CURRENT_BRANCH=$(git branch --show-current 2>/dev/null || echo "unknown")
if [ "$CURRENT_BRANCH" != "main" ] && [ "$CURRENT_BRANCH" != "master" ]; then
    echo "⚠️  WARNING: You're deploying from branch '$CURRENT_BRANCH' (not main)"
    echo "   Best practice: Merge to main first, then deploy"
    echo ""
    read -p "   Continue anyway? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo "❌ Deployment cancelled"
        exit 1
    fi
fi

# Step 1: Sync backend files (unless skipped)
if [ "$SKIP_BACKEND" = false ]; then
    echo "📦 Step 1/5: Syncing backend files to AWS..."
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
      --include 'docker-compose.prod.yml' \
      --include 'nginx/***' \
      --include '.dockerignore' \
      --include 'area_code_to_state_mapping.py' \
      --exclude '*' \
      "$LOCAL_DIR/" \
      "$AWS_USER@$AWS_HOST:$REMOTE_DIR/"
    echo "✅ Backend files synced"
else
    echo "⏭️  Step 1/5: Skipping backend sync"
fi

echo ""

# Step 2: Build frontend locally (unless skipped)
if [ "$SKIP_FRONTEND" = false ]; then
    echo "🏗️  Step 2/5: Building production frontend..."
    if [ ! -d "$LOCAL_DIR/Front_End_UI/clearpath-ui" ]; then
        echo "❌ Error: Frontend directory not found at $LOCAL_DIR/Front_End_UI/clearpath-ui"
        exit 1
    fi

    cd "$LOCAL_DIR/Front_End_UI/clearpath-ui"
    rm -rf node_modules/.vite dist
    npm run build
    echo "✅ Frontend built"
else
    echo "⏭️  Step 2/5: Skipping frontend build"
fi

echo ""

# Step 3: Sync frontend to AWS (unless skipped)
if [ "$SKIP_FRONTEND" = false ]; then
    echo "📦 Step 3/5: Syncing frontend to AWS..."
    rsync -avz --progress \
      -e "ssh -i $SSH_KEY" \
      --exclude 'node_modules' \
      --exclude '.env' \
      "$LOCAL_DIR/Front_End_UI/" \
      "$AWS_USER@$AWS_HOST:$REMOTE_DIR/Front_End_UI/"
    echo "✅ Frontend synced"
else
    echo "⏭️  Step 3/5: Skipping frontend sync"
fi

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
if [ "$CODE_ONLY" = true ]; then
    echo "🐳 Step 5/5: Restarting Docker containers (no rebuild)..."

    ssh -i "$SSH_KEY" "$AWS_USER@$AWS_HOST" << ENDSSH
cd $REMOTE_DIR

echo "📁 Current directory contents:"
ls -la | head -20

echo ""
echo "🔄 Restarting backend and celery services..."
docker-compose -f docker-compose.prod.yml restart backend celery

echo ""
echo "⏳ Waiting for services to start..."
sleep 10

echo ""
echo "🗄️  Running database migrations..."
docker exec clearpath-backend alembic upgrade head && echo "✅ Migrations applied successfully" || echo "⚠️  Migration failed - check logs"

echo ""
echo "📊 Container status:"
docker-compose -f docker-compose.prod.yml ps

echo ""
echo "📋 Recent logs:"
docker-compose -f docker-compose.prod.yml logs --tail=20 backend celery
ENDSSH
else
    echo "🐳 Step 5/5: Rebuilding Docker containers on AWS..."

    # Pass rebuild flag to remote server
    if [ "$FULL_REBUILD" = true ]; then
        BUILD_CACHE_FLAG="--no-cache"
        BUILD_MODE="FULL REBUILD (no cache)"
    else
        BUILD_CACHE_FLAG=""
        BUILD_MODE="FAST (with cache)"
    fi

    ssh -i "$SSH_KEY" "$AWS_USER@$AWS_HOST" << ENDSSH
cd $REMOTE_DIR

echo "📁 Current directory contents:"
ls -la | head -20

echo ""
echo "🔨 Building Docker images ($BUILD_MODE)..."
docker-compose -f docker-compose.prod.yml build $BUILD_CACHE_FLAG

echo ""
echo "🔄 Restarting services with new images (zero-downtime)..."
docker-compose -f docker-compose.prod.yml up -d --force-recreate --remove-orphans

echo ""
echo "⏳ Waiting for services to start..."
sleep 15

echo ""
echo "🗄️  Running database migrations..."
docker exec clearpath-backend alembic upgrade head && echo "✅ Migrations applied successfully" || echo "⚠️  Migration failed - check logs"

echo ""
echo "📊 Container status:"
docker-compose -f docker-compose.prod.yml ps

echo ""
echo "📋 Recent logs:"
docker-compose -f docker-compose.prod.yml logs --tail=20
ENDSSH
fi

echo ""
echo "🏥 Verifying deployment health..."

# Health check for backend (via nginx - port 8000 is not exposed externally in production)
BACKEND_HEALTHY=false
for i in {1..3}; do
    echo "   Attempt $i/3: Checking backend health..."
    if curl -sf -m 10 "http://$AWS_HOST/health" > /dev/null 2>&1; then
        BACKEND_HEALTHY=true
        echo "   ✅ Backend is healthy"
        break
    else
        if [ $i -lt 3 ]; then
            echo "   ⏳ Backend not ready yet, waiting 10s..."
            sleep 10
        fi
    fi
done

# Health check for frontend (via nginx)
FRONTEND_HEALTHY=false
echo "   Checking frontend health..."
if curl -sf -m 10 "http://$AWS_HOST/" > /dev/null 2>&1; then
    FRONTEND_HEALTHY=true
    echo "   ✅ Frontend is healthy"
else
    echo "   ⚠️  Frontend health check failed"
fi

# Calculate deployment time
DEPLOY_END_TIME=$(date +%s)
DEPLOY_DURATION=$((DEPLOY_END_TIME - DEPLOY_START_TIME))
DEPLOY_MINUTES=$((DEPLOY_DURATION / 60))
DEPLOY_SECONDS=$((DEPLOY_DURATION % 60))

echo ""
echo "================================================"
echo "🎉 Deployment Complete!"
echo "================================================"
echo "⏱️  Duration: ${DEPLOY_MINUTES}m ${DEPLOY_SECONDS}s"
echo ""

# Health status summary
if [ "$BACKEND_HEALTHY" = true ] && [ "$FRONTEND_HEALTHY" = true ]; then
    echo "✅ Health Status: ALL SYSTEMS OPERATIONAL"
elif [ "$BACKEND_HEALTHY" = true ]; then
    echo "⚠️  Health Status: Backend OK, Frontend needs attention"
elif [ "$FRONTEND_HEALTHY" = true ]; then
    echo "⚠️  Health Status: Frontend OK, Backend needs attention"
else
    echo "❌ Health Status: BOTH services need attention"
fi

echo ""
echo "🌐 Application URLs:"
echo "   Frontend: http://$AWS_HOST/"
echo "   Backend Health: http://$AWS_HOST/health"
echo "   API Docs: http://$AWS_HOST/docs"
echo ""
echo "📊 Useful commands:"
echo "   View backend logs: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose -f docker-compose.prod.yml logs -f backend'"
echo "   View frontend logs: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose -f docker-compose.prod.yml logs -f frontend'"
echo "   View nginx logs: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose -f docker-compose.prod.yml logs -f nginx'"
echo "   Check status: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose -f docker-compose.prod.yml ps'"
echo "   Restart services: ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose -f docker-compose.prod.yml restart'"
echo ""

# Show warning if health checks failed
if [ "$BACKEND_HEALTHY" = false ] || [ "$FRONTEND_HEALTHY" = false ]; then
    echo "⚠️  WARNING: Some health checks failed. Check the logs:"
    echo "   ssh -i $SSH_KEY $AWS_USER@$AWS_HOST 'cd $REMOTE_DIR && docker-compose logs --tail=50'"
    echo ""
fi
