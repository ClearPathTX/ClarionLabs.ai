"""Tests for org economic anchors back-calculation (Epic 12 — benchmarks economics).

Focused on the pure `_back_calc` function and the supported-metric contract.
The DB-touching endpoints reuse the standard tenant/admin fixtures elsewhere;
the math is the risky part, so that's what we pin here.
"""
from app.routes.org_economics_api import (
    _back_calc,
    SUPPORTED_ECONOMIC_METRICS,
)


def test_supported_metrics_contract():
    # The four locked anchors, with their units.
    assert SUPPORTED_ECONOMIC_METRICS == {
        "target_cost_per_admit": "usd",
        "monthly_admit_goal": "count",
        "target_admit_rate": "percent",
        "spend_cap": "usd",
    }


def test_back_calc_full_uses_target_rate():
    # CPA $3000, target lead→admit 8%, measured click→lead 5%, goal 40 admits.
    r = _back_calc(
        {"target_cost_per_admit": 3000, "target_admit_rate": 8, "monthly_admit_goal": 40},
        {"click_to_lead": 0.05, "lead_to_admit": 0.06},
    )
    assert r["acceptable_cost_per_lead"] == 240.0      # 3000 * 0.08
    assert r["acceptable_cost_per_click"] == 12.0      # 240 * 0.05
    assert r["required_leads_per_month"] == 500        # 40 / 0.08
    assert r["suggested_monthly_budget"] == 120000     # 40 * 3000
    assert r["lead_to_admit_source"] == "target"
    assert r["lead_to_admit_rate_used"] == 8.0


def test_back_calc_falls_back_to_measured_rate():
    # No target_admit_rate → uses the measured lead_to_admit (6%).
    r = _back_calc(
        {"target_cost_per_admit": 3000, "monthly_admit_goal": 40},
        {"click_to_lead": 0.05, "lead_to_admit": 0.06},
    )
    assert r["acceptable_cost_per_lead"] == 180.0      # 3000 * 0.06
    assert r["lead_to_admit_source"] == "measured"


def test_back_calc_zero_rates_no_divide_by_zero():
    # Measured rates unknown (None) → CPL/CPC/lead-volume are None, but the
    # budget (admit_goal × CPA) still computes since it needs no rate.
    r = _back_calc(
        {"target_cost_per_admit": 3000, "monthly_admit_goal": 40},
        {"click_to_lead": None, "lead_to_admit": None},
    )
    assert r["acceptable_cost_per_lead"] is None
    assert r["acceptable_cost_per_click"] is None
    assert r["required_leads_per_month"] is None
    assert r["suggested_monthly_budget"] == 120000
    assert r["lead_to_admit_source"] is None


def test_back_calc_no_anchors_all_none():
    r = _back_calc({}, {"click_to_lead": 0.05, "lead_to_admit": 0.06})
    assert r["acceptable_cost_per_lead"] is None
    assert r["required_leads_per_month"] is None
    assert r["suggested_monthly_budget"] is None


def test_back_calc_cpc_needs_click_to_lead():
    # CPL derivable but click_to_lead unknown → CPC stays None.
    r = _back_calc(
        {"target_cost_per_admit": 3000, "target_admit_rate": 8},
        {"click_to_lead": None, "lead_to_admit": 0.06},
    )
    assert r["acceptable_cost_per_lead"] == 240.0
    assert r["acceptable_cost_per_click"] is None
