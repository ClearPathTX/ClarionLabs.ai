#!/usr/bin/env python3
"""Test email sending"""
import sys
import os

# Add project to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.services.email_service import email_service

print("=" * 60)
print("Testing Email Service")
print("=" * 60)

# Test email (change this to YOUR email where you want to receive the test)
test_email = "login@clearpathtx.com"  # ← Change to your personal email if different

print(f"\nSending test email to: {test_email}")
print("Please wait...\n")

# Send test campaign alert email
success = email_service.send_campaign_alert_email(
    to_email=test_email,
    campaign_name="Test Campaign",
    alert_type="cost",
    threshold_value=500.0,
    current_value=523.45,
    comparison=">"
)

print("=" * 60)
if success:
    print("✅ SUCCESS! Email sent successfully!")
    print("=" * 60)
    print("\nWhat to do next:")
    print("1. Check your inbox at:", test_email)
    print("2. Also check your SPAM folder")
    print("3. Email subject: 'Campaign Alert: Test Campaign - COST'")
    print("4. Mark as 'Not Spam' if it's in spam folder")
else:
    print("❌ FAILED! Email could not be sent")
    print("=" * 60)
    print("\nTroubleshooting:")
    print("1. Check logs: tail -50 logs/celery.log")
    print("2. Verify SMTP credentials in .env file")
    print("3. Make sure App Password is correct (no spaces)")
    print("4. Verify 2FA is enabled on Gmail account")

print("=" * 60)
