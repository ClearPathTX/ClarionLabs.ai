#!/usr/bin/env python3
"""
Cleanup: Portfolio account contamination in organization_google_ads_accounts.

Background
----------
Bug 86e0btxuf: _discover_google_ads_accounts() incorrectly used
GOOGLE_ADS_LOGIN_CUSTOMER_ID (ClearPath's internal MCC 5825981431) in the
Google Ads client config. This caused list_accessible_customers() to return
all portfolio clients' accounts, and Step 3 (MCC child discovery) stored all
of them under the connecting org's organization_id.

Two contamination scenarios this script handles
-----------------------------------------------
SCENARIO A — Cross-org duplicates (multiple orgs connected with the bug):
  Same customer_id appears under multiple org_ids. Detected by comparing
  customer_ids across all orgs.

SCENARIO B — Single-org over-collection (only one org connected with the bug):
  One org (e.g. Wellness Haven) has ALL portfolio accounts stored under it,
  but other orgs have zero rows. No cross-org duplicates exist, so Scenario A
  detection misses it entirely.
  Fix: use --org-id + --keep-customer-ids to say "this org should only have
  these specific customer_ids — delete everything else."

Usage
-----
# --- Scenario A: auto-detect cross-org duplicates ---
# Dry-run (safe, inspect before acting)
docker exec clearpath-backend python scripts/cleanup_portfolio_account_contamination.py

# Execute Scenario A cleanup
docker exec clearpath-backend python scripts/cleanup_portfolio_account_contamination.py --execute

# --- Scenario B: targeted cleanup for one org ---
# Dry-run: show what would be removed for WH (keep only customer 3362544966)
docker exec clearpath-backend python scripts/cleanup_portfolio_account_contamination.py \\
    --org-id f5229620-1c68-41fc-9b33-2a0ab328bdeb \\
    --keep-customer-ids 3362544966

# Execute Scenario B cleanup
docker exec clearpath-backend python scripts/cleanup_portfolio_account_contamination.py \\
    --org-id f5229620-1c68-41fc-9b33-2a0ab328bdeb \\
    --keep-customer-ids 3362544966 \\
    --execute
"""

import argparse
import sys
import os
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    OrganizationGoogleAdsAccount,
    Organization,
)


# =============================================================================
# Scenario A — cross-org duplicate detection
# =============================================================================

def run_cross_org_detection(db, execute: bool, target_org_id: str = None):
    """
    Find customer_ids claimed by more than one org and optionally delete them.
    Handles contamination when multiple orgs ran discovery with the buggy code.
    """
    rows = db.query(
        OrganizationGoogleAdsAccount.organization_id,
        OrganizationGoogleAdsAccount.customer_id,
        OrganizationGoogleAdsAccount.customer_name,
        OrganizationGoogleAdsAccount.id,
    ).all()

    customer_to_orgs = defaultdict(list)
    for org_id, cid, cname, row_id in rows:
        customer_to_orgs[cid].append((org_id, row_id, cname))

    contested = {cid: claims for cid, claims in customer_to_orgs.items() if len(claims) > 1}

    if not contested:
        logger.info(
            "Scenario A: No cross-org duplicates found.\n"
            "  If contamination is single-org (one org has all portfolio accounts),\n"
            "  use --org-id + --keep-customer-ids for targeted cleanup."
        )
        return

    logger.warning(f"Scenario A: Found {len(contested)} customer_id(s) claimed by multiple orgs:")

    ids_to_delete = []
    for cid, claims in contested.items():
        logger.info(f"\n  customer_id={cid} ({claims[0][2]}) claimed by {len(claims)} orgs:")
        for org_id, row_id, cname in claims:
            org = db.query(Organization).filter(Organization.id == org_id).first()
            org_name = org.name if org else org_id
            logger.info(f"    org={org_name} ({org_id})  row_id={row_id}")

        for org_id, row_id, _ in claims:
            if target_org_id and org_id != target_org_id:
                continue
            ids_to_delete.append((row_id, org_id, cid))

    if not ids_to_delete:
        logger.info("No rows match the specified --org-id filter.")
        return

    _print_and_delete(db, ids_to_delete, execute)


# =============================================================================
# Scenario B — targeted single-org cleanup
# =============================================================================

