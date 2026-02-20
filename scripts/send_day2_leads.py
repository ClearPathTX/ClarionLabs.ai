"""
Day 2 Lead Outreach Script

Parses leads from 'Day 2.md' and queues messages directly to the DB,
evenly distributed across all 5 Mac Mini devices with 30-second stagger.

Each lead gets a custom message with their facility name.
Messages are queued (status='queued') for Mac Mini agents to pick up.

Distribution:
  - ~250 leads / 5 devices = ~50 messages per device
  - Round-robin across devices
  - 30-second delay between each message to avoid burst-sending

Usage:
    # Dry run (default) - shows distribution plan, no DB writes
    python scripts/send_day2_leads.py

    # Actually queue messages to the database
    python scripts/send_day2_leads.py --send
"""

import os
import re
import sys
import time
import json
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter

# Add project root to path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

LEADS_FILE = Path(__file__).parent.parent / "docs" / "leads to manually contact" / "Day 2.md"

# === Mac Mini Fleet Devices ===
DEVICES = {
    1: {"phone": "+13128054995", "state": "IL", "label": "Device 1 (IL - Chicago)"},
    2: {"phone": "+14245222712", "state": "CA", "label": "Device 2 (CA - Los Angeles)"},
    3: {"phone": "+15619369640", "state": "FL", "label": "Device 3 (FL - West Palm Beach)"},
    4: {"phone": "+19175651372", "state": "NY", "label": "Device 4 (NY - Manhattan)"},
    5: {"phone": "+15619385869", "state": "FL", "label": "Device 5 (FL - West Palm Beach)"},
}

# Map raw facility names from the file -> clean center names for the message
FACILITY_NAME_MAP = {
    "Bright Mission Recovery - BD": "Bright Mission Recovery",
    "Bright Mission Recovery - GMB": "Bright Mission Recovery",
    "Bright Mission Recovery - Meta": "Bright Mission Recovery",
    "Flagler Health & Wellness - Meta Ads": "Flagler Health & Wellness",
}

MESSAGE_TEMPLATE = (
    "Hi i'm from {center_name}. "
    "You had requested information about treatment options recently. "
    "I just wanted to check in and see if you're still looking for support. "
    "Please text me back to let me know when you are free to chat. "
    "I'm here whenever you're ready. Thanks!"
)

# Default org ID (ClearPath primary org)
DEFAULT_ORG_ID = "00000000-0000-4000-a000-000000000001"

# Delay between each message (seconds)
MESSAGE_DELAY_SECONDS = 30


def parse_leads(filepath: Path) -> list[dict]:
    """Parse Day 2.md into a list of lead dicts, deduplicating by phone."""
    leads = []
    seen_phones = set()

    with open(filepath, "r") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue

            # Try standard format: Facility\t(XXX) XXX-XXXX
            match = re.match(r"^(.+?)\t\((\d{3})\)\s*(\d{3})-(\d{4})$", line)
            if match:
                facility_raw = match.group(1).strip()
                area_code = match.group(2)
                prefix = match.group(3)
                suffix = match.group(4)
                phone = f"+1{area_code}{prefix}{suffix}"
                phone_display = f"({area_code}) {prefix}-{suffix}"
            else:
                # Try format with dashes: Facility\tXXX-XXX-XXXX
                match2 = re.match(r"^(.+?)\t(\d{3})-(\d{3})-(\d{4})$", line)
                if match2:
                    facility_raw = match2.group(1).strip()
                    area_code = match2.group(2)
                    prefix = match2.group(3)
                    suffix = match2.group(4)
                    phone = f"+1{area_code}{prefix}{suffix}"
                    phone_display = f"({area_code}) {prefix}-{suffix}"
                else:
                    # Try raw digits: Facility\tXXXXXXXXXX
                    match3 = re.match(r"^(.+?)\t(\d{10})$", line)
                    if match3:
                        facility_raw = match3.group(1).strip()
                        digits = match3.group(2)
                        phone = f"+1{digits}"
                        phone_display = f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
                    else:
                        print(f"  WARNING: Could not parse line {line_num}: {line}")
                        continue

            # Deduplicate by phone number
            if phone in seen_phones:
                print(f"  DEDUP: Skipping duplicate phone on line {line_num}: {phone_display}")
                continue
            seen_phones.add(phone)

            center_name = FACILITY_NAME_MAP.get(facility_raw, facility_raw)

            leads.append({
                "facility_raw": facility_raw,
                "facility_clean": center_name,
                "phone": phone,
                "phone_display": phone_display,
            })

    return leads


def assign_devices(leads: list[dict]) -> list[dict]:
    """Round-robin assign each lead to a device 1-5."""
    device_ids = list(DEVICES.keys())
    for i, lead in enumerate(leads):
        device_id = device_ids[i % len(device_ids)]
        lead["device_id"] = device_id
        lead["device_phone"] = DEVICES[device_id]["phone"]
        lead["device_label"] = DEVICES[device_id]["label"]
    return leads


def print_summary(leads: list[dict]):
    """Print summary with device distribution."""
    print("\n" + "=" * 70)
    print("DAY 2 LEAD OUTREACH - DISTRIBUTION PLAN")
    print("=" * 70)

    # Facility breakdown
    print("\n  LEADS BY FACILITY:")
    facility_counts = Counter(l["facility_clean"] for l in leads)
    for facility, count in facility_counts.most_common():
        print(f"    {facility:<35} {count:>4} leads")
    print(f"    {'TOTAL':<35} {len(leads):>4} leads")

    # Device distribution
    print("\n  DEVICE DISTRIBUTION (round-robin):")
    device_counts = Counter(l["device_id"] for l in leads)
    for device_id in sorted(device_counts.keys()):
        count = device_counts[device_id]
        label = DEVICES[device_id]["label"]
        phone = DEVICES[device_id]["phone"]
        print(f"    {label:<35} {count:>4} messages  ({phone})")

    # Timing estimate
    est_time_sec = len(leads) * MESSAGE_DELAY_SECONDS
    est_time_min = est_time_sec / 60
    print(f"\n  TIMING:")
    print(f"    Delay between messages: {MESSAGE_DELAY_SECONDS}s")
    print(f"    Estimated total time: ~{est_time_min:.0f} minutes ({est_time_min / 60:.1f} hours)")

    # Sample messages (one per facility)
    shown = set()
    for lead in leads:
        if lead["facility_clean"] not in shown:
            shown.add(lead["facility_clean"])
            sample_msg = MESSAGE_TEMPLATE.format(center_name=lead["facility_clean"])
            print(f"\n  SAMPLE MESSAGE ({lead['facility_clean']}):")
            print(f"    To: {lead['phone_display']}")
            print(f"    Via: {lead['device_label']}")
            print(f"    Message: {sample_msg}")

    print("\n" + "=" * 70)


def print_full_plan(leads: list[dict]):
    """Print every lead with its device assignment."""
    print("\n  FULL ASSIGNMENT:")
    for i, lead in enumerate(leads):
        print(
            f"    [{i + 1:>3}] {lead['phone_display']}  ->  "
            f"{lead['facility_clean']:<30}  via Device {lead['device_id']}"
        )
    print(f"\n  Total: {len(leads)} messages across {len(DEVICES)} devices\n")


def queue_messages(leads: list[dict]):
    """Insert leads and messages directly into the database with 30s stagger."""
    # Import app modules (requires project on sys.path)
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")

    from app.db.session import get_unscoped_session
    from app.models.sqlalchemy_models import PowerDialerLead, LeadMessage

    db = get_unscoped_session()

    success_count = 0
    fail_count = 0
    skip_count = 0
    results = []

    total = len(leads)
    needs_delay = False  # Only delay after a successful queue, not after skips

    try:
        for i, lead in enumerate(leads):
            # 30-second delay only after a successfully queued message
            if needs_delay:
                queued_so_far = success_count
                print(f"    ... waiting {MESSAGE_DELAY_SECONDS}s "
                      f"({queued_so_far} queued so far) ...")
                time.sleep(MESSAGE_DELAY_SECONDS)
                needs_delay = False

            try:
                # --- Find or create lead ---
                existing_lead = (
                    db.query(PowerDialerLead)
                    .filter(
                        PowerDialerLead.phone_number == lead["phone"],
                        PowerDialerLead.organization_id == DEFAULT_ORG_ID,
                    )
                    .first()
                )

                if existing_lead:
                    lead_record = existing_lead
                else:
                    lead_record = PowerDialerLead(
                        phone_number=lead["phone"],
                        phone_raw=lead["phone_display"],
                        full_name=None,  # No names available
                        facility_name=lead["facility_clean"],
                        sheet_name=lead["facility_raw"],
                        dialer_status="new",
                        max_attempts=5,
                        organization_id=DEFAULT_ORG_ID,
                        created_at=datetime.utcnow(),
                    )
                    db.add(lead_record)
                    db.flush()  # Get the ID without committing

                # --- Check for duplicate outbound message ---
                existing_msg = (
                    db.query(LeadMessage)
                    .filter(
                        LeadMessage.lead_id == lead_record.id,
                        LeadMessage.direction == "outbound",
                        LeadMessage.status.in_(["queued", "sent", "delivered"]),
                    )
                    .first()
                )

                if existing_msg:
                    skip_count += 1
                    print(
                        f"    [{i + 1:>3}/{total}] {lead['phone_display']} -> "
                        f"{lead['facility_clean']:<28} -> SKIP (already messaged)"
                    )
                    results.append({
                        "phone": lead["phone"],
                        "facility": lead["facility_clean"],
                        "device_id": lead["device_id"],
                        "status": "SKIPPED",
                        "reason": "duplicate",
                    })
                    continue

                # --- Create queued message ---
                msg_content = MESSAGE_TEMPLATE.format(center_name=lead["facility_clean"])

                db_message = LeadMessage(
                    lead_id=lead_record.id,
                    organization_id=DEFAULT_ORG_ID,
                    direction="outbound",
                    content=msg_content,
                    message_provider="mac_mini",
                    mac_mini_device_id=lead["device_id"],
                    mac_mini_phone_number=lead["device_phone"],
                    status="queued",
                    to_phone=lead["phone"],
                    routing_type="manual_even_distribution",
                    routing_state=DEVICES[lead["device_id"]]["state"],
                    created_at=datetime.utcnow(),
                )
                db.add(db_message)
                db.commit()

                success_count += 1
                needs_delay = True  # Only stagger after a real queue
                print(
                    f"    [{i + 1:>3}/{total}] {lead['phone_display']} -> "
                    f"{lead['facility_clean']:<28} -> Device {lead['device_id']} QUEUED"
                )
                results.append({
                    "phone": lead["phone"],
                    "facility": lead["facility_clean"],
                    "device_id": lead["device_id"],
                    "lead_id": lead_record.id,
                    "message_id": db_message.id,
                    "status": "QUEUED",
                })

            except Exception as e:
                db.rollback()
                fail_count += 1
                print(
                    f"    [{i + 1:>3}/{total}] {lead['phone_display']} -> "
                    f"{lead['facility_clean']:<28} -> ERROR: {e}"
                )
                results.append({
                    "phone": lead["phone"],
                    "facility": lead["facility_clean"],
                    "device_id": lead["device_id"],
                    "status": "ERROR",
                    "error": str(e),
                })

    finally:
        db.close()

    # Final summary
    print(f"\n{'=' * 70}")
    print(f"  COMPLETE")
    print(f"    Queued:  {success_count}")
    print(f"    Skipped: {skip_count} (already had outbound message)")
    print(f"    Failed:  {fail_count}")
    print(f"    Total:   {total}")
    print(f"{'=' * 70}")

    # Device breakdown of queued messages
    queued_by_device = Counter(
        r["device_id"] for r in results if r["status"] == "QUEUED"
    )
    if queued_by_device:
        print("\n  QUEUED PER DEVICE:")
        for did in sorted(queued_by_device.keys()):
            print(f"    {DEVICES[did]['label']:<35} {queued_by_device[did]:>4} messages")

    # Save results log
    log_path = Path(__file__).parent.parent / "logs" / "day2_send_results.json"
    log_path.parent.mkdir(exist_ok=True)
    with open(log_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\n  Results log: {log_path}\n")


def main():
    dry_run = "--send" not in sys.argv

    # Parse leads
    if not LEADS_FILE.exists():
        print(f"ERROR: File not found: {LEADS_FILE}")
        sys.exit(1)

    leads = parse_leads(LEADS_FILE)
    if not leads:
        print("ERROR: No leads parsed from file")
        sys.exit(1)

    # Assign devices round-robin
    leads = assign_devices(leads)

    # Show summary
    print_summary(leads)

    if dry_run:
        print("\nDRY RUN MODE - No messages will be sent.")
        print("Run with --send to actually queue messages.\n")
        print_full_plan(leads)
        return

    # === SEND MODE ===
    print("\nSEND MODE - Messages will be queued to the database with 30s stagger.\n")
    est_min = (len(leads) * MESSAGE_DELAY_SECONDS) / 60
    auto_confirm = "--yes" in sys.argv
    if not auto_confirm:
        confirm = input(
            f"Queue {len(leads)} messages across 5 devices? "
            f"(~{est_min:.0f} min total) (yes/no): "
        ).strip().lower()
        if confirm != "yes":
            print("Aborted.")
            return
    else:
        print(f"Auto-confirmed (--yes): queuing {len(leads)} messages (~{est_min:.0f} min).")

    queue_messages(leads)


if __name__ == "__main__":
    main()
