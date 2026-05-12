"""BAA tables — documents, signatories, sub-processors registry

Revision ID: 189_baa_tables
Revises: 188_rbac_capability_matrix
Create Date: 2026-05-11

Creates the three tables backing the Business Associate Agreement
settings page:

  - baa_documents              : versioned BAA PDFs (s3_key only)
  - baa_signatories            : signers per document
  - baa_sub_processors         : global sub-processor registry

Seeds the initial global sub-processor list so the page renders meaningful
data on first load. BAA documents and signatories must be created via the
admin UI (uploaded out-of-band — no auto-seed there).

Idempotent — every CREATE is guarded.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '189_baa_tables'
down_revision = '188_rbac_capability_matrix'
branch_labels = None
depends_on = None


SUB_PROCESSORS_SEED = [
    ('Amazon Web Services',  'Compute, storage, KMS (us-east-1)',     'US',     True,  10),
    ('Anthropic',            'LLM inference (zero-retention)',         'US',     True,  20),
    ('Datadog',              'Application performance monitoring',    'US',     False, 30),
    ('Resend',               'Transactional email · alerts only',     'US',     True,  40),
    ('Stripe',               'Billing & subscription · no PHI',       'US',     False, 50),
    ('Cloudflare',           'Edge security, WAF · TLS termination',  'Global', True,  60),
]


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    existing = set(insp.get_table_names())

    if 'baa_documents' not in existing:
        op.create_table(
            'baa_documents',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column(
                'organization_id', sa.String(length=36),
                sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column('version', sa.String(length=40), nullable=False),
            sa.Column('s3_key', sa.String(length=500), nullable=False),
            sa.Column('issued_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('effective_at', sa.DateTime(), nullable=True),
            sa.Column('next_review_at', sa.DateTime(), nullable=True),
            sa.Column('is_current', sa.Boolean(), nullable=False, server_default=sa.false(), index=True),
            sa.Column(
                'uploaded_by_user_id', sa.Integer(),
                sa.ForeignKey('users.id', ondelete='SET NULL'),
                nullable=True,
            ),
            sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if 'baa_signatories' not in existing:
        op.create_table(
            'baa_signatories',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column(
                'baa_document_id', sa.String(length=36),
                sa.ForeignKey('baa_documents.id', ondelete='CASCADE'),
                nullable=False, index=True,
            ),
            sa.Column('signer_name', sa.String(length=200), nullable=False),
            sa.Column('signer_email', sa.String(length=255), nullable=False),
            sa.Column('signer_role', sa.String(length=120), nullable=True),
            sa.Column('signed_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('ip_address', sa.String(length=64), nullable=True),
            sa.Column('kind', sa.String(length=40), nullable=False, server_default='sign'),
        )

    if 'baa_sub_processors' not in existing:
        op.create_table(
            'baa_sub_processors',
            sa.Column('id', sa.String(length=36), primary_key=True),
            sa.Column('name', sa.String(length=160), nullable=False, unique=True),
            sa.Column('purpose', sa.String(length=400), nullable=False),
            sa.Column('region', sa.String(length=40), nullable=True),
            sa.Column('baa_signed', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('last_reviewed_at', sa.DateTime(), nullable=True),
            sa.Column('display_order', sa.Integer(), nullable=False, server_default='100'),
            sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    # Seed sub-processors (idempotent — uses ON CONFLICT on unique name)
    import uuid
    rows = [
        {
            'id': str(uuid.uuid4()),
            'name': name,
            'purpose': purpose,
            'region': region,
            'baa_signed': baa_signed,
            'display_order': order,
        }
        for (name, purpose, region, baa_signed, order) in SUB_PROCESSORS_SEED
    ]
    if rows:
        bind.execute(
            sa.text(
                "INSERT INTO baa_sub_processors (id, name, purpose, region, baa_signed, display_order) "
                "VALUES (:id, :name, :purpose, :region, :baa_signed, :display_order) "
                "ON CONFLICT (name) DO NOTHING"
            ),
            rows,
        )


def downgrade():
    op.drop_table('baa_sub_processors')
    op.drop_table('baa_signatories')
    op.drop_table('baa_documents')
