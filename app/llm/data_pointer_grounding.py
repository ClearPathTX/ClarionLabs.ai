"""
Data-pointer grounding — Phase 5 Track A.

When the user clicks a numeric value in a prior assistant block (e.g.
"$157,045 spend on Phoenix Search"), the frontend posts a follow-up
request with `context_data_pointer` set. This module composes the prompt
addendum that tells Clarion: "the user is asking about THIS specific
value — drill into it, don't re-derive a different answer."

Mirrors the shape of `_build_grounding_section()` (clarion_briefs /
synth_report_takeaways) and `_build_project_memory_section()` (project
rolling summary) in `app/routes/analyst_api.py`. The orchestrator
`_assemble_system_prompt()` splices our output in next to those.

Compare-to (Track B2) extends this by setting
`pointer.compare_to_date_range` — the same prompt section then directs
the analyst to issue PAIRED tool fetches and emit a
`comparison_summary` block instead of a single-period KPI.
"""
from __future__ import annotations

from typing import Optional

from app.llm.block_schemas import DataPointer


# Display copy for entity types — used in the prompt section so the
# analyst gets natural-language context rather than the enum slug.
_ENTITY_TYPE_LABEL: dict[str, str] = {
    "campaign": "campaign",
    "keyword": "keyword",
    "ad_set": "ad set",
    "source_group": "lead source group",
    "facility": "facility",
}

# Per-block-kind hints — different block kinds carry different context.
# A click on a chart point ("Mar 15: $4,200") wants the analyst to look
# at neighboring days; a click on a table cell wants per-row drill.
_BLOCK_KIND_DRILL_HINT: dict[str, str] = {
    "kpi": (
        "The user clicked a KPI tile. They want to understand what's "
        "driving this metric — break it down by the most relevant "
        "dimension (campaign, ad set, keyword, source group, day) and "
        "explain the largest contributors."
    ),
    "table": (
        "The user clicked a specific cell in a table row. Focus on "
        "that row's entity and drill into its components — show "
        "trend over the same window, and the dimensions driving the "
        "value (e.g. for a campaign cell: keywords + days + ads)."
    ),
    "chart": (
        "The user clicked a specific data point on the chart. Anchor "
        "the answer on that point's date / entity, and explain what "
        "made that period stand out (compare to neighboring points, "
        "call out events or changes)."
    ),
    "headline": (
        "The user clicked the headline figure. Validate the headline "
        "with the underlying drivers — show the top 3-5 contributors "
        "to the trend or value the headline summarizes."
    ),
    "comparison_summary": (
        "The user clicked a value from a comparison hero. Drill into "
        "ONE side of the comparison — explain what makes that side "
        "perform the way it does, not the comparison itself again."
    ),
    "trend_summary": (
        "The user clicked an inflection point or magnitude on the "
        "trend hero. Explain WHAT happened at that point — events, "
        "config changes, or upstream shifts that align with the date."
    ),
    "recommendations": (
        "The user clicked a recommendation's estimated impact. Show "
        "the math — which entities the recommendation targets, the "
        "expected delta per entity, and the basis for the impact "
        "estimate."
    ),
    "takeaways": (
        "The user clicked a numeric value inside a key takeaway. "
        "Pull up the underlying data the takeaway summarized."
    ),
}


def _format_date_range(dr: Optional[dict]) -> str:
    """Format `{"start": "...", "end": "..."}` as 'YYYY-MM-DD → YYYY-MM-DD'.
    Returns empty string for missing or malformed input."""
    if not isinstance(dr, dict):
        return ""
    start = dr.get("start")
    end = dr.get("end")
    if not (start and end):
        return ""
    return f"{start} → {end}"


def _build_compare_directive(pointer: DataPointer) -> str:
    """When `compare_to_date_range` is set, emit the head-to-head
    instruction. Track B2 reuses Track A's pointer plumbing for
    Compare-to so the analyst gets one unambiguous payload."""
    cmp_range = _format_date_range(pointer.compare_to_date_range)
    base_range = _format_date_range(pointer.date_range)
    if not cmp_range:
        return ""
    return (
        f"\n\nCOMPARE-TO directive: the user wants a head-to-head "
        f"comparison of `{pointer.label}` for {base_range or 'the current window'} "
        f"vs {cmp_range}. Issue PAIRED tool fetches (one for each window), "
        f"compute the delta, and emit a `comparison_summary` block — NOT "
        f"a single-period KPI block. Be explicit about both windows in "
        f"the response."
    )


def _build_data_pointer_section(pointer: Optional[DataPointer]) -> str:
    """Compose a 'DATA POINTER (DRILL-DOWN)' addendum for the system
    prompt when the user reached the analyst by clicking a numeric value
    in a prior assistant block. Returns an empty string when pointer is
    None.

    Output shape (markdown-ish, splices into the system prompt):

        ## DATA POINTER (DRILL-DOWN)
        The user clicked the value `$157,045` on a kpi block (label:
        Phoenix Search · Spend, format: currency, time window: 2026-04-01
        → 2026-05-05) referring to the campaign "Phoenix Search" (id:
        12345).

        Drill hint: <kind-specific guidance>

        [optional COMPARE-TO directive]

        Treat this as a focused follow-up — keep the answer tight on the
        value the user clicked. Do not re-summarize the broader context
        unless required to explain the drill-down.
    """
    if pointer is None:
        return ""

    parts: list[str] = []

    parts.append(
        f"\n\n## DATA POINTER (DRILL-DOWN)\n"
        f"The user clicked the value `{pointer.value}` on a "
        f"`{pointer.source_block_kind}` block "
        f"(label: {pointer.label}, format: {pointer.format})."
    )

    date_range = _format_date_range(pointer.date_range)
    if date_range:
        parts.append(f"Time window of the source block: {date_range}.")

    if pointer.entity_type:
        entity_label = _ENTITY_TYPE_LABEL.get(
            pointer.entity_type, pointer.entity_type
        )
        # Prefer the human name; fall back to id; both/either may be set.
        ident_bits: list[str] = []
        if pointer.entity_name:
            ident_bits.append(f'"{pointer.entity_name}"')
        if pointer.entity_id:
            ident_bits.append(f"id: {pointer.entity_id}")
        ident_str = " ".join(ident_bits) if ident_bits else "(unspecified)"
        parts.append(f"The clicked value refers to the {entity_label} {ident_str}.")

    drill_hint = _BLOCK_KIND_DRILL_HINT.get(pointer.source_block_kind)
    if drill_hint:
        parts.append(f"\nDrill hint: {drill_hint}")

    compare = _build_compare_directive(pointer)
    if compare:
        parts.append(compare)

    parts.append(
        "\nTreat this as a focused follow-up — keep the answer tight on "
        "the value the user clicked. Do not re-summarize the broader "
        "context unless required to explain the drill-down."
    )

    # Lead with a separator so the addendum reads as its own section
    # in the assembled prompt.
    return "\n".join(parts)
