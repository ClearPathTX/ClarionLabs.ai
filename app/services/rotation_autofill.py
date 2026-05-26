"""
Rotation auto-fill — propose slot assignments that satisfy the constraint
profile.

This implements the Clear Path admissions algorithm:

  1. Split reps into two balanced groups (each with ≥1 director, ≥1 anchor,
     balanced M/E by preferred_shift).
  2. Alternate weekend-ON / weekend-OFF between groups across weeks (the
     "every other weekend" rule).
  3. For weekend-OFF reps in any given week: work Mon-Fri in their
     consistent shift type, Sat+Sun OFF.
  4. For weekend-ON reps: work Sat+Sun + 3 weekdays. Pick an off-day pattern
     from `allowed_off_patterns` that minimizes deviation from
     target_headcount on Mon/Fri (the protected priority days).

This implementation focuses on the canonical 2-week case; for other
period_weeks values it falls back to a per-week mirror of the same logic.

The algorithm is deterministic given the same rep set + attributes +
profile, so re-running auto-fill produces the same suggestions.

Returns dict shaped like AutoFillResponse:
  {
    "proposed_slots": [RotationSlotInput-like dicts],
    "validation": ValidationResponse-shaped dict,
  }
"""
from __future__ import annotations

from collections import defaultdict
from typing import Optional

from sqlalchemy.orm import Session

from app.core.tenant import TenantContext
from app.services import rotation_service
from app.services.schedule_constraints import (
    RepInfo,
    RotationSlotInfo,
    SHIFT_E,
    SHIFT_M,
    SHIFT_OFF,
    TIER_ANCHOR,
    TIER_CLOSER,
    TIER_REGULAR,
    TIER_TRAINEE,
    WEEKDAY_NUM,
    merge_profile_overrides,
    validate_rotation,
)


WEEKDAYS_ALL = list(range(7))           # 0=Mon..6=Sun
WEEKDAYS_WEEKDAY = [0, 1, 2, 3, 4]      # Mon..Fri
WEEKEND_DAYS = [5, 6]                   # Sat, Sun

# Tier ranking for assignment priority (anchors stick to Mon/Fri).
TIER_PRIORITY = {
    TIER_ANCHOR: 0,
    TIER_CLOSER: 1,
    TIER_REGULAR: 2,
    TIER_TRAINEE: 3,
}


# ---------------------------------------------------------------------------
# Group assignment
# ---------------------------------------------------------------------------


def _split_into_groups(reps: list[RepInfo]) -> tuple[list[RepInfo], list[RepInfo]]:
    """
    Split reps into Group A and Group B, honoring pre-assigned groups
    (rotation_group ∈ {"A","B"}) and balancing the unassigned ("auto") reps
    so each group has:
      - ≥1 director
      - ≥1 anchor
      - balanced M-preferring vs E-preferring counts
      - approximately equal size
    """
    pre_A = [r for r in reps if r.rotation_group == "A"]
    pre_B = [r for r in reps if r.rotation_group == "B"]
    floats = [r for r in reps if r.rotation_group not in ("A", "B")]

    # Sort floats: directors first, then anchors, then by tier, name.
    floats.sort(
        key=lambda r: (
            0 if r.is_director else 1,
            TIER_PRIORITY.get(r.tier, 99),
            r.name or "",
        )
    )

    A = list(pre_A)
    B = list(pre_B)
    for rep in floats:
        # Pick the group that needs this rep more:
        # 1. director-shortage first
        # 2. anchor-shortage next
        # 3. M/E balance
        # 4. headcount balance
        need_director_A = not any(r.is_director for r in A)
        need_director_B = not any(r.is_director for r in B)
        need_anchor_A = not any(r.tier == TIER_ANCHOR for r in A)
        need_anchor_B = not any(r.tier == TIER_ANCHOR for r in B)

        if rep.is_director and need_director_A and not need_director_B:
            A.append(rep)
        elif rep.is_director and need_director_B and not need_director_A:
            B.append(rep)
        elif rep.tier == TIER_ANCHOR and need_anchor_A and not need_anchor_B:
            A.append(rep)
        elif rep.tier == TIER_ANCHOR and need_anchor_B and not need_anchor_A:
            B.append(rep)
        else:
            # M/E balance
            pref = rep.preferred_shift
            m_in_A = sum(1 for r in A if r.preferred_shift == SHIFT_M)
            m_in_B = sum(1 for r in B if r.preferred_shift == SHIFT_M)
            e_in_A = sum(1 for r in A if r.preferred_shift == SHIFT_E)
            e_in_B = sum(1 for r in B if r.preferred_shift == SHIFT_E)
            if pref == SHIFT_M and m_in_A < m_in_B:
                A.append(rep)
            elif pref == SHIFT_M:
                B.append(rep)
            elif pref == SHIFT_E and e_in_A < e_in_B:
                A.append(rep)
            elif pref == SHIFT_E:
                B.append(rep)
            elif len(A) <= len(B):
                A.append(rep)
            else:
                B.append(rep)
    return A, B


