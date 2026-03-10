"""
Tests for task 86e03jx1y — ad_group_performance deduplication.

Covers:
  1. Migration logic: DELETE keeps lowest-id row per (campaign_id, ad_group_id, date)
  2. data_validation_tasks.check_google_ads_data_duplicates:
     - returns zero counts when table is clean
     - detects duplicates and returns correct counts
     - sends alert email when duplicates found
     - never raises when email send fails
"""

import os
import sys
import unittest.mock as mock
from datetime import date

# ---------------------------------------------------------------------------
# Stub optional packages not present in the test environment.
# Must happen BEFORE any app imports.
# ---------------------------------------------------------------------------
_OPTIONAL_STUBS = [
    "prometheus_client",
    "opentelemetry",
    "opentelemetry.context",
    "opentelemetry.trace",
    "opentelemetry.sdk",
    "opentelemetry.sdk.trace",
    "opentelemetry.sdk.trace.export",
    "opentelemetry.sdk.resources",
    "opentelemetry.exporter",
    "opentelemetry.exporter.otlp",
    "opentelemetry.exporter.otlp.proto",
    "opentelemetry.exporter.otlp.proto.grpc",
    "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    "opentelemetry.instrumentation",
    "opentelemetry.instrumentation.fastapi",
    "opentelemetry.instrumentation.sqlalchemy",
]
for _stub in _OPTIONAL_STUBS:
    if _stub not in sys.modules:
        sys.modules[_stub] = mock.MagicMock()

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-dedup-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "test_db")

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# ---------------------------------------------------------------------------
# In-memory SQLite DB for migration + task logic tests
# ---------------------------------------------------------------------------
_TEST_DDL = """
CREATE TABLE IF NOT EXISTS ad_group_performance (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id INTEGER NOT NULL,
    ad_group_id INTEGER NOT NULL,
    date        TEXT    NOT NULL,
    clicks      INTEGER DEFAULT 0,
    impressions INTEGER DEFAULT 0
)
"""

_DEDUP_SQL = """
DELETE FROM ad_group_performance
WHERE id NOT IN (
    SELECT MIN(id)
    FROM ad_group_performance
    GROUP BY campaign_id, ad_group_id, date
)
"""


def _make_engine():
    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.connect() as conn:
        conn.execute(sa.text(_TEST_DDL))
        conn.commit()
    return engine


def _insert_rows(conn, rows):
    """rows: list of (campaign_id, ad_group_id, date, clicks, impressions)"""
    for r in rows:
        conn.execute(
            sa.text(
                "INSERT INTO ad_group_performance "
                "(campaign_id, ad_group_id, date, clicks, impressions) "
                "VALUES (:c, :a, :d, :cl, :im)"
            ),
            {"c": r[0], "a": r[1], "d": r[2], "cl": r[3], "im": r[4]},
        )
    conn.commit()


def _count_rows(conn):
    return conn.execute(sa.text("SELECT COUNT(*) FROM ad_group_performance")).scalar()


# ===========================================================================
# 1. Dedup migration SQL logic
# ===========================================================================

class TestDedupMigrationSQL:
    """Verify the DELETE statement used in migration 074."""

    def test_no_duplicates_no_rows_deleted(self):
        engine = _make_engine()
        with engine.connect() as conn:
            _insert_rows(conn, [
                (1001, 2001, "2026-01-09", 10, 100),
                (1001, 2002, "2026-01-09", 20, 200),
                (1002, 2001, "2026-01-09", 5,  50),
            ])
            before = _count_rows(conn)
            conn.execute(sa.text(_DEDUP_SQL))
            conn.commit()
            after = _count_rows(conn)
        assert before == after == 3

    def test_duplicate_pair_keeps_lowest_id(self):
        engine = _make_engine()
        with engine.connect() as conn:
            # Insert same (campaign, ad_group, date) twice
            _insert_rows(conn, [
                (1001, 2001, "2026-01-09", 10, 100),  # id=1 (keep)
                (1001, 2001, "2026-01-09", 10, 100),  # id=2 (delete)
            ])
            conn.execute(sa.text(_DEDUP_SQL))
            conn.commit()
            rows = conn.execute(
                sa.text("SELECT id, campaign_id, ad_group_id FROM ad_group_performance")
            ).fetchall()
        assert len(rows) == 1
        assert rows[0].id == 1

    def test_multiple_duplicate_groups_all_deduplicated(self):
        engine = _make_engine()
        with engine.connect() as conn:
            _insert_rows(conn, [
                (1001, 2001, "2026-01-09", 10, 100),  # group A, id=1 (keep)
                (1001, 2001, "2026-01-09", 10, 100),  # group A, id=2 (delete)
                (1002, 2002, "2026-01-09", 5,  50),   # group B, id=3 (keep)
                (1002, 2002, "2026-01-09", 5,  50),   # group B, id=4 (delete)
                (1003, 2003, "2026-01-10", 1,  10),   # unique,  id=5 (keep)
            ])
            before = _count_rows(conn)
            conn.execute(sa.text(_DEDUP_SQL))
            conn.commit()
            after = _count_rows(conn)
        assert before == 5
        assert after == 3

    def test_dedup_idempotent(self):
        """Running the DELETE twice produces the same result."""
        engine = _make_engine()
        with engine.connect() as conn:
            _insert_rows(conn, [
                (1001, 2001, "2026-01-09", 10, 100),
                (1001, 2001, "2026-01-09", 10, 100),
            ])
            conn.execute(sa.text(_DEDUP_SQL))
            conn.commit()
            after_first = _count_rows(conn)
            conn.execute(sa.text(_DEDUP_SQL))
            conn.commit()
            after_second = _count_rows(conn)
        assert after_first == after_second == 1

    def test_different_dates_not_considered_duplicates(self):
        engine = _make_engine()
        with engine.connect() as conn:
            _insert_rows(conn, [
                (1001, 2001, "2026-01-09", 10, 100),
                (1001, 2001, "2026-01-10", 10, 100),  # same campaign+adgroup, different date
            ])
            conn.execute(sa.text(_DEDUP_SQL))
            conn.commit()
            after = _count_rows(conn)
        assert after == 2


