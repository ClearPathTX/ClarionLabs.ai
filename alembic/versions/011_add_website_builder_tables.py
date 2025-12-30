"""Add website builder tables for Website Builder feature

Revision ID: 011_add_website_builder_tables
Revises: 010_add_tasks_tables
Create Date: 2024-12-14

This migration creates the website builder tables in clearpath_app_db:
- websites: Main website projects
- website_pages: Individual pages within a website
- website_assets: Images and files used in websites
- website_deployments: Deployment history (GitHub + Vercel)

Only ClearPath employees can create websites (enforced in API layer).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '011_add_website_builder_tables'
down_revision = '010_add_tasks_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create websites table
    op.create_table(
        'websites',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),

        # Basic info
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),

        # Template used (null = blank canvas)
        sa.Column('template_id', sa.String(50), nullable=True),

        # Theme configuration (JSONB)
        sa.Column('theme_config', postgresql.JSONB(), nullable=True, server_default='{}'),

        # Optional custom domain
        sa.Column('domain', sa.String(255), nullable=True),

        # Status: draft, published, archived
        sa.Column('status', sa.String(50), nullable=False, server_default='draft'),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime(), nullable=True),

        # Primary key and foreign keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    )

    # Create indexes for websites table
    op.create_index('ix_websites_id', 'websites', ['id'])
    op.create_index('ix_websites_user_id', 'websites', ['user_id'])
    op.create_index('ix_websites_status', 'websites', ['status'])
    op.create_index('ix_websites_created_at', 'websites', ['created_at'])
    op.create_index('ix_website_user_status', 'websites', ['user_id', 'status'])

    # Create website_pages table
    op.create_table(
        'website_pages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('website_id', sa.Integer(), nullable=False),

        # Page info
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('path', sa.String(255), nullable=False),
        sa.Column('order', sa.Integer(), nullable=False, server_default='0'),

        # Page content - array of section configurations (JSONB)
        sa.Column('sections', postgresql.JSONB(), nullable=False, server_default='[]'),

        # SEO metadata (JSONB)
        sa.Column('seo_meta', postgresql.JSONB(), nullable=True, server_default='{}'),

        # Whether to show in navigation
        sa.Column('show_in_nav', sa.Boolean(), nullable=False, server_default='true'),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime(), nullable=True),

        # Primary key and foreign keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['website_id'], ['websites.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('website_id', 'path', name='uq_website_page_path'),
    )

    # Create indexes for website_pages table
    op.create_index('ix_website_pages_id', 'website_pages', ['id'])
    op.create_index('ix_website_pages_website_id', 'website_pages', ['website_id'])
    op.create_index('ix_website_page_website_order', 'website_pages', ['website_id', 'order'])

    # Create website_assets table
    op.create_table(
        'website_assets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('website_id', sa.Integer(), nullable=False),

        # File info
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('original_filename', sa.String(255), nullable=True),
        sa.Column('file_path', sa.String(1000), nullable=False),
        sa.Column('file_size', sa.Integer(), nullable=True),
        sa.Column('mime_type', sa.String(100), nullable=True),

        # Source tracking
        sa.Column('source', sa.String(50), nullable=False),  # 'upload', 'freepik', 'unsplash'
        sa.Column('original_url', sa.String(2000), nullable=True),
        sa.Column('source_id', sa.String(255), nullable=True),
        sa.Column('attribution', sa.String(500), nullable=True),

        # Optional metadata
        sa.Column('alt_text', sa.String(500), nullable=True),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),

        # Primary key and foreign keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['website_id'], ['websites.id'], ondelete='CASCADE'),
    )

    # Create indexes for website_assets table
    op.create_index('ix_website_assets_id', 'website_assets', ['id'])
    op.create_index('ix_website_assets_website_id', 'website_assets', ['website_id'])
    op.create_index('ix_website_assets_source', 'website_assets', ['source'])
    op.create_index('ix_website_assets_created_at', 'website_assets', ['created_at'])
    op.create_index('ix_website_asset_website_source', 'website_assets', ['website_id', 'source'])

    # Create website_deployments table
    op.create_table(
        'website_deployments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('website_id', sa.Integer(), nullable=False),

        # GitHub info
        sa.Column('github_repo', sa.String(255), nullable=True),
        sa.Column('github_url', sa.String(500), nullable=True),
        sa.Column('commit_sha', sa.String(40), nullable=True),

        # Vercel info
        sa.Column('vercel_project_id', sa.String(255), nullable=True),
        sa.Column('vercel_deployment_id', sa.String(255), nullable=True),

        # URLs
        sa.Column('preview_url', sa.String(500), nullable=True),
        sa.Column('production_url', sa.String(500), nullable=True),

        # Status: pending, building, live, failed
        sa.Column('status', sa.String(50), nullable=False, server_default='pending'),
        sa.Column('error_message', sa.Text(), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('deployed_at', sa.DateTime(), nullable=True),

        # Primary key and foreign keys
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['website_id'], ['websites.id'], ondelete='CASCADE'),
    )

    # Create indexes for website_deployments table
    op.create_index('ix_website_deployments_id', 'website_deployments', ['id'])
    op.create_index('ix_website_deployments_website_id', 'website_deployments', ['website_id'])
    op.create_index('ix_website_deployments_status', 'website_deployments', ['status'])
    op.create_index('ix_website_deployments_created_at', 'website_deployments', ['created_at'])
    op.create_index('ix_website_deployment_status', 'website_deployments', ['website_id', 'status'])


def downgrade() -> None:
    # Drop website_deployments table first
    op.drop_index('ix_website_deployment_status', table_name='website_deployments')
    op.drop_index('ix_website_deployments_created_at', table_name='website_deployments')
    op.drop_index('ix_website_deployments_status', table_name='website_deployments')
    op.drop_index('ix_website_deployments_website_id', table_name='website_deployments')
    op.drop_index('ix_website_deployments_id', table_name='website_deployments')
    op.drop_table('website_deployments')

    # Drop website_assets table
    op.drop_index('ix_website_asset_website_source', table_name='website_assets')
    op.drop_index('ix_website_assets_created_at', table_name='website_assets')
    op.drop_index('ix_website_assets_source', table_name='website_assets')
    op.drop_index('ix_website_assets_website_id', table_name='website_assets')
    op.drop_index('ix_website_assets_id', table_name='website_assets')
    op.drop_table('website_assets')

    # Drop website_pages table
    op.drop_index('ix_website_page_website_order', table_name='website_pages')
    op.drop_index('ix_website_pages_website_id', table_name='website_pages')
    op.drop_index('ix_website_pages_id', table_name='website_pages')
    op.drop_table('website_pages')

    # Drop websites table last
    op.drop_index('ix_website_user_status', table_name='websites')
    op.drop_index('ix_websites_created_at', table_name='websites')
    op.drop_index('ix_websites_status', table_name='websites')
    op.drop_index('ix_websites_user_id', table_name='websites')
    op.drop_index('ix_websites_id', table_name='websites')
    op.drop_table('websites')
