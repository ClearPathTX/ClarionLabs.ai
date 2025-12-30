#!/usr/bin/env python3
"""
Create test notifications for the demo user
"""
import sys
import os
from datetime import datetime, timedelta

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.sqlalchemy_models import User, Notification
from app.core.config import settings

def create_test_notifications():
    """Create test notifications for demo user"""

    # Create database engine
    engine = create_engine(settings.APP_DATABASE_URI, pool_pre_ping=True)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    try:
        # Find demo user
        demo_user = db.query(User).filter(User.email == "demo@test.com").first()

        if not demo_user:
            print("❌ Demo user not found. Please create a user with email demo@test.com first.")
            return False

        print(f"✅ Found demo user: {demo_user.email} (ID: {demo_user.id})")

        # Check existing notifications
        existing_count = db.query(Notification).filter(
            Notification.user_id == demo_user.id
        ).count()

        print(f"📊 Existing notifications: {existing_count}")

        # Create test notifications
        notifications_to_create = [
            {
                "title": "Campaign Cost Alert",
                "message": "Test Campaign exceeded $500 threshold (Current: $523.45)",
                "notification_type": "campaign_alert",
                "severity": "warning",
                "related_campaign_id": 23027192055,
                "extra_data": {
                    "alert_type": "cost",
                    "threshold": 500,
                    "current_value": 523.45,
                    "comparison": ">"
                }
            },
            {
                "title": "Welcome to ClearPath Analytics!",
                "message": "Account creation confirmation. Your account has been successfully created and you can now access all features.",
                "notification_type": "system",
                "severity": "info",
                "extra_data": {}
            },
            {
                "title": "High ROAS Detected",
                "message": "Great news! Your campaign 'Forward Recovery' achieved a ROAS of 4.2x, exceeding your target of 3.0x",
                "notification_type": "campaign_alert",
                "severity": "info",
                "related_campaign_id": 23027192055,
                "extra_data": {
                    "alert_type": "roas",
                    "threshold": 3.0,
                    "current_value": 4.2,
                    "comparison": ">"
                }
            },
            {
                "title": "Low Click-Through Rate",
                "message": "Campaign 'CPTS' CTR dropped below 2% (Current: 1.8%). Consider reviewing ad copy and targeting.",
                "notification_type": "campaign_alert",
                "severity": "warning",
                "related_campaign_id": 23027192055,
                "extra_data": {
                    "alert_type": "ctr",
                    "threshold": 2.0,
                    "current_value": 1.8,
                    "comparison": "<"
                }
            },
            {
                "title": "Weekly Digest Ready",
                "message": "Your weekly performance report is ready. View insights for campaigns running this week.",
                "notification_type": "digest",
                "severity": "info",
                "extra_data": {
                    "report_type": "weekly",
                    "date_range": "Oct 28 - Nov 3"
                }
            }
        ]

        created_count = 0
        for notif_data in notifications_to_create:
            # Create notification
            notification = Notification(
                user_id=demo_user.id,
                title=notif_data["title"],
                message=notif_data["message"],
                notification_type=notif_data["notification_type"],
                severity=notif_data["severity"],
                related_campaign_id=notif_data.get("related_campaign_id"),
                extra_data=notif_data["extra_data"],
                is_read=False,
                created_at=datetime.now() - timedelta(hours=created_count)
            )

            db.add(notification)
            created_count += 1
            print(f"✅ Created: {notif_data['title']}")

        db.commit()

        print(f"\n🎉 Successfully created {created_count} test notifications!")
        print(f"📧 User: {demo_user.email}")
        print(f"📊 Total notifications: {existing_count + created_count}")

        # Show unread count
        unread_count = db.query(Notification).filter(
            Notification.user_id == demo_user.id,
            Notification.is_read == False
        ).count()
        print(f"🔔 Unread notifications: {unread_count}")

        return True

    except Exception as e:
        print(f"❌ Error: {e}")
        db.rollback()
        return False
    finally:
        db.close()


if __name__ == "__main__":
    print("🚀 Creating test notifications for demo user...\n")
    success = create_test_notifications()
    sys.exit(0 if success else 1)
