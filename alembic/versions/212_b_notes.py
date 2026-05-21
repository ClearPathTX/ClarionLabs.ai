"""B Notes — per-user floating notepad table.

Revision ID: 212_b_notes
Revises: 211_merge_ec_optin_and_schedule

Creates `b_notes`: a per-user notepad surface backing the floating B Notes
bubble in the UI. Distinct from `message_notes` (which anchors to a
specific assistant message). Idempotent.
"""

from alembic import op


revision = "212_b_notes"
down_revision = "211_merge_ec_optin_and_schedule"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS b_notes (
            id                BIGSERIAL    PRIMARY KEY,
            organization_id   VARCHAR(36)  NOT NULL DEFAULT '00000000-0000-4000-a000-000000000001'
                                           REFERENCES organizations(id) ON DELETE CASCADE,
            author_user_id    INTEGER      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title             VARCHAR(200) NOT NULL DEFAULT 'Untitled',
            body              TEXT         NOT NULL DEFAULT '',
            created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
            deleted_at        TIMESTAMPTZ
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_b_notes_organization_id "
        "ON b_notes (organization_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_b_notes_author_user_id "
        "ON b_notes (author_user_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_b_notes_author_updated "
        "ON b_notes (author_user_id, updated_at) "
        "WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS b_notes")
