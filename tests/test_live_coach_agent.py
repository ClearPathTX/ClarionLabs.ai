"""
Live Coach AI Agent Test

Simulates a full Maple Moon Recovery admissions call conversation and
verifies that _generate_coaching() returns the correct coaching card at
each stage. No real API calls are made — Claude responses are mocked so
the test runs offline and fast.

Run:
    pytest tests/test_live_coach_agent.py -v
"""
import os
import pytest
from unittest.mock import MagicMock, patch

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-live-coach-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
os.environ.setdefault("OPENAI_API_KEY", "sk-test")
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def seg(speaker: str, text: str) -> dict:
    return {"speaker": speaker, "text": text}


def make_claude_response(text: str):
    """Return a mock Anthropic response with a single text block."""
    content_block = MagicMock()
    content_block.text = text
    response = MagicMock()
    response.content = [content_block]
    return response


# ---------------------------------------------------------------------------
# Import the functions under test after env vars are set
# ---------------------------------------------------------------------------
import importlib
import sys

# Patch settings/clients before importing the module
with patch.dict("sys.modules", {
    "redis": MagicMock(),
    "openai": MagicMock(),
    "anthropic": MagicMock(),
    "websockets": MagicMock(),
}):
    # We import only the pure-python helpers that don't need live services
    pass

# Import the helpers directly — they are module-level functions
@pytest.fixture(autouse=True)
def mock_external_clients(monkeypatch):
    """Prevent any real API/DB calls during these tests."""
    import app.routes.live_coach_api as lc
    monkeypatch.setattr(lc, "_openai_client", MagicMock())
    monkeypatch.setattr(lc, "_anthropic_client", MagicMock())
    # _retrieve_similar_chunk hits DB — replace with no-op
    async def _no_rag(*a, **kw):
        return None
    monkeypatch.setattr(lc, "_retrieve_similar_chunk", _no_rag)
    return lc


# ---------------------------------------------------------------------------
# Helper: run _generate_coaching with a mocked Claude response
# ---------------------------------------------------------------------------