# ---------------------------------------------------------------------------
# Shift-type assignment
# ---------------------------------------------------------------------------


def _assign_shift_types(group: list[RepInfo]) -> dict[int, str]:
    """
    For each rep in the group, decide whether they're an "M rep" or "E rep"
    for the entire cycle. Respects preferred_shift; for "either" reps,
    balances toward an even M/E split within the group.
    """
    out: dict[int, str] = {}
    forced = [r for r in group if r.preferred_shift in (SHIFT_M, SHIFT_E)]
    flexible = [r for r in group if r.preferred_shift not in (SHIFT_M, SHIFT_E)]
    for r in forced:
        out[r.user_id] = r.preferred_shift
    m_count = sum(1 for v in out.values() if v == SHIFT_M)
    e_count = sum(1 for v in out.values() if v == SHIFT_E)
    for r in flexible:
        if m_count <= e_count:
            out[r.user_id] = SHIFT_M
            m_count += 1
        else:
            out[r.user_id] = SHIFT_E
            e_count += 1
    return out


# ---------------------------------------------------------------------------
# Off-day pattern selection
# ---------------------------------------------------------------------------


def _parse_off_patterns(allowed: list[str]) -> list[tuple[int, int]]:
    """
    Convert ["tue-wed","wed-thu","sat-sun"] into [(1,2),(2,3),(5,6)] pairs.
    Filters out anything that doesn't match the (day_a, day_b) consecutive
    weekday convention.
    """
    out = []
    for pat in allowed:
        parts = pat.lower().split("-")
        if len(parts) != 2:
            continue
        a = WEEKDAY_NUM.get(parts[0])
        b = WEEKDAY_NUM.get(parts[1])
        if a is None or b is None:
            continue
        if b - a == 1:
            out.append((a, b))
    return out


def _generate_weekend_on_pattern(
    rep_shift_type: str,
    off_pair: tuple[int, int],
) -> dict[int, str]:
    """
    For a weekend-ON rep: work Sat+Sun + 3 weekdays in their shift type,
    OFF the two consecutive days in `off_pair`.
    """
    result = {day: rep_shift_type for day in WEEKDAYS_ALL}
    result[off_pair[0]] = SHIFT_OFF
    result[off_pair[1]] = SHIFT_OFF
    return result


def _generate_weekend_off_pattern(rep_shift_type: str) -> dict[int, str]:
    """For a weekend-OFF rep: M-F in their shift type, Sat+Sun OFF."""
    result = {day: rep_shift_type for day in WEEKDAYS_WEEKDAY}
    result[5] = SHIFT_OFF
    result[6] = SHIFT_OFF
    return result


# ---------------------------------------------------------------------------
# Main entrypoint
# ---------------------------------------------------------------------------


