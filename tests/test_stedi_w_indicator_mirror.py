"""Tests for the inPlanNetworkIndicatorCode="W" mirror behavior (ClickUp 86e12qtd8).

Aetna POS II and similar payers return code-"C" (deductible) and code-"G" (OOP)
entries with inPlanNetworkIndicatorCode="W" to mean "same value applies to both
INN and OON." The parser mirrors the INN value into the corresponding OON summary
columns, unless the response contains explicit net="N" entries for that code (in
which case the plan has differentiated OON values and those win).

Pure-function tests — no DB, no network. Synthetic fixtures, no PHI.
"""
from __future__ import annotations

from app.services.stedi_service import StediService


def _aetna_pos_style_response(
    deductible_amt: float = 1750.0,
    oop_amt: float = 3000.0,
    deductible_remaining: float = 1629.57,
    oop_remaining: float = 2879.57,
) -> dict:
    """Synthetic 271 shape that matches the Aetna POS II reproduction.

    Returns code-C and code-G with inPlanNetworkIndicatorCode="W" and
    coverageLevelCode="IND", plus explicit INN/OON coinsurance + copay.
    """
    return {
        "planStatus": [{"statusCode": "1", "status": "Active Coverage", "serviceTypeCodes": ["30"]}],
        "benefitsInformation": [
            # Deductible — "W" (applies to both networks)
            {
                "code": "C",
                "name": "Deductible",
                "coverageLevelCode": "IND",
                "inPlanNetworkIndicatorCode": "W",
                "timeQualifierCode": "23",  # Calendar Year
                "benefitAmount": deductible_amt,
            },
            {
                "code": "C",
                "name": "Deductible",
                "coverageLevelCode": "IND",
                "inPlanNetworkIndicatorCode": "W",
                "timeQualifierCode": "29",  # Remaining
                "benefitAmount": deductible_remaining,
            },
            # OOP max — "W"
            {
                "code": "G",
                "name": "Out of Pocket",
                "coverageLevelCode": "IND",
                "inPlanNetworkIndicatorCode": "W",
                "timeQualifierCode": "23",
                "benefitAmount": oop_amt,
            },
            {
                "code": "G",
                "name": "Out of Pocket",
                "coverageLevelCode": "IND",
                "inPlanNetworkIndicatorCode": "W",
                "timeQualifierCode": "29",
                "benefitAmount": oop_remaining,
            },
            # Coinsurance — explicit Y/N pair (per-network differentiation)
            {"code": "A", "name": "Co-Insurance", "coverageLevelCode": "EMP",
             "inPlanNetworkIndicatorCode": "Y", "benefitPercent": "0.10",
             "serviceTypeCodes": ["98"]},
            {"code": "A", "name": "Co-Insurance", "coverageLevelCode": "EMP",
             "inPlanNetworkIndicatorCode": "N", "benefitPercent": "0.30",
             "serviceTypeCodes": ["98"]},
        ],
    }


def test_w_indicator_mirrors_deductible_to_oon():
    """Aetna POS II reproduction: code-C with net='W' fills OON deductible columns."""
    svc = StediService()
    parsed = svc.parse_response(_aetna_pos_style_response())

    # INN populated (existing behavior, unchanged)
    assert parsed["ind_deductible_total"] == 1750.0
    assert parsed["ind_deductible_remaining"] == 1629.57

    # OON mirrored from "W" (the fix)
    assert parsed["ind_deductible_oon_total"] == 1750.0
    assert parsed["ind_deductible_oon_remaining"] == 1629.57


def test_w_indicator_mirrors_oop_to_oon():
    svc = StediService()
    parsed = svc.parse_response(_aetna_pos_style_response())

    assert parsed["ind_oop_max"] == 3000.0
    assert parsed["ind_oop_remaining"] == 2879.57

    assert parsed["ind_oop_oon_max"] == 3000.0
    assert parsed["ind_oop_oon_remaining"] == 2879.57


def test_explicit_n_deductible_wins_over_w_mirror():
    """Plan with differentiated OON deductible: net='N' entry present → no mirror."""
    svc = StediService()
    response = {
        "benefitsInformation": [
            # Plan has both a "W" entry AND an explicit "N" entry
            {"code": "C", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "W",
             "timeQualifierCode": "23", "benefitAmount": 1000},  # "shared" value
            {"code": "C", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "N",
             "timeQualifierCode": "23", "benefitAmount": 5000},  # true OON value
        ],
    }
    parsed = svc.parse_response(response)

    assert parsed["ind_deductible_total"] == 1000  # INN from "W"
    assert parsed["ind_deductible_oon_total"] == 5000  # OON from explicit "N", not mirrored


def test_explicit_n_oop_wins_over_w_mirror():
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "G", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "W",
             "timeQualifierCode": "23", "benefitAmount": 2000},
            {"code": "G", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "N",
             "timeQualifierCode": "23", "benefitAmount": 8000},
        ],
    }
    parsed = svc.parse_response(response)

    assert parsed["ind_oop_max"] == 2000
    assert parsed["ind_oop_oon_max"] == 8000


def test_w_indicator_mirrors_family_deductible():
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "C", "coverageLevelCode": "FAM", "inPlanNetworkIndicatorCode": "W",
             "timeQualifierCode": "23", "benefitAmount": 3500},
        ],
    }
    parsed = svc.parse_response(response)
    assert parsed["fam_deductible_total"] == 3500
    assert parsed["fam_deductible_oon_total"] == 3500


