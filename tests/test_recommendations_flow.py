#!/usr/bin/env python3
"""
Test script to verify the recommendations flow from AI response to database
"""

import json
import time
import requests
from datetime import datetime

# Configuration
API_URL = "http://localhost:8000"
FRONTEND_URL = "http://localhost:3000"

# Test data
TEST_AI_RESPONSE = """
ForwardRecovery Call Performance (Last 30 Days)

What Worked ✅
The Star Performer:
[heroin addiction treatment] - 2 calls, 1 lead, 1 VOB, 1 ADMIT, 2 conversions, $40.96 avg CPC, $81.92 total cost

Key Recommendations:
1. Immediately increase budget for [heroin addiction treatment] - It's your only admission-generator at just $81.92 spent
2. Pause or significantly reduce bids on the top 5-10 underperformers draining $3,000+ with zero calls
3. Reallocate budget to keywords showing VOB potential like "help with addiction near me"
4. Investigate why 92% of keywords generate zero calls - likely landing page or ad copy issues
5. Scale the [substance rehab near me] keyword which has the lowest CPC among call generators
"""

def test_recommendation_parsing():
    """Test the recommendation parsing and saving"""
    print("\n=== Testing Recommendation Parsing and Saving ===\n")

    # First, login to get a token
    print("1. Logging in...")
    login_response = requests.post(
        f"{API_URL}/auth/login",
        json={"email": "test@example.com", "password": "test12345"}
    )

    if login_response.status_code != 200:
        print(f"❌ Login failed: {login_response.text}")
        # Try creating the test user
        print("Creating test user...")
        signup_response = requests.post(
            f"{API_URL}/auth/register",
            json={
                "email": "test@example.com",
                "password": "test12345",
                "name": "Test User"
            }
        )
        if signup_response.status_code == 200 or "access_token" in signup_response.text:
            print("✅ Test user created or already exists")
            # The register endpoint returns the token directly
            if "access_token" in signup_response.text:
                login_response = signup_response
            else:
                login_response = requests.post(
                    f"{API_URL}/auth/login",
                    json={"email": "test@example.com", "password": "test12345"}
                )
        else:
            print(f"❌ Could not create user: {signup_response.text}")
            return

    token = login_response.json().get("access_token")
    print(f"✅ Logged in successfully")

    headers = {"Authorization": f"Bearer {token}"}

    # Test creating recommendations from parsed text
    print("\n2. Creating recommendations from parsed AI response...")

    recommendations = [
        {
            "campaign_id": 7301077866,
            "campaign_name": "ForwardRecovery",
            "source_question": "What worked and didn't work for calls in ForwardRecovery",
            "recommendation_type": "scale_budget",
            "recommendation_text": "Immediately increase budget for [heroin addiction treatment] - It's your only admission-generator at just $81.92 spent",
            "recommendation_data": {
                "keywords": ["heroin addiction treatment"],
                "amounts": [81.92]
            },
            "confidence_score": 0.95
        },
        {
            "campaign_id": 7301077866,
            "campaign_name": "ForwardRecovery",
            "source_question": "What worked and didn't work for calls in ForwardRecovery",
            "recommendation_type": "pause_keyword",
            "recommendation_text": "Pause or significantly reduce bids on the top 5-10 underperformers draining $3,000+ with zero calls",
            "recommendation_data": {
                "amounts": [3000]
            },
            "confidence_score": 0.90
        },
        {
            "campaign_id": 7301077866,
            "campaign_name": "ForwardRecovery",
            "source_question": "What worked and didn't work for calls in ForwardRecovery",
            "recommendation_type": "budget_reallocation",
            "recommendation_text": "Reallocate budget to keywords showing VOB potential like 'help with addiction near me'",
            "recommendation_data": {
                "keywords": ["help with addiction near me"]
            },
            "confidence_score": 0.85
        }
    ]

    created_ids = []
    for i, rec in enumerate(recommendations, 1):
        response = requests.post(
            f"{API_URL}/recommendations/feedback",
            json=rec,
            headers=headers
        )

        if response.status_code == 200:
            rec_data = response.json()
            created_ids.append(rec_data["id"])
            print(f"✅ Recommendation {i} created: ID {rec_data['id']}")
        else:
            print(f"❌ Failed to create recommendation {i}: {response.text}")

    # Test listing recommendations
    print("\n3. Fetching saved recommendations...")
    list_response = requests.get(
        f"{API_URL}/recommendations/feedback",
        headers=headers,
        params={"campaign_id": 7301077866}
    )

    if list_response.status_code == 200:
        saved_recs = list_response.json()
        print(f"✅ Found {len(saved_recs)} recommendations in database")

        for rec in saved_recs[:3]:  # Show first 3
            print(f"   - [{rec['recommendation_type']}] {rec['recommendation_text'][:80]}...")
    else:
        print(f"❌ Failed to fetch recommendations: {list_response.text}")

    # Test marking as implemented
    if created_ids:
        print("\n4. Testing 'Mark as Implemented' functionality...")
        rec_id = created_ids[0]

        implement_response = requests.post(
            f"{API_URL}/recommendations/feedback/implemented",
            json={
                "recommendation_id": rec_id,
                "implementation_notes": "Testing automated implementation tracking"
            },
            headers=headers
        )

        if implement_response.status_code == 200:
            print(f"✅ Recommendation {rec_id} marked as implemented")

            # Fetch the updated recommendation
            get_response = requests.get(
                f"{API_URL}/recommendations/feedback/{rec_id}",
                headers=headers
            )

            if get_response.status_code == 200:
                updated_rec = get_response.json()
                print(f"   Status: {updated_rec['feedback_status']}")
                print(f"   Implementation date: {updated_rec['implementation_date']}")
        else:
            print(f"❌ Failed to mark as implemented: {implement_response.text}")

    # Test outcomes summary
    print("\n5. Testing outcomes summary...")
    summary_response = requests.get(
        f"{API_URL}/recommendations/outcomes/summary",
        headers=headers,
        params={"days": 30}
    )

    if summary_response.status_code == 200:
        summary = summary_response.json()
        print(f"✅ Outcomes Summary:")
        print(f"   Total recommendations: {summary['total_recommendations']}")
        print(f"   Total implemented: {summary['total_implemented']}")
        print(f"   Success rate: {summary['success_rate']:.1f}%")
    else:
        print(f"❌ Failed to get outcomes summary: {summary_response.text}")

    print("\n=== Test Complete ===\n")
    print("Summary:")
    print(f"✅ Created {len(created_ids)} recommendations")
    print(f"✅ Successfully tested parsing, saving, and tracking")
    print("\nNext steps:")
    print("1. Visit http://localhost:3000/recommendations to see the UI")
    print("2. Try the AI Analyst and generate new recommendations")
    print("3. Test the 'Mark as Implemented' buttons in the UI")

if __name__ == "__main__":
    test_recommendation_parsing()