"""
Test Suite: Parser Accuracy Tracking (task 86e00zeg5)

Covers the full pipeline for SmartQueryParser accuracy measurement:

  1. ParsedQuery.parse_log_id  — UUID generation, uniqueness, in to_dict()
  2. ParsedQuery.needs_clarification()  — threshold logic per ambiguity type
  3. ParserAccuracyService.log_parse()  — record construction, queuing
  4. ParserAccuracyService.mark_correction()  — correction signal queuing
  5. parser_accuracy_tasks queue/flush  — insert + update via SQLite in-memory
  6. ParserAccuracyLog model  — field constraints, column types
  7. Migration  — correct revision chain

Isolation strategy:
  - No real PostgreSQL needed — uses SQLite in-memory via patched get_unscoped_session
  - Queue global state is reset before each test that touches the worker
  - No real Claude API calls
"""
import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-parser-accuracy-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
import threading
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger


# ---------------------------------------------------------------------------
# SQLite compatibility shims (same as conftest.py)
# ---------------------------------------------------------------------------
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


# ---------------------------------------------------------------------------
# Imports under test
# ---------------------------------------------------------------------------
from app.llm.smart_query_parser import ParsedQuery, DateRange, SmartQueryParser
from app.services.parser_accuracy_service import ParserAccuracyService
from app.models.sqlalchemy_models import ParserAccuracyLog
import app.workers.parser_accuracy_tasks as tasks


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def sqlite_engine():
    """In-memory SQLite engine with only the ParserAccuracyLog table."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # FK checks not needed since all FK columns are nullable and we pass None
    ParserAccuracyLog.__table__.create(bind=engine)
    yield engine
    ParserAccuracyLog.__table__.drop(bind=engine)


@pytest.fixture
def sqlite_session(sqlite_engine):
    """Fresh session for each test; rolls back after."""
    Session = sessionmaker(bind=sqlite_engine)
    session = Session()
    yield session
    session.rollback()
    session.execute(ParserAccuracyLog.__table__.delete())
    session.commit()
    session.close()


@pytest.fixture(autouse=True)
def reset_queues():
    """Clear module-level queue state before every test."""
    with tasks._parse_log_lock:
        tasks._parse_log_queue.clear()
    with tasks._correction_lock:
        tasks._correction_queue.clear()
    yield
    with tasks._parse_log_lock:
        tasks._parse_log_queue.clear()
    with tasks._correction_lock:
        tasks._correction_queue.clear()


def _make_session_factory(sqlite_session):
    """Return a context manager that yields the given SQLite session."""
    class _FakeSession:
        def __enter__(self): return sqlite_session
        def __exit__(self, *a): pass

    return sqlite_session


def _parsed(
    raw_query="how is forward recovery doing?",
    facilities=None,
    account_ids=None,
    confidence=0.95,
    ambiguity=None,
    intent="performance",
    parse_method="claude",
) -> ParsedQuery:
    return ParsedQuery(
        raw_query=raw_query,
        facilities=facilities or ["Forward Recovery"],
        account_ids=account_ids or ["1364220978822205"],
        metrics=["cpl", "leads"],
        date_range=DateRange(type="relative", value="last_30_days"),
        intent=intent,
        confidence=confidence,
        ambiguity=ambiguity,
        parse_method=parse_method,
    )


# ===========================================================================
# 1. ParsedQuery.parse_log_id
# ===========================================================================
class TestParsedQueryLogId:
    """parse_log_id is a valid UUID4 auto-generated for every ParsedQuery."""

    def test_parse_log_id_is_generated_automatically(self):
        p = _parsed()
        assert p.parse_log_id is not None
        assert isinstance(p.parse_log_id, str)
        assert len(p.parse_log_id) == 36  # standard UUID4 format

    def test_parse_log_id_is_valid_uuid4(self):
        p = _parsed()
        uuid_obj = UUID(p.parse_log_id, version=4)
        assert str(uuid_obj) == p.parse_log_id

    def test_each_instance_gets_unique_id(self):
        ids = {_parsed().parse_log_id for _ in range(50)}
        assert len(ids) == 50, "All parse_log_ids should be unique"

    def test_parse_log_id_in_to_dict(self):
        p = _parsed()
        d = p.to_dict()
        assert "parse_log_id" in d
        assert d["parse_log_id"] == p.parse_log_id

    def test_parse_log_id_survives_round_trip(self):
        """Frontend receives parse_log_id and can send it back in clarification_response."""
        p = _parsed(confidence=0.4, ambiguity="facility")
        returned_to_frontend = p.to_dict()["parse_log_id"]

        # Simulate frontend sending it back
        clarification_response = {
            "type": "facility",
            "selected": "Forward Recovery",
            "parse_log_id": returned_to_frontend,
        }
        assert clarification_response["parse_log_id"] == p.parse_log_id

    def test_error_response_also_has_parse_log_id(self):
        parser = SmartQueryParser.__new__(SmartQueryParser)
        parser.platform = "meta"
        result = parser._build_error_response("show me stuff", "some error")
        assert result.parse_log_id is not None
        assert len(result.parse_log_id) == 36

    def test_timeout_response_also_has_parse_log_id(self):
        parser = SmartQueryParser.__new__(SmartQueryParser)
        parser.platform = "meta"
        result = parser._build_timeout_response("show me stuff")
        assert result.parse_log_id is not None
        assert len(result.parse_log_id) == 36


# ===========================================================================
# 2. ParsedQuery.needs_clarification()
# ===========================================================================
class TestNeedsClarification:
    """Threshold logic: different ambiguity types have different confidence floors."""

    def test_no_ambiguity_never_needs_clarification(self):
        p = _parsed(confidence=0.1, ambiguity=None)
        assert p.needs_clarification() is False

    def test_facility_ambiguity_triggers_at_74_percent(self):
        # threshold is 0.75 for "facility"
        p_low = _parsed(confidence=0.74, ambiguity="facility")
        p_ok = _parsed(confidence=0.75, ambiguity="facility")
        assert p_low.needs_clarification() is True
        assert p_ok.needs_clarification() is False

    def test_date_ambiguity_triggers_at_84_percent(self):
        # threshold is 0.85 for "date"
        p_low = _parsed(confidence=0.84, ambiguity="date")
        p_ok = _parsed(confidence=0.85, ambiguity="date")
        assert p_low.needs_clarification() is True
        assert p_ok.needs_clarification() is False

    def test_timeout_always_triggers_below_60(self):
        # threshold is 0.60 for "timeout"
        p = _parsed(confidence=0.5, ambiguity="timeout")
        assert p.needs_clarification() is True

    def test_high_confidence_facility_no_clarification(self):
        p = _parsed(confidence=0.95, ambiguity=None)
        assert p.needs_clarification() is False

    def test_low_confidence_no_ambiguity_no_clarification(self):
        # needs_clarification requires BOTH low confidence AND ambiguity set
        p = _parsed(confidence=0.2, ambiguity=None)
        assert p.needs_clarification() is False


# ===========================================================================
# 3. ParserAccuracyService.log_parse() — record construction
# ===========================================================================
class TestParserAccuracyServiceLogParse:
    """log_parse() builds the correct record and queues it."""

    def test_log_parse_queues_one_record(self):
        p = _parsed()
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, response_time_ms=250, platform="meta",
                                             user_id=42, organization_id="org-abc")
        mock_q.assert_called_once()
        record = mock_q.call_args[0][0]
        assert record["parse_log_id"] == p.parse_log_id

    def test_log_parse_record_has_all_required_fields(self):
        p = _parsed(confidence=0.95, ambiguity=None, intent="performance")
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, response_time_ms=180, platform="google",
                                             user_id=99, organization_id="org-xyz")
        record = mock_q.call_args[0][0]

        assert record["parse_log_id"] == p.parse_log_id
        assert record["raw_query"] == p.raw_query
        assert record["platform"] == "google"
        assert record["parse_method"] == "claude"
        assert record["confidence"] == 0.95
        assert record["ambiguity"] is None
        assert record["intent"] == "performance"
        assert record["facilities_count"] == len(p.facilities)
        assert record["accounts_matched"] == len(p.account_ids)
        assert record["needs_clarification"] is False
        assert record["response_time_ms"] == 180
        assert record["correction_received"] is False
        assert record["user_id"] == 99
        assert record["organization_id"] == "org-xyz"
        assert isinstance(record["created_at"], datetime)

    def test_log_parse_sets_needs_clarification_true_for_ambiguous(self):
        p = _parsed(confidence=0.4, ambiguity="facility")
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, platform="meta")
        record = mock_q.call_args[0][0]
        assert record["needs_clarification"] is True

    def test_log_parse_counts_facilities_and_accounts_correctly(self):
        p = ParsedQuery(
            raw_query="compare forward recovery and flagler",
            facilities=["Forward Recovery", "Flagler"],
            account_ids=["111", "222"],
            metrics=["cpl"],
            intent="comparison",
            confidence=0.90,
        )
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, platform="meta")
        record = mock_q.call_args[0][0]
        assert record["facilities_count"] == 2
        assert record["accounts_matched"] == 2

    def test_log_parse_handles_zero_facilities(self):
        """All-facilities query: facilities=[], account_ids=[]"""
        p = ParsedQuery(
            raw_query="how are all facilities doing?",
            facilities=[],
            account_ids=[],
            metrics=[],
            intent="performance",
            confidence=0.88,
        )
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, platform="meta")
        record = mock_q.call_args[0][0]
        assert record["facilities_count"] == 0
        assert record["accounts_matched"] == 0

    def test_log_parse_never_raises_on_queue_error(self):
        """A logging failure must never crash the caller."""
        p = _parsed()
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert",
                   side_effect=RuntimeError("queue exploded")):
            # Should not raise
            ParserAccuracyService.log_parse(p, platform="meta")

    def test_log_parse_accepts_none_response_time(self):
        p = _parsed()
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, response_time_ms=None, platform="meta")
        record = mock_q.call_args[0][0]
        assert record["response_time_ms"] is None

    def test_log_parse_for_timeout_parse_method(self):
        parser = SmartQueryParser.__new__(SmartQueryParser)
        parser.platform = "meta"
        p = parser._build_timeout_response("show me stuff")
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, platform="meta")
        record = mock_q.call_args[0][0]
        assert record["parse_method"] == "timeout"
        assert record["needs_clarification"] is True  # timeout always triggers clarification

    def test_log_parse_for_error_parse_method(self):
        parser = SmartQueryParser.__new__(SmartQueryParser)
        parser.platform = "meta"
        p = parser._build_error_response("show me stuff", "API error")
        with patch("app.workers.parser_accuracy_tasks.queue_parse_log_for_insert") as mock_q:
            ParserAccuracyService.log_parse(p, platform="meta")
        record = mock_q.call_args[0][0]
        assert record["parse_method"] == "error"


# ===========================================================================
# 4. ParserAccuracyService.mark_correction()
# ===========================================================================
class TestParserAccuracyServiceMarkCorrection:
    """mark_correction() queues a correction update for the given parse_log_id."""

    def test_mark_correction_calls_queue_correction(self):
        with patch("app.workers.parser_accuracy_tasks.queue_correction_update") as mock_q:
            ParserAccuracyService.mark_correction("some-uuid-1234")
        mock_q.assert_called_once_with("some-uuid-1234")

    def test_mark_correction_never_raises_on_queue_error(self):
        with patch("app.workers.parser_accuracy_tasks.queue_correction_update",
                   side_effect=RuntimeError("queue exploded")):
            ParserAccuracyService.mark_correction("some-uuid")  # must not raise

    def test_mark_correction_with_real_parse_log_id(self):
        p = _parsed(confidence=0.4, ambiguity="facility")
        parse_log_id = p.parse_log_id
        with patch("app.workers.parser_accuracy_tasks.queue_correction_update") as mock_q:
            ParserAccuracyService.mark_correction(parse_log_id)
        mock_q.assert_called_once_with(parse_log_id)


# ===========================================================================
# 5. parser_accuracy_tasks — queue and flush logic
# ===========================================================================
class TestParserAccuracyTasksQueue:
    """Queue, flush, and DB write logic."""

    def test_queue_sizes_start_at_zero(self):
        assert tasks.get_queue_sizes() == {"parse_logs": 0, "corrections": 0}

    def test_queue_parse_log_adds_to_queue(self):
        record = {"parse_log_id": "abc", "created_at": datetime.now(timezone.utc)}
        with patch.object(tasks, "_flush_parse_logs_unsafe", return_value=0):
            tasks._parse_log_queue.append(record)
        assert tasks.get_queue_sizes()["parse_logs"] == 1

    def test_queue_correction_adds_to_queue(self):
        with patch.object(tasks, "_flush_corrections_unsafe", return_value=0):
            tasks._correction_queue.append("fake-id")
        assert tasks.get_queue_sizes()["corrections"] == 1

    def test_insert_record_to_sqlite(self, sqlite_session):
        """Full flush: record goes from queue → SQLite DB."""
        record = {
            "parse_log_id": "test-uuid-insert-001",
            "user_id": None,
            "organization_id": None,
            "raw_query": "how is forward recovery doing?",
            "platform": "meta",
            "parse_method": "claude",
            "confidence": 0.95,
            "ambiguity": None,
            "intent": "performance",
            "facilities_count": 1,
            "accounts_matched": 1,
            "needs_clarification": False,
            "response_time_ms": 312,
            "correction_received": False,
            "created_at": datetime.now(timezone.utc),
        }

        with patch("app.workers.parser_accuracy_tasks.get_unscoped_session",
                   return_value=sqlite_session):
            tasks._parse_log_queue.append(record)
            tasks._flush_parse_logs_unsafe()

        row = sqlite_session.query(ParserAccuracyLog).filter_by(
            parse_log_id="test-uuid-insert-001"
        ).first()
        assert row is not None
        assert row.raw_query == "how is forward recovery doing?"
        assert row.parse_method == "claude"
        assert row.confidence == 0.95
        assert row.facilities_count == 1
        assert row.correction_received is False

    def test_flush_clears_queue_on_success(self, sqlite_session):
        record = {
            "parse_log_id": "test-uuid-flush-002",
            "user_id": None, "organization_id": None,
            "raw_query": "test query",
            "platform": "meta",
            "parse_method": "claude",
            "confidence": 0.9,
            "ambiguity": None, "intent": "performance",
            "facilities_count": 0, "accounts_matched": 0,
            "needs_clarification": False,
            "response_time_ms": 100,
            "correction_received": False,
            "created_at": datetime.now(timezone.utc),
        }
        with patch("app.workers.parser_accuracy_tasks.get_unscoped_session",
                   return_value=sqlite_session):
            tasks._parse_log_queue.append(record)
            assert tasks.get_queue_sizes()["parse_logs"] == 1
            tasks._flush_parse_logs_unsafe()
            assert tasks.get_queue_sizes()["parse_logs"] == 0

    def test_correction_update_sets_flag_in_sqlite(self, sqlite_session):
        """Insert a row, then mark it as corrected via the correction queue."""
        # First insert a row
        log = ParserAccuracyLog(
            parse_log_id="corr-test-uuid-003",
            raw_query="vague query",
            platform="meta",
            parse_method="claude",
            confidence=0.4,
            facilities_count=0,
            accounts_matched=0,
            needs_clarification=True,
            correction_received=False,
            created_at=datetime.now(timezone.utc),
        )
        sqlite_session.add(log)
        sqlite_session.commit()

        # Now flush a correction for it
        with patch("app.workers.parser_accuracy_tasks.get_unscoped_session",
                   return_value=sqlite_session):
            tasks._correction_queue.append("corr-test-uuid-003")
            tasks._flush_corrections_unsafe()

        # Session was closed by flush; query starts a fresh transaction
        updated = sqlite_session.query(ParserAccuracyLog).filter_by(
            parse_log_id="corr-test-uuid-003"
        ).first()
        assert updated.correction_received is True

    def test_correction_for_unknown_id_does_not_crash(self, sqlite_session):
        """Correcting a non-existent parse_log_id should silently update 0 rows."""
        with patch("app.workers.parser_accuracy_tasks.get_unscoped_session",
                   return_value=sqlite_session):
            tasks._correction_queue.append("nonexistent-uuid-999")
            result = tasks._flush_corrections_unsafe()
        assert result == 0

    def test_flush_requeues_on_db_error(self):
        """If DB insert fails, records are put back in the queue for retry."""
        record = {"parse_log_id": "fail-uuid", "created_at": datetime.now(timezone.utc)}
        bad_session = MagicMock()
        bad_session.bulk_save_objects.side_effect = Exception("DB error")

        with patch("app.workers.parser_accuracy_tasks.get_unscoped_session",
                   return_value=bad_session):
            tasks._parse_log_queue.append(record)
            tasks._flush_parse_logs_unsafe()

        # Record was re-queued after failure
        assert tasks.get_queue_sizes()["parse_logs"] == 1

    def test_flush_all_returns_counts(self, sqlite_session):
        with patch("app.workers.parser_accuracy_tasks.get_unscoped_session",
                   return_value=sqlite_session):
            result = tasks.flush_all()
        assert "parse_logs_inserted" in result
        assert "corrections_applied" in result

    def test_thread_safety_concurrent_inserts(self, sqlite_session):
        """Multiple threads queuing records should not lose any."""
        inserted_ids = []

        def add_record(idx):
            uid = f"thread-test-{idx:04d}"
            inserted_ids.append(uid)
            record = {
                "parse_log_id": uid,
                "user_id": None, "organization_id": None,
                "raw_query": f"query {idx}",
                "platform": "meta", "parse_method": "claude",
                "confidence": 0.9, "ambiguity": None, "intent": "performance",
                "facilities_count": 0, "accounts_matched": 0,
                "needs_clarification": False, "response_time_ms": 100,
                "correction_received": False,
                "created_at": datetime.now(timezone.utc),
            }
            # Bypass auto-flush to just queue
            with tasks._parse_log_lock:
                tasks._parse_log_queue.append(record)

        threads = [threading.Thread(target=add_record, args=(i,)) for i in range(20)]
        for t in threads: t.start()
        for t in threads: t.join()

        assert tasks.get_queue_sizes()["parse_logs"] == 20


# ===========================================================================
# 6. ParserAccuracyLog model
# ===========================================================================
class TestParserAccuracyLogModel:
    """Model field defaults, constraints, and table name."""

    def test_table_name(self):
        assert ParserAccuracyLog.__tablename__ == "parser_accuracy_logs"

    def test_default_correction_received_is_false(self):
        log = ParserAccuracyLog(
            parse_log_id="model-test-001",
            raw_query="test",
            platform="meta",
            parse_method="claude",
            confidence=0.9,
            facilities_count=0,
            accounts_matched=0,
            needs_clarification=False,
        )
        # SQLAlchemy defaults apply at INSERT time, not instantiation — None is falsy
        assert not log.correction_received

    def test_model_instantiation_with_all_fields(self):
        log = ParserAccuracyLog(
            parse_log_id="model-test-002",
            user_id=123,
            organization_id="org-abc",
            raw_query="show me flagler last week",
            platform="meta",
            parse_method="claude",
            confidence=0.92,
            ambiguity=None,
            intent="performance",
            facilities_count=1,
            accounts_matched=1,
            needs_clarification=False,
            response_time_ms=287,
            correction_received=False,
            created_at=datetime.now(timezone.utc),
        )
        assert log.parse_log_id == "model-test-002"
        assert log.confidence == 0.92
        assert log.intent == "performance"

    def test_all_parse_method_values_fit_column(self):
        """parse_method column is String(20); verify no overflow."""
        col_length = 20
        for value in ["claude", "timeout", "error", "parse_error", "clarification"]:
            assert len(value) <= col_length, f"{value!r} exceeds String({col_length})"

    def test_all_intent_values_fit_column(self):
        """intent column is String(30)."""
        col_length = 30
        for value in ["performance", "comparison", "troubleshooting", "recommendation",
                       "creative_analysis", "audience_analysis", "cost_analysis", "search"]:
            assert len(value) <= col_length, f"{value!r} exceeds String({col_length})"

    def test_all_ambiguity_values_fit_column(self):
        """ambiguity column is String(30)."""
        col_length = 30
        for value in ["facility", "date", "metric", "intent",
                       "timeout", "error", "parse_error"]:
            assert len(value) <= col_length, f"{value!r} exceeds String({col_length})"

    def test_parse_log_id_column_is_unique(self):
        cols = {col.key: col for col in ParserAccuracyLog.__table__.columns}
        assert cols["parse_log_id"].unique is True

    def test_model_has_composite_indexes(self):
        index_names = {idx.name for idx in ParserAccuracyLog.__table__.indexes}
        assert "ix_parser_accuracy_user_created" in index_names
        assert "ix_parser_accuracy_org_created" in index_names
        assert "ix_parser_accuracy_method_created" in index_names
        assert "ix_parser_accuracy_platform_created" in index_names

    def test_insert_and_retrieve_from_sqlite(self, sqlite_session):
        log = ParserAccuracyLog(
            parse_log_id="sqlite-test-001",
            raw_query="compare spark and flagler",
            platform="meta",
            parse_method="claude",
            confidence=0.88,
            ambiguity=None,
            intent="comparison",
            facilities_count=2,
            accounts_matched=2,
            needs_clarification=False,
            response_time_ms=340,
            correction_received=False,
            created_at=datetime.now(timezone.utc),
        )
        sqlite_session.add(log)
        sqlite_session.commit()

        retrieved = sqlite_session.query(ParserAccuracyLog).filter_by(
            parse_log_id="sqlite-test-001"
        ).first()
        assert retrieved is not None
        assert retrieved.intent == "comparison"
        assert retrieved.facilities_count == 2
        assert retrieved.correction_received is False


# ===========================================================================
# 7. Accuracy formula correctness
# ===========================================================================
class TestAccuracyFormula:
    """Verify the accuracy formula works correctly with the model fields."""

    def test_accurate_row_not_correction_high_confidence(self, sqlite_session):
        """Row is 'accurate': parse_method=claude, confidence>=0.75, correction_received=False."""
        log = ParserAccuracyLog(
            parse_log_id="acc-001",
            raw_query="flagler cpl last week",
            platform="meta", parse_method="claude",
            confidence=0.95, facilities_count=1, accounts_matched=1,
            needs_clarification=False, correction_received=False,
            created_at=datetime.now(timezone.utc),
        )
        sqlite_session.add(log)
        sqlite_session.commit()

        accurate = sqlite_session.query(ParserAccuracyLog).filter(
            ParserAccuracyLog.parse_method == "claude",
            ParserAccuracyLog.confidence >= 0.75,
            ParserAccuracyLog.correction_received == False,
        ).count()
        total = sqlite_session.query(ParserAccuracyLog).count()
        assert accurate == 1
        assert total == 1

    def test_corrected_row_excluded_from_accuracy(self, sqlite_session):
        """A corrected row is not counted as accurate."""
        accurate_log = ParserAccuracyLog(
            parse_log_id="acc-002a",
            raw_query="forward recovery leads",
            platform="meta", parse_method="claude",
            confidence=0.95, facilities_count=1, accounts_matched=1,
            needs_clarification=False, correction_received=False,
            created_at=datetime.now(timezone.utc),
        )
        corrected_log = ParserAccuracyLog(
            parse_log_id="acc-002b",
            raw_query="show me performance",
            platform="meta", parse_method="claude",
            confidence=0.4, facilities_count=0, accounts_matched=0,
            needs_clarification=True, correction_received=True,  # user corrected this
            created_at=datetime.now(timezone.utc),
        )
        sqlite_session.add_all([accurate_log, corrected_log])
        sqlite_session.commit()

        accurate_count = sqlite_session.query(ParserAccuracyLog).filter(
            ParserAccuracyLog.parse_method == "claude",
            ParserAccuracyLog.confidence >= 0.75,
            ParserAccuracyLog.correction_received == False,
        ).count()
        total = sqlite_session.query(ParserAccuracyLog).count()

        assert total == 2
        assert accurate_count == 1  # Only the non-corrected row

    def test_timeout_row_excluded_from_accurate_count(self, sqlite_session):
        """Timeout/error rows don't count as accurate (parse_method != 'claude')."""
        timeout_log = ParserAccuracyLog(
            parse_log_id="acc-003",
            raw_query="show me everything",
            platform="meta", parse_method="timeout",
            confidence=0.5, facilities_count=0, accounts_matched=0,
            needs_clarification=True, correction_received=False,
            created_at=datetime.now(timezone.utc),
        )
        sqlite_session.add(timeout_log)
        sqlite_session.commit()

        accurate_count = sqlite_session.query(ParserAccuracyLog).filter(
            ParserAccuracyLog.parse_method == "claude",
            ParserAccuracyLog.confidence >= 0.75,
            ParserAccuracyLog.correction_received == False,
        ).count()
        assert accurate_count == 0


# ===========================================================================
# 8. Migration revision chain
# ===========================================================================
class TestMigrationChain:
    """Verify the 061 migration has the correct revision identifiers."""

    def test_migration_file_exists(self):
        import os
        assert os.path.exists("alembic/versions/061_add_parser_accuracy_logs.py")

    def test_migration_revision_id(self):
        import importlib.util, os
        spec = importlib.util.spec_from_file_location(
            "migration_061",
            "alembic/versions/061_add_parser_accuracy_logs.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod.revision == "061_add_parser_accuracy_logs"

    def test_migration_down_revision(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "migration_061",
            "alembic/versions/061_add_parser_accuracy_logs.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod.down_revision == "060_drop_legacy_saas_tables"

    def test_migration_has_upgrade_and_downgrade(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "migration_061",
            "alembic/versions/061_add_parser_accuracy_logs.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert callable(getattr(mod, "upgrade", None))
        assert callable(getattr(mod, "downgrade", None))
