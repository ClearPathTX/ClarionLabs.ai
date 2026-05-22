"""Tests for the Command Center hero — endpoints + task helpers (v2.3).

Scope is deliberately tight:
  - Route shape contracts (the JSON the frontend depends on).
  - Empty-state branches in each endpoint.
  - Pure-Python helpers in the Celery tasks (chip builder, brief response
    parsing, ads-insights merging, module-briefs payload shape).
  - Validation that the v2.1+ chip set lives where the API contract says
    it does (Spend, Meta CPM, Google CPL, Conversions, Active Campaigns).
  - v2.3: module-briefs empty payload is the 3-key map shape, headline-
    metric coercion handles list/dict/string/None.

Heavy SQL aggregation paths are exercised by manual end-to-end against
the real database (per the plan's verification section). Mocking out the
SQL queries here would test the mock surface, not the code.

Run with:
  pytest tests/test_command_center.py -v
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Pure-Python helper tests — no DB, no FastAPI, no Celery.
# ---------------------------------------------------------------------------


def test_build_chip_disconnected_short_circuits_to_connect_prompt():
    """Disconnected sources should never expose a value/delta — only a CTA."""
    from app.workers.state_of_business_tasks import _build_chip

    chip = _build_chip(
        key="meta_cpm",
        source="meta",
        connected=False,
        value=0,
        prior=None,
        kind="currency",
        label="Meta CPM",
        seed_question="ignored",
    )
    assert chip["state"] == "disconnected"
    assert "Meta" in chip["connect_prompt"]
    assert chip["connect_path"].startswith("/")
    assert "value" not in chip
    assert "delta_pct" not in chip


def test_build_chip_ready_computes_delta_direction():
    """Delta direction is bucketed: up / down / flat (with 0.5pp dead-zone)."""
    from app.workers.state_of_business_tasks import _build_chip

    up = _build_chip(
        key="spend", source="ads", connected=True,
        value=110, prior=100, kind="currency", label="Spend",
        seed_question="q",
    )
    assert up["delta_dir"] == "up"
    assert up["delta_pct"] == 10.0

    down = _build_chip(
        key="spend", source="ads", connected=True,
        value=90, prior=100, kind="currency", label="Spend",
        seed_question="q",
    )
    assert down["delta_dir"] == "down"
    assert down["delta_pct"] == -10.0

    flat = _build_chip(
        key="spend", source="ads", connected=True,
        value=100.1, prior=100, kind="currency", label="Spend",
        seed_question="q",
    )
    assert flat["delta_dir"] == "flat"

    no_baseline = _build_chip(
        key="active_campaigns", source="ads", connected=True,
        value=14, prior=None, kind="count", label="Active Campaigns",
        seed_question="q",
    )
    # Snapshot metric — no delta computed.
    assert no_baseline["delta_pct"] is None
    assert no_baseline["delta_dir"] == "flat"


# ---------------------------------------------------------------------------
# Brief task — JSON parsing + validation
# ---------------------------------------------------------------------------


def test_brief_claude_response_parses_clean_json():
    """The brief parser should accept clean JSON and reject malformed/incomplete."""
    from app.workers.clarion_brief_tasks import _call_claude_for_brief

    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=json.dumps({
        "severity": "watch",
        "headline": "Meta CPM up 12% week over week",
        "body": "CPM rose from $18 to $20.16 across 14 campaigns. Brand video creative is fatiguing.",
        "seed_question": "Why is Meta CPM trending up?",
        "related_module": "meta",
        "related_module_path": "/meta-dashboard",
    }))]

    with patch("app.workers.clarion_brief_tasks.settings") as mock_settings, \
         patch("anthropic.Anthropic") as mock_anthropic:
        mock_settings.ANTHROPIC_API_KEY = "fake-key"
        mock_settings.ANTHROPIC_MODEL = "claude-sonnet-4-5-20250929"
        mock_anthropic.return_value.messages.create.return_value = fake_response

        result = _call_claude_for_brief({"funnel": {"leads": 10}}, "Acme")

    assert result is not None
    assert result["severity"] == "watch"
    assert result["headline"].startswith("Meta CPM")
    assert result["related_module"] == "meta"


def test_brief_rejects_invalid_severity():
    """The parser must reject severities outside the allowed enum."""
    from app.workers.clarion_brief_tasks import _call_claude_for_brief

    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=json.dumps({
        "severity": "critical",  # Not in enum.
        "headline": "Test",
        "body": "Test body.",
        "seed_question": "q?",
    }))]

    with patch("app.workers.clarion_brief_tasks.settings") as mock_settings, \
         patch("anthropic.Anthropic") as mock_anthropic:
        mock_settings.ANTHROPIC_API_KEY = "fake-key"
        mock_settings.ANTHROPIC_MODEL = "x"
        mock_anthropic.return_value.messages.create.return_value = fake_response
        assert _call_claude_for_brief({}, "Acme") is None


def test_brief_handles_fenced_json():
    """Some models wrap JSON in ```json fences. Parser should tolerate that."""
    from app.workers.clarion_brief_tasks import _call_claude_for_brief

    fenced = "```json\n" + json.dumps({
        "severity": "info",
        "headline": "Steady week",
        "body": "Funnel held.",
        "seed_question": "What's the most interesting thing in my data?",
    }) + "\n```"
    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=fenced)]

    with patch("app.workers.clarion_brief_tasks.settings") as mock_settings, \
         patch("anthropic.Anthropic") as mock_anthropic:
        mock_settings.ANTHROPIC_API_KEY = "fake-key"
        mock_settings.ANTHROPIC_MODEL = "x"
        mock_anthropic.return_value.messages.create.return_value = fake_response
        result = _call_claude_for_brief({}, "Acme")
        assert result is not None
        assert result["severity"] == "info"


