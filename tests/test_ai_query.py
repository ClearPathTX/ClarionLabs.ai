#!/usr/bin/env python3
"""
Test script to simulate the AI query and check recommendation parsing
"""

import json
import requests
from datetime import datetime

# Configuration
API_URL = "http://localhost:8000"

def test_ai_query():
    """Test the specific AI query about ForwardRecovery"""
    print("\n=== Testing AI Query for ForwardRecovery ===\n")

    # Login first
    print("1. Logging in...")
    login_response = requests.post(
        f"{API_URL}/auth/login",
        json={"email": "test@example.com", "password": "test12345"}
    )

    if login_response.status_code != 200:
        print(f"❌ Login failed. Please check credentials")
        return

    token = login_response.json().get("access_token")
    print(f"✅ Logged in successfully")

    headers = {"Authorization": f"Bearer {token}"}

    # Make the AI query
    print("\n2. Sending AI query: 'What should I do to increase calls for ForwardRecovery campaign in the last 30 days?'")

    ai_response = requests.post(
        f"{API_URL}/llm/insights",
        json={
            "message": "What should I do to increase calls for ForwardRecovery campaign in the last 30 days?",
            "conversation_history": [],
            "days": 30,
            "include_recommendations": True
        },
        headers=headers
    )

    if ai_response.status_code == 200:
        response_data = ai_response.json()
        print("\n✅ AI Response received:")
        print("-" * 50)
        print(response_data.get("response", "")[:500] + "...")
        print("-" * 50)

        # Check if recommendations were found in the response
        response_text = response_data.get("response", "")

        # Look for recommendation patterns
        patterns_found = []
        if "1." in response_text or "2." in response_text:
            patterns_found.append("numbered list")
        if "Immediately" in response_text.upper() or "INCREASE" in response_text:
            patterns_found.append("action keywords")
        if "Recommendations:" in response_text:
            patterns_found.append("recommendations section")
        if "[" in response_text and "]" in response_text:
            patterns_found.append("bracketed keywords")

        print(f"\n📋 Patterns detected: {', '.join(patterns_found) if patterns_found else 'None'}")

        # Check data summary for campaign info
        data_summary = response_data.get("data_summary", {})
        if data_summary:
            campaigns = data_summary.get("matched_campaigns", [])
            if campaigns:
                print(f"\n✅ Campaign identified: {campaigns[0].get('campaign_name')} (ID: {campaigns[0].get('campaign_id')})")
            else:
                print("\n⚠️ No campaign identified in data_summary")
    else:
        print(f"❌ AI query failed: {ai_response.text}")
        return

    # Check if recommendations were saved
    print("\n3. Checking saved recommendations...")
    list_response = requests.get(
        f"{API_URL}/recommendations/feedback",
        headers=headers,
        params={"limit": 10}
    )

    if list_response.status_code == 200:
        saved_recs = list_response.json()

        # Filter for recent recommendations (last 5 minutes)
        recent_recs = []
        for rec in saved_recs:
            created_time = datetime.fromisoformat(rec['created_at'].replace('Z', '+00:00'))
            time_diff = (datetime.now(created_time.tzinfo) - created_time).total_seconds()
            if time_diff < 300:  # 5 minutes
                recent_recs.append(rec)

        if recent_recs:
            print(f"✅ Found {len(recent_recs)} recent recommendations saved:")
            for rec in recent_recs[:5]:
                print(f"   - [{rec['recommendation_type']}] {rec['recommendation_text'][:80]}...")
        else:
            print("⚠️ No recent recommendations found in database")
            print("\nPossible issues:")
            print("- Parsing might have failed to extract recommendations")
            print("- Campaign ID might not have been identified")
            print("- Check browser console for parsing logs")
    else:
        print(f"❌ Failed to fetch recommendations: {list_response.text}")

    print("\n=== Test Complete ===\n")
    print("Next steps:")
    print("1. Open http://localhost:5173 in your browser")
    print("2. Go to AI Analyst page")
    print("3. Enter the same query: 'What should I do to increase calls for ForwardRecovery campaign?'")
    print("4. Open browser console (F12) to see parsing logs")
    print("5. Check if recommendations appear on the Recommendations page")

if __name__ == "__main__":
    test_ai_query()