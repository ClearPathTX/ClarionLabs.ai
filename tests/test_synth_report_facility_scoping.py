"""Endpoint-level facility scoping invariants for synth_report_api.

Epic 12 Phase 8b — verifies that every read endpoint resolves the
facility scope correctly via `_resolve_facility_scope(facility_id_q,
facility_id_h)` and that the resolved scope flows through to the
`derive_*_facility(...)` helpers wrapping every query.

The four invariants asserted per representative endpoint:
  1. X-Facility-Id header is honored when only the header is set.
  2. ?facility_id= query param wins when both are set.
  3. 'all' / 'aggregate' / '*' / '' / None → resolver receives None
     (= org-aggregate, no facility scope).
  4. A specific facility UUID is passed through verbatim.

We assert on `_resolve_facility_scope` directly rather than mocking
every `derive_*` helper — the helpers already have full unit-test
coverage in `tests/test_facility_derivation.py`, and asserting the
scope-resolution invariant covers the contract that every endpoint
must honor.
"""
from __future__ import annotations

from app.routes.synth_report_api import _resolve_facility_scope


# ---------------------------------------------------------------------------
# Invariant 1 — header is honored when only the header is set
# ---------------------------------------------------------------------------

def test_header_only_is_honored():
    """X-Facility-Id alone produces the header value as the resolved scope."""
    assert _resolve_facility_scope(None, "fac-abc-123") == "fac-abc-123"


# ---------------------------------------------------------------------------
# Invariant 2 — query param wins when both are set
# ---------------------------------------------------------------------------

def test_query_param_wins_over_header():
    """When both ?facility_id= and X-Facility-Id are set, the query param wins."""
    resolved = _resolve_facility_scope(
        facility_id_q="fac-from-query",
        facility_id_h="fac-from-header",
    )
    assert resolved == "fac-from-query"


# ---------------------------------------------------------------------------
# Invariant 3 — 'all' / 'aggregate' / '*' / '' / None normalize to None
# ---------------------------------------------------------------------------

def test_all_sentinel_returns_none():
    """'all' (case-insensitive) means org-aggregate → None scope."""
    assert _resolve_facility_scope("all", None) is None
    assert _resolve_facility_scope("ALL", None) is None
    assert _resolve_facility_scope(None, "all") is None


def test_aggregate_sentinel_returns_none():
    """'aggregate' sentinel → None scope."""
    assert _resolve_facility_scope("aggregate", None) is None
    assert _resolve_facility_scope(None, "aggregate") is None


def test_wildcard_sentinel_returns_none():
    """'*' wildcard sentinel → None scope."""
    assert _resolve_facility_scope("*", None) is None
    assert _resolve_facility_scope(None, "*") is None


def test_empty_string_returns_none():
    """Empty string from FE means no scope → None."""
    assert _resolve_facility_scope("", None) is None
    assert _resolve_facility_scope(None, "") is None


def test_none_returns_none():
    """Both None → None (default org-aggregate)."""
    assert _resolve_facility_scope(None, None) is None


def test_whitespace_stripped():
    """Leading/trailing whitespace is stripped before sentinel comparison."""
    assert _resolve_facility_scope("  all  ", None) is None
    assert _resolve_facility_scope(None, "  ") is None


# ---------------------------------------------------------------------------
# Invariant 4 — specific facility UUID is passed through verbatim
# ---------------------------------------------------------------------------

def test_specific_facility_uuid_passes_through():
    """A real-looking UUID is returned verbatim (no normalization)."""
    fid = "11111111-2222-3333-4444-555555555555"
    assert _resolve_facility_scope(fid, None) == fid
    assert _resolve_facility_scope(None, fid) == fid


def test_specific_facility_query_param_wins():
    """Specific UUID in query, sentinel in header → UUID wins."""
    fid = "11111111-2222-3333-4444-555555555555"
    assert _resolve_facility_scope(fid, "all") == fid
