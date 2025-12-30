#!/usr/bin/env python3
"""
Data Migration Script: clarion_postgres → clearpath_app_db

Migrates application data from the marketing database to the new app database:
- users table
- conversations table
- messages table
- user_email_preferences table (if exists)
- campaign_alerts table (if exists)
- notifications table (if exists)

Usage:
    python scripts/migrate_app_data.py

Prerequisites:
    1. clearpath_app_db database must be created
    2. Schema must be created (run migrations/create_clearpath_app_db.sql)
    3. Update .env with APP_DB_* connection details
"""

import os
import sys
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def get_connection_strings():
    """Get database connection strings from environment variables"""
    # Source database (clarion_postgres - marketing data)
    source_host = os.getenv("POSTGRES_SERVER", "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com")
    source_user = os.getenv("POSTGRES_USER", "postgres")
    source_pass = os.getenv("POSTGRES_PASSWORD")
    source_db = os.getenv("POSTGRES_DB", "clarion_postgres")
    source_port = os.getenv("POSTGRES_PORT", "5432")

    # Target database (clearpath_app_db - application data)
    target_host = os.getenv("APP_DB_SERVER", source_host)  # Default to same server
    target_user = os.getenv("APP_DB_USER", source_user)
    target_pass = os.getenv("APP_DB_PASSWORD", source_pass)
    target_db = os.getenv("APP_DB_NAME", "clearpath_app_db")
    target_port = os.getenv("APP_DB_PORT", "5432")

    source_uri = f"postgresql://{source_user}:{source_pass}@{source_host}:{source_port}/{source_db}?sslmode=require"
    target_uri = f"postgresql://{target_user}:{target_pass}@{target_host}:{target_port}/{target_db}?sslmode=require"

    return source_uri, target_uri


def check_table_exists(engine, table_name):
    """Check if a table exists in the database"""
    inspector = inspect(engine)
    return table_name in inspector.get_table_names()


def migrate_users(source_session, target_session):
    """Migrate users table"""
    print("\n📋 Migrating users table...")

    # Check if source table exists
    if not check_table_exists(source_session.bind, "users"):
        print("   ⚠️  users table does not exist in source database. Skipping.")
        return 0

    # Get count
    result = source_session.execute(text("SELECT COUNT(*) FROM users"))
    count = result.scalar()

    if count == 0:
        print("   ℹ️  No users to migrate.")
        return 0

    print(f"   Found {count} users in source database")

    # Fetch all users
    result = source_session.execute(text("""
        SELECT id, email, hashed_password, full_name, is_active, is_superuser,
               created_at, updated_at, last_login
        FROM users
        ORDER BY id
    """))

    users = result.fetchall()
    migrated = 0
    skipped = 0

    for user in users:
        try:
            # Check if user already exists in target
            exists = target_session.execute(
                text("SELECT id FROM users WHERE email = :email"),
                {"email": user.email}
            ).fetchone()

            if exists:
                print(f"   ⏭️  Skipping {user.email} (already exists)")
                skipped += 1
                continue

            # Insert user (without role for now - will be set to default 'client')
            target_session.execute(text("""
                INSERT INTO users (id, email, hashed_password, full_name, is_active, is_superuser,
                                   created_at, updated_at, last_login)
                VALUES (:id, :email, :hashed_password, :full_name, :is_active, :is_superuser,
                        :created_at, :updated_at, :last_login)
            """), {
                "id": user.id,
                "email": user.email,
                "hashed_password": user.hashed_password,
                "full_name": user.full_name,
                "is_active": user.is_active,
                "is_superuser": user.is_superuser,
                "created_at": user.created_at,
                "updated_at": user.updated_at,
                "last_login": user.last_login
            })

            migrated += 1
            print(f"   ✅ Migrated user: {user.email}")

        except Exception as e:
            print(f"   ❌ Error migrating user {user.email}: {e}")
            continue

    # Update sequence
    target_session.execute(text("SELECT setval('users_id_seq', (SELECT MAX(id) FROM users))"))
    target_session.commit()

    print(f"\n   ✅ Migrated {migrated} users, skipped {skipped}")
    return migrated


