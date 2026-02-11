"""Add geographic routing fields to lead_messages table.

Revision ID: 031_add_geographic_routing
Revises: 031_merge_heads_and_add_security
Create Date: 2026-02-09

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = '031_add_geographic_routing'
down_revision = '031_merge_heads_and_add_security'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add geographic routing fields to lead_messages table"""
    conn = op.get_bind()
    inspector = inspect(conn)

    # Check if lead_messages table exists
    existing_tables = inspector.get_table_names()
    if 'lead_messages' not in existing_tables:
        return

    existing_columns = [c['name'] for c in inspector.get_columns('lead_messages')]

    if 'routing_type' not in existing_columns:
        op.add_column('lead_messages',
            sa.Column('routing_type', sa.String(50),
                      nullable=True,
                      comment='Routing strategy: geographic, round_robin, closest_distance, sendblue')
        )
    if 'routing_state' not in existing_columns:
        op.add_column('lead_messages',
            sa.Column('routing_state', sa.String(2),
                      nullable=True,
                      comment='State used for routing: CA, FL, NY, IL')
        )
    if 'routing_source' not in existing_columns:
        op.add_column('lead_messages',
            sa.Column('routing_source', sa.String(50),
                      nullable=True,
                      comment='Source of location detection: phone_number, address, form_responses')
        )
    if 'routing_distance_miles' not in existing_columns:
        op.add_column('lead_messages',
            sa.Column('routing_distance_miles', sa.Float,
                      nullable=True,
                      comment='Distance from lead to selected device in miles')
        )

    # Create indexes for analytics queries (idempotent)
    existing_indexes = [idx['name'] for idx in inspector.get_indexes('lead_messages')]
    if 'ix_lead_messages_routing_type' not in existing_indexes:
        op.create_index('ix_lead_messages_routing_type', 'lead_messages', ['routing_type'])
    if 'ix_lead_messages_routing_state' not in existing_indexes:
        op.create_index('ix_lead_messages_routing_state', 'lead_messages', ['routing_state'])


def downgrade() -> None:
    """Remove geographic routing fields from lead_messages table"""

    # Drop indexes
    op.drop_index('ix_lead_messages_routing_state', 'lead_messages')
    op.drop_index('ix_lead_messages_routing_type', 'lead_messages')

    # Drop columns
    op.drop_column('lead_messages', 'routing_distance_miles')
    op.drop_column('lead_messages', 'routing_source')
    op.drop_column('lead_messages', 'routing_state')
    op.drop_column('lead_messages', 'routing_type')
