"""
Test Meta API access for leads retrieval.
Checks if the current access token has the required permissions.
"""
import os
import sys
import json
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path

# Load .env manually
env_path = Path(__file__).parent.parent / ".env"
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                # Remove quotes
                value = value.strip().strip("'").strip('"')
                os.environ[key] = value

META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN")
META_APP_ID = os.getenv("META_APP_ID")

BASE_URL = "https://graph.facebook.com/v21.0"


def api_get(endpoint: str, params: dict = None):
    """Make a GET request to Meta API."""
    if params is None:
        params = {}
    params["access_token"] = META_ACCESS_TOKEN

    url = f"{BASE_URL}/{endpoint}?" + urllib.parse.urlencode(params)

    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())
    except Exception as e:
        return {"error": {"message": str(e)}}


def check_token_permissions():
    """Check what permissions the current token has."""
    print("=" * 60)
    print("META LEADS ACCESS TEST")
    print("=" * 60)

    if not META_ACCESS_TOKEN:
        print("❌ ERROR: META_ACCESS_TOKEN not found in .env")
        return False

    print(f"Token (first 20 chars): {META_ACCESS_TOKEN[:20]}...")
    print()

    # 1. Check token debug info (permissions)
    print("1. CHECKING TOKEN PERMISSIONS...")
    print("-" * 40)

    data = api_get("debug_token", {"input_token": META_ACCESS_TOKEN})

    if "error" in data:
        print(f"❌ Token Error: {data['error'].get('message', 'Unknown error')}")
        return False

    token_data = data.get("data", {})

    # Check expiration
    expires_at = token_data.get("expires_at", 0)
    if expires_at == 0:
        print("✅ Token never expires (system user token)")
    else:
        from datetime import datetime
        exp_date = datetime.fromtimestamp(expires_at)
        print(f"⚠️  Token expires at: {exp_date}")

    # Check type
    token_type = token_data.get("type", "unknown")
    print(f"   Token type: {token_type}")

    # Check scopes/permissions
    scopes = token_data.get("scopes", [])
    print(f"\n   Permissions granted ({len(scopes)}):")

    required_permissions = ["pages_manage_ads", "leads_retrieval", "pages_read_engagement"]
    has_all_required = True

    for perm in required_permissions:
        if perm in scopes:
            print(f"   ✅ {perm}")
        else:
            print(f"   ❌ {perm} - MISSING")
            has_all_required = False

    other_perms = [s for s in scopes if s not in required_permissions]
    if other_perms:
        print(f"\n   Other permissions: {other_perms}")

    if not has_all_required:
        print("\n❌ Token is missing required permissions for leads retrieval")
        return False

    print("\n✅ Token has all required permissions!")
    return True


def list_pages():
    """List Facebook pages accessible with this token."""
    print("\n2. LISTING ACCESSIBLE FACEBOOK PAGES...")
    print("-" * 40)

    data = api_get("me/accounts", {"fields": "id,name,access_token"})

    if "error" in data:
        print(f"❌ Error: {data['error'].get('message', 'Unknown error')}")
        return []

    pages = data.get("data", [])

    if not pages:
        print("⚠️  No pages found. This token may not have page access.")
        print("   For leads retrieval, you need access to the Page that owns the lead forms.")
        return []

    print(f"Found {len(pages)} pages:")
    for page in pages:
        print(f"   - {page['name']} (ID: {page['id']})")

    return pages


def list_lead_forms_for_page(page_id: str, page_name: str, page_token: str):
    """List lead forms for a specific page."""
    print(f"\n   Lead forms for '{page_name}':")

    # Build URL with page token directly (not system user token)
    url = f"{BASE_URL}/{page_id}/leadgen_forms?" + urllib.parse.urlencode({
        "access_token": page_token,
        "fields": "id,name,status,leads_count,created_time"
    })

    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        data = json.loads(e.read().decode())
    except Exception as e:
        data = {"error": {"message": str(e)}}

    if "error" in data:
        print(f"   ❌ Error: {data['error'].get('message', 'Unknown error')}")
        return []

    forms = data.get("data", [])

    if not forms:
        print("   No lead forms found for this page.")
        return []

    for form in forms:
        leads_count = form.get("leads_count", 0)
        status = form.get("status", "unknown")
        print(f"      - {form['name']} (ID: {form['id']})")
        print(f"        Status: {status}, Leads: {leads_count}")

    return forms


