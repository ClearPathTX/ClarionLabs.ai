"""
Mention Service — Test Suite

Tests:
  1. Parse @username mentions → resolve to user IDs
  2. Parse @GroupName mentions → resolve to group members
  3. Unknown @mentions ignored
  4. Deduplication (same user mentioned twice)
  5. Mixed user + group mentions
  6. No @ in content → empty results
  7. Notification dispatch
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-mention-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy import BigInteger
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# ── PostgreSQL type compat for SQLite ─────────────────────────────────────
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(ARRAY, "sqlite")
def _compile_array_sqlite(type_, compiler, **kw):
    return "TEXT"

@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.db.session import Base
from app.models.sqlalchemy_models import (
    User, Organization, OrganizationMember,
    CRMTeamGroup, CRMTeamGroupMember,
    Notification,
)
from app.core.security import get_password_hash

_TEST_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    CRMTeamGroup.__table__,
    CRMTeamGroupMember.__table__,
    Notification.__table__,
]

ORG_ID = "00000000-0000-4000-a000-aaaaaaaa0001"


@pytest.fixture(scope="session")
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, rec):
        dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(bind=engine, tables=_TEST_TABLES)
    yield engine


@pytest.fixture
def db(test_engine):
    Session = sessionmaker(bind=test_engine)
    s = Session()
    yield s
    s.rollback()
    s.execute(text("PRAGMA foreign_keys=OFF"))
    for t in reversed(_TEST_TABLES):
        s.execute(t.delete())
    s.execute(text("PRAGMA foreign_keys=ON"))
    s.commit()
    s.close()


@pytest.fixture
def seed(db):
    org = Organization(id=ORG_ID, name="Test Org", slug="test-org",
                       industry="healthcare", status="active")
    db.add(org)

    alice = User(email="alice@test.com", hashed_password=get_password_hash("pw"),
                 full_name="Alice Smith", is_active=True, role="admin")
    bob = User(email="bob@test.com", hashed_password=get_password_hash("pw"),
               full_name="Bob Jones", is_active=True, role="member")
    carol = User(email="carol@test.com", hashed_password=get_password_hash("pw"),
                 full_name="Carol White", is_active=True, role="member")
    db.add_all([alice, bob, carol])
    db.flush()

    for u in [alice, bob, carol]:
        db.add(OrganizationMember(
            id=f"mem-{u.id}", organization_id=ORG_ID,
            user_id=u.id, role="admin", status="active",
        ))

    # Create a group
    closers = CRMTeamGroup(organization_id=ORG_ID, name="Closers",
                           description="Closer team", created_by_user_id=alice.id)
    db.add(closers)
    db.flush()

    db.add(CRMTeamGroupMember(group_id=closers.id, user_id=alice.id))
    db.add(CRMTeamGroupMember(group_id=closers.id, user_id=bob.id))
    db.commit()

    return {"alice": alice, "bob": bob, "carol": carol, "closers": closers}


class TestParseMentions:
    def test_user_by_full_name(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("Hey @Alice.Smith check this", ORG_ID, db)
        assert len(mentions) == 1
        assert mentions[0]["type"] == "user"
        assert mentions[0]["user_id"] == seed["alice"].id

    def test_user_by_email_prefix(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("cc @carol on this", ORG_ID, db)
        assert len(mentions) == 1
        assert mentions[0]["type"] == "user"
        assert mentions[0]["user_id"] == seed["carol"].id

    def test_group_mention(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("@Closers please review", ORG_ID, db)
        assert len(mentions) == 1
        assert mentions[0]["type"] == "group"
        assert mentions[0]["group_id"] == seed["closers"].id
        assert set(mentions[0]["user_ids"]) == {seed["alice"].id, seed["bob"].id}

    def test_unknown_mention_ignored(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("Hey @nobody check this", ORG_ID, db)
        assert len(mentions) == 0

    def test_no_at_symbol(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("No mentions here", ORG_ID, db)
        assert len(mentions) == 0

    def test_dedup_same_user(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("@alice and @alice again", ORG_ID, db)
        assert len(mentions) == 1

    def test_mixed_user_and_group(self, db, seed):
        from app.services.mention_service import parse_mentions
        mentions = parse_mentions("@Closers and @carol check this", ORG_ID, db)
        assert len(mentions) == 2
        types = {m["type"] for m in mentions}
        assert "group" in types
        assert "user" in types


class TestNotifyMentions:
    @patch("app.services.crm_notification_service.notify_crm_event")
    def test_notifications_dispatched(self, mock_notify, db, seed):
        from app.services.mention_service import parse_and_notify_mentions
        parse_and_notify_mentions(
            db, ORG_ID,
            "@Closers please review this lead",
            sender_name="Admin",
            extra_data={"lead_id": 1},
        )
        # Closers group has alice + bob = 2 notifications
        assert mock_notify.call_count == 2

    @patch("app.services.crm_notification_service.notify_crm_event")
    def test_no_mentions_no_notifications(self, mock_notify, db, seed):
        from app.services.mention_service import parse_and_notify_mentions
        parse_and_notify_mentions(db, ORG_ID, "No mentions", "Admin")
        mock_notify.assert_not_called()
