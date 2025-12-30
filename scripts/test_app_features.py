#!/usr/bin/env python3
"""
Test all clearpath_app_db features:
1. Create campaign alerts
2. Add email addresses
3. Create notifications
4. Create conversations
"""

import sys
import os
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session
from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import (
    User, UserEmailPreference, CampaignAlert, Notification, Conversation, Message
)

def test_email_preferences():
    """Test adding email addresses to user_email_preferences"""
    print("\n" + "="*80)
    print("TEST 1: Email Preferences")
    print("="*80)

    db = AppSessionLocal()
    try:
        # Get first user
        user = db.query(User).first()
        if not user:
            print("❌ No users found in database")
            return False

        print(f"✅ Testing with user: {user.email}")

        # Check existing email preferences
        existing = db.query(UserEmailPreference).filter_by(user_id=user.id).all()
        print(f"   Existing email preferences: {len(existing)}")

        # Add a new email preference
        new_email = UserEmailPreference(
            user_id=user.id,
            email="notifications@clearpath.com",
            is_primary=False,
            is_verified=True,
            email_notifications_enabled=True,
            campaign_alerts_enabled=True,
            weekly_digest_enabled=True
        )

        db.add(new_email)
        db.commit()
        db.refresh(new_email)

        print(f"✅ Added email preference: {new_email.email}")
        print(f"   - Primary: {new_email.is_primary}")
        print(f"   - Verified: {new_email.is_verified}")
        print(f"   - Campaign alerts enabled: {new_email.campaign_alerts_enabled}")

        # Verify it was saved
        saved = db.query(UserEmailPreference).filter_by(id=new_email.id).first()
        if saved:
            print(f"✅ Email preference saved successfully (ID: {saved.id})")
            return True
        else:
            print("❌ Failed to save email preference")
            return False

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        db.close()


def test_campaign_alerts():
    """Test creating campaign alerts"""
    print("\n" + "="*80)
    print("TEST 2: Campaign Alerts")
    print("="*80)

    db = AppSessionLocal()
    try:
        # Get first user
        user = db.query(User).first()
        if not user:
            print("❌ No users found in database")
            return False

        print(f"✅ Testing with user: {user.email}")

        # Create alert: "Notify when cost > $500"
        alert = CampaignAlert(
            user_id=user.id,
            campaign_id=None,  # All campaigns
            campaign_name=None,
            alert_type="cost",
            threshold_value=500.0,
            comparison_operator=">",
            is_active=True,
            notification_method="both"
        )

        db.add(alert)
        db.commit()
        db.refresh(alert)

        print(f"✅ Created campaign alert:")
        print(f"   - Alert type: {alert.alert_type}")
        print(f"   - Condition: {alert.alert_type} {alert.comparison_operator} ${alert.threshold_value}")
        print(f"   - Notification method: {alert.notification_method}")
        print(f"   - Active: {alert.is_active}")

        # Create another alert: "Notify when conversions < 5"
        alert2 = CampaignAlert(
            user_id=user.id,
            campaign_id=12345,  # Specific campaign
            campaign_name="Test Campaign",
            alert_type="conversions",
            threshold_value=5.0,
            comparison_operator="<",
            is_active=True,
            notification_method="in_app"
        )

        db.add(alert2)
        db.commit()
        db.refresh(alert2)

        print(f"✅ Created second campaign alert:")
        print(f"   - Campaign: {alert2.campaign_name} (ID: {alert2.campaign_id})")
        print(f"   - Condition: {alert2.alert_type} {alert2.comparison_operator} {alert2.threshold_value}")

        # Count total alerts
        total = db.query(CampaignAlert).filter_by(user_id=user.id).count()
        print(f"✅ Total alerts for user: {total}")

        return True

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        db.close()


