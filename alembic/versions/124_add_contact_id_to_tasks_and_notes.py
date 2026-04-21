"""Add contact_id FK to tasks and crm_lead_notes tables.

Allows tasks and notes to be linked to nurture contacts,
not just active leads.

Revision ID: 124_contact_id_tasks_notes
Revises: 123_secondary_insurance
"""
from alembic import op
import sqlalchemy as sa

revision = '124_contact_id_tasks_notes'
down_revision = '123_secondary_insurance'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- tasks table ---
    op.add_column('tasks', sa.Column(
        'contact_id', sa.String(36), nullable=True,
    ))
    op.create_index('ix_tasks_contact_id', 'tasks', ['contact_id'])
    op.create_foreign_key(
        'fk_tasks_contact_id',
        'tasks', 'crm_contacts',
        ['contact_id'], ['id'],
        ondelete='CASCADE',
    )

    # --- crm_lead_notes table ---
    op.add_column('crm_lead_notes', sa.Column(
        'contact_id', sa.String(36), nullable=True,
    ))
    op.create_index('ix_crm_lead_notes_contact_id', 'crm_lead_notes', ['contact_id'])
    op.create_foreign_key(
        'fk_crm_lead_notes_contact_id',
        'crm_lead_notes', 'crm_contacts',
        ['contact_id'], ['id'],
        ondelete='CASCADE',
    )
    # Make lead_id nullable (notes can now belong to contacts instead)
    op.alter_column('crm_lead_notes', 'lead_id', nullable=True)


def downgrade() -> None:
    op.alter_column('crm_lead_notes', 'lead_id', nullable=False)
    op.drop_constraint('fk_crm_lead_notes_contact_id', 'crm_lead_notes', type_='foreignkey')
    op.drop_index('ix_crm_lead_notes_contact_id', 'crm_lead_notes')
    op.drop_column('crm_lead_notes', 'contact_id')
    op.drop_constraint('fk_tasks_contact_id', 'tasks', type_='foreignkey')
    op.drop_index('ix_tasks_contact_id', 'tasks')
    op.drop_column('tasks', 'contact_id')
