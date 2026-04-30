#!/usr/bin/env python3
"""
One-shot script: queue send_welcome_message Celery tasks for all leads
created today that have not yet received a welcome SMS.

Usage:
    python scripts/trigger_welcome_messages.py
    python scripts/trigger_welcome_messages.py --days 2          # last 2 days
    python scripts/trigger_welcome_messages.py --dry-run         # print without sending
"""

import sys
import os
import argparse
from datetime import datetime, timedelta, timezone

# Allow running from repo root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import PowerDialerLead
from app.workers.mac_mini_polling_tasks import send_welcome_message
from loguru import logger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=1, help="How many days back to look (default: 1 = today only)")
    parser.add_argument("--dry-run", action="store_true", help="Print leads without dispatching tasks")
    parser.add_argument("--org-id", type=str, default=None, help="Filter to a specific organization_id")
    args = parser.parse_args()

    cutoff = datetime.utcnow() - timedelta(days=args.days)

    db = SessionLocal()
    try:
        query = db.query(PowerDialerLead).filter(
            PowerDialerLead.created_at >= cutoff,
            PowerDialerLead.welcome_message_sent_at.is_(None),
        )
        if args.org_id:
            query = query.filter(PowerDialerLead.organization_id == args.org_id)

        leads = query.order_by(PowerDialerLead.created_at.asc()).all()

        if not leads:
            logger.info("No uncontacted leads found in the specified window.")
            return

        logger.info(f"Found {len(leads)} lead(s) without a welcome message (cutoff: {cutoff.date()})")

        for lead in leads:
            logger.info(
                f"  Lead {lead.id} | org={lead.organization_id} | "
                f"created={lead.created_at} | source={getattr(lead, 'lead_source', 'n/a')}"
            )
            if not args.dry_run:
                send_welcome_message.delay(
                    lead_id=lead.id,
                    organization_id=str(lead.organization_id),
                )

        if args.dry_run:
            logger.info("DRY RUN — no tasks dispatched.")
        else:
            logger.info(f"Dispatched {len(leads)} send_welcome_message task(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
