"""
Meta Ads change event renderer.

Translates Meta's legacy `object_type` naming to the UI labels users
expect and turns raw `extra_data` payloads into human-readable summaries
+ structured diffs that the frontend can render without growing its own
event-type vocabulary.

Two extension points:
    OBJECT_TYPE_LABELS     — canonical UI label per Meta object_type
    EVENT_RENDERERS        — per-event_type renderer functions

A generic JSON-diff fallback handles unknown event types so the UI always
gets something useful, even before we add a bespoke renderer.

Significance classification keeps the dashboard's "Significant only" toggle
fast: events flagged HIGH always cross the impact bar; LOW events are the
chatty creative-metadata edits that drown the feed if shown by default.
"""
from __future__ import annotations

from typing import Any, Callable, Optional, TypedDict


# ---------------------------------------------------------------------------
# Object-type translation — Meta's API uses legacy names that DO NOT match
# the words users see in Ads Manager. Leaking these raw is a recurring
# source of "the dashboard is lying" tickets, so we translate at the API
# boundary; the frontend must never see "CAMPAIGN_GROUP" or "ADGROUP".
# ---------------------------------------------------------------------------
OBJECT_TYPE_LABELS: dict[str, str] = {
    "ACCOUNT": "account",
    "CAMPAIGN_GROUP": "campaign",   # UI "campaign"
    "CAMPAIGN": "ad set",           # UI "ad set"
    "ADGROUP": "ad",                # UI "ad"
}


def translate_object_type(meta_type: Optional[str]) -> str:
    """Map a raw Meta `object_type` to its canonical UI label.

    Falls back to a lowercased version of the input so a renamed Meta type
    still renders something readable instead of an empty string.
    """
    if not meta_type:
        return "unknown"
    return OBJECT_TYPE_LABELS.get(meta_type.upper(), meta_type.lower())


# ---------------------------------------------------------------------------
# Significance — drives the "Significant only" toggle on the dashboard.
# HIGH events almost always matter to spend or delivery; LOW events are the
# chatty creative/metadata edits that turn the feed into noise.
# ---------------------------------------------------------------------------
SIGNIFICANCE_HIGH = "high"
SIGNIFICANCE_MEDIUM = "medium"
SIGNIFICANCE_LOW = "low"

_HIGH_EVENT_PREFIXES: tuple[str, ...] = (
    "budget",
    "bid",
    "billing",
    "campaign_created",
    "campaign_deleted",
    "ad_set_created",
    "ad_set_deleted",
    "ad_created",
    "ad_deleted",
    "targeting",
    "schedule",
    "objective",
    "optimization_goal",
    "status",
    "delivery",
    "review",
)

_LOW_EVENT_PREFIXES: tuple[str, ...] = (
    "ad_account_update",  # admin-level housekeeping
    "creative_thumbnail",
    "name",  # rename
    "tracking_pixel",
    "audience_create",  # audience builder noise
)


def classify_significance(event_type: str) -> str:
    """Bucket an event_type into high / medium / low.

    Conservative on the LOW side — better to surface too much than hide an
    event that actually moved the numbers. Tune once we see real volume.
    """
    et = (event_type or "").lower()
    for p in _LOW_EVENT_PREFIXES:
        if et.startswith(p):
            return SIGNIFICANCE_LOW
    for p in _HIGH_EVENT_PREFIXES:
        if p in et:
            return SIGNIFICANCE_HIGH
    return SIGNIFICANCE_MEDIUM


def significance_high_patterns() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Expose the prefix tuples for SQL pushdown.

    Returns `(low_startswith_patterns, high_contains_patterns)`. The route
    layer wires these into `ilike` filters so the `significance=high`
    query param can be pushed into SQL — no more post-filtering after the
    page fetch (which previously returned short pages and forced extra
    cursor round-trips).
    """
    return _LOW_EVENT_PREFIXES, _HIGH_EVENT_PREFIXES


# ---------------------------------------------------------------------------
# Renderer registry
# ---------------------------------------------------------------------------
class RenderedDiff(TypedDict, total=False):
    """Structured before/after for the frontend's diff component."""

    field: str
    before: Any
    after: Any


