#!/usr/bin/env python3
"""
Purchase one phone number for each U.S. state + DC (51 total)
Cost: $50/month (Florida already owned)

Usage:
    python scripts/purchase_50_state_numbers.py

This will:
1. Purchase 50 new Twilio phone numbers (one per state, excluding Florida)
2. Configure them for the ClearPath Power Dialer
3. Set up webhooks automatically
4. Output the configuration to add to auto_dialer_service.py
"""

import os
import sys
import time
from pathlib import Path
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

# State to Area Code mapping (primary area code per state)
STATE_AREA_CODES = {
    "Alabama": "205",
    "Alaska": "907",
    "Arizona": "480",
    "Arkansas": "501",
    "California": "213",
    "Colorado": "303",
    "Connecticut": "203",
    "Delaware": "302",
    "Florida": "954",  # ALREADY OWNED - SKIP
    "Georgia": "404",
    "Hawaii": "808",
    "Idaho": "208",
    "Illinois": "312",
    "Indiana": "317",
    "Iowa": "515",
    "Kansas": "316",
    "Kentucky": "502",
    "Louisiana": "504",
    "Maine": "207",
    "Maryland": "410",
    "Massachusetts": "617",
    "Michigan": "313",
    "Minnesota": "612",
    "Mississippi": "601",
    "Missouri": "314",
    "Montana": "406",
    "Nebraska": "402",
    "Nevada": "702",
    "New Hampshire": "603",
    "New Jersey": "201",
    "New Mexico": "505",
    "New York": "212",
    "North Carolina": "704",
    "North Dakota": "701",
    "Ohio": "216",
    "Oklahoma": "405",
    "Oregon": "503",
    "Pennsylvania": "215",
    "Rhode Island": "401",
    "South Carolina": "803",
    "South Dakota": "605",
    "Tennessee": "615",
    "Texas": "214",
    "Utah": "801",
    "Vermont": "802",
    "Virginia": "757",
    "Washington": "206",
    "West Virginia": "304",
    "Wisconsin": "414",
    "Wyoming": "307",
    "Washington DC": "202",
}


