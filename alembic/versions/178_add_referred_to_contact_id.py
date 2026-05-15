"""Add referred_to_contact_id FK to crm_enhancement for Refer Out workflow.

Revision ID: 178_add_referred_to_contact_id
Revises: 177_add_admitted_at_column

Links a referred-out lead to the CRMContact representing the receiving
referral source. Set by the /leads/{id}/refer-out endpoint when an account
with account_type='referral_source' matching the referral_org name is found.

Nullable — leaves room for the historical case where the org name was free-text
and no matching account/contact exists.
"""

from alembic import op
import sqlalchemy as sa


revision = "178_add_referred_to_contact_id"
down_revision = "177_add_admitted_at_column"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()

    result = conn.execute(sa.text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'crm_enhancement' AND column_name = 'referred_to_contact_id'"
    ))
    if result.fetchone() is None:
        op.add_column(
            'crm_enhancement',
            sa.Column('referred_to_contact_id', sa.String(36), nullable=True),
        )

        # FK with ON DELETE SET NULL so contact deletion doesn't cascade-break leads
        op.create_foreign_key(
            'fk_crm_enhancement_referred_to_contact',
            'crm_enhancement',
            'crm_contacts',
            ['referred_to_contact_id'],
            ['id'],
            ondelete='SET NULL',
        )

        op.create_index(
            'ix_crm_enhancement_referred_to_contact',
            'crm_enhancement',
            ['referred_to_contact_id'],
            postgresql_where=sa.text("referred_to_contact_id IS NOT NULL"),
        )


def downgrade():
    op.drop_index('ix_crm_enhancement_referred_to_contact', table_name='crm_enhancement')
    op.drop_constraint('fk_crm_enhancement_referred_to_contact', 'crm_enhancement', type_='foreignkey')
    op.drop_column('crm_enhancement', 'referred_to_contact_id')
