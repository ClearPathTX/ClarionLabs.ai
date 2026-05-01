"""Tests for the email suppression list helpers and the EmailService skip path."""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")

from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.models.sqlalchemy_models import EmailSuppression
from app.services import email_suppression as email_suppression_module
from app.services.email_suppression import add_suppression, is_suppressed


@pytest.fixture
def db_session():
    """Self-contained SQLite session with just the suppression table."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[EmailSuppression.__table__])
    TestSession = sessionmaker(bind=engine)
    session = TestSession()

    # Patch SessionLocal so is_suppressed() uses our test engine.
    with patch.object(email_suppression_module, "SessionLocal", TestSession):
        yield session

    session.close()


class TestIsSuppressed:
    def test_returns_false_for_unknown_address(self, db_session):
        assert is_suppressed("nobody@example.com") is False

    def test_returns_true_after_add(self, db_session):
        add_suppression(db_session, "bounce@example.com", "hard_bounce")
        db_session.commit()
        assert is_suppressed("bounce@example.com") is True

    def test_lookup_is_case_insensitive(self, db_session):
        add_suppression(db_session, "Foo@Example.com", "complaint")
        db_session.commit()
        assert is_suppressed("foo@example.com") is True
        assert is_suppressed("FOO@EXAMPLE.COM") is True

    def test_lookup_strips_whitespace(self, db_session):
        add_suppression(db_session, "spaced@example.com", "complaint")
        db_session.commit()
        assert is_suppressed("  spaced@example.com  ") is True

    def test_returns_false_for_empty_string(self, db_session):
        assert is_suppressed("") is False


class TestAddSuppression:
    def test_inserts_a_row(self, db_session):
        row = add_suppression(db_session, "x@example.com", "hard_bounce", source_event_id="evt-1")
        db_session.commit()
        assert row.email == "x@example.com"
        assert row.reason == "hard_bounce"
        assert row.source_event_id == "evt-1"

    def test_normalizes_email_on_insert(self, db_session):
        row = add_suppression(db_session, "  Mixed@Case.COM  ", "complaint")
        db_session.commit()
        assert row.email == "mixed@case.com"

    def test_idempotent_on_duplicate(self, db_session):
        first = add_suppression(db_session, "dup@example.com", "hard_bounce")
        db_session.commit()
        second = add_suppression(db_session, "DUP@example.com", "complaint")  # different reason, same address
        db_session.commit()
        # Second call returns the existing row, doesn't insert a new one or
        # raise an integrity error.
        assert second.id == first.id
        # The original reason is preserved (no overwrite).
        assert second.reason == "hard_bounce"


class TestEmailServiceSkipsSuppressed:
    """EmailService.send_email must short-circuit when address is suppressed."""

    def test_send_email_returns_false_and_does_not_smtp(self, db_session):
        from app.services.email_service import EmailService

        add_suppression(db_session, "bounced@example.com", "hard_bounce")
        db_session.commit()

        service = EmailService()
        # If send_email tried to actually open an SMTP connection, the test
        # would either hang or fail with a connection error against the
        # default smtp.gmail.com:587 settings — neither happens here because
        # the suppression check short-circuits before any I/O.
        with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
            result = service.send_email(
                to_email="bounced@example.com",
                subject="test",
                body_html="<p>hi</p>",
            )
        assert result is False
        mock_smtp.assert_not_called()

    def test_send_email_proceeds_when_not_suppressed(self, db_session):
        from app.services.email_service import EmailService

        service = EmailService()
        with patch("app.services.email_service.smtplib.SMTP") as mock_smtp:
            mock_smtp.return_value.__enter__.return_value.send_message.return_value = {}
            result = service.send_email(
                to_email="ok@example.com",
                subject="test",
                body_html="<p>hi</p>",
            )
        assert result is True
        mock_smtp.assert_called_once()
