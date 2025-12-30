"""
Run database migration to create conversations and messages tables
"""
import sys
from pathlib import Path
from sqlalchemy import text
from app.db.session import engine
from loguru import logger

def run_migration():
    """Execute the conversation tables migration"""
    migration_file = Path(__file__).parent / "migrations" / "001_create_conversations_tables.sql"

    if not migration_file.exists():
        logger.error(f"Migration file not found: {migration_file}")
        sys.exit(1)

    logger.info(f"Reading migration from: {migration_file}")
    with open(migration_file, 'r') as f:
        migration_sql = f.read()

    try:
        with engine.connect() as conn:
            logger.info("Connected to database, executing migration...")

            # Execute the migration
            conn.execute(text(migration_sql))
            conn.commit()

            logger.success("✅ Migration completed successfully!")
            logger.info("Created tables:")
            logger.info("  - conversations")
            logger.info("  - messages")

            # Verify tables were created
            result = conn.execute(text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name IN ('conversations', 'messages')
            """))

            tables = [row[0] for row in result]
            logger.info(f"Verified tables exist: {tables}")

            if len(tables) == 2:
                logger.success("🎉 All tables created successfully!")

                # Show table structures
                logger.info("\nTable structures:")

                # Conversations table
                conv_result = conn.execute(text("""
                    SELECT column_name, data_type, is_nullable
                    FROM information_schema.columns
                    WHERE table_name = 'conversations'
                    ORDER BY ordinal_position
                """))
                logger.info("\nconversations table:")
                for row in conv_result:
                    logger.info(f"  - {row[0]}: {row[1]} (nullable: {row[2]})")

                # Messages table
                msg_result = conn.execute(text("""
                    SELECT column_name, data_type, is_nullable
                    FROM information_schema.columns
                    WHERE table_name = 'messages'
                    ORDER BY ordinal_position
                """))
                logger.info("\nmessages table:")
                for row in msg_result:
                    logger.info(f"  - {row[0]}: {row[1]} (nullable: {row[2]})")

            else:
                logger.warning(f"⚠️  Only {len(tables)} of 2 tables found")

    except Exception as e:
        logger.error(f"❌ Migration failed: {e}")
        logger.error(f"Error details: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    logger.info("=" * 60)
    logger.info("Database Migration: Conversation History Tables")
    logger.info("=" * 60)
    logger.info("Target: AWS RDS PostgreSQL (clarion_postgres)")
    logger.info("Tables to create:")
    logger.info("  1. conversations - Stores conversation metadata")
    logger.info("  2. messages - Stores individual messages")
    logger.info("")
    run_migration()
    logger.info("=" * 60)
    logger.info("Migration complete! You can now use chat history features.")
    logger.info("=" * 60)
