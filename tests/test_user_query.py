#!/usr/bin/env python3
"""
Test the exact user query to see what's happening
"""

import json
import requests

# Configuration
API_URL = "http://localhost:8000"

def test_user_query():
    """Test the exact user query"""
    print("\n=== Testing User Query ===\n")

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

    # Test the EXACT user query
    user_query = "in the last 30 days What worked and didn't work for calls in Forward Recovery?"

    print(f"\n2. Sending exact user query: '{user_query}'")

    ai_response = requests.post(
        f"{API_URL}/llm/insights",
        json={
            "message": user_query,
            "conversation_history": [],
            "days": 30,
            "include_recommendations": True
        },
        headers=headers
    )

    if ai_response.status_code == 200:
        response_data = ai_response.json()
        print("\n✅ Response received")

        # Check campaign matching
        data_summary = response_data.get("data_summary", {})
        if data_summary:
            campaigns = data_summary.get("matched_campaigns", [])
            if campaigns:
                for campaign in campaigns:
                    campaign_id = campaign.get('campaign_id')
                    campaign_name = campaign.get('campaign_name')
                    confidence = campaign.get('confidence')

                    print(f"\nCampaign Match:")
                    print(f"  Name: {campaign_name}")
                    print(f"  ID: {campaign_id}")
                    print(f"  Confidence: {confidence}")

                    if campaign_id == 23027192055:
                        print(f"  ✅ CORRECT - This is ForwardRecovery")
                    elif campaign_id == 22113903976:
                        print(f"  ❌ WRONG - This is Golden Road Recovery Pmax")
                    else:
                        print(f"  ⚠️ Unknown campaign ID")
            else:
                print("\n⚠️ No campaigns matched")

        # Show first part of response
        response_text = response_data.get("response", "")
        print(f"\nResponse Preview:")
        print("-" * 50)
        print(response_text[:500] + "...")

    else:
        print(f"❌ Query failed: {ai_response.text}")

if __name__ == "__main__":
    test_user_query()