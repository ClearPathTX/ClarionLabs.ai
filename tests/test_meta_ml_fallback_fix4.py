"""
Tests for ML Registry Fix #4 (Epic 11 — Production Readiness).

Two items:
  1. Silent fallback logs in meta_ml_api are now WARNING, not debug.
     The 8-week creative outage went undetected because the debug log
     wasn't shipped; WARNING is what CloudWatch surfaces.
  2. GET /detect/anomalies/today/{account_id} now consults
     PredictionRouter instead of loading hardcoded 1.10.0-on-disk.

Both items are best pinned by source-level inspection — the route logic
itself is exercised by the existing Fix #2/#3 fixtures, so duplicating
PredictionRouter + load_version mocking here would be cargo-culted. The
critical assertions are "the regression markers are gone."
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-tenant-isolation-tests-minimum-32-chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")


META_ML_API = (
    Path(__file__).resolve().parents[1] / "app" / "routes" / "meta_ml_api.py"
)


def _read_source() -> str:
    return META_ML_API.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Item 1: all silent fallbacks log at WARNING
# ---------------------------------------------------------------------------

def test_no_debug_logs_for_router_fallback():
    """The 8-week creative outage hid behind logger.debug. If anyone
    re-introduces a debug log for the router-fallback path, this fails."""
    src = _read_source()
    # Allow `logger.debug(...)` to exist for other reasons, but it must
    # never wrap the PredictionRouter-fallback message.
    bad = "logger.debug(f\"PredictionRouter unavailable"
    assert bad not in src, (
        "Found a debug-level log for the PredictionRouter fallback path "
        "in meta_ml_api.py. Per Fix #4 these must be WARNING so the "
        "fallback is visible in CloudWatch."
    )


def test_all_router_fallbacks_are_warnings():
    """Every fallback log line at the router boundary must be WARNING.
    Count must match the number of consumer routes (currently 6: lead,
    fatigue, demographic, creative, anomaly, anomaly-today)."""
    src = _read_source()
    warning_hits = src.count('logger.warning(f"PredictionRouter unavailable')
    # Count the multi-line form too (anomaly-today uses a wrapped string).
    warning_hits += src.count(
        'logger.warning(\n                f"PredictionRouter unavailable'
    )
    assert warning_hits >= 6, (
        f"Expected at least 6 WARNING fallback logs (one per consumer "
        f"route after Fix #4 wired the anomaly-today route), found "
        f"{warning_hits}."
    )


# ---------------------------------------------------------------------------
# Item 2: anomaly quick-check route uses the router
# ---------------------------------------------------------------------------

def test_anomaly_today_route_uses_prediction_router():
    """Before Fix #4, GET /detect/anomalies/today/{account_id} called
    detector.load() with no router consultation, so registry activations
    and A/B tests never affected it. This pins the wiring."""
    src = _read_source()

    # Locate the route handler.
    handler_idx = src.find('async def check_today_anomalies(')
    assert handler_idx >= 0, "Could not find check_today_anomalies handler"

    # Slice to the next handler so we only inspect this route's body.
    next_handler_idx = src.find('\n@router.', handler_idx + 1)
    if next_handler_idx == -1:
        next_handler_idx = len(src)
    body = src[handler_idx:next_handler_idx]

    assert "PredictionRouter" in body, (
        "GET /detect/anomalies/today/{account_id} no longer references "
        "PredictionRouter — Fix #4 wiring was reverted. Without it, the "
        "quick-check serves whatever pkl is on disk forever, ignoring "
        "registry activations and A/B tests."
    )
    assert "get_version_for_request(" in body, (
        "Route should call PredictionRouter(db).get_version_for_request"
        '("anomaly", routing_key) before falling back to detector.load().'
    )
    assert '"anomaly"' in body, (
        "Router lookup must use model_type=\"anomaly\" to match the "
        "version registered by meta_ml_tasks._train_anomaly_model."
    )


def test_anomaly_today_route_still_falls_back_to_disk():
    """The router-hit path is the happy path. Verify the legacy
    detector.load() fallback survived so a cold registry doesn't 500."""
    src = _read_source()
    handler_idx = src.find('async def check_today_anomalies(')
    next_handler_idx = src.find('\n@router.', handler_idx + 1)
    if next_handler_idx == -1:
        next_handler_idx = len(src)
    body = src[handler_idx:next_handler_idx]

    assert "detector.load()" in body, (
        "Legacy disk fallback (detector.load()) removed from "
        "check_today_anomalies. A cold registry would now 500 instead "
        "of degrading gracefully."
    )
    assert "FileNotFoundError" in body, (
        "The 503 handler for 'model not trained' was removed — the "
        "route would propagate raw FileNotFoundError as a 500."
    )