def test_y_only_does_not_mirror():
    """Plan with net='Y' only (no 'W', no 'N') → OON stays NULL."""
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "C", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "Y",
             "timeQualifierCode": "23", "benefitAmount": 1500},
            {"code": "G", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "Y",
             "timeQualifierCode": "23", "benefitAmount": 6000},
        ],
    }
    parsed = svc.parse_response(response)

    assert parsed["ind_deductible_total"] == 1500
    assert parsed["ind_deductible_oon_total"] is None
    assert parsed["ind_oop_max"] == 6000
    assert parsed["ind_oop_oon_max"] is None


def test_n_only_populates_only_oon():
    """Edge: plan returns only net='N' — OON populated, INN stays None."""
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "C", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "N",
             "timeQualifierCode": "23", "benefitAmount": 4000},
        ],
    }
    parsed = svc.parse_response(response)

    assert parsed["ind_deductible_total"] is None
    assert parsed["ind_deductible_oon_total"] == 4000


def test_w_copay_does_not_trigger_mirror():
    """Copay (code B) with net='W' should NOT mirror — the fix is scoped to C and G only.

    Copays are service-type-specific and not all payers use 'W' to mean
    "applies to both"; this test guards against accidentally extending
    the mirror behavior.
    """
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "B", "coverageLevelCode": "EMP", "inPlanNetworkIndicatorCode": "W",
             "benefitAmount": 30, "serviceTypeCodes": ["30"], "name": "Co-Payment"},
        ],
    }
    parsed = svc.parse_response(response)
    # INN populated (via existing is_in_network="W" path)
    assert parsed["copay_amount"] == 30
    # OON NOT mirrored
    assert parsed["copay_oon_amount"] is None


def test_w_lifetime_oop_not_mirrored():
    """Lifetime max (code G with timeQualifier='32') is not network-scoped —
    the existing handler sets lifetime_max/lifetime_remaining before network branches,
    and our mirror block skips when is_lifetime is true.
    """
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "G", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "W",
             "timeQualifierCode": "32", "benefitAmount": 1_000_000},  # Lifetime
        ],
    }
    parsed = svc.parse_response(response)
    assert parsed["lifetime_max"] == 1_000_000
    # OON columns stay None — lifetime has its own non-network-scoped field
    assert parsed["ind_oop_oon_max"] is None
    assert parsed["fam_oop_oon_max"] is None


def test_w_indicator_mirrors_mh_days_limit():
    """code-F MH inpatient days with net='W' mirrors to OON column."""
    svc = StediService()
    response = {
        "benefitsInformation": [
            {
                "code": "F",
                "name": "Limitations",
                "coverageLevelCode": "IND",
                "inPlanNetworkIndicatorCode": "W",
                "quantityQualifier": "DY",
                "benefitQuantity": 30,
                "serviceTypeCodes": ["MH"],
            },
        ],
    }
    parsed = svc.parse_response(response)
    assert parsed["mh_inpatient_days_allowed"] == 30
    assert parsed["mh_inpatient_days_oon_allowed"] == 30


def test_w_indicator_mirrors_sa_days_limit():
    svc = StediService()
    response = {
        "benefitsInformation": [
            {
                "code": "F",
                "coverageLevelCode": "IND",
                "inPlanNetworkIndicatorCode": "W",
                "quantityQualifier": "DY",
                "benefitQuantity": 60,
                "serviceTypeCodes": ["AJ"],  # alcoholism — maps to is_sa
            },
        ],
    }
    parsed = svc.parse_response(response)
    assert parsed["sa_inpatient_days_allowed"] == 60
    assert parsed["sa_inpatient_days_oon_allowed"] == 60


def test_explicit_n_limits_wins_over_w_mirror():
    """Plan with differentiated OON MH days → net='N' entry wins, no mirror."""
    svc = StediService()
    response = {
        "benefitsInformation": [
            {"code": "F", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "W",
             "quantityQualifier": "DY", "benefitQuantity": 30,
             "serviceTypeCodes": ["MH"]},
            {"code": "F", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "N",
             "quantityQualifier": "DY", "benefitQuantity": 10,
             "serviceTypeCodes": ["MH"]},
        ],
    }
    parsed = svc.parse_response(response)
    assert parsed["mh_inpatient_days_allowed"] == 30  # INN from "W"
    assert parsed["mh_inpatient_days_oon_allowed"] == 10  # explicit "N" wins for OON


def test_policy_context_still_works_with_w_mirror():
    """Regression guard: passing policy_context (from the plan-matching feature
    on a sibling branch, once merged) doesn't break the W mirror behavior.

    Note: this branch is cut from main before the plan-matching merge, so
    policy_context kwarg may not exist yet on parse_response. This test only
    runs if the kwarg is supported.
    """
    import inspect
    svc = StediService()
    sig = inspect.signature(svc.parse_response)
    if "policy_context" not in sig.parameters:
        return  # skip — plan-matching branch not merged yet
    parsed = svc.parse_response(
        _aetna_pos_style_response(),
        policy_context={"plan_name": None, "group_number": None, "payer_name": "Aetna"},
    )
    assert parsed["ind_deductible_oon_total"] == 1750.0
    assert parsed["ind_oop_oon_max"] == 3000.0
