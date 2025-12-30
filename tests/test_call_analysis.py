#!/usr/bin/env python3
"""
Test the call analysis endpoint to ensure it uses correct campaign ID
"""

import json
import requests

# Configuration
API_URL = "http://localhost:8000"

def test_call_analysis():
    """Test the call analysis endpoint"""
    print("\n=== Testing Call Analysis Endpoint ===\n")

    # Login first
    print("1. Logging in...")
    login_response = requests.post(
        f"{API_URL}/auth/login",
        json={"email": "test@example.com", "password": "test12345"}
    )

    if login_response.status_code != 200:
        print(f"❌ Login failed")
        return

    token = login_response.json().get("access_token")
    print(f"✅ Logged in successfully")

    headers = {"Authorization": f"Bearer {token}"}

    # Test the exact user query that goes through call analysis
    user_query = "in the last 30 days What worked and didn't work for calls in Forward Recovery?"

    print(f"\n2. Testing call analysis endpoint with: '{user_query}'")

    response = requests.post(
        f"{API_URL}/call-analysis/chat",
        json={
            "question": user_query,
            "lookback_days": 30
        },
        headers=headers
    )

    if response.status_code == 200:
        data = response.json()
        print("\n✅ Response received")

        # Check if campaign_id is in response
        campaign_id = data.get("campaign_id")
        if campaign_id:
            print(f"\nCampaign ID in response: {campaign_id}")
            if campaign_id == 23027192055:
                print(f"  ✅ CORRECT - This is ForwardRecovery")
            elif campaign_id == 22113903976:
                print(f"  ❌ WRONG - This is Golden Road Recovery Pmax")
            else:
                print(f"  ⚠️ Unknown campaign ID")

        # Show answer preview
        answer = data.get("answer", "")
        print(f"\nAnswer Preview:")
        print("-" * 50)

        # Check if the answer mentions the campaign ID
        if "22113903976" in answer:
            print("❌ Answer contains wrong campaign ID 22113903976")
        elif "23027192055" in answer:
            print("✅ Answer contains correct campaign ID 23027192055")
        elif "No data available" in answer or "don't have any data" in answer:
            print("⚠️ Answer says no data available - might be wrong campaign")

        print(answer[:500] + "...")

    else:
        error_text = response.text
        print(f"❌ Request failed: {error_text}")

        # Check if it's a "no data" error which might indicate wrong campaign
        if "No data found" in error_text:
            print("⚠️ This might mean it's looking for the wrong campaign ID")

if __name__ == "__main__":
    test_call_analysis()