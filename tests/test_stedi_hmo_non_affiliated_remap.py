"""Tests for the HMO/EPO non-affiliated-provider remap.

BCBS-TX (and other HMO/EPO payers) returns financial values tagged
``inPlanNetworkIndicatorCode="N"`` along with a "BENEFITS RETURNED BASED ON
NON-AFFILIATED PROVIDER STATUS." note. Because HMO/EPO plans have no real
OON tier (non-emergency OON care is uncovered), the "N" is a provider-
affiliation flag, not a benefit-tier flag. The parser must remap those
values into the IN-network columns and surface ``provider_affiliation_status``
so the UI can show the "not contracted" banner.

Reproduces the Latritia Arnold / MyBlue Health probe from 2026-05-22.

Pure-function tests — no DB, no network. Synthetic fixtures, no PHI.
"""
from __future__ import annotations

from app.services.stedi_service import StediService


def _bcbs_tx_myblue_health_style(
    insurance_type_code: str = "HM",
    include_non_affiliated_note: bool = True,
    deductible_amt: float = 500.0,
    oop_amt: float = 8500.0,
    fam_ded_amt: float = 1000.0,
    fam_oop_amt: float = 17000.0,
) -> dict:
    """Synthetic 271 matching the BCBS-TX MyBlue Health HMO non-affiliated shape."""
    benefits = [
        {
            "code": "1",
            "name": "Active Coverage",
            "insuranceTypeCode": insurance_type_code,
            "planCoverage": "MyBlue Health",
            "serviceTypeCodes": ["30"],
        },
    ]
    if include_non_affiliated_note:
        benefits.append({
            "code": "D",
            "name": "Benefit Description",
            "additionalInformation": [
                {"description": "BENEFITS RETURNED BASED ON NON-AFFILIATED PROVIDER STATUS."},
            ],
        })
    benefits.extend([
        {"code": "C", "name": "Deductible", "coverageLevelCode": "IND",
         "inPlanNetworkIndicatorCode": "N", "timeQualifierCode": "23",
         "benefitAmount": deductible_amt, "serviceTypeCodes": ["30"]},
        {"code": "C", "name": "Deductible", "coverageLevelCode": "FAM",
         "inPlanNetworkIndicatorCode": "N", "timeQualifierCode": "23",
         "benefitAmount": fam_ded_amt, "serviceTypeCodes": ["30"]},
        {"code": "G", "name": "Out of Pocket", "coverageLevelCode": "IND",
         "inPlanNetworkIndicatorCode": "N", "timeQualifierCode": "23",
         "benefitAmount": oop_amt, "serviceTypeCodes": ["30"]},
        {"code": "G", "name": "Out of Pocket", "coverageLevelCode": "FAM",
         "inPlanNetworkIndicatorCode": "N", "timeQualifierCode": "23",
         "benefitAmount": fam_oop_amt, "serviceTypeCodes": ["30"]},
    ])
    return {
        "planStatus": [{"statusCode": "1", "status": "Active Coverage", "serviceTypeCodes": ["30"]}],
        "benefitsInformation": benefits,
    }


def test_hmo_non_affiliated_remaps_to_in_network():
    """HMO + non-affiliated note → deductible/OOP routed to IN-network columns."""
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_myblue_health_style())

    assert parsed["plan_is_hmo_like"] is True
    assert parsed["provider_affiliation_status"] == "non_affiliated"
    assert parsed["non_affiliated_remap_applied"] is True

    # The fix: values land in INN columns, not OON
    assert parsed["ind_deductible_total"] == 500.0
    assert parsed["ind_deductible_oon_total"] is None
    assert parsed["ind_oop_max"] == 8500.0
    assert parsed["ind_oop_oon_max"] is None
    assert parsed["fam_deductible_total"] == 1000.0
    assert parsed["fam_deductible_oon_total"] is None
    assert parsed["fam_oop_max"] == 17000.0
    assert parsed["fam_oop_oon_max"] is None


