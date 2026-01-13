#!/usr/bin/env python3
"""
Test script to send a sample Zapier webhook payload to the Power Dialer API.
This will help us see what data is being received and how form_responses is extracted.
"""

import requests
import json
import os
from dotenv import load_dotenv

load_dotenv()

# Get the webhook secret from environment
WEBHOOK_SECRET = os.getenv('ZAPIER_WEBHOOK_SECRET')

# Sample payload simulating what Zapier sends from Google Sheets
# This includes both STANDARD columns and CUSTOM form questions
sample_payload = {
    # Sheet identification
    "sheet_name": "Test Enhanced Form Addiction",

    # Meta Ads IDs (standard columns)
    "id": "l:test123",
    "meta_lead_id": "test123",
    "form_id": "f:999888777",
    "ad_id": "ag:123456",
    "adset_id": "as:789012",
    "campaign_id": "c:345678",

    # Ad names (standard columns)
    "ad_name": "Test Ad",
    "adset_name": "Test Adset",
    "campaign_name": "Test Campaign",
    "form_name": "Enhanced Form Addiction",

    # Contact info (standard columns)
    "full_name": "John Test",
    "phone_number": "5551234567",
    "email": "john@test.com",

    # Location (standard columns)
    "state": "TX",
    "city": "Austin",
    "zip_code": "78701",

    # Metadata (standard columns)
    "created_time": "2025-01-12T10:30:00-06:00",
    "platform": "Facebook",
    "is_organic": "false",

    # CUSTOM FORM QUESTIONS (should be extracted as form_responses)
    "Do you have insurance?": "Yes, Blue Cross Blue Shield",
    "What type of treatment are you seeking?": "Inpatient rehab",
    "Have you been to treatment before?": "Yes, twice",
    "What substances are you struggling with?": "Alcohol and opioids",
    "When can you start treatment?": "As soon as possible",
    "How did you hear about us?": "Facebook ad",
}

# Test endpoint
url = "http://localhost:8000/power-dialer-leads/webhook"

headers = {
    "Content-Type": "application/json",
    "X-Webhook-Secret": WEBHOOK_SECRET,
}

print("=" * 80)
print("SENDING TEST WEBHOOK PAYLOAD")
print("=" * 80)
print(f"URL: {url}")
print(f"Payload keys: {list(sample_payload.keys())}")
print(f"\nSTANDARD COLUMNS (should be filtered out):")
standard_keys = [
    "sheet_name", "id", "meta_lead_id", "form_id", "ad_id", "adset_id", "campaign_id",
    "ad_name", "adset_name", "campaign_name", "form_name", "full_name", "phone_number",
    "email", "state", "city", "zip_code", "created_time", "platform", "is_organic"
]
for key in standard_keys:
    if key in sample_payload:
        print(f"  - {key}: {sample_payload[key]}")

print(f"\nCUSTOM FORM QUESTIONS (should become form_responses):")
for key, value in sample_payload.items():
    if key not in standard_keys:
        print(f"  - {key}: {value}")

print("\n" + "=" * 80)
print("Sending request...")
print("=" * 80)

try:
    response = requests.post(url, json=sample_payload, headers=headers)

    print(f"\nStatus Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")

    print("\n" + "=" * 80)
    print("Check Docker logs with:")
    print("  docker-compose logs backend | grep -A 50 'RECEIVED ZAPIER WEBHOOK'")
    print("=" * 80)

except Exception as e:
    print(f"❌ Error: {e}")
