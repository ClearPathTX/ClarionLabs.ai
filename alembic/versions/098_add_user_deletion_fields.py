"""Add GDPR/CCPA deletion fields to users table

Revision ID: 098_add_user_deletion_fields
Revises: 097_revert_power_dialer_facility_jsonb
Create Date: 2026-03-19
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = '098_add_user_deletion_fields'
down_revision = '097_revert_power_dialer_facility_jsonb'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_columns = [c['name'] for c in inspector.get_columns('users')]

    if 'deletion_requested_at' not in existing_columns:
        op.add_column('users', sa.Column('deletion_requested_at', sa.DateTime(), nullable=True))

    if 'deletion_scheduled_for' not in existing_columns:
        op.add_column('users', sa.Column('deletion_scheduled_for', sa.DateTime(), nullable=True))
        op.create_index('ix_users_deletion_scheduled_for', 'users', ['deletion_scheduled_for'])

    if 'deletion_status' not in existing_columns:
        op.add_column('users', sa.Column('deletion_status', sa.String(20), nullable=True))


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_columns = [c['name'] for c in inspector.get_columns('users')]

    if 'deletion_status' in existing_columns:
        op.drop_column('users', 'deletion_status')

    if 'deletion_scheduled_for' in existing_columns:
        op.drop_index('ix_users_deletion_scheduled_for', table_name='users')
        op.drop_column('users', 'deletion_scheduled_for')

    if 'deletion_requested_at' in existing_columns:
        op.drop_column('users', 'deletion_requested_at')
