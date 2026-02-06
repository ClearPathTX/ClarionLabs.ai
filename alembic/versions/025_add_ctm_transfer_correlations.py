"""Add ctm_transfer_correlations table for CTM call matching

Revision ID: 025_add_ctm_transfer_correlations
Revises: 024_add_lead_messages_table
Create Date: 2026-01-27

Creates ctm_transfer_correlations table to bridge Power Dialer transfers
with CTM inbound calls. When the dialer transfers a call to CTM, the caller ID
shows a Twilio number, not the lead's phone. A CTM Lambda queries our API to
match the incoming call to the correct lead using this table.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import inspect

revision = '025_add_ctm_transfer_correlations'
down_revision = '024_add_lead_messages_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = inspector.get_table_names()

    if 'ctm_transfer_correlations' not in existing_tables:
        op.create_table(
            'ctm_transfer_correlations',
            sa.Column('id', sa.Integer, primary_key=True, index=True),
            # Correlation key fields
            sa.Column('twilio_from_number', sa.String(20), nullable=False, index=True),
            sa.Column('ctm_tracking_number', sa.String(20), nullable=False, index=True),
            # Call identifiers
            sa.Column('call_sid', sa.String(50), nullable=False, unique=True, index=True),
            sa.Column('rep_call_sid', sa.String(50), nullable=True, index=True),
            # Lead information (denormalized for fast CTM Lambda response)
            sa.Column('lead_id', sa.Integer, nullable=False, index=True),
            sa.Column('lead_phone', sa.String(20), nullable=False),
            sa.Column('lead_name', sa.String(500), nullable=True),
            sa.Column('lead_state', sa.String(10), nullable=True),
            sa.Column('facility_name', sa.String(255), nullable=True),
            # Additional context
            sa.Column('form_responses', JSONB, nullable=True),
            sa.Column('campaign_name', sa.String(500), nullable=True),
            sa.Column('ad_name', sa.String(500), nullable=True),
            sa.Column('form_name', sa.String(500), nullable=True),
            # Rep info
            sa.Column('rep_id', sa.Integer, nullable=True),
            sa.Column('rep_name', sa.String(255), nullable=True),
            # Status tracking: pending -> claimed -> completed | expired | collision
            sa.Column('status', sa.String(20), server_default='pending', nullable=False, index=True),
            sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
            sa.Column('expired_at', sa.DateTime(timezone=True), nullable=True),
            # Timestamps
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
        )

        # Composite index for the lookup query (the hot path)
        op.create_index(
            'ix_ctm_correlation_lookup',
            'ctm_transfer_correlations',
            ['twilio_from_number', 'ctm_tracking_number', 'status', 'created_at']
        )
        # For cleanup/expiration queries
        op.create_index(
            'ix_ctm_correlation_status_created',
            'ctm_transfer_correlations',
            ['status', 'created_at']
        )


def downgrade() -> None:
    op.drop_index('ix_ctm_correlation_status_created', 'ctm_transfer_correlations')
    op.drop_index('ix_ctm_correlation_lookup', 'ctm_transfer_correlations')
    op.drop_table('ctm_transfer_correlations')
