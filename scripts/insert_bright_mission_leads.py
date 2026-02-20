"""
Insert Bright Mission Recovery call-in leads and trigger welcome messages.

These leads called in (no names), so we insert them into power_dialer_leads
and queue welcome messages via the Mac Mini iMessage fleet.

Usage:
    python scripts/insert_bright_mission_leads.py

    # Dry run (no DB writes, no messages sent):
    python scripts/insert_bright_mission_leads.py --dry-run
"""
import re
import sys
import os
from datetime import datetime

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import PowerDialerLead, LeadMessage
from app.core.config import settings


# ============================================================
# CONFIGURATION
# ============================================================
FACILITY_NAME = "Bright Mission Recovery"
SHEET_NAME = "Bright Mission Recovery - Call-Ins"
ORGANIZATION_ID = "00000000-0000-4000-a000-000000000001"

PHONE_NUMBERS = [
    "(714) 980-3730",
    "(765) 736-1036",
    "(201) 388-2505",
    "(760) 673-1299",
    "(401) 543-8081",
    "(602) 644-0838",
    "(858) 499-9081",
    "(843) 599-8316",
    "(336) 930-4662",
]


def normalize_phone(phone: str) -> str:
    """Normalize phone number to E.164 format (+1XXXXXXXXXX)."""
    digits = re.sub(r"[^\d]", "", phone)
    if len(digits) == 10:
        return f"+1{digits}"
    elif len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return f"+{digits}"


def main():
    dry_run = "--dry-run" in sys.argv

    if dry_run:
        print("=== DRY RUN MODE (no database writes, no messages) ===\n")

    db = SessionLocal()

    try:
        inserted = 0
        skipped = 0
        welcome_queued = 0

        for raw_phone in PHONE_NUMBERS:
            phone = normalize_phone(raw_phone)

            # Check if lead already exists
            existing = (
                db.query(PowerDialerLead)
                .filter(
                    PowerDialerLead.phone_number == phone,
                    PowerDialerLead.organization_id == ORGANIZATION_ID,
                )
                .first()
            )

            if existing:
                print(f"  SKIP  {raw_phone} -> {phone} (already exists, lead #{existing.id})")
                skipped += 1
                continue

            if dry_run:
                print(f"  [DRY] Would insert {raw_phone} -> {phone}")
                inserted += 1
                continue

            # Insert new lead
            lead = PowerDialerLead(
                phone_number=phone,
                phone_raw=raw_phone,
                full_name=None,
                facility_name=FACILITY_NAME,
                sheet_name=SHEET_NAME,
                dialer_status="new",
                max_attempts=5,
                organization_id=ORGANIZATION_ID,
                created_at=datetime.utcnow(),
            )
            db.add(lead)
            db.flush()  # Get the ID

            print(f"  INSERT  {raw_phone} -> {phone} (lead #{lead.id})")
            inserted += 1

            # Queue welcome message via Celery
            try:
                from app.workers.mac_mini_polling_tasks import send_welcome_message
                send_welcome_message.delay(
                    lead_id=lead.id,
                    phone_number=phone,
                    full_name=None,
                    facility_name=FACILITY_NAME,
                    organization_id=ORGANIZATION_ID,
                )
                print(f"         -> Welcome message queued for lead #{lead.id}")
                welcome_queued += 1
            except Exception as e:
                print(f"         -> WARNING: Could not queue welcome message: {e}")
                print(f"            (Lead was still inserted - you can send manually from SMS Inbox)")

        if not dry_run:
            db.commit()
            print(f"\nCommitted to database.")

        print(f"\n{'='*50}")
        print(f"SUMMARY")
        print(f"{'='*50}")
        print(f"  Facility:        {FACILITY_NAME}")
        print(f"  Total phones:    {len(PHONE_NUMBERS)}")
        print(f"  Inserted:        {inserted}")
        print(f"  Skipped (dupes): {skipped}")
        if not dry_run:
            print(f"  Welcome queued:  {welcome_queued}")
        print(f"{'='*50}")

    except Exception as e:
        db.rollback()
        print(f"\nERROR: {e}")
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()