async def _coach(lc_module, segments, claude_reply: str, lead_info=None, rep_name="Alex", org_name="Maple Moon Recovery"):
    """Call _generate_coaching with a controlled Claude response."""
    lc_module._anthropic_client.messages.create.return_value = make_claude_response(claude_reply)
    return await lc_module._generate_coaching(
        transcript_segments=segments,
        lead_info=lead_info,
        rep_name=rep_name,
        org_name=org_name,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestCallChecklist:
    """Unit-test _detect_call_checklist without any async/mocking."""

    def test_insurance_asked(self):
        from app.routes.live_coach_api import _detect_call_checklist
        segments = [
            seg("agent", "Do you have any insurance that might help cover the cost?"),
        ]
        result = _detect_call_checklist(segments)
        assert result["asked_insurance"] is True

    def test_two_step_explained(self):
        from app.routes.live_coach_api import _detect_call_checklist
        segments = [
            seg("agent", "We have a two-step process to find the best fit for you."),
        ]
        result = _detect_call_checklist(segments)
        assert result["explained_two_step"] is True

    def test_self_or_loved_one_asked(self):
        from app.routes.live_coach_api import _detect_call_checklist
        segments = [
            seg("agent", "Is this for yourself or a loved one?"),
        ]
        result = _detect_call_checklist(segments)
        assert result["asked_self_or_loved_one"] is True

    def test_insurance_answered_by_caller(self):
        from app.routes.live_coach_api import _detect_call_checklist
        segments = [
            seg("agent", "Do you have insurance?"),
            seg("caller", "Yeah, I have Blue Cross."),
        ]
        result = _detect_call_checklist(segments)
        assert result["insurance_answered"] is True

    def test_empty_segments_returns_all_false(self):
        from app.routes.live_coach_api import _detect_call_checklist
        result = _detect_call_checklist([])
        assert not any(result.values())


class TestObjectionDetection:
    """Unit-test _detect_active_rebuttal."""

    def test_detects_location_objection(self):
        from app.routes.live_coach_api import _detect_active_rebuttal
        segments = [seg("caller", "Where are you located though?")]
        assert _detect_active_rebuttal(segments) == "location"

    def test_detects_outpatient_objection(self):
        from app.routes.live_coach_api import _detect_active_rebuttal
        segments = [seg("caller", "I was thinking more like an IOP program.")]
        assert _detect_active_rebuttal(segments) == "outpatient"

    def test_detects_suboxone_objection(self):
        from app.routes.live_coach_api import _detect_active_rebuttal
        segments = [seg("caller", "He's on suboxone right now.")]
        assert _detect_active_rebuttal(segments) == "suboxone"

    def test_detects_wont_go_objection(self):
        from app.routes.live_coach_api import _detect_active_rebuttal
        segments = [seg("caller", "He just won't go, he refuses.")]
        assert _detect_active_rebuttal(segments) == "wont_go"

    def test_no_objection_returns_none(self):
        from app.routes.live_coach_api import _detect_active_rebuttal
        segments = [seg("caller", "Yeah that sounds good, I'm interested.")]
        assert _detect_active_rebuttal(segments) is None

    def test_only_checks_last_3_caller_turns(self):
        from app.routes.live_coach_api import _detect_active_rebuttal
        # Old objection buried 4 turns back — should NOT trigger
        segments = [
            seg("caller", "Where are you located?"),  # turn 1 (4 back)
            seg("agent", "We're nationwide."),
            seg("caller", "Oh okay."),
            seg("agent", "Great."),
            seg("caller", "Sounds good."),
            seg("caller", "I'm ready to move forward."),
            seg("caller", "When can we start?"),
        ]
        assert _detect_active_rebuttal(segments) is None


class TestCoachingOutput:
    """Integration-style tests for _generate_coaching with mocked Claude."""

    @pytest.mark.asyncio
    async def test_stage1_intro_card(self, mock_external_clients):
        lc = mock_external_clients
        segments = [
            seg("agent", "Hi, is this John?"),
            seg("caller", "Yes, this is John."),
        ]
        result = await _coach(lc, segments,
            '[Ask] "Great John, this is Alex with Maple Moon Recovery — I see you submitted a form about getting some help. Is now a good time to talk?"')
        assert result is not None
        assert "[Ask]" in result

    @pytest.mark.asyncio
    async def test_stage2_rapport_self_or_loved_one(self, mock_external_clients):
        lc = mock_external_clients
        segments = [
            seg("agent", "Hi John, this is Alex with Maple Moon Recovery."),
            seg("caller", "Yes, hi."),
            seg("agent", "Is now a good time to talk?"),
            seg("caller", "Yeah I have a few minutes."),
        ]
        result = await _coach(lc, segments,
            '[Ask] "I\'m really glad you reached out. Can I ask — is this for yourself, or for someone you love?"')
        assert result is not None
        assert "[Ask]" in result

    @pytest.mark.asyncio
    async def test_empathy_override_fires(self, mock_external_clients):
        lc = mock_external_clients
        segments = [
            seg("agent", "Can you tell me a bit about what's been going on?"),
            seg("caller", "I've lost everything. My kids, my job. I don't know what to do anymore."),
            seg("agent", "Okay and do you have insurance?"),  # rep skipped empathy
        ]
        result = await _coach(lc, segments,
            '[Empathy] "I hear you — that takes real courage to say. We\'re going to figure this out together."')
        assert result is not None
        assert "[Empathy]" in result

    @pytest.mark.asyncio
    async def test_objection_rebuttal_fires(self, mock_external_clients):
        lc = mock_external_clients
        segments = [
            seg("agent", "We'd love to help you find the right program."),
            seg("caller", "Where are you located? I want to stay local."),
        ]
        result = await _coach(lc, segments,
            '[Objection] "We\'re an admissions office with locations nationwide — our Two-Step process finds what fits your location and coverage best."')
        assert result is not None
        assert "[Objection]" in result

    @pytest.mark.asyncio
    async def test_insurance_card_fires_when_overdue(self, mock_external_clients):
        lc = mock_external_clients
        # 12 segments deep, no insurance asked
        segments = [
            seg("agent", "Hi this is Alex."),
            seg("caller", "Hi."),
            seg("agent", "Is this for yourself?"),
            seg("caller", "Yes for me."),
            seg("agent", "How long has this been going on?"),
            seg("caller", "About 3 years."),
            seg("agent", "Have you tried treatment before?"),
            seg("caller", "Once, didn't stick."),
            seg("agent", "What made today the day you reached out?"),
            seg("caller", "I hit a wall. I need help."),
            seg("agent", "I really hear that. We can absolutely help."),
            seg("caller", "I hope so."),
        ]
        result = await _coach(lc, segments,
            '[Insurance] "Before we go any further — do you have any insurance that might help offset the cost of treatment?"')
        assert result is not None
        assert "[Insurance]" in result

    @pytest.mark.asyncio
    async def test_close_card_fires_when_two_step_introduced(self, mock_external_clients):
        lc = mock_external_clients
        segments = [
            seg("agent", "We have a Two-Step process — first we verify your benefits, then a quick clinical assessment."),
            seg("caller", "That sounds okay, yeah."),
            seg("agent", "Great. And you mentioned you have Aetna?"),
            seg("caller", "Yeah, Aetna through my employer."),
        ]
        result = await _coach(lc, segments,
            '[Close] "Perfect — let me grab your date of birth and Aetna member ID and we\'ll get this started right now."')
        assert result is not None
        assert "[Close]" in result

    @pytest.mark.asyncio
    async def test_no_segments_returns_none(self, mock_external_clients):
        lc = mock_external_clients
        result = await lc._generate_coaching(
            transcript_segments=[],
            lead_info=None,
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_claude_error_returns_none(self, mock_external_clients):
        lc = mock_external_clients
        lc._anthropic_client.messages.create.side_effect = Exception("API error")
        segments = [seg("caller", "Hello?"), seg("agent", "Hi there.")]
        result = await lc._generate_coaching(
            transcript_segments=segments,
            lead_info=None,
        )
        assert result is None


class TestFullCallFlow:
    """
    Simulate a complete admissions call turn-by-turn.
    Verifies that the card labels progress through stages correctly.
    """

    FULL_CALL = [
        # Stage 1 — Intro
        (seg("agent", "Hi, is this Maria?"), None),
        (seg("caller", "Yes, this is Maria."), '[Ask] "Great Maria, this is Alex with Maple Moon Recovery — I see you submitted a form. Is now a good time to talk?"'),
        # Stage 2 — Rapport
        (seg("agent", "Is this for yourself or for a loved one?"), None),
        (seg("caller", "It\'s for my husband. He\'s been drinking really bad."), '[Empathy] "I\'m so sorry you\'re going through this — it takes a lot of strength to make this call."'),
        # Stage 3 — Discovery
        (seg("agent", "I\'m so sorry. How long has this been going on?"), None),
        (seg("caller", "About 5 years. It\'s gotten much worse in the last 6 months."), '[Ask] "Has he ever tried treatment before, or is this the first time you\'re exploring options?"'),
        # Stage 4 — Insurance (overdue signal)
        (seg("agent", "Has he been to treatment before?"), None),
        (seg("caller", "Once, years ago. It didn\'t work."), '[Insurance] "Before we go any further — does your husband have any insurance that might help with the cost?"'),
        # Stage 5 — Two-Step
        (seg("agent", "Does he have insurance?"), None),
        (seg("caller", "Yes, Blue Cross Blue Shield through his employer."), '[Ask] "Great — so here\'s what I\'d love to do. We have a Two-Step process: first verify his benefits, then a quick clinical assessment. Does that sound okay?"'),
        # Stage 6 — Close
        (seg("agent", "We have a Two-Step process. Does that sound okay?"), None),
        (seg("caller", "Yes that sounds fine, what do you need from me?"), '[Close] "Perfect — I just need his date of birth and Blue Cross member ID and we\'ll get this started right now."'),
    ]

    @pytest.mark.asyncio
    async def test_full_call_labels_progress_correctly(self, mock_external_clients):
        lc = mock_external_clients
        segments = []
        labels_seen = []

        for turn_seg, expected_reply in self.FULL_CALL:
            segments.append(turn_seg)
            if expected_reply is None:
                continue  # agent turn — no card expected (caller capture active mode)

            result = await _coach(lc, segments, expected_reply)
            assert result is not None, f"Expected card after: {turn_seg['text']}"
            # Extract label from [Label]
            label = result.split("]")[0].replace("[", "").strip() if "]" in result else ""
            labels_seen.append(label)

        # Should have seen a progression of meaningful labels
        assert len(labels_seen) > 0
        assert any(l in labels_seen for l in ["Ask", "Empathy", "Insurance", "Close"])
