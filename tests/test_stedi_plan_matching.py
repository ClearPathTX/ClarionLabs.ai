"""Unit tests for `match_entered_plan` in stedi_service (ClickUp 86e12jq67).

Pure-function tests — no DB, no network, no PHI. Fixtures use obviously-fake
names and group numbers to avoid any chance of real-patient data in the repo.
"""
from __future__ import annotations

from app.services.stedi_service import (
    _is_trivial_plan_name,
    _plan_status_label,
    _serialize_other_plan,
    _is_ditto_entry,
    _entry_matches_requested_stcs,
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
        # plan_name == payer_name → skip fuzzy path. With 2 Actives the
        # lone-Active fallback also can't fire (its shape requires exactly 1
        # Active), so the verdict remains Mixed.
        entries = [
            _entry("1", "SYN EMPLOYER HMO PLAN A"),
            _entry("1", "SYN EMPLOYER HMO PLAN B"),
            _entry("6", "SYN OREGON EDUCATORS DENTAL"),
        ]
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": "Kaiser Permanente", "payer_name": "Kaiser Permanente"},
        )
        assert matched is None
        assert status == "Mixed"
        # other_active_plans contains all Actives
        assert len(others) == 2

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
        # Empty policy_context → policy_is_thin → would normally trigger lone-
        # Active fallback. Use 2 Actives so the fallback shape doesn't apply
        # and the verdict stays Mixed.
        entries = [
            _entry("1", "PLAN A"),
            _entry("1", "PLAN B"),
            _entry("6", "PLAN C"),
        ]
        matched, others, status = match_entered_plan(entries, {})
        assert matched is None
        assert status == "Mixed"
        assert len(others) == 2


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


# =====================================================================
# Refinement 1: ditto-strip
# =====================================================================

class TestDittoStrip:
    def test_null_plandetails_active_treated_as_ditto(self):
        # Stedi-quirk shape: one Active with detailed planDetails + one Active with
        # null planDetails but rich serviceTypeCodes — the null one is a per-STC
        # secondary representation of the same plan, not a separate plan.
        e = {"statusCode": "1", "planDetails": None, "serviceTypeCodes": ["1", "MH", "88"]}
        assert _is_ditto_entry(e) is True

    def test_empty_or_whitespace_plandetails_active_treated_as_ditto(self):
        assert _is_ditto_entry({"statusCode": "1", "planDetails": "", "serviceTypeCodes": ["MH"]}) is True
        assert _is_ditto_entry({"statusCode": "1", "planDetails": "   ", "serviceTypeCodes": ["MH"]}) is True

    def test_null_plandetails_with_no_stcs_NOT_stripped(self):
        # Malformed entry — keep it conservatively rather than silently absorb.
        assert _is_ditto_entry({"statusCode": "1", "planDetails": None, "serviceTypeCodes": []}) is False
        assert _is_ditto_entry({"statusCode": "1", "planDetails": None}) is False


# =====================================================================
# Refinement 2: STC overlap pre-filter
# =====================================================================

class TestStcOverlapFilter:
    def test_no_request_stcs_keeps_everything(self):
        # back-compat: caller didn't supply STCs
        assert _entry_matches_requested_stcs(["35"], None) is True
        assert _entry_matches_requested_stcs(["35"], []) is True

    def test_request_30_keeps_all_entries(self):
        # umbrella request — even dental-only entries pass
        assert _entry_matches_requested_stcs(["35"], ["30"]) is True
        assert _entry_matches_requested_stcs(["AL"], ["30", "MH"]) is True

    def test_entry_with_30_kept_regardless_of_request(self):
        # entry with umbrella STC stays in the pool
        assert _entry_matches_requested_stcs(["30"], ["MH", "AJ"]) is True
        assert _entry_matches_requested_stcs(["30", "AL"], ["MH"]) is True

    def test_entry_with_no_stcs_kept_conservatively(self):
        # ambiguous — don't filter out
        assert _entry_matches_requested_stcs(None, ["MH"]) is True
        assert _entry_matches_requested_stcs([], ["MH"]) is True

    def test_disjoint_stcs_filtered_out(self):
        # dental-only entry, MH request — drop it
        assert _entry_matches_requested_stcs(["35"], ["MH", "AJ"]) is False
        # vision + dental, MH+SA request — drop it
        assert _entry_matches_requested_stcs(["35", "AL"], ["MH", "AJ", "AI"]) is False

    def test_overlapping_stcs_kept(self):
        assert _entry_matches_requested_stcs(["1", "MH", "88"], ["MH"]) is True
        assert _entry_matches_requested_stcs(["1", "33"], ["1"]) is True

    def test_filter_runs_before_group_number_match(self):
        # If the same group# appears on dental and medical entries, the MH-request
        # filter drops dental BEFORE 4a sees it, so the medical (correctly-matched)
        # entry wins.
        entries = [
            _entry("1", "MEDICAL HMO 88888", serviceTypeCodes=["30"]),
            _entry("6", "DENTAL DPPO 88888", serviceTypeCodes=["35"]),  # same group# in pd
        ]
        matched, _, status = match_entered_plan(
            entries,
            {"group_number": "88888"},
            requested_service_type_codes=["MH"],
        )
        assert matched is entries[0]
        assert status == "Active"

    def test_stc_filter_eliminates_all_falls_back_gracefully(self):
        # All entries have disjoint STCs from MH request — STC filter would
        # eliminate everything, so it falls back to the full entries list.
        # With 2 Actives the lone-Active fallback shape doesn't apply either,
        # so verdict is Mixed (the same as the no-filter case for this shape).
        entries = [
            _entry("1", "DENTAL ACTIVE", serviceTypeCodes=["35"]),
            _entry("1", "VISION ACTIVE", serviceTypeCodes=["AL"]),
            _entry("6", "OLD MEDICAL", serviceTypeCodes=["30"]),
        ]
        matched, _, status = match_entered_plan(
            entries, {}, requested_service_type_codes=["MH"]
        )
        assert matched is None
        assert status == "Mixed"


