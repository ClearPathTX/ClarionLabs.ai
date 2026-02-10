#!/usr/bin/env python3
"""
Send Welcome Messages to Leads via Mac Mini Fleet

This script sends personalized welcome messages to new leads using the Mac Mini
iMessage fleet with business hours logic.

Business Hours Logic:
- 10 AM - 6 PM: "You should be receiving a call shortly"
- Outside hours: "You should be receiving a call once our offices open"

Usage:
  python3 scripts/send_lead_welcome_messages.py                    # Send to all new leads
  python3 scripts/send_lead_welcome_messages.py --lead-id 9707     # Send to specific lead
  python3 scripts/send_lead_welcome_messages.py --facility "New Beginnings"  # By facility
"""

import sys
import asyncio
from datetime import datetime
from typing import Optional, List
from zoneinfo import ZoneInfo

sys.path.insert(0, '/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai')

from app.db.session import AppSessionLocal, get_app_db
from app.models.sqlalchemy_models import PowerDialerLead, LeadMessage
from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager

# Pacific timezone for business hours calculation
PACIFIC_TZ = ZoneInfo("America/Los_Angeles")


def is_business_hours() -> bool:
    """
    Check if current time is within business hours (10 AM - 6 PM Pacific time).
    """
    now_utc = datetime.now(ZoneInfo("UTC"))
    now_pacific = now_utc.astimezone(PACIFIC_TZ)
    hour = now_pacific.hour
    return 10 <= hour < 18  # 10 AM to 6 PM Pacific


async def send_message_to_lead(lead_id: int, marketing_db, app_db) -> bool:
    """
    Send welcome message to a single lead.

    Args:
        lead_id: ID of the lead to message
        marketing_db: Marketing database session
        app_db: App database session

    Returns:
        True if successful, False otherwise
    """
    try:
        lead = marketing_db.query(PowerDialerLead).filter(PowerDialerLead.id == lead_id).first()

        if not lead:
            print(f"❌ Lead {lead_id} not found")
            return False

        if not lead.phone_number:
            print(f"⚠️  Lead {lead_id} ({lead.full_name}) has no phone number")
            return False

        # Check if already sent
        if lead.welcome_message_sent_at:
            print(f"⚠️  Lead {lead_id} already received welcome message at {lead.welcome_message_sent_at}")
            return False

        # Build welcome message based on business hours
        if is_business_hours():
            message = f"Hi {lead.full_name}, welcome to {lead.facility_name}! You should be receiving a call shortly."
        else:
            message = f"Hi {lead.full_name}, welcome to {lead.facility_name}! You should be receiving a call once our offices open."

        # Send message via Mac Mini fleet
        fleet_manager = get_mac_mini_fleet_manager()
        result = await fleet_manager.send_message(
            to_phone=lead.phone_number,
            content=message,
        )

        if result:
            # Record message in app database
            db_message = LeadMessage(
                lead_id=lead_id,
                direction='outbound',
                content=message,
                message_provider='mac_mini',
                mac_mini_device_id=result.get('device_id'),
                mac_mini_phone_number=result.get('from_phone'),
                status='sent',
                sent_at=datetime.utcnow(),
            )
            app_db.add(db_message)
            app_db.commit()

            # Update lead's welcome message tracking
            lead.welcome_message_sent_at = datetime.utcnow()
            lead.welcome_message_id = result.get('message_id')
            lead.welcome_message_status = 'sent'
            marketing_db.commit()

            print(f"✅ Lead {lead_id}: {lead.full_name} ({lead.facility_name})")
            print(f"   Phone: {lead.phone_number}")
            print(f"   Provider: mac_mini")
            if result.get('device_id'):
                print(f"   Device: {result.get('device_id')}")
            return True
        else:
            print(f"❌ Failed to send message to lead {lead_id}")
            return False

    except Exception as e:
        print(f"❌ Error sending to lead {lead_id}: {e}")
        import traceback
        traceback.print_exc()
        return False


async def send_messages_to_leads(
    lead_ids: Optional[List[int]] = None,
    facility_name: Optional[str] = None,
    limit: Optional[int] = None
) -> tuple[int, int]:
    """
    Send welcome messages to multiple leads.

    Args:
        lead_ids: Specific lead IDs to message (if None, get new leads)
        facility_name: Filter by facility name
        limit: Max number of leads to message

    Returns:
        Tuple of (successful, failed) counts
    """
    from app.db.session import MarketingSessionLocal

    marketing_db = MarketingSessionLocal()
    app_db = AppSessionLocal()

    try:
        # Build query
        query = marketing_db.query(PowerDialerLead)

        if lead_ids:
            query = query.filter(PowerDialerLead.id.in_(lead_ids))
        else:
            # Get new leads that haven't received welcome message
            query = query.filter(
                PowerDialerLead.dialer_status == 'new',
                PowerDialerLead.welcome_message_sent_at.is_(None)
            )

        if facility_name:
            query = query.filter(PowerDialerLead.facility_name == facility_name)

        leads = query.limit(limit or 100).all()

        if not leads:
            print("No leads found matching criteria")
            return 0, 0

        print(f"\n📱 SENDING WELCOME MESSAGES TO {len(leads)} LEADS\n")
        print(f"Business Hours: 10 AM - 6 PM Pacific")
        now_utc = datetime.now(ZoneInfo("UTC"))
        now_pacific = now_utc.astimezone(PACIFIC_TZ)
        print(f"Current Time: {now_pacific.strftime('%I:%M %p %Z')}")
        print(f"In Business Hours: {is_business_hours()}\n")
        print("=" * 70)

        success = 0
        failed = 0

        for lead in leads:
            if await send_message_to_lead(lead.id, marketing_db, app_db):
                success += 1
            else:
                failed += 1

        print("=" * 70)
        print(f"\n✅ Summary: {success} successful, {failed} failed\n")

        return success, failed
    finally:
        marketing_db.close()
        app_db.close()


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(
        description="Send welcome messages to leads via Mac Mini fleet"
    )
    parser.add_argument(
        "--lead-id",
        type=int,
        help="Send to specific lead ID"
    )
    parser.add_argument(
        "--lead-ids",
        type=str,
        help="Comma-separated lead IDs (e.g., 9707,9708,9709)"
    )
    parser.add_argument(
        "--facility",
        type=str,
        help="Send to all leads at specific facility"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Max number of leads to message (default: 100)"
    )
    parser.add_argument(
        "--all-new",
        action="store_true",
        help="Send to all new leads without welcome message"
    )

    args = parser.parse_args()

    # Determine what to send
    if args.lead_id:
        lead_ids = [args.lead_id]
    elif args.lead_ids:
        lead_ids = [int(x.strip()) for x in args.lead_ids.split(",")]
    elif args.facility:
        lead_ids = None
        facility = args.facility
    elif args.all_new:
        lead_ids = None
        facility = None
    else:
        parser.print_help()
        sys.exit(1)

    facility = args.facility if args.facility else None

    # Run async function
    success, failed = asyncio.run(
        send_messages_to_leads(
            lead_ids=lead_ids if args.lead_id or args.lead_ids else None,
            facility_name=facility,
            limit=args.limit
        )
    )

    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