def test_brief_skips_when_no_api_key():
    """No ANTHROPIC_API_KEY → return None, don't crash, don't try to call."""
    from app.workers.clarion_brief_tasks import _call_claude_for_brief

    with patch("app.workers.clarion_brief_tasks.settings") as mock_settings:
        mock_settings.ANTHROPIC_API_KEY = ""
        assert _call_claude_for_brief({}, "Acme") is None


# ---------------------------------------------------------------------------
# Endpoint shape contracts — the JSON the frontend types against.
# ---------------------------------------------------------------------------


def test_state_of_business_empty_payload_shape():
    """The empty-state payload has the exact shape the frontend expects.

    v2.2: starters cap is 6 (was 4) and each carries a `source` field.
    v2.3: response also carries `module_metrics` (empty dict in empty-state)
    so the frontend can safely `?.[id]` into it without null checks."""
    from app.routes.command_center_api import _empty_state_of_business

    payload = _empty_state_of_business()
    assert set(payload.keys()) == {
        "computed_at", "window_days", "connections", "chips", "starters",
        "module_metrics",
        # Epic 12 Phase 3.4 — empty payload now carries the resolved
        # facility scope so the frontend can render the facility label
        # even when there's no data yet.
        "facility_scope",
    }
    assert payload["module_metrics"] == {}
    assert payload["window_days"] == 7
    assert payload["chips"] == []
    # Connections include all four sources, all False.
    assert set(payload["connections"].keys()) == {
        "meta", "googleads", "salesforce", "ctm"
    }
    assert all(v is False for v in payload["connections"].values())
    # v2.2 ships 6 fallback starters with source attribution.
    assert len(payload["starters"]) == 6
    valid_sources = {"META", "GOOGLE", "BRIEF", "PIPELINE", "OPS"}
    for s in payload["starters"]:
        assert {"label", "prompt", "icon", "source"}.issubset(s.keys())
        assert s["source"] in valid_sources, (
            f"fallback starter {s['label']!r} has invalid source {s['source']!r}"
        )


def test_state_of_business_chip_set_is_ads_focused():
    """The v2.1 chip builder must produce ads-themed chips, not funnel chips.

    Drives the regression-prevention story: if anyone re-adds Leads/VOBs/
    Admits/Pipeline to the ribbon, this test fails loudly.
    """
    from app.workers.state_of_business_tasks import compute_state_of_business

    # Stub the org-scoped session so compute_state_of_business runs without
    # needing a live DB. We don't care about the underlying values — only
    # that the chip keys + connect-prompt sources match the v2.1 contract.
    # We patch get_org_scoped_session itself rather than mocking every SQL
    # invocation; the helper needs to hand back a session-like object that
    # supports .execute().scalar(), .fetchone()[0], and .close().
    fake_session = MagicMock()
    fake_session.execute.return_value.scalar.return_value = 0
    fake_session.execute.return_value.fetchone.return_value = (0, 0, 0, 0)

    with patch(
        "app.workers.state_of_business_tasks.get_org_scoped_session",
        return_value=fake_session,
    ):
        payload = compute_state_of_business("00000000-0000-4000-a000-000000000001")

    chip_keys = [c["key"] for c in payload["chips"]]
    # v2.1 chip set, in this exact order:
    assert chip_keys == [
        "spend", "meta_cpm", "google_cpl", "conversions", "active_campaigns"
    ]
    # The legacy funnel chips MUST be gone.
    for legacy in ("leads", "vobs", "admits", "pipeline"):
        assert legacy not in chip_keys, f"legacy chip '{legacy}' should not be in v2.1"


