#!/bin/bash

# ClearPath ML Analytics - Database Backup Verification Script
# This script ensures your database backup is valid before deployment

set -e  # Exit on any error

echo "======================================"
echo "Database Backup Verification Script"
echo "======================================"
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if backup file argument is provided
if [ $# -eq 0 ]; then
    echo -e "${YELLOW}Usage: ./verify_backup.sh backup_file.sql${NC}"
    echo "Looking for recent backup files..."
    echo ""

    # List recent backup files
    LATEST_BACKUP=$(ls -t backup_*.sql 2>/dev/null | head -1)

    if [ -z "$LATEST_BACKUP" ]; then
        echo -e "${RED}❌ No backup files found!${NC}"
        echo "Please run: pg_dump -h your-rds-endpoint -U postgres -d clearpath_app_db > backup_$(date +%Y%m%d_%H%M%S).sql"
        exit 1
    else
        echo -e "${GREEN}Found latest backup: $LATEST_BACKUP${NC}"
        BACKUP_FILE=$LATEST_BACKUP
    fi
else
    BACKUP_FILE=$1
fi

# Check if file exists
if [ ! -f "$BACKUP_FILE" ]; then
    echo -e "${RED}❌ Backup file not found: $BACKUP_FILE${NC}"
    exit 1
fi

echo ""
echo "Verifying backup file: $BACKUP_FILE"
echo "======================================"

# 1. Check file size
FILE_SIZE=$(du -h "$BACKUP_FILE" | cut -f1)
FILE_SIZE_BYTES=$(stat -f%z "$BACKUP_FILE" 2>/dev/null || stat -c%s "$BACKUP_FILE" 2>/dev/null || echo "0")

echo -n "1. Checking file size... "
if [ "$FILE_SIZE_BYTES" -lt 1000 ]; then
    echo -e "${RED}❌ File too small ($FILE_SIZE)${NC}"
    echo "   Backup appears to be empty or corrupted"
    exit 1
else
    echo -e "${GREEN}✓ $FILE_SIZE${NC}"
fi

# 2. Check for PostgreSQL header
echo -n "2. Checking PostgreSQL format... "
if head -1 "$BACKUP_FILE" | grep -q "PostgreSQL database dump"; then
    echo -e "${GREEN}✓ Valid PostgreSQL dump${NC}"
else
    echo -e "${RED}❌ Not a valid PostgreSQL dump${NC}"
    echo "   First line should contain 'PostgreSQL database dump'"
    exit 1
fi

# 3. Check for critical tables
echo -n "3. Checking for critical tables... "
REQUIRED_TABLES=(
    "recommendation_feedback"
    "manual_actions"
    "users"
    "campaigns"
)

MISSING_TABLES=()
for table in "${REQUIRED_TABLES[@]}"; do
    if ! grep -q "CREATE TABLE.*$table" "$BACKUP_FILE"; then
        MISSING_TABLES+=($table)
    fi
done

if [ ${#MISSING_TABLES[@]} -eq 0 ]; then
    echo -e "${GREEN}✓ All critical tables found${NC}"
else
    echo -e "${YELLOW}⚠ Warning: Some tables not found: ${MISSING_TABLES[*]}${NC}"
    echo "   This might be okay if tables don't exist yet"
fi

# 4. Check for data insertions
echo -n "4. Checking for data... "
if grep -q "INSERT INTO" "$BACKUP_FILE"; then
    DATA_ROWS=$(grep -c "INSERT INTO" "$BACKUP_FILE")
    echo -e "${GREEN}✓ Found $DATA_ROWS INSERT statements${NC}"
else
    echo -e "${YELLOW}⚠ No INSERT statements found${NC}"
    echo "   Database might be empty"
fi

# 5. Check backup completeness
echo -n "5. Checking backup completeness... "
if tail -5 "$BACKUP_FILE" | grep -q "PostgreSQL database dump complete"; then
    echo -e "${GREEN}✓ Backup completed successfully${NC}"
else
    echo -e "${RED}❌ Backup may be incomplete${NC}"
    echo "   Last line should contain 'PostgreSQL database dump complete'"
    echo "   Last 5 lines of file:"
    tail -5 "$BACKUP_FILE" | sed 's/^/   /'
    exit 1
fi

# 6. Generate backup metadata
echo ""
echo "======================================"
echo -e "${GREEN}✅ BACKUP VERIFICATION PASSED${NC}"
echo "======================================"
echo ""
echo "Backup Details:"
echo "  File: $BACKUP_FILE"
echo "  Size: $FILE_SIZE"
echo "  Created: $(ls -lh "$BACKUP_FILE" | awk '{print $6, $7, $8}')"
echo "  Tables: $(grep -c "CREATE TABLE" "$BACKUP_FILE") tables"
echo "  Data: $(grep -c "INSERT INTO" "$BACKUP_FILE") inserts"
echo ""

# Create backup metadata file
METADATA_FILE="${BACKUP_FILE%.sql}_metadata.txt"
cat > "$METADATA_FILE" << EOF
Backup Verification Report
==========================
Timestamp: $(date)
Backup File: $BACKUP_FILE
File Size: $FILE_SIZE
Verification: PASSED

Tables Found: $(grep -c "CREATE TABLE" "$BACKUP_FILE")
Insert Statements: $(grep -c "INSERT INTO" "$BACKUP_FILE")
Sequences: $(grep -c "CREATE SEQUENCE" "$BACKUP_FILE")
Indexes: $(grep -c "CREATE INDEX" "$BACKUP_FILE")
Constraints: $(grep -c "ADD CONSTRAINT" "$BACKUP_FILE")

Verified By: $USER
Host: $(hostname)
EOF

echo "Metadata saved to: $METADATA_FILE"
echo ""
echo -e "${GREEN}✓ Safe to proceed with deployment!${NC}"
echo ""
echo "Next steps:"
echo "1. Upload backup to S3: aws s3 cp $BACKUP_FILE s3://your-bucket/backups/"
echo "2. Proceed with deployment checklist"
echo ""

# Optional: Test restore (commented out for safety)
# echo "To test restore to a temporary database:"
# echo "  createdb temp_restore_test"
# echo "  psql temp_restore_test < $BACKUP_FILE"
# echo "  dropdb temp_restore_test"

exit 0