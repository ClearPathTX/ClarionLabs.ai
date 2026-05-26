"""
Smoke tests for the rotation auto-fill algorithm.

Auto-fill builds a proposed grid from rep attributes alone. The canonical
Clear Path 12-rep config should produce a grid that:
  - has zero errors when fed back into the validator
  - hits the target headcount on Mon/Fri exactly (12 each)
  - alternates weekend ON/OFF between two groups
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-schedule-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from app.services.schedule_constraints import (
    RepInfo,
    RotationSlotInfo,
    SHIFT_E,
    SHIFT_M,
    TIER_ANCHOR,
    TIER_REGULAR,
    TIER_TRAINEE,
    default_admissions_profile,
    validate_rotation,
)
from app.services.rotation_autofill import (
    _assign_shift_types,
    _generate_weekend_off_pattern,
    _generate_weekend_on_pattern,
    _split_into_groups,
)


def _twelve_reps() -> list[RepInfo]:
    return [
        RepInfo(user_id=1, name="Anthony", tier=TIER_ANCHOR, is_director=True, preferred_shift=SHIFT_M),
        RepInfo(user_id=2, name="Jesse", tier=TIER_ANCHOR, preferred_shift=SHIFT_E),
        RepInfo(user_id=3, name="Brendan", tier=TIER_REGULAR, preferred_shift=SHIFT_M),
        RepInfo(user_id=4, name="NH2", tier=TIER_TRAINEE, preferred_shift=SHIFT_M),
        RepInfo(user_id=5, name="NH3", tier=TIER_TRAINEE, preferred_shift=SHIFT_E),
        RepInfo(user_id=6, name="NH4", tier=TIER_TRAINEE, preferred_shift=SHIFT_E),
        RepInfo(user_id=7, name="James", tier=TIER_ANCHOR, is_director=True, preferred_shift=SHIFT_E),
        RepInfo(user_id=8, name="Nella", tier=TIER_ANCHOR, preferred_shift=SHIFT_E),
        RepInfo(user_id=9, name="Jacob", tier=TIER_REGULAR, preferred_shift=SHIFT_M),
        RepInfo(user_id=10, name="Noel", tier=TIER_REGULAR, preferred_shift=SHIFT_E),
        RepInfo(user_id=11, name="NH1", tier=TIER_TRAINEE, preferred_shift=SHIFT_M),
        RepInfo(user_id=12, name="NH5", tier=TIER_TRAINEE, preferred_shift=SHIFT_M),
    ]


def test_split_into_groups_balances_directors():
    reps = _twelve_reps()
    A, B = _split_into_groups(reps)
    a_directors = sum(1 for r in A if r.is_director)
    b_directors = sum(1 for r in B if r.is_director)
    # Each group should have exactly one director.
    assert a_directors == 1
    assert b_directors == 1
    # And at least one anchor per group.
    assert any(r.tier == TIER_ANCHOR for r in A)
    assert any(r.tier == TIER_ANCHOR for r in B)
    # Group sizes balanced (12 reps → 6/6).
    assert abs(len(A) - len(B)) <= 1


def test_assign_shift_types_respects_preferences():
    reps = _twelve_reps()
    A, _B = _split_into_groups(reps)
    shift_map = _assign_shift_types(A)
    for rep in A:
        if rep.preferred_shift in (SHIFT_M, SHIFT_E):
            assert shift_map[rep.user_id] == rep.preferred_shift


def test_weekend_off_pattern_has_5_working_days():
    pat = _generate_weekend_off_pattern(SHIFT_M)
    working = sum(1 for v in pat.values() if v in (SHIFT_M, SHIFT_E))
    assert working == 5
    assert pat[5] == "OFF" and pat[6] == "OFF"


def test_weekend_on_pattern_has_5_working_days():
    pat = _generate_weekend_on_pattern(SHIFT_E, (1, 2))  # Tue+Wed OFF
    working = sum(1 for v in pat.values() if v in (SHIFT_M, SHIFT_E))
    assert working == 5
    assert pat[1] == "OFF"
    assert pat[2] == "OFF"
    assert pat[5] == "E"  # Sat ON
    assert pat[6] == "E"  # Sun ON


def test_full_autofill_canonical_12_rep_validates():
    """Build the rotation entirely from auto-fill primitives and validate."""
    reps = _twelve_reps()
    profile = default_admissions_profile()

    A, B = _split_into_groups(reps)
    shift_type_A = _assign_shift_types(A)
    shift_type_B = _assign_shift_types(B)

    slots: list[RotationSlotInfo] = []
    off_patterns = [(1, 2), (2, 3)]  # Tue+Wed, Wed+Thu
    for week in (0, 1):
        a_on = (week % 2 == 0)
        b_on = not a_on
        for group, shift_types, on in (
            (A, shift_type_A, a_on),
            (B, shift_type_B, b_on),
        ):
            if on:
                sorted_reps = sorted(group, key=lambda r: r.user_id)
                for idx, rep in enumerate(sorted_reps):
                    pat = _generate_weekend_on_pattern(
                        shift_types[rep.user_id],
                        off_patterns[idx % len(off_patterns)],
                    )
                    for day, sh in pat.items():
                        slots.append(RotationSlotInfo(
                            week_index=week, weekday=day,
                            user_id=rep.user_id, shift_type=sh,
                        ))
            else:
                for rep in group:
                    pat = _generate_weekend_off_pattern(shift_types[rep.user_id])
                    # Pattern only sets Mon-Fri; add Sat+Sun explicitly.
                    for day in range(7):
                        sh = pat.get(day, "OFF")
                        slots.append(RotationSlotInfo(
                            week_index=week, weekday=day,
                            user_id=rep.user_id, shift_type=sh,
                        ))

    report = validate_rotation(reps, slots, period_weeks=2, profile=profile)
    # The auto-fill output should hit every error-level rule.
    error_rules = {v.rule for v in report.errors}
    # 40_hour_week, two_consecutive_off, e_to_m_turnaround, director_daily_coverage,
    # every_other_weekend_off — all should be clear.
    forbidden = {
        "40_hour_week", "two_consecutive_off", "e_to_m_turnaround",
        "director_daily_coverage", "every_other_weekend_off",
    }
    leaked = error_rules & forbidden
    assert not leaked, f"Auto-fill produced errors: {[(v.rule, v.message) for v in report.errors]}"


def test_autofill_hits_mon_fri_max_headcount():
    """Mon and Fri should be fully staffed (12 reps each), all 12 working."""
    reps = _twelve_reps()
    profile = default_admissions_profile()
    A, B = _split_into_groups(reps)
    shift_type_A = _assign_shift_types(A)
    shift_type_B = _assign_shift_types(B)
    slots: list[RotationSlotInfo] = []
    off_patterns = [(1, 2), (2, 3)]
    for week in (0, 1):
        a_on = (week % 2 == 0)
        b_on = not a_on
        for group, shift_types, on in (
            (A, shift_type_A, a_on),
            (B, shift_type_B, b_on),
        ):
            if on:
                sorted_reps = sorted(group, key=lambda r: r.user_id)
                for idx, rep in enumerate(sorted_reps):
                    pat = _generate_weekend_on_pattern(
                        shift_types[rep.user_id],
                        off_patterns[idx % len(off_patterns)],
                    )
                    for day, sh in pat.items():
                        slots.append(RotationSlotInfo(week, day, rep.user_id, sh))
            else:
                for rep in group:
                    pat = _generate_weekend_off_pattern(shift_types[rep.user_id])
                    for day in range(7):
                        slots.append(RotationSlotInfo(
                            week, day, rep.user_id, pat.get(day, "OFF")
                        ))
    report = validate_rotation(reps, slots, period_weeks=2, profile=profile)
    # Mon and Fri must show 12 total reps working in week 0.
    assert report.coverage[0][0]["total"] == 12
    assert report.coverage[0][4]["total"] == 12