# Note: v2.2 dropped the /overnight-brief endpoint + _empty_brief() helper.
# The Brief panel was removed from the hero. clarion_brief_tasks.py and
# clarion_briefs table remain in place (cheap to leave; lets us bring the
# panel back without re-migrating), so the brief Claude-parsing tests
# above are still meaningful — they just guard a function nothing reads.


# ---------------------------------------------------------------------------
# Ads Insights — empty-state shape + JSONB coercion + merge helper
# ---------------------------------------------------------------------------


def test_ads_insights_empty_payload_shape():
    """Empty-state payload still has the keys the frontend reads, so the
    component can render the CTA without null-checks throwing.

    `takeaway_id` / `takeaway_ids` were added when the analyst grounding
    contract landed — the dashboard signal preview reads them when the
    user clicks "Ask Clarion" on a top-insight or top-action card and
    forwards the id as `?context_takeaway_id=` on the URL."""
    from app.routes.command_center_api import _empty_ads_insights

    payload = _empty_ads_insights()
    expected = {
        "state", "report_type", "generated_at", "period_start",
        "period_end", "model_used", "insights", "recommended_actions",
        "takeaway_id", "takeaway_ids",
    }
    assert set(payload.keys()) == expected
    assert payload["state"] == "empty"
    assert payload["report_type"] is None
    assert payload["insights"] == []
    assert payload["recommended_actions"] == []
    assert payload["takeaway_id"] is None
    assert payload["takeaway_ids"] == {"google": None, "meta": None}


def test_coerce_jsonb_list_handles_string_list_none_garbage():
    """JSONB columns may come back as parsed lists OR strings depending on
    driver. The coerce helper must normalize all reasonable inputs to a list
    and reject garbage rather than crash."""
    from app.routes.command_center_api import _coerce_jsonb_list

    sample = [{"category": "x", "title": "y"}]
    assert _coerce_jsonb_list(sample) == sample
    assert _coerce_jsonb_list(json.dumps(sample)) == sample
    assert _coerce_jsonb_list(None) == []
    assert _coerce_jsonb_list("not json") == []
    # JSON object (not array) should normalize to []
    assert _coerce_jsonb_list('{"not": "a list"}') == []
    assert _coerce_jsonb_list(42) == []


def test_tag_platform_prefixes_category_when_missing():
    """_tag_platform should prefix `<PLATFORM> · ` to category when not
    already present, but leave already-tagged items alone."""
    from app.routes.command_center_api import _tag_platform

    items = [
        {"category": "Spend", "title": "A"},
        {"category": "META · Spend", "title": "B"},  # already tagged
        {"category": "", "title": "C"},
    ]
    out = _tag_platform(items, "Meta")
    assert out[0]["category"] == "META · Spend"
    assert out[1]["category"] == "META · Spend"  # unchanged
    assert out[2]["category"] == "META"


def test_interleave_round_robins_two_lists():
    """_interleave should take items from both lists in alternating order
    and tolerate uneven lengths."""
    from app.routes.command_center_api import _interleave

    a = [{"x": 1}, {"x": 2}, {"x": 3}]
    b = [{"y": 1}, {"y": 2}]
    merged = _interleave(a, b)
    assert merged == [
        {"x": 1}, {"y": 1}, {"x": 2}, {"y": 2}, {"x": 3}
    ]


# ---------------------------------------------------------------------------
# Starter task — JSON parsing + structure validation
# ---------------------------------------------------------------------------


def test_starters_parses_six_clean_starters_with_source():
    """A well-formed 6-starter response should round-trip through the parser
    with the v2.2 `source` field populated and validated."""
    from app.workers.clarion_starter_tasks import _call_claude_for_starters

    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=json.dumps({
        "starters": [
            {"label": "Why is Meta CPM up?",      "prompt": "Why is Meta CPM up this week?",                 "icon": "trending-up",   "source": "META"},
            {"label": "Where can I scale?",       "prompt": "Where can I scale spend safely?",               "icon": "target",        "source": "GOOGLE"},
            {"label": "Show today's calls",       "prompt": "Show today's call activity by source.",         "icon": "phone-call",    "source": "OPS"},
            {"label": "Pause underperformers",    "prompt": "Which campaigns to pause this week?",           "icon": "pause",         "source": "META"},
            {"label": "Lead-to-VOB rate",         "prompt": "How is lead-to-VOB conversion trending?",       "icon": "users",         "source": "PIPELINE"},
            {"label": "Most urgent thing",        "prompt": "What's the most urgent thing in my data?",      "icon": "alert-octagon", "source": "BRIEF"},
        ]
    }))]
    fake_brief_row = ("watch", "Headline", "Body.", "Why is X?")

    with patch("app.workers.clarion_starter_tasks.settings") as mock_settings, \
         patch("anthropic.Anthropic") as mock_anthropic:
        mock_settings.ANTHROPIC_API_KEY = "fake"
        mock_settings.ANTHROPIC_MODEL = "x"
        mock_anthropic.return_value.messages.create.return_value = fake_response

        result = _call_claude_for_starters(fake_brief_row, {"chips": []}, "Acme")

    assert result is not None
    assert len(result) == 6
    valid_sources = {"META", "GOOGLE", "BRIEF", "PIPELINE", "OPS"}
    for s in result:
        assert s["label"]
        assert s["prompt"]
        assert s["icon"]
        assert s["source"] in valid_sources