def test_epo_non_affiliated_remaps_to_in_network():
    """EPO (insurance code EP) also has no OON tier — same remap behavior."""
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_myblue_health_style(insurance_type_code="EP"))

    assert parsed["plan_is_hmo_like"] is True
    assert parsed["provider_affiliation_status"] == "non_affiliated"
    assert parsed["non_affiliated_remap_applied"] is True
    assert parsed["ind_deductible_total"] == 500.0
    assert parsed["ind_deductible_oon_total"] is None


def test_ppo_with_non_affiliated_note_surfaces_status_but_keeps_oon_data():
    """PPO has a real OON tier — even with non-affiliated text, leave net='N' as OON.
    But the status flag fires so the UI banner can explain why everything is OON.
    """
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_myblue_health_style(insurance_type_code="PP"))

    assert parsed["plan_is_hmo_like"] is False
    # PPO non-affiliated SHOULD surface the status (banner uses this)
    assert parsed["provider_affiliation_status"] == "non_affiliated"
    # ...but the data REMAP stays off (PPO has a real OON tier; we don't know
    # whether non-affiliated values are INN or OON, so leave them where the
    # 271 put them)
    assert parsed["non_affiliated_remap_applied"] is False
    # Existing PPO behavior preserved: net='N' values land in OON
    assert parsed["ind_deductible_total"] is None
    assert parsed["ind_deductible_oon_total"] == 500.0
    assert parsed["ind_oop_max"] is None
    assert parsed["ind_oop_oon_max"] == 8500.0


def test_pos_with_non_affiliated_note_surfaces_status_but_keeps_oon_data():
    """POS plans also have a real OON tier — same banner-only treatment as PPO."""
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_myblue_health_style(insurance_type_code="PS"))

    assert parsed["plan_is_hmo_like"] is False
    assert parsed["provider_affiliation_status"] == "non_affiliated"
    assert parsed["non_affiliated_remap_applied"] is False
    assert parsed["ind_deductible_oon_total"] == 500.0
    assert parsed["ind_oop_oon_max"] == 8500.0


def test_ppo_without_non_affiliated_note_leaves_status_none():
    """PPO without non-affiliated text — no banner trigger, no inferred status."""
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_myblue_health_style(
        insurance_type_code="PP", include_non_affiliated_note=False,
    ))

    assert parsed["plan_is_hmo_like"] is False
    # Without the trigger text, PPO status stays None — we can't infer it
    assert parsed["provider_affiliation_status"] is None
    assert parsed["non_affiliated_remap_applied"] is False


def test_hmo_without_non_affiliated_note_does_not_remap():
    """HMO plan but no non-affiliated note — provider IS contracted, don't remap."""
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_myblue_health_style(include_non_affiliated_note=False))

    assert parsed["plan_is_hmo_like"] is True
    assert parsed["provider_affiliation_status"] == "affiliated"
    assert parsed["non_affiliated_remap_applied"] is False
    # Without the gate, net='N' financials stay in OON columns (existing behavior)
    assert parsed["ind_deductible_total"] is None
    assert parsed["ind_deductible_oon_total"] == 500.0


def test_hmo_with_alternative_non_affiliated_phrasing_remaps():
    """Detection must catch variant payer phrasings, not just BCBS's exact text."""
    svc = StediService()
    resp = _bcbs_tx_myblue_health_style(include_non_affiliated_note=False)
    resp["benefitsInformation"].insert(1, {
        "code": "D",
        "additionalInformation": [{"description": "Provider is non-participating provider."}],
    })
    parsed = svc.parse_response(resp)

    assert parsed["provider_affiliation_status"] == "non_affiliated"
    assert parsed["non_affiliated_remap_applied"] is True
    assert parsed["ind_deductible_total"] == 500.0


def test_extract_benefits_rows_classified_in_network_under_remap():
    """The per-benefit UI table rows must also flip to is_in_network=True."""
    svc = StediService()
    response = _bcbs_tx_myblue_health_style()
    rows = svc.extract_benefits(response)

    # All financial rows had net='N' but the remap fires
    financial_rows = [r for r in rows if r["code"] in ("C", "G")]
    assert len(financial_rows) == 4
    assert all(r["is_in_network"] is True for r in financial_rows)


