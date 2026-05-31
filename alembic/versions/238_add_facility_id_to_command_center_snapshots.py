"""Add facility_id to command_center_snapshots (Epic 12 Phase D1).

The State-of-Business ribbon becomes per-facility. command_center_snapshots
previously keyed on organization_id alone (one row per org). We move to:

  - a surrogate `id` primary key (BIGSERIAL),
  - a nullable `facility_id` (NULL = the org-aggregate row, i.e. the
    "All facilities" view and zero-facility orgs),
  - a UNIQUE index on (organization_id, COALESCE(facility_id, '__org__')) so
    each (org, facility) pair — and the single NULL-aggregate row — is unique
    and the worker's UPSERT can target the right row.

Why not a composite PK (organization_id, facility_id)? Postgres primary keys
reject NULL, and the aggregate row's facility_id IS NULL by design. The
COALESCE unique index is the same pattern synth_report_takeaways uses for its
nullable facility_id dedup.

Existing rows (one per org, no facility) become the NULL-aggregate row for
free — exactly the semantics we want, so no data backfill is needed.

Idempotent & guarded for the CPTS-shared DB: every step checks catalog state
before acting, so a replay (or CPTS having already advanced alembic_version)
is a no-op rather than an error.

Revision ID: 238_add_facility_id_to_command_center_snapshots
Revises: 237_drop_caller_phone_concept
Create Date: 2026-05-30
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "238_add_facility_id_to_command_center_snapshots"
down_revision: Union[str, None] = "237_drop_caller_phone_concept"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. facility_id column (nullable — NULL is the org-aggregate row).
    op.execute(
        text(
            """
            ALTER TABLE command_center_snapshots
              ADD COLUMN IF NOT EXISTS facility_id VARCHAR(36)
              REFERENCES facilities(id) ON DELETE CASCADE
            """
        )
    )

    # 2. Surrogate id column. Add as a plain BIGINT first, backfill, then make
    #    it an identity/serial-backed PK. Guarded so a replay is a no-op.
    op.execute(
        text("ALTER TABLE command_center_snapshots ADD COLUMN IF NOT EXISTS id BIGINT")
    )
    # Sequence + default for new inserts (idempotent).
    op.execute(text("CREATE SEQUENCE IF NOT EXISTS command_center_snapshots_id_seq"))
    op.execute(
        text(
            """
            ALTER TABLE command_center_snapshots
              ALTER COLUMN id SET DEFAULT nextval('command_center_snapshots_id_seq')
            """
        )
    )
    op.execute(
        text(
            "ALTER SEQUENCE command_center_snapshots_id_seq "
            "OWNED BY command_center_snapshots.id"
        )
    )
    # Backfill id for any pre-existing rows that don't have one yet.
    op.execute(
        text(
            """
            UPDATE command_center_snapshots
               SET id = nextval('command_center_snapshots_id_seq')
             WHERE id IS NULL
            """
        )
    )
    op.execute(
        text("ALTER TABLE command_center_snapshots ALTER COLUMN id SET NOT NULL")
    )

    # 3. Swap the primary key from organization_id to id. Drop the old PK
    #    (whatever its name) and add the new one only if not already present.
    op.execute(
        text(
            """
            DO $$
            DECLARE
                pk_name text;
                has_id_pk boolean;
            BEGIN
                -- Is the PK already on `id`? Then we're done (replay).
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                      ON tc.constraint_name = kcu.constraint_name
                    WHERE tc.table_name = 'command_center_snapshots'
                      AND tc.constraint_type = 'PRIMARY KEY'
                      AND kcu.column_name = 'id'
                ) INTO has_id_pk;

                IF NOT has_id_pk THEN
                    -- Drop the existing PK (currently on organization_id).
                    SELECT tc.constraint_name INTO pk_name
                    FROM information_schema.table_constraints tc
                    WHERE tc.table_name = 'command_center_snapshots'
                      AND tc.constraint_type = 'PRIMARY KEY'
                    LIMIT 1;

                    IF pk_name IS NOT NULL THEN
                        EXECUTE format(
                            'ALTER TABLE command_center_snapshots DROP CONSTRAINT %I',
                            pk_name
                        );
                    END IF;

                    ALTER TABLE command_center_snapshots
                      ADD CONSTRAINT command_center_snapshots_pkey PRIMARY KEY (id);
                END IF;
            END $$;
            """
        )
    )

    # 4. Unique index that makes (org, facility) — and the NULL-aggregate row —
    #    unique, and is the UPSERT conflict target. COALESCE collapses NULL to a
    #    sentinel so there's exactly one aggregate row per org.
    op.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_ccs_org_facility
              ON command_center_snapshots
                 (organization_id, COALESCE(facility_id, '__org__'))
            """
        )
    )
    op.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_ccs_facility_id
              ON command_center_snapshots(facility_id)
            """
        )
    )


def downgrade() -> None:
    # Best-effort reverse. Collapse back to one row per org (keep the aggregate
    # row, i.e. facility_id IS NULL) and restore the org-only PK.
    op.execute(text("DROP INDEX IF EXISTS uq_ccs_org_facility"))
    op.execute(text("DROP INDEX IF EXISTS ix_ccs_facility_id"))
    op.execute(
        text(
            """
            DELETE FROM command_center_snapshots WHERE facility_id IS NOT NULL
            """
        )
    )
    op.execute(
        text(
            """
            DO $$
            DECLARE
                pk_name text;
            BEGIN
                SELECT tc.constraint_name INTO pk_name
                FROM information_schema.table_constraints tc
                WHERE tc.table_name = 'command_center_snapshots'
                  AND tc.constraint_type = 'PRIMARY KEY'
                LIMIT 1;
                IF pk_name IS NOT NULL THEN
                    EXECUTE format(
                        'ALTER TABLE command_center_snapshots DROP CONSTRAINT %I',
                        pk_name
                    );
                END IF;
                ALTER TABLE command_center_snapshots
                  ADD CONSTRAINT command_center_snapshots_pkey
                  PRIMARY KEY (organization_id);
            END $$;
            """
        )
    )
    op.execute(text("ALTER TABLE command_center_snapshots ALTER COLUMN id DROP DEFAULT"))
    op.execute(text("DROP SEQUENCE IF EXISTS command_center_snapshots_id_seq"))
    op.execute(text("ALTER TABLE command_center_snapshots DROP COLUMN IF EXISTS id"))
    op.execute(text("ALTER TABLE command_center_snapshots DROP COLUMN IF EXISTS facility_id"))