def test_starters_invalid_source_normalizes_to_none():
    """Sources outside the enum should be coerced to None rather than
    crashing, so a misbehaving model can't break starter generation."""
    from app.workers.clarion_starter_tasks import _call_claude_for_starters

    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=json.dumps({
        "starters": [
            {"label": f"Q{i}", "prompt": f"prompt {i}", "icon": "sparkles",
             "source": "BOGUS_SOURCE" if i == 0 else "META"}
            for i in range(6)
        ]
    }))]

    with patch("app.workers.clarion_starter_tasks.settings") as mock_settings, \
         patch("anthropic.Anthropic") as mock_anthropic:
        mock_settings.ANTHROPIC_API_KEY = "fake"
        mock_settings.ANTHROPIC_MODEL = "x"
        mock_anthropic.return_value.messages.create.return_value = fake_response
        result = _call_claude_for_starters(("info", "h", "b", "q?"), None, "Acme")

    assert result is not None
    assert len(result) == 6
    # First starter had an invalid source — should land as None.
    assert result[0]["source"] is None
    # Rest should still carry valid sources.
    assert all(s["source"] == "META" for s in result[1:])


def test_starters_rejects_wrong_count():
    """Anything other than exactly 6 starters returns None → falls back to
    the static starter set."""
    from app.workers.clarion_starter_tasks import _call_claude_for_starters

    fake_response = MagicMock()
    fake_response.content = [MagicMock(text=json.dumps({
        "starters": [{"label": "x", "prompt": "y", "icon": "z", "source": "META"}]  # only 1
    }))]

    with patch("app.workers.clarion_starter_tasks.settings") as mock_settings, \
         patch("anthropic.Anthropic") as mock_anthropic:
        mock_settings.ANTHROPIC_API_KEY = "fake"
        mock_settings.ANTHROPIC_MODEL = "x"
        mock_anthropic.return_value.messages.create.return_value = fake_response
        assert _call_claude_for_starters(None, None, "Acme") is None


def test_starters_returns_none_with_no_grounding_signal():
    """If there's no brief AND no state-of-business cache, skip the LLM call
    and return None so the fallback starters render."""
    from app.workers.clarion_starter_tasks import _call_claude_for_starters

    with patch("app.workers.clarion_starter_tasks.settings") as mock_settings:
        mock_settings.ANTHROPIC_API_KEY = "fake"
        # No anthropic patch — if the code reached the API call we'd get an
        # error. The early return prevents that.
        result = _call_claude_for_starters(brief_row=None, sob=None, org_name="Acme")
        assert result is None


# ---------------------------------------------------------------------------
# Connect-prompt mapping — guards against silent typos in the lookup tables
# ---------------------------------------------------------------------------


def test_connect_prompt_known_sources():
    from app.workers.state_of_business_tasks import _connect_prompt, _connect_path

    for source in ("ads", "meta", "googleads", "salesforce", "ctm", "ben"):
        prompt = _connect_prompt(source)
        path = _connect_path(source)
        assert prompt and isinstance(prompt, str)
        assert path and path.startswith("/")


def test_connect_prompt_unknown_source_falls_back():
    from app.workers.state_of_business_tasks import _connect_prompt, _connect_path

    assert "Connect" in _connect_prompt("totally-made-up")
    assert _connect_path("totally-made-up").startswith("/")


# ---------------------------------------------------------------------------
# v2.3 — Module Briefs
# ---------------------------------------------------------------------------


def test_module_briefs_empty_payload_shape():
    """The empty-state map is always the same 3 keys, all None. The frontend
    treats null per slot as 'no fresh brief; default green dot'."""
    from app.routes.command_center_api import _empty_module_briefs

    payload = _empty_module_briefs()
    assert set(payload.keys()) == {"meta", "googleads", "ctm"}
    assert all(v is None for v in payload.values())