# ===========================================================================
# 2. check_google_ads_data_duplicates Celery task
# ===========================================================================

def _make_mock_session(rows):
    """
    Build a mock db session whose execute().fetchall() returns `rows`.
    Each item in `rows` must have attributes: campaign_id, ad_group_id, date, row_count.
    """
    Row = type(
        "Row",
        (),
        {"campaign_id": None, "ad_group_id": None, "date": None, "row_count": None},
    )

    mock_rows = []
    for r in rows:
        obj = Row()
        obj.campaign_id, obj.ad_group_id, obj.date, obj.row_count = r
        mock_rows.append(obj)

    mock_result = mock.MagicMock()
    mock_result.fetchall.return_value = mock_rows

    mock_session = mock.MagicMock()
    mock_session.execute.return_value = mock_result
    return mock_session


class TestCheckGoogleAdsDataDuplicatesTask:

    def test_no_duplicates_returns_zero_counts(self):
        mock_session = _make_mock_session([])  # empty = no duplicates

        with mock.patch("app.workers.data_validation_tasks.get_unscoped_session", return_value=mock_session), \
             mock.patch("app.workers.data_validation_tasks.email_service") as mock_email:

            from app.workers.data_validation_tasks import check_google_ads_data_duplicates
            result = check_google_ads_data_duplicates()

        assert result["duplicate_groups"] == 0
        assert result["extra_rows"] == 0
        assert result["sample"] == []
        mock_email.send_email.assert_not_called()

    def test_duplicates_detected_returns_correct_counts(self):
        # 2 groups: one with count=2, one with count=3 → extra_rows = 1+2 = 3
        mock_session = _make_mock_session([
            (22396777377, 182498423647, "2026-01-09", 2),
            (21188466939, 162011415758, "2026-01-09", 3),
        ])

        with mock.patch("app.workers.data_validation_tasks.get_unscoped_session", return_value=mock_session), \
             mock.patch("app.workers.data_validation_tasks.email_service"):

            from app.workers.data_validation_tasks import check_google_ads_data_duplicates
            result = check_google_ads_data_duplicates()

        assert result["duplicate_groups"] == 2
        assert result["extra_rows"] == 3  # (2-1) + (3-1)
        assert len(result["sample"]) == 2

    def test_alert_email_sent_when_duplicates_found(self):
        mock_session = _make_mock_session([
            (22396777377, 182498423647, "2026-01-09", 2),
        ])

        with mock.patch("app.workers.data_validation_tasks.get_unscoped_session", return_value=mock_session), \
             mock.patch("app.workers.data_validation_tasks.email_service") as mock_email:

            from app.workers.data_validation_tasks import check_google_ads_data_duplicates
            check_google_ads_data_duplicates()

        mock_email.send_email.assert_called_once()
        call_kwargs = mock_email.send_email.call_args
        subject = call_kwargs[1].get("subject") or call_kwargs[0][1]
        assert "duplicate" in subject.lower() or "data quality" in subject.lower()

    def test_email_failure_does_not_raise(self):
        """An SMTP error must never mask the duplicate detection result."""
        mock_session = _make_mock_session([
            (22396777377, 182498423647, "2026-01-09", 2),
        ])

        with mock.patch("app.workers.data_validation_tasks.get_unscoped_session", return_value=mock_session), \
             mock.patch("app.workers.data_validation_tasks.email_service") as mock_email:

            mock_email.send_email.side_effect = Exception("SMTP connection refused")

            from app.workers.data_validation_tasks import check_google_ads_data_duplicates
            result = check_google_ads_data_duplicates()  # must not raise

        assert result["duplicate_groups"] == 1

    def test_sample_capped_at_five_rows(self):
        """Sample in the returned dict must not exceed 5 rows."""
        mock_session = _make_mock_session([
            (10 + i, 20 + i, "2026-01-09", 2) for i in range(10)
        ])

        with mock.patch("app.workers.data_validation_tasks.get_unscoped_session", return_value=mock_session), \
             mock.patch("app.workers.data_validation_tasks.email_service"):

            from app.workers.data_validation_tasks import check_google_ads_data_duplicates
            result = check_google_ads_data_duplicates()

        assert len(result["sample"]) == 5
        assert result["duplicate_groups"] == 10

    def test_db_session_always_closed(self):
        """Session.close() must be called even if an exception occurs."""
        mock_session = mock.MagicMock()
        mock_session.execute.side_effect = Exception("DB connection lost")

        with mock.patch("app.workers.data_validation_tasks.get_unscoped_session", return_value=mock_session):
            from app.workers.data_validation_tasks import check_google_ads_data_duplicates
            with pytest.raises(Exception, match="DB connection lost"):
                check_google_ads_data_duplicates()

        mock_session.close.assert_called_once()
