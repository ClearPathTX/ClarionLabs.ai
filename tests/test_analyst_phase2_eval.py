"""
Phase 2 Acceptance Eval — gating test for the Phase 2 rollout.

The ticket (86e15vcg4) calls out 20+ representative queries showing correct
template selection as the hard acceptance criterion. This test loads a
curated eval set and runs the classifier against each query, then asserts:

  1. Overall pass-rate >= 0.85 (85%) — wrong classifications burn user trust.
  2. Per-intent recall >= 0.70 — no single intent collapses (which would
     make that template unreachable).

On failure, prints a confusion matrix to stdout for debugging.

The eval suite is designed to be added to over time — schema in
`tests/fixtures/phase2_query_eval.json` is intentionally flat + extensible.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

# Ensure project root is on sys.path so `app...` imports resolve when running
# this file directly (e.g. `python -m pytest tests/test_analyst_phase2_eval.py`).
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Match the env-var setup used by tests/test_query_classifier.py and
# tests/conftest.py so app.core.config loads without real secrets.
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-phase2-eval-tests-min-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")
# Belt-and-suspenders: hard-disable the LLM fallback so this eval tests the
# heuristic alone. Phase 2's gating criterion is the heuristic's recall.
os.environ["ANALYST_PHASE2_LLM_FALLBACK"] = "0"

import pytest  # noqa: E402

from app.llm.query_classifier import classify_query  # noqa: E402
from app.llm.block_schemas import QueryIntent  # noqa: E402


def _run(coro):
    """Run an async coroutine in a fresh event loop.

    We don't rely on pytest-asyncio because some dev/runtime environments
    (notably the production-style backend container) don't install it. This
    matches the pattern in tests/test_query_classifier.py.
    """
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

# Paths
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "phase2_query_eval.json"

# Hard gates (ticket acceptance criteria)
MIN_OVERALL_PASS_RATE = 0.85
MIN_PER_INTENT_RECALL = 0.70


@pytest.fixture(scope="module")
def eval_set():
    with open(FIXTURE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _format_confusion_matrix(rows: list[dict]) -> str:
    """Render a markdown-table confusion matrix.

    rows: list of {expected, actual, message, id} dicts.
    """
    intents: list[QueryIntent] = ["comparison", "trend", "diagnostic", "kpi_check", "how_to", "unknown"]
    matrix = defaultdict(lambda: Counter())
    for r in rows:
        matrix[r["expected"]][r["actual"]] += 1

    header = "expected \\ actual | " + " | ".join(intents)
    sep = "---|" + "|".join(["---"] * len(intents))
    body = []
    for exp in intents:
        cells = [str(matrix[exp][act]) for act in intents]
        body.append(f"{exp} | " + " | ".join(cells))
    return "\n".join([header, sep, *body])


def test_phase2_classifier_eval(eval_set):
    """Run the classifier across all eval queries and gate on pass-rates."""
    if not eval_set:
        pytest.fail("Eval fixture is empty")

    async def _classify_all():
        return [await classify_query(q["message"]) for q in eval_set]

    classifications = _run(_classify_all())

    results = []
    for q, result in zip(eval_set, classifications):
        results.append({
            "id": q["id"],
            "message": q["message"],
            "expected": q["expected_intent"],
            "actual": result.intent,
            "confidence": result.confidence,
            "signals": result.signals,
            "source": result.source,
            "passed": result.intent == q["expected_intent"],
        })

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    pass_rate = passed / total if total else 0.0

    # Per-intent recall: of all queries whose true label is X, what fraction did we get right?
    per_intent_total: dict = Counter()
    per_intent_correct: dict = Counter()
    for r in results:
        per_intent_total[r["expected"]] += 1
        if r["passed"]:
            per_intent_correct[r["expected"]] += 1
    per_intent_recall = {
        intent: (per_intent_correct[intent] / per_intent_total[intent]) if per_intent_total[intent] else 0.0
        for intent in per_intent_total
    }

    failures = [r for r in results if not r["passed"]]
    if failures or pass_rate < MIN_OVERALL_PASS_RATE or any(v < MIN_PER_INTENT_RECALL for v in per_intent_recall.values()):
        # Always print the diagnostic on any deviation, even if gates pass.
        print("\n=== Phase 2 Classifier Eval ===")
        print(f"Overall: {passed}/{total} = {pass_rate:.1%}")
        print("\nPer-intent recall:")
        for intent, recall in sorted(per_intent_recall.items()):
            print(f"  {intent}: {recall:.1%} ({per_intent_correct[intent]}/{per_intent_total[intent]})")
        print("\nFailures:")
        for r in failures:
            print(f"  [{r['id']}] expected={r['expected']} actual={r['actual']} (conf={r['confidence']:.2f}, src={r['source']})")
            print(f"    > {r['message']}")
        print("\nConfusion matrix:")
        print(_format_confusion_matrix(results))

    # Hard gates
    assert pass_rate >= MIN_OVERALL_PASS_RATE, (
        f"Overall pass-rate {pass_rate:.1%} < required {MIN_OVERALL_PASS_RATE:.0%}. "
        f"See stdout for confusion matrix."
    )
    for intent, recall in per_intent_recall.items():
        assert recall >= MIN_PER_INTENT_RECALL, (
            f"Intent '{intent}' recall {recall:.1%} < required {MIN_PER_INTENT_RECALL:.0%}. "
            f"See stdout for failures."
        )


def test_eval_set_well_formed(eval_set):
    """Lint test — fixture schema sanity."""
    assert len(eval_set) >= 20, f"Eval set has {len(eval_set)} entries, must be >= 20"
    valid_intents = {"comparison", "trend", "diagnostic", "kpi_check", "how_to", "unknown"}
    seen_ids = set()
    intents_seen = Counter()
    for q in eval_set:
        for k in ("id", "message", "expected_intent", "notes"):
            assert k in q, f"Entry missing key '{k}': {q}"
        assert q["id"] not in seen_ids, f"Duplicate id: {q['id']}"
        seen_ids.add(q["id"])
        assert q["expected_intent"] in valid_intents, f"Invalid intent: {q['expected_intent']}"
        intents_seen[q["expected_intent"]] += 1

    # Each of the 5 active intents must have at least 4 entries.
    for intent in {"comparison", "trend", "diagnostic", "kpi_check", "how_to"}:
        assert intents_seen[intent] >= 4, (
            f"Intent '{intent}' has only {intents_seen[intent]} eval entries — minimum 4."
        )
