"""
Pure-function tests for the schedule rotation constraint engine.

No DB; the engine takes plain dataclasses. Covers all 10 rules using the
canonical Clear Path 12-rep admissions rotation as the happy-path baseline,
then walks each rule with a targeted violation case.
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-schedule-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import pytest

from app.services.schedule_constraints import (
    ConstraintProfileInfo,
    RepInfo,
    RotationSlotInfo,
    SHIFT_E,
    SHIFT_M,
    SHIFT_OFF,
    TIER_ANCHOR,
    TIER_REGULAR,
    TIER_TRAINEE,
    default_admissions_profile,
    merge_profile_overrides,
    validate_rotation,
)


# ---------------------------------------------------------------------------
# Fixtures — Clear Path 12-rep rotation, faithful to the Google Sheet
# ---------------------------------------------------------------------------


def _make_reps() -> list[RepInfo]:
    """The 12-rep roster matching the workbook (6 named + 5 NH placeholders)."""
    return [
        # Group A — Week A weekend ON
        RepInfo(user_id=1, name="Anthony Hayes", tier=TIER_ANCHOR, is_director=True, preferred_shift=SHIFT_M),
        RepInfo(user_id=2, name="Jesse Peterson", tier=TIER_ANCHOR, preferred_shift=SHIFT_E),
        RepInfo(user_id=3, name="Brendan Gruhn", tier=TIER_REGULAR, preferred_shift=SHIFT_M),
        RepInfo(user_id=4, name="NH #2", tier=TIER_TRAINEE, preferred_shift=SHIFT_M),
        RepInfo(user_id=5, name="NH #3", tier=TIER_TRAINEE, preferred_shift=SHIFT_E),
        RepInfo(user_id=6, name="NH #4", tier=TIER_TRAINEE, preferred_shift=SHIFT_E),
        # Group B — Week A weekend OFF
        RepInfo(user_id=7, name="James Hefke", tier=TIER_ANCHOR, is_director=True, preferred_shift=SHIFT_E),
        RepInfo(user_id=8, name="Nella Bartels", tier=TIER_ANCHOR, preferred_shift=SHIFT_E),
        RepInfo(user_id=9, name="Jacob Fisher", tier=TIER_REGULAR, preferred_shift=SHIFT_M),
        RepInfo(user_id=10, name="Noel S", tier=TIER_REGULAR, preferred_shift=SHIFT_E),
        RepInfo(user_id=11, name="NH #1", tier=TIER_TRAINEE, preferred_shift=SHIFT_M),
        RepInfo(user_id=12, name="NH #5", tier=TIER_TRAINEE, preferred_shift=SHIFT_M),
    ]


def _slot(week: int, day: int, user_id: int, shift: str) -> RotationSlotInfo:
    return RotationSlotInfo(week_index=week, weekday=day, user_id=user_id, shift_type=shift)


def _make_canonical_slots() -> list[RotationSlotInfo]:
    """
    Faithful reproduction of the Sheet's 2-week rotation, with one
    correction: Jesse Mon Week A is set to E (not M) to satisfy the
    target_headcount rule. The workbook anomaly is exercised separately.
    """
    slots = []
    # Week 0 (Week A) — Group A weekend ON
    # Anthony (Tue+Wed OFF, M)
    pattern_M_tue_wed_off = {0: "M", 1: "OFF", 2: "OFF", 3: "M", 4: "M", 5: "M", 6: "M"}
    # Jesse (Wed+Thu OFF, E)
    pattern_E_wed_thu_off = {0: "E", 1: "E", 2: "OFF", 3: "OFF", 4: "E", 5: "E", 6: "E"}
    # Brendan (Tue+Wed OFF, M)
    # NH#2 (Wed+Thu OFF, M)
    pattern_M_wed_thu_off = {0: "M", 1: "M", 2: "OFF", 3: "OFF", 4: "M", 5: "M", 6: "M"}
    # NH#3 (Tue+Wed OFF, E)
    pattern_E_tue_wed_off = {0: "E", 1: "OFF", 2: "OFF", 3: "E", 4: "E", 5: "E", 6: "E"}
    # NH#4 (Wed+Thu OFF, E)
    # Group B Wk 0 — Sat+Sun OFF
    pattern_M_weekend_off = {0: "M", 1: "M", 2: "M", 3: "M", 4: "M", 5: "OFF", 6: "OFF"}
    pattern_E_weekend_off = {0: "E", 1: "E", 2: "E", 3: "E", 4: "E", 5: "OFF", 6: "OFF"}

    week_0_assignments = {
        1: pattern_M_tue_wed_off,
        2: pattern_E_wed_thu_off,
        3: pattern_M_tue_wed_off,
        4: pattern_M_wed_thu_off,
        5: pattern_E_tue_wed_off,
        6: pattern_E_wed_thu_off,
        7: pattern_E_weekend_off,
        8: pattern_E_weekend_off,
        9: pattern_M_weekend_off,
        10: pattern_E_weekend_off,
        11: pattern_M_weekend_off,
        12: pattern_M_weekend_off,
    }
    for uid, pat in week_0_assignments.items():
        for day, shift in pat.items():
            slots.append(_slot(0, day, uid, shift))

    # Week 1 (Week B) — Group A weekend OFF, Group B weekend ON
    week_1_assignments = {
        1: pattern_M_weekend_off,
        2: pattern_E_weekend_off,
        3: pattern_M_weekend_off,
        4: pattern_M_weekend_off,
        5: pattern_E_weekend_off,
        6: pattern_E_weekend_off,
        7: pattern_E_tue_wed_off,
        8: pattern_E_wed_thu_off,
        9: pattern_M_tue_wed_off,
        10: pattern_E_wed_thu_off,
        11: pattern_M_tue_wed_off,
        12: pattern_M_wed_thu_off,
    }
    for uid, pat in week_1_assignments.items():
        for day, shift in pat.items():
            slots.append(_slot(1, day, uid, shift))

    return slots


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_canonical_rotation_validates():
    """The Clear Path 2-week rotation should pass all error-level rules."""
    reps = _make_reps()
    slots = _make_canonical_slots()
    profile = default_admissions_profile()
    report = validate_rotation(reps, slots, period_weeks=2, profile=profile)
    # Zero errors. Warnings allowed (target headcount may shift slightly).
    assert report.is_valid, (
        f"Canonical rotation has errors: {[v.message for v in report.errors]}"
    )


def test_canonical_rotation_coverage_math():
    """Mon=12, Fri=12, Wed=6, Sat=Sun=6 (each 3M/3E or 6M/6E)."""
    reps = _make_reps()
    slots = _make_canonical_slots()
    profile = default_admissions_profile()
    report = validate_rotation(reps, slots, period_weeks=2, profile=profile)
    # Week 0 Monday
    assert report.coverage[0][0]["total"] == 12
    # Week 0 Wednesday
    assert report.coverage[0][2]["total"] == 6
    assert report.coverage[0][2]["M"] == 3
    assert report.coverage[0][2]["E"] == 3
    # Week 0 Saturday
    assert report.coverage[0][5]["total"] == 6


def test_canonical_rotation_rep_summaries():
    """Every rep clocks exactly 40 hrs/week in both weeks."""
    reps = _make_reps()
    slots = _make_canonical_slots()
    profile = default_admissions_profile()
    report = validate_rotation(reps, slots, period_weeks=2, profile=profile)
    for uid in [r.user_id for r in reps]:
        for week in (0, 1):
            assert report.rep_summaries[uid][week]["shifts"] == 5
            assert report.rep_summaries[uid][week]["hours"] == 40


# ---------------------------------------------------------------------------
# Per-rule violation tests
# ---------------------------------------------------------------------------


def test_violation_under_40_hours():
    """A rep with only 4 shifts triggers 40_hour_week error."""
    reps = _make_reps()
    slots = _make_canonical_slots()
    # Remove Jesse's Sun shift in week 0 — now he has 4 shifts that week.
    slots = [s for s in slots
             if not (s.user_id == 2 and s.week_index == 0 and s.weekday == 6)]
    slots.append(_slot(0, 6, 2, SHIFT_OFF))
    report = validate_rotation(reps, slots, period_weeks=2, profile=default_admissions_profile())
    errors = [v for v in report.errors if v.rule == "40_hour_week"]
    assert any(v.rep_id == 2 for v in errors)


def test_violation_no_2_consecutive_off():
    """A rep with non-consecutive OFF days should trigger the rule."""
    reps = [RepInfo(user_id=99, name="Solo")]
    # Mon ON, Tue OFF, Wed ON, Thu OFF, Fri ON, Sat ON, Sun ON — 5 working, 2 OFF, none consecutive.
    slots = [
        _slot(0, 0, 99, SHIFT_M),
        _slot(0, 1, 99, SHIFT_OFF),
        _slot(0, 2, 99, SHIFT_M),
        _slot(0, 3, 99, SHIFT_OFF),
        _slot(0, 4, 99, SHIFT_M),
        _slot(0, 5, 99, SHIFT_M),
        _slot(0, 6, 99, SHIFT_M),
    ]
    profile = ConstraintProfileInfo(max_shifts_per_week=5)
    report = validate_rotation(reps, slots, period_weeks=1, profile=profile)
    rule_violations = [v for v in report.errors if v.rule == "two_consecutive_off"]
    assert len(rule_violations) == 1


def test_violation_e_to_m_turnaround():
    """E shift followed by M shift triggers the rule."""
    reps = [RepInfo(user_id=99, name="Solo")]
    slots = [
        _slot(0, 0, 99, SHIFT_E),
        _slot(0, 1, 99, SHIFT_M),  # E -> M, bad
        _slot(0, 2, 99, SHIFT_OFF),
        _slot(0, 3, 99, SHIFT_OFF),
        _slot(0, 4, 99, SHIFT_M),
        _slot(0, 5, 99, SHIFT_M),
        _slot(0, 6, 99, SHIFT_M),
    ]
    profile = ConstraintProfileInfo(max_shifts_per_week=5)
    report = validate_rotation(reps, slots, period_weeks=1, profile=profile)
    rule_violations = [v for v in report.errors if v.rule == "e_to_m_turnaround"]
    assert len(rule_violations) >= 1


def test_violation_e_to_m_at_cycle_boundary():
    """End-of-cycle Sun-E followed by Mon-M of week 0 should trigger."""
    reps = [RepInfo(user_id=99, name="Solo")]
    # Week 0 ends Sun with E. Week 0 starts Mon with M. In a 1-week cycle,
    # that wraps and forms an E->M.
    slots = [
        _slot(0, 0, 99, SHIFT_M),
        _slot(0, 1, 99, SHIFT_OFF),
        _slot(0, 2, 99, SHIFT_OFF),
        _slot(0, 3, 99, SHIFT_E),
        _slot(0, 4, 99, SHIFT_E),
        _slot(0, 5, 99, SHIFT_E),
        _slot(0, 6, 99, SHIFT_E),
    ]
    profile = ConstraintProfileInfo(max_shifts_per_week=5)
    report = validate_rotation(reps, slots, period_weeks=1, profile=profile)
    rule_violations = [v for v in report.errors if v.rule == "e_to_m_turnaround"]
    assert len(rule_violations) >= 1


def test_violation_no_director_on_duty():
    """If both directors are OFF the same day, rule fires."""
    director = RepInfo(user_id=1, name="A", is_director=True, preferred_shift=SHIFT_M)
    other = RepInfo(user_id=2, name="B", preferred_shift=SHIFT_M)
    # Mon: director OFF, other working. Should error on director_daily.
    slots = [
        _slot(0, 0, 1, SHIFT_OFF),
        _slot(0, 1, 1, SHIFT_OFF),
        _slot(0, 2, 1, SHIFT_M),
        _slot(0, 3, 1, SHIFT_M),
        _slot(0, 4, 1, SHIFT_M),
        _slot(0, 5, 1, SHIFT_M),
        _slot(0, 6, 1, SHIFT_M),
        _slot(0, 0, 2, SHIFT_M),
        _slot(0, 1, 2, SHIFT_M),
        _slot(0, 2, 2, SHIFT_M),
        _slot(0, 3, 2, SHIFT_M),
        _slot(0, 4, 2, SHIFT_M),
        _slot(0, 5, 2, SHIFT_OFF),
        _slot(0, 6, 2, SHIFT_OFF),
    ]
    profile = ConstraintProfileInfo(max_shifts_per_week=5)
    report = validate_rotation([director, other], slots, period_weeks=1, profile=profile)
    rule_violations = [v for v in report.errors if v.rule == "director_daily_coverage"]
    # Monday + Tuesday director OFF — should fire on Mon at least.
    assert any(v.weekday == 0 for v in rule_violations)


def test_violation_every_other_weekend_off():
    """A 2-week rotation where rep works every weekend should fire."""
    reps = [RepInfo(user_id=99, name="Workhorse")]
    slots = []
    for week in (0, 1):
        for day in range(5):
            slots.append(_slot(week, day, 99, SHIFT_OFF))
        slots.append(_slot(week, 5, 99, SHIFT_M))  # Sat ON both weeks
        slots.append(_slot(week, 6, 99, SHIFT_M))  # Sun ON both weeks
    profile = ConstraintProfileInfo(
        max_shifts_per_week=2,
        require_2_consecutive_off=False,  # disable so this rule isolates
    )
    report = validate_rotation(reps, slots, period_weeks=2, profile=profile)
    rule_violations = [v for v in report.errors if v.rule == "every_other_weekend_off"]
    assert any(v.rep_id == 99 for v in rule_violations)


def test_warning_target_headcount_deviation():
    """Mon getting 7M (vs target 6M) triggers a warning."""
    # Quick canonical rotation with Jesse forced to M on Mon week 0 (the
    # workbook's Jesse anomaly).
    reps = _make_reps()
    slots = _make_canonical_slots()
    # Flip Jesse Mon week 0 from E to M.
    slots = [s for s in slots
             if not (s.user_id == 2 and s.week_index == 0 and s.weekday == 0)]
    slots.append(_slot(0, 0, 2, SHIFT_M))
    report = validate_rotation(reps, slots, period_weeks=2, profile=default_admissions_profile())
    headcount_warnings = [v for v in report.warnings if v.rule == "target_headcount"]
    # Mon Week 0 should have at least one deviation warning.
    assert any(v.week_index == 0 and v.weekday == 0 for v in headcount_warnings)


def test_warning_tier1_not_anchored_on_priority_day():
    """If no Tier-1 closer works Mon, warning fires."""
    rep = RepInfo(user_id=1, name="Rep", tier=TIER_REGULAR, preferred_shift=SHIFT_M)
    slots = [_slot(0, d, 1, SHIFT_M if d < 5 else SHIFT_OFF) for d in range(7)]
    profile = ConstraintProfileInfo(
        max_shifts_per_week=5,
        tier1_anchor_days=["mon", "fri"],
        require_2_consecutive_off=False,
    )
    report = validate_rotation([rep], slots, period_weeks=1, profile=profile)
    # No anchors exist, so the rule returns no violations (skipped).
    # Add an anchor who is OFF Mon to trigger.
    anchor = RepInfo(user_id=2, name="Anchor", tier=TIER_ANCHOR, preferred_shift=SHIFT_M)
    slots_with_anchor = slots + [
        _slot(0, d, 2, SHIFT_OFF if d == 0 else SHIFT_M) for d in range(7)
    ]
    # Filter the (0,0,2,SHIFT_OFF) — make sure anchor is OFF on Mon.
    report2 = validate_rotation(
        [rep, anchor], slots_with_anchor, period_weeks=1, profile=profile
    )
    rule_warnings = [v for v in report2.warnings if v.rule == "tier1_anchor_days"]
    assert any(v.weekday == 0 for v in rule_warnings)


def test_warning_trainee_without_anchor():
    """A shift with a trainee but no anchor on the same shift warns."""
    trainee = RepInfo(user_id=1, name="NH", tier=TIER_TRAINEE, preferred_shift=SHIFT_M)
    anchor = RepInfo(user_id=2, name="Anc", tier=TIER_ANCHOR, preferred_shift=SHIFT_E)
    # Mon: trainee on M, anchor on E. No anchor on M → warning.
    slots = [
        _slot(0, 0, 1, SHIFT_M),
        _slot(0, 0, 2, SHIFT_E),
    ]
    # Pad rest of week so 40-hr rule doesn't blow up.
    for d in range(1, 5):
        slots.append(_slot(0, d, 1, SHIFT_M))
        slots.append(_slot(0, d, 2, SHIFT_E))
    for d in (5, 6):
        slots.append(_slot(0, d, 1, SHIFT_OFF))
        slots.append(_slot(0, d, 2, SHIFT_OFF))
    profile = ConstraintProfileInfo(
        max_shifts_per_week=5,
        require_2_consecutive_off=False,
        pair_new_hires_with_tier1=True,
    )
    report = validate_rotation([trainee, anchor], slots, period_weeks=1, profile=profile)
    rule_warnings = [v for v in report.warnings if v.rule == "new_hire_paired"]
    assert any(v.weekday == 0 for v in rule_warnings)


def test_merge_profile_overrides():
    """constraint_overrides applies on top of the base profile."""
    base = default_admissions_profile()
    overridden = merge_profile_overrides(base, {"max_shifts_per_week": 4})
    assert overridden.max_shifts_per_week == 4
    # Other fields preserved
    assert overridden.shift_hours == base.shift_hours
    assert overridden.target_headcount == base.target_headcount


def test_default_admissions_profile_is_self_consistent():
    """Sanity: defaults parse, are not empty, and have all keys."""
    profile = default_admissions_profile()
    for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
        assert day in profile.target_headcount
        assert "M" in profile.target_headcount[day]
        assert "E" in profile.target_headcount[day]
    assert profile.allowed_off_patterns
    assert profile.tier1_anchor_days