class RenderedEvent(TypedDict, total=False):
    """Public output of the renderer — everything the UI needs to render
    a row without parsing raw Meta strings itself."""

    headline: str
    diff: list[RenderedDiff]
    icon: str  # lucide icon name hint


RendererFn = Callable[[dict[str, Any]], RenderedEvent]


def _money(v: Any) -> str:
    """Format a raw budget value into a `$X,XXX.XX` string.

    Meta's Marketing API documents budgets as the value in the account's
    currency's minor units (cents for USD) — always integer-shaped, no
    decimal point. The Meta Ads Pipeline writer hands them through as-is,
    so `extra_data.old_value` / `new_value` arrive as an integer or
    digit-only string.

    Rule used here:
      - Float (or string with a decimal point) → already in dollars.
      - Integer / digit-only string → cents per Meta convention; /100.

    The previous heuristic ("if n >= 1000 divide by 100") silently broke
    sub-$10 daily budgets ($5 → "500" cents → displayed "$500.00") and any
    lifetime budget that happened to fall below $1000. Most behavioural-
    health accounts run $25-$500/day, so the bug was rare but reachable.
    """
    if v is None:
        return "—"
    try:
        if isinstance(v, bool):
            # bool is a subclass of int in Python — guard so True doesn't
            # display as "$0.01".
            return str(v)
        if isinstance(v, float):
            # In-memory float — treat as already-dollars (test data path).
            n = v
        elif isinstance(v, int):
            n = v / 100.0
        else:
            s = str(v).strip()
            if not s:
                return "—"
            if "." in s:
                n = float(s)
            else:
                n = float(s) / 100.0
        return f"${n:,.2f}"
    except (TypeError, ValueError):
        return str(v)


def safe_payload(extra_data: Any) -> dict[str, Any]:
    """Coerce `extra_data` to a dict no matter what shape Meta sent.

    The schema contract with the Meta Ads Pipeline (external repo) is JSONB
    with object-at-root, but we've seen:
      - null  (pipeline didn't capture a payload)
      - string (legacy capture path that stringified the dict)
      - list (some `update_audience` payloads root-list the changes)
    Treat anything that isn't a dict as missing data so renderers never
    KeyError on `payload.get(...)`. Per-renderer try/except in render_event
    is the second line of defense.
    """
    if isinstance(extra_data, dict):
        return extra_data
    return {}


def _get_str(payload: dict[str, Any], *keys: str, default: str = "") -> str:
    """Pick the first non-empty string from payload[keys[0]], payload[keys[1]], ..."""
    for k in keys:
        v = payload.get(k)
        if v is None:
            continue
        s = str(v).strip()
        if s:
            return s
    return default


def _render_budget_update(payload: dict[str, Any]) -> RenderedEvent:
    """Daily/lifetime budget updates. Most common high-impact event."""
    old = payload.get("old_value") or payload.get("old_budget")
    new = payload.get("new_value") or payload.get("new_budget")
    return RenderedEvent(
        headline=f"Budget changed: {_money(old)} → {_money(new)}",
        diff=[{"field": "budget", "before": _money(old), "after": _money(new)}],
        icon="dollar-sign",
    )


def _render_status_update(payload: dict[str, Any]) -> RenderedEvent:
    old = payload.get("old_value") or payload.get("old_status") or "—"
    new = payload.get("new_value") or payload.get("new_status") or "—"
    return RenderedEvent(
        headline=f"Status: {old} → {new}",
        diff=[{"field": "status", "before": old, "after": new}],
        icon="power",
    )


def _render_create(payload: dict[str, Any]) -> RenderedEvent:
    name = payload.get("name") or payload.get("object_name") or ""
    headline = f"Created{': ' + name if name else ''}"
    return RenderedEvent(headline=headline, diff=[], icon="plus-circle")


