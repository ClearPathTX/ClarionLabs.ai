"""Per-org email sender settings groundwork (R4).

Revision ID: 206_organization_email_settings
Revises: 205_crm_notification_pref_defaults

Today every outbound email uses FROM_EMAIL/FROM_NAME from the env (e.g.
"ClearPath Analytics <noreply@clarionlabs.ai>"). For whitelabel SaaS this
needs to be per-org. This table is the data layer for that future capability.

Code-side effect today: get_org_sender() returns the org's verified address
when verification_status='verified' (else falls back to defaults). Setting
verification_status to 'verified' is intentionally NOT done by code — it
requires admin-side SES identity verification (DKIM DNS records, domain
TXT record), which is an out-of-band ops step.

Schema:
  organization_id        — PK, FK soft-pointer (no FK constraint, matches
                           the EmailSuppression / EmailDeliveryEvent pattern)
  from_email             — desired sender address (must be SES-verified)
  from_name              — display name
  reply_to_email         — optional Reply-To header
  verification_status    — pending | verified | failed
  ses_identity_arn       — soft pointer to the SES verified identity
  verified_at            — when verification flipped to verified
  created_at, updated_at — audit

Idempotent: CREATE TABLE IF NOT EXISTS.
"""

from alembic import op


revision = "206_organization_email_settings"
down_revision = "205_crm_notification_pref_defaults"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS organization_email_settings (
            organization_id     VARCHAR(36)  PRIMARY KEY,
            from_email          VARCHAR(320) NOT NULL,
            from_name           VARCHAR(128) NOT NULL,
            reply_to_email      VARCHAR(320),
            verification_status VARCHAR(16)  NOT NULL DEFAULT 'pending',
            ses_identity_arn    VARCHAR(256),
            verified_at         TIMESTAMP,
            created_at          TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc'),
            updated_at          TIMESTAMP    NOT NULL DEFAULT (now() at time zone 'utc')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_org_email_settings_status "
        "ON organization_email_settings (verification_status)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS organization_email_settings")
