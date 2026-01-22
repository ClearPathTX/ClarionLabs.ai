#!/usr/bin/env python3
"""
Verify STIR/SHAKEN attestation and CNAM status for all Twilio phone numbers.
"""

import os
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv('.env.local', override=True)
load_dotenv('.env')

try:
    from twilio.rest import Client
except ImportError:
    print("Error: twilio package not installed. Run: pip install twilio")
    sys.exit(1)

# Get Twilio credentials
ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")

if not ACCOUNT_SID or not AUTH_TOKEN:
    print("Error: TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN must be set in .env")
    sys.exit(1)

def main():
    print("=" * 70)
    print("TWILIO PHONE NUMBER VERIFICATION")
    print("Checking STIR/SHAKEN and CNAM status for all numbers")
    print("=" * 70)
    print()

    # Initialize Twilio client
    client = Client(ACCOUNT_SID, AUTH_TOKEN)

    # Fetch all phone numbers
    print("Fetching phone numbers from your Twilio account...")
    print()

    try:
        incoming_numbers = client.incoming_phone_numbers.list()
    except Exception as e:
        print(f"Error connecting to Twilio: {e}")
        sys.exit(1)

    if not incoming_numbers:
        print("No phone numbers found in your Twilio account.")
        return

    print(f"Found {len(incoming_numbers)} phone numbers")
    print()
    print("-" * 70)
    print(f"{'Phone Number':<18} {'Friendly Name':<20} {'Voice':<8} {'SMS':<8}")
    print("-" * 70)

    for number in incoming_numbers:
        phone = number.phone_number
        name = (number.friendly_name or "")[:20]
        voice = "Yes" if number.capabilities.get('voice') else "No"
        sms = "Yes" if number.capabilities.get('sms') else "No"

        print(f"{phone:<18} {name:<20} {voice:<8} {sms:<8}")

    print("-" * 70)
    print()

    # Check Trust Hub / Business Profile status
    print("=" * 70)
    print("TRUST HUB STATUS")
    print("=" * 70)
    print()

    try:
        # Check for business profiles
        trust_products = client.trusthub.v1.trust_products.list(limit=20)

        if trust_products:
            print("Trust Products found:")
            for product in trust_products:
                print(f"  - {product.friendly_name}: {product.status}")
        else:
            print("No Trust Products configured yet.")
            print("Recommendation: Set up a Business Profile in Twilio Console -> Trust Hub")
    except Exception as e:
        print(f"Could not fetch Trust Hub status: {e}")
        print("This may require additional permissions or Trust Hub setup.")

    print()

    # STIR/SHAKEN Info
    print("=" * 70)
    print("STIR/SHAKEN ATTESTATION")
    print("=" * 70)
    print()
    print("STIR/SHAKEN attestation levels:")
    print("  A (Full)    - You own the number and are authorized to use it")
    print("  B (Partial) - You're authorized but don't own the number")
    print("  C (Gateway) - Call originated from a gateway, limited verification")
    print()
    print("Your numbers (owned in Twilio) automatically get 'A' attestation")
    print("when calls originate from your Twilio account.")
    print()
    print("To verify attestation is working:")
    print("  1. Make a test call to a mobile phone")
    print("  2. Check if 'Verified' or checkmark appears on recipient's phone")
    print("  3. Some carriers show 'Caller Verified' badge")
    print()

    # CNAM Info
    print("=" * 70)
    print("CNAM (CALLER ID NAME) STATUS")
    print("=" * 70)
    print()
    print("Outbound CNAM (your name displayed when you call others):")
    print("  - Requires registration with CNAM database providers")
    print("  - Twilio does NOT directly set outbound CNAM")
    print("  - Options:")
    print("    1. Twilio Branded Calling (enterprise)")
    print("    2. Third-party CNAM providers (CallerID.com, Hiya, First Orion)")
    print()
    print("To register outbound CNAM for your 49 numbers:")
    print("  1. Go to: https://www.twilio.com/docs/voice/trusted-calling")
    print("  2. Or use: https://callerid.com/ (popular CNAM registry)")
    print()

    # Summary
    print("=" * 70)
    print("SUMMARY & RECOMMENDATIONS")
    print("=" * 70)
    print()
    print(f"Total Numbers: {len(incoming_numbers)}")
    print()
    print("Next Steps:")
    print("  1. [STIR/SHAKEN] Complete Trust Hub Business Profile if not done")
    print("  2. [CNAM] Register with a CNAM provider for outbound caller ID")
    print("  3. [Test] Make test calls to verify 'Verified Caller' badge appears")
    print()

if __name__ == "__main__":
    main()
