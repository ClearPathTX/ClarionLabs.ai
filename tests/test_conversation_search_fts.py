"""
Postgres-gated full-text search tests for conversation messages.

These tests require a real Postgres database (the SQLite test path can't run
tsvector + ts_headline). The `pg_db` / `pg_seed` fixtures auto-skip when
`TEST_PG_URL` is not set, so the default `pytest -m "not fts"` invocation
won't try to start them.

Run locally with:
    TEST_PG_URL=postgresql+psycopg2://user:pw@localhost:5432/clarion_test \
        pytest tests/test_conversation_search_fts.py -m fts -v
"""
from __future__ import annotations

import pytest

from app.models.sqlalchemy_models import Conversation, Message
from app.services.conversation_search import search_messages_fts

pytestmark = pytest.mark.fts


def _seed_conversation(
    pg_db,
    *,
    organization_id: str,
    user_id: int,
    title: str,
    message_content: str,
    message_role: str = "user",
) -> tuple[Conversation, Message]:
    conv = Conversation(
        organization_id=organization_id,
        user_id=user_id,
        title=title,
    )
    pg_db.add(conv)
    pg_db.flush()

    msg = Message(
        organization_id=organization_id,
        conversation_id=conv.id,
        role=message_role,
        content=message_content,
    )
    pg_db.add(msg)
    pg_db.commit()
    return conv, msg


def test_search_finds_message_content(pg_db, pg_seed):
    """A multi-word query returns a hit with a <mark>-highlighted snippet."""
    org = pg_seed["org_a"]
    user = pg_seed["user_a"]
    _, msg = _seed_conversation(
        pg_db,
        organization_id=org.id,
        user_id=user.id,
        title="Q1 Review",
        message_content="Reviewing quarterly cash flow analysis for the facility.",
    )

    # Add an unrelated message in the same conversation/user/org so we know
    # the FTS predicate (not just the join) is doing the filtering.
    pg_db.add(
        Message(
            organization_id=org.id,
            conversation_id=msg.conversation_id,
            role="assistant",
            content="Here are some performance benchmarks unrelated to liquidity.",
        )
    )
    pg_db.commit()

    results = search_messages_fts(
        pg_db,
        user_id=user.id,
        org_id=org.id,
        query="cash flow",
    )

    assert len(results) == 1, f"expected 1 hit, got {len(results)}: {results!r}"
    hit = results[0]
    assert hit["message_id"] == msg.id
    assert hit["conversation_id"] == msg.conversation_id
    assert hit["conversation_title"] == "Q1 Review"
    assert hit["role"] == "user"
    assert "<mark>" in hit["snippet"]
    assert hit["rank"] > 0


def test_search_respects_user_isolation(pg_db, pg_seed):
    """User B searching a phrase that only User A's message contains gets 0 hits."""
    org_a = pg_seed["org_a"]
    user_a = pg_seed["user_a"]
    user_b = pg_seed["user_b"]

    _seed_conversation(
        pg_db,
        organization_id=org_a.id,
        user_id=user_a.id,
        title="User A private notes",
        message_content="Reviewing quarterly cash flow analysis for the facility.",
    )

    # Search as user B in their own org.
    results_b = search_messages_fts(
        pg_db,
        user_id=user_b.id,
        org_id=pg_seed["org_b"].id,
        query="cash flow",
    )
    assert results_b == []

    # And as user B impersonating org A (still scoped by user_id) — still 0.
    results_b_cross_org = search_messages_fts(
        pg_db,
        user_id=user_b.id,
        org_id=org_a.id,
        query="cash flow",
    )
    assert results_b_cross_org == []

    # Sanity: user A in their own org sees the hit.
    results_a = search_messages_fts(
        pg_db,
        user_id=user_a.id,
        org_id=org_a.id,
        query="cash flow",
    )
    assert len(results_a) == 1
