"""
Cross-Platform Budget Optimizer for AI Analyst.

Recommends Google vs Meta budget allocation based on inverse-CPA weighting.
Simple ratio-based approach (not diminishing returns — too few data points).
"""

from typing import Dict, Any, Optional
from loguru import logger


class CrossPlatformBudgetOptimizer:
    """
    Recommends budget split between Google Ads and Meta Ads
    based on cost-per-admit efficiency.
    """

    def recommend_allocation(
        self,
        google_funnel: Optional[Dict[str, Any]] = None,
        meta_funnel: Optional[Dict[str, Any]] = None,
        total_budget: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Calculate recommended budget allocation between platforms.

        Uses inverse-CPA weighting: if Google CPA=$500 and Meta CPA=$1000,
        Google gets 2/3 of budget.

        Args:
            google_funnel: Google funnel data from data_fetcher.fetch_full_funnel()
            meta_funnel: Meta funnel data from meta_data_fetcher.fetch_full_funnel()
            total_budget: Optional total monthly budget to allocate

        Returns:
            Dict with current vs recommended allocation, CPA comparison,
            confidence scoring, and warnings.
        """
        result = {
            "has_recommendation": False,
            "warnings": [],
        }

        if not google_funnel and not meta_funnel:
            result["warnings"].append("No funnel data available for either platform.")
            return result

        # Extract metrics
        g_spend = google_funnel.get("spend", 0) if google_funnel else 0
        g_admits = google_funnel.get("admits", 0) if google_funnel else 0
        g_leads = google_funnel.get("leads", 0) if google_funnel else 0

        m_spend = meta_funnel.get("spend", 0) if meta_funnel else 0
        m_admits = meta_funnel.get("admits", 0) if meta_funnel else 0
        m_leads = meta_funnel.get("leads", 0) if meta_funnel else 0

        current_total = g_spend + m_spend
        if total_budget is None:
            total_budget = current_total

        if current_total == 0:
            result["warnings"].append("No spend data available for budget optimization.")
            return result

        # Current allocation
        result["current_allocation"] = {
            "google_spend": round(g_spend, 2),
            "google_pct": round(g_spend / current_total * 100, 1) if current_total else 0,
            "meta_spend": round(m_spend, 2),
            "meta_pct": round(m_spend / current_total * 100, 1) if current_total else 0,
            "total_spend": round(current_total, 2),
        }

        # CPA calculations
        g_cpa = round(g_spend / g_admits, 2) if g_admits else None
        m_cpa = round(m_spend / m_admits, 2) if m_admits else None
        g_cpl = round(g_spend / g_leads, 2) if g_leads else None
        m_cpl = round(m_spend / m_leads, 2) if m_leads else None

        result["cpa_comparison"] = {
            "google_cost_per_admit": g_cpa,
            "meta_cost_per_admit": m_cpa,
            "google_cost_per_lead": g_cpl,
            "meta_cost_per_lead": m_cpl,
            "google_admits": g_admits,
            "meta_admits": m_admits,
        }

        # Confidence scoring
        total_admits = g_admits + m_admits
        if total_admits < 5:
            confidence = "low"
            result["warnings"].append(
                f"Only {total_admits} total admits in the period — "
                f"recommendations have low confidence."
            )
        elif total_admits < 20:
            confidence = "medium"
        else:
            confidence = "high"

        result["confidence"] = confidence

        # Inverse-CPA allocation (only if both platforms have admits)
        if g_cpa and m_cpa and g_cpa > 0 and m_cpa > 0:
            # Inverse CPA weighting: lower CPA gets more budget
            g_efficiency = 1.0 / g_cpa
            m_efficiency = 1.0 / m_cpa
            total_efficiency = g_efficiency + m_efficiency

            raw_g_pct = g_efficiency / total_efficiency * 100
            raw_m_pct = m_efficiency / total_efficiency * 100

            # Cap shifts: don't recommend moving more than 30% without high confidence
            current_g_pct = result["current_allocation"]["google_pct"]
            max_shift = 30 if confidence == "high" else 15 if confidence == "medium" else 5

            recommended_g_pct = max(
                current_g_pct - max_shift,
                min(current_g_pct + max_shift, raw_g_pct)
            )
            recommended_m_pct = 100 - recommended_g_pct

            result["recommended_allocation"] = {
                "google_pct": round(recommended_g_pct, 1),
                "google_spend": round(total_budget * recommended_g_pct / 100, 2),
                "meta_pct": round(recommended_m_pct, 1),
                "meta_spend": round(total_budget * recommended_m_pct / 100, 2),
                "total_budget": round(total_budget, 2),
            }

            result["has_recommendation"] = True

            # Add shift description
            shift = recommended_g_pct - current_g_pct
            if abs(shift) < 2:
                result["shift_description"] = "Current allocation is already near optimal."
            elif shift > 0:
                result["shift_description"] = (
                    f"Shift {abs(shift):.1f}% from Meta to Google — "
                    f"Google has lower cost-per-admit (${g_cpa:,.0f} vs ${m_cpa:,.0f})."
                )
            else:
                result["shift_description"] = (
                    f"Shift {abs(shift):.1f}% from Google to Meta — "
                    f"Meta has lower cost-per-admit (${m_cpa:,.0f} vs ${g_cpa:,.0f})."
                )

            if confidence != "high":
                result["warnings"].append(
                    f"Shift capped at {max_shift}% due to {confidence} confidence. "
                    f"Optimal allocation may be Google {raw_g_pct:.0f}% / Meta {raw_m_pct:.0f}%."
                )

        elif g_cpa and not m_cpa:
            result["warnings"].append(
                "Meta has no admits — cannot calculate Meta CPA. "
                "Consider keeping current Meta budget for testing or reallocating to Google."
            )
            result["has_recommendation"] = False
        elif m_cpa and not g_cpa:
            result["warnings"].append(
                "Google has no admits — cannot calculate Google CPA. "
                "Consider keeping current Google budget for testing or reallocating to Meta."
            )
            result["has_recommendation"] = False
        else:
            result["warnings"].append(
                "Neither platform has admits — use CPL for initial allocation guidance."
            )
            # Fall back to CPL-based allocation
            if g_cpl and m_cpl and g_cpl > 0 and m_cpl > 0:
                g_eff = 1.0 / g_cpl
                m_eff = 1.0 / m_cpl
                total_eff = g_eff + m_eff
                result["cpl_based_suggestion"] = {
                    "google_pct": round(g_eff / total_eff * 100, 1),
                    "meta_pct": round(m_eff / total_eff * 100, 1),
                    "note": "Based on cost-per-lead (not admits). Track admits to improve allocation."
                }

        # Attribution window warning (only when both platforms have data)
        if meta_funnel and m_spend > 0 and g_spend > 0:
            result["warnings"].append(
                "Meta uses 7-day click / 1-day view attribution (shorter than Google's 30-day). "
                "Meta CPA may be overstated compared to Google."
            )

        logger.info(
            f"Budget optimizer: confidence={confidence}, "
            f"Google CPA=${g_cpa or 'N/A'}, Meta CPA=${m_cpa or 'N/A'}"
        )

        return result
