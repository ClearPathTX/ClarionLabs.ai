"""Add lead_id column to tasks table for CRM task integration

Revision ID: 110_add_lead_id_to_tasks
Revises: 109_crm_lead_notes
Create Date: 2026-04-09
"""
from alembic import op
import sqlalchemy as sa

revision = '110_add_lead_id_to_tasks'
down_revision = '109_crm_lead_notes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add lead_id column to tasks table (nullable FK to crm_enhancement)
    op.add_column('tasks', sa.Column('lead_id', sa.Integer(), nullable=True))

    # Add foreign key constraint
    op.create_foreign_key(
        'fk_tasks_lead_id',
        'tasks', 'crm_enhancement',
        ['lead_id'], ['id'],
        ondelete='CASCADE'
    )

    # Add composite index for lead-scoped task queries
    op.create_index('ix_task_lead_id', 'tasks', ['lead_id', 'status', 'is_deleted'])


def downgrade() -> None:
    op.drop_index('ix_task_lead_id', table_name='tasks')
    op.drop_constraint('fk_tasks_lead_id', 'tasks', type_='foreignkey')
    op.drop_column('tasks', 'lead_id')