def fetch_sample_leads(form_id: str, form_name: str, page_token: str, limit: int = 3):
    """Fetch sample leads from a form to show data structure."""
    print(f"\n4. SAMPLE LEADS FROM '{form_name}'...")
    print("-" * 40)

    # Use page token for this request
    orig_token = os.environ.get("META_ACCESS_TOKEN")
    os.environ["META_ACCESS_TOKEN"] = page_token

    data = api_get(f"{form_id}/leads", {
        "limit": str(limit),
        "fields": "id,created_time,field_data,ad_id,ad_name,adset_id,adset_name,campaign_id,campaign_name,form_id,is_organic,platform"
    })

    # Restore original token
    os.environ["META_ACCESS_TOKEN"] = orig_token

    if "error" in data:
        print(f"❌ Error: {data['error'].get('message', 'Unknown error')}")
        return

    leads = data.get("data", [])

    if not leads:
        print("No leads found in this form.")
        return

    print(f"Found {len(leads)} sample leads:\n")

    for i, lead in enumerate(leads, 1):
        print(f"--- Lead {i} ---")
        print(f"ID: {lead.get('id')}")
        print(f"Created: {lead.get('created_time')}")
        print(f"Platform: {lead.get('platform', 'N/A')}")
        print(f"Is Organic: {lead.get('is_organic', 'N/A')}")
        print(f"Campaign: {lead.get('campaign_name', 'N/A')} (ID: {lead.get('campaign_id', 'N/A')})")
        print(f"Ad Set: {lead.get('adset_name', 'N/A')}")
        print(f"Ad: {lead.get('ad_name', 'N/A')}")

        # Parse field_data (custom form fields)
        field_data = lead.get("field_data", [])
        if field_data:
            print("Form Fields:")
            for field in field_data:
                name = field.get("name", "unknown")
                values = field.get("values", [])
                value = values[0] if values else "N/A"
                # Mask phone numbers for privacy
                if "phone" in name.lower():
                    value = value[:6] + "****" if len(value) > 6 else "****"
                print(f"   {name}: {value}")
        print()


def main():
    # Step 1: Check token permissions
    has_permissions = check_token_permissions()

    if not has_permissions:
        print("\n" + "=" * 60)
        print("NEXT STEPS:")
        print("=" * 60)
        print("1. Go to Facebook Business Settings > System Users")
        print("2. Select your system user (or create one)")
        print("3. Click 'Add Assets' and add your Facebook Pages")
        print("4. Click 'Generate Token' with these permissions:")
        print("   - pages_manage_ads")
        print("   - leads_retrieval")
        print("   - pages_read_engagement")
        print("   - pages_show_list")
        print("5. Update META_ACCESS_TOKEN in .env with the new token")
        return

    # Step 2: List pages
    pages = list_pages()

    if not pages:
        print("\n" + "=" * 60)
        print("NEXT STEPS:")
        print("=" * 60)
        print("The token has permissions but no page access.")
        print("1. Go to Facebook Business Settings > System Users")
        print("2. Click on your system user")
        print("3. Click 'Add Assets' > 'Pages'")
        print("4. Add the Pages that have your lead forms")
        print("5. Regenerate the access token")
        return

    # Step 3: List lead forms for each page
    print("\n3. LISTING LEAD FORMS...")
    print("-" * 40)

    all_forms = []
    for page in pages:
        page_token = page.get("access_token", META_ACCESS_TOKEN)
        forms = list_lead_forms_for_page(page["id"], page["name"], page_token)
        for form in forms:
            form["_page_name"] = page["name"]
            form["_page_token"] = page_token
        all_forms.extend(forms)

    # Step 4: If we have forms with leads, fetch a sample
    if all_forms:
        # Find a form with leads
        form_with_leads = next((f for f in all_forms if f.get("leads_count", 0) > 0), None)

        if form_with_leads:
            fetch_sample_leads(
                form_with_leads["id"],
                form_with_leads["name"],
                form_with_leads["_page_token"]
            )
        else:
            print("\nNo forms with leads found. Submit a test lead to see data structure.")

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"✅ Token valid with leads_retrieval permission")
    print(f"✅ {len(pages)} Facebook Pages accessible")
    print(f"✅ {len(all_forms)} Lead Forms found")
    print("\nYou're ready to set up the webhook!")


if __name__ == "__main__":
    main()
