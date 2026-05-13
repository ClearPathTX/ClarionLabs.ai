"""Tests for app.llm.conversation_budget — Phase 4 Track A.

Verifies the token-budget assembler:
  - Returns full history when under budget (no substitution)
  - Replaces oldest turns with summary when over budget
  - Falls back to truncated raw content when no summary is available
  - Preserves the most recent N turns at full fidelity even when over budget
  - Handles empty conversations and missing rows gracefully
  - Skips error-flagged rows so failed turns don't corrupt recall
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from unittest.mock import patch

import pytest

from app.llm.conversation_budget import (
    DEFAULT_MAX_INPUT_TOKENS,
    RAW_CONTENT_PREFIX_CHARS,
    assemble_conversation,
)
from app.models.sqlalchemy_models import Conversation, Message
from tests.conftest import ORG_A_ID


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _seed_conversation(
    db,
    *,
    org_id: str,
    user_id: int,
    project_id: Optional[int] = None,
    title: str = "Test conv",
) -> Conversation:
    conv = Conversation(
        organization_id=org_id,
        user_id=user_id,
        project_id=project_id,
        title=title,
        is_pinned=False,
        is_archived=False,
        tags=[],
    )
    db.add(conv)
    db.flush()
    return conv


def _add_turn(
    db,
    conv: Conversation,
    *,
    role: str,
    content: str,
    summary: Optional[str] = None,
    error: bool = False,
    minutes_ago: int = 0,
) -> Message:
    """Persist a single message in the conversation. ``minutes_ago``
    bumps created_at backwards so we can build a chronological set."""
    created = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    msg = Message(
        organization_id=conv.organization_id,
        conversation_id=conv.id,
        role=role,
        content=content,
        summary=summary,
        summary_generated_at=created if summary else None,
        error=error,
    )
    msg.created_at = created
    db.add(msg)
    db.flush()
    return msg


def _mock_count_tokens(per_msg_tokens: int = 100):
    """Patch _count_tokens_for_messages so we can drive the budget walk
    without hitting the real Anthropic API. Returns N tokens per message."""

    def _impl(messages, system=None):
        return sum(per_msg_tokens for _ in messages)

    return patch(
        "app.llm.conversation_budget._count_tokens_for_messages",
        side_effect=_impl,
    )


# ---------------------------------------------------------------------------
# Happy paths
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("seed_users")
def test_empty_conversation_returns_empty_list(db_session, seed_users):
    user_a = seed_users["user_a"]
    conv = _seed_conversation(
        db_session, org_id=ORG_A_ID, user_id=user_a.id
    )
    db_session.commit()

    with _mock_count_tokens(per_msg_tokens=100):
        result = assemble_conversation(db_session, conv.id)

    assert result == []


@pytest.mark.usefixtures("seed_users")
def test_under_budget_returns_full_history(db_session, seed_users):
    """All turns fit — return them as-is, no summarization."""
    user_a = seed_users["user_a"]
    conv = _seed_conversation(
        db_session, org_id=ORG_A_ID, user_id=user_a.id
    )
    _add_turn(db_session, conv, role="user", content="What is CPL?", minutes_ago=10)
    _add_turn(
        db_session,
        conv,
        role="assistant",
        content="CPL is cost per lead.",
        summary="Defines CPL.",
        minutes_ago=9,
    )
    _add_turn(
        db_session, conv, role="user", content="How is mine?", minutes_ago=5
    )
    _add_turn(
        db_session,
        conv,
        role="assistant",
        content="Your CPL is $42.",
        summary="Reports current CPL.",
        minutes_ago=4,
    )
    db_session.commit()

    # Budget of 1000, 100 tokens/msg × 4 msgs = 400 → fits.
    with _mock_count_tokens(per_msg_tokens=100):
        result = assemble_conversation(
            db_session, conv.id, max_input_tokens=1000
        )

    assert len(result) == 4
    # Full content preserved — no summary substitution.
    assert result[0]["content"] == "What is CPL?"
    assert result[1]["content"] == "CPL is cost per lead."
    assert result[2]["content"] == "How is mine?"
    assert result[3]["content"] == "Your CPL is $42."


# ---------------------------------------------------------------------------
# Over-budget summarization
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("seed_users")
def test_over_budget_substitutes_oldest_with_summary(db_session, seed_users):
    """Budget is tight — oldest turns get replaced by their summary."""
    user_a = seed_users["user_a"]
    conv = _seed_conversation(
        db_session, org_id=ORG_A_ID, user_id=user_a.id
    )

    # 8 turns total. Tail 4 are preserved, leading 4 are eligible for summary
    # substitution. With 100 tokens/msg and a 600-token budget, we need to
    # summarize at least 2 of the leading turns to fit (4 tail × 100 = 400,
    # leaving 200 for prefix → max 2 prefix turns at full).
    for i in range(4):
        _add_turn(
            db_session,
            conv,
            role="user" if i % 2 == 0 else "assistant",
            content=f"OLD raw content turn {i} — long enough to mention",
            summary=f"old{i}",  # summaries available for substitution
            minutes_ago=100 - i,
        )
    for i in range(4):
        _add_turn(
            db_session,
            conv,
            role="user" if i % 2 == 0 else "assistant",
            content=f"NEW recent content turn {i + 4}",
            summary=f"new{i + 4}",
            minutes_ago=10 - i,
        )
    db_session.commit()

    # Use a counting wrapper that returns total = sum(content len / 1) so
    # substitution actually changes the count. Real char/4 fallback would
    # do the same; we just simplify the math.
    def _by_content_chars(messages, system=None):
        return sum(len(m.get("content", "")) for m in messages)

    with patch(
        "app.llm.conversation_budget._count_tokens_for_messages",
        side_effect=_by_content_chars,
    ):
        result = assemble_conversation(
            db_session, conv.id, max_input_tokens=200
        )

    # Tail 4 must still be the recent content (fully preserved).
    tail_contents = [r["content"] for r in result[-4:]]
    assert all("NEW recent content" in c for c in tail_contents)

    # At least one early turn must have been substituted to its summary.
    leading_substituted = any(
        r["content"].startswith("old") for r in result[: len(result) - 4]
    )
    assert leading_substituted, "expected at least one summary substitution"


@pytest.mark.usefixtures("seed_users")
def test_over_budget_falls_back_to_truncated_when_no_summary(
    db_session, seed_users
):
    """Old turn has no summary — fall back to truncated raw content,
    never silently drop."""
    user_a = seed_users["user_a"]
    conv = _seed_conversation(
        db_session, org_id=ORG_A_ID, user_id=user_a.id
    )

    long_content = "x" * (RAW_CONTENT_PREFIX_CHARS + 500)
    # First turn: long, NO summary
    _add_turn(
        db_session,
        conv,
        role="user",
        content=long_content,
        summary=None,
        minutes_ago=100,
    )
    # Tail-4 turns to push us over budget
    for i in range(4):
        _add_turn(
            db_session,
            conv,
            role="user" if i % 2 == 0 else "assistant",
            content=f"recent {i}",
            minutes_ago=10 - i,
        )
    db_session.commit()

    def _by_content_chars(messages, system=None):
        return sum(len(m.get("content", "")) for m in messages)

    with patch(
        "app.llm.conversation_budget._count_tokens_for_messages",
        side_effect=_by_content_chars,
    ):
        result = assemble_conversation(
            db_session, conv.id, max_input_tokens=200
        )

    # The leading turn should be truncated, not full-length.
    assert len(result) >= 1
    leading = result[0]
    assert len(leading["content"]) < len(long_content)
    assert leading["content"].endswith("[…]") or len(leading["content"]) <= RAW_CONTENT_PREFIX_CHARS + 10


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("seed_users")
def test_skips_error_flagged_messages(db_session, seed_users):
    """Failed assistant turns (error=True) are excluded from history."""
    user_a = seed_users["user_a"]
    conv = _seed_conversation(
        db_session, org_id=ORG_A_ID, user_id=user_a.id
    )
    _add_turn(db_session, conv, role="user", content="q1", minutes_ago=10)
    _add_turn(
        db_session,
        conv,
        role="assistant",
        content="THIS FAILED",
        error=True,
        minutes_ago=9,
    )
    _add_turn(db_session, conv, role="user", content="q2", minutes_ago=5)
    _add_turn(db_session, conv, role="assistant", content="real reply", minutes_ago=4)
    db_session.commit()

    with _mock_count_tokens(per_msg_tokens=10):
        result = assemble_conversation(
            db_session, conv.id, max_input_tokens=10_000
        )

    contents = [r["content"] for r in result]
    assert "THIS FAILED" not in contents
    assert "q1" in contents
    assert "q2" in contents
    assert "real reply" in contents


@pytest.mark.usefixtures("seed_users")
def test_none_conversation_id_returns_empty(db_session, seed_users):
    """Defensive: caller may pass None; we return [] rather than crash."""
    with _mock_count_tokens(per_msg_tokens=100):
        result = assemble_conversation(db_session, None)  # type: ignore[arg-type]
    assert result == []


@pytest.mark.usefixtures("seed_users")
def test_default_budget_is_used_when_caller_omits(db_session, seed_users):
    """The default cap is sized for production; a small thread should
    pass through untouched."""
    user_a = seed_users["user_a"]
    conv = _seed_conversation(
        db_session, org_id=ORG_A_ID, user_id=user_a.id
    )
    _add_turn(db_session, conv, role="user", content="hi", minutes_ago=5)
    _add_turn(db_session, conv, role="assistant", content="hi back", minutes_ago=4)
    db_session.commit()

    # Even with the production default (52k tokens), a 2-turn chat fits.
    with _mock_count_tokens(per_msg_tokens=50):
        result = assemble_conversation(db_session, conv.id)

    assert len(result) == 2
    assert result[0]["role"] == "user"
    assert result[1]["role"] == "assistant"
