#!/usr/bin/env python3
"""
Sync creative_id from Meta API for all ads.

This script fetches the creative{id} field for each ad from Meta's API
and updates the meta_ads_ads table with the creative_id.

This fixes the linkage: ads → creative_id → creatives → image_hash → images

Usage:
    python scripts/data/sync_meta_ad_creatives.py

Environment variables required:
    - META_ACCESS_TOKEN: Meta API access token
    - POSTGRES_SERVER, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, POSTGRES_PORT
"""

import os
import sys
import time
import requests
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Load environment variables
load_dotenv()

# Meta API Configuration
ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN")
BASE_URL = "https://graph.facebook.com/v21.0"

# Database Configuration
POSTGRES_SERVER = os.getenv("POSTGRES_SERVER")
POSTGRES_USER = os.getenv("POSTGRES_USER")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD")
POSTGRES_DB = os.getenv("POSTGRES_DB")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")


def get_db_engine():
    """Create database engine."""
    url = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_SERVER}:{POSTGRES_PORT}/{POSTGRES_DB}"
    return create_engine(url)


def fetch_ad_creative_id(ad_id: str) -> "str | None":
    """
    Fetch creative{id} for a single ad from Meta API.

    Args:
        ad_id: The Meta ad ID

    Returns:
        creative_id or None if not found
    """
    try:
        response = requests.get(
            f"{BASE_URL}/{ad_id}",
            params={
                "access_token": ACCESS_TOKEN,
                "fields": "creative{id}"
            },
            timeout=30
        )

        if response.status_code == 200:
            data = response.json()
            creative = data.get("creative", {})
            return creative.get("id")
        else:
            error = response.json().get("error", {})
            print(f"  ⚠️  Error for ad {ad_id}: {error.get('message', 'Unknown error')}")
            return None

    except Exception as e:
        print(f"  ❌ Exception for ad {ad_id}: {e}")
        return None


def sync_creative_ids():
    """
    Main function to sync creative_id for all ads.
    """
    print("=" * 60)
    print("META ADS CREATIVE ID SYNC")
    print("=" * 60)
    print(f"Started: {datetime.now().isoformat()}")
    print()

    if not ACCESS_TOKEN:
        print("❌ META_ACCESS_TOKEN not found in environment")
        return

    engine = get_db_engine()

    with engine.connect() as conn:
        # Get all ads without creative_id
        result = conn.execute(text("""
            SELECT ad_id, account_id, name
            FROM meta_ads_ads
            WHERE creative_id IS NULL
            ORDER BY account_id, ad_id
        """))
        ads = result.fetchall()

        print(f"📊 Found {len(ads)} ads without creative_id")
        print()

        if not ads:
            print("✅ All ads already have creative_id!")
            return

        updated = 0
        errors = 0
        current_account = None

        for i, (ad_id, account_id, name) in enumerate(ads, 1):
            # Print account header when it changes
            if account_id != current_account:
                current_account = account_id
                print(f"\n📁 Account: {account_id}")

            # Fetch creative_id from Meta API
            creative_id = fetch_ad_creative_id(ad_id)

            if creative_id:
                # Update database
                conn.execute(text("""
                    UPDATE meta_ads_ads
                    SET creative_id = :creative_id, updated_at = NOW()
                    WHERE ad_id = :ad_id
                """), {"creative_id": creative_id, "ad_id": ad_id})
                conn.commit()

                print(f"  ✅ [{i}/{len(ads)}] {name[:40]}... → {creative_id}")
                updated += 1
            else:
                errors += 1

            # Rate limiting - Meta API allows ~200 calls per hour for most apps
            # Sleep 0.5s between calls to be safe (120/min = 7200/hr)
            if i % 10 == 0:
                time.sleep(0.5)
            else:
                time.sleep(0.1)

        print()
        print("=" * 60)
        print("SYNC COMPLETE")
        print("=" * 60)
        print(f"✅ Updated: {updated} ads")
        print(f"❌ Errors: {errors} ads")
        print(f"Finished: {datetime.now().isoformat()}")


if __name__ == "__main__":
    sync_creative_ids()