def test_extract_benefits_rows_stay_out_of_network_for_ppo():
    """PPO without the remap: net='N' rows stay is_in_network=False."""
    svc = StediService()
    response = _bcbs_tx_myblue_health_style(insurance_type_code="PP")
    rows = svc.extract_benefits(response)

    financial_rows = [r for r in rows if r["code"] in ("C", "G")]
    assert len(financial_rows) == 4
    assert all(r["is_in_network"] is False for r in financial_rows)


def _bcbs_tx_with_emergency_only_copay_coins() -> dict:
    """271 with copay/coinsurance only on emergency STCs (51/52/UC) — BCBS-TX shape."""
    return {
        "planStatus": [{"statusCode": "1", "status": "Active Coverage", "serviceTypeCodes": ["30"]}],
        "benefitsInformation": [
            {"code": "1", "name": "Active Coverage", "insuranceTypeCode": "HM",
             "planCoverage": "MyBlue Health", "serviceTypeCodes": ["30"]},
            {"code": "D", "additionalInformation": [
                {"description": "BENEFITS RETURNED BASED ON NON-AFFILIATED PROVIDER STATUS."}]},
            # Deductible (general)
            {"code": "C", "coverageLevelCode": "IND", "inPlanNetworkIndicatorCode": "N",
             "timeQualifierCode": "23", "benefitAmount": 500.0, "serviceTypeCodes": ["30"]},
            # Coinsurance only on STC 51 (Emergency Accident)
            {"code": "A", "name": "Co-Insurance", "coverageLevelCode": "IND",
             "inPlanNetworkIndicatorCode": "N", "benefitPercent": "0.3",
             "serviceTypeCodes": ["51"]},
            # Copay only on STC UC (Urgent Care)
            {"code": "B", "name": "Co-Payment", "coverageLevelCode": "IND",
             "inPlanNetworkIndicatorCode": "N", "benefitAmount": 20.0,
             "serviceTypeCodes": ["UC"]},
        ],
    }


def test_hmo_general_copay_fallback_from_emergency_stc():
    """HMO non-affiliated: promote emergency/urgent-care copay+coinsurance into
    the general copay_amount/coinsurance_percent fields when no STC-30 entry exists.
    """
    svc = StediService()
    parsed = svc.parse_response(_bcbs_tx_with_emergency_only_copay_coins())

    assert parsed["non_affiliated_remap_applied"] is True
    assert parsed["coinsurance_percent"] == 30
    assert parsed["copay_amount"] == 20.0
    # OON columns stay empty for HMO
    assert parsed["coinsurance_oon_percent"] is None
    assert parsed["copay_oon_amount"] is None


def test_ppo_does_not_get_general_copay_fallback():
    """PPO with STC-51-only copay/coinsurance should NOT promote — that fallback
    is HMO-specific. Existing per-STC behavior (er_copay, etc.) handles PPO.
    """
    svc = StediService()
    resp = _bcbs_tx_with_emergency_only_copay_coins()
    resp["benefitsInformation"][0]["insuranceTypeCode"] = "PP"
    parsed = svc.parse_response(resp)

    assert parsed["non_affiliated_remap_applied"] is False
    assert parsed["coinsurance_percent"] is None  # general slot stays empty
    assert parsed["copay_amount"] is None


def test_stc_51_52_route_to_er_copay():
    """Verify STC 51 (Emergency Accident) and 52 (Emergency Medical) are
    recognized as emergency and route to er_copay, not just STC 'ER'/'86'.
    """
    svc = StediService()
    resp = {
        "planStatus": [{"statusCode": "1", "status": "Active Coverage", "serviceTypeCodes": ["30"]}],
        "benefitsInformation": [
            {"code": "1", "name": "Active Coverage", "insuranceTypeCode": "PP",
             "serviceTypeCodes": ["30"]},
            {"code": "B", "name": "Co-Payment", "coverageLevelCode": "IND",
             "inPlanNetworkIndicatorCode": "Y", "benefitAmount": 250.0,
             "serviceTypeCodes": ["51"]},
        ],
    }
    parsed = svc.parse_response(resp)
    assert parsed["er_copay"] == 250.0
