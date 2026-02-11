#!/usr/bin/env python3
"""
Data Migration Script: clearpath_app_db → clarion_postgres

Copies all data from the old app database into the consolidated database.
Run this AFTER alembic migrations (032, 033, 034) have been applied.

Usage:
    # Dry run (no data changes):
    python scripts/migrate_data.py --dry-run

    # Execute migration:
    python scripts/migrate_data.py

    # With custom connection strings:
    python scripts/migrate_data.py \
        --source "postgresql://user:pass@host:5432/clearpath_app_db" \
        --target "postgresql://user:pass@host:5432/clarion_postgres"

    # Merge mode (inserts only rows missing from target by PK):
    python scripts/migrate_data.py --merge --dry-run
    python scripts/migrate_data.py --merge

Safety features:
    - Checks target table exists before copying
    - Default mode: skips tables with existing data (won't overwrite)
    - Merge mode: inserts only rows whose PK doesn't exist in target
    - Uses batch inserts for performance
    - Verifies row counts after migration
    - Can be re-run safely (idempotent)
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

from sqlalchemy import create_engine, text, inspect, MetaData


# Tables that live in clearpath_app_db and need to be copied
# Order matters: parent tables first, then children (FK dependencies)
TABLES_TO_MIGRATE = [
    # Core tables (no FK dependencies on other app tables)
    'users',
    'revoked_tokens',

    # Dependent on users
    'conversations',
    'facilities',
    'facility_services',
    'saas_users',
    'user_activities',
    'security_events',
    'manual_actions',
    'recommendation_feedback',

    # Dependent on conversations
    'messages',
    'conversation_shares',

    # Dependent on users
    'llm_token_usage',
    'user_email_preferences',
    'campaign_alerts',
    'notifications',
    'direct_messages',

    # Chat rooms
    'chat_rooms',
    'chat_room_members',
    'chat_room_messages',

    # Tasks
    'tasks',
    'task_tags',

    # Facilities hierarchy
    'facility_reps',
    'facility_rep_assignments',

    # Dialer sessions
    'rep_dialer_sessions',
    'rep_active_calls',
    'dialer_call_attempts',
    'rep_session_events',
    'rep_daily_stats',

    # Mac mini fleet
    'mac_mini_devices',
    'mac_mini_health_log',

    # SaaS
    'saas_oauth_connections',
    'saas_refresh_tokens',
    'saas_billing_events',
]

# Batch size for INSERT operations
BATCH_SIZE = 1000


def get_connection_strings():
    """Build connection strings from environment variables."""
    # Source: clearpath_app_db
    app_user = os.getenv('APP_DB_USER', os.getenv('POSTGRES_USER', 'postgres'))
    app_pass = os.getenv('APP_DB_PASSWORD', os.getenv('POSTGRES_PASSWORD', ''))
    app_host = os.getenv('APP_DB_SERVER', os.getenv('POSTGRES_SERVER', 'localhost'))
    app_port = os.getenv('APP_DB_PORT', os.getenv('POSTGRES_PORT', '5432'))
    app_name = os.getenv('APP_DB_NAME', 'clearpath_app_db')
    source = f"postgresql://{app_user}:{app_pass}@{app_host}:{app_port}/{app_name}"

    # Target: clarion_postgres
    pg_user = os.getenv('POSTGRES_USER', 'postgres')
    pg_pass = os.getenv('POSTGRES_PASSWORD', '')
    pg_host = os.getenv('POSTGRES_SERVER', 'localhost')
    pg_port = os.getenv('POSTGRES_PORT', '5432')
    pg_name = os.getenv('POSTGRES_DB', 'clarion_postgres')
    target = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_name}"

    return source, target


def coerce_row_types(row_dict, source_col_types, target_col_types):
    """Coerce values when column types differ between source and target.

    Handles cases like:
    - text[] (ARRAY) → jsonb: convert list to JSON string
    """
    for col_name, value in row_dict.items():
        if value is None:
            continue
        src_type = source_col_types.get(col_name, '')
        tgt_type = target_col_types.get(col_name, '')

        # Array → JSONB: convert list to JSON
        if 'ARRAY' in src_type and 'JSON' in tgt_type:
            if isinstance(value, (list, tuple)):
                row_dict[col_name] = json.dumps(list(value))
        # List that should be JSONB
        elif 'JSON' in tgt_type and isinstance(value, (list, dict)):
            row_dict[col_name] = json.dumps(value)

    return row_dict


def get_column_type_map(inspector, table_name):
    """Get a mapping of column name → type string for a table."""
    return {c['name']: str(c['type']) for c in inspector.get_columns(table_name)}


def get_pk_columns(inspector, table_name):
    """Get primary key column names for a table."""
    pk = inspector.get_pk_constraint(table_name)
    return pk.get('constrained_columns', [])


def reset_sequence(tgt, target_inspector, table_name):
    """Reset auto-increment sequence to max PK value."""
    try:
        pk_columns = get_pk_columns(target_inspector, table_name)
        if pk_columns:
            pk_col = pk_columns[0]
            for col in target_inspector.get_columns(table_name):
                if col['name'] == pk_col and col.get('autoincrement', False):
                    seq_name = f"{table_name}_{pk_col}_seq"
                    tgt.execute(text(
                        f"SELECT setval('{seq_name}', "
                        f"COALESCE((SELECT MAX(\"{pk_col}\") FROM \"{table_name}\"), 1), true)"
                    ))
                    break
    except Exception as e:
        print(f"    Warning: Could not reset sequence for {table_name}: {e}")


def merge_table(source_engine, target_engine, table_name, dry_run=False):
    """Merge rows from source into target — only inserts rows whose PK is missing."""
    target_inspector = inspect(target_engine)
    source_inspector = inspect(source_engine)

    # Check source table exists
    if table_name not in source_inspector.get_table_names():
        print(f"  SKIP {table_name}: not found in source database")
        return 0, 'skip_no_source'

    # Check target table exists
    if table_name not in target_inspector.get_table_names():
        print(f"  SKIP {table_name}: not found in target database (run migrations first)")
        return 0, 'skip_no_target'

    # Get primary key columns
    pk_columns = get_pk_columns(target_inspector, table_name)
    if not pk_columns:
        print(f"  SKIP {table_name}: no primary key found (cannot merge)")
        return 0, 'skip_no_pk'

    pk_col = pk_columns[0]

    # Get counts
    with source_engine.connect() as src:
        source_count = src.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()
    with target_engine.connect() as tgt:
        target_count = tgt.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()

    if source_count == 0:
        print(f"  SKIP {table_name}: empty in source")
        return 0, 'skip_empty'

    # Find PKs that exist in target but not in source
    with target_engine.connect() as tgt:
        existing_pks = set()
        result = tgt.execute(text(f'SELECT "{pk_col}" FROM "{table_name}"'))
        for row in result:
            existing_pks.add(row[0])

    # Get column info and type maps for coercion
    source_columns = [c['name'] for c in source_inspector.get_columns(table_name)]
    target_columns = [c['name'] for c in target_inspector.get_columns(table_name)]
    common_columns = [c for c in source_columns if c in target_columns]
    col_list = ', '.join(f'"{c}"' for c in common_columns)
    source_col_types = get_column_type_map(source_inspector, table_name)
    target_col_types = get_column_type_map(target_inspector, table_name)

    # Fetch source rows and filter to only missing PKs
    with source_engine.connect() as src:
        result = src.execute(text(f'SELECT {col_list} FROM "{table_name}" ORDER BY 1'))
        all_rows = result.fetchall()
        column_names = list(result.keys())

    pk_idx = column_names.index(pk_col) if pk_col in column_names else None
    if pk_idx is None:
        print(f"  SKIP {table_name}: PK column {pk_col} not in common columns")
        return 0, 'skip_no_pk'

    missing_rows = [row for row in all_rows if row[pk_idx] not in existing_pks]

    if len(missing_rows) == 0:
        print(f"  OK {table_name}: all {source_count} source rows already in target ({target_count} target rows)")
        return target_count, 'skip_complete'

    if dry_run:
        print(f"  [DRY RUN] {table_name}: would merge {len(missing_rows)} missing rows "
              f"(source={source_count}, target={target_count})")
        return len(missing_rows), 'dry_run'

    print(f"  Merging {table_name}: {len(missing_rows)} new rows "
          f"(source={source_count}, target={target_count})...")

    # Insert missing rows in batches using ON CONFLICT DO NOTHING
    # to handle unique constraints beyond just the PK (e.g. unique email on users)
    processed = 0
    with target_engine.connect() as tgt:
        tgt.execute(text("SET session_replication_role = 'replica'"))

        placeholders = ', '.join(f':{c}' for c in column_names)
        insert_sql = (
            f'INSERT INTO "{table_name}" ({col_list}) VALUES ({placeholders}) '
            f'ON CONFLICT DO NOTHING'
        )

        for i in range(0, len(missing_rows), BATCH_SIZE):
            batch = missing_rows[i:i + BATCH_SIZE]
            batch_dicts = [
                coerce_row_types(dict(zip(column_names, row)), source_col_types, target_col_types)
                for row in batch
            ]
            tgt.execute(text(insert_sql), batch_dicts)
            processed += len(batch)

            if processed % 5000 == 0 and processed > 0:
                print(f"    ... {processed}/{len(missing_rows)} rows processed")

        tgt.execute(text("SET session_replication_role = 'origin'"))
        reset_sequence(tgt, target_inspector, table_name)
        tgt.commit()

    # Verify
    with target_engine.connect() as tgt:
        final_count = tgt.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()

    actually_inserted = final_count - target_count
    conflicts = len(missing_rows) - actually_inserted
    if conflicts > 0:
        print(f"  OK {table_name}: {final_count} rows (+{actually_inserted} merged, "
              f"{conflicts} skipped due to unique constraints)")
    else:
        print(f"  OK {table_name}: {final_count} rows (+{actually_inserted} merged)")

    return actually_inserted, 'merged'


def migrate_table(source_engine, target_engine, table_name, dry_run=False):
    """Copy all rows from source table to target table (skip if target has data)."""
    target_inspector = inspect(target_engine)
    source_inspector = inspect(source_engine)

    # Check source table exists
    if table_name not in source_inspector.get_table_names():
        print(f"  SKIP {table_name}: not found in source database")
        return 0, 'skip_no_source'

    # Check target table exists
    if table_name not in target_inspector.get_table_names():
        print(f"  SKIP {table_name}: not found in target database (run migrations first)")
        return 0, 'skip_no_target'

    # Check source row count
    with source_engine.connect() as src:
        source_count = src.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()

    if source_count == 0:
        print(f"  SKIP {table_name}: empty in source")
        return 0, 'skip_empty'

    # Check target row count
    with target_engine.connect() as tgt:
        target_count = tgt.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()

    if target_count > 0:
        print(f"  SKIP {table_name}: target already has {target_count} rows (source has {source_count})")
        return target_count, 'skip_has_data'

    if dry_run:
        print(f"  [DRY RUN] Would copy {source_count} rows for {table_name}")
        return source_count, 'dry_run'

    # Get column names from source
    source_columns = [c['name'] for c in source_inspector.get_columns(table_name)]
    target_columns = [c['name'] for c in target_inspector.get_columns(table_name)]

    # Only copy columns that exist in both source and target
    common_columns = [c for c in source_columns if c in target_columns]
    col_list = ', '.join(f'"{c}"' for c in common_columns)

    print(f"  Copying {table_name}: {source_count} rows ({len(common_columns)} columns)...")

    # Copy data in batches
    copied = 0
    with source_engine.connect() as src:
        # Fetch all rows (for smaller tables) or batch
        result = src.execute(text(f'SELECT {col_list} FROM "{table_name}" ORDER BY 1'))
        rows = result.fetchall()
        column_names = list(result.keys())

    with target_engine.connect() as tgt:
        # Disable FK checks temporarily for faster inserts
        tgt.execute(text("SET session_replication_role = 'replica'"))

        for i in range(0, len(rows), BATCH_SIZE):
            batch = rows[i:i + BATCH_SIZE]

            # Build INSERT statement with parameterized values
            placeholders = ', '.join(f':{c}' for c in column_names)
            insert_sql = f'INSERT INTO "{table_name}" ({col_list}) VALUES ({placeholders})'

            # Convert rows to dicts
            batch_dicts = [dict(zip(column_names, row)) for row in batch]

            tgt.execute(text(insert_sql), batch_dicts)
            copied += len(batch)

            if copied % 5000 == 0 and copied > 0:
                print(f"    ... {copied}/{source_count} rows copied")

        # Re-enable FK checks
        tgt.execute(text("SET session_replication_role = 'origin'"))

        reset_sequence(tgt, target_inspector, table_name)

        tgt.commit()

    # Verify
    with target_engine.connect() as tgt:
        final_count = tgt.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()

    if final_count == source_count:
        print(f"  OK {table_name}: {final_count} rows (verified)")
    else:
        print(f"  WARNING {table_name}: expected {source_count}, got {final_count}")

    return final_count, 'copied'


def main():
    parser = argparse.ArgumentParser(description='Migrate data from clearpath_app_db to clarion_postgres')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done without making changes')
    parser.add_argument('--merge', action='store_true', help='Merge mode: insert only rows missing from target (by PK)')
    parser.add_argument('--source', help='Source database connection string (clearpath_app_db)')
    parser.add_argument('--target', help='Target database connection string (clarion_postgres)')
    parser.add_argument('--table', help='Migrate only this specific table')
    parser.add_argument('--sslmode', default='require', help='SSL mode (default: require)')
    parser.add_argument('--yes', '-y', action='store_true', help='Skip confirmation prompt')
    args = parser.parse_args()

    # Get connection strings
    if args.source and args.target:
        source_url = args.source
        target_url = args.target
    else:
        source_url, target_url = get_connection_strings()

    # Append sslmode if not already present
    if 'sslmode' not in source_url:
        source_url += f'?sslmode={args.sslmode}'
    if 'sslmode' not in target_url:
        target_url += f'?sslmode={args.sslmode}'

    # Mask passwords for display
    def mask_url(url):
        import re
        return re.sub(r'://([^:]+):([^@]+)@', r'://\1:***@', url)

    print("=" * 70)
    print("DATABASE DATA MIGRATION")
    print("=" * 70)
    print(f"Source: {mask_url(source_url)}")
    print(f"Target: {mask_url(target_url)}")
    mode = 'DRY RUN' if args.dry_run else ('MERGE' if args.merge else 'COPY')
    print(f"Mode:   {mode}")
    print(f"Time:   {datetime.now().isoformat()}")
    print("=" * 70)

    if not args.dry_run and not args.yes:
        if args.merge:
            print("\n⚠️  MERGE MODE: Will insert rows from source whose PK is missing in target.")
            print("    Existing rows in target will NOT be modified.")
        else:
            print("\n⚠️  This will copy data from the source to the target database.")
            print("    Tables with existing data in the target will be SKIPPED.")
        response = input("    Continue? [y/N] ")
        if response.lower() != 'y':
            print("Aborted.")
            sys.exit(0)

    # Create engines
    source_engine = create_engine(source_url, pool_pre_ping=True)
    target_engine = create_engine(target_url, pool_pre_ping=True)

    # Test connections
    try:
        with source_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("\n✓ Source database connected")
    except Exception as e:
        print(f"\n✗ Cannot connect to source: {e}")
        sys.exit(1)

    try:
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("✓ Target database connected")
    except Exception as e:
        print(f"\n✗ Cannot connect to target: {e}")
        sys.exit(1)

    # Determine tables to migrate
    tables = [args.table] if args.table else TABLES_TO_MIGRATE

    # Run migration
    print(f"\nMigrating {len(tables)} tables...\n")
    start_time = time.time()

    results = {}
    for table_name in tables:
        if args.merge:
            count, status = merge_table(source_engine, target_engine, table_name, dry_run=args.dry_run)
        else:
            count, status = migrate_table(source_engine, target_engine, table_name, dry_run=args.dry_run)
        results[table_name] = {'count': count, 'status': status}

    elapsed = time.time() - start_time

    # Summary
    print("\n" + "=" * 70)
    print("MIGRATION SUMMARY")
    print("=" * 70)

    copied = {k: v for k, v in results.items() if v['status'] == 'copied'}
    merged = {k: v for k, v in results.items() if v['status'] == 'merged'}
    skipped = {k: v for k, v in results.items() if v['status'].startswith('skip')}
    dry_runs = {k: v for k, v in results.items() if v['status'] == 'dry_run'}

    total_rows = sum(v['count'] for v in results.values())

    if dry_runs:
        action = "merge" if args.merge else "copy"
        print(f"\n[DRY RUN] Would {action} {sum(v['count'] for v in dry_runs.values())} rows across {len(dry_runs)} tables")
        for table, info in dry_runs.items():
            print(f"  ~ {table}: {info['count']} rows")
    if copied:
        print(f"\nCopied: {sum(v['count'] for v in copied.values())} rows across {len(copied)} tables")
        for table, info in copied.items():
            print(f"  ✓ {table}: {info['count']} rows")
    if merged:
        print(f"\nMerged: {sum(v['count'] for v in merged.values())} rows across {len(merged)} tables")
        for table, info in merged.items():
            print(f"  ✓ {table}: {info['count']} new rows")
    if skipped:
        print(f"\nSkipped: {len(skipped)} tables")
        for table, info in skipped.items():
            reason = info['status'].replace('skip_', '')
            print(f"  - {table}: {reason}")

    print(f"\nElapsed: {elapsed:.1f}s")
    print("=" * 70)

    # Verify total rows if live migration
    changed = {**copied, **merged}
    if changed and not args.dry_run:
        print("\nPost-migration verification:")
        all_ok = True
        with target_engine.connect() as tgt:
            for table_name in changed:
                count = tgt.execute(text(f'SELECT count(*) FROM "{table_name}"')).scalar()
                print(f"  ✓ {table_name}: {count} rows in target")

        print("\n✓ Migration complete!")


if __name__ == '__main__':
    main()
