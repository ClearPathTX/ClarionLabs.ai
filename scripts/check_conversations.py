"""
Check if conversations and messages are being saved for a user
"""
import sys
from pathlib import Path

# Add parent directory to path so we can import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db.session import AppSessionLocal
from app.models.sqlalchemy_models import User, Conversation, Message

def check_user_conversations(email: str):
    """Check conversations for a specific user"""
    db = AppSessionLocal()

    try:
        # Find user
        user = db.query(User).filter(User.email == email).first()

        if not user:
            print(f"❌ User not found: {email}")
            return

        # Get conversations
        conversations = db.query(Conversation).filter(
            Conversation.user_id == user.id
        ).order_by(Conversation.updated_at.desc()).all()

        print("=" * 80)
        print(f"User: {user.full_name} ({user.email})")
        print(f"User ID: {user.id}")
        print(f"Total Conversations: {len(conversations)}")
        print("=" * 80)

        if not conversations:
            print("\n❌ No conversations found!")
            print("   Chat history is NOT being saved to the database.")
            return

        for conv in conversations:
            # Get messages for this conversation
            messages = db.query(Message).filter(
                Message.conversation_id == conv.id
            ).order_by(Message.created_at).all()

            print(f"\n📝 Conversation ID: {conv.id}")
            print(f"   Title: {conv.title or 'Untitled'}")
            print(f"   Created: {conv.created_at}")
            print(f"   Updated: {conv.updated_at}")
            print(f"   Messages: {len(messages)}")
            print(f"   Pinned: {conv.is_pinned}")
            print(f"   Archived: {conv.is_archived}")

            if messages:
                print(f"\n   Recent messages:")
                for msg in messages[:5]:  # Show first 5 messages
                    role_emoji = "👤" if msg.role == "user" else "🤖"
                    content_preview = msg.content[:60] + "..." if len(msg.content) > 60 else msg.content
                    print(f"   {role_emoji} [{msg.role}]: {content_preview}")
            print("-" * 80)

        print(f"\n✅ Chat history IS being saved! Found {len(conversations)} conversation(s).")

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python check_conversations.py <email>")
        print("Example: python check_conversations.py benjamin@clearpathtx.com")
        sys.exit(1)

    email = sys.argv[1]
    check_user_conversations(email)