def run_targeted_cleanup(db, org_id: str, keep_ids: list[int], execute: bool):
    """
    For a specific org, delete all organization_google_ads_accounts rows whose
    customer_id is NOT in keep_ids.

    This handles the case where only one org ran discovery with the bug, so all
    contaminated accounts belong to that org only — no cross-org duplicates exist.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    org_name = org.name if org else org_id

    all_rows = db.query(
        OrganizationGoogleAdsAccount.id,
        OrganizationGoogleAdsAccount.customer_id,
        OrganizationGoogleAdsAccount.customer_name,
    ).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
    ).all()

    if not all_rows:
        logger.info(f"Scenario B: No organization_google_ads_accounts rows found for org '{org_name}'.")
        return

    logger.info(f"Scenario B: org '{org_name}' has {len(all_rows)} account row(s) total:")
    for row_id, cid, cname in all_rows:
        tag = "KEEP" if cid in keep_ids else "CONTAMINATED"
        logger.info(f"  [{tag}] customer_id={cid}  name={cname}  row_id={row_id}")

    ids_to_delete = [
        (row_id, org_id, cid)
        for row_id, cid, _ in all_rows
        if cid not in keep_ids
    ]

    if not ids_to_delete:
        logger.info(
            f"\nNo contaminated rows found — all {len(all_rows)} account(s) are in --keep-customer-ids."
        )
        return

    logger.warning(
        f"\n{len(ids_to_delete)} contaminated row(s) to remove "
        f"(keeping {len(keep_ids)} legitimate account(s): {keep_ids}):"
    )
    _print_and_delete(db, ids_to_delete, execute)


# =============================================================================
# Shared helper
# =============================================================================

def _print_and_delete(db, ids_to_delete: list, execute: bool):
    prefix = "DELETE" if execute else "WOULD DELETE"
    for row_id, org_id, cid in ids_to_delete:
        logger.info(f"  {prefix}  row_id={row_id}  org={org_id}  customer_id={cid}")

    if not execute:
        logger.info("\nDry-run complete. Re-run with --execute to apply.")
        logger.info("IMPORTANT: Verify the list above before executing.")
        return

    row_ids = [r[0] for r in ids_to_delete]
    deleted = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.id.in_(row_ids)
    ).delete(synchronize_session=False)
    db.commit()
    logger.info(f"Deleted {deleted} contaminated organization_google_ads_accounts row(s).")


# =============================================================================
# Entry point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Clean up portfolio account contamination (bug 86e0btxuf)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Scenario A (auto-detect cross-org duplicates):
  python scripts/cleanup_portfolio_account_contamination.py
  python scripts/cleanup_portfolio_account_contamination.py --execute

Scenario B (targeted: one org has all portfolio accounts):
  python scripts/cleanup_portfolio_account_contamination.py \\
      --org-id f5229620-1c68-41fc-9b33-2a0ab328bdeb \\
      --keep-customer-ids 3362544966
  python scripts/cleanup_portfolio_account_contamination.py \\
      --org-id f5229620-1c68-41fc-9b33-2a0ab328bdeb \\
      --keep-customer-ids 3362544966 \\
      --execute
        """,
    )
    parser.add_argument("--execute", action="store_true", help="Apply deletions (default: dry-run)")
    parser.add_argument("--org-id", help="Target a specific org UUID")
    parser.add_argument(
        "--keep-customer-ids",
        help="Comma-separated customer_ids to KEEP for --org-id. All others are deleted. "
             "Enables Scenario B (single-org targeted cleanup).",
    )
    args = parser.parse_args()

    # Validate: --keep-customer-ids requires --org-id
    if args.keep_customer_ids and not args.org_id:
        parser.error("--keep-customer-ids requires --org-id")

    db = SessionLocal()
    try:
        if args.keep_customer_ids:
            # Scenario B: targeted single-org cleanup
            try:
                keep_ids = [int(x.strip()) for x in args.keep_customer_ids.split(",")]
            except ValueError:
                parser.error("--keep-customer-ids must be comma-separated integers, e.g. 3362544966,1234567890")
            run_targeted_cleanup(db, args.org_id, keep_ids, args.execute)
        else:
            # Scenario A: cross-org duplicate detection
            run_cross_org_detection(db, args.execute, target_org_id=args.org_id)
    except Exception as e:
        db.rollback()
        logger.error(f"Cleanup failed: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
