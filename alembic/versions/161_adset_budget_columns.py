"""Add daily_budget and lifetime_budget columns to meta_ads_ad_sets.

Mirrors the existing campaign-level budget columns on meta_ads_campaigns.
ABO (Ad-set Budget Optimization, Meta's default) keeps the budget on the
ad set rather than the campaign — so the dashboard's pacing donut, Top
Campaigns pacing column, and Account Health pacing sub-score all read 0%
for ABO orgs (Flagler, Peak Path) until these columns exist + the Pipeline
backfills them.

Migration is idempotent: skips column creation if the columns already
exist (Pipeline-side migration may have run first).

Pairs with ClickUp 86e17zmb2 — Pipeline-side schema/sync work lives in the
Meta-ads-pipeline repo; this migration just guarantees the columns exist
on the ClarionLabs.ai-managed schema so the ORM and the pacing query
won't crash when the Pipeline starts writing.

Revision ID: 161_adset_budget_columns
Revises: 160_meta_form_created_time
"""

from alembic import op
import sqlalchemy as sa

revision = '161_adset_budget_columns'
down_revision = '160_meta_form_created_time'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('meta_ads_ad_sets')}

    # Meta stores budgets in cents; BigInteger matches the Campaign columns.
    if 'daily_budget' not in existing_cols:
        op.add_column(
            'meta_ads_ad_sets',
            sa.Column('daily_budget', sa.BigInteger, nullable=True),
        )
    if 'lifetime_budget' not in existing_cols:
        op.add_column(
            'meta_ads_ad_sets',
            sa.Column('lifetime_budget', sa.BigInteger, nullable=True),
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c['name'] for c in inspector.get_columns('meta_ads_ad_sets')}

    if 'lifetime_budget' in existing_cols:
        op.drop_column('meta_ads_ad_sets', 'lifetime_budget')
    if 'daily_budget' in existing_cols:
        op.drop_column('meta_ads_ad_sets', 'daily_budget')