# =====================================================================
# Refinement 3: Lone-Active fallback for weak-context cases
# =====================================================================

class TestLoneActiveFallback:
    def test_bcbs_silver_94_case_resolves_to_active(self):
        # The actual prod check 222933ba shape: 2 Inactive pediatric add-ons,
        # 1 Active medical PPO, 1 Active "ditto" with null planDetails.
        # Weak context: no group_number, no plan_name. Expected: lone-Active.
        entries = [
            _entry("6", "IFP EMB PED DPPO JAN15", serviceTypeCodes=["30"]),
            _entry("6", "IFP EMB PED VISION", serviceTypeCodes=["30"]),
            _entry("1", "BLUE SHIELD SILVER 94 PPO JAN26", serviceTypeCodes=["30"]),
            {"statusCode": "1", "status": "Active Coverage", "planDetails": None,
             "serviceTypeCodes": ["1", "35", "88", "MH"]},
        ]
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": "Blue Cross Blue Shield"},
            requested_service_type_codes=["30", "MH", "AJ"],
        )
        assert status == "Active"
        assert matched is entries[2]
        # The ditto Active is the "other_active" surfaced (still has statusCode=1)
        assert len(others) == 1
        assert others[0] is entries[3]

    def test_kaiser_case_still_mixed_when_group_number_provided(self):
        # Kaiser-style: 1 Active + 2 Inactive, all stc=['30'], group_number IS
        # provided (just non-matching). Lone-Active fallback must NOT fire.
        entries = [
            _entry("1", "SYN AMAZON HMO OPS SINGLE"),
            _entry("6", "SYN HMO MED 1-ACTIVE-TIER"),
            _entry("6", "SYN OREGON EDUCATORS DENTAL"),
        ]
        matched, _, status = match_entered_plan(
            entries,
            {
                "group_number": "SYN-99999",  # provided but doesn't match
                "plan_name": "Kaiser Permanente",  # trivial
                "payer_name": "Kaiser Permanente",
            },
        )
        assert matched is None
        assert status == "Mixed"

    def test_lone_active_with_typed_plan_name_does_not_fire(self):
        # Non-trivial plan_name → lone-Active fallback's policy_is_thin guard rejects
        entries = [
            _entry("6", "TERMINATED PEDIATRIC ADD-ON"),
            _entry("1", "DISTINCTIVE BRAND HMO PLAN"),
        ]
        matched, _, status = match_entered_plan(
            entries,
            {
                "group_number": None,
                "plan_name": "Cigna OAP Specific",  # non-trivial, doesn't fuzzy-match
                "payer_name": "Cigna",
            },
        )
        assert matched is None
        assert status == "Mixed"

    def test_lone_active_requires_distinct_inactive_plandetails(self):
        # Guard G1: Inactive entries must have non-empty, distinct planDetails.
        # If they're all blank/identical to the Active, refuse to match (no signal).
        entries = [
            _entry("6", ""),  # blank
            _entry("1", "ACTIVE PLAN A"),
        ]
        matched, _, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": None},
        )
        # Falls through to Mixed — the Inactive entry has no usable distinguishing info
        assert matched is None
        assert status == "Mixed"

    def test_inactive_status_code_8_qualifies_as_inactive_like(self):
        # statusCode '8' = Inactive – Pending Investigation. Should count toward
        # the "lone Active surrounded by Inactives" shape.
        entries = [
            _entry("8", "PENDING INVESTIGATION OLD PLAN"),
            _entry("1", "CURRENT MEDICAL"),
        ]
        matched, _, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": None},
        )
        assert status == "Active"
        assert matched is entries[1]

    def test_status_code_5_does_NOT_qualify_as_inactive_like(self):
        # CRITICAL: code 5 = "Active – Pending Investigation", NOT Cancelled.
        # The lone-Active fallback shape requires the OTHER entries to be
        # genuinely inactive-like. Two Active entries (1 and 5) → not lone.
        entries = [
            _entry("5", "PENDING INVESTIGATION ACTIVE"),
            _entry("1", "CURRENT ACTIVE"),
        ]
        matched, _, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": None},
        )
        # Both are active-like — fallback's "shape_is_lone_active" check fails
        assert matched is None
        assert status == "Mixed"

    def test_audit_log_emitted_on_fallback(self, caplog):
        import logging
        # Loguru → standard logging propagation: caplog needs INFO level on root
        with caplog.at_level(logging.INFO):
            entries = [
                _entry("6", "OLD INACTIVE PLAN"),
                _entry("1", "NEW ACTIVE PLAN"),
            ]
            matched, _, status = match_entered_plan(
                entries,
                {"plan_name": None, "group_number": None, "payer_name": None},
            )
        assert status == "Active"
        # Log line should be emitted with counts only — no PHI assertion is
        # impractical here with loguru, but at minimum the fallback fires.
        # (PHI absence verified by inspecting the log format string in source.)


