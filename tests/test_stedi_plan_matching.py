"""Unit tests for `match_entered_plan` in stedi_service (ClickUp 86e12jq67).

Pure-function tests — no DB, no network, no PHI. Fixtures use obviously-fake
names and group numbers to avoid any chance of real-patient data in the repo.
"""
from __future__ import annotations

from app.services.stedi_service import (
    _is_trivial_plan_name,
    _plan_status_label,
    _serialize_other_plan,
    match_entered_plan,
)


def _entry(status_code: str, plan_details: str, **extra) -> dict:
    """Build a synthetic planStatus[] entry."""
    return {
        "statusCode": status_code,
        "status": "Active Coverage" if status_code == "1" else "Inactive",
        "planDetails": plan_details,
        "serviceTypeCodes": ["30"],
        **extra,
    }


# ---------- _is_trivial_plan_name ----------

class TestIsTrivialPlanName:
    def test_empty_is_trivial(self):
        assert _is_trivial_plan_name("", None) is True
        assert _is_trivial_plan_name(None, None) is True
        assert _is_trivial_plan_name("   ", None) is True

    def test_single_token_is_trivial(self):
        assert _is_trivial_plan_name("Kaiser", "Kaiser Permanente") is True

    def test_matches_payer_name_is_trivial(self):
        assert _is_trivial_plan_name("Kaiser Permanente", "Kaiser Permanente") is True
        assert _is_trivial_plan_name("kaiser permanente", "Kaiser Permanente") is True

    def test_distinctive_plan_name_is_not_trivial(self):
        assert _is_trivial_plan_name("Oregon Educators Dental", "Kaiser Permanente") is False
        assert _is_trivial_plan_name("Amazon HMO OPS Single", None) is False


# ---------- Tier 1: no entries ----------

class TestNoEntries:
    def test_empty_list_returns_unknown(self):
        matched, others, status = match_entered_plan([], {})
        assert matched is None
        assert others == []
        assert status == "Unknown"

    def test_none_returns_unknown(self):
        matched, others, status = match_entered_plan(None, None)
        assert matched is None
        assert others == []
        assert status == "Unknown"


# ---------- Tier 2: single entry ----------

class TestSingleEntry:
    def test_single_active_entry(self):
        entries = [_entry("1", "SYNTHETIC HMO PLAN")]
        matched, others, status = match_entered_plan(entries, {})
        assert matched is entries[0]
        assert others == []
        assert status == "Active"

    def test_single_inactive_entry(self):
        entries = [_entry("6", "TERMINATED PLAN")]
        matched, others, status = match_entered_plan(entries, {})
        assert matched is entries[0]
        assert others == []
        assert status == "Inactive"


# ---------- Tier 3: homogeneous ----------

class TestHomogeneousEntries:
    def test_all_active(self):
        entries = [
            _entry("1", "PLAN ONE"),
            _entry("1", "PLAN TWO"),
            _entry("1", "PLAN THREE"),
        ]
        matched, others, status = match_entered_plan(entries, {})
        # Consensus — no need to pick a specific entry
        assert matched is None
        assert others == []
        assert status == "Active"

    def test_all_inactive(self):
        entries = [
            _entry("6", "TERMINATED ONE"),
            _entry("6", "TERMINATED TWO"),
        ]
        matched, others, status = match_entered_plan(entries, {})
        assert matched is None
        assert others == []
        assert status == "Inactive"


# ---------- Tier 4a: group_number substring match ----------

class TestGroupNumberMatch:
    def test_group_number_substring_match_wins(self):
        entries = [
            _entry("1", "AMAZON HMO OPS SINGLE"),
            _entry("6", "GRP 99999 - TERMINATED PRIOR HMO"),
            _entry("6", "DENTAL PLAN 999-ORTHO"),
        ]
        matched, others, status = match_entered_plan(
            entries, {"group_number": "99999"}
        )
        assert matched is entries[1]
        assert status == "Inactive"
        # The one Active is surfaced as other_active
        assert len(others) == 1
        assert others[0] is entries[0]

    def test_group_number_case_insensitive(self):
        entries = [
            _entry("1", "UPPER HMO"),
            _entry("6", "Something abc-123 specific"),
        ]
        matched, _, status = match_entered_plan(
            entries, {"group_number": "ABC-123"}
        )
        assert matched is entries[1]
        assert status == "Inactive"


# ---------- Tier 4b: fuzzy plan_name ----------

