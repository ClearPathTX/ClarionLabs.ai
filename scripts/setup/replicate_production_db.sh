#!/bin/bash
# =============================================================================
# REPLICATE PRODUCTION DATABASE TO LOCAL
# =============================================================================
# This script creates a complete copy of both production databases locally
# for safe multi-tenant migration testing.
#
# Prerequisites:
#   1. Local PostgreSQL container running: docker-compose -f docker-compose.local.yml up -d
#   2. Production database credentials in .env
#   3. Docker installed (uses container for pg_dump/psql)
#
# Usage:
#   ./scripts/setup/replicate_production_db.sh
#
# WARNING: This will DROP and RECREATE local databases!
# =============================================================================

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=============================================="
echo "🔄 Production Database Replication Script"
echo "=============================================="
echo ""

# Load environment variables
if [ -f .env ]; then
    export $(grep -v '^#' .env | xargs)
else
    echo -e "${RED}❌ .env file not found!${NC}"
    exit 1
fi

# Production database settings (from .env)
PROD_HOST="${POSTGRES_SERVER:-clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com}"
PROD_PORT="${POSTGRES_PORT:-5432}"
PROD_USER="${POSTGRES_USER:-postgres}"
PROD_PASSWORD="${POSTGRES_PASSWORD}"
PROD_MARKETING_DB="${POSTGRES_DB:-clarion_postgres}"
PROD_APP_DB="${APP_DB_NAME:-clearpath_app_db}"

# Local database settings
LOCAL_CONTAINER="clearpath-postgres-local"
LOCAL_USER="postgres"
LOCAL_PASSWORD="localdev123"
LOCAL_MARKETING_DB="clarion_postgres_local"
LOCAL_APP_DB="clearpath_app_local"

echo "📍 Production: ${PROD_HOST}:${PROD_PORT}"
echo "📍 Local: Docker container ${LOCAL_CONTAINER}"
echo ""

# Check if production password is set
if [ -z "$PROD_PASSWORD" ]; then
    echo -e "${RED}❌ POSTGRES_PASSWORD not set in .env!${NC}"
    exit 1
fi

# Check if local containers are running
if ! docker ps | grep -q "$LOCAL_CONTAINER"; then
    echo -e "${RED}❌ Local PostgreSQL container not running!${NC}"
    echo "   Run: docker-compose -f docker-compose.local.yml up -d"
    exit 1
fi

echo -e "${YELLOW}⚠️  WARNING: This will DROP and RECREATE local databases!${NC}"
echo ""
read -p "Continue? (y/N) " -n 1 -r
echo ""
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Aborted."
    exit 0
fi

echo ""
echo "=============================================="
echo "Step 1: Dumping production databases..."
echo "=============================================="

# Dump marketing database using Docker container
echo "📦 Dumping ${PROD_MARKETING_DB}... (this may take a few minutes)"
docker exec -e PGPASSWORD="$PROD_PASSWORD" "$LOCAL_CONTAINER" \
    pg_dump \
    -h "$PROD_HOST" \
    -p "$PROD_PORT" \
    -U "$PROD_USER" \
    -d "$PROD_MARKETING_DB" \
    -F c \
    -f /tmp/marketing_db.dump \
    --no-owner \
    --no-acl \
    2>&1 | grep -v "WARNING" || true

echo -e "${GREEN}✅ Marketing database dumped${NC}"

# Dump app database
echo "📦 Dumping ${PROD_APP_DB}..."
docker exec -e PGPASSWORD="$PROD_PASSWORD" "$LOCAL_CONTAINER" \
    pg_dump \
    -h "$PROD_HOST" \
    -p "$PROD_PORT" \
    -U "$PROD_USER" \
    -d "$PROD_APP_DB" \
    -F c \
    -f /tmp/app_db.dump \
    --no-owner \
    --no-acl \
    2>&1 | grep -v "WARNING" || true

echo -e "${GREEN}✅ App database dumped${NC}"

echo ""
echo "=============================================="
echo "Step 2: Recreating local databases..."
echo "=============================================="

# Drop and recreate local databases
echo "🗑️  Dropping local databases..."
docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d postgres \
    -c "DROP DATABASE IF EXISTS ${LOCAL_MARKETING_DB};" \
    2>/dev/null || true

docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d postgres \
    -c "DROP DATABASE IF EXISTS ${LOCAL_APP_DB};" \
    2>/dev/null || true

echo "📝 Creating local databases..."
docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d postgres \
    -c "CREATE DATABASE ${LOCAL_MARKETING_DB};"

docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d postgres \
    -c "CREATE DATABASE ${LOCAL_APP_DB};"

echo -e "${GREEN}✅ Local databases created${NC}"

echo ""
echo "=============================================="
echo "Step 3: Restoring data to local databases..."
echo "=============================================="

# Restore marketing database
echo "📥 Restoring ${LOCAL_MARKETING_DB}... (this may take a few minutes)"
docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    pg_restore \
    -U "$LOCAL_USER" \
    -d "$LOCAL_MARKETING_DB" \
    --no-owner \
    --no-acl \
    /tmp/marketing_db.dump \
    2>&1 | grep -v "WARNING" || true

echo -e "${GREEN}✅ Marketing database restored${NC}"

# Restore app database
echo "📥 Restoring ${LOCAL_APP_DB}..."
docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    pg_restore \
    -U "$LOCAL_USER" \
    -d "$LOCAL_APP_DB" \
    --no-owner \
    --no-acl \
    /tmp/app_db.dump \
    2>&1 | grep -v "WARNING" || true

echo -e "${GREEN}✅ App database restored${NC}"

echo ""
echo "=============================================="
echo "Step 4: Verifying restoration..."
echo "=============================================="

# Count tables in each database
MARKETING_TABLES=$(docker exec "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d "$LOCAL_MARKETING_DB" -t \
    -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';")

APP_TABLES=$(docker exec "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d "$LOCAL_APP_DB" -t \
    -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';")

echo "📊 Marketing database tables:${MARKETING_TABLES}"
echo "📊 App database tables:${APP_TABLES}"

# Count some key records
echo ""
echo "📊 Sample row counts:"

CAMPAIGNS=$(docker exec "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d "$LOCAL_MARKETING_DB" -t \
    -c "SELECT COUNT(*) FROM campaign_performance;" 2>/dev/null || echo "N/A")
echo "   - campaign_performance: ${CAMPAIGNS}"

USERS=$(docker exec "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d "$LOCAL_APP_DB" -t \
    -c "SELECT COUNT(*) FROM users;" 2>/dev/null || echo "N/A")
echo "   - users: ${USERS}"

# Cleanup dump files
echo ""
echo "🧹 Cleaning up dump files..."
docker exec "$LOCAL_CONTAINER" rm -f /tmp/marketing_db.dump /tmp/app_db.dump

echo ""
echo "=============================================="
echo -e "${GREEN}✅ Database replication complete!${NC}"
echo "=============================================="
echo ""
echo "Local databases are now copies of production."
echo "You can connect using:"
echo "  docker exec -it ${LOCAL_CONTAINER} psql -U postgres -d ${LOCAL_MARKETING_DB}"
echo "  docker exec -it ${LOCAL_CONTAINER} psql -U postgres -d ${LOCAL_APP_DB}"
echo ""
echo "Or from host (if psql installed):"
echo "  psql -h localhost -p 5433 -U postgres -d ${LOCAL_MARKETING_DB}"
echo ""
echo "Password: localdev123"
echo ""