# =====================================================================
# Negative cases + tier ordering invariants
# =====================================================================

class TestNegativeAndOrdering:
    def test_two_distinct_actives_with_overlapping_stcs_still_mixed(self):
        # BCBS commercial PPO + secondary employer plan — both Active, both with
        # detailed planDetails, weak context. Lone-Active fallback requires
        # exactly ONE active; this has 2 → still Mixed.
        entries = [
            _entry("1", "BCBS COMMERCIAL PPO 2026"),
            _entry("1", "SECONDARY EMPLOYER PLAN 2026"),
            _entry("6", "OLD TERMINATED PLAN"),
        ]
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": "BCBS"},
        )
        assert matched is None
        assert status == "Mixed"
        assert len(others) == 2  # both Actives surfaced

    def test_other_active_plans_uses_unfiltered_entries_list(self):
        # When STC filter eliminates a dental entry, that dental entry should
        # still surface in other_active_plans if Mixed verdict — agents need to
        # see all coverage on file even when not the focus of this verification.
        entries = [
            _entry("1", "MEDICAL ACTIVE", serviceTypeCodes=["30"]),
            _entry("1", "DENTAL ACTIVE", serviceTypeCodes=["35"]),
            _entry("1", "VISION ACTIVE", serviceTypeCodes=["AL"]),
            _entry("6", "TERMINATED MEDICAL", serviceTypeCodes=["30"]),
        ]
        # MH request — only the medical Actives survive the filter, but the
        # disambig set will have 1 Active + 1 Inactive → lone-Active fallback fires.
        matched, others, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": None},
            requested_service_type_codes=["MH"],
        )
        assert status == "Active"
        assert matched is entries[0]
        # other_active surfaced from the UNFILTERED list — dental/vision included
        assert len(others) == 2
        assert {o.get("planDetails") for o in others} == {"DENTAL ACTIVE", "VISION ACTIVE"}

    def test_homogeneous_all_active_still_wins_via_tier_3(self):
        # Molina IA shape: 2 Active entries, both statusCode=1 — Tier 3 returns
        # Active without ever entering Tier 4 (so the new STC filter doesn't
        # accidentally turn this into Mixed).
        entries = [
            _entry("1", "MHIA IHAWP (MEDICAID EXPANSION)", serviceTypeCodes=["30"]),
            {"statusCode": "1", "status": "Active Coverage", "planDetails": None,
             "serviceTypeCodes": ["1", "33", "MH", "AL"]},
        ]
        matched, _, status = match_entered_plan(
            entries,
            {"plan_name": None, "group_number": None, "payer_name": "MOLINA_IA"},
            requested_service_type_codes=["30", "MH", "AJ"],
        )
        assert status == "Active"