class TestPlanNameFuzzyMatch:
    def test_fuzzy_match_above_threshold(self):
        # Mixes SYN-prefix synthetic names; distinctive multi-token plan names so
        # _is_trivial_plan_name doesn't short-circuit.
        entries = [
            _entry("1", "SYN EMPLOYER HMO PLAN"),
            _entry("6", "SYN OREGON EDUCATORS DENTAL PLUS ORTHO"),
        ]
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": "Oregon Educators Dental", "payer_name": "SynPayer"},
        )
        assert matched is entries[1]
        assert status == "Inactive"
        assert len(others) == 1

    def test_trivial_plan_name_skips_fuzzy(self):
        # plan_name == payer_name → skip fuzzy path → fall through to Mixed
        entries = [
            _entry("1", "SYN EMPLOYER HMO PLAN"),
            _entry("6", "SYN OREGON EDUCATORS DENTAL"),
        ]
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": "Kaiser Permanente", "payer_name": "Kaiser Permanente"},
        )
        assert matched is None
        assert status == "Mixed"
        # other_active_plans contains all Actives
        assert len(others) == 1
        assert others[0] is entries[0]

    def test_fuzzy_below_threshold_falls_through_to_mixed(self):
        entries = [
            _entry("1", "SYN COMPLETELY UNRELATED BRAND ONE"),
            _entry("6", "SYN ANOTHER UNRELATED BRAND TWO"),
        ]
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": "XylophoneZebra Quartz", "payer_name": "SynPayer"},
        )
        assert matched is None
        assert status == "Mixed"


# ---------- Tier 4c: mixed, no match — Kaiser reproduction ----------

class TestMixedNoMatch:
    def test_kaiser_repro_shape_falls_to_mixed(self):
        """Reproduction of the ClickUp 86e12jq67 scenario: Stedi returned 3 entries
        for the member, 1 Active + 2 Inactive, with cryptic planDetails that don't
        embed the group number. policy has just 'Kaiser Permanente' as plan_name
        (the payer name). Expected outcome: Mixed, other_active_plans lists the
        one Active plan for agent follow-up."""
        entries = [
            _entry("1", "SYN AMAZON HMO OPS SINGLE"),
            _entry("6", "SYN HMO MED 1-ACTIVE-TIER"),
            _entry("6", "SYN OREGON EDUCATORS DENTAL 8+ORTHO"),
        ]
        matched, others, status = match_entered_plan(
            entries,
            {
                "group_number": "SYN-99999",  # not in any planDetails
                "plan_name": "Kaiser Permanente",  # trivial (matches payer)
                "payer_name": "Kaiser Permanente",
            },
        )
        assert matched is None
        assert status == "Mixed"
        assert len(others) == 1
        assert others[0]["planDetails"] == "SYN AMAZON HMO OPS SINGLE"

    def test_empty_policy_context_on_mixed(self):
        entries = [
            _entry("1", "PLAN A"),
            _entry("6", "PLAN B"),
        ]
        matched, others, status = match_entered_plan(entries, {})
        assert matched is None
        assert status == "Mixed"
        assert len(others) == 1


# ---------- _serialize_other_plan ----------

class TestSerializeOtherPlan:
    def test_serialize_shape(self):
        entry = _entry("1", "EXAMPLE PLAN", extraField="ignored")
        serialized = _serialize_other_plan(entry)
        assert serialized == {
            "plan_details": "EXAMPLE PLAN",
            "status": "Active Coverage",
            "status_code": "1",
            "service_type_codes": ["30"],
        }

    def test_serialize_missing_fields(self):
        serialized = _serialize_other_plan({"statusCode": "1"})
        assert serialized["plan_details"] is None
        assert serialized["status"] == "Active"
        assert serialized["service_type_codes"] == []


# ---------- Back-compat: legacy path when policy_context is None ----------

class TestParseResponseLegacyPath:
    """parse_response without policy_context preserves pre-fix 'any Active wins'
    behavior for call sites we haven't updated (imports.py, crm/vob.py, etc.).
    """

    def test_legacy_any_active_wins(self):
        from app.services.stedi_service import StediService
        svc = StediService()
        response = {
            "planStatus": [
                _entry("1", "PLAN A"),
                _entry("6", "PLAN B"),
            ],
            "benefitsInformation": [],
        }
        parsed = svc.parse_response(response)  # no policy_context
        assert parsed["is_active"] is True
        assert parsed["coverage_status"] == "Active"
        # New fields untouched on legacy path
        assert parsed["matched_plan_status"] is None
        assert parsed["matched_plan_details"] is None
        assert parsed["other_active_plans"] is None

    def test_matcher_path_with_mixed_context(self):
        from app.services.stedi_service import StediService
        svc = StediService()
        response = {
            "planStatus": [
                _entry("1", "SYN AMAZON HMO"),
                _entry("6", "SYN OLD PLAN"),
            ],
            "benefitsInformation": [],
        }
        parsed = svc.parse_response(
            response,
            policy_context={
                "group_number": "SYN-NOT-IN-RESPONSE",
                "plan_name": "Kaiser Permanente",
                "payer_name": "Kaiser Permanente",
            },
        )
        assert parsed["is_active"] is False
        assert parsed["coverage_status"] == "Mixed — please verify manually"
        assert parsed["matched_plan_status"] == "Mixed"
        assert parsed["matched_plan_details"] is None
        assert parsed["other_active_plans"] is not None
        assert len(parsed["other_active_plans"]) == 1
        assert parsed["other_active_plans"][0]["plan_details"] == "SYN AMAZON HMO"
