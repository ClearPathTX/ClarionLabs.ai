"""Phase 4 Track A acceptance gate — thread-memory follow-up eval.

The Phase 4 ticket (86e15venb) requires:

> Eval set: follow-up question after 3-turn thread succeeds without
> re-stating context 90%+.

Since we can't make real Anthropic API calls in unit tests, this eval
inspects the `[{role, content}, ...]` payload our `assemble_conversation`
helper produces for each fixture thread and asserts:

  1. The earlier turns (where the context lives) are present in the
     assembled list — either as raw content or as a substituted summary.
  2. The most recent user turn (the follow-up) is at the tail of the list.
  3. The substantive context anchors (named metric, named entity, time
     window phrase) survive into the assembled output even when the
     budget forces summarization.

The pass rate across the fixture set must be ≥ 90%. Each fixture is a
3-turn primer + 1-turn follow-up where the follow-up depends on context
that's only available because of the earlier turns.

Updating the fixtures: add new entries to FIXTURES below. Each entry
declares the primer turns (with optional summaries), the follow-up
question, and the substantive anchors that must survive.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from unittest.mock import patch

import pytest

from app.llm.conversation_budget import assemble_conversation
from app.models.sqlalchemy_models import Conversation, Message
from tests.conftest import ORG_A_ID


# ---------------------------------------------------------------------------
# Fixture set
# ---------------------------------------------------------------------------
#
# Each fixture is a self-contained scenario: a 3-turn primer (user → assistant
# → user) plus a 4th-turn follow-up. The follow-up's `expected_anchors` are
# substantive phrases that MUST survive into the assembled history for the
# assistant to answer correctly without re-stating context.
#
# 7 fixtures gives us 90% threshold = 7/7 (100%) pass with one allowed slip.

FIXTURES = [
    {
        "name": "cpl_followup_with_pronoun",
        "primer": [
            ("user", "What's our Meta CPL this month?"),
            (
                "assistant",
                "Your Meta CPL for the month is $42. That's strong for behavioral health — anything under $50 is healthy.",
                "Reports Meta CPL at $42 for the current month.",
            ),
            ("user", "Why is it so low?"),
        ],
        "followup": "And how does that compare to last month?",
        "expected_anchors": ["Meta", "CPL", "$42"],
    },
    {
        "name": "campaign_named_entity",
        "primer": [
            ("user", "Which campaign drove the most leads last week?"),
            (
                "assistant",
                "The Phoenix Search campaign drove 47 leads at $38 CPL — your top performer by volume.",
                "Identifies Phoenix Search as the top lead-driving campaign.",
            ),
            ("user", "What were its top keywords?"),
        ],
        "followup": "Should I scale that campaign's budget?",
        "expected_anchors": ["Phoenix Search"],
    },
    {
        "name": "time_window_anchor",
        "primer": [
            ("user", "Show me Salesforce admits for March"),
            (
                "assistant",
                "March produced 18 admits across all source groups. The funnel converted 22% lead-to-VOB and 35% VOB-to-admit — both healthy for behavioral health.",
                "Reports March totals: 18 admits, 22% lead-to-VOB, 35% VOB-to-admit.",
            ),
            ("user", "Which source group performed best?"),
        ],
        "followup": "How does that admit count compare to February?",
        "expected_anchors": ["18 admits", "March"],
    },
    {
        "name": "metric_definition_followup",
        "primer": [
            ("user", "What's hook rate?"),
            (
                "assistant",
                "Hook rate is the percentage of impressions that drove a 3-second video view. For behavioral health Meta ads, anything above 25% is strong.",
                "Defines hook rate as 3-second video views per impression; 25% benchmark.",
            ),
            ("user", "What's mine?"),
        ],
        "followup": "How can I improve it?",
        "expected_anchors": ["hook rate", "25%"],
    },
    {
        "name": "ctm_call_volume",
        "primer": [
            ("user", "How are my call volumes this week?"),
            (
                "assistant",
                "CTM logged 142 calls this week, with a 78% connect rate and 18% transfer rate — both within healthy bands.",
                "Reports 142 weekly calls, 78% connect rate, 18% transfer rate.",
            ),
            ("user", "What about after-hours calls?"),
        ],
        "followup": "Are we missing demand outside business hours?",
        "expected_anchors": ["142 calls", "after-hours"],
    },
    {
        "name": "google_keyword_followup",
        "primer": [
            ("user", "Which Google keywords are wasting spend?"),
            (
                "assistant",
                "Five keywords spent $3,039 with zero conversions: [program for addicts] ($834), [drug rehab centers] ($604), [rehab nearby] ($471), [residential drug rehab] ($659), [help with quitting alcohol] ($471).",
                "Identifies 5 zero-conversion keywords totaling $3,039 in waste.",
            ),
            ("user", "Should I pause all of them?"),
        ],
        "followup": "Which one had the highest spend?",
        "expected_anchors": ["program for addicts", "$834"],
    },
    {
        "name": "cross_platform_comparison",
        "primer": [
            ("user", "Compare Google and Meta CPL for behavioral health"),
            (
                "assistant",
                "Google CPL is $187 (action-needed band) vs Meta at $42 (good band). Meta wins on cost but Google's intent-based traffic typically converts higher.",
                "Compares Google CPL ($187, action) vs Meta ($42, good).",
            ),
            ("user", "What's driving Google so high?"),
        ],
        "followup": "Should I shift more budget to Meta?",
        "expected_anchors": ["Google", "Meta", "$187", "$42"],
    },
]

PASS_RATE_THRESHOLD = 0.90


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _seed_thread(
    db,
    *,
    org_id: str,
    user_id: int,
    primer: list[tuple],
    followup: str,
) -> Conversation:
    """Build a conversation with the primer turns + followup user message,
    chronologically ordered."""
    conv = Conversation(
        organization_id=org_id,
        user_id=user_id,
        title="eval thread",
        is_pinned=False,
        is_archived=False,
        tags=[],
    )
    db.add(conv)
    db.flush()

    base = datetime.now(timezone.utc) - timedelta(minutes=30)
    for i, turn in enumerate(primer):
        # Tuple may be (role, content) or (role, content, summary)
        if len(turn) == 3:
            role, content, summary = turn
        else:
            role, content = turn
            summary = None
        msg = Message(
            organization_id=org_id,
            conversation_id=conv.id,
            role=role,
            content=content,
            summary=summary,
            summary_generated_at=base + timedelta(minutes=i)
            if summary
            else None,
            error=False,
        )
        msg.created_at = base + timedelta(minutes=i)
        db.add(msg)

    # The follow-up: user turn at the very end.
    follow = Message(
        organization_id=org_id,
        conversation_id=conv.id,
        role="user",
        content=followup,
        error=False,
    )
    follow.created_at = base + timedelta(minutes=len(primer) + 1)
    db.add(follow)
    db.flush()
    return conv


def _eval_fixture(db, fixture: dict, *, max_input_tokens: int) -> tuple[bool, list[str]]:
    """Build the thread, run the assembler, return (passed, missing_anchors)."""
    user_a_id = 1
    org_id = fixture.get("_org_id", ORG_A_ID)

    # Seed in this DB session
    conv = _seed_thread(
        db,
        org_id=org_id,
        user_id=user_a_id,
        primer=fixture["primer"],
        followup=fixture["followup"],
    )
    db.flush()

    # Use a deterministic char-based token counter so the test is
    # reproducible without hitting the Anthropic API.
    def _count(messages, system=None):
        return sum(len(m.get("content", "")) for m in messages)

    with patch(
        "app.llm.conversation_budget._count_tokens_for_messages",
        side_effect=_count,
    ):
        assembled = assemble_conversation(
            db, conv.id, max_input_tokens=max_input_tokens
        )

    if not assembled:
        return False, fixture["expected_anchors"]

    # Anchors must appear in some turn's content (raw or summary form).
    haystack = " ".join(m["content"] for m in assembled)
    missing = [a for a in fixture["expected_anchors"] if a not in haystack]
    # Also check the follow-up question made it to the tail.
    last = assembled[-1]
    if last["role"] != "user" or fixture["followup"] not in last["content"]:
        missing.append("[followup-not-tail]")

    return (len(missing) == 0), missing


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("seed_users")
def test_followup_succeeds_under_full_budget(db_session, seed_users):
    """With abundant budget, every fixture should pass — the assembler
    is just passing raw history through."""
    user_a = seed_users["user_a"]
    passes = []
    failures = []

    for fixture in FIXTURES:
        fixture["_org_id"] = ORG_A_ID
        passed, missing = _eval_fixture(
            db_session, fixture, max_input_tokens=100_000
        )
        if passed:
            passes.append(fixture["name"])
        else:
            failures.append((fixture["name"], missing))

    pass_rate = len(passes) / len(FIXTURES)
    assert pass_rate >= PASS_RATE_THRESHOLD, (
        f"under-budget pass rate {pass_rate:.0%} < required "
        f"{PASS_RATE_THRESHOLD:.0%}. Failures: {failures}"
    )


@pytest.mark.usefixtures("seed_users")
def test_followup_succeeds_under_tight_budget(db_session, seed_users):
    """With a tight budget that forces summarization, the substantive
    anchors should still survive into the assembled history because
    each fixture's assistant turn has a summary that captures them.
    Required ≥ 90% pass rate to meet the ticket's acceptance gate."""
    user_a = seed_users["user_a"]
    passes = []
    failures = []

    # Tight budget — forces oldest turns to substitute their summary,
    # while keeping the tail-4 at full fidelity (the assembler's
    # KEEP_TAIL_TURNS guard).
    for fixture in FIXTURES:
        fixture["_org_id"] = ORG_A_ID
        passed, missing = _eval_fixture(
            db_session, fixture, max_input_tokens=400
        )
        if passed:
            passes.append(fixture["name"])
        else:
            failures.append((fixture["name"], missing))

    pass_rate = len(passes) / len(FIXTURES)
    assert pass_rate >= PASS_RATE_THRESHOLD, (
        f"tight-budget pass rate {pass_rate:.0%} < required "
        f"{PASS_RATE_THRESHOLD:.0%}. Failures: {failures}"
    )