def _render_delete(payload: dict[str, Any]) -> RenderedEvent:
    name = payload.get("name") or payload.get("object_name") or ""
    headline = f"Deleted{': ' + name if name else ''}"
    return RenderedEvent(headline=headline, diff=[], icon="trash-2")


_NAME_KEYS = ("name", "title", "label", "display_name", "value", "id")


def _summarize_complex(v: Any) -> Any:
    """Reduce dicts and arrays-of-objects to a short string the UI can render
    without falling through to JSON.stringify. Primitives + arrays-of-primitives
    pass through untouched.
    """
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, list):
        if not v:
            return v
        if all(x is None or isinstance(x, (str, int, float, bool)) for x in v):
            return v  # frontend handles arrays-of-primitives
        # List of objects → extract a name-ish field from each, fall back to count
        labels: list[str] = []
        for item in v:
            if isinstance(item, dict):
                pick = next(
                    (item[k] for k in _NAME_KEYS if k in item and item[k] is not None),
                    None,
                )
                if pick is not None and isinstance(pick, (str, int, float, bool)):
                    labels.append(str(pick))
        if labels:
            return ", ".join(labels[:6]) + (f" (+{len(labels) - 6} more)" if len(labels) > 6 else "")
        return f"{len(v)} items"
    if isinstance(v, dict):
        entries = list(v.items())
        if not entries:
            return "(none)"
        # Prefer a "name-ish" field if one exists
        for k in _NAME_KEYS:
            if k in v and isinstance(v[k], (str, int, float, bool)):
                return str(v[k])
        # Otherwise show "k: v · k: v" for primitive entries, with overflow elided
        prim_bits = [f"{k}: {val}" for k, val in entries if isinstance(val, (str, int, float, bool))]
        if prim_bits:
            head = " · ".join(prim_bits[:4])
            return head + (" …" if len(prim_bits) > 4 else "")
        return f"{len(entries)} fields"
    return v


def _flatten_diff(
    before: Any,
    after: Any,
    prefix: str = "",
    out: Optional[list[RenderedDiff]] = None,
) -> list[RenderedDiff]:
    """Walk two dicts in parallel and emit one diff row per changed LEAF.

    Nested keys join with dots ("geo_locations.cities"). Arrays and
    primitives are treated as leaves — the row carries the raw value and
    the UI handles formatting. Complex leaves (lists of objects, asymmetric
    dict vs scalar) are reduced via `_summarize_complex` so the frontend
    never has to JSON-dump.
    """
    if out is None:
        out = []
    if not (isinstance(before, dict) and isinstance(after, dict)):
        if before != after:
            out.append({
                "field": prefix or "value",
                "before": _summarize_complex(before),
                "after": _summarize_complex(after),
            })
        return out
    keys = sorted(set(before.keys()) | set(after.keys()))
    for k in keys:
        b_v = before.get(k)
        a_v = after.get(k)
        if b_v == a_v:
            continue
        field = f"{prefix}.{k}" if prefix else k
        if isinstance(b_v, dict) and isinstance(a_v, dict):
            _flatten_diff(b_v, a_v, field, out)
        else:
            out.append({
                "field": field,
                "before": _summarize_complex(b_v),
                "after": _summarize_complex(a_v),
            })
    return out


def _render_targeting(payload: dict[str, Any]) -> RenderedEvent:
    # Flatten nested targeting payloads to one row per changed leaf so the
    # UI shows ("geo_locations.cities" → list) instead of a JSON dump.
    old_v = payload.get("old_value")
    new_v = payload.get("new_value")
    diff = _flatten_diff(old_v, new_v)
    truncated = False
    if len(diff) > 8:
        truncated = True
        diff = diff[:8]
    summary_keys = [d["field"] for d in diff[:4]]
    summary = ", ".join(summary_keys) if summary_keys else "targeting"
    if truncated:
        summary += " …"
    return RenderedEvent(
        headline=f"Targeting updated: {summary}",
        diff=diff,
        icon="target",
    )