def migrate_conversations(source_session, target_session):
    """Migrate conversations table"""
    print("\n📋 Migrating conversations table...")

    if not check_table_exists(source_session.bind, "conversations"):
        print("   ⚠️  conversations table does not exist in source database. Skipping.")
        return 0

    result = source_session.execute(text("SELECT COUNT(*) FROM conversations"))
    count = result.scalar()

    if count == 0:
        print("   ℹ️  No conversations to migrate.")
        return 0

    print(f"   Found {count} conversations in source database")

    result = source_session.execute(text("""
        SELECT id, title, user_id, is_pinned, is_archived, tags, created_at, updated_at
        FROM conversations
        ORDER BY id
    """))

    conversations = result.fetchall()
    migrated = 0
    skipped = 0

    for conv in conversations:
        try:
            # Check if already exists
            exists = target_session.execute(
                text("SELECT id FROM conversations WHERE id = :id"),
                {"id": conv.id}
            ).fetchone()

            if exists:
                skipped += 1
                continue

            # Insert conversation
            target_session.execute(text("""
                INSERT INTO conversations (id, title, user_id, is_pinned, is_archived, tags,
                                           created_at, updated_at)
                VALUES (:id, :title, :user_id, :is_pinned, :is_archived, :tags::jsonb,
                        :created_at, :updated_at)
            """), {
                "id": conv.id,
                "title": conv.title,
                "user_id": conv.user_id,
                "is_pinned": conv.is_pinned,
                "is_archived": conv.is_archived,
                "tags": str(conv.tags) if conv.tags else "[]",
                "created_at": conv.created_at,
                "updated_at": conv.updated_at
            })

            migrated += 1

        except Exception as e:
            print(f"   ❌ Error migrating conversation {conv.id}: {e}")
            continue

    # Update sequence
    target_session.execute(text("SELECT setval('conversations_id_seq', (SELECT MAX(id) FROM conversations))"))
    target_session.commit()

    print(f"   ✅ Migrated {migrated} conversations, skipped {skipped}")
    return migrated


def migrate_messages(source_session, target_session):
    """Migrate messages table"""
    print("\n📋 Migrating messages table...")

    if not check_table_exists(source_session.bind, "messages"):
        print("   ⚠️  messages table does not exist in source database. Skipping.")
        return 0

    result = source_session.execute(text("SELECT COUNT(*) FROM messages"))
    count = result.scalar()

    if count == 0:
        print("   ℹ️  No messages to migrate.")
        return 0

    print(f"   Found {count} messages in source database")

    # Migrate in batches
    batch_size = 1000
    offset = 0
    total_migrated = 0
    total_skipped = 0

    while True:
        result = source_session.execute(text("""
            SELECT id, conversation_id, role, content, data_summary, error, created_at
            FROM messages
            ORDER BY id
            LIMIT :limit OFFSET :offset
        """), {"limit": batch_size, "offset": offset})

        messages = result.fetchall()

        if not messages:
            break

        migrated = 0
        skipped = 0

        for msg in messages:
            try:
                # Check if already exists
                exists = target_session.execute(
                    text("SELECT id FROM messages WHERE id = :id"),
                    {"id": msg.id}
                ).fetchone()

                if exists:
                    skipped += 1
                    continue

                # Insert message
                target_session.execute(text("""
                    INSERT INTO messages (id, conversation_id, role, content, data_summary, error, created_at)
                    VALUES (:id, :conversation_id, :role, :content, :data_summary::jsonb, :error, :created_at)
                """), {
                    "id": msg.id,
                    "conversation_id": msg.conversation_id,
                    "role": msg.role,
                    "content": msg.content,
                    "data_summary": str(msg.data_summary) if msg.data_summary else None,
                    "error": msg.error,
                    "created_at": msg.created_at
                })

                migrated += 1

            except Exception as e:
                print(f"   ❌ Error migrating message {msg.id}: {e}")
                continue

        target_session.commit()
        total_migrated += migrated
        total_skipped += skipped
        offset += batch_size

        print(f"   Progress: {total_migrated + total_skipped}/{count} messages processed...")

    # Update sequence
    target_session.execute(text("SELECT setval('messages_id_seq', (SELECT MAX(id) FROM messages))"))
    target_session.commit()

    print(f"   ✅ Migrated {total_migrated} messages, skipped {total_skipped}")
    return total_migrated


