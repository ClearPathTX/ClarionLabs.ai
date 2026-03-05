"""
Tests for migration 070: backfill organization_id on google_ads_customer_accounts.

Tests the upgrade/downgrade logic using mocked DB connections since the migration
uses PostgreSQL-specific syntax (DISTINCT ON) that cannot run on SQLite.

Scenarios covered:
1. Happy path — all rows matched, backfill succeeds
2. Partial match — some rows have no org, migration logs warning and continues
3. Source table missing — organization_google_ads_accounts doesn't exist, skips UPDATE
4. Target table missing — google_ads_customer_accounts doesn't exist, exits early
5. Column missing — organization_id column not on target table, exits early
6. Already backfilled — idempotency, rows with existing org_id are not touched
7. Downgrade — nulls out all backfilled values
8. Downgrade — exits early if table/column missing
"""
import os
import pytest
from unittest.mock import MagicMock, patch, call

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-migration-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_conn(
    tables=None,
    gaca_cols=None,
    total_count=17,
    null_count=0,
    unmatched_rows=None,
):
    """
    Build a mock DB connection that mimics the inspect + execute calls
    made by migration 070.

    Args:
        tables: set of table names returned by inspect (default: both tables present)
        gaca_cols: list of column dicts for google_ads_customer_accounts
        total_count: COUNT(*) return value for the table
        null_count: COUNT(*) WHERE organization_id IS NULL
        unmatched_rows: list of (customer_id, customer_name) tuples for unmatched log
    """
    if tables is None:
        tables = {'google_ads_customer_accounts', 'organization_google_ads_accounts'}
    if gaca_cols is None:
        gaca_cols = [
            {'name': 'id'},
            {'name': 'customer_id'},
            {'name': 'customer_name'},
            {'name': 'organization_id'},
        ]
    if unmatched_rows is None:
        unmatched_rows = []

    conn = MagicMock()

    # scalar() calls come in order: total_count first, then null_count
    scalar_results = iter([total_count, null_count])
    conn.execute.return_value.scalar.side_effect = lambda: next(scalar_results)
    conn.execute.return_value.fetchall.return_value = unmatched_rows

    insp = MagicMock()
    insp.get_table_names.return_value = list(tables)
    insp.get_columns.return_value = gaca_cols

    return conn, insp