def _render_creative(payload: dict[str, Any]) -> RenderedEvent:
    # Meta's creative-update payloads almost always carry old_value/new_value
    # of the creative id with no `field` key — generic diff would label this
    # "value", which is meaningless. Use "creative" so the diff row reads
    # "Creative: creative_id_111 → creative_id_222" instead.
    diff: list[RenderedDiff] = []
    if "old_value" in payload or "new_value" in payload:
        diff = [
            {
                "field": str(payload.get("field") or "creative"),
                "before": _summarize_complex(payload.get("old_value")),
                "after": _summarize_complex(payload.get("new_value")),
            }
        ]
    return RenderedEvent(
        headline="Creative updated",
        diff=diff,
        icon="image",
    )


_DAY_FULL = {
    "mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu",
    "fri": "Fri", "sat": "Sat", "sun": "Sun",
}
_DAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _humanize_days(days: Any) -> Optional[str]:
    """mon/tue/wed/thu/fri → 'Weekdays'; sat/sun → 'Weekend'; all 7 → 'Every day'.
    Otherwise comma-join in canonical Mon-Sun order. Returns None when input
    isn't a recognizable day list."""
    if not isinstance(days, list) or not days:
        return None
    norm = [str(d).lower()[:3] for d in days if d]
    norm_set = set(norm)
    if not norm_set.issubset(set(_DAY_ORDER)):
        return None
    if norm_set == set(_DAY_ORDER):
        return "Every day"
    if norm_set == {"mon", "tue", "wed", "thu", "fri"}:
        return "Weekdays"
    if norm_set == {"sat", "sun"}:
        return "Weekend"
    ordered = [_DAY_FULL[d] for d in _DAY_ORDER if d in norm_set]
    return ", ".join(ordered)


def _humanize_hours(hours: Any) -> Optional[str]:
    """'9-21' → '9 AM – 9 PM'; '0-24' → 'All day'. Accepts ints or strings.
    Falls back to the raw value when the format isn't recognized."""
    if hours is None:
        return None
    s = str(hours).strip()
    if not s:
        return None

    def _fmt(h: int) -> str:
        h = h % 24
        if h == 0:
            return "12 AM"
        if h == 12:
            return "12 PM"
        if h < 12:
            return f"{h} AM"
        return f"{h - 12} PM"

    # Range "9-21" or "9 - 21"
    parts = [p.strip() for p in s.replace("–", "-").replace("—", "-").split("-") if p.strip()]
    try:
        if len(parts) == 2:
            start, end = int(parts[0]), int(parts[1])
            if start == 0 and end >= 24:
                return "All day"
            return f"{_fmt(start)} – {_fmt(end)}"
        if len(parts) == 1:
            return _fmt(int(parts[0]))
    except (ValueError, TypeError):
        pass
    return s  # leave as-is — better than failing


def _render_schedule(payload: dict[str, Any]) -> RenderedEvent:
    """Schedule changes — translate {days:[...], hours:'9-21'} into clean rows
    ('Days: Weekdays', 'Hours: 9 AM – 9 PM') instead of a JSON dump."""
    old_v = payload.get("old_value") or {}
    new_v = payload.get("new_value") or {}
    if not isinstance(old_v, dict):
        old_v = {}
    if not isinstance(new_v, dict):
        new_v = {}

    diff: list[RenderedDiff] = []

    # Days
    old_days = _humanize_days(old_v.get("days")) if old_v else None
    new_days = _humanize_days(new_v.get("days")) if new_v else None
    if old_days != new_days and (old_days is not None or new_days is not None):
        diff.append({"field": "Days", "before": old_days, "after": new_days})

    # Hours
    old_hours = _humanize_hours(old_v.get("hours")) if old_v else None
    new_hours = _humanize_hours(new_v.get("hours")) if new_v else None
    if old_hours != new_hours and (old_hours is not None or new_hours is not None):
        diff.append({"field": "Hours", "before": old_hours, "after": new_hours})

    # If we couldn't extract any structured fields (unfamiliar shape), fall
    # back to generic so we never lose data — but at least give it a label.
    if not diff:
        diff = _generic_diff(payload)

    # Headline summary: "Days: Weekdays · Hours: 9 AM – 9 PM" when it's an
    # initial set (no old_value), else "Schedule changed".
    if old_v == {} and new_v:
        summary_bits = []
        if new_days:
            summary_bits.append(new_days)
        if new_hours:
            summary_bits.append(new_hours)
        if summary_bits:
            headline = f"Schedule set: {' · '.join(summary_bits)}"
        else:
            headline = "Schedule set"
    else:
        headline = "Schedule changed"

    return RenderedEvent(
        headline=headline,
        diff=diff,
        icon="calendar",
    )


