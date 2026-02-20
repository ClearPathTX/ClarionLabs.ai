"""
Quick test script for Meta Ads insights sync.
Run: python -m scripts.test_meta_sync

Tests the sync pipeline against a single account (Flagler Health)
to verify the Meta API token works and data flows into the database.
"""
import os
import sys

# Load .env
from dotenv import load_dotenv
load_dotenv()

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.workers.meta_insights_sync_tasks import (
    META_ACCESS_TOKEN,
    _meta_get,
    sync_account,
    sync_campaigns,
    sync_ads,
    sync_daily_insights,
    _get_all_managed_account_ids,
)
from app.db.session import get_unscoped_session

# Test account: Flagler Health
TEST_ACCOUNT_ID = "2015927855912915"


def main():
    print("=" * 60)
    print("Meta Ads Insights Sync - Local Test")
    print("=" * 60)

    # 1. Check token
    if not META_ACCESS_TOKEN:
        print("ERROR: META_ACCESS_TOKEN not set in .env")
        return
    print(f"Token: {META_ACCESS_TOKEN[:20]}... (OK)")

    # 2. Test API connectivity
    print("\n--- Testing Meta API connectivity ---")
    try:
        data = _meta_get(f"act_{TEST_ACCOUNT_ID}", {"fields": "id,name,account_status"})
        print(f"Account: {data.get('name')} (id={data.get('id')}, status={data.get('account_status')})")
    except Exception as e:
        print(f"ERROR: Meta API call failed: {e}")
        return

    # 3. List all managed accounts
    print("\n--- All managed account IDs ---")
    all_ids = _get_all_managed_account_ids()
    print(f"Found {len(all_ids)} accounts: {all_ids}")

    # 4. Test database sync for Flagler Health
    print(f"\n--- Syncing account {TEST_ACCOUNT_ID} (Flagler Health) ---")
    db = get_unscoped_session()
    try:
        account = sync_account(db, TEST_ACCOUNT_ID)
        if account:
            print(f"  Account synced: {account.name}")
        else:
            print("  ERROR: Account sync failed")
            return

        n_campaigns = sync_campaigns(db, TEST_ACCOUNT_ID)
        print(f"  Campaigns synced: {n_campaigns}")

        n_ads = sync_ads(db, TEST_ACCOUNT_ID)
        print(f"  Ads synced: {n_ads}")

        n_insights = sync_daily_insights(db, TEST_ACCOUNT_ID, days_back=30)
        print(f"  Daily insight rows synced: {n_insights}")

        # Commit
        db.commit()
        print("\n  Committed to database successfully!")

        # Verify data
        from app.models.sqlalchemy_models import MetaAdsInsightsDaily, MetaAdsCampaign
        from sqlalchemy import func

        total_spend = db.query(func.sum(MetaAdsInsightsDaily.spend)).filter(
            MetaAdsInsightsDaily.account_id == TEST_ACCOUNT_ID
        ).scalar() or 0
        total_rows = db.query(func.count(MetaAdsInsightsDaily.id)).filter(
            MetaAdsInsightsDaily.account_id == TEST_ACCOUNT_ID
        ).scalar() or 0
        n_active_campaigns = db.query(func.count(MetaAdsCampaign.campaign_id)).filter(
            MetaAdsCampaign.account_id == TEST_ACCOUNT_ID,
            MetaAdsCampaign.status == "ACTIVE"
        ).scalar() or 0

        print(f"\n--- Verification ---")
        print(f"  Total insight rows: {total_rows}")
        print(f"  Total spend (30d): ${total_spend:,.2f}")
        print(f"  Active campaigns: {n_active_campaigns}")
        print(f"\n  SUCCESS! The AI Analyst should now show data for Flagler Health.")

    except Exception as e:
        db.rollback()
        print(f"  ERROR: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()


if __name__ == "__main__":
    main()