def _load_migration():
    """
    Load the migration module from disk.
    Can't use a regular import because:
      - alembic/versions/ has no __init__.py (not a package)
      - the filename starts with a digit (070_...), invalid Python identifier
    """
    import importlib.util, sys
    mod_name = 'migration_070'
    if mod_name in sys.modules:
        del sys.modules[mod_name]
    file_path = os.path.join(
        os.path.dirname(__file__), '..',
        'alembic', 'versions',
        '070_backfill_google_ads_customer_accounts_org_id.py'
    )
    spec = importlib.util.spec_from_file_location(mod_name, file_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_upgrade(conn, insp):
    """Patch alembic op + inspect and run upgrade()."""
    with patch('alembic.op.get_bind', return_value=conn), \
         patch('sqlalchemy.inspect', return_value=insp):
        m = _load_migration()
        m.upgrade()
        return m


def _run_downgrade(conn, insp):
    """Patch alembic op + inspect and run downgrade()."""
    with patch('alembic.op.get_bind', return_value=conn), \
         patch('sqlalchemy.inspect', return_value=insp):
        m = _load_migration()
        m.downgrade()
        return m


def _executed_sqls(conn):
    """Extract the SQL strings from all conn.execute() calls."""
    sqls = []
    for c in conn.execute.call_args_list:
        arg = c.args[0] if c.args else list(c.kwargs.values())[0]
        sqls.append(str(arg))
    return sqls


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestMigration070Upgrade:

    def test_happy_path_all_rows_matched(self, capsys):
        """All 17 rows get backfilled. No warning logged."""
        conn, insp = _make_conn(total_count=17, null_count=0)
        _run_upgrade(conn, insp)

        sqls = _executed_sqls(conn)

        # UPDATE must have been called
        assert any('UPDATE google_ads_customer_accounts' in s for s in sqls), \
            "Expected UPDATE statement was not executed"

        # DISTINCT ON must be in the UPDATE (core bug fix)
        assert any('DISTINCT ON' in s for s in sqls), \
            "DISTINCT ON missing from UPDATE — arbitrary org assignment bug present"

        # connected_at ordering must be present for determinism
        assert any('connected_at ASC' in s for s in sqls), \
            "ORDER BY connected_at ASC missing — tiebreaker not deterministic"

        # No NOT NULL alter (we deliberately don't apply it)
        assert not any('SET NOT NULL' in s for s in sqls), \
            "NOT NULL was applied — this would break CPTS sync worker inserts"

        captured = capsys.readouterr()
        assert "17/17" in captured.out
        assert "WARNING" not in captured.out

    def test_partial_match_logs_unmatched_rows(self, capsys):
        """5 of 17 rows can't be matched. Warning logged, migration does not fail."""
        unmatched = [
            ('1111111111', 'Unknown Account A'),
            ('2222222222', 'Unknown Account B'),
            ('3333333333', 'Unknown Account C'),
            ('4444444444', 'Unknown Account D'),
            ('5555555555', 'Unknown Account E'),
        ]
        conn, insp = _make_conn(total_count=17, null_count=5, unmatched_rows=unmatched)
        _run_upgrade(conn, insp)  # must not raise

        captured = capsys.readouterr()
        assert "12/17" in captured.out
        assert "WARNING" in captured.out
        assert "1111111111" in captured.out
        assert "Unknown Account A" in captured.out

        # Still must not apply NOT NULL
        sqls = _executed_sqls(conn)
        assert not any('SET NOT NULL' in s for s in sqls)

    def test_source_table_missing_skips_update(self):
        """If organization_google_ads_accounts doesn't exist, no UPDATE is run."""
        conn, insp = _make_conn(
            tables={'google_ads_customer_accounts'},  # source table absent
            total_count=17,
            null_count=17,
        )
        _run_upgrade(conn, insp)

        sqls = _executed_sqls(conn)
        assert not any('UPDATE google_ads_customer_accounts' in s for s in sqls), \
            "UPDATE ran even though source table was missing"

    def test_target_table_missing_exits_early(self):
        """If google_ads_customer_accounts doesn't exist, exits immediately."""
        conn, insp = _make_conn(tables=set())  # neither table present
        _run_upgrade(conn, insp)

        # No SQL executed at all
        conn.execute.assert_not_called()

    def test_organization_id_column_missing_exits_early(self):
        """If organization_id column not present on target, exits immediately."""
        conn, insp = _make_conn(
            gaca_cols=[
                {'name': 'id'},
                {'name': 'customer_id'},
                {'name': 'customer_name'},
                # organization_id deliberately absent
            ]
        )
        _run_upgrade(conn, insp)

        conn.execute.assert_not_called()

    def test_idempotent_already_backfilled(self, capsys):
        """Rows already set are not touched (AND organization_id IS NULL guard)."""
        conn, insp = _make_conn(total_count=17, null_count=0)
        _run_upgrade(conn, insp)

        sqls = _executed_sqls(conn)
        update_sqls = [s for s in sqls if 'UPDATE google_ads_customer_accounts' in s]
        assert all('organization_id IS NULL' in s for s in update_sqls), \
            "UPDATE does not guard on organization_id IS NULL — not idempotent"

    def test_not_null_never_applied(self):
        """NOT NULL constraint must never be applied regardless of match rate."""
        # Even 100% match — no NOT NULL
        conn, insp = _make_conn(total_count=17, null_count=0)
        _run_upgrade(conn, insp)
        sqls = _executed_sqls(conn)
        assert not any('SET NOT NULL' in s for s in sqls), \
            "NOT NULL applied on full match — would break CPTS insert operations"


class TestMigration070Downgrade:

    def test_downgrade_nulls_all_rows(self):
        """Downgrade sets organization_id = NULL for all rows."""
        conn, insp = _make_conn()
        _run_downgrade(conn, insp)

        sqls = _executed_sqls(conn)
        assert any(
            'UPDATE google_ads_customer_accounts SET organization_id = NULL' in s
            for s in sqls
        ), "Downgrade did not null out organization_id values"

    def test_downgrade_no_drop_not_null(self):
        """Downgrade must NOT attempt DROP NOT NULL (we never set it in upgrade)."""
        conn, insp = _make_conn()
        _run_downgrade(conn, insp)

        sqls = _executed_sqls(conn)
        assert not any('DROP NOT NULL' in s for s in sqls), \
            "Downgrade tries to DROP NOT NULL that was never applied"

    def test_downgrade_target_table_missing_exits_early(self):
        """If table doesn't exist, downgrade exits without executing SQL."""
        conn, insp = _make_conn(tables=set())
        _run_downgrade(conn, insp)

        conn.execute.assert_not_called()

    def test_downgrade_column_missing_exits_early(self):
        """If organization_id column not present, downgrade exits cleanly."""
        conn, insp = _make_conn(
            gaca_cols=[{'name': 'id'}, {'name': 'customer_id'}]
        )
        _run_downgrade(conn, insp)

        conn.execute.assert_not_called()
