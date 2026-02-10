"""Consolidate app and marketing databases into single database

Revision ID: 032_consolidate_databases
Revises: 031_merge_heads_and_add_security
Create Date: 2026-02-09

Merges clearpath_app_db tables into clarion_postgres (the surviving database).
Uses Base.metadata.create_all(checkfirst=True) to create only tables that don't
already exist — marketing tables are skipped since they're already here.

This migration is idempotent: safe to run multiple times.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '032_consolidate_databases'
down_revision = '031_merge_heads_and_add_security'
branch_labels = None
depends_on = None

# Tables that were previously in clearpath_app_db and need to exist in clarion_postgres.
# These are the tables that may need to be created if they don't already exist.
APP_DB_TABLES = [
    'users',
    'revoked_tokens',
    'facility_services',
    'conversations',
    'messages',
    'llm_token_usage',
    'user_email_preferences',
    'campaign_alerts',
    'notifications',
    'direct_messages',
    'conversation_shares',
    'chat_rooms',
    'chat_room_members',
    'chat_room_messages',
    'tasks',
    'task_tags',
    'facilities',
    'facility_reps',
    'facility_rep_assignments',
    'rep_dialer_sessions',
    'rep_active_calls',
    'mac_mini_devices',
    'mac_mini_health_log',
    'dialer_call_attempts',
    'rep_session_events',
    'rep_daily_stats',
    'saas_users',
    'saas_oauth_connections',
    'saas_refresh_tokens',
    'saas_billing_events',
    'user_activities',
    'security_events',
    'manual_actions',
    'recommendation_feedback',
]


def upgrade() -> None:
    """Create all app-DB tables in the consolidated database.

    Uses Base.metadata.create_all() which checks for table existence
    before creating — marketing tables already present are skipped.
    """
    # Import Base to get all registered model metadata
    from app.db.session import Base

    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Create all tables that don't exist yet
    # checkfirst=True means it skips tables that already exist
    Base.metadata.create_all(bind=bind, checkfirst=True)

    # Log what was created
    new_inspector = inspect(bind)
    new_tables = set(new_inspector.get_table_names())
    created = new_tables - existing_tables
    if created:
        print(f"  Created {len(created)} new tables: {sorted(created)}")
    else:
        print("  All tables already exist — nothing to create")


def downgrade() -> None:
    """Drop only the app-DB tables that were created during consolidation.

    Does NOT drop marketing tables that were already in clarion_postgres.
    """
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Drop in reverse dependency order (children before parents)
    # Only drop tables that were part of the app DB
    drop_order = [
        # Children first (have FKs to other app tables)
        'security_events',
        'user_activities',
        'saas_billing_events',
        'saas_refresh_tokens',
        'saas_oauth_connections',
        'saas_users',
        'rep_daily_stats',
        'rep_session_events',
        'dialer_call_attempts',
        'mac_mini_health_log',
        'mac_mini_devices',
        'rep_active_calls',
        'rep_dialer_sessions',
        'facility_rep_assignments',
        'facility_reps',
        'facilities',
        'task_tags',
        'tasks',
        'chat_room_messages',
        'chat_room_members',
        'chat_rooms',
        'conversation_shares',
        'direct_messages',
        'notifications',
        'campaign_alerts',
        'user_email_preferences',
        'llm_token_usage',
        'messages',
        'conversations',
        'recommendation_feedback',
        'manual_actions',
        'facility_services',
        'revoked_tokens',
        'users',
    ]

    for table in drop_order:
        if table in existing_tables:
            op.drop_table(table)
