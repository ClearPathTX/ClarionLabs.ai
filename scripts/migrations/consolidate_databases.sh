#!/bin/bash
# =============================================================================
# Phase 6: Database Consolidation Script
# =============================================================================
# This script consolidates clearpath_app_db into clarion_postgres (marketing DB)
#
# Strategy:
# 1. Export app-only tables from app DB
# 2. Import them into marketing DB
# 3. For overlapping tables where app is master, replace marketing data
# 4. Enable RLS on newly added tables
#
# Prerequisites:
#   1. Local PostgreSQL container running
#   2. Phase 2-4 migrations complete
#
# Usage:
#   ./scripts/migrations/consolidate_databases.sh [--dry-run]
# =============================================================================

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check for dry run flag
DRY_RUN=false
if [ "$1" == "--dry-run" ]; then
    DRY_RUN=true
    echo -e "${YELLOW}⚠️  DRY RUN MODE - No changes will be made${NC}"
    echo ""
fi

# Database settings
LOCAL_CONTAINER="clearpath-postgres-local"
LOCAL_USER="postgres"
LOCAL_PASSWORD="localdev123"
APP_DB="clearpath_app_local"
MARKETING_DB="clarion_postgres_local"

echo "========================================================================"
echo "📦 Phase 6: Database Consolidation"
echo "========================================================================"
echo ""
echo "📍 Source: ${APP_DB}"
echo "📍 Target: ${MARKETING_DB}"
echo ""

# Check if container is running
if ! docker ps | grep -q "$LOCAL_CONTAINER"; then
    echo -e "${RED}❌ Local PostgreSQL container not running!${NC}"
    echo "   Run: docker-compose -f docker-compose.local.yml up -d"
    exit 1
fi

# =============================================================================
# STEP 1: Tables to copy from App DB (don't exist in Marketing DB)
# =============================================================================
APP_ONLY_TABLES=(
    "organizations"
    "organization_members"
    "organization_google_ads_accounts"
    "organization_meta_ads_accounts"
    "audit_log"
    "facilities"
    "facility_reps"
    "lead_messages"
    "message_templates"
    "notifications"
    "user_email_preferences"
    "chat_rooms"
    "chat_room_members"
    "chat_room_messages"
    "direct_messages"
    "conversation_shares"
    "contacts"
    "assessments"
    "prospector_folders"
    "prospector_folder_assignments"
    "prospector_custom_columns"
    "prospector_custom_column_values"
    "saas_users"
    "saas_refresh_tokens"
    "saas_oauth_connections"
    "saas_billing_events"
    "security_events"
    "user_activities"
)

# =============================================================================
# STEP 2: Overlapping tables where App DB is master
# =============================================================================
APP_MASTER_TABLES=(
    "users"
    "conversations"
    "messages"
    "tasks"
    "prospects"
    "websites"
    "website_assets"
    "campaign_alerts"
    "generated_media"
    "facility_rep_assignments"
    "facility_services"
    "prospector_searches"
    "rep_active_calls"
    "rep_dialer_sessions"
)

# power_dialer_leads stays with marketing DB (it has more data there)

echo "========================================================================"
echo "Step 1: Copy app-only tables to marketing DB"
echo "========================================================================"
echo ""

for table in "${APP_ONLY_TABLES[@]}"; do
    # Check if table exists in app DB
    exists=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
        psql -U "$LOCAL_USER" -d "$APP_DB" -t -c \
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = '$table' AND table_schema = 'public';" 2>/dev/null | tr -d ' ')

    if [ "$exists" -eq "0" ]; then
        echo "  ⏭️  Skipping $table (not in app DB)"
        continue
    fi

    # Check if table already exists in marketing DB
    exists_in_marketing=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
        psql -U "$LOCAL_USER" -d "$MARKETING_DB" -t -c \
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = '$table' AND table_schema = 'public';" 2>/dev/null | tr -d ' ')

    if [ "$exists_in_marketing" -gt "0" ]; then
        echo "  ⏭️  Skipping $table (already in marketing DB)"
        continue
    fi

    # Get row count
    count=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
        psql -U "$LOCAL_USER" -d "$APP_DB" -t -c "SELECT COUNT(*) FROM $table;" 2>/dev/null | tr -d ' ')

    echo "  📋 Copying $table ($count rows)..."

    if [ "$DRY_RUN" = true ]; then
        echo "     [DRY RUN] Would copy table structure and data"
    else
        # Dump table from app DB
        docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
            pg_dump -U "$LOCAL_USER" -d "$APP_DB" \
            --table="$table" \
            --no-owner --no-acl \
            -f "/tmp/${table}.sql" 2>/dev/null

        # Restore to marketing DB
        docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
            psql -U "$LOCAL_USER" -d "$MARKETING_DB" \
            -f "/tmp/${table}.sql" 2>/dev/null

        # Cleanup
        docker exec "$LOCAL_CONTAINER" rm -f "/tmp/${table}.sql"

        echo -e "     ${GREEN}✅ Done${NC}"
    fi