def _diff_keys(before: Any, after: Any) -> list[str]:
    """Top-level keys that differ between two payload values."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    keys = sorted(set(before.keys()) | set(after.keys()))
    return [k for k in keys if before.get(k) != after.get(k)]


def _generic_diff(payload: dict[str, Any]) -> list[RenderedDiff]:
    """Fallback diff: surface old/new as a single pair, or nothing."""
    if "old_value" in payload or "new_value" in payload:
        return [
            {
                "field": str(payload.get("field") or "value"),
                "before": _summarize_complex(payload.get("old_value")),
                "after": _summarize_complex(payload.get("new_value")),
            }
        ]
    return []


def _render_generic(event_type: str, payload: dict[str, Any]) -> RenderedEvent:
    """Last-resort renderer. Humanizes the event_type and surfaces any
    before/after pair we can find in the payload."""
    pretty = event_type.replace("_", " ").strip().capitalize() or "Change"
    return RenderedEvent(
        headline=pretty,
        diff=_generic_diff(payload),
        icon="activity",
    )


# Bespoke renderers keyed by event_type SUBSTRING (Meta's event_type vocabulary
# is large and slightly inconsistent — substring match is more robust than
# exact match for the obvious families).
_RENDERER_RULES: list[tuple[str, RendererFn]] = [
    ("budget", _render_budget_update),
    ("bid", _render_budget_update),  # bid changes render same shape
    ("status", _render_status_update),
    ("delivery", _render_status_update),
    ("targeting", _render_targeting),
    ("creative", _render_creative),
    ("schedule", _render_schedule),
    ("created", _render_create),
    ("create", _render_create),
    ("deleted", _render_delete),
    ("delete", _render_delete),
]


def render_event(
    event_type: str,
    extra_data: Optional[dict[str, Any]],
    translated_event_type: Optional[str] = None,
) -> RenderedEvent:
    """Render one change event into headline + structured diff.

    Args:
        event_type: Meta's raw event_type code.
        extra_data: parsed JSONB payload (may be None / dict / unexpected
            shape — `safe_payload` normalizes to an empty dict).
        translated_event_type: Meta's own human string if present —
            we use it for the headline when no bespoke renderer matches.
    """
    payload = safe_payload(extra_data)
    et = (event_type or "").lower()

    for keyword, fn in _RENDERER_RULES:
        if keyword in et:
            try:
                return fn(payload)
            except Exception:
                # Never let a malformed payload break the feed.
                break

    # Prefer Meta's own translated string when present — it's already
    # human-readable and saves us guessing.
    if translated_event_type:
        return RenderedEvent(
            headline=translated_event_type,
            diff=_generic_diff(payload),
            icon="activity",
        )
    return _render_generic(event_type, payload)


def render_event_compact(
    event_type: str,
    extra_data: Optional[dict[str, Any]],
    translated_event_type: Optional[str] = None,
    max_len: int = 90,
) -> str:
    """Single-line headline only — used by digest emails + chart popovers."""
    rendered = render_event(event_type, extra_data, translated_event_type)
    headline = rendered.get("headline") or "Change"
    if len(headline) > max_len:
        return headline[: max_len - 1] + "…"
    return headline


__all__ = [
    "OBJECT_TYPE_LABELS",
    "SIGNIFICANCE_HIGH",
    "SIGNIFICANCE_MEDIUM",
    "SIGNIFICANCE_LOW",
    "translate_object_type",
    "classify_significance",
    "significance_high_patterns",
    "safe_payload",
    "render_event",
    "render_event_compact",
]
