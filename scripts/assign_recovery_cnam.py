#!/usr/bin/env python3
"""
Check if 'Recovery' CNAM is approved and assign phone numbers.
Run this script periodically until approved.
"""

from twilio.rest import Client
import os
import requests
from dotenv import load_dotenv

load_dotenv('.env.local', override=True)
load_dotenv('.env')

ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
client = Client(ACCOUNT_SID, AUTH_TOKEN)

RECOVERY_CNAM_SID = "BUf214d9138bbb5e9276766d6af587f484"  # "Recovery Center"

print("=== Recovery CNAM Status Check ===\n")

# Check status
product = client.trusthub.v1.trust_products(RECOVERY_CNAM_SID).fetch()
print(f"Status: {product.status}")

if product.status == "twilio-approved":
    print("\n✅ APPROVED! Assigning 49 phone numbers...\n")

    numbers = client.incoming_phone_numbers.list()
    success = 0
    errors = 0

    for num in numbers:
        try:
            url = f"https://trusthub.twilio.com/v1/TrustProducts/{RECOVERY_CNAM_SID}/ChannelEndpointAssignments"
            response = requests.post(
                url,
                auth=(ACCOUNT_SID, AUTH_TOKEN),
                data={
                    "ChannelEndpointSid": num.sid,
                    "ChannelEndpointType": "phone-number"
                }
            )
            if response.status_code in [200, 201]:
                success += 1
                print(f"✅ {num.phone_number}")
            elif "already" in response.text.lower():
                success += 1
                print(f"✅ {num.phone_number} (already assigned)")
            else:
                errors += 1
                print(f"❌ {num.phone_number}: {response.text[:80]}")
        except Exception as e:
            errors += 1
            print(f"❌ {num.phone_number}: {e}")

    print(f"\n=== Complete ===")
    print(f"✅ {success} numbers now show 'Recovery' as caller ID")
    if errors:
        print(f"❌ {errors} errors")

elif product.status == "in-review":
    print("\n⏳ Still in review. Try again later.")
    print("\nYou can also check Twilio Console:")
    print("https://console.twilio.com/us1/develop/phone-numbers/trust-hub")

else:
    print(f"\n⚠️ Unexpected status: {product.status}")