done

echo ""
echo "========================================================================"
echo "Step 2: Migrate overlapping tables (app is master)"
echo "========================================================================"
echo ""

for table in "${APP_MASTER_TABLES[@]}"; do
    # Get counts from both DBs
    app_count=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
        psql -U "$LOCAL_USER" -d "$APP_DB" -t -c "SELECT COUNT(*) FROM $table;" 2>/dev/null | tr -d ' ')

    mkt_count=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
        psql -U "$LOCAL_USER" -d "$MARKETING_DB" -t -c "SELECT COUNT(*) FROM $table;" 2>/dev/null | tr -d ' ')

    echo "  🔄 Migrating $table (app: $app_count, marketing: $mkt_count)..."

    if [ "$DRY_RUN" = true ]; then
        echo "     [DRY RUN] Would replace marketing data with app data"
    else
        # Truncate marketing table
        docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
            psql -U "$LOCAL_USER" -d "$MARKETING_DB" -c \
            "TRUNCATE TABLE $table CASCADE;" 2>/dev/null

        # Dump data from app DB (data only)
        docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
            pg_dump -U "$LOCAL_USER" -d "$APP_DB" \
            --table="$table" \
            --data-only \
            --no-owner --no-acl \
            -f "/tmp/${table}_data.sql" 2>/dev/null

        # Import to marketing DB
        docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
            psql -U "$LOCAL_USER" -d "$MARKETING_DB" \
            -f "/tmp/${table}_data.sql" 2>/dev/null || true

        # Cleanup
        docker exec "$LOCAL_CONTAINER" rm -f "/tmp/${table}_data.sql"

        # Verify
        new_count=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
            psql -U "$LOCAL_USER" -d "$MARKETING_DB" -t -c "SELECT COUNT(*) FROM $table;" 2>/dev/null | tr -d ' ')

        echo -e "     ${GREEN}✅ Done (now: $new_count rows)${NC}"
    fi
done

echo ""
echo "========================================================================"
echo "Step 3: Verify consolidation"
echo "========================================================================"
echo ""

# Count tables
app_tables=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d "$APP_DB" -t -c \
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';" 2>/dev/null | tr -d ' ')

mkt_tables=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
    psql -U "$LOCAL_USER" -d "$MARKETING_DB" -t -c \
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';" 2>/dev/null | tr -d ' ')

echo "📊 App DB tables: $app_tables"
echo "📊 Marketing DB tables (after consolidation): $mkt_tables"
echo ""

# Verify key tables
echo "📊 Key table row counts in Marketing DB:"
for table in organizations users notifications power_dialer_leads; do
    count=$(docker exec -e PGPASSWORD="$LOCAL_PASSWORD" "$LOCAL_CONTAINER" \
        psql -U "$LOCAL_USER" -d "$MARKETING_DB" -t -c "SELECT COUNT(*) FROM $table;" 2>/dev/null | tr -d ' ')
    echo "   - $table: $count"
done

echo ""
echo "========================================================================"
if [ "$DRY_RUN" = true ]; then
    echo -e "${YELLOW}⚠️  DRY RUN COMPLETE - No changes were made${NC}"
else
    echo -e "${GREEN}✅ Database consolidation complete!${NC}"
fi
echo "========================================================================"
echo ""
echo "Next steps:"
echo "  1. Run: python scripts/migrations/enable_rls_on_marketing_tables.py"
echo "  2. Update app/core/config.py for single database"
echo "  3. Update app/db/session.py to use single database"
echo "  4. Update all routes to use unified get_db()"
echo ""
