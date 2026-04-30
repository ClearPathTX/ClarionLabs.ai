"""Add email_delivery_events and email_suppressions tables for SES bounce/complaint feedback.

Revision ID: 151_email_bounce_handling
Revises: 150_crm_pre_screen_records
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '151_email_bounce_handling'
down_revision = '150_crm_pre_screen_records'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'email_delivery_events' not in existing_tables:
        op.create_table(
            'email_delivery_events',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('sns_message_id', sa.String(128), nullable=False),
            sa.Column('event_type', sa.String(32), nullable=False),
            sa.Column('bounce_type', sa.String(32), nullable=True),
            sa.Column('bounce_subtype', sa.String(64), nullable=True),
            sa.Column('complaint_feedback_type', sa.String(64), nullable=True),
            sa.Column('recipient_email', sa.String(320), nullable=False),
            sa.Column('original_message_id', sa.String(128), nullable=True),
            sa.Column('payload', JSONB, nullable=False),
            sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index(
            'ix_email_delivery_events_sns_message_id',
            'email_delivery_events',
            ['sns_message_id'],
            unique=True,
        )
        op.create_index(
            'ix_email_delivery_events_recipient_email',
            'email_delivery_events',
            ['recipient_email'],
        )

    if 'email_suppressions' not in existing_tables:
        op.create_table(
            'email_suppressions',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('email', sa.String(320), nullable=False),
            sa.Column('reason', sa.String(32), nullable=False),
            sa.Column('source_event_id', sa.String(36), nullable=True),
            sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index(
            'ix_email_suppressions_email',
            'email_suppressions',
            ['email'],
            unique=True,
        )


def downgrade():
    op.drop_index('ix_email_suppressions_email', table_name='email_suppressions')
    op.drop_table('email_suppressions')
    op.drop_index('ix_email_delivery_events_recipient_email', table_name='email_delivery_events')
    op.drop_index('ix_email_delivery_events_sns_message_id', table_name='email_delivery_events')
    op.drop_table('email_delivery_events')
