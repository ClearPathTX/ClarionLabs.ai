"""Fix google_ads_customer_accounts unique constraint to be org-scoped.

The existing uq_customer_id constraint is on customer_id alone, which prevents
the same Google Ads customer from appearing under multiple organizations
(needed for the sentinel→SaaS retag pattern).

Replace with (organization_id, customer_id) so each org can have its own copy.

Revision ID: 086_fix_customer_accounts_unique_constraint
Revises: 085_add_campaign_id_to_conversion_actions
"""

from alembic import op
import sqlalchemy as sa


revision = "086_fix_customer_accounts_unique_constraint"
down_revision = "085_add_campaign_id_to_conversion_actions"
branch_labels = None
depends_on = None


def _constraint_exists(connection, constraint_name):
    result = connection.execute(sa.text(
        "SELECT 1 FROM information_schema.table_constraints "
        "WHERE constraint_name = :name"
    ), {"name": constraint_name})
    return result.fetchone() is not None


def upgrade():
    conn = op.get_bind()

    # Drop the old single-column unique constraint
    if _constraint_exists(conn, "uq_customer_id"):
        op.drop_constraint("uq_customer_id", "google_ads_customer_accounts", type_="unique")

    # Create new org-scoped unique constraint
    if not _constraint_exists(conn, "uq_gads_cust_acct_org_customer"):
        op.create_unique_constraint(
            "uq_gads_cust_acct_org_customer",
            "google_ads_customer_accounts",
            ["organization_id", "customer_id"],
        )


def downgrade():
    op.drop_constraint(
        "uq_gads_cust_acct_org_customer",
        "google_ads_customer_accounts",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_customer_id",
        "google_ads_customer_accounts",
        ["customer_id"],
    )