def test_notifications():
    """Test creating notifications"""
    print("\n" + "="*80)
    print("TEST 3: Notifications")
    print("="*80)

    db = AppSessionLocal()
    try:
        # Get first user and alert
        user = db.query(User).first()
        alert = db.query(CampaignAlert).first()

        if not user:
            print("❌ No users found in database")
            return False

        print(f"✅ Testing with user: {user.email}")

        # Create notification
        notification = Notification(
            user_id=user.id,
            title="Campaign Cost Alert",
            message="Campaign 'Test Campaign' has exceeded the cost threshold of $500. Current cost: $523.45",
            notification_type="campaign_alert",
            severity="warning",
            is_read=False,
            related_campaign_id=12345,
            related_alert_id=alert.id if alert else None,
            extra_data={
                "campaign_name": "Test Campaign",
                "metric": "cost",
                "threshold": 500.0,
                "actual_value": 523.45,
                "difference": 23.45
            }
        )

        db.add(notification)
        db.commit()
        db.refresh(notification)

        print(f"✅ Created notification:")
        print(f"   - Title: {notification.title}")
        print(f"   - Type: {notification.notification_type}")
        print(f"   - Severity: {notification.severity}")
        print(f"   - Is read: {notification.is_read}")
        print(f"   - Extra data: {notification.extra_data}")

        # Create info notification
        notification2 = Notification(
            user_id=user.id,
            title="Welcome to ClearPath",
            message="Your account has been successfully created!",
            notification_type="system",
            severity="info",
            is_read=False,
            extra_data={"welcome": True}
        )

        db.add(notification2)
        db.commit()

        print(f"✅ Created second notification (system message)")

        # Get unread count
        unread = db.query(Notification).filter_by(user_id=user.id, is_read=False).count()
        total = db.query(Notification).filter_by(user_id=user.id).count()

        print(f"✅ Notification stats:")
        print(f"   - Total: {total}")
        print(f"   - Unread: {unread}")

        return True

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        db.close()


def test_conversations():
    """Test creating conversations and messages"""
    print("\n" + "="*80)
    print("TEST 4: Conversations")
    print("="*80)

    db = AppSessionLocal()
    try:
        # Get first user
        user = db.query(User).first()
        if not user:
            print("❌ No users found in database")
            return False

        print(f"✅ Testing with user: {user.email}")

        # Create conversation
        conversation = Conversation(
            title="How did my campaigns perform last week?",
            user_id=user.id,
            is_pinned=False,
            is_archived=False,
            tags=["campaign-analysis", "weekly-report"]
        )

        db.add(conversation)
        db.commit()
        db.refresh(conversation)

        print(f"✅ Created conversation:")
        print(f"   - Title: {conversation.title}")
        print(f"   - User ID: {conversation.user_id}")
        print(f"   - Tags: {conversation.tags}")

        # Add messages to conversation
        message1 = Message(
            conversation_id=conversation.id,
            role="user",
            content="How did my campaigns perform last week?",
            error=False
        )

        message2 = Message(
            conversation_id=conversation.id,
            role="assistant",
            content="Based on your campaign data from last week, here's the summary: Your campaigns generated 1,234 clicks with a total cost of $456.78. The average CTR was 3.2% and you had 45 conversions.",
            data_summary={
                "total_clicks": 1234,
                "total_cost": 456.78,
                "average_ctr": 3.2,
                "total_conversions": 45,
                "campaigns_analyzed": 5
            },
            error=False
        )

        db.add_all([message1, message2])
        db.commit()

        print(f"✅ Added messages to conversation:")
        print(f"   - User message: {message1.content[:50]}...")
        print(f"   - Assistant message: {message2.content[:50]}...")
        print(f"   - Data summary included: {bool(message2.data_summary)}")

        # Create pinned conversation
        conversation2 = Conversation(
            title="Important: Q4 Campaign Strategy",
            user_id=user.id,
            is_pinned=True,
            is_archived=False,
            tags=["strategy", "important"]
        )

        db.add(conversation2)
        db.commit()

        print(f"✅ Created second conversation (pinned)")

        # Get conversation stats
        total = db.query(Conversation).filter_by(user_id=user.id).count()
        pinned = db.query(Conversation).filter_by(user_id=user.id, is_pinned=True).count()
        message_count = db.query(Message).join(Conversation).filter(Conversation.user_id == user.id).count()

        print(f"✅ Conversation stats:")
        print(f"   - Total conversations: {total}")
        print(f"   - Pinned: {pinned}")
        print(f"   - Total messages: {message_count}")

        return True

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        db.close()


def main():
    """Run all tests"""
    print("\n" + "="*80)
    print("Testing ClearPath Application Features")
    print("Database: clearpath_app_db")
    print("="*80)

    results = {
        "Email Preferences": test_email_preferences(),
        "Campaign Alerts": test_campaign_alerts(),
        "Notifications": test_notifications(),
        "Conversations": test_conversations()
    }

    print("\n" + "="*80)
    print("TEST RESULTS SUMMARY")
    print("="*80)

    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test_name:30s} {status}")

    all_passed = all(results.values())

    print("\n" + "="*80)
    if all_passed:
        print("🎉 ALL TESTS PASSED!")
        print("Your clearpath_app_db is fully functional and ready to use!")
    else:
        print("⚠️  Some tests failed. Check the errors above.")
    print("="*80 + "\n")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
