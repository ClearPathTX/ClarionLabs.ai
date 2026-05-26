"""
Schedule rotation constraint engine.

Pure functions that validate a rotation pattern against a constraint
profile. No DB dependencies — takes plain dataclasses so the same engine
backs the `/validate` API, the auto-fill loop, and the test suite.

The 10 rules implemented here track the Clear Path admissions workbook:
  errors   — 40-hr/wk, 2 consecutive off, E→M turnaround, director daily
             coverage, directors-never-off-same-day, every-other-wknd off
  warnings — target headcount deviation, tier-1 anchoring, new-hire
             pairing, off-pattern whitelist

Weekday convention: 0=Mon ... 6=Sun (matches Python date.weekday()).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

# ------------------------------------------------------------------ shapes

WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY_NUM = {name: idx for idx, name in enumerate(WEEKDAY_NAMES)}

SHIFT_M = "M"
SHIFT_E = "E"
SHIFT_OFF = "OFF"
WORKING_SHIFTS = (SHIFT_M, SHIFT_E)

TIER_ANCHOR = "anchor"
TIER_CLOSER = "closer"
TIER_REGULAR = "regular"
TIER_TRAINEE = "trainee"


@dataclass(frozen=True)
class RepInfo:
    user_id: int
    name: str
    tier: str = TIER_REGULAR
    is_director: bool = False
    preferred_shift: str = "either"      # M | E | either
    eligible_shifts: tuple = (SHIFT_M, SHIFT_E)
    rotation_group: str = "auto"          # A | B | auto


@dataclass(frozen=True)
class RotationSlotInfo:
    week_index: int
    weekday: int                          # 0..6 (Mon..Sun)
    user_id: int
    shift_type: str                       # M | E | OFF


@dataclass
class ConstraintProfileInfo:
    """Effective constraint profile (after merging org default + rotation overrides)."""
    target_headcount: dict = field(default_factory=dict)         # {"mon": {"M": 6, "E": 6}, ...}
    priority_tiers: dict = field(default_factory=dict)            # {"highest": ["mon","fri"], ...}
    require_2_consecutive_off: bool = True
    forbid_e_to_m_turnaround: bool = True
    require_director_daily: bool = True
    forbid_directors_off_same_day: bool = True
    max_shifts_per_week: int = 5
    shift_hours: int = 8
    tier1_anchor_days: list = field(default_factory=list)         # ["mon","fri"]
    pair_new_hires_with_tier1: bool = True
    allowed_off_patterns: list = field(default_factory=list)      # ["tue-wed","wed-thu","sat-sun"]


@dataclass(frozen=True)
class Violation:
    rule: str
    severity: str                          # "error" | "warning"
    message: str
    rep_id: int | None = None
    week_index: int | None = None
    weekday: int | None = None


@dataclass
class ValidationReport:
    violations: list = field(default_factory=list)
    # coverage[week_index][weekday] = {"M": int, "E": int, "total": int}
    coverage: dict = field(default_factory=dict)
    # rep_summaries[user_id][week_index] = {"shifts": int, "hours": int, "shift_type": "M"|"E"|"mixed"}
    rep_summaries: dict = field(default_factory=dict)

    @property
    def errors(self) -> list:
        return [v for v in self.violations if v.severity == "error"]

    @property
    def warnings(self) -> list:
        return [v for v in self.violations if v.severity == "warning"]

    @property
    def is_valid(self) -> bool:
        return not self.errors


# ------------------------------------------------------------------ helpers


def _index_slots(slots: Iterable[RotationSlotInfo]) -> dict:
    """
    Build {(user_id, week_index, weekday) -> shift_type}. Missing entries
    default to OFF — this lets the engine tolerate sparse inputs (e.g.
    partial rotations during the build phase).
    """
    out = {}
    for slot in slots:
        out[(slot.user_id, slot.week_index, slot.weekday)] = slot.shift_type
    return out


def _rep_week_shifts(user_id: int, week_index: int, slot_index: dict) -> list:
    """Ordered list of 7 shift values (Mon..Sun) for this rep+week."""
    return [
        slot_index.get((user_id, week_index, day), SHIFT_OFF)
        for day in range(7)
    ]


def _has_two_consecutive_off(shifts: list, period_neighbor: list | None = None) -> bool:
    """
    Returns True if `shifts` (7 days) contains 2 consecutive OFFs, including
    the wrap-around to the next-week neighbor if provided.

    period_neighbor: the next week's 7-day shift array (so Sun → Mon
    boundary OFFs count). Without it, we only check within the week.
    """
    seq = list(shifts)
    if period_neighbor:
        seq = seq + [period_neighbor[0]]
    for i in range(len(seq) - 1):
        if seq[i] == SHIFT_OFF and seq[i + 1] == SHIFT_OFF:
            return True
    return False


def _shift_type_label(shifts: list) -> str:
    """Returns 'M', 'E', 'mixed', or 'OFF' depending on the working shifts."""
    working = {s for s in shifts if s in WORKING_SHIFTS}
    if not working:
        return SHIFT_OFF
    if len(working) == 1:
        return next(iter(working))
    return "mixed"


# ------------------------------------------------------------------ rules


def _check_40_hour_week(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """Each rep works exactly `max_shifts_per_week` shifts/week."""
    out = []
    target = profile.max_shifts_per_week
    for user_id, rep in reps.items():
        for week in range(period_weeks):
            shifts = _rep_week_shifts(user_id, week, slot_index)
            working = sum(1 for s in shifts if s in WORKING_SHIFTS)
            if working != target:
                out.append(Violation(
                    rule="40_hour_week",
                    severity="error",
                    rep_id=user_id,
                    week_index=week,
                    message=(
                        f"{rep.name} has {working} shifts in week {week + 1} "
                        f"(target: {target} × {profile.shift_hours}h = "
                        f"{target * profile.shift_hours}h)"
                    ),
                ))
    return out


def _check_two_consecutive_off(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """Each rep gets ≥2 consecutive OFF days per week (incl. Sun→next Mon)."""
    if not profile.require_2_consecutive_off:
        return []
    out = []
    for user_id, rep in reps.items():
        for week in range(period_weeks):
            shifts = _rep_week_shifts(user_id, week, slot_index)
            next_week = (week + 1) % period_weeks
            neighbor = _rep_week_shifts(user_id, next_week, slot_index)
            if not _has_two_consecutive_off(shifts, neighbor):
                out.append(Violation(
                    rule="two_consecutive_off",
                    severity="error",
                    rep_id=user_id,
                    week_index=week,
                    message=(
                        f"{rep.name} has no 2 consecutive days off in week "
                        f"{week + 1}"
                    ),
                ))
    return out


def _check_e_to_m_turnaround(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """No rep works E followed by M the next day (incl. cycle wrap)."""
    if not profile.forbid_e_to_m_turnaround:
        return []
    out = []
    for user_id, rep in reps.items():
        # Concatenate all weeks + first day of cycle to detect wrap.
        sequence = []
        for week in range(period_weeks):
            sequence.extend(_rep_week_shifts(user_id, week, slot_index))
        # Add wrap-around: first day of week 0.
        sequence.append(_rep_week_shifts(user_id, 0, slot_index)[0])
        for i in range(len(sequence) - 1):
            if sequence[i] == SHIFT_E and sequence[i + 1] == SHIFT_M:
                # Decode position back to (week, day).
                week = i // 7
                day = i % 7
                out.append(Violation(
                    rule="e_to_m_turnaround",
                    severity="error",
                    rep_id=user_id,
                    week_index=week,
                    weekday=day,
                    message=(
                        f"{rep.name}: evening shift on {WEEKDAY_NAMES[day]} "
                        f"week {week + 1} followed by morning shift the next day"
                    ),
                ))
    return out


def _check_director_coverage(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """≥1 director on duty every day; not all directors OFF same day."""
    if not (profile.require_director_daily or profile.forbid_directors_off_same_day):
        return []
    out = []
    directors = [uid for uid, r in reps.items() if r.is_director]
    if not directors:
        return []  # no directors configured; rule N/A
    for week in range(period_weeks):
        for day in range(7):
            director_shifts = [
                slot_index.get((uid, week, day), SHIFT_OFF) for uid in directors
            ]
            working = [s for s in director_shifts if s in WORKING_SHIFTS]
            if profile.require_director_daily and not working:
                out.append(Violation(
                    rule="director_daily_coverage",
                    severity="error",
                    week_index=week,
                    weekday=day,
                    message=(
                        f"No director on duty {WEEKDAY_NAMES[day]} week {week + 1}"
                    ),
                ))
            # "Never off same day" is implied by ≥1 working when N=1; only
            # meaningful for N≥2. Counted as the same violation to avoid
            # double-flagging the N=1 case.
    return out


def _check_every_other_weekend_off(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """Each rep gets ≥(period_weeks // 2) full weekends off in the cycle."""
    if period_weeks < 2:
        return []
    out = []
    target = period_weeks // 2
    for user_id, rep in reps.items():
        weekends_off = 0
        for week in range(period_weeks):
            sat = slot_index.get((user_id, week, 5), SHIFT_OFF)
            sun = slot_index.get((user_id, week, 6), SHIFT_OFF)
            if sat == SHIFT_OFF and sun == SHIFT_OFF:
                weekends_off += 1
        if weekends_off < target:
            out.append(Violation(
                rule="every_other_weekend_off",
                severity="error",
                rep_id=user_id,
                message=(
                    f"{rep.name} has only {weekends_off} full weekend(s) off "
                    f"in {period_weeks}-week cycle (target: {target})"
                ),
            ))
    return out


def _check_target_headcount(
    reps: dict, slot_index: dict, period_weeks: int,
    profile: ConstraintProfileInfo, coverage: dict
) -> list:
    """Warning — actual vs target headcount per (weekday, shift)."""
    out = []
    if not profile.target_headcount:
        return out
    for week in range(period_weeks):
        for day in range(7):
            day_key = WEEKDAY_NAMES[day]
            targets = profile.target_headcount.get(day_key, {})
            actual = coverage.get(week, {}).get(day, {})
            for shift_type in (SHIFT_M, SHIFT_E):
                target = targets.get(shift_type)
                if target is None:
                    continue
                got = actual.get(shift_type, 0)
                if got != target:
                    delta = got - target
                    sign = "+" if delta > 0 else ""
                    out.append(Violation(
                        rule="target_headcount",
                        severity="warning",
                        week_index=week,
                        weekday=day,
                        message=(
                            f"{day_key.capitalize()} {shift_type} headcount "
                            f"{got} ({sign}{delta} vs target {target}) "
                            f"in week {week + 1}"
                        ),
                    ))
    return out


def _check_tier1_anchor_days(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """Warning — ≥1 anchor (Tier-1) closer working on each priority day."""
    out = []
    if not profile.tier1_anchor_days:
        return out
    anchor_uids = [uid for uid, r in reps.items() if r.tier == TIER_ANCHOR]
    if not anchor_uids:
        return out
    for week in range(period_weeks):
        for day_name in profile.tier1_anchor_days:
            day = WEEKDAY_NUM.get(day_name)
            if day is None:
                continue
            working_anchors = [
                uid for uid in anchor_uids
                if slot_index.get((uid, week, day), SHIFT_OFF) in WORKING_SHIFTS
            ]
            if not working_anchors:
                out.append(Violation(
                    rule="tier1_anchor_days",
                    severity="warning",
                    week_index=week,
                    weekday=day,
                    message=(
                        f"No Tier-1 closer working {day_name} week {week + 1}"
                    ),
                ))
    return out


def _check_new_hire_paired(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """Warning — every shift with a trainee has ≥1 anchor on the same shift."""
    if not profile.pair_new_hires_with_tier1:
        return []
    out = []
    trainee_uids = {uid for uid, r in reps.items() if r.tier == TIER_TRAINEE}
    anchor_uids = {uid for uid, r in reps.items() if r.tier == TIER_ANCHOR}
    if not trainee_uids or not anchor_uids:
        return out
    for week in range(period_weeks):
        for day in range(7):
            for shift_type in WORKING_SHIFTS:
                trainees_on = [
                    uid for uid in trainee_uids
                    if slot_index.get((uid, week, day)) == shift_type
                ]
                if not trainees_on:
                    continue
                anchors_on = [
                    uid for uid in anchor_uids
                    if slot_index.get((uid, week, day)) == shift_type
                ]
                if not anchors_on:
                    names = ", ".join(reps[uid].name for uid in trainees_on)
                    out.append(Violation(
                        rule="new_hire_paired",
                        severity="warning",
                        week_index=week,
                        weekday=day,
                        message=(
                            f"Trainee(s) {names} on {WEEKDAY_NAMES[day]} "
                            f"{shift_type} week {week + 1} without an anchor"
                        ),
                    ))
    return out


def _check_off_pattern_allowed(
    reps: dict, slot_index: dict, period_weeks: int, profile: ConstraintProfileInfo
) -> list:
    """
    Warning — a rep's pair of OFF days must match an allowed pattern.
    If `allowed_off_patterns` is empty, this rule is skipped (any pattern ok).
    """
    if not profile.allowed_off_patterns:
        return []
    allowed = set(p.lower() for p in profile.allowed_off_patterns)
    out = []
    for user_id, rep in reps.items():
        for week in range(period_weeks):
            shifts = _rep_week_shifts(user_id, week, slot_index)
            off_days = [i for i, s in enumerate(shifts) if s == SHIFT_OFF]
            if len(off_days) != 2:
                continue  # rule only applies to the 2-off case
            day_a, day_b = sorted(off_days)
            # Two patterns: (a, b) consecutive within the week, or (5, 6)
            # weekend, or wrap-around (6 + 0 next week — special).
            if day_b - day_a == 1:
                pattern = f"{WEEKDAY_NAMES[day_a]}-{WEEKDAY_NAMES[day_b]}"
                if pattern not in allowed:
                    out.append(Violation(
                        rule="off_pattern_allowed",
                        severity="warning",
                        rep_id=user_id,
                        week_index=week,
                        message=(
                            f"{rep.name} has off-pattern '{pattern}' in week "
                            f"{week + 1} which is not in allowed list"
                        ),
                    ))
    return out


# ------------------------------------------------------------------ coverage


def compute_coverage(slot_index: dict, period_weeks: int) -> dict:
    """coverage[week][day] = {'M': N, 'E': N, 'total': N}"""
    out = {w: {d: {"M": 0, "E": 0, "total": 0} for d in range(7)}
           for w in range(period_weeks)}
    for (_uid, week, day), shift_type in slot_index.items():
        if week >= period_weeks:
            continue
        if shift_type in WORKING_SHIFTS:
            out[week][day][shift_type] += 1
            out[week][day]["total"] += 1
    return out


def compute_rep_summaries(
    reps: dict, slot_index: dict, period_weeks: int,
    profile: ConstraintProfileInfo
) -> dict:
    """rep_summaries[user_id][week] = {'shifts': N, 'hours': N, 'shift_type': str}"""
    out = {}
    for user_id in reps:
        out[user_id] = {}
        for week in range(period_weeks):
            shifts = _rep_week_shifts(user_id, week, slot_index)
            working = [s for s in shifts if s in WORKING_SHIFTS]
            out[user_id][week] = {
                "shifts": len(working),
                "hours": len(working) * profile.shift_hours,
                "shift_type": _shift_type_label(shifts),
            }
    return out


# ------------------------------------------------------------------ entrypoint


def validate_rotation(
    reps: list,
    slots: list,
    period_weeks: int,
    profile: ConstraintProfileInfo,
) -> ValidationReport:
    """
    Run all 10 rules against the rotation. Returns a ValidationReport
    with violations + computed coverage + per-rep summaries.

    reps: list[RepInfo]
    slots: list[RotationSlotInfo]
    period_weeks: 1..N
    profile: ConstraintProfileInfo (already merged with overrides)
    """
    reps_by_id = {r.user_id: r for r in reps}
    slot_index = _index_slots(slots)
    coverage = compute_coverage(slot_index, period_weeks)
    rep_summaries = compute_rep_summaries(reps_by_id, slot_index, period_weeks, profile)

    violations = []
    violations.extend(_check_40_hour_week(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_two_consecutive_off(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_e_to_m_turnaround(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_director_coverage(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_every_other_weekend_off(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_target_headcount(reps_by_id, slot_index, period_weeks, profile, coverage))
    violations.extend(_check_tier1_anchor_days(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_new_hire_paired(reps_by_id, slot_index, period_weeks, profile))
    violations.extend(_check_off_pattern_allowed(reps_by_id, slot_index, period_weeks, profile))

    return ValidationReport(
        violations=violations,
        coverage=coverage,
        rep_summaries=rep_summaries,
    )


def merge_profile_overrides(
    base: ConstraintProfileInfo, overrides: dict
) -> ConstraintProfileInfo:
    """
    Apply rotation-level overrides on top of the org default profile.
    Overrides is the rotation's `constraint_overrides` JSONB.
    """
    if not overrides:
        return base
    fields = {
        "target_headcount", "priority_tiers", "require_2_consecutive_off",
        "forbid_e_to_m_turnaround", "require_director_daily",
        "forbid_directors_off_same_day", "max_shifts_per_week", "shift_hours",
        "tier1_anchor_days", "pair_new_hires_with_tier1", "allowed_off_patterns",
    }
    merged = {f: getattr(base, f) for f in fields}
    for k, v in overrides.items():
        if k in fields:
            merged[k] = v
    return ConstraintProfileInfo(**merged)


# ------------------------------------------------------------------ defaults


def default_admissions_profile() -> ConstraintProfileInfo:
    """
    The Clear Path 12-rep admissions profile, ready-to-use.
    Mon/Fri = highest (12 reps split 6M/6E), Wed = floor (6 reps 3M/3E),
    weekends = secondary (6 reps 3M/3E).
    """
    return ConstraintProfileInfo(
        target_headcount={
            "mon": {"M": 6, "E": 6},
            "tue": {"M": 4, "E": 5},
            "wed": {"M": 3, "E": 3},
            "thu": {"M": 5, "E": 4},
            "fri": {"M": 6, "E": 6},
            "sat": {"M": 3, "E": 3},
            "sun": {"M": 3, "E": 3},
        },
        priority_tiers={
            "highest": ["mon", "fri"],
            "secondary": ["sat", "sun"],
            "third": ["tue", "wed", "thu"],
        },
        require_2_consecutive_off=True,
        forbid_e_to_m_turnaround=True,
        require_director_daily=True,
        forbid_directors_off_same_day=True,
        max_shifts_per_week=5,
        shift_hours=8,
        tier1_anchor_days=["mon", "fri"],
        pair_new_hires_with_tier1=True,
        allowed_off_patterns=["tue-wed", "wed-thu", "sat-sun"],
    )
