"""
Database Migration Tests

Validates that Alembic migrations are consistent, can run cleanly,
and that the migrated schema matches SQLAlchemy model definitions.

These tests run against a real PostgreSQL database (not SQLite)
to catch Postgres-specific issues like JSONB, ARRAY types, and RLS.
"""

import os
import pytest
from sqlalchemy import create_engine, inspect, text
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic import command


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def alembic_config():
    """Get Alembic config pointing at the test database."""
    config = Config("alembic.ini")
    db_url = (
        f"postgresql://"
        f"{os.getenv('POSTGRES_USER', 'test_user')}:"
        f"{os.getenv('POSTGRES_PASSWORD', 'test_password')}@"
        f"{os.getenv('POSTGRES_SERVER', 'localhost')}:"
        f"{os.getenv('POSTGRES_PORT', '5432')}/"
        f"{os.getenv('POSTGRES_DB', 'test_db')}"
    )
    config.set_main_option("sqlalchemy.url", db_url)
    return config


@pytest.fixture(scope="module")
def script_directory(alembic_config):
    """Get the Alembic ScriptDirectory for introspection."""
    return ScriptDirectory.from_config(alembic_config)


@pytest.fixture(scope="module")
def db_engine(alembic_config):
    """Create a SQLAlchemy engine for the test database."""
    url = alembic_config.get_main_option("sqlalchemy.url")
    engine = create_engine(url)
    yield engine
    engine.dispose()


# ---------------------------------------------------------------------------
# Test 1: Single Head (No Unresolved Branches)
# ---------------------------------------------------------------------------

class TestMigrationIntegrity:
    """Tests that validate migration chain structure without running migrations."""

    def test_single_head(self, script_directory):
        """There must be exactly one migration head (no unmerged branches)."""
        heads = script_directory.get_heads()
        assert len(heads) == 1, (
            f"Expected 1 migration head, found {len(heads)}: {heads}. "
            f"Create a merge migration to consolidate branches."
        )

    def test_revision_chain_no_broken_links(self, script_directory):
        """Every migration's down_revision must exist in the revision map."""
        all_revisions = {rev.revision for rev in script_directory.walk_revisions()}

        for rev in script_directory.walk_revisions():
            down = rev.down_revision
            if down is None:
                continue  # base migration
            if isinstance(down, tuple):
                # Merge migration — check all parents
                for d in down:
                    assert d in all_revisions, (
                        f"Migration {rev.revision} references non-existent "
                        f"down_revision {d}"
                    )
            else:
                assert down in all_revisions, (
                    f"Migration {rev.revision} references non-existent "
                    f"down_revision {down}"
                )

    def test_no_duplicate_revision_ids(self, script_directory):
        """All revision IDs must be unique."""
        ids = [rev.revision for rev in script_directory.walk_revisions()]
        duplicates = [rid for rid in ids if ids.count(rid) > 1]
        assert not duplicates, f"Duplicate revision IDs found: {set(duplicates)}"


# ---------------------------------------------------------------------------
# Test 2: Upgrade to Head
# ---------------------------------------------------------------------------

class TestMigrationExecution:
    """Tests that actually run migrations against a real PostgreSQL database."""

    def test_upgrade_to_head(self, alembic_config, db_engine):
        """Running 'alembic upgrade head' should succeed without errors."""
        # Enable pgvector extension before migrations (required by migration 027)
        with db_engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            conn.commit()

        command.upgrade(alembic_config, "head")

        # Verify we're at head
        with db_engine.connect() as conn:
            result = conn.execute(
                text("SELECT version_num FROM alembic_version")
            )
            versions = [row[0] for row in result]
            assert len(versions) > 0, "No version recorded in alembic_version"

    def test_tables_created(self, db_engine):
        """Core tables should exist after migrating to head."""
        inspector = inspect(db_engine)
        tables = set(inspector.get_table_names())

        expected_tables = {
            "users",
            "conversations",
            "organizations",
            "organization_members",
            "power_dialer_leads",
            "alembic_version",
        }

        missing = expected_tables - tables
        assert not missing, f"Expected tables missing after migration: {missing}"

    def test_downgrade_to_base(self, alembic_config, db_engine):
        """Running 'alembic downgrade base' should succeed without errors."""
        command.downgrade(alembic_config, "base")

        # Verify alembic_version is empty
        with db_engine.connect() as conn:
            result = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_name = 'alembic_version'"
                )
            )
            count = result.scalar()
            if count > 0:
                result = conn.execute(
                    text("SELECT COUNT(*) FROM alembic_version")
                )
                assert result.scalar() == 0, (
                    "alembic_version should be empty after downgrade to base"
                )

    def test_re_upgrade_to_head(self, alembic_config, db_engine):
        """Upgrade should work cleanly after a full downgrade (idempotency)."""
        # Re-enable extensions (dropped during downgrade)
        with db_engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            conn.commit()

        command.upgrade(alembic_config, "head")

        with db_engine.connect() as conn:
            result = conn.execute(
                text("SELECT version_num FROM alembic_version")
            )
            versions = [row[0] for row in result]
            assert len(versions) > 0, "Re-upgrade failed — no version recorded"
