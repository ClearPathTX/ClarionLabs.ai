#!/usr/bin/env python3
"""
Manually create an OrganizationOAuthConnection for Google Ads and link it
to an existing OrganizationGoogleAdsAccount row.

Use this when a client cannot complete the UI OAuth flow themselves.
The UI flow (SaaSConnections page → Connect Google Ads) is preferred —
use this script only as a fallback.

Usage:
    docker exec clearpath-backend python scripts/connect_google_ads_manual.py \\
        --org-id f5229620-1c68-41fc-9b33-2a0ab328bdeb \\
        --user-id 55 \\
        --customer-id 3362544966 \\
        --customer-name "Wellness Haven" \\
        --refresh-token "<GOOGLE_REFRESH_TOKEN>"

How to get a refresh token if you don't have one:
    Option 1: Use the UI OAuth flow (preferred). The refresh token will be
              stored in organization_oauth_connections automatically.
    Option 2: If our developer MCC has access to the client's account,
              use the GOOGLE_ADS_REFRESH_TOKEN from .env.

Idempotent: safe to re-run. Skips creation if a google_ads OAuth connection
already exists for the org.
"""

import argparse
import sys
import os
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import (
    OrganizationOAuthConnection,
    OrganizationGoogleAdsAccount,
)
from app.core.encryption import encrypt_token


def connect_google_ads(
    org_id: str,
    user_id: int,
    customer_id: int,
    customer_name: str,
    refresh_token: str,
) -> None:
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)

        # ── 1. Check for existing connection ──────────────────────────────────
        existing_conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == "google_ads",
        ).first()

        if existing_conn:
            logger.warning(
                f"OrganizationOAuthConnection already exists for org={org_id} "
                f"service=google_ads (id={existing_conn.id}) — skipping creation"
            )
            conn_id = existing_conn.id
        else:
            # ── 2. Create OrganizationOAuthConnection ─────────────────────────
            conn = OrganizationOAuthConnection(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                connected_by_user_id=user_id,
                service="google_ads",
                account_id=str(customer_id),
                account_name=customer_name,
                is_connected=True,
                is_healthy=True,
                connected_at=now,
                created_at=now,
                updated_at=now,
                scopes=["https://www.googleapis.com/auth/adwords"],
                label=None,
                error_message=None,
            )
            # Encrypt and store the refresh token
            conn.set_refresh_token(refresh_token)
            # Access token left NULL — CPTS Backend's saas.refresh_org_tokens
            # will exchange the refresh token and populate it on the next 6h cycle.

            db.add(conn)
            db.flush()
            conn_id = conn.id
            logger.info(
                f"Created OrganizationOAuthConnection id={conn_id} "
                f"org={org_id} service=google_ads customer_id={customer_id}"
            )

        # ── 3. Link existing OrganizationGoogleAdsAccount ─────────────────────
        acct = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.customer_id == customer_id,
        ).first()

        if not acct:
            logger.error(
                f"No OrganizationGoogleAdsAccount found for org={org_id} "
                f"customer_id={customer_id}. Run provision_client_account.py first."
            )
            db.rollback()
            return

        if acct.oauth_connection_id and acct.oauth_connection_id != conn_id:
            logger.warning(
                f"Account already linked to a different connection "
                f"(current={acct.oauth_connection_id}, new={conn_id}). "
                f"Updating to new connection."
            )

        acct.oauth_connection_id = conn_id
        acct.discovered_via_api = True
        acct.last_verified = now
        logger.info(
            f"Linked OrganizationGoogleAdsAccount customer_id={customer_id} "
            f"→ oauth_connection_id={conn_id}"
        )

        db.commit()

        logger.info("=" * 60)
        logger.info("✓ Google Ads OAuth connection created successfully")
        logger.info(f"  Org ID:          {org_id}")
        logger.info(f"  Connection ID:   {conn_id}")
        logger.info(f"  Customer ID:     {customer_id}")
        logger.info(f"  Customer Name:   {customer_name}")
        logger.info(f"  Refresh token:   stored (encrypted)")
        logger.info(f"  Access token:    pending (CPTS will refresh within 6h)")
        logger.info("=" * 60)
        logger.info("Next steps:")
        logger.info("  1. CPTS Backend saas.refresh_org_tokens will exchange the")
        logger.info("     refresh token for an access token within 6 hours.")
        logger.info("  2. CPTS Backend saas.daily_google_ads_dispatcher will start")
        logger.info("     creating DataSyncJobs for this account.")
        logger.info("  3. Verify with the check command in the plan doc.")

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to create OAuth connection: {e}")
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Manually connect a Google Ads account to an org via OAuth connection record"
    )
    parser.add_argument("--org-id", required=True, help="Organization UUID")
    parser.add_argument("--user-id", required=True, type=int, help="User ID (connected_by_user_id)")
    parser.add_argument("--customer-id", required=True, type=int, help="Google Ads customer ID (no hyphens)")
    parser.add_argument("--customer-name", required=True, help="Google Ads account display name")
    parser.add_argument("--refresh-token", required=True, help="Google OAuth refresh token")
    args = parser.parse_args()

    connect_google_ads(
        org_id=args.org_id,
        user_id=args.user_id,
        customer_id=args.customer_id,
        customer_name=args.customer_name,
        refresh_token=args.refresh_token,
    )


if __name__ == "__main__":
    main()
