"""Add outbound_email_log table for transactional send auditing.

Revision ID: 204_outbound_email_log
Revises: 203_ben_dependent_address

Inline EmailService.send_email() calls (password resets, verification,
invitations, CRM events) currently leave no DB trace — only SES SNS
delivery events do, and only when AWS_SES_CONFIGURATION_SET is wired up.
This table records every attempt at send time so a user-facing "I never
got the email" question is answerable from our own data, regardless of
whether the SES bounce pipeline is connected.

Soft pointers only (no FK to organizations / users) to match the existing
EmailSuppression / EmailDeliveryEvent shape — old rows can be purged on
a retention schedule without breaking referential integrity.

Idempotent: ``CREATE TABLE IF NOT EXISTS`` + ``CREATE INDEX IF NOT EXISTS``.
"""

from alembic import op


revision = "204_outbound_email_log"
down_revision = "203_ben_dependent_address"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # body_sha256 (R11): 64-char hex of SHA-256(body_html). Lets us answer
    # "was the exact same body sent twice / what did we send" for audit /
    # GDPR investigations without retaining body content (which would be a
    # PHI/PII liability for the BAA story). 65 char column = 64 hex + slack.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS outbound_email_log (
            id              VARCHAR(36)  PRIMARY KEY,
            to_email        VARCHAR(320) NOT NULL,
            subject         VARCHAR(998) NOT NULL,
            template_name   VARCHAR(64),
            status          VARCHAR(16)  NOT NULL,
            attempts        INTEGER      NOT NULL DEFAULT 1,
            error_message   TEXT,
            has_attachment  BOOLEAN      NOT NULL DEFAULT FALSE,
            body_sha256     CHAR(64),
            organization_id VARCHAR(36),
            user_id         INTEGER,
            created_at      TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_to_email      ON outbound_email_log (to_email)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_template_name ON outbound_email_log (template_name)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_status        ON outbound_email_log (status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_created_at    ON outbound_email_log (created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_org_id        ON outbound_email_log (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_user_id       ON outbound_email_log (user_id)")
    # Cover the audit query "was this same body sent twice in a window".
    op.execute("CREATE INDEX IF NOT EXISTS ix_outbound_email_log_body_sha256   ON outbound_email_log (body_sha256)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS outbound_email_log")
