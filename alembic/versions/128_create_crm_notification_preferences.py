"""Create crm_notification_prefs table for per-user CRM event notification preferences.

Revision ID: 128_crm_notif_prefs
Revises: 127_pg_trgm_dedup
"""
from alembic import op
import sqlalchemy as sa

revision = '128_crm_notif_prefs'
down_revision = '127_pg_trgm_dedup'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'crm_notification_prefs',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('user_id', sa.Integer, sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_type', sa.String(50), nullable=False),
        # event_type values: lead_assigned, status_changed, task_due, task_overdue,
        #                     no_activity, lead_created, note_added
        sa.Column('in_app_enabled', sa.Boolean, nullable=False, server_default='true'),
        sa.Column('email_enabled', sa.Boolean, nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('user_id', 'event_type', name='uq_crm_notif_pref_user_event'),
    )
    op.create_index('ix_crm_notif_prefs_user', 'crm_notification_prefs', ['user_id'])
    op.create_index('ix_crm_notif_prefs_org', 'crm_notification_prefs', ['organization_id'])


def downgrade() -> None:
    op.drop_index('ix_crm_notif_prefs_org', 'crm_notification_prefs')
    op.drop_index('ix_crm_notif_prefs_user', 'crm_notification_prefs')
    op.drop_table('crm_notification_prefs')
