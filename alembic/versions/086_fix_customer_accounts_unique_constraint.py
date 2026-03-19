"""Fix google_ads_customer_accounts unique constraint to be org-scoped.

The existing uq_customer_id constraint is on customer_id alone, which prevents
the same Google Ads customer from appearing under multiple organizations
(needed for the sentinel→SaaS retag pattern).

Replace with (organization_id, customer_id) so each org can have its own copy.

Revision ID: 086_fix_customer_accounts_unique_constraint
Revises: 085_add_campaign_id_to_conversion_actions
"""

from alembic import op


revision = "086_fix_customer_accounts_unique_constraint"
down_revision = "085_add_campaign_id_to_conversion_actions"
branch_labels = None
depends_on = None


def upgrade():
    # Drop the old single-column unique constraint
    op.drop_constraint("uq_customer_id", "google_ads_customer_accounts", type_="unique")

    # Create new org-scoped unique constraint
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