def migrate_optional_tables(source_session, target_session):
    """Migrate optional tables (email preferences, alerts, notifications)"""
    tables = [
        "user_email_preferences",
        "campaign_alerts",
        "notifications"
    ]

    total_migrated = 0

    for table in tables:
        print(f"\n📋 Migrating {table} table...")

        if not check_table_exists(source_session.bind, table):
            print(f"   ⚠️  {table} table does not exist in source database. Skipping.")
            continue

        result = source_session.execute(text(f"SELECT COUNT(*) FROM {table}"))
        count = result.scalar()

        if count == 0:
            print(f"   ℹ️  No records in {table} to migrate.")
            continue

        print(f"   Found {count} records in source database")

        try:
            # Get column names
            result = source_session.execute(text(f"SELECT * FROM {table} LIMIT 0"))
            columns = result.keys()
            columns_str = ", ".join(columns)
            placeholders = ", ".join([f":{col}" for col in columns])

            # Fetch all records
            result = source_session.execute(text(f"SELECT {columns_str} FROM {table}"))
            records = result.fetchall()

            migrated = 0
            for record in records:
                try:
                    record_dict = dict(zip(columns, record))

                    # Check if exists
                    exists = target_session.execute(
                        text(f"SELECT id FROM {table} WHERE id = :id"),
                        {"id": record_dict['id']}
                    ).fetchone()

                    if exists:
                        continue

                    # Insert record
                    target_session.execute(
                        text(f"INSERT INTO {table} ({columns_str}) VALUES ({placeholders})"),
                        record_dict
                    )
                    migrated += 1

                except Exception as e:
                    print(f"   ❌ Error migrating record: {e}")
                    continue

            # Update sequence
            target_session.execute(text(f"SELECT setval('{table}_id_seq', (SELECT MAX(id) FROM {table}))"))
            target_session.commit()

            print(f"   ✅ Migrated {migrated} records from {table}")
            total_migrated += migrated

        except Exception as e:
            print(f"   ❌ Error migrating {table}: {e}")

    return total_migrated


def main():
    """Main migration function"""
    print("=" * 80)
    print("ClearPath Data Migration: clarion_postgres → clearpath_app_db")
    print("=" * 80)

    # Get connection strings
    try:
        source_uri, target_uri = get_connection_strings()
        print(f"\n📡 Source: {source_uri.split('@')[1].split('?')[0]}")
        print(f"📡 Target: {target_uri.split('@')[1].split('?')[0]}")
    except Exception as e:
        print(f"\n❌ Error getting connection strings: {e}")
        print("\nPlease ensure the following environment variables are set:")
        print("  - POSTGRES_SERVER, POSTGRES_USER, POSTGRES_PASSWORD (source)")
        print("  - APP_DB_SERVER, APP_DB_USER, APP_DB_PASSWORD (target)")
        sys.exit(1)

    # Create database connections
    try:
        print("\n🔌 Connecting to databases...")
        source_engine = create_engine(source_uri)
        target_engine = create_engine(target_uri)

        SourceSession = sessionmaker(bind=source_engine)
        TargetSession = sessionmaker(bind=target_engine)

        source_session = SourceSession()
        target_session = TargetSession()

        print("   ✅ Connected successfully")

    except Exception as e:
        print(f"\n❌ Error connecting to databases: {e}")
        sys.exit(1)

    # Test connections
    try:
        source_session.execute(text("SELECT 1"))
        target_session.execute(text("SELECT 1"))
    except Exception as e:
        print(f"\n❌ Error testing connections: {e}")
        sys.exit(1)

    # Run migrations
    try:
        start_time = datetime.now()

        users_count = migrate_users(source_session, target_session)
        conversations_count = migrate_conversations(source_session, target_session)
        messages_count = migrate_messages(source_session, target_session)
        optional_count = migrate_optional_tables(source_session, target_session)

        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()

        print("\n" + "=" * 80)
        print("✅ Migration completed successfully!")
        print("=" * 80)
        print(f"\nSummary:")
        print(f"  - Users:        {users_count:,}")
        print(f"  - Conversations: {conversations_count:,}")
        print(f"  - Messages:     {messages_count:,}")
        print(f"  - Other records: {optional_count:,}")
        print(f"\n  Total time:    {duration:.2f} seconds")
        print("\n" + "=" * 80)

    except Exception as e:
        print(f"\n❌ Migration failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    finally:
        source_session.close()
        target_session.close()
        source_engine.dispose()
        target_engine.dispose()


if __name__ == "__main__":
    main()
