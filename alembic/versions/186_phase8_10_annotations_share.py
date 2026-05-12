"""Add Phase 8 chart_annotations + Phase 10 analysis_share_links tables.

Revision ID: 164_phase8_10_annotations_share
Revises: 163_phase7_workflow_multipliers

Phase 8 ships chart annotations: per-org, time-windowed events users mark on
charts (campaign launches, budget pauses, site outages, client changes). The
analyst grounding pipeline reads them when explaining trends so it stops
speculating about audience saturation when the answer is operational.

Phase 10 ships share-this-analysis: token-based public links to a single
assistant message. ``ConversationShare`` (existing, user-to-user) is the wrong
shape — anyone-with-link needs its own audit trail (view_count) and revoke
semantics — so we add a sibling table.

Two tables in one revision:

1. ``chart_annotations`` — per-org event log
   - ``starts_at`` + ``ends_at`` carries the time window. NULL ``ends_at``
     means single-point ("budget changed at 3pm"); set ``ends_at`` for ranges
     ("site outage 6/2-6/4").
   - ``platform`` + ``entity_type`` + ``entity_id`` scope the annotation. NULL
     ``entity_*`` = cross-org; setting them limits surfacing to charts of that
     specific entity (a "Phoenix Search budget pause" doesn't appear on a
     Google Ads overview chart).
   - ``category`` enum drives icon + color in the UI: campaign_launch, budget_change,
     pause, site_event, client_change, other.
   - Soft-deleted via ``deleted_at`` so undo is a single timestamp clear.
   - Two partial indexes: org+window for the chart-render fetch, entity for
     entity-scoped lookups.

2. ``analysis_share_links`` — share tokens
   - ``share_token`` is ``secrets.token_urlsafe(32)`` → 43 base64url chars,
     ~256 bits of entropy. Brute-force isn't a concern.
   - ``revoked_at`` flips when the user revokes; the public route 404s on
     revoked OR expired OR deleted message.
   - ``view_count`` + ``last_viewed_at`` provide a minimal audit trail.
   - Unique index on the token (uniqueness constraint + fast lookup).
   - Partial index on (message_id) WHERE NOT revoked so the "list active
     links for this message" query is a clean index scan.

Idempotent (``CREATE TABLE IF NOT EXISTS`` + ``CREATE INDEX IF NOT EXISTS``).

Revision number: 164. Phase 7 used 163. The user's pipeline-stages work on
``feature/clarion-design-system`` claims 162 on a separate branch — the chain
already skips it on integration. If a competing 164 lands first, bump to 165.
"""
from alembic import op


revision = '164_phase8_10_annotations_share'
down_revision = '163_phase7_workflow_multipliers'
branch_labels = None
depends_on = None


def upgrade():
    # ---------------------------------------------------------------------
    # chart_annotations
    # ---------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS chart_annotations (
            id BIGSERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            author_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            label VARCHAR(120) NOT NULL,
            description TEXT,
            starts_at TIMESTAMPTZ NOT NULL,
            -- NULL = single-point annotation; set for ranges.
            ends_at TIMESTAMPTZ,
            -- 'meta' | 'google' | 'ctm' | NULL (= cross-platform).
            platform VARCHAR(20),
            -- 'campaign' | 'account' | 'org' | NULL (= cross-entity).
            entity_type VARCHAR(50),
            entity_id VARCHAR(100),
            -- 'campaign_launch' | 'budget_change' | 'pause' |
            -- 'site_event' | 'client_change' | 'other'.
            category VARCHAR(20) NOT NULL DEFAULT 'other',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at TIMESTAMPTZ
        )
        """
    )
    # The chart-render fetch:
    #   SELECT * FROM chart_annotations
    #    WHERE organization_id = :org
    #      AND starts_at <= :window_end
    #      AND COALESCE(ends_at, starts_at) >= :window_start
    #      AND deleted_at IS NULL
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chart_annotations_org_window "
        "ON chart_annotations (organization_id, starts_at, ends_at) "
        "WHERE deleted_at IS NULL"
    )
    # The entity-scoped fetch — when a chart is about a specific campaign,
    # we only want annotations targeting that entity OR cross-entity.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chart_annotations_entity "
        "ON chart_annotations (entity_type, entity_id, starts_at) "
        "WHERE deleted_at IS NULL AND entity_type IS NOT NULL"
    )

    # ---------------------------------------------------------------------
    # analysis_share_links
    # ---------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_share_links (
            id BIGSERIAL PRIMARY KEY,
            organization_id VARCHAR(36) NOT NULL,
            message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            -- secrets.token_urlsafe(32) → 43 base64url chars; column is sized
            -- 64 to leave room for a small prefix if we ever namespace tokens.
            share_token VARCHAR(64) NOT NULL,
            created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            -- NULL = never expires.
            expires_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            view_count INTEGER NOT NULL DEFAULT 0,
            last_viewed_at TIMESTAMPTZ
        )
        """
    )
    # Unique constraint via index — also gives O(1) public-route lookup.
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_analysis_share_links_token "
        "ON analysis_share_links (share_token)"
    )
    # The "list active links for this message" query the management UI hits.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_analysis_share_links_message "
        "ON analysis_share_links (message_id) "
        "WHERE revoked_at IS NULL"
    )


def downgrade():
    # Reverse FK order: share-links first (depends on messages/conversations
    # which still exist), then annotations.
    op.execute("DROP INDEX IF EXISTS ix_analysis_share_links_message")
    op.execute("DROP INDEX IF EXISTS ix_analysis_share_links_token")
    op.execute("DROP TABLE IF EXISTS analysis_share_links")

    op.execute("DROP INDEX IF EXISTS ix_chart_annotations_entity")
    op.execute("DROP INDEX IF EXISTS ix_chart_annotations_org_window")
    op.execute("DROP TABLE IF EXISTS chart_annotations")