def auto_fill_rotation(
    db: Session,
    ctx: TenantContext,
    rotation_id: str,
    only_unassigned: bool = True,
) -> dict:
    """
    Build a proposed rotation grid using the constraint-aware algorithm.
    Returns a dry-run dict with proposed_slots + validation report.

    `only_unassigned`: if True, preserve any (rep, week, day) cell that's
    already in the rotation. The algorithm still runs over the full grid
    but its output is overlaid by the existing slots — so admins can place
    anchor cells, click auto-fill, and have only the empty cells generated.
    If False, the algorithm output replaces everything.
    """
    rotation = rotation_service.get_rotation(db, ctx, rotation_id)

    # Load effective profile (org default + rotation overrides).
    if rotation.constraint_profile_id:
        profile_row = rotation_service.get_constraint_profile(
            db, ctx, rotation.constraint_profile_id
        )
    else:
        profile_row = rotation_service.get_or_create_default_profile(db, ctx)
    profile = rotation_service.profile_to_info(profile_row)
    profile = merge_profile_overrides(profile, rotation.constraint_overrides or {})

    # Capture existing cells so we can preserve them when only_unassigned.
    existing_by_key: dict[tuple[int, int, int], str] = {}
    if only_unassigned:
        for s in rotation.slots:
            if s.user_id is None:
                continue
            existing_by_key[(s.user_id, s.week_index, s.weekday)] = s.shift_type

    # Determine rep pool: existing user_ids in slots ∪ (optionally) all members.
    user_ids = sorted({s.user_id for s in rotation.slots if s.user_id is not None})
    if not user_ids:
        # Empty rotation — pull all active org members as the candidate pool.
        attrs = rotation_service.list_rep_attributes(db, ctx)
        user_ids = [a["user_id"] for a in attrs]

    reps = rotation_service.load_rep_infos(db, ctx, user_ids)
    if not reps:
        return {
            "proposed_slots": [],
            "validation": {
                "is_valid": False,
                "errors": [{
                    "rule": "no_reps",
                    "severity": "error",
                    "message": "Cannot auto-fill: no reps available",
                    "rep_id": None,
                    "week_index": None,
                    "weekday": None,
                }],
                "warnings": [],
                "coverage": {},
                "rep_summaries": {},
            },
        }

    # Step 1 — Split into Group A and Group B.
    group_A, group_B = _split_into_groups(reps)

    # Step 2 — Per-group shift type assignment.
    shift_type_A = _assign_shift_types(group_A)
    shift_type_B = _assign_shift_types(group_B)

    # Step 3 — Off-day patterns for weekend-ON reps.
    off_patterns = _parse_off_patterns(profile.allowed_off_patterns or [
        "tue-wed", "wed-thu"
    ])
    if not off_patterns:
        # Fallback: bracket Wednesday (Clear Path floor pattern).
        off_patterns = [(1, 2), (2, 3)]

    # Step 4 — For each (week, group), build per-rep day patterns.
    proposed: list[dict] = []
    for week_index in range(rotation.period_weeks):
        # Alternate: even weeks → Group A weekend ON, odd → Group B weekend ON.
        a_weekend_on = (week_index % 2 == 0)
        b_weekend_on = not a_weekend_on

        for group, shift_types, weekend_on in (
            (group_A, shift_type_A, a_weekend_on),
            (group_B, shift_type_B, b_weekend_on),
        ):
            # Among weekend-ON reps, split into the two off-patterns to
            # balance Tue/Thu coverage.
            if weekend_on:
                # Sort reps deterministically (anchor first → predictable Mon
                # priority) then alternate off-pattern assignments.
                sorted_reps = sorted(
                    group,
                    key=lambda r: (
                        TIER_PRIORITY.get(r.tier, 99),
                        0 if r.is_director else 1,
                        r.user_id,
                    ),
                )
                pattern_assignments = {}
                for idx, rep in enumerate(sorted_reps):
                    pattern_assignments[rep.user_id] = off_patterns[
                        idx % len(off_patterns)
                    ]
                for rep in group:
                    pattern = _generate_weekend_on_pattern(
                        shift_types[rep.user_id],
                        pattern_assignments[rep.user_id],
                    )
                    for day, shift in pattern.items():
                        proposed.append({
                            "week_index": week_index,
                            "weekday": day,
                            "user_id": rep.user_id,
                            "shift_type": shift,
                        })
            else:
                for rep in group:
                    pattern = _generate_weekend_off_pattern(shift_types[rep.user_id])
                    for day in WEEKDAYS_ALL:
                        shift = pattern.get(day, SHIFT_OFF)
                        proposed.append({
                            "week_index": week_index,
                            "weekday": day,
                            "user_id": rep.user_id,
                            "shift_type": shift,
                        })

    # Step 4b — Overlay existing slots so manual placements win.
    if existing_by_key:
        for p in proposed:
            key = (p["user_id"], p["week_index"], p["weekday"])
            if key in existing_by_key:
                p["shift_type"] = existing_by_key[key]

    # Step 5 — Validate the proposed plan and return dry-run report.
    slot_infos = [
        RotationSlotInfo(
            week_index=p["week_index"],
            weekday=p["weekday"],
            user_id=p["user_id"],
            shift_type=p["shift_type"],
        )
        for p in proposed
    ]
    report = validate_rotation(reps, slot_infos, rotation.period_weeks, profile)
    return {
        "proposed_slots": proposed,
        "validation": rotation_service.report_to_response_dict(report),
    }
