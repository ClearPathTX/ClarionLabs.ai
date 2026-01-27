#!/usr/bin/env python3
"""
Fix historical leads with incorrect max_attempts values.

This script:
1. Finds leads with max_attempts=6 (old CSV import default)
2. Updates max_attempts to the correct cumulative value based on lead age
3. Revives leads incorrectly marked as 'not_interested' due to old per-group logic

CUMULATIVE MAX ATTEMPTS:
- New (0-24h): 7 attempts
- Recent (24-72h): 10 attempts (7 + 3)
- Older (72-168h): 13 attempts (10 + 3)
- Stale (168h+): 15 attempts (13 + 2)

Usage:
    python scripts/fix_historical_max_attempts.py [--dry-run]

Options:
    --dry-run    Preview changes without committing to database
"""

import os
import sys
from datetime import datetime
from pathlib import Path

# Load .env file from project root
from dotenv import load_dotenv
project_root = Path(__file__).parent.parent
load_dotenv(project_root / ".env")

from sqlalchemy import create_engine, text

# Database connection - power_dialer_leads is in the marketing database (clarion_postgres)
db_server = os.getenv("POSTGRES_SERVER", "localhost")
db_user = os.getenv("POSTGRES_USER", "postgres")
db_password = os.getenv("POSTGRES_PASSWORD", "")
db_name = os.getenv("POSTGRES_DB", "clarion_postgres")
db_port = os.getenv("POSTGRES_PORT", "5432")

db_url = f"postgresql://{db_user}:{db_password}@{db_server}:{db_port}/{db_name}"


def get_cumulative_max_attempts(age_hours: float) -> int:
    """Get cumulative max attempts based on lead age."""
    if age_hours < 24:
        return 7   # New: 7 attempts
    elif age_hours < 72:
        return 10  # Recent: 7 + 3 = 10 attempts
    elif age_hours < 168:
        return 13  # Older: 10 + 3 = 13 attempts
    else:
        return 15  # Stale: 13 + 2 = 15 attempts


def get_age_group_name(age_hours: float) -> str:
    """Get age group name for logging."""
    if age_hours < 24:
        return "New"
    elif age_hours < 72:
        return "Recent"
    elif age_hours < 168:
        return "Older"
    else:
        return "Stale"


def fix_historical_leads(dry_run: bool = False):
    """Fix leads with incorrect max_attempts values."""
    engine = create_engine(db_url)
    now = datetime.utcnow()

    def get_age_hours(created_at, created_time):
        """Calculate lead age in hours, handling timezone-aware datetimes."""
        effective_created = created_time or created_at
        if effective_created is None:
            return 9999  # Very old if no date
        # Make naive if timezone-aware
        if hasattr(effective_created, 'tzinfo') and effective_created.tzinfo is not None:
            effective_created = effective_created.replace(tzinfo=None)
        return (now - effective_created).total_seconds() / 3600

    with engine.connect() as conn:
        # ==================================================================
        # STEP 1: Fix leads with max_attempts=6 (old CSV import default)
        # ==================================================================
        print("\n" + "=" * 60)
        print("STEP 1: Fixing leads with max_attempts=6 (old import default)")
        print("=" * 60)

        result = conn.execute(text("""
            SELECT id, created_at, created_time, attempts, max_attempts, dialer_status
            FROM power_dialer_leads
            WHERE max_attempts = 6
            ORDER BY created_at DESC
        """))

        leads_to_fix = result.fetchall()
        print(f"Found {len(leads_to_fix)} leads with max_attempts=6")

        fixed_count = 0
        for lead in leads_to_fix:
            lead_id, created_at, created_time, attempts, max_attempts, dialer_status = lead

            age_hours = get_age_hours(created_at, created_time)
            new_max_attempts = get_cumulative_max_attempts(age_hours)
            age_group = get_age_group_name(age_hours)

            print(f"  Lead {lead_id}: age={age_hours:.1f}h ({age_group}), "
                  f"attempts={attempts}, max_attempts: 6 -> {new_max_attempts}")

            if not dry_run:
                conn.execute(text("""
                    UPDATE power_dialer_leads
                    SET max_attempts = :new_max
                    WHERE id = :lead_id
                """), {"new_max": new_max_attempts, "lead_id": lead_id})
                fixed_count += 1

        if not dry_run and fixed_count > 0:
            conn.commit()
            print(f"\n  Updated {fixed_count} leads")

        # ==================================================================
        # STEP 2: Revive leads incorrectly marked as not_interested
        # ==================================================================
        print("\n" + "=" * 60)
        print("STEP 2: Reviving incorrectly exhausted leads")
        print("=" * 60)

        # Find leads marked 'not_interested' that still have attempts left
        # under the new cumulative logic
        result = conn.execute(text("""
            SELECT
                id,
                created_at,
                created_time,
                attempts,
                max_attempts,
                dialer_status,
                keep_in_dialer
            FROM power_dialer_leads
            WHERE dialer_status = 'not_interested'
            AND keep_in_dialer = true
            ORDER BY created_at DESC
        """))

        exhausted_leads = result.fetchall()
        print(f"Found {len(exhausted_leads)} leads marked 'not_interested' (still in dialer)")

        revived_count = 0
        for lead in exhausted_leads:
            lead_id, created_at, created_time, attempts, max_attempts, dialer_status, keep_in_dialer = lead

            age_hours = get_age_hours(created_at, created_time)
            new_max_attempts = get_cumulative_max_attempts(age_hours)
            age_group = get_age_group_name(age_hours)

            # Check if lead has attempts remaining under new cumulative logic
            attempts = attempts or 0
            if attempts < new_max_attempts:
                remaining = new_max_attempts - attempts
                print(f"  Lead {lead_id}: age={age_hours:.1f}h ({age_group}), "
                      f"attempts={attempts}/{new_max_attempts}, "
                      f"REVIVING ({remaining} attempts remaining)")

                if not dry_run:
                    conn.execute(text("""
                        UPDATE power_dialer_leads
                        SET dialer_status = 'retry',
                            max_attempts = :new_max
                        WHERE id = :lead_id
                    """), {"new_max": new_max_attempts, "lead_id": lead_id})
                    revived_count += 1
            else:
                print(f"  Lead {lead_id}: age={age_hours:.1f}h ({age_group}), "
                      f"attempts={attempts}/{new_max_attempts}, "
                      f"TRULY EXHAUSTED (keeping not_interested)")

        if not dry_run and revived_count > 0:
            conn.commit()
            print(f"\n  Revived {revived_count} leads")

        # ==================================================================
        # STEP 3: Summary
        # ==================================================================
        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)

        if dry_run:
            print("DRY RUN - No changes were made")
            print(f"  Would fix max_attempts for: {len(leads_to_fix)} leads")
            print(f"  Would revive: {revived_count} leads")
        else:
            print(f"  Fixed max_attempts for: {fixed_count} leads")
            print(f"  Revived incorrectly exhausted: {revived_count} leads")

        # Show current distribution
        result = conn.execute(text("""
            SELECT
                dialer_status,
                COUNT(*) as count
            FROM power_dialer_leads
            WHERE keep_in_dialer = true
            GROUP BY dialer_status
            ORDER BY count DESC
        """))

        print("\nCurrent dialer_status distribution:")
        for row in result.fetchall():
            print(f"  {row[0]}: {row[1]}")


def main():
    dry_run = "--dry-run" in sys.argv

    if dry_run:
        print("=" * 60)
        print("DRY RUN MODE - No changes will be made")
        print("=" * 60)

    fix_historical_leads(dry_run=dry_run)


if __name__ == "__main__":
    main()