def test_coerce_headline_metric_round_trips_dict_string_none_garbage():
    """JSONB columns may come back as dicts, JSON strings, or None.
    Garbage (lists, ints, malformed JSON) coerces to None safely."""
    from app.routes.command_center_api import _coerce_headline_metric

    sample = {"value": 19.10, "prefix": "$", "suffix": None, "label": "CPM"}
    assert _coerce_headline_metric(sample) == sample
    assert _coerce_headline_metric(json.dumps(sample)) == sample
    assert _coerce_headline_metric(None) is None
    assert _coerce_headline_metric("not json") is None
    # JSON array → not a dict → None
    assert _coerce_headline_metric('["a", "b"]') is None
    # Int / unrelated types → None
    assert _coerce_headline_metric(42) is None


def test_module_briefs_compute_headline_metric_per_module():
    """The brief task's headline-metric helper must produce the right shape
    per module — Meta=CPM, Google=CPL, CTM=calls today. Skips when the
    snapshot has no relevant number."""
    from app.workers.clarion_brief_tasks import _compute_headline_metric

    meta_metric = _compute_headline_metric({"cpm": 19.10}, "meta")
    assert meta_metric == {"value": 19.10, "prefix": "$", "suffix": None, "label": "CPM"}

    google_metric = _compute_headline_metric({"cpl": 138.5}, "googleads")
    assert google_metric == {"value": 138.5, "prefix": "$", "suffix": None, "label": "CPL"}

    ctm_metric = _compute_headline_metric({"calls_today": 212}, "ctm")
    assert ctm_metric == {"value": 212, "prefix": None, "suffix": None, "label": "calls today"}

    # Unknown module → None.
    assert _compute_headline_metric({"anything": 1}, "synth") is None
    # Empty snapshot → None per module.
    assert _compute_headline_metric({}, "meta") is None
    assert _compute_headline_metric({}, "googleads") is None
    # Google with zero conversions → None (no CPL).
    assert _compute_headline_metric({"cpl": 0}, "googleads") is None


# ---------------------------------------------------------------------------
# v2.4 — non-blocking miss path + Postgres snapshot fallback
# ---------------------------------------------------------------------------


def test_state_of_business_snapshot_fallback_returns_dict_payload():
    """When Redis is cold but command_center_snapshots has a row, the helper
    returns the parsed payload."""
    from app.routes.command_center_api import _read_state_of_business_snapshot

    fake_db = MagicMock()
    payload = {"chips": [], "module_metrics": {}, "computed_at": "2026-04-29T00:00:00Z"}
    fake_db.execute.return_value.fetchone.return_value = (payload,)

    out = _read_state_of_business_snapshot(fake_db, "org-1")
    assert out == payload


def test_state_of_business_snapshot_fallback_handles_string_jsonb():
    """Some drivers return JSONB as a string; the helper should still parse it."""
    from app.routes.command_center_api import _read_state_of_business_snapshot

    fake_db = MagicMock()
    payload = {"chips": [], "module_metrics": {}}
    fake_db.execute.return_value.fetchone.return_value = (json.dumps(payload),)

    out = _read_state_of_business_snapshot(fake_db, "org-1")
    assert out == payload


def test_state_of_business_snapshot_fallback_returns_none_when_empty():
    """No row → None. The endpoint will fall through to the warming path."""
    from app.routes.command_center_api import _read_state_of_business_snapshot

    fake_db = MagicMock()
    fake_db.execute.return_value.fetchone.return_value = None

    assert _read_state_of_business_snapshot(fake_db, "org-1") is None


def test_state_of_business_snapshot_fallback_swallows_db_errors():
    """A failure reading the snapshot must never break the endpoint — return None
    so the caller can fall through to the empty-warming payload."""
    from app.routes.command_center_api import _read_state_of_business_snapshot

    fake_db = MagicMock()
    fake_db.execute.side_effect = Exception("connection blew up")

    assert _read_state_of_business_snapshot(fake_db, "org-1") is None


def test_enqueue_async_refresh_swallows_celery_failures():
    """A Celery import or apply_async failure is non-fatal — the API endpoint
    must never raise to the user just because the worker can't be queued."""
    from app.routes.command_center_api import _enqueue_async_refresh

    # If Celery isn't available, the import fails. The function should return
    # cleanly without raising.
    with patch(
        "app.workers.state_of_business_tasks.refresh_state_of_business_cache",
        new=MagicMock(side_effect=Exception("queue down")),
    ):
        # Should not raise.
        _enqueue_async_refresh("org-1")
