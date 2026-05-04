"""
Context Window Budget System for AI Analyst.

Estimates token consumption per data source and enforces a total budget
so large accounts (3.7M-row search_term_performance) don't blow the
context window or waste tokens on irrelevant data.

Token estimation formula:
    tokens ≈ rows × avg_columns × avg_chars_per_field ÷ 4

The budget is split proportionally across data sources based on query
intent, and each source is truncated or pre-aggregated accordingly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from loguru import logger


# ---------------------------------------------------------------------------
# Token estimation constants per data source
# Measured by averaging actual formatted output sizes from _format_message_with_context()
# ---------------------------------------------------------------------------
SOURCE_TOKEN_PROFILES: Dict[str, Dict[str, float]] = {
    # source_name → { tokens_per_row, avg_columns }
    "campaign_performance":   {"tokens_per_row": 85,  "avg_columns": 12},
    "campaign_daily_breakdown": {"tokens_per_row": 50,  "avg_columns": 8},
    "keyword_performance":    {"tokens_per_row": 75,  "avg_columns": 10},
    "search_term_performance":{"tokens_per_row": 70,  "avg_columns": 11},
    "ad_group_performance":   {"tokens_per_row": 70,  "avg_columns": 10},
    "ads_performance":        {"tokens_per_row": 90,  "avg_columns": 14},
    "conversion_actions":     {"tokens_per_row": 60,  "avg_columns": 8},
    "change_events":          {"tokens_per_row": 100, "avg_columns": 10},
    "call_data":              {"tokens_per_row": 65,  "avg_columns": 10},
    "crm_data":               {"tokens_per_row": 50,  "avg_columns": 8},
    "admit_attribution":      {"tokens_per_row": 60,  "avg_columns": 8},
    "geographic_performance": {"tokens_per_row": 55,  "avg_columns": 7},
    # Meta sources
    "meta_campaigns":         {"tokens_per_row": 90,  "avg_columns": 12},
    "meta_ad_sets":           {"tokens_per_row": 85,  "avg_columns": 12},
    "meta_ads":               {"tokens_per_row": 95,  "avg_columns": 14},
    "meta_daily_trends":      {"tokens_per_row": 50,  "avg_columns": 6},
    "meta_demographics":      {"tokens_per_row": 45,  "avg_columns": 6},
    "meta_creatives":         {"tokens_per_row": 100, "avg_columns": 10},
    # Rep/Dialer sources
    "rep_summary":            {"tokens_per_row": 80,  "avg_columns": 12},
    "speed_to_call":          {"tokens_per_row": 65,  "avg_columns": 8},
    "rep_hourly_distribution":{"tokens_per_row": 30,  "avg_columns": 4},
    "rep_facility_breakdown": {"tokens_per_row": 45,  "avg_columns": 5},
    # Landing page attribution
    "landing_page_attribution": {"tokens_per_row": 75, "avg_columns": 10},
    # Insurance by campaign
    "insurance_by_campaign":   {"tokens_per_row": 70,  "avg_columns": 10},
    # Google Ads additional tables
    "change_status":           {"tokens_per_row": 80,  "avg_columns": 10},
    # GA4 sources
    "ga4_summary":             {"tokens_per_row": 50,  "avg_columns": 9},
    "ga4_landing_pages":       {"tokens_per_row": 60,  "avg_columns": 10},
    "ga4_traffic_sources":     {"tokens_per_row": 55,  "avg_columns": 9},
    "ga4_devices":             {"tokens_per_row": 50,  "avg_columns": 9},
    "ga4_site_search":         {"tokens_per_row": 30,  "avg_columns": 3},
    "ga4_pages":               {"tokens_per_row": 45,  "avg_columns": 8},
    "ga4_geo":                 {"tokens_per_row": 45,  "avg_columns": 7},
    "ga4_events":              {"tokens_per_row": 35,  "avg_columns": 5},
    "ga4_acquisition":         {"tokens_per_row": 50,  "avg_columns": 8},
    "ga4_user_types":          {"tokens_per_row": 40,  "avg_columns": 7},
    "ga4_hourly_patterns":     {"tokens_per_row": 30,  "avg_columns": 5},
    "ga4_scroll_depth":        {"tokens_per_row": 25,  "avg_columns": 4},
    "ga4_file_downloads":      {"tokens_per_row": 35,  "avg_columns": 5},
    "ga4_outbound_clicks":     {"tokens_per_row": 35,  "avg_columns": 5},
    "ga4_video_engagement":    {"tokens_per_row": 40,  "avg_columns": 6},
    "ga4_content_groups":      {"tokens_per_row": 35,  "avg_columns": 5},
    "ga4_languages":           {"tokens_per_row": 30,  "avg_columns": 5},
    "ga4_referrers":           {"tokens_per_row": 35,  "avg_columns": 5},
    "ga4_google_ads_bridge":   {"tokens_per_row": 60,  "avg_columns": 14},
    "ga4_landing_page_attribution": {"tokens_per_row": 75, "avg_columns": 11},
}

# Default total data budget (tokens) — leaves room for system prompt (~10K),
# conversation history (~20K), and Claude's response (~20K).
DEFAULT_DATA_BUDGET = 50_000

# Relevance tiers: primary sources get 60% of budget, secondary 30%, tertiary 10%
RELEVANCE_PRIMARY = 1.0
RELEVANCE_SECONDARY = 0.5
RELEVANCE_TERTIARY = 0.2
RELEVANCE_SKIP = 0.0

# Intent → source relevance mapping
INTENT_RELEVANCE: Dict[str, Dict[str, float]] = {
    "campaign_overview": {
        "campaign_performance": RELEVANCE_PRIMARY,
        "ad_group_performance": RELEVANCE_SECONDARY,
        "call_data": RELEVANCE_SECONDARY,
        "crm_data": RELEVANCE_SECONDARY,
        "keyword_performance": RELEVANCE_TERTIARY,
        "search_term_performance": RELEVANCE_TERTIARY,
    },
    "keyword_analysis": {
        "keyword_performance": RELEVANCE_PRIMARY,
        "search_term_performance": RELEVANCE_PRIMARY,
        "campaign_performance": RELEVANCE_SECONDARY,
        "call_data": RELEVANCE_TERTIARY,
    },
    "search_term_analysis": {
        "search_term_performance": RELEVANCE_PRIMARY,
        "keyword_performance": RELEVANCE_SECONDARY,
        "campaign_performance": RELEVANCE_TERTIARY,
    },
    "call_analysis": {
        "call_data": RELEVANCE_PRIMARY,
        "crm_data": RELEVANCE_SECONDARY,
        "campaign_performance": RELEVANCE_TERTIARY,
    },
    "admission_analysis": {
        "admit_attribution": RELEVANCE_PRIMARY,
        "crm_data": RELEVANCE_PRIMARY,
        "call_data": RELEVANCE_SECONDARY,
        "campaign_performance": RELEVANCE_SECONDARY,
    },
    "geographic_analysis": {
        "geographic_performance": RELEVANCE_PRIMARY,
        "call_data": RELEVANCE_SECONDARY,
        "campaign_performance": RELEVANCE_TERTIARY,
    },
    "ad_copy_analysis": {
        "ads_performance": RELEVANCE_PRIMARY,
        "ad_group_performance": RELEVANCE_SECONDARY,
        "campaign_performance": RELEVANCE_TERTIARY,
    },
    "daily_analysis": {
        "campaign_daily_breakdown": RELEVANCE_PRIMARY,
        "meta_daily_trends": RELEVANCE_PRIMARY,
        "campaign_performance": RELEVANCE_SECONDARY,
    },
    "cost_analysis": {
        "campaign_performance": RELEVANCE_PRIMARY,
        "ad_group_performance": RELEVANCE_SECONDARY,
        "keyword_performance": RELEVANCE_SECONDARY,
        "search_term_performance": RELEVANCE_SECONDARY,
        "admit_attribution": RELEVANCE_SECONDARY,
    },
    "conversion_analysis": {
        "campaign_performance": RELEVANCE_PRIMARY,
        "conversion_actions": RELEVANCE_PRIMARY,
        "crm_data": RELEVANCE_SECONDARY,
        "keyword_performance": RELEVANCE_SECONDARY,
    },
    "change_analysis": {
        "change_events": RELEVANCE_PRIMARY,
        "campaign_performance": RELEVANCE_SECONDARY,
    },
    "rep_analysis": {
        "rep_summary": RELEVANCE_PRIMARY,
        "speed_to_call": RELEVANCE_PRIMARY,
        "rep_hourly_distribution": RELEVANCE_SECONDARY,
        "rep_facility_breakdown": RELEVANCE_SECONDARY,
        "call_data": RELEVANCE_TERTIARY,
    },
    "funnel_analysis": {
        "admit_attribution": RELEVANCE_PRIMARY,
        "crm_data": RELEVANCE_PRIMARY,
        "call_data": RELEVANCE_PRIMARY,
        "campaign_performance": RELEVANCE_PRIMARY,
    },
    "website_analysis": {
        "ga4_summary": RELEVANCE_PRIMARY,
        "ga4_pages": RELEVANCE_PRIMARY,
        "ga4_landing_pages": RELEVANCE_PRIMARY,
        "ga4_traffic_sources": RELEVANCE_SECONDARY,
        "ga4_devices": RELEVANCE_SECONDARY,
        "ga4_referrers": RELEVANCE_SECONDARY,
        "ga4_user_types": RELEVANCE_TERTIARY,
        "ga4_events": RELEVANCE_TERTIARY,
    },
    "acquisition_analysis": {
        "ga4_acquisition": RELEVANCE_PRIMARY,
        "ga4_traffic_sources": RELEVANCE_PRIMARY,
        "ga4_referrers": RELEVANCE_SECONDARY,
        "campaign_performance": RELEVANCE_SECONDARY,
        "ga4_summary": RELEVANCE_TERTIARY,
    },
    "engagement_analysis": {
        "ga4_summary": RELEVANCE_PRIMARY,
        "ga4_pages": RELEVANCE_PRIMARY,
        "ga4_scroll_depth": RELEVANCE_PRIMARY,
        "ga4_video_engagement": RELEVANCE_SECONDARY,
        "ga4_events": RELEVANCE_SECONDARY,
        "ga4_user_types": RELEVANCE_SECONDARY,
        "ga4_hourly_patterns": RELEVANCE_TERTIARY,
    },
}


@dataclass
class SourceBudget:
    """Token budget for a single data source."""
    source_name: str
    relevance: float
    token_budget: int = 0
    row_limit: int = 0
    estimated_tokens: int = 0
    actual_rows: int = 0
    truncated: bool = False
    truncation_message: str = ""


@dataclass
class DataBudget:
    """
    Manages token budget allocation across data sources.

    Usage:
        budget = DataBudget.for_query(metrics_focus=["search_terms", "keywords"])
        limits = budget.get_row_limits()  # {"search_term_performance": 250, ...}
        budget.record_actual("search_term_performance", 250)
        warnings = budget.get_truncation_warnings()
    """
    total_budget: int = DEFAULT_DATA_BUDGET
    sources: Dict[str, SourceBudget] = field(default_factory=dict)
    _original_counts: Dict[str, int] = field(default_factory=dict)

    @classmethod
    def for_query(
        cls,
        tables_needed: List[str],
        metrics_focus: Optional[List[str]] = None,
        total_budget: int = DEFAULT_DATA_BUDGET,
    ) -> "DataBudget":
        """
        Build a budget for a specific query.

        Args:
            tables_needed: Tables that _determine_tables_needed() resolved
            metrics_focus: Metric categories from the parsed query
            total_budget: Total token budget for data
        """
        budget = cls(total_budget=total_budget)
        intent = _infer_intent(metrics_focus or [])

        # Assign relevance scores
        intent_map = INTENT_RELEVANCE.get(intent, {})
        for table in tables_needed:
            relevance = intent_map.get(table, RELEVANCE_SECONDARY)
            budget.sources[table] = SourceBudget(
                source_name=table,
                relevance=relevance,
            )

        # Distribute token budget proportionally by relevance
        total_relevance = sum(s.relevance for s in budget.sources.values()) or 1.0
        for sb in budget.sources.values():
            sb.token_budget = int(total_budget * (sb.relevance / total_relevance))
            profile = SOURCE_TOKEN_PROFILES.get(sb.source_name, {"tokens_per_row": 70})
            tokens_per_row = profile["tokens_per_row"]
            sb.row_limit = max(10, sb.token_budget // tokens_per_row) if tokens_per_row else 500

        logger.info(
            f"[DataBudget] intent={intent}, total={total_budget} tokens, "
            f"sources={len(budget.sources)}"
        )
        for sb in budget.sources.values():
            logger.debug(
                f"  {sb.source_name}: relevance={sb.relevance:.1f}, "
                f"budget={sb.token_budget} tokens, row_limit={sb.row_limit}"
            )

        return budget

    def get_row_limit(self, source_name: str) -> int:
        """Return the row limit for a given data source."""
        sb = self.sources.get(source_name)
        if not sb:
            return 200  # conservative default for unknown sources
        return sb.row_limit

    def record_actual(self, source_name: str, row_count: int, total_available: int = 0):
        """
        Record actual rows returned from a data source.

        Args:
            source_name: Name of the data source
            row_count: Number of rows actually returned
            total_available: Total rows that matched before limiting (for truncation warning).
                Pass -1 when the row limit was hit but the exact DB total is unknown —
                generates an "at limit" warning without fabricating a count.
        """
        sb = self.sources.get(source_name)
        if not sb:
            return

        sb.actual_rows = row_count
        profile = SOURCE_TOKEN_PROFILES.get(source_name, {"tokens_per_row": 70})
        sb.estimated_tokens = row_count * profile["tokens_per_row"]

        if total_available > 0:
            self._original_counts[source_name] = total_available

        if total_available == -1:
            # Hit the row limit but exact DB total is unknown (no COUNT query performed).
            # Flag as truncated with an honest message rather than fabricating a count.
            sb.truncated = True
            sb.truncation_message = (
                f"Showing top {row_count:,} {_source_display_name(source_name)} by cost "
                f"(row limit reached — more may exist). "
                f"Ask for more detail on specific items."
            )
        elif total_available > row_count:
            sb.truncated = True
            sb.truncation_message = (
                f"Showing top {row_count:,} of {total_available:,} "
                f"{_source_display_name(source_name)}. "
                f"Ask for more detail on specific items."
            )

    def get_truncation_warnings(self) -> List[str]:
        """Return list of truncation warnings for sources that were cut."""
        return [sb.truncation_message for sb in self.sources.values() if sb.truncated]

    def log_token_usage(self):
        """Log per-source token usage for monitoring."""
        total_used = sum(sb.estimated_tokens for sb in self.sources.values())
        logger.info(f"[DataBudget] Token usage: {total_used:,} / {self.total_budget:,} ({total_used * 100 // self.total_budget}%)")
        for sb in sorted(self.sources.values(), key=lambda s: s.estimated_tokens, reverse=True):
            if sb.estimated_tokens > 0:
                pct = sb.estimated_tokens * 100 // self.total_budget
                trunc = " [TRUNCATED]" if sb.truncated else ""
                logger.info(
                    f"  {sb.source_name}: {sb.actual_rows} rows, "
                    f"~{sb.estimated_tokens:,} tokens ({pct}%){trunc}"
                )


def _infer_intent(metrics_focus: List[str]) -> str:
    """Map metric categories to a primary query intent for budget allocation."""
    intent_keywords = {
        "search_terms": "search_term_analysis",
        "negative_keywords": "search_term_analysis",
        "keyword_recommendations": "search_term_analysis",
        "keywords": "keyword_analysis",
        "quality": "keyword_analysis",
        "calls": "call_analysis",
        "leads": "admission_analysis",
        "admissions": "admission_analysis",
        "admits": "admission_analysis",
        "admit": "admission_analysis",
        "admission": "admission_analysis",
        "admission_rate": "admission_analysis",
        "cost_per_admit": "admission_analysis",
        "cpa": "admission_analysis",
        "funnel": "funnel_analysis",
        "roi": "admission_analysis",
        "geographic": "geographic_analysis",
        "state": "geographic_analysis",
        "states": "geographic_analysis",
        "city": "geographic_analysis",
        "cities": "geographic_analysis",
        "location": "geographic_analysis",
        "locations": "geographic_analysis",
        "region": "geographic_analysis",
        "regions": "geographic_analysis",
        "dma": "geographic_analysis",
        "where": "geographic_analysis",
        "ad_copy": "ad_copy_analysis",
        "ads": "ad_copy_analysis",
        "changes": "change_analysis",
        "cost": "cost_analysis",
        "budget": "cost_analysis",
        "roas": "cost_analysis",
        "conversions": "conversion_analysis",
        "rep": "rep_analysis",
        "reps": "rep_analysis",
        "representative": "rep_analysis",
        "speed_to_call": "rep_analysis",
        "dialer": "rep_analysis",
        "answer_rate": "rep_analysis",
        "transfer_rate": "rep_analysis",
        "pipeline": "funnel_analysis",
        "spend_to_admit": "funnel_analysis",
        # GA4 / website intents
        "website": "website_analysis",
        "landing_pages": "website_analysis",
        "traffic_sources": "website_analysis",
        "bounce_rate": "website_analysis",
        "sessions": "website_analysis",
        "page_views": "website_analysis",
        "pages": "website_analysis",
        "referrers": "website_analysis",
        "scroll_depth": "engagement_analysis",
        "events": "engagement_analysis",
        "user_types": "website_analysis",
        "hourly_patterns": "engagement_analysis",
        "engagement": "engagement_analysis",
        "acquisition": "acquisition_analysis",
        # Daily / per-day breakdown intents
        "daily": "daily_analysis",
        "daily_breakdown": "daily_analysis",
        "daily_trends": "daily_analysis",
        "day_by_day": "daily_analysis",
        "per_day": "daily_analysis",
        "new_users": "acquisition_analysis",
        "site_search": "website_analysis",
        "video": "engagement_analysis",
        "downloads": "engagement_analysis",
    }
    for metric in metrics_focus:
        if metric in intent_keywords:
            return intent_keywords[metric]
    return "campaign_overview"


def _source_display_name(source: str) -> str:
    """Human-readable name for truncation messages."""
    names = {
        "search_term_performance": "search terms by spend",
        "keyword_performance": "keywords by cost",
        "call_data": "call records",
        "ad_group_performance": "ad groups by spend",
        "ads_performance": "ads by spend",
        "change_events": "change events",
        "campaign_performance": "campaigns",
        "geographic_performance": "geographic locations by spend",
        "conversion_actions": "conversion actions",
        "crm_data": "CRM records",
    }
    return names.get(source, source.replace("_", " "))


def pre_aggregate_search_terms(
    search_terms: List[Dict],
    budget_rows: int = 250,
) -> tuple[List[Dict], int, str]:
    """
    Smart pre-aggregation for search terms.

    Instead of dumping 10K raw records, select three strategically useful slices:
      - Top N by spend (highest spend terms — where the money goes)
      - Top N by conversions (best performers)
      - Top N zero-conversion high-spend (wasteful terms — biggest savings opportunity)

    Args:
        search_terms: Full list of search term dicts (already aggregated)
        budget_rows: Total row budget for search terms

    Returns:
        (aggregated_list, original_count, truncation_note)
    """
    original_count = len(search_terms)

    if original_count <= budget_rows:
        return search_terms, original_count, ""

    # Split budget: 40% top spend, 30% top converters, 30% wasteful
    n_spend = max(20, int(budget_rows * 0.4))
    n_converters = max(15, int(budget_rows * 0.3))
    n_wasteful = max(15, int(budget_rows * 0.3))

    # Top by spend
    by_spend = sorted(search_terms, key=lambda x: x.get("cost", 0), reverse=True)
    top_spend = by_spend[:n_spend]
    seen = {(st["search_term"], st.get("campaign_id")) for st in top_spend}

    # Top by conversions (exclude already-selected)
    by_conv = sorted(search_terms, key=lambda x: x.get("conversions", 0), reverse=True)
    top_converters = []
    for st in by_conv:
        key = (st["search_term"], st.get("campaign_id"))
        if key not in seen:
            top_converters.append(st)
            seen.add(key)
        if len(top_converters) >= n_converters:
            break

    # Zero-conversion high-spend (wasteful)
    zero_conv = [
        st for st in search_terms
        if st.get("conversions", 0) == 0 and st.get("cost", 0) > 0
    ]
    zero_conv.sort(key=lambda x: x.get("cost", 0), reverse=True)
    wasteful = []
    for st in zero_conv:
        key = (st["search_term"], st.get("campaign_id"))
        if key not in seen:
            wasteful.append(st)
            seen.add(key)
        if len(wasteful) >= n_wasteful:
            break

    # Tag each slice for Claude's context
    for st in top_spend:
        st["_budget_slice"] = "top_spend"
    for st in top_converters:
        st["_budget_slice"] = "top_converters"
    for st in wasteful:
        st["_budget_slice"] = "wasteful_zero_conversion"

    result = top_spend + top_converters + wasteful
    note = (
        f"Showing {len(result)} of {original_count:,} search terms: "
        f"top {len(top_spend)} by spend, top {len(top_converters)} by conversions, "
        f"top {len(wasteful)} zero-conversion high-spend (wasteful). "
        f"Ask for specific terms to see more."
    )

    logger.info(f"[DataBudget] Search term pre-aggregation: {original_count:,} → {len(result)} rows")

    return result, original_count, note
