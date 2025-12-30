"""
Test Meta (Facebook) Ads API Connection
"""
import os
import requests
from dotenv import load_dotenv

load_dotenv()

ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN")
BASE_URL = "https://graph.facebook.com/v21.0"

def test_connection():
    """Test basic API connection and get user info"""
    print("=" * 60)
    print("META ADS API CONNECTION TEST")
    print("=" * 60)

    # Test 1: Get current user info
    print("\n1. Testing basic connection (me endpoint)...")
    response = requests.get(
        f"{BASE_URL}/me",
        params={"access_token": ACCESS_TOKEN}
    )

    if response.status_code == 200:
        data = response.json()
        print(f"   ✅ Connected successfully!")
        print(f"   User ID: {data.get('id')}")
        print(f"   Name: {data.get('name', 'N/A')}")
    else:
        print(f"   ❌ Failed: {response.status_code}")
        print(f"   Error: {response.json()}")
        return

    # Test 2: Get ad accounts
    print("\n2. Fetching Ad Accounts...")
    response = requests.get(
        f"{BASE_URL}/me/adaccounts",
        params={
            "access_token": ACCESS_TOKEN,
            "fields": "id,name,account_status,currency,timezone_name,amount_spent"
        }
    )

    if response.status_code == 200:
        data = response.json()
        accounts = data.get("data", [])
        if accounts:
            print(f"   ✅ Found {len(accounts)} ad account(s):")
            for acc in accounts:
                status_map = {1: "ACTIVE", 2: "DISABLED", 3: "UNSETTLED"}
                status = status_map.get(acc.get('account_status'), 'UNKNOWN')
                print(f"\n   Account: {acc.get('name', 'Unnamed')}")
                print(f"   ID: {acc.get('id')}")
                print(f"   Status: {status}")
                print(f"   Currency: {acc.get('currency', 'N/A')}")
                print(f"   Timezone: {acc.get('timezone_name', 'N/A')}")
                spent = int(acc.get('amount_spent', 0)) / 100
                print(f"   Total Spent: ${spent:,.2f}")
        else:
            print("   ⚠️  No ad accounts found")
    else:
        print(f"   ❌ Failed: {response.status_code}")
        print(f"   Error: {response.json()}")

    # Test 3: Get business accounts
    print("\n3. Fetching Business Accounts...")
    response = requests.get(
        f"{BASE_URL}/me/businesses",
        params={
            "access_token": ACCESS_TOKEN,
            "fields": "id,name,verification_status"
        }
    )

    if response.status_code == 200:
        data = response.json()
        businesses = data.get("data", [])
        if businesses:
            print(f"   ✅ Found {len(businesses)} business account(s):")
            for biz in businesses:
                print(f"   - {biz.get('name')} (ID: {biz.get('id')})")
                print(f"     Verification: {biz.get('verification_status', 'N/A')}")
        else:
            print("   ⚠️  No business accounts found")
    else:
        print(f"   ❌ Failed: {response.status_code}")
        error = response.json().get('error', {})
        print(f"   Error: {error.get('message', 'Unknown error')}")

    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)

if __name__ == "__main__":
    if not ACCESS_TOKEN:
        print("❌ META_ACCESS_TOKEN not found in .env file")
    else:
        print(f"Token found: {ACCESS_TOKEN[:20]}...{ACCESS_TOKEN[-10:]}")
        test_connection()