def main():
    """Purchase phone numbers for all 50 states + DC."""

    # Get Twilio credentials
    account_sid = os.getenv('TWILIO_ACCOUNT_SID')
    auth_token = os.getenv('TWILIO_AUTH_TOKEN')
    webhook_base = os.getenv('TWILIO_WEBHOOK_BASE_URL', 'https://clarion.clearpathtx.com')

    if not account_sid or not auth_token:
        print("❌ ERROR: Twilio credentials not found in .env")
        print("   Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN")
        sys.exit(1)

    # Initialize Twilio client
    client = Client(account_sid, auth_token)

    print("=" * 100)
    print("PURCHASING PHONE NUMBERS FOR ALL 50 STATES + DC")
    print("=" * 100)
    print()

    # Summary
    total_states = len(STATE_AREA_CODES)
    to_purchase = [s for s in STATE_AREA_CODES.keys() if s != "Florida"]

    print(f"📊 PURCHASE PLAN")
    print(f"   Total States/Territories: {total_states}")
    print(f"   Already Owned: 1 (Florida 954)")
    print(f"   To Purchase: {len(to_purchase)}")
    print(f"   Estimated Cost: ${len(to_purchase)}/month")
    print(f"   Webhook URL: {webhook_base}/api/v1/auto-dialer/webhook/status")
    print()

    # Confirm before purchase
    response = input("⚠️  This will purchase 50 phone numbers ($50/month). Continue? (yes/no): ")
    if response.lower() != 'yes':
        print("❌ Purchase cancelled")
        sys.exit(0)

    print()
    print("=" * 100)
    print("STARTING PURCHASE")
    print("=" * 100)
    print()

    # Track results
    purchased = []
    skipped = []
    failed = []

    # Purchase numbers
    for idx, (state, area_code) in enumerate(sorted(STATE_AREA_CODES.items()), 1):
        print(f"[{idx}/{total_states}] {state} ({area_code})...", end=" ", flush=True)

        # Skip Florida (already owned)
        if state == "Florida":
            print("✅ SKIPPED (already owned)")
            skipped.append((state, area_code, "+19543028437"))
            continue

        try:
            # Search for available numbers in this area code
            available = client.available_phone_numbers('US').local.list(
                area_code=area_code,
                limit=1
            )

            if not available:
                print(f"⚠️  NO NUMBERS AVAILABLE in area code {area_code}")
                failed.append((state, area_code, "No numbers available"))
                continue

            # Purchase the first available number
            number = client.incoming_phone_numbers.create(
                phone_number=available[0].phone_number,
                friendly_name=f"{state} - ClearPath Power Dialer",
                voice_url=f"{webhook_base}/api/v1/auto-dialer/webhook/status",
                status_callback=f"{webhook_base}/api/v1/auto-dialer/webhook/status",
                status_callback_event=["initiated", "ringing", "answered", "completed"],
                status_callback_method="POST"
            )

            print(f"✅ PURCHASED {number.phone_number}")
            purchased.append((state, area_code, number.phone_number))

            # Rate limit: Wait 1 second between purchases to avoid API throttling
            time.sleep(1)

        except TwilioRestException as e:
            print(f"❌ FAILED: {e.msg}")
            failed.append((state, area_code, str(e.msg)))
            time.sleep(2)  # Wait longer on error

        except Exception as e:
            print(f"❌ ERROR: {str(e)}")
            failed.append((state, area_code, str(e)))
            time.sleep(2)

    # Summary
    print()
    print("=" * 100)
    print("PURCHASE COMPLETE")
    print("=" * 100)
    print()
    print(f"✅ Successfully Purchased: {len(purchased)}")
    print(f"⏭️  Skipped (Already Owned): {len(skipped)}")
    print(f"❌ Failed: {len(failed)}")
    print(f"📊 Total Numbers: {len(purchased) + len(skipped)}")
    print()

    # Show purchased numbers
    if purchased:
        print("=" * 100)
        print("PURCHASED NUMBERS")
        print("=" * 100)
        for state, area_code, phone in purchased:
            print(f"  {phone:<18} - {state} ({area_code})")
        print()

    # Show skipped
    if skipped:
        print("=" * 100)
        print("ALREADY OWNED")
        print("=" * 100)
        for state, area_code, phone in skipped:
            print(f"  {phone:<18} - {state} ({area_code})")
        print()

    # Show failed
    if failed:
        print("=" * 100)
        print("FAILED PURCHASES")
        print("=" * 100)
        for state, area_code, reason in failed:
            print(f"  {state} ({area_code}): {reason}")
        print()
        print("⚠️  You can retry failed purchases manually or run this script again")
        print()

    # Generate dialer configuration
    print("=" * 100)
    print("DIALER CONFIGURATION")
    print("=" * 100)
    print()
    print("Add this configuration to your auto_dialer_service.py:")
    print()
    print("area_code_numbers = {")

    all_numbers = purchased + skipped
    for state, area_code, phone in sorted(all_numbers, key=lambda x: x[1]):
        print(f'    "{area_code}": "{phone}",  # {state}')

    print("}")
    print()

    # Also save to file
    config_file = PROJECT_ROOT / "dialer_phone_numbers_config.txt"
    with open(config_file, "w") as f:
        f.write("# ClearPath Power Dialer - 50 State Phone Numbers\n")
        f.write("# Generated automatically\n\n")
        f.write("area_code_numbers = {\n")
        for state, area_code, phone in sorted(all_numbers, key=lambda x: x[1]):
            f.write(f'    "{area_code}": "{phone}",  # {state}\n')
        f.write("}\n")

    print(f"✅ Configuration also saved to: {config_file}")
    print()

    # Cost summary
    monthly_cost = len(purchased) + len(skipped)
    print("=" * 100)
    print("COST SUMMARY")
    print("=" * 100)
    print(f"Monthly Cost: ${monthly_cost}/month")
    print(f"Annual Cost: ${monthly_cost * 12}/year")
    print(f"Daily Capacity: {monthly_cost * 200:,} calls/day (200 per number)")
    print(f"Monthly Capacity: {monthly_cost * 200 * 30:,} calls/month")
    print()

    # Next steps
    print("=" * 100)
    print("NEXT STEPS")
    print("=" * 100)
    print()
    print("1. Copy the area_code_numbers configuration above")
    print("2. Update app/services/auto_dialer_service.py with the new area codes")
    print("3. Or use app/models/auto_dialer_schemas.py to set defaults")
    print("4. Restart the backend server")
    print("5. Test the local presence feature with leads from different states")
    print()
    print("✅ You now have 100% U.S. local presence coverage!")
    print()


if __name__ == "__main__":
    main()
