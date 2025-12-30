#!/usr/bin/env python3
"""
Test script for Outbound Calling System with Twilio.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from twilio.rest import Client as TwilioClient
from app.core.config import settings


def main():
    print("=" * 60)
    print("OUTBOUND CALLING TEST")
    print("=" * 60)

    # Get credentials
    account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', None)
    auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', None)

    if not account_sid or not auth_token:
        print("ERROR: Twilio credentials not configured")
        return

    client = TwilioClient(account_sid, auth_token)
    print("Twilio connected!")

    # Get our phone number
    numbers = client.incoming_phone_numbers.list()
    if not numbers:
        print("ERROR: No phone numbers available")
        return

    from_number = numbers[0].phone_number
    to_number = "+12392706650"

    print(f"\nCalling: {to_number}")
    print(f"From: {from_number}")

    # Simple TwiML - just speaks a message
    twiml = '''<?xml version="1.0" encoding="UTF-8"?>
    <Response>
        <Say voice="Polly.Joanna">
            Hello! This is a test call from Clear Path Analytics.
            The outbound calling system is working.
            Goodbye!
        </Say>
    </Response>'''

    try:
        call = client.calls.create(
            to=to_number,
            from_=from_number,
            twiml=twiml,
        )

        print(f"\nCall initiated!")
        print(f"Call SID: {call.sid}")
        print(f"Status: {call.status}")

    except Exception as e:
        print(f"\nERROR: {e}")


if __name__ == "__main__":
    main()
