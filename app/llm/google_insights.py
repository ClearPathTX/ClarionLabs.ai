"""
Google Ads Insights Mixin

Provides Google Ads insight generation methods for the InsightsGenerator class.
Includes campaign, keyword, search term, smart, and general insights.
"""

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import AsyncGenerator, Optional, Dict, Any, List, Union
from datetime import datetime, date as date_type, timedelta, timezone
from zoneinfo import ZoneInfo
from loguru import logger

@dataclass
class GoogleInsightContext:
    """Shared preparation context for generate_google_insight_smart and stream_google_insight_smart."""
    parsed: Any
    context: Dict[str, Any]
    system_prompt: str
    comprehensive_data: Dict[str, Any]
    start_date: Any
    end_date: Any
    effective_campaign_ids: List[int]
    effective_customer_ids: List[int]
    should_include_keywords: bool
    should_include_search_terms: bool
    should_include_calls: bool
    data_freshness: Dict[str, Any]
    truncation_warnings: List[str]
    conversation_history: Optional[List[Dict[str, str]]]
    available_accounts: List[Dict[str, Any]]
    response_style: Dict[str, Any]
    user_message: str
    user_id: Optional[int] = None
    organization_id: Optional[str] = None


def _to_dt(d):
    """Convert a date to datetime (midnight) if needed; pass datetime through unchanged."""
    return datetime.combine(d, datetime.min.time()) if isinstance(d, date_type) else d


def _query_names_different_facility(query: str, own_account_name: str) -> bool:
    """Return True if the query appears to reference a specific facility that is NOT
    the org's own account. Used to block auto-resolve for cross-org queries.

    Heuristics checked (in order):
    1. Possessive pattern: "Forward Recovery's" — if the named entity doesn't match
       the org's own account name, it's a cross-org query.
    2. Multi-word proper noun phrase: "Quest Behavioral Health performance" — three+
       capitalised words that don't appear in the org's account name.
    """
    own_lower = own_account_name.lower()

    # 1. Possessive: "SomeName's ..."
    # Skip contractions like "What's", "How's", "That's" — these are question/common words,
    # not proper-noun possessives.
    possessive_skip = {"what", "how", "that", "it", "he", "she", "they", "who", "there",
                       "here", "my", "your", "our", "their", "its"}
    for match in re.finditer(r"([A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+){0,4})'s", query):
        named = match.group(1).lower()
        if named in possessive_skip:
            continue
        if own_lower not in named and named not in own_lower:
            return True

    # 2. Multi-word proper noun phrase (≥2 capitalised words, not possessive)
    # Strip leading skip words so sentence-initial verbs ("Show", "Tell") don't absorb
    # the facility name into the match and cause the whole phrase to be skipped.
    skip = {"january", "february", "march", "april", "june", "july", "august",
            "september", "october", "november", "december", "monday", "tuesday",
            "wednesday", "thursday", "friday", "saturday", "sunday",
            "last", "this", "next", "show", "tell", "give", "get",
            "what", "which", "how", "does", "do", "can", "is", "are",
            # Ad platforms / products — never a facility name
            "google", "meta", "facebook", "instagram", "youtube", "bing",
            "tiktok", "linkedin", "twitter", "ads", "adwords",
            # Common account/query terms
            "id", "customer", "account", "campaign", "keyword", "report",
            # Ad structure terms — never a facility name
            "ad", "group", "adgroup", "adset", "creative", "headline",
            "description", "sitelink", "extension", "bidding", "targeting"}
    for match in re.finditer(r"\b([A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+){1,4})\b", query):
        words = match.group(1).split()
        # Drop leading skip words (e.g. "Show" in "Show Golden Road Recovery")
        while words and words[0].lower() in skip:
            words = words[1:]
        if len(words) < 2:
            continue
        phrase = " ".join(words).lower()
        # Also skip if any remaining word is a skip word (e.g. "Last 30 Days" residue)
        if any(w in skip for w in phrase.split()):
            continue
        if own_lower not in phrase and phrase not in own_lower:
            return True

    return False


from app.llm.prompts import (
    MARKETING_ANALYST_SYSTEM_PROMPT,
    SEARCH_TERM_OPPORTUNITY_ANALYSIS_PROMPT,
)
from app.llm.smart_query_parser import ParsedQuery, DateRange
from app.llm.conversation_context import (
    ConversationContextExtractor, ConversationContext,
    detect_response_style, is_conversational_query,
    is_general_conversational_followup,
)
from app.llm.proven_patterns import fetch_proven_patterns, format_patterns_for_prompt
from app.llm.facility_registry import FacilityRegistry
from app.llm.meta_query_parser import Platform
from app.llm.tracer import llm_tracer, StatusCode, Status
from opentelemetry import context as otel_context, trace as otel_trace


# ---------------------------------------------------------------------------
# GA4 table selection helper
# ---------------------------------------------------------------------------

# Maps metric keywords → GA4 table keys (matching GA4DataFetcher._TABLE_METHODS)
_GA4_METRIC_TO_TABLES = {
    "website": ["summary", "landing_pages", "traffic_sources", "devices"],
    "landing_pages": ["landing_pages", "landing_page_attribution"],
    "traffic_sources": ["traffic_sources"],
    "bounce_rate": ["summary", "landing_pages"],
    "sessions": ["summary"],
    "page_views": ["pages", "summary"],
    "pages": ["pages"],
    "referrers": ["referrers"],
    "scroll_depth": ["scroll_depth"],
    "events": ["events"],
    "user_types": ["user_types"],
    "hourly_patterns": ["hourly_patterns"],
    "site_search": ["site_search"],
    "engagement": ["summary", "scroll_depth", "events", "user_types"],
    "acquisition": ["acquisition"],
    "performance": ["summary", "landing_pages"],
}


def _determine_ga4_tables(metrics_focus: list) -> list:
    """Map metric keywords to GA4 table keys for selective fetching."""
    tables = set()
    for metric in metrics_focus:
        if metric in _GA4_METRIC_TO_TABLES:
            tables.update(_GA4_METRIC_TO_TABLES[metric])

    # If no specific GA4 tables matched, fetch the default set
    if not tables:
        tables = {"summary", "landing_pages", "traffic_sources", "devices", "site_search"}

    return list(tables)


@dataclass
class GoogleInsightContext:
    """Everything needed to call Claude for a Google insight.

    Returned by _prepare_google_insight_context() when preparation succeeds.
    Both streaming and non-streaming paths use this to avoid duplicating shared logic.
    """
    parsed: Any  # ParsedQuery
    context: Dict[str, Any]
    system_prompt: str
    comprehensive_data: Dict[str, Any]
    start_date: Any  # date
    end_date: Any  # date
    effective_campaign_ids: List[int]
    effective_customer_ids: List[str]
    should_include_keywords: bool = False
    should_include_search_terms: bool = False
    should_include_calls: bool = False
    data_freshness: Dict[str, Any] = field(default_factory=dict)
    truncation_warnings: List[str] = field(default_factory=list)
    conversation_history: Optional[List[Dict[str, str]]] = None
    available_accounts: List[Dict[str, Any]] = field(default_factory=list)
    response_style: Dict[str, str] = field(default_factory=dict)
    user_message: str = ""
    user_id: Optional[int] = None
    organization_id: Optional[str] = None


class GoogleInsightsMixin:
    """Mixin providing Google Ads insight generation methods for InsightsGenerator."""

    async def generate_campaign_insight(
        self,
        user_message: str,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate insights about campaign performance.

        Args:
            user_message: User's question
            campaign_ids: Optional list of campaign IDs to analyze
            days: Number of days of historical data
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
        """
        try:
            logger.info(f"Generating campaign insight for {days} days")

            # Fetch campaign data
            campaign_data = await self._fetch_campaign_data(
                campaign_ids=campaign_ids,
                days=days
            )

            # Check data freshness before calling Claude
            data_freshness = self._get_google_data_freshness(campaign_ids=campaign_ids)
            data_age_hours = data_freshness.get("data_age_hours") or 0

            # Build context for Claude — include freshness so it's visible in context_data
            context = {
                "campaigns": campaign_data,
                "metrics": self._calculate_aggregate_metrics(campaign_data),
                "data_freshness": data_freshness,
            }

            # Hard block for >30 days stale
            if data_age_hours >= 720:
                days_old = round(data_age_hours / 24)
                return {
                    "response": (
                        f"⚠️ **Data Too Stale to Answer Reliably**\n\n"
                        f"The Google Ads data is **{days_old} days old** "
                        f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}). "
                        f"Please contact support to trigger a data sync."
                    ),
                    "data_summary": {
                        "campaigns_analyzed": 0,
                        "time_period_days": days,
                        "data_freshness": data_freshness,
                        "data_blocked": True,
                    },
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

            # Build system prompt — append freshness warning for 7–30 day stale data
            system_prompt = MARKETING_ANALYST_SYSTEM_PROMPT
            freshness_warning = data_freshness.get("freshness_warning")
            if freshness_warning:
                days_old = round(data_age_hours / 24)
                system_prompt += (
                    f"\n\n## ⚠️ DATA FRESHNESS WARNING\n"
                    f"IMPORTANT: Start your response with: \"⚠️ Note: This data is {days_old} days old "
                    f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}). "
                    f"Recommendations reflect the most recent available data.\"\n"
                )

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/campaign",
                user_id=user_id,
                organization_id=organization_id,
                request_type="campaign_insight",
                extra_data={"campaign_ids": campaign_ids, "days": days}
            )

            data_points = len(campaign_data) if campaign_data else 0
            # Use unique campaign IDs — campaign_data is daily rows, not unique campaigns
            unique_campaign_count = len(set(
                c.get("campaign_id") for c in (campaign_data or []) if c.get("campaign_id")
            ))
            confidence_score = self._calculate_confidence_score(
                data_points=data_points,
                campaigns_analyzed=unique_campaign_count,
                days=days,
                has_cost_data=any(c.get("cost") for c in (campaign_data or [])),
                has_conversion_data=any(c.get("conversions") for c in (campaign_data or [])),
            )
            return {
                "response": response,
                "data_summary": {
                    "campaigns_analyzed": unique_campaign_count,
                    "time_period_days": days,
                    "data_points": data_points,
                    "data_freshness": data_freshness,
                    "confidence_score": confidence_score,
                    "anomaly_detection_available": False,
                    "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
                },
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating campaign insight: {str(e)}")
            raise

    async def generate_keyword_insight(
        self,
        user_message: str,
        campaign_id: Optional[int] = None,
        keyword_ids: Optional[List[int]] = None,
        days: int = 30,
        limit: int = 100,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate insights about keyword performance.

        Args:
            user_message: User's question
            campaign_id: Optional campaign ID to filter keywords
            keyword_ids: Optional specific keyword IDs
            days: Number of days of historical data
            limit: Maximum number of keywords to analyze
            user_id: User ID for token tracking

        Returns:
            Dictionary with insight response and metadata
        """
        try:
            logger.info(f"Generating keyword insight for campaign {campaign_id}")

            # Fetch keyword data
            keyword_data = await self._fetch_keyword_data(
                campaign_id=campaign_id,
                keyword_ids=keyword_ids,
                days=days,
                limit=limit
            )

            # Check data freshness before calling Claude
            campaign_ids_for_freshness = [campaign_id] if campaign_id else None
            data_freshness = self._get_google_data_freshness(campaign_ids=campaign_ids_for_freshness)
            data_age_hours = data_freshness.get("data_age_hours") or 0

            # Build context for Claude — include freshness so it's visible in context_data
            context = {
                "keywords": keyword_data,
                "summary": self._summarize_keyword_performance(keyword_data),
                "data_freshness": data_freshness,
            }

            # Hard block for >30 days stale
            if data_age_hours >= 720:
                days_old = round(data_age_hours / 24)
                return {
                    "response": (
                        f"⚠️ **Data Too Stale to Answer Reliably**\n\n"
                        f"The Google Ads data is **{days_old} days old** "
                        f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}). "
                        f"Please contact support to trigger a data sync."
                    ),
                    "data_summary": {
                        "keywords_analyzed": 0,
                        "time_period_days": days,
                        "data_freshness": data_freshness,
                        "data_blocked": True,
                    },
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

            # Build system prompt — append freshness warning for 7–30 day stale data
            system_prompt = MARKETING_ANALYST_SYSTEM_PROMPT
            freshness_warning = data_freshness.get("freshness_warning")
            if freshness_warning:
                days_old = round(data_age_hours / 24)
                system_prompt += (
                    f"\n\n## ⚠️ DATA FRESHNESS WARNING\n"
                    f"IMPORTANT: Start your response with: \"⚠️ Note: This data is {days_old} days old "
                    f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}). "
                    f"Recommendations reflect the most recent available data.\"\n"
                )

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                endpoint="/llm/insights/keywords",
                user_id=user_id,
                organization_id=organization_id,
                request_type="keyword_insight",
                extra_data={"campaign_id": campaign_id, "days": days}
            )

            kw_count = len(keyword_data) if keyword_data else 0
            confidence_score = self._calculate_confidence_score(
                data_points=kw_count,
                campaigns_analyzed=1 if campaign_id else 0,
                days=days,
                has_cost_data=any(k.get("cost") for k in (keyword_data or [])),
                has_conversion_data=any(k.get("conversions") for k in (keyword_data or [])),
            )
            return {
                "response": response,
                "data_summary": {
                    "keywords_analyzed": kw_count,
                    "time_period_days": days,
                    "campaign_id": campaign_id,
                    "data_freshness": data_freshness,
                    "confidence_score": confidence_score,
                    "anomaly_detection_available": False,
                    "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
                },
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating keyword insight: {str(e)}")
            raise

    def _get_org_allowed_customer_ids(self, organization_id: Optional[str]) -> Optional[set]:
        """
        Return the set of Google Ads customer_ids (as strings) that the given org
        is allowed to query, or None if no restriction should be applied.

        Returns None (no restriction) when:
        - organization_id is not provided
        - the org has no linked OrganizationGoogleAdsAccount rows
          (e.g. internal ClarionLabs org — still sees everything)

        Returns a non-empty set when the org has explicit account links,
        meaning the AI analyst should be scoped to only those accounts.
        """
        if not organization_id:
            return None
        try:
            from app.models.sqlalchemy_models import OrganizationGoogleAdsAccount
            rows = self.db.query(OrganizationGoogleAdsAccount).filter(
                OrganizationGoogleAdsAccount.organization_id == organization_id,
                OrganizationGoogleAdsAccount.is_active == True,
            ).all()
            if not rows:
                return None
            return {str(r.customer_id) for r in rows}
        except Exception as e:
            logger.warning(f"[org-scope] Could not load allowed customer_ids for org {organization_id}: {e}")
            return None

    def _build_campaign_map(self, registry) -> List[Dict[str, str]]:
        """
        Build a campaign_name → facility_name mapping list for the smart parser.

        Uses FacilityMatcher's cached campaign list (from AdGroupPerformance) and
        resolves each campaign to a facility via FacilityRegistry lookups.
        This lets the parser resolve opaque campaign names like "Competitor Campaign"
        back to the correct facility (e.g. Wellness Haven).

        Returns:
            List of {"campaign_name": str, "facility_name": str} dicts.
        """
        try:
            all_campaigns = self.facility_matcher._get_all_campaigns()
            result = []
            seen = set()
            for c in all_campaigns:
                name = c.get("campaign_name")
                if not name or name in seen:
                    continue
                seen.add(name)

                facility = None
                cid = c.get("campaign_id")
                customer_id = c.get("customer_id")

                if cid:
                    facility = registry.get_facility_by_google_campaign_id(int(cid))
                if not facility and customer_id:
                    facility = registry.get_facility_by_google_customer_id(str(customer_id))

                if facility:
                    result.append({
                        "campaign_name": name,
                        "facility_name": facility.canonical_name,
                    })

            logger.debug(f"Built campaign_map with {len(result)} entries")
            return result
        except Exception as e:
            logger.warning(f"Could not build campaign_map (non-blocking): {e}")
            return []

    async def generate_smart_insight(
        self,
        user_message: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        last_data_summary: Optional[Dict[str, Any]] = None,
        user_tz: str = "America/New_York",
    ) -> Dict[str, Any]:
        """
        Thin wrapper — delegates to generate_google_insight_smart (the canonical implementation).

        All callers should migrate to generate_google_insight_smart directly.
        This wrapper exists for backward compatibility with /llm/insights, /llm/chat,
        and /call-analysis/chat, which predate the clarification flow and per-account
        staleness checks added to the canonical function.

        Note: if the canonical function decides clarification is needed (ambiguous facility,
        date, etc.), the clarification question is returned as plain response text. Legacy
        callers have no UI to respond to clarification, so the user sees the question but
        cannot interact with it. This is intentional degradation, not a bug.
        """
        logger.info(f"generate_smart_insight delegating to generate_google_insight_smart: {user_message[:50]}")
        result = await self.generate_google_insight_smart(
            user_message=user_message,
            conversation_history=conversation_history,
            user_id=user_id,
            organization_id=organization_id or self.organization_id,
            last_data_summary=last_data_summary,
            user_tz=user_tz,
        )
        # Normalize return shape: legacy callers expect {response, data_summary, timestamp}
        # and do not know how to handle needs_clarification/clarification/parsed_query.
        return {
            "response": result["response"],
            "data_summary": result.get("data_summary"),
            "timestamp": result["timestamp"],
        }

    async def generate_search_term_insight(
        self,
        user_message: str,
        campaign_ids: Optional[List[int]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        user_tz: str = "America/New_York",
    ) -> Dict[str, Any]:
        """
        Generate insights about search term keyword recommendations.

        This method:
        1. Fetches search term recommendations from the database
        2. Fetches current search term performance
        3. Combines with user query for AI analysis
        4. Generates actionable keyword optimization insights

        Examples:
        - "What keywords should I add?"
        - "Show me keyword opportunities for my campaign"
        - "What negative keywords should I block?"

        Args:
            user_message: Natural language query about keyword recommendations
            campaign_ids: Optional specific campaign IDs to analyze
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
        """
        try:
            logger.info(f"Generating search term insight for: {user_message}")

            # Extract facility names from query text using registry
            facility_names = self._registry.find_facilities_in_text(user_message)
            logger.info(f"Facilities found in query: {facility_names}")

            # Match facilities to campaigns if provided
            matched_campaigns = []
            if facility_names:
                matched_campaigns = self.facility_matcher.match_facilities(facility_names)
                logger.info(f"Matched campaigns: {matched_campaigns}")

            # Extract campaign IDs
            extracted_campaign_ids = [c['campaign_id'] for c in matched_campaigns] if matched_campaigns else campaign_ids

            # Fetch keyword recommendations and negative recommendations
            keyword_recs = await self.data_fetcher.fetch_search_term_keyword_recommendations(
                campaign_ids=extracted_campaign_ids,
                limit=50
            )

            negative_recs = await self.data_fetcher.fetch_search_term_negative_recommendations(
                campaign_ids=extracted_campaign_ids,
                limit=50
            )

            # Fetch search term performance for context
            try:
                end_date = datetime.now(ZoneInfo(user_tz)).date()
            except Exception:
                end_date = datetime.now(ZoneInfo("America/New_York")).date()
            start_date = end_date - timedelta(days=30)

            search_term_perf = await self.data_fetcher.fetch_search_term_performance(
                campaign_ids=extracted_campaign_ids,
                start_date=start_date,
                end_date=end_date,
                limit=100
            )

            logger.info(f"Fetched {len(keyword_recs)} keyword recommendations")
            logger.info(f"Fetched {len(negative_recs)} negative recommendations")
            logger.info(f"Fetched {len(search_term_perf)} search term performance records")

            # Run search term optimizer for learning-adjusted scores
            optimizer_scores = []
            try:
                import pandas as pd
                from app.ml.search_term_optimizer import SearchTermKeywordOptimizer

                if search_term_perf:
                    # Resolve industry for tiered learning (account 50% / industry 30% / global 20%)
                    _industry = None
                    if organization_id and extracted_campaign_ids:
                        from sqlalchemy import text as _text
                        _row = self.db.execute(_text(
                            "SELECT industry FROM organizations WHERE id = :oid LIMIT 1"
                        ), {"oid": str(organization_id)}).fetchone()
                        _industry = _row[0] if _row else None
                    optimizer = SearchTermKeywordOptimizer(
                        self.db, lookback_days=30,
                        organization_id=str(organization_id) if organization_id else None,
                        industry=_industry,
                    )
                    st_df = pd.DataFrame(search_term_perf)

                    # Build benchmarks from the data
                    benchmarks = {}
                    if 'campaign_id' in st_df.columns:
                        for cid in st_df['campaign_id'].unique():
                            camp_data = st_df[st_df['campaign_id'] == cid]
                            benchmarks[cid] = {
                                'avg_ctr': float(camp_data['ctr'].mean()) if 'ctr' in camp_data else 0,
                                'avg_cpa': float(camp_data['cost'].sum() / max(camp_data['conversions'].sum(), 1)) if 'cost' in camp_data else 0,
                                'avg_conversion_rate': float(camp_data['conversions'].sum() / max(camp_data['clicks'].sum(), 1)) if 'conversions' in camp_data else 0,
                            }

                    scored_df = optimizer.score_keyword_opportunities(st_df, benchmarks)

                    # Extract top scored terms for Claude context
                    if 'opportunity_score' in scored_df.columns:
                        top_scored = scored_df.nlargest(20, 'opportunity_score')
                        optimizer_scores = [
                            {
                                "search_term": row.get("search_term", ""),
                                "opportunity_score": round(float(row.get("opportunity_score", 0)), 1),
                                "confidence": round(float(row.get("confidence", 0)), 1),
                            }
                            for _, row in top_scored.iterrows()
                        ]
                        logger.info(f"SearchTermOptimizer scored {len(scored_df)} terms, "
                                    f"top 20 scores: {[s['opportunity_score'] for s in optimizer_scores[:5]]}")
            except Exception as e:
                logger.warning(f"Could not run search term optimizer scoring: {e}")

            # Build comprehensive context
            context = {
                "search_term_keyword_recommendations": keyword_recs,
                "search_term_negative_recommendations": negative_recs,
                "search_term_performance": search_term_perf,
                "query_understanding": {
                    "user_query": user_message,
                    "facilities_requested": facility_names,
                    "matched_campaigns": [
                        {
                            "name": c['campaign_name'],
                            "id": c['campaign_id'],
                            "match_confidence": c['confidence']
                        }
                        for c in matched_campaigns
                    ] if matched_campaigns else [],
                    "metrics_focus": ["search_terms"],
                    "report_type": "search_term_analysis"
                }
            }

            # Include optimizer scores if available
            if optimizer_scores:
                context["ml_scored_search_terms"] = optimizer_scores

            # Build enhanced system prompt with keyword recommendation context
            campaign_context_str = ', '.join(facility_names) if facility_names else 'All campaigns'
            enhanced_prompt = f"""{SEARCH_TERM_OPPORTUNITY_ANALYSIS_PROMPT}

## Campaign Context:
{campaign_context_str}

## Report Type Requested:
search_term_analysis

## Key Data Available:
- {len(keyword_recs)} high-confidence keyword opportunities to add
- {len(negative_recs)} high-risk keywords to block
- {len(search_term_perf)} recent search term performance records
{f'- {len(optimizer_scores)} ML-scored search terms with learning-adjusted opportunity scores (see ml_scored_search_terms in data)' if optimizer_scores else ''}

{'## ML-Scored Search Terms (Learning-Adjusted)' + chr(10) + 'The ML system has scored these search terms based on historical patterns. Higher opportunity_score = better candidate for keyword creation:' + chr(10) + chr(10).join(f"- {s['search_term']}: score {s['opportunity_score']}, confidence {s['confidence']}" for s in optimizer_scores[:10]) if optimizer_scores else ''}
"""

            # Inject proven patterns
            try:
                patterns = fetch_proven_patterns(self.db, organization_id=organization_id, limit=10)
                patterns_section = format_patterns_for_prompt(patterns)
                if patterns_section:
                    enhanced_prompt += patterns_section
            except Exception as e:
                logger.warning(f"Could not inject proven patterns into search term prompt: {e}")

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/search-terms",
                user_id=user_id,
                organization_id=organization_id,
                request_type="search_term_insight",
                extra_data={"campaign_ids": campaign_ids}
            )

            # Build data summary
            data_summary = {
                "facilities_requested": facility_names,
                "matched_campaigns": matched_campaigns,
                "report_type": "search_term_analysis",
                "keyword_opportunities_found": len(keyword_recs),
                "negative_keywords_found": len(negative_recs),
                "search_term_performance_records": len(search_term_perf),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

            # Add top opportunities to summary
            if keyword_recs:
                top_opportunity = keyword_recs[0]
                data_summary['top_opportunity'] = {
                    'search_term': top_opportunity.get('search_term'),
                    'score': top_opportunity.get('opportunity_score'),
                    'estimated_impact': top_opportunity.get('estimated_monthly_impact')
                }

            # Add top risk to summary
            if negative_recs:
                top_risk = negative_recs[0]
                data_summary['top_risk'] = {
                    'search_term': top_risk.get('search_term'),
                    'risk_score': top_risk.get('risk_score'),
                    'estimated_savings': top_risk.get('estimated_monthly_savings')
                }

            return {
                "response": response,
                "data_summary": data_summary,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating search term insight: {str(e)}")
            raise

    async def generate_general_insight(
        self,
        user_message: str,
        days: int = 30,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate general insights without specific campaign/keyword filters.

        Args:
            user_message: User's question
            days: Number of days of historical data
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
        """
        try:
            logger.info("Generating general insight")

            # Fetch overview data
            campaign_data = await self._fetch_campaign_data(days=days)

            # Build context
            context = {
                "campaigns": campaign_data,
                "overview": self._generate_overview_stats(campaign_data)
            }

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=MARKETING_ANALYST_SYSTEM_PROMPT,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/general",
                user_id=user_id,
                organization_id=organization_id,
                request_type="general_insight",
                extra_data={"days": days}
            )

            return {
                "response": response,
                "data_summary": {
                    "time_period_days": days,
                    "total_campaigns": len(campaign_data) if campaign_data else 0,
                    "anomaly_detection_available": False,
                    "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
                },
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating general insight: {str(e)}")
            raise

    async def generate_comparison_insight(
        self,
        user_message: str,
        context: Dict[str, Any],
        comparison_type: str,
        days: int = 30,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate insights for a comparison query (time periods or campaigns).

        Args:
            user_message: User's question
            context: Pre-built comparison context (period_1/period_2 or per-campaign metrics)
            comparison_type: 'time_period' or 'campaigns'
            days: Reference time window (used for data_summary only)
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
        """
        try:
            logger.info(f"Generating comparison insight (type={comparison_type})")

            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=MARKETING_ANALYST_SYSTEM_PROMPT,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/compare",
                user_id=user_id,
                organization_id=organization_id,
                request_type="comparison_insight",
                extra_data={"comparison_type": comparison_type, "days": days}
            )

            return {
                "response": response,
                "data_summary": {
                    "comparison_type": comparison_type,
                    "time_period_days": days,
                    "anomaly_detection_available": False,
                    "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
                },
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating comparison insight: {str(e)}")
            raise

    async def _prepare_google_insight_context(
        self,
        user_message: str,
        customer_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        include_keywords: bool = False,
        include_search_terms: bool = False,
        include_calls: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        clarification_response: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        user_tz: str = "America/New_York",
        last_data_summary: Optional[Dict[str, Any]] = None,
    ) -> Union[Dict[str, Any], GoogleInsightContext]:
        """Shared preparation logic for both streaming and non-streaming Google insights.

        Returns either:
        - Dict: an early return response (clarification, error, conversational, stale data)
        - GoogleInsightContext: everything needed to call Claude
        """
        # 1. Get available Google accounts/campaigns for parsing context.
        from app.llm.facility_registry import FacilityRegistry, Platform
        registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
        available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)
        campaign_map = self._build_campaign_map(registry)
        logger.info(f"[org-scope] Org {organization_id}: {len(available_accounts)} Google accounts visible")

        # Guard: no accounts linked
        if not available_accounts and not customer_ids and not campaign_ids:
            logger.warning(f"[org-scope] Org {organization_id}: no Google Ads accounts connected, returning error")
            return {
                "response": (
                    "No Google Ads accounts are connected to your organization. "
                    "Please connect a Google Ads account in Settings to use the AI Analyst."
                ),
                "needs_clarification": False,
                "error": "no_accounts_connected",
                "data_summary": None,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        # 2. Extract conversation context for follow-up queries
        conv_context = self.context_extractor.extract_context(conversation_history)
        if last_data_summary:
            conv_context.last_data_summary = last_data_summary
            # Populate Google Ads scope from previous turn's data summary
            if last_data_summary.get("campaign_ids"):
                conv_context.last_campaign_ids = [int(i) for i in last_data_summary["campaign_ids"] if i]
            if last_data_summary.get("customer_ids"):
                conv_context.last_customer_ids = list(last_data_summary["customer_ids"])
            logger.info(f"Previous turn data summary attached ({len(last_data_summary)} keys), "
                        f"campaign_ids={conv_context.last_campaign_ids}, customer_ids={conv_context.last_customer_ids}")
        if conv_context.has_context():
            logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

        # 3. Handle clarification response if provided
        parsed = None
        if clarification_response:
            logger.info(f"Processing clarification response: {clarification_response}")
            prev_parse_log_id = clarification_response.get("parse_log_id")
            if prev_parse_log_id:
                try:
                    from app.services.parser_accuracy_service import ParserAccuracyService
                    ParserAccuracyService.mark_correction(prev_parse_log_id)
                except Exception as e:
                    logger.warning(f"Could not mark parser correction: {e}")
            selected_value = clarification_response.get("selected")
            clarification_type = clarification_response.get("type", "facility")

            if selected_value and clarification_type == "facility":
                logger.info(f"Clarification resolved: facility selected='{selected_value}'")
                base = await self.google_smart_parser.parse(
                    query=user_message,
                    available_accounts=available_accounts,
                    conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                    campaign_map=campaign_map,
                    db=self.db,
                    user_tz=user_tz,
                )
                all_aliases = {"all", "all facilities", "all campaigns", "all accounts", "every facility"}
                if selected_value.lower() in all_aliases:
                    logger.info("Clarification resolved: all facilities selected")
                    base.facilities = []
                    base.account_ids = []
                else:
                    matched_facility = None
                    matched_account_id = None
                    for acc in available_accounts:
                        if selected_value == acc["account_id"] or selected_value.lower() == acc["name"].lower():
                            matched_facility = acc["name"]
                            matched_account_id = acc["account_id"]
                            break
                    if matched_facility:
                        logger.info(f"Clarification resolved: facility={matched_facility}, account_id={matched_account_id}")
                        base.facilities = [matched_facility]
                        base.account_ids = [matched_account_id]
                    else:
                        logger.warning(f"Clarification facility value not matched: '{selected_value}', defaulting to all facilities")
                        base.facilities = []
                        base.account_ids = []
                base.ambiguity = None
                base.confidence = 0.95
                base.parse_method = "clarification"
                parsed = base

            elif selected_value and clarification_type == "date":
                logger.info(f"Clarification resolved: date={selected_value}")
                base = await self.google_smart_parser.parse(
                    query=user_message,
                    available_accounts=available_accounts,
                    conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                    campaign_map=campaign_map,
                    db=self.db,
                    user_tz=user_tz,
                )
                base.date_range = DateRange(type="relative", value=selected_value)
                base.confidence = 0.95
                base.parse_method = "clarification"
                parsed = base

            elif selected_value and clarification_type == "metric":
                logger.info(f"Clarification resolved: metric={selected_value}")
                base = await self.google_smart_parser.parse(
                    query=user_message,
                    available_accounts=available_accounts,
                    conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                    campaign_map=campaign_map,
                    db=self.db,
                    user_tz=user_tz,
                )
                base.metrics = ["performance"] if selected_value == "all" else [selected_value]
                base.confidence = 0.95
                base.parse_method = "clarification"
                parsed = base

            elif selected_value and clarification_type == "intent":
                logger.info(f"Clarification resolved: intent={selected_value}")
                # parsed stays None → falls through to the normal parser below

        # 4. Parse query with Claude-powered smart parser
        if parsed is None:
            parsed = await self.google_smart_parser.parse(
                query=user_message,
                available_accounts=available_accounts,
                conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                user_id=user_id,
                organization_id=organization_id,
                campaign_map=campaign_map,
                db=self.db,
                user_tz=user_tz,
            )

        logger.info(f"Smart parser result: confidence={parsed.confidence}, "
                    f"facilities={parsed.facilities}, intent={parsed.intent}, "
                    f"method={parsed.parse_method}")

        # 5. Merge with conversation context for follow-up queries
        if conv_context.has_context():
            parsed = self.context_extractor.merge_with_parsed_query(
                parsed_query=parsed,
                context=conv_context,
                query=user_message,
                available_accounts=available_accounts
            )
            logger.info(f"After context merge: facilities={parsed.facilities}")

        # --- CONVERSATIONAL GATE (before clarification to catch follow-ups) ---
        response_style = detect_response_style(user_message)
        if (is_conversational_query(user_message, parsed, conv_context) or
                is_general_conversational_followup(user_message, conv_context)):
            logger.info("Conversational query detected (google) — skipping data fetch")
            conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
            conv_response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=conv_prompt,
                context_data=None,
                conversation_history=conversation_history,
                endpoint="/llm/insights/google/smart",
                user_id=user_id,
                organization_id=organization_id,
                request_type="google_insight_conversational",
            )
            return {
                "response": conv_response,
                "needs_clarification": False,
                "clarification": None,
                "data_summary": None,
                "parsed_query": parsed.to_dict(),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        # --- END CONVERSATIONAL GATE ---

        # 5.5 Pre-emptive cross-org block for single-account SaaS orgs
        if len(available_accounts) == 1:
            own_name = available_accounts[0]["name"]
            if _query_names_different_facility(user_message, own_name):
                logger.warning(
                    f"[pre-check] Cross-org query detected for org '{own_name}': '{user_message[:80]}' — blocked"
                )
                return {
                    "response": (
                        f"Your account only has access to {own_name} data. "
                        "I'm unable to retrieve data for other organizations."
                    ),
                    "needs_clarification": False,
                    "clarification": None,
                    "data_summary": None,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

        # 6. Check if clarification is needed
        if parsed.needs_clarification():
            if parsed.ambiguity == "facility" and len(available_accounts) == 1:
                own_name = available_accounts[0]["name"]
                if _query_names_different_facility(user_message, own_name):
                    logger.warning(
                        f"Cross-org query detected for org '{own_name}': '{user_message[:80]}' — blocking auto-resolve"
                    )
                    return {
                        "response": (
                            f"Your account only has access to {own_name} data. "
                            "I'm unable to retrieve data for other organizations."
                        ),
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                parsed.ambiguity = None
                parsed.facilities = [own_name]
                logger.info(f"Auto-resolved single-account org to: {parsed.facilities[0]}")
            elif parsed.ambiguity == "intent" and any(
                kw in user_message.lower()
                for kw in ["customer id", "customer_id", "account id", "organization", "what org", "which org",
                           "what account", "which account", "account name", "my id", "my account"]
            ):
                parsed.ambiguity = None
                parsed.intent = "account_info"
                logger.info("Auto-resolved account-info query, passing through to Claude")
            # Fallback: parse errors/timeouts with conversation history → let Claude answer
            elif parsed.ambiguity in ("error", "timeout", "parse_error") and conv_context.last_data_summary:
                logger.info(f"Parse {parsed.ambiguity} with data history — falling back to conversational path")
                response_style = detect_response_style(user_message)
                conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                conv_response = await self.claude_service.generate_insight(
                    user_message=user_message,
                    system_prompt=conv_prompt,
                    context_data=None,
                    conversation_history=conversation_history,
                    endpoint="/llm/insights/google/smart",
                    user_id=user_id,
                    organization_id=organization_id,
                    request_type="google_insight_conversational_fallback",
                )
                return {
                    "response": conv_response,
                    "needs_clarification": False,
                    "clarification": None,
                    "data_summary": None,
                    "parsed_query": parsed.to_dict(),
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
            else:
                logger.info(f"Query needs clarification: {parsed.ambiguity}")
                return self._build_google_clarification_response(parsed, available_accounts)

        # 7. Map parsed facilities to campaign IDs
        effective_campaign_ids = list(campaign_ids) if campaign_ids else []
        effective_customer_ids = list(customer_ids) if customer_ids else []

        if parsed.facilities and not effective_campaign_ids:
            for facility in parsed.facilities:
                result = registry.find_facility(facility, Platform.GOOGLE)
                if result:
                    facility_mapping, confidence = result
                    effective_campaign_ids.extend(facility_mapping.google_campaign_ids)
                    effective_customer_ids.extend(facility_mapping.google_customer_ids)
            logger.info(f"Matched from facilities: campaigns={effective_campaign_ids}, customers={effective_customer_ids}")

        # Follow-up context fallback: if no facilities or IDs resolved but the previous
        # turn had Google Ads campaign/customer scope, re-use it so follow-up queries like
        # "what about the keywords?" stay scoped to the same campaigns.
        if not effective_campaign_ids and not effective_customer_ids:
            if conv_context.last_campaign_ids:
                effective_campaign_ids = list(conv_context.last_campaign_ids)
                logger.info(f"[context] Applied campaign_ids from previous turn: {effective_campaign_ids}")
            if conv_context.last_customer_ids:
                effective_customer_ids = list(conv_context.last_customer_ids)
                logger.info(f"[context] Applied customer_ids from previous turn: {effective_customer_ids}")

        # Org-level safety net: if no customer_ids resolved, constrain to org's own accounts.
        if not effective_customer_ids and not effective_campaign_ids:
            org_allowed = self._get_org_allowed_customer_ids(organization_id)
            if org_allowed:
                effective_customer_ids = [int(c) for c in org_allowed]
                logger.info(f"[org-scope] Applied org-level customer_id constraint: {effective_customer_ids}")

        # 8. Calculate date range from parsed query
        if parsed.date_range:
            start_date_dt, end_date_dt = parsed.date_range.to_dates(user_tz=user_tz)
        else:
            try:
                end_date_dt = datetime.now(ZoneInfo(user_tz)).date()
            except Exception:
                end_date_dt = datetime.now(ZoneInfo("America/New_York")).date()
            start_date_dt = end_date_dt - timedelta(days=days)

        # 9. Determine what data to include based on parsed intent
        should_include_keywords = (
            include_keywords or
            getattr(parsed, 'include_keywords', False) or
            parsed.intent in ["keyword_analysis", "recommendation"] or
            any("keyword" in m for m in parsed.metrics)
        )
        should_include_search_terms = (
            include_search_terms or
            getattr(parsed, 'include_search_terms', False) or
            "search_terms" in parsed.metrics
        )
        should_include_calls = (
            include_calls or
            parsed.intent == "audience_analysis" or
            "calls" in parsed.metrics
        )

        # 10. Determine metrics focus
        metrics_focus = parsed.metrics if parsed.metrics else ['performance']
        if should_include_keywords:
            metrics_focus.append('keywords')
        if should_include_search_terms:
            metrics_focus.append('search_terms')
        if should_include_calls:
            metrics_focus.append('calls')

        if re.search(r'\badmit|admissions?\b', user_message.lower()) and not any(
            m in metrics_focus for m in ('admits', 'admit', 'admissions', 'cost_per_admit', 'admission_rate')
        ):
            metrics_focus.append('admits')
            logger.info(f"  Added 'admits' to metrics_focus (detected in query but not parsed)")

        if re.search(r'\bkeywords?\b', user_message.lower()) and 'keywords' not in metrics_focus:
            metrics_focus.append('keywords')
            logger.info(f"  Added 'keywords' to metrics_focus (detected in query but not parsed)")

        # 10b. Determine if GA4 website data should be included
        _GA4_METRICS = {
            'website', 'landing_pages', 'traffic_sources', 'bounce_rate',
            'sessions', 'page_views', 'referrers', 'scroll_depth', 'events',
            'user_types', 'hourly_patterns', 'site_search', 'engagement',
            'acquisition', 'pages',
        }
        should_include_ga4 = (
            getattr(parsed, 'include_ga4', False) or
            bool(_GA4_METRICS & set(metrics_focus))
        )
        if not should_include_ga4 and re.search(
            r'\b(website|web analytics|ga4|bounce rate|sessions|landing page performance|'
            r'traffic source|referr|scroll|page views?|site search|engagement rate)\b',
            user_message.lower()
        ):
            should_include_ga4 = True
            logger.info("  GA4 data enabled (detected website-related terms in query)")

        should_include_change_status = (
            'changes' in metrics_focus or 'change_status' in metrics_focus or
            re.search(r'\b(change status|status change|paused|enabled|campaign changes)\b', user_message.lower()) is not None
        )

        # 10c. Determine if Salesforce data should be included
        _SF_METRICS = {
            'salesforce', 'salesforce_leads', 'salesforce_pipeline',
            'salesforce_campaigns', 'sf_status', 'sf_leads', 'sf_campaigns',
            'opportunities', 'win_rate', 'revenue', 'forecast', 'deals',
        }
        should_include_salesforce = (
            getattr(parsed, 'include_salesforce', False) or
            bool(_SF_METRICS & set(metrics_focus))
        )
        if not should_include_salesforce and re.search(
            r'\b(salesforce|sf leads?|pipeline|opportunities?|win rate|'
            r'deal size|revenue forecast|closed.?won|sf status)\b',
            user_message.lower()
        ):
            should_include_salesforce = True
            logger.info("  Salesforce data enabled (detected SF-related terms in query)")

        # 10d. Determine if CTM tracking data should be included
        _CTM_METRICS = {'tracking_sources', 'tracking_numbers', 'call_sources'}
        should_include_ctm = (
            getattr(parsed, 'include_ctm', False) or
            bool(_CTM_METRICS & set(metrics_focus))
        )
        if not should_include_ctm and re.search(
            r'\b(tracking source|tracking number|ctm|call source|'
            r'first.?call|call attribution)\b',
            user_message.lower()
        ):
            should_include_ctm = True
            logger.info("  CTM data enabled (detected CTM-related terms in query)")

        # 10e. Determine if cross-system attribution should be included
        _XATTR_METRICS = {'cross_attribution', 'full_funnel', 'gclid_chain', 'ad_to_revenue'}
        should_include_cross_attribution = (
            getattr(parsed, 'include_cross_attribution', False) or
            bool(_XATTR_METRICS & set(metrics_focus))
        )
        if not should_include_cross_attribution and re.search(
            r'\b(attribution chain|gclid|end.?to.?end|ad.?to.?revenue|'
            r'cross.?system|full funnel attribution)\b',
            user_message.lower()
        ):
            should_include_cross_attribution = True
            logger.info("  Cross-attribution data enabled (detected attribution terms in query)")

        if should_include_salesforce and 'salesforce' not in metrics_focus:
            metrics_focus.append('salesforce')
        if should_include_ctm and 'tracking_sources' not in metrics_focus:
            metrics_focus.append('tracking_sources')
        if should_include_cross_attribution and 'cross_attribution' not in metrics_focus:
            metrics_focus.append('cross_attribution')

        # 11. Fetch comprehensive Google data
        comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
            campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
            customer_ids=effective_customer_ids if effective_customer_ids else None,
            start_date=start_date_dt,
            end_date=end_date_dt,
            metrics_focus=metrics_focus
        )
        logger.info(f"Google data fetched: campaigns={len(comprehensive_data.get('campaign_performance', []))}")

        # 11b. Fetch GA4 website analytics data (if needed)
        ga4_data = {}
        if should_include_ga4:
            ga4_tables = _determine_ga4_tables(metrics_focus)
            ga4_data = self.ga4_fetcher.fetch_comprehensive_ga4_data(
                customer_ids=effective_customer_ids if effective_customer_ids else None,
                start_date=start_date_dt,
                end_date=end_date_dt,
                tables_needed=ga4_tables,
            )
            if ga4_data:
                logger.info(f"GA4 data fetched: {list(ga4_data.keys())}")
            else:
                logger.info("GA4 data fetch returned empty — no GA4 data available")

        # 11c. Fetch change status data (if needed)
        change_status_data = []
        if should_include_change_status:
            try:
                change_status_data = await self.data_fetcher.fetch_change_status(
                    campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                    start_date=start_date_dt.date() if hasattr(start_date_dt, 'date') else start_date_dt,
                    end_date=end_date_dt.date() if hasattr(end_date_dt, 'date') else end_date_dt,
                    customer_ids=effective_customer_ids if effective_customer_ids else None,
                )
                if change_status_data:
                    logger.info(f"Change status: {len(change_status_data)} records fetched")
            except Exception as e:
                logger.warning(f"Change status fetch failed (non-fatal): {e}")

        # 12. Build context for Claude
        context = {
            **comprehensive_data,
            "account_info": [
                {"name": acc.get("name"), "customer_id": acc.get("account_id")}
                for acc in available_accounts
            ],
            "query_understanding": {
                "original_query": user_message,
                "parsed_intent": parsed.intent,
                "facilities_requested": parsed.facilities,
                "metrics_requested": parsed.metrics,
                "date_range": {
                    "start": str(start_date_dt),
                    "end": str(end_date_dt)
                },
                "is_follow_up": conv_context.turn_count > 0,
                "parse_confidence": parsed.confidence,
                "parse_method": parsed.parse_method
            }
        }

        if ga4_data:
            context.update(ga4_data)
        if change_status_data:
            context["google_ads_change_status"] = change_status_data

        _budget = comprehensive_data.get('_data_budget')
        _truncation_warnings = _budget.get_truncation_warnings() if _budget else []
        if _truncation_warnings:
            context['data_truncation_notes'] = _truncation_warnings
            logger.info(f"[DataBudget] {len(_truncation_warnings)} truncation warning(s) injected into context")

        # 12b. Build system prompt
        # Check data freshness first so latest_data_date is available for the no-data warning
        data_freshness = self._get_google_data_freshness(
            campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
            customer_ids=effective_customer_ids if effective_customer_ids else None,
        )
        data_age_hours = data_freshness.get("data_age_hours") or 0

        # Hard block: data older than 30 days
        if data_age_hours >= 720:
            days_old = round(data_age_hours / 24)
            return {
                "response": (
                    f"⚠️ **Data Too Stale to Answer Reliably**\n\n"
                    f"The Google Ads data for the requested account(s) is **{days_old} days old** "
                    f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}).\n\n"
                    f"Answering this question with {days_old}-day-old data would likely produce "
                    f"misleading recommendations. Please contact support to trigger a data sync "
                    f"before using the AI Analyst for this account."
                ),
                "needs_clarification": False,
                "clarification": None,
                "data_summary": {
                    "data_freshness": data_freshness,
                    "data_blocked": True,
                    "block_reason": f"Data is {days_old} days old (threshold: 30 days)",
                },
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        campaign_perf = comprehensive_data.get("campaign_performance", [])
        if not campaign_perf:
            latest_data_date = data_freshness.get("latest_data_date", "unknown")
            return {
                "response": (
                    f"No Google Ads data is available for {start_date_dt} to {end_date_dt} — "
                    f"the database has no records for that date range yet.\n\n"
                    f"**Most recent data available:** {latest_data_date}\n\n"
                    f"This is a sync delay, not zero activity. Google Ads data is synced by a "
                    f"background job that runs on weekdays — weekend dates (Sat/Sun) and very "
                    f"recent dates may not appear until the next sync runs.\n\n"
                    f"Try asking about **{latest_data_date}** instead, or check back later today."
                ),
                "needs_clarification": False,
                "clarification": None,
                "data_summary": {
                    "campaigns_analyzed": 0,
                    "date_range": {"start": str(start_date_dt), "end": str(end_date_dt)},
                    "latest_data_date": latest_data_date,
                    "data_freshness": data_freshness,
                    "no_data_reason": "sync_gap",
                },
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        smart_system_prompt = MARKETING_ANALYST_SYSTEM_PROMPT
        smart_system_prompt += (
            "\n\n## ⚠️ KEYWORD STATUS RULES — MANDATORY\n"
            "Each keyword in the data includes a [STATUS] tag: ENABLED, PAUSED, or REMOVED.\n"
            "- ENABLED: actively running. Only recommend pausing, bidding changes, or optimization for these.\n"
            "- PAUSED: already stopped by the advertiser. Do NOT recommend pausing, enabling, or modifying these.\n"
            "- REMOVED: deleted. Do NOT reference these in recommendations.\n"
            "- Quality score analysis references ENABLED keywords only (Google stops updating QS when paused).\n"
            "- When asked 'which keywords are wasting money' or similar, report ENABLED zero-conversion keywords only."
        )
        if campaign_perf:
            enabled = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "ENABLED"]
            paused = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "PAUSED"]
            if paused:
                enabled_list = "\n".join(f"  - {n}" for n in enabled)
                paused_list = "\n".join(f"  - {n}" for n in paused)
                smart_system_prompt += f"""

## ⚠️ CAMPAIGN STATUS FOR THIS RESPONSE — MANDATORY:
The data includes {len(campaign_perf)} campaigns total, but their statuses differ:

ENABLED (actively running — count these as "active" or "running"):
{enabled_list}

PAUSED (NOT running — do NOT call these active or running):
{paused_list}

RULE: When asked "what's running" or "what's active", say "{len(enabled)} active campaigns" (ENABLED only).
Do NOT say "{len(campaign_perf)} campaigns" as if all are running.
You MAY mention the {len(paused)} paused campaigns separately as context."""

        # 12c. Freshness warning (hard block already handled above)
        global_freshness_warning = data_freshness.get("freshness_warning")
        if global_freshness_warning:
            days_old = round(data_age_hours / 24)
            smart_system_prompt += (
                f"\n\n## ⚠️ DATA FRESHNESS WARNING\n"
                f"IMPORTANT: You MUST start your response with this exact notice:\n"
                f"\"⚠️ Note: This data is {days_old} days old (last synced: "
                f"{data_freshness.get('latest_data_date', 'unknown')}). "
                f"Recommendations reflect the most recent available data but may not "
                f"represent current performance.\"\n"
                f"Do not skip or paraphrase this warning.\n"
            )

        per_account = data_freshness.get("per_account", {})
        stale_accounts = [
            (cust_id, info)
            for cust_id, info in per_account.items()
            if (info.get("data_age_hours") or 0) > 48
        ]
        if stale_accounts:
            stale_lines = "\n".join(
                f"- Account {cust_id}: last synced {info.get('latest_data_date', 'unknown')} "
                f"({round((info.get('data_age_hours') or 0) / 24, 1)} days ago)"
                for cust_id, info in stale_accounts
            )
            logger.warning(
                f"[Freshness] {len(stale_accounts)} stale account(s) detected: "
                + ", ".join(str(c) for c, _ in stale_accounts)
            )
            smart_system_prompt += (
                f"\n\n## ⚠️ PER-ACCOUNT DATA STALENESS WARNING\n"
                f"The following Google Ads accounts have not synced recently. "
                f"Any metrics you report for these accounts reflect OLD data — "
                f"you MUST warn the user explicitly:\n"
                f"{stale_lines}\n"
                f"Begin your response by naming these accounts and their last sync date "
                f"so the user knows their data is outdated before reading your analysis.\n"
            )

        context["data_freshness"] = data_freshness

        ga4_freshness = self._get_ga4_data_freshness(organization_id=organization_id)
        if ga4_freshness:
            context["ga4_data_freshness"] = ga4_freshness

        # 12d. GA4 system prompt instructions
        if ga4_data:
            ga4_keys = [k for k in ga4_data.keys() if not k.startswith("_")]
            ga4_row_counts = {k: len(v) for k, v in ga4_data.items() if isinstance(v, list) and not k.startswith("_")}
            smart_system_prompt += (
                "\n\n## WEBSITE ANALYTICS DATA (GA4)\n"
                "The following data comes from Google Analytics 4 (GA4) — these are WEBSITE metrics, "
                "NOT Google Ads metrics. Do not confuse them.\n"
                "- **Sessions, page views, bounce rate, engagement rate** = website visitor behavior\n"
                "- **Impressions, clicks, cost, conversions** = Google Ads campaign performance\n"
                "Keep these domains clearly separated in your analysis.\n\n"
                f"GA4 data sections included: {', '.join(ga4_keys)}\n"
                f"Row counts: {ga4_row_counts}\n\n"
                "Available GA4 dimensions you can reference:\n"
                "- Traffic sources: source, medium, campaign (acquisition channels)\n"
                "- Pages: page_path, page_title (content performance)\n"
                "- Geography: country, region, city\n"
                "- Devices: device_category, browser, operating_system\n"
                "- Time: date, hour, day_of_week\n"
                "- Events: event_name, is_key_event\n"
                "- User types: new_vs_returning\n"
            )
            try:
                connections = self.ga4_fetcher.resolver.get_account_connections()
                if connections:
                    conn_lines = "\n".join(
                        f"- GA4 Property {c.get('ga4_property_id', '?')} → "
                        f"Google Ads {c.get('google_ads_customer_id', 'N/A')}"
                        for c in connections[:10]
                    )
                    smart_system_prompt += (
                        f"\nGA4 ↔ Google Ads Account Mapping:\n{conn_lines}\n"
                        "Use this mapping to correlate website metrics with ad performance "
                        "when both data types are available.\n"
                    )
            except Exception as e:
                logger.debug(f"Could not fetch account connections for prompt: {e}")

        # 12e. Salesforce system prompt instructions
        sf_leads = comprehensive_data.get('salesforce_leads', {})
        sf_opps = comprehensive_data.get('salesforce_opportunities', {})
        sf_pipeline = comprehensive_data.get('salesforce_pipeline', {})
        if sf_leads or sf_opps or sf_pipeline:
            sf_sections = []
            if sf_leads:
                sf_sections.append(f"leads ({sf_leads.get('total_leads', 0)} total)")
            if sf_opps:
                sf_sections.append(f"opportunities ({sf_opps.get('total_opportunities', 0)} total)")
            if sf_pipeline:
                sf_sections.append("pipeline summary")
            smart_system_prompt += (
                "\n\n## SALESFORCE CRM DATA\n"
                "The following Salesforce data is available for this organization. "
                "This is OPERATIONAL CRM data, distinct from the marketing CRM (crm_enhancement).\n"
                f"Sections included: {', '.join(sf_sections)}\n\n"
                "**Rules:**\n"
                "- Pipeline values and win rates come from Salesforce opportunities\n"
                "- Lead status distribution shows the current SF lead funnel\n"
                "- When the user asks about 'pipeline', 'deals', or 'revenue forecast', "
                "use Salesforce data (not Google Ads conversions)\n"
                "- Do NOT expose PII (emails, phone numbers, full names) from SF records\n"
                "- Revenue figures are from SF opportunity amounts — these are actual/projected revenue, "
                "not ad spend\n"
            )
            try:
                from app.llm.account_resolver import AccountResolver
                resolver = AccountResolver(self.db, organization_id)
                sf_links = resolver.get_salesforce_campaign_links()
                if sf_links:
                    link_lines = "\n".join(
                        f"- SF Campaign '{l['name']}' → Google Ads Campaign {l['google_ads_campaign_id']}"
                        for l in sf_links[:10]
                    )
                    smart_system_prompt += (
                        f"\nSalesforce ↔ Google Ads Campaign Mapping:\n{link_lines}\n"
                        "Use this mapping to correlate ad spend with SF pipeline/revenue.\n"
                    )
            except Exception as e:
                logger.debug(f"Could not fetch SF campaign links for prompt: {e}")

        # 12f. CTM tracking data system prompt
        tracking_sources = comprehensive_data.get('tracking_source_performance', [])
        tracking_numbers = comprehensive_data.get('tracking_number_performance', [])
        first_call = comprehensive_data.get('first_call_analysis', {})
        if tracking_sources or tracking_numbers or first_call:
            ctm_sections = []
            if tracking_sources:
                ctm_sections.append(f"tracking sources ({len(tracking_sources)} sources)")
            if tracking_numbers:
                ctm_sections.append(f"tracking numbers ({len(tracking_numbers)} numbers)")
            if first_call and first_call.get('total_calls', 0) > 0:
                ctm_sections.append("first-call analysis")
            smart_system_prompt += (
                "\n\n## CALL TRACKING (CTM) DATA\n"
                "CTM (Call Tracking Metrics) data shows which marketing sources drive phone calls.\n"
                f"Sections included: {', '.join(ctm_sections)}\n\n"
                "**Rules:**\n"
                "- tracking_source = the marketing channel that drove the call (e.g. Google Ads, Direct)\n"
                "- tracking_number = the phone number the caller dialed (used for source attribution)\n"
                "- first_call_rate = percentage of calls from new callers (higher = more new leads)\n"
                "- These metrics complement Google Ads conversion data — calls are a separate signal\n"
            )

        # 12g. Cross-attribution system prompt
        xattr_data = comprehensive_data.get('google_ads_sf_attribution', [])
        gclid_chain = comprehensive_data.get('gclid_attribution_chain', [])
        funnel_data = comprehensive_data.get('full_funnel_attribution', {})
        if xattr_data or gclid_chain or funnel_data:
            smart_system_prompt += (
                "\n\n## CROSS-SYSTEM ATTRIBUTION DATA\n"
                "This data bridges Google Ads spend → CTM calls → CRM leads → Salesforce pipeline.\n\n"
                "**Rules:**\n"
                "- google_ads_sf_attribution: per-campaign ad spend matched to SF lead/opportunity counts\n"
                "- gclid_attribution_chain: individual click-to-lead-to-opportunity chains via gclid\n"
                "- full_funnel_attribution: end-to-end metrics from ad spend to closed-won revenue\n"
                "- Use this data to answer ROI, ROAS, and 'ad to revenue' questions\n"
                "- Attribution is based on gclid matching — not all conversions have gclids\n"
            )

        # 12h. Connected data sources summary
        try:
            from app.llm.account_resolver import AccountResolver
            resolver = AccountResolver(self.db, organization_id)
            account_map = resolver.get_full_account_map()
            source_lines = []
            if account_map.get('has_google_ads'):
                source_lines.append(f"Google Ads + GA4: {len(account_map['google_ads_ga4'])} connected properties")
            if account_map.get('has_ctm'):
                source_lines.append(f"CTM: {len(account_map['ctm_accounts'])} account(s)")
            if account_map.get('has_salesforce'):
                source_lines.append(f"Salesforce: {len(account_map['salesforce_campaign_links'])} linked campaigns")
            if source_lines:
                smart_system_prompt += (
                    "\n\n## CONNECTED DATA SOURCES\n"
                    + "\n".join(f"- {s}" for s in source_lines) + "\n"
                )
        except Exception as e:
            logger.debug(f"Could not build connected sources summary: {e}")

        # 13. Account info + date range + previous turn context + response style
        if parsed.intent == "account_info":
            account_info_ids = effective_customer_ids or [
                acc.get("account_id", "") for acc in available_accounts if acc.get("account_id")
            ]
            if account_info_ids:
                smart_system_prompt += (
                    f"\n\n## ACCOUNT INFORMATION\n"
                    f"Google Ads Customer ID(s): {', '.join(str(c) for c in account_info_ids)}\n"
                    f"Organization: {available_accounts[0]['name'] if available_accounts else 'unknown'}\n"
                    f"Answer account-info questions ONLY using the exact Customer ID(s) listed above. "
                    f"Do NOT make up or guess any IDs."
                )
        smart_system_prompt += (
            f"\n\n## REQUESTED DATE RANGE (MANDATORY)\n"
            f"The user asked about: {start_date_dt} to {end_date_dt} (year {start_date_dt.year}).\n"
            f"You MUST use this exact date range and year in your response header."
        )

        if conv_context.last_data_summary and conv_context.turn_count > 0:
            prev_context = ConversationContextExtractor.format_data_summary_for_prompt(
                conv_context.last_data_summary
            )
            if prev_context:
                smart_system_prompt += "\n" + prev_context + "\n"
                logger.info("Injected previous turn data context for follow-up")

        if response_style["length"] == "brief":
            smart_system_prompt += "\n\n## RESPONSE STYLE\nBe concise. Answer in 3-5 sentences or less."
        if response_style["format"] == "bullets":
            smart_system_prompt += "\n\n## RESPONSE STYLE\nRespond using bullet points only. No prose paragraphs."
        if response_style["tone"] == "simple":
            smart_system_prompt += "\n\n## RESPONSE STYLE\nExplain in plain English. Avoid jargon."

        return GoogleInsightContext(
            parsed=parsed,
            context=context,
            system_prompt=smart_system_prompt,
            comprehensive_data=comprehensive_data,
            start_date=start_date_dt,
            end_date=end_date_dt,
            effective_campaign_ids=effective_campaign_ids,
            effective_customer_ids=effective_customer_ids,
            should_include_keywords=should_include_keywords,
            should_include_search_terms=should_include_search_terms,
            should_include_calls=should_include_calls,
            data_freshness=data_freshness,
            truncation_warnings=_truncation_warnings,
            conversation_history=conversation_history,
            available_accounts=available_accounts,
            response_style=response_style,
            user_message=user_message,
            user_id=user_id,
            organization_id=organization_id,
        )

    @staticmethod
    def _get_relevant_summary_sections(intent: str) -> set:
        """Return the set of data_summary field names relevant to this query intent."""
        # Always included — needed for conversation continuity (not rendered in UI)
        ALWAYS = {"context_memory"}

        # Core data fields shown for any data-backed analytical query
        DATA_CORE = {
            "time_period_days", "date_range", "campaigns_analyzed",
            "data_sources", "data_freshness", "truncation_warnings",
            "confidence_score",
        }

        INTENT_SECTIONS = {
            "performance":       DATA_CORE | {"keywords_analyzed", "search_terms_analyzed", "summary_metrics"},
            "comparison":        DATA_CORE | {"summary_metrics"},
            "troubleshooting":   DATA_CORE | {"keywords_analyzed", "search_terms_analyzed",
                                               "calls_analyzed", "summary_metrics",
                                               "anomaly_detection_available", "anomaly_detection_warning"},
            "recommendation":    DATA_CORE | {"keywords_analyzed", "search_terms_analyzed", "summary_metrics"},
            "cost_analysis":     DATA_CORE | {"summary_metrics"},
            "audience_analysis": DATA_CORE | {"calls_analyzed"},
            "creative_analysis": DATA_CORE,
            "search":            set(),         # Simple lookups — no data card needed
            "account_info":      set(),         # Account info — no data card needed
        }

        return ALWAYS | INTENT_SECTIONS.get(intent, DATA_CORE | {"summary_metrics"})

    @staticmethod
    def _filter_data_summary(summary: Dict[str, Any], relevant_sections: set) -> Dict[str, Any]:
        """Remove data_summary fields that aren't relevant to the current query intent.

        Always preserves context_memory (needed for conversation continuity).
        The frontend uses null/undefined checks on each field, so omitted
        fields simply won't render.
        """
        return {k: v for k, v in summary.items() if k in relevant_sections}

    def _build_google_data_summary(self, ctx: GoogleInsightContext) -> Dict[str, Any]:
        """Build the data_summary dict from a prepared GoogleInsightContext."""
        _smart_campaigns = ctx.comprehensive_data.get("campaign_performance", [])
        _smart_metrics = ctx.comprehensive_data.get("summary", {})
        _smart_days = (ctx.end_date - ctx.start_date).days
        _smart_unique_campaigns = len(set(
            c.get("campaign_id") for c in _smart_campaigns if c.get("campaign_id")
        ))
        full_summary = {
            "time_period_days": _smart_days,
            "date_range": {"start": str(ctx.start_date), "end": str(ctx.end_date)},
            "campaigns_analyzed": _smart_unique_campaigns,
            "keywords_analyzed": len(ctx.comprehensive_data.get("keyword_performance", [])) if ctx.should_include_keywords else 0,
            "search_terms_analyzed": len(ctx.comprehensive_data.get("search_term_performance", [])) if ctx.should_include_search_terms else 0,
            "calls_analyzed": len(ctx.comprehensive_data.get("call_data", {}).get("calls", [])) if ctx.should_include_calls else 0,
            "data_sources": ctx.comprehensive_data.get("data_sources", []),
            "summary_metrics": _smart_metrics,
            "confidence_score": self._calculate_confidence_score(
                data_points=len(_smart_campaigns),
                campaigns_analyzed=_smart_unique_campaigns,
                days=_smart_days,
                has_cost_data=bool(_smart_metrics.get("total_cost") or _smart_metrics.get("total_spend")),
                has_conversion_data=bool(_smart_metrics.get("total_conversions") or _smart_metrics.get("total_leads")),
            ),
            "anomaly_detection_available": False,
            "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
            "context_memory": ConversationContextExtractor.build_data_summary(ctx.comprehensive_data),
            "data_freshness": ctx.data_freshness,
            "truncation_warnings": ctx.truncation_warnings,
        }

        # Filter to only intent-relevant sections
        intent = ctx.parsed.intent if ctx.parsed else "performance"
        relevant = self._get_relevant_summary_sections(intent)
        return self._filter_data_summary(full_summary, relevant)

    async def generate_google_insight_smart(
        self,
        user_message: str,
        customer_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        include_keywords: bool = False,
        include_search_terms: bool = False,
        include_calls: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        clarification_response: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        user_tz: str = "America/New_York",
        last_data_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Generate AI insights for Google Ads with smart parsing and clarification support.

        This is the enhanced version that uses Claude for query parsing,
        supports follow-up queries with conversation context, and can request
        clarification when the query is ambiguous.

        No regex fallback: Returns clarification request on timeout/error instead of guessing.

        Args:
            user_message: User's question about Google Ads
            customer_ids: Optional list of Google Ads customer IDs
            campaign_ids: Optional list of campaign IDs to analyze
            days: Number of days of historical data (default 30)
            include_keywords: Whether to include keyword-level analysis
            include_search_terms: Whether to include search term analysis
            include_calls: Whether to include call data analysis
            conversation_history: Previous conversation for context
            clarification_response: User's response to a clarification request
            last_data_summary: Data summary from the previous turn (context_memory from
                data_summary). Enables follow-up queries to reference previously shown data.
                Used by /llm/chat via the generate_smart_insight wrapper.

        Returns:
            Dictionary with insight response, clarification request, or error
        """
        _req_span = None
        _req_token = None
        try:
            _req_span = llm_tracer.start_span(
                "llm.request",
                attributes={
                    "llm.platform": "google",
                    "llm.request_type": "google_insight_smart",
                    "llm.user_id": str(user_id) if user_id else "",
                }
            )
            _req_token = otel_context.attach(otel_trace.set_span_in_context(_req_span))
            logger.info(f"Smart Google insight: query='{user_message[:50]}...'")

            # 1. Get available Google accounts/campaigns for parsing context.
            # Per-org registry returns only this org's linked accounts — no cross-tenant leakage.
            from app.llm.facility_registry import FacilityRegistry, Platform
            registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)
            campaign_map = self._build_campaign_map(registry)
            logger.info(f"[org-scope] Org {organization_id}: {len(available_accounts)} Google accounts visible")

            # Guard: no accounts linked → hard prerequisite failure, not a clarification question
            if not available_accounts and not customer_ids and not campaign_ids:
                logger.warning(f"[org-scope] Org {organization_id}: no Google Ads accounts connected, returning error")
                return {
                    "response": (
                        "No Google Ads accounts are connected to your organization. "
                        "Please connect a Google Ads account in Settings to use the AI Analyst."
                    ),
                    "needs_clarification": False,
                    "error": "no_accounts_connected",
                    "data_summary": None,
                    "timestamp": datetime.utcnow().isoformat()
                }

            # 2. Extract conversation context for follow-up queries
            conv_context = self.context_extractor.extract_context(conversation_history)
            if last_data_summary:
                conv_context.last_data_summary = last_data_summary
                # Populate Google Ads scope from previous turn's data summary
                if last_data_summary.get("campaign_ids"):
                    conv_context.last_campaign_ids = [int(i) for i in last_data_summary["campaign_ids"] if i]
                if last_data_summary.get("customer_ids"):
                    conv_context.last_customer_ids = list(last_data_summary["customer_ids"])
                logger.info(f"Previous turn data summary attached ({len(last_data_summary)} keys), "
                            f"campaign_ids={conv_context.last_campaign_ids}, customer_ids={conv_context.last_customer_ids}")
            if conv_context.has_context():
                logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            # 3. Handle clarification response if provided
            # When user responds to a clarification, we use their selection directly
            # instead of re-parsing the original query
            parsed = None  # Will be set by clarification or parser
            if clarification_response:
                logger.info(f"Processing clarification response: {clarification_response}")
                # If the frontend included the original parse_log_id, mark it as corrected
                prev_parse_log_id = clarification_response.get("parse_log_id")
                if prev_parse_log_id:
                    try:
                        from app.services.parser_accuracy_service import ParserAccuracyService
                        ParserAccuracyService.mark_correction(prev_parse_log_id)
                    except Exception as e:
                        logger.warning(f"Could not mark parser correction: {e}")
                selected_value = clarification_response.get("selected")
                clarification_type = clarification_response.get("type", "facility")

                if selected_value and clarification_type == "facility":
                    # Re-parse the original query to preserve date/intent context, then
                    # override only the facility field with the user's explicit selection.
                    # This is consistent with how "date" and "metric" types are handled and
                    # ensures the original date range (e.g. "last 7 days") is never discarded.
                    logger.info(f"Clarification resolved: facility selected='{selected_value}'")
                    base = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        campaign_map=campaign_map,
                        db=self.db,
                        user_tz=user_tz,
                    )

                    # Handle "all facilities / all campaigns" selections
                    all_aliases = {"all", "all facilities", "all campaigns", "all accounts", "every facility"}
                    if selected_value.lower() in all_aliases:
                        logger.info("Clarification resolved: all facilities selected")
                        base.facilities = []
                        base.account_ids = []
                    else:
                        # Try to match specific facility by account_id or name
                        matched_facility = None
                        matched_account_id = None
                        for acc in available_accounts:
                            if selected_value == acc["account_id"] or selected_value.lower() == acc["name"].lower():
                                matched_facility = acc["name"]
                                matched_account_id = acc["account_id"]
                                break

                        if matched_facility:
                            logger.info(f"Clarification resolved: facility={matched_facility}, account_id={matched_account_id}")
                            base.facilities = [matched_facility]
                            base.account_ids = [matched_account_id]
                        else:
                            # Unknown value — treat as "all facilities" to avoid re-triggering
                            # the same clarification question (infinite loop prevention).
                            logger.warning(f"Clarification facility value not matched: '{selected_value}', defaulting to all facilities")
                            base.facilities = []
                            base.account_ids = []

                    # Always clear facility ambiguity — the user has explicitly answered
                    base.ambiguity = None
                    base.confidence = 0.95
                    base.parse_method = "clarification"
                    parsed = base

                elif selected_value and clarification_type == "date":
                    # Re-parse the original query to preserve facility context, then
                    # override only the date field with the user's explicit selection.
                    logger.info(f"Clarification resolved: date={selected_value}")
                    base = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        campaign_map=campaign_map,
                        db=self.db,
                        user_tz=user_tz,
                    )
                    base.date_range = DateRange(type="relative", value=selected_value)
                    base.confidence = 0.95
                    base.parse_method = "clarification"
                    parsed = base

                elif selected_value and clarification_type == "metric":
                    # Re-parse the original query to preserve facility context, then
                    # override only the metrics field with the user's explicit selection.
                    logger.info(f"Clarification resolved: metric={selected_value}")
                    base = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        campaign_map=campaign_map,
                        db=self.db,
                        user_tz=user_tz,
                    )
                    base.metrics = ["performance"] if selected_value == "all" else [selected_value]
                    base.confidence = 0.95
                    base.parse_method = "clarification"
                    parsed = base

                elif selected_value and clarification_type == "intent":
                    # For retry/simplify the user wants a fresh parse; for other intent
                    # values, fall through to the parser which will handle it naturally.
                    logger.info(f"Clarification resolved: intent={selected_value}")
                    # parsed stays None → falls through to the normal parser below

            # 4. Parse query with Claude-powered smart parser (platform="google")
            # Only parse if we didn't already create ParsedQuery from clarification
            if parsed is None:
                with llm_tracer.start_as_current_span("llm.parse_query") as parse_span:
                    parse_span.set_attribute("llm.platform", "google")
                    parse_span.set_attribute("llm.query_len", len(user_message))
                    # Use cached parser instance for better performance
                    parsed = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        user_id=user_id,
                        organization_id=organization_id,
                        campaign_map=campaign_map,
                        db=self.db,
                        user_tz=user_tz,
                    )
                    parse_span.set_attribute("llm.parse_confidence", float(parsed.confidence))
                    parse_span.set_attribute("llm.parse_method", parsed.parse_method or "")
                    parse_span.set_attribute("llm.parse_intent", parsed.intent or "")
                    parse_span.set_attribute("llm.facilities_count", len(parsed.facilities or []))

            logger.info(f"Smart parser result: confidence={parsed.confidence}, "
                       f"facilities={parsed.facilities}, intent={parsed.intent}, "
                       f"method={parsed.parse_method}")

            # 5. Merge with conversation context for follow-up queries
            if conv_context.has_context():
                parsed = self.context_extractor.merge_with_parsed_query(
                    parsed_query=parsed,
                    context=conv_context,
                    query=user_message,
                    available_accounts=available_accounts
                )
                logger.info(f"After context merge: facilities={parsed.facilities}")

            # 5.5 Pre-emptive cross-org block for single-account SaaS orgs.
            # Fires regardless of what Claude parsed — catches the case where Claude
            # substituted the org's own facility name instead of flagging ambiguity
            # (e.g. "Show Golden Road Recovery stats" → parsed.facilities=["Wellness Haven"]).
            if len(available_accounts) == 1:
                own_name = available_accounts[0]["name"]
                if _query_names_different_facility(user_message, own_name):
                    logger.warning(
                        f"[pre-check] Cross-org query detected for org '{own_name}': '{user_message[:80]}' — blocked"
                    )
                    return {
                        "response": (
                            f"Your account only has access to {own_name} data. "
                            "I'm unable to retrieve data for other organizations."
                        ),
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "timestamp": datetime.utcnow().isoformat(),
                    }

            # 6. Check if clarification is needed (includes timeout/error cases)
            if parsed.needs_clarification():
                # Auto-resolve facility ambiguity when org has exactly one account.
                # Guard: if the query explicitly names a facility outside this org's accounts,
                # do NOT auto-resolve — return a clear no-access message instead.
                if parsed.ambiguity == "facility" and len(available_accounts) == 1:
                    own_name = available_accounts[0]["name"]
                    if _query_names_different_facility(user_message, own_name):
                        logger.warning(
                            f"Cross-org query detected for org '{own_name}': '{user_message[:80]}' — blocking auto-resolve"
                        )
                        return {
                            "response": (
                                f"Your account only has access to {own_name} data. "
                                "I'm unable to retrieve data for other organizations."
                            ),
                            "needs_clarification": False,
                            "clarification": None,
                            "data_summary": None,
                            "timestamp": datetime.utcnow().isoformat(),
                        }
                    parsed.ambiguity = None
                    parsed.facilities = [own_name]
                    logger.info(f"Auto-resolved single-account org to: {parsed.facilities[0]}")
                # Auto-resolve account-info queries (customer ID, org name, account info) —
                # these don't require campaign data, just pass through to Claude with account context
                elif parsed.ambiguity == "intent" and any(
                    kw in user_message.lower()
                    for kw in ["customer id", "customer_id", "account id", "organization", "what org", "which org",
                               "what account", "which account", "account name", "my id", "my account"]
                ):
                    parsed.ambiguity = None
                    parsed.intent = "account_info"
                    logger.info("Auto-resolved account-info query, passing through to Claude")
                # Fallback: parse errors/timeouts with conversation history → let Claude answer
                elif parsed.ambiguity in ("error", "timeout", "parse_error") and conv_context.last_data_summary:
                    logger.info(f"Parse {parsed.ambiguity} with data history — falling back to conversational path")
                    response_style = detect_response_style(user_message)
                    conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                    conv_response = await self.claude_service.generate_insight(
                        user_message=user_message,
                        system_prompt=conv_prompt,
                        context_data=None,
                        conversation_history=conversation_history,
                        endpoint="/llm/insights/google/smart",
                        user_id=user_id,
                        organization_id=organization_id,
                        request_type="google_insight_conversational_fallback",
                    )
                    return {
                        "response": conv_response,
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "parsed_query": parsed.to_dict(),
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    }
                else:
                    logger.info(f"Query needs clarification: {parsed.ambiguity}")
                    return self._build_google_clarification_response(parsed, available_accounts)

            # 7. Map parsed facilities to campaign IDs
            effective_campaign_ids = list(campaign_ids) if campaign_ids else []
            effective_customer_ids = list(customer_ids) if customer_ids else []

            if parsed.facilities and not effective_campaign_ids:
                for facility in parsed.facilities:
                    result = registry.find_facility(facility, Platform.GOOGLE)
                    if result:
                        facility_mapping, confidence = result
                        effective_campaign_ids.extend(facility_mapping.google_campaign_ids)
                        effective_customer_ids.extend(facility_mapping.google_customer_ids)
                logger.info(f"Matched from facilities: campaigns={effective_campaign_ids}, customers={effective_customer_ids}")

            # Follow-up context fallback: if no facilities or IDs resolved but the previous
            # turn had Google Ads campaign/customer scope, re-use it so follow-up queries like
            # "what about the keywords?" stay scoped to the same campaigns.
            if not effective_campaign_ids and not effective_customer_ids:
                if conv_context.last_campaign_ids:
                    effective_campaign_ids = list(conv_context.last_campaign_ids)
                    logger.info(f"[context] Applied campaign_ids from previous turn: {effective_campaign_ids}")
                if conv_context.last_customer_ids:
                    effective_customer_ids = [int(c) for c in conv_context.last_customer_ids]
                    logger.info(f"[context] Applied customer_ids from previous turn: {effective_customer_ids}")

            # Org-level safety net: if no customer_ids resolved, constrain to org's own accounts.
            # This prevents cross-tenant data leakage for SaaS orgs where parsed.facilities = [].
            # CP internal org returns None from _get_org_allowed_customer_ids → no restriction.
            if not effective_customer_ids and not effective_campaign_ids:
                org_allowed = self._get_org_allowed_customer_ids(organization_id)
                if org_allowed:
                    effective_customer_ids = [int(c) for c in org_allowed]
                    logger.info(f"[org-scope] Applied org-level customer_id constraint: {effective_customer_ids}")

            # 8. Calculate date range from parsed query
            if parsed.date_range:
                start_date_dt, end_date_dt = parsed.date_range.to_dates(user_tz=user_tz)
            else:
                try:
                    end_date_dt = datetime.now(ZoneInfo(user_tz)).date()
                except Exception:
                    end_date_dt = datetime.now(ZoneInfo("America/New_York")).date()
                start_date_dt = end_date_dt - timedelta(days=days)

            # 9. Determine what data to include based on parsed intent
            should_include_keywords = (
                include_keywords or
                getattr(parsed, 'include_keywords', False) or
                parsed.intent in ["keyword_analysis", "recommendation"] or
                any("keyword" in m for m in parsed.metrics)  # handles "keywords" and "keyword"
            )
            should_include_search_terms = (
                include_search_terms or
                getattr(parsed, 'include_search_terms', False) or
                "search_terms" in parsed.metrics
            )
            should_include_calls = (
                include_calls or
                parsed.intent == "audience_analysis" or
                "calls" in parsed.metrics
            )
            should_include_ad_groups = (
                getattr(parsed, 'include_ad_groups', False) or
                any(m in ("ad_groups", "ad_group") for m in parsed.metrics)
            )
            # Safety net: if query mentions "ad group", ensure ad group data is fetched
            if not should_include_ad_groups and re.search(r'\bad\s*group', user_message.lower()):
                should_include_ad_groups = True
                logger.info("  Ad group data enabled (detected 'ad group' in query)")

            # 10. Determine metrics focus
            metrics_focus = parsed.metrics if parsed.metrics else ['performance']
            if should_include_keywords:
                metrics_focus.append('keywords')
            if should_include_search_terms:
                metrics_focus.append('search_terms')
            if should_include_calls:
                metrics_focus.append('calls')
            if should_include_ad_groups and 'ad_groups' not in metrics_focus:
                metrics_focus.append('ad_groups')

            # Safety net: if query mentions admits/admissions, ensure admit metric is included
            if re.search(r'\badmit|admissions?\b', user_message.lower()) and not any(
                m in metrics_focus for m in ('admits', 'admit', 'admissions', 'cost_per_admit', 'admission_rate')
            ):
                metrics_focus.append('admits')
                logger.info(f"  Added 'admits' to metrics_focus (detected in query but not parsed)")

            # Safety net: if query mentions keywords, ensure keyword data is fetched
            if re.search(r'\bkeywords?\b', user_message.lower()) and 'keywords' not in metrics_focus:
                metrics_focus.append('keywords')
                logger.info(f"  Added 'keywords' to metrics_focus (detected in query but not parsed)")

            # 10b. Determine if GA4 website data should be included
            _GA4_METRICS = {
                'website', 'landing_pages', 'traffic_sources', 'bounce_rate',
                'sessions', 'page_views', 'referrers', 'scroll_depth', 'events',
                'user_types', 'hourly_patterns', 'site_search', 'engagement',
                'acquisition', 'pages',
            }
            should_include_ga4 = (
                getattr(parsed, 'include_ga4', False) or
                bool(_GA4_METRICS & set(metrics_focus))
            )
            # Safety net: if query mentions website/GA4/bounce/sessions, include GA4
            if not should_include_ga4 and re.search(
                r'\b(website|web analytics|ga4|bounce rate|sessions|landing page performance|'
                r'traffic source|referr|scroll|page views?|site search|engagement rate)\b',
                user_message.lower()
            ):
                should_include_ga4 = True
                logger.info("  GA4 data enabled (detected website-related terms in query)")

            # Determine which GA4 tables to fetch based on metrics_focus
            should_include_change_status = (
                'changes' in metrics_focus or 'change_status' in metrics_focus or
                re.search(r'\b(change status|status change|paused|enabled|campaign changes)\b', user_message.lower()) is not None
            )

            # 10c. Determine if Salesforce data should be included
            _SF_METRICS = {
                'salesforce', 'salesforce_leads', 'salesforce_pipeline',
                'salesforce_campaigns', 'sf_status', 'sf_leads', 'sf_campaigns',
                'opportunities', 'win_rate', 'revenue', 'forecast', 'deals',
            }
            should_include_salesforce = (
                getattr(parsed, 'include_salesforce', False) or
                bool(_SF_METRICS & set(metrics_focus))
            )
            if not should_include_salesforce and re.search(
                r'\b(salesforce|sf leads?|pipeline|opportunities?|win rate|'
                r'deal size|revenue forecast|closed.?won|sf status)\b',
                user_message.lower()
            ):
                should_include_salesforce = True
                logger.info("  Salesforce data enabled (detected SF-related terms in query)")

            # 10d. Determine if CTM tracking data should be included
            _CTM_METRICS = {'tracking_sources', 'tracking_numbers', 'call_sources'}
            should_include_ctm = (
                getattr(parsed, 'include_ctm', False) or
                bool(_CTM_METRICS & set(metrics_focus))
            )
            if not should_include_ctm and re.search(
                r'\b(tracking source|tracking number|ctm|call source|'
                r'first.?call|call attribution)\b',
                user_message.lower()
            ):
                should_include_ctm = True
                logger.info("  CTM data enabled (detected CTM-related terms in query)")

            # 10e. Determine if cross-system attribution should be included
            _XATTR_METRICS = {'cross_attribution', 'full_funnel', 'gclid_chain', 'ad_to_revenue'}
            should_include_cross_attribution = (
                getattr(parsed, 'include_cross_attribution', False) or
                bool(_XATTR_METRICS & set(metrics_focus))
            )
            if not should_include_cross_attribution and re.search(
                r'\b(attribution chain|gclid|end.?to.?end|ad.?to.?revenue|'
                r'cross.?system|full funnel attribution)\b',
                user_message.lower()
            ):
                should_include_cross_attribution = True
                logger.info("  Cross-attribution data enabled (detected attribution terms in query)")

            # Inject SF/CTM/attribution metrics into metrics_focus so data_fetcher routes correctly
            if should_include_salesforce and 'salesforce' not in metrics_focus:
                metrics_focus.append('salesforce')
            if should_include_ctm and 'tracking_sources' not in metrics_focus:
                metrics_focus.append('tracking_sources')
            if should_include_cross_attribution and 'cross_attribution' not in metrics_focus:
                metrics_focus.append('cross_attribution')

            # --- CONVERSATIONAL GATE ---
            # Detect response style for ALL queries (brief/bullets/simple hints)
            response_style = detect_response_style(user_message)
            # If this is a follow-up refinement/clarification, skip the DB fetch entirely
            if is_conversational_query(user_message, parsed, conv_context):
                logger.info("Conversational query detected — skipping data fetch")
                conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                conv_response = await self.claude_service.generate_insight(
                    user_message=user_message,
                    system_prompt=conv_prompt,
                    context_data=None,
                    conversation_history=conversation_history,
                    endpoint="/llm/insights/google/smart",
                    user_id=user_id,
                    organization_id=organization_id,
                    request_type="google_insight_conversational",
                )
                return {
                    "response": conv_response,
                    "needs_clarification": False,
                    "clarification": None,
                    "data_summary": None,
                    "parsed_query": parsed.to_dict(),
                    "timestamp": datetime.utcnow().isoformat()
                }
            # --- END CONVERSATIONAL GATE ---

            # 11. Fetch comprehensive Google data
            with llm_tracer.start_as_current_span("llm.fetch_data") as fetch_span:
                fetch_span.set_attribute("llm.platform", "google")
                fetch_span.set_attribute("llm.date_range_days",
                                         (end_date_dt - start_date_dt).days)
                fetch_span.set_attribute("llm.campaign_ids_count", len(effective_campaign_ids))
                fetch_span.set_attribute("llm.customer_ids_count", len(effective_customer_ids))
                comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
                    campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                    customer_ids=effective_customer_ids if effective_customer_ids else None,
                    start_date=start_date_dt,
                    end_date=end_date_dt,
                    metrics_focus=metrics_focus
                )
                fetch_span.set_attribute("llm.campaigns_fetched",
                                         len(comprehensive_data.get("campaign_performance", [])))

            logger.info(f"Google data fetched: campaigns={len(comprehensive_data.get('campaign_performance', []))}")

            # 11b. Fetch GA4 website analytics data (if needed)
            ga4_data = {}
            if should_include_ga4:
                ga4_tables = _determine_ga4_tables(metrics_focus)
                ga4_data = self.ga4_fetcher.fetch_comprehensive_ga4_data(
                    customer_ids=effective_customer_ids if effective_customer_ids else None,
                    start_date=start_date_dt,
                    end_date=end_date_dt,
                    tables_needed=ga4_tables,
                )
                if ga4_data:
                    logger.info(f"GA4 data fetched: {list(ga4_data.keys())}")
                else:
                    logger.info("GA4 data fetch returned empty — no GA4 data available")

            # 11c. Fetch change status data (if needed)
            change_status_data = []
            if should_include_change_status:
                try:
                    change_status_data = await self.data_fetcher.fetch_change_status(
                        campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                        start_date=start_date_dt.date() if hasattr(start_date_dt, 'date') else start_date_dt,
                        end_date=end_date_dt.date() if hasattr(end_date_dt, 'date') else end_date_dt,
                        customer_ids=effective_customer_ids if effective_customer_ids else None,
                    )
                    if change_status_data:
                        logger.info(f"Change status: {len(change_status_data)} records fetched")
                except Exception as e:
                    logger.warning(f"Change status fetch failed (non-fatal): {e}")

            # 12. Build context for Claude
            context = {
                **comprehensive_data,
                "account_info": [
                    {"name": acc.get("name"), "customer_id": acc.get("account_id")}
                    for acc in available_accounts
                ],
                "query_understanding": {
                    "original_query": user_message,
                    "parsed_intent": parsed.intent,
                    "facilities_requested": parsed.facilities,
                    "metrics_requested": parsed.metrics,
                    "date_range": {
                        "start": str(start_date_dt),
                        "end": str(end_date_dt)
                    },
                    "is_follow_up": conv_context.turn_count > 0,
                    "parse_confidence": parsed.confidence,
                    "parse_method": parsed.parse_method
                }
            }

            # Merge GA4 data into context
            if ga4_data:
                context.update(ga4_data)

            # Merge change status data into context
            if change_status_data:
                context["google_ads_change_status"] = change_status_data

            # Wire DataBudget truncation warnings into Claude's context so it knows
            # it's seeing a sample of the full dataset, not all available data.
            _budget = comprehensive_data.get('_data_budget')
            _truncation_warnings = _budget.get_truncation_warnings() if _budget else []
            if _truncation_warnings:
                context['data_truncation_notes'] = _truncation_warnings
                logger.info(f"[DataBudget] {len(_truncation_warnings)} truncation warning(s) injected into context")

            # 12b. Build campaign status note for the system prompt
            campaign_perf = comprehensive_data.get("campaign_performance", [])
            smart_system_prompt = MARKETING_ANALYST_SYSTEM_PROMPT
            if not campaign_perf:
                smart_system_prompt += (
                    f"\n\n## ⚠️ NO DATA AVAILABLE FOR THIS DATE RANGE — MANDATORY\n"
                    f"No campaign performance records were found for {start_date_dt} to {end_date_dt}.\n"
                    f"You MUST NOT report $0.00 spend or any zeroed metrics.\n"
                    f"Instead, tell the user that data for this period is not yet available.\n"
                    f"Explain that Google Ads data typically syncs within a few hours after the day ends.\n"
                    f"Suggest they check back later or ask about a confirmed past date range."
                )
            # Keyword status behavioral rule — always inject so Claude never acts on PAUSED/REMOVED keywords
            smart_system_prompt += (
                "\n\n## ⚠️ KEYWORD STATUS RULES — MANDATORY\n"
                "Each keyword in the data includes a [STATUS] tag: ENABLED, PAUSED, or REMOVED.\n"
                "- ENABLED: actively running. Only recommend pausing, bidding changes, or optimization for these.\n"
                "- PAUSED: already stopped by the advertiser. Do NOT recommend pausing, enabling, or modifying these.\n"
                "- REMOVED: deleted. Do NOT reference these in recommendations.\n"
                "- Quality score analysis references ENABLED keywords only (Google stops updating QS when paused).\n"
                "- When asked 'which keywords are wasting money' or similar, report ENABLED zero-conversion keywords only."
            )
            if campaign_perf:
                enabled = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "ENABLED"]
                paused = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "PAUSED"]
                if paused:
                    enabled_list = "\n".join(f"  - {n}" for n in enabled)
                    paused_list = "\n".join(f"  - {n}" for n in paused)
                    smart_system_prompt += f"""

## ⚠️ CAMPAIGN STATUS FOR THIS RESPONSE — MANDATORY:
The data includes {len(campaign_perf)} campaigns total, but their statuses differ:

ENABLED (actively running — count these as "active" or "running"):
{enabled_list}

PAUSED (NOT running — do NOT call these active or running):
{paused_list}

RULE: When asked "what's running" or "what's active", say "{len(enabled)} active campaigns" (ENABLED only).
Do NOT say "{len(campaign_perf)} campaigns" as if all are running.
You MAY mention the {len(paused)} paused campaigns separately as context."""

            # 12c. Check data freshness and inject per-account staleness warnings
            data_freshness = self._get_google_data_freshness(
                campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                customer_ids=effective_customer_ids if effective_customer_ids else None,
            )
            data_age_hours = data_freshness.get("data_age_hours") or 0

            # Hard block: data older than 30 days — return without calling Claude
            if data_age_hours >= 720:
                days_old = round(data_age_hours / 24)
                return {
                    "response": (
                        f"⚠️ **Data Too Stale to Answer Reliably**\n\n"
                        f"The Google Ads data for the requested account(s) is **{days_old} days old** "
                        f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}).\n\n"
                        f"Answering this question with {days_old}-day-old data would likely produce "
                        f"misleading recommendations. Please contact support to trigger a data sync "
                        f"before using the AI Analyst for this account."
                    ),
                    "needs_clarification": False,
                    "clarification": None,
                    "data_summary": {
                        "data_freshness": data_freshness,
                        "data_blocked": True,
                        "block_reason": f"Data is {days_old} days old (threshold: 30 days)",
                    },
                    "timestamp": datetime.utcnow().isoformat(),
                }

            # Soft warning: global data 7–30 days old
            global_freshness_warning = data_freshness.get("freshness_warning")
            if global_freshness_warning:
                days_old = round(data_age_hours / 24)
                smart_system_prompt += (
                    f"\n\n## ⚠️ DATA FRESHNESS WARNING\n"
                    f"IMPORTANT: You MUST start your response with this exact notice:\n"
                    f"\"⚠️ Note: This data is {days_old} days old (last synced: "
                    f"{data_freshness.get('latest_data_date', 'unknown')}). "
                    f"Recommendations reflect the most recent available data but may not "
                    f"represent current performance.\"\n"
                    f"Do not skip or paraphrase this warning.\n"
                )

            # Per-account staleness: fires even when the global looks fresh.
            # One up-to-date account can mask several stale ones in the global max.
            per_account = data_freshness.get("per_account", {})
            stale_accounts = [
                (cust_id, info)
                for cust_id, info in per_account.items()
                if (info.get("data_age_hours") or 0) > 48
            ]
            if stale_accounts:
                stale_lines = "\n".join(
                    f"- Account {cust_id}: last synced {info.get('latest_data_date', 'unknown')} "
                    f"({round((info.get('data_age_hours') or 0) / 24, 1)} days ago)"
                    for cust_id, info in stale_accounts
                )
                logger.warning(
                    f"[Freshness] {len(stale_accounts)} stale account(s) detected: "
                    + ", ".join(str(c) for c, _ in stale_accounts)
                )
                smart_system_prompt += (
                    f"\n\n## ⚠️ PER-ACCOUNT DATA STALENESS WARNING\n"
                    f"The following Google Ads accounts have not synced recently. "
                    f"Any metrics you report for these accounts reflect OLD data — "
                    f"you MUST warn the user explicitly:\n"
                    f"{stale_lines}\n"
                    f"Begin your response by naming these accounts and their last sync date "
                    f"so the user knows their data is outdated before reading your analysis.\n"
                )

            # Inject freshness into context so Claude has it as structured data
            context["data_freshness"] = data_freshness

            # 12d. GA4 system prompt instructions (when GA4 data is present)
            if ga4_data:
                ga4_keys = [k for k in ga4_data.keys() if not k.startswith("_")]
                ga4_row_counts = {k: len(v) for k, v in ga4_data.items() if isinstance(v, list) and not k.startswith("_")}
                smart_system_prompt += (
                    "\n\n## WEBSITE ANALYTICS DATA (GA4)\n"
                    "The following data comes from Google Analytics 4 (GA4) — these are WEBSITE metrics, "
                    "NOT Google Ads metrics. Do not confuse them.\n"
                    "- **Sessions, page views, bounce rate, engagement rate** = website visitor behavior\n"
                    "- **Impressions, clicks, cost, conversions** = Google Ads campaign performance\n"
                    "Keep these domains clearly separated in your analysis.\n\n"
                    f"GA4 data sections included: {', '.join(ga4_keys)}\n"
                    f"Row counts: {ga4_row_counts}\n\n"
                    "Available GA4 dimensions you can reference:\n"
                    "- Traffic sources: source, medium, campaign (acquisition channels)\n"
                    "- Pages: page_path, page_title (content performance)\n"
                    "- Geography: country, region, city\n"
                    "- Devices: device_category, browser, operating_system\n"
                    "- Time: date, hour, day_of_week\n"
                    "- Events: event_name, is_key_event\n"
                    "- User types: new_vs_returning\n"
                )
                # Add account connection context from resolver
                try:
                    connections = self.ga4_fetcher.resolver.get_account_connections()
                    if connections:
                        conn_lines = "\n".join(
                            f"- GA4 Property {c.get('ga4_property_id', '?')} → "
                            f"Google Ads {c.get('google_ads_customer_id', 'N/A')}"
                            for c in connections[:10]
                        )
                        smart_system_prompt += (
                            f"\nGA4 ↔ Google Ads Account Mapping:\n{conn_lines}\n"
                            "Use this mapping to correlate website metrics with ad performance "
                            "when both data types are available.\n"
                        )
                except Exception as e:
                    logger.debug(f"Could not fetch account connections for prompt: {e}")

            # 12e. Salesforce system prompt instructions (when SF data is present)
            sf_leads = comprehensive_data.get('salesforce_leads', {})
            sf_opps = comprehensive_data.get('salesforce_opportunities', {})
            sf_pipeline = comprehensive_data.get('salesforce_pipeline', {})
            if sf_leads or sf_opps or sf_pipeline:
                sf_sections = []
                if sf_leads:
                    sf_sections.append(f"leads ({sf_leads.get('total_leads', 0)} total)")
                if sf_opps:
                    sf_sections.append(f"opportunities ({sf_opps.get('total_opportunities', 0)} total)")
                if sf_pipeline:
                    sf_sections.append("pipeline summary")
                smart_system_prompt += (
                    "\n\n## SALESFORCE CRM DATA\n"
                    "The following Salesforce data is available for this organization. "
                    "This is OPERATIONAL CRM data, distinct from the marketing CRM (crm_enhancement).\n"
                    f"Sections included: {', '.join(sf_sections)}\n\n"
                    "**Rules:**\n"
                    "- Pipeline values and win rates come from Salesforce opportunities\n"
                    "- Lead status distribution shows the current SF lead funnel\n"
                    "- When the user asks about 'pipeline', 'deals', or 'revenue forecast', "
                    "use Salesforce data (not Google Ads conversions)\n"
                    "- Do NOT expose PII (emails, phone numbers, full names) from SF records\n"
                    "- Revenue figures are from SF opportunity amounts — these are actual/projected revenue, "
                    "not ad spend\n"
                )
                # Add SF campaign ↔ Google Ads bridge context
                try:
                    from app.llm.account_resolver import AccountResolver
                    resolver = AccountResolver(self.db, organization_id)
                    sf_links = resolver.get_salesforce_campaign_links()
                    if sf_links:
                        link_lines = "\n".join(
                            f"- SF Campaign '{l['name']}' → Google Ads Campaign {l['google_ads_campaign_id']}"
                            for l in sf_links[:10]
                        )
                        smart_system_prompt += (
                            f"\nSalesforce ↔ Google Ads Campaign Mapping:\n{link_lines}\n"
                            "Use this mapping to correlate ad spend with SF pipeline/revenue.\n"
                        )
                except Exception as e:
                    logger.debug(f"Could not fetch SF campaign links for prompt: {e}")

            # 12f. CTM tracking data system prompt (when CTM data is present)
            tracking_sources = comprehensive_data.get('tracking_source_performance', [])
            tracking_numbers = comprehensive_data.get('tracking_number_performance', [])
            first_call = comprehensive_data.get('first_call_analysis', {})
            if tracking_sources or tracking_numbers or first_call:
                ctm_sections = []
                if tracking_sources:
                    ctm_sections.append(f"tracking sources ({len(tracking_sources)} sources)")
                if tracking_numbers:
                    ctm_sections.append(f"tracking numbers ({len(tracking_numbers)} numbers)")
                if first_call and first_call.get('total_calls', 0) > 0:
                    ctm_sections.append("first-call analysis")
                smart_system_prompt += (
                    "\n\n## CALL TRACKING (CTM) DATA\n"
                    "CTM (Call Tracking Metrics) data shows which marketing sources drive phone calls.\n"
                    f"Sections included: {', '.join(ctm_sections)}\n\n"
                    "**Rules:**\n"
                    "- tracking_source = the marketing channel that drove the call (e.g. Google Ads, Direct)\n"
                    "- tracking_number = the phone number the caller dialed (used for source attribution)\n"
                    "- first_call_rate = percentage of calls from new callers (higher = more new leads)\n"
                    "- These metrics complement Google Ads conversion data — calls are a separate signal\n"
                )

            # 12g. Cross-attribution system prompt (when attribution data is present)
            xattr_data = comprehensive_data.get('google_ads_sf_attribution', [])
            gclid_chain = comprehensive_data.get('gclid_attribution_chain', [])
            funnel_data = comprehensive_data.get('full_funnel_attribution', {})
            if xattr_data or gclid_chain or funnel_data:
                smart_system_prompt += (
                    "\n\n## CROSS-SYSTEM ATTRIBUTION DATA\n"
                    "This data bridges Google Ads spend → CTM calls → CRM leads → Salesforce pipeline.\n\n"
                    "**Rules:**\n"
                    "- google_ads_sf_attribution: per-campaign ad spend matched to SF lead/opportunity counts\n"
                    "- gclid_attribution_chain: individual click-to-lead-to-opportunity chains via gclid\n"
                    "- full_funnel_attribution: end-to-end metrics from ad spend to closed-won revenue\n"
                    "- Use this data to answer ROI, ROAS, and 'ad to revenue' questions\n"
                    "- Attribution is based on gclid matching — not all conversions have gclids\n"
                )

            # 12h. Connected data sources summary
            try:
                from app.llm.account_resolver import AccountResolver
                resolver = AccountResolver(self.db, organization_id)
                account_map = resolver.get_full_account_map()
                source_lines = []
                if account_map.get('has_google_ads'):
                    source_lines.append(f"Google Ads + GA4: {len(account_map['google_ads_ga4'])} connected properties")
                if account_map.get('has_ctm'):
                    source_lines.append(f"CTM: {len(account_map['ctm_accounts'])} account(s)")
                if account_map.get('has_salesforce'):
                    source_lines.append(f"Salesforce: {len(account_map['salesforce_campaign_links'])} linked campaigns")
                if source_lines:
                    smart_system_prompt += (
                        "\n\n## CONNECTED DATA SOURCES\n"
                        + "\n".join(f"- {s}" for s in source_lines) + "\n"
                    )
            except Exception as e:
                logger.debug(f"Could not build connected sources summary: {e}")

            # 13. Generate insight using Claude
            # For account-info queries, inject account details so Claude can answer directly
            if parsed.intent == "account_info":
                # effective_customer_ids may be empty (frontend doesn't send customer_ids) —
                # fall back to available_accounts which always has the org's linked accounts
                account_info_ids = effective_customer_ids or [
                    acc.get("account_id", "") for acc in available_accounts if acc.get("account_id")
                ]
                if account_info_ids:
                    smart_system_prompt += (
                        f"\n\n## ACCOUNT INFORMATION\n"
                        f"Google Ads Customer ID(s): {', '.join(str(c) for c in account_info_ids)}\n"
                        f"Organization: {available_accounts[0]['name'] if available_accounts else 'unknown'}\n"
                        f"Answer account-info questions ONLY using the exact Customer ID(s) listed above. "
                        f"Do NOT make up or guess any IDs."
                    )
            # Always anchor the date range so Claude never hallucinates a wrong year
            smart_system_prompt += (
                f"\n\n## REQUESTED DATE RANGE (MANDATORY)\n"
                f"The user asked about: {start_date_dt} to {end_date_dt} (year {start_date_dt.year}).\n"
                f"You MUST use this exact date range and year in your response header."
            )

            # Inject previous turn data context for multi-turn follow-up queries
            if conv_context.last_data_summary and conv_context.turn_count > 0:
                prev_context = ConversationContextExtractor.format_data_summary_for_prompt(
                    conv_context.last_data_summary
                )
                if prev_context:
                    smart_system_prompt += "\n" + prev_context + "\n"
                    logger.info("Injected previous turn data context for follow-up")

            # Inject response style hints (brevity, format, tone) for all non-conversational queries
            if response_style["length"] == "brief":
                smart_system_prompt += "\n\n## RESPONSE STYLE\nBe concise. Answer in 3-5 sentences or less."
            if response_style["format"] == "bullets":
                smart_system_prompt += "\n\n## RESPONSE STYLE\nRespond using bullet points only. No prose paragraphs."
            if response_style["tone"] == "simple":
                smart_system_prompt += "\n\n## RESPONSE STYLE\nExplain in plain English. Avoid jargon."

            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=smart_system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/google/smart",
                user_id=user_id,
                organization_id=organization_id,
                request_type="google_insight_smart",
                extra_data={"campaign_ids": effective_campaign_ids, "days": (end_date_dt - start_date_dt).days}
            )

            # 14. Build response with parsed query info for transparency
            _smart_campaigns = comprehensive_data.get("campaign_performance", [])
            _smart_metrics = comprehensive_data.get("summary", {})
            _smart_days = (end_date_dt - start_date_dt).days
            # campaign_performance is daily rows — compute unique campaign count
            _smart_unique_campaigns = len(set(
                c.get("campaign_id") for c in _smart_campaigns if c.get("campaign_id")
            ))
            data_summary = {
                "time_period_days": _smart_days,
                "date_range": {
                    "start": str(start_date_dt),
                    "end": str(end_date_dt)
                },
                "campaigns_analyzed": _smart_unique_campaigns,
                "keywords_analyzed": len(comprehensive_data.get("keyword_performance", [])) if should_include_keywords else 0,
                "search_terms_analyzed": len(comprehensive_data.get("search_term_performance", [])) if should_include_search_terms else 0,
                "calls_analyzed": len(comprehensive_data.get("call_data", {}).get("calls", [])) if should_include_calls else 0,
                "data_sources": comprehensive_data.get("data_sources", []),
                "summary_metrics": _smart_metrics,
                "confidence_score": self._calculate_confidence_score(
                    data_points=len(_smart_campaigns),
                    campaigns_analyzed=_smart_unique_campaigns,
                    days=_smart_days,
                    has_cost_data=bool(_smart_metrics.get("total_cost") or _smart_metrics.get("total_spend")),
                    has_conversion_data=bool(_smart_metrics.get("total_conversions") or _smart_metrics.get("total_leads")),
                ),
                "anomaly_detection_available": False,
                "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
                "context_memory": ConversationContextExtractor.build_data_summary(comprehensive_data),
                "data_freshness": data_freshness,
                "truncation_warnings": _truncation_warnings,
            }

            # Filter to only intent-relevant sections
            _relevant = self._get_relevant_summary_sections(parsed.intent)
            data_summary = self._filter_data_summary(data_summary, _relevant)

            return {
                "response": response,
                "needs_clarification": False,
                "clarification": None,
                "data_summary": data_summary,
                "parsed_query": parsed.to_dict() if parsed else None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        except Exception as e:
            if _req_span:
                _req_span.record_exception(e)
                _req_span.set_status(Status(StatusCode.ERROR, str(e)))
            logger.error(f"Error generating smart Google insight: {str(e)}")
            raise
        finally:
            if _req_span:
                if _req_token:
                    otel_context.detach(_req_token)
                _req_span.end()

    async def stream_google_insight_smart(
        self,
        user_message: str,
        customer_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        include_keywords: bool = False,
        include_search_terms: bool = False,
        include_calls: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        clarification_response: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        user_tz: str = "America/New_York",
        last_data_summary: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[str, None]:
        """
        Streaming version of generate_google_insight_smart.

        Preparation (parse + fetch) is identical — the difference is step 13:
        instead of blocking on Claude, we stream chunks back to the client.

        Yields SSE-compatible JSON lines (one JSON object per line):
          {"type": "data_summary", "data": {...}}   — first, before Claude starts
          {"type": "content",      "text": "..."}   — Claude text chunks
          {"type": "done"}                          — stream complete
          {"type": "early_return", "data": {...}}   — clarification / error / stale
        """
        try:
            from app.llm.facility_registry import FacilityRegistry, Platform
            registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)
            campaign_map = self._build_campaign_map(registry)
            logger.info(f"[stream] Org {organization_id}: {len(available_accounts)} Google accounts visible")

            if not available_accounts and not customer_ids and not campaign_ids:
                yield json.dumps({"type": "early_return", "data": {
                    "response": "No Google Ads accounts are connected to your organization. Please connect a Google Ads account in Settings to use the AI Analyst.",
                    "needs_clarification": False,
                    "error": "no_accounts_connected",
                    "data_summary": None,
                    "timestamp": datetime.utcnow().isoformat()
                }})
                return

            conv_context = self.context_extractor.extract_context(conversation_history)
            if last_data_summary:
                conv_context.last_data_summary = last_data_summary
                # Populate Google Ads scope from previous turn's data summary
                if last_data_summary.get("campaign_ids"):
                    conv_context.last_campaign_ids = [int(i) for i in last_data_summary["campaign_ids"] if i]
                if last_data_summary.get("customer_ids"):
                    conv_context.last_customer_ids = list(last_data_summary["customer_ids"])
            if conv_context.has_context():
                logger.info(f"[stream] Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            parsed = None
            if clarification_response:
                selected_value = clarification_response.get("selected")
                clarification_type = clarification_response.get("type", "facility")
                prev_parse_log_id = clarification_response.get("parse_log_id")
                if prev_parse_log_id:
                    try:
                        from app.services.parser_accuracy_service import ParserAccuracyService
                        ParserAccuracyService.mark_correction(prev_parse_log_id)
                    except Exception as e:
                        logger.warning(f"[stream] Could not mark parser correction: {e}")

                if selected_value and clarification_type == "facility":
                    base = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        campaign_map=campaign_map, db=self.db, user_tz=user_tz,
                    )
                    all_aliases = {"all", "all facilities", "all campaigns", "all accounts", "every facility"}
                    if selected_value.lower() in all_aliases:
                        base.facilities = []
                        base.account_ids = []
                    else:
                        matched_facility = matched_account_id = None
                        for acc in available_accounts:
                            if selected_value == acc["account_id"] or selected_value.lower() == acc["name"].lower():
                                matched_facility = acc["name"]
                                matched_account_id = acc["account_id"]
                                break
                        if matched_facility:
                            base.facilities = [matched_facility]
                            base.account_ids = [matched_account_id]
                        else:
                            base.facilities = []
                            base.account_ids = []
                    base.ambiguity = None
                    base.confidence = 0.95
                    base.parse_method = "clarification"
                    parsed = base
                elif selected_value and clarification_type == "date":
                    base = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        campaign_map=campaign_map, db=self.db, user_tz=user_tz,
                    )
                    base.date_range = DateRange(type="relative", value=selected_value)
                    base.confidence = 0.95
                    base.parse_method = "clarification"
                    parsed = base
                elif selected_value and clarification_type == "metric":
                    base = await self.google_smart_parser.parse(
                        query=user_message,
                        available_accounts=available_accounts,
                        conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                        campaign_map=campaign_map, db=self.db, user_tz=user_tz,
                    )
                    base.metrics = ["performance"] if selected_value == "all" else [selected_value]
                    base.confidence = 0.95
                    base.parse_method = "clarification"
                    parsed = base

            if parsed is None:
                parsed = await self.google_smart_parser.parse(
                    query=user_message,
                    available_accounts=available_accounts,
                    conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                    user_id=user_id,
                    organization_id=organization_id,
                    campaign_map=campaign_map,
                    db=self.db,
                    user_tz=user_tz,
                )

            if conv_context.has_context():
                parsed = self.context_extractor.merge_with_parsed_query(
                    parsed_query=parsed, context=conv_context,
                    query=user_message, available_accounts=available_accounts
                )

            # --- CONVERSATIONAL GATE (before clarification to catch follow-ups) ---
            response_style = detect_response_style(user_message)
            if (is_conversational_query(user_message, parsed, conv_context) or
                    is_general_conversational_followup(user_message, conv_context)):
                logger.info("[stream] Conversational query detected (google) — skipping data fetch")
                conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                yield json.dumps({"type": "data_summary", "data": None})
                async for chunk in self.claude_service.stream_insight(
                    user_message=user_message,
                    system_prompt=conv_prompt,
                    context_data=None,
                    conversation_history=conversation_history,
                    endpoint="/llm/insights/google/smart/stream",
                    user_id=user_id,
                    organization_id=organization_id,
                    request_type="google_insight_conversational_stream",
                ):
                    yield json.dumps({"type": "content", "text": chunk})
                yield json.dumps({"type": "done"})
                return
            # --- END CONVERSATIONAL GATE ---

            # Cross-org pre-check for single-account orgs
            if len(available_accounts) == 1:
                own_name = available_accounts[0]["name"]
                if _query_names_different_facility(user_message, own_name):
                    yield json.dumps({"type": "early_return", "data": {
                        "response": f"Your account only has access to {own_name} data. I'm unable to retrieve data for other organizations.",
                        "needs_clarification": False,
                        "clarification": None,
                        "data_summary": None,
                        "timestamp": datetime.utcnow().isoformat(),
                    }})
                    return

            if parsed.needs_clarification():
                if parsed.ambiguity == "facility" and len(available_accounts) == 1:
                    own_name = available_accounts[0]["name"]
                    if _query_names_different_facility(user_message, own_name):
                        yield json.dumps({"type": "early_return", "data": {
                            "response": f"Your account only has access to {own_name} data. I'm unable to retrieve data for other organizations.",
                            "needs_clarification": False,
                            "clarification": None,
                            "data_summary": None,
                            "timestamp": datetime.utcnow().isoformat(),
                        }})
                        return
                    parsed.ambiguity = None
                    parsed.facilities = [own_name]
                elif parsed.ambiguity == "intent" and any(
                    kw in user_message.lower()
                    for kw in ["customer id", "customer_id", "account id", "organization", "what org", "which org",
                               "what account", "which account", "account name", "my id", "my account"]
                ):
                    parsed.ambiguity = None
                    parsed.intent = "account_info"
                # Fallback: parse errors/timeouts with conversation history → let Claude answer
                elif parsed.ambiguity in ("error", "timeout", "parse_error") and conv_context.last_data_summary:
                    logger.info(f"Parse {parsed.ambiguity} with data history (stream) — falling back to conversational path")
                    response_style = detect_response_style(user_message)
                    conv_prompt = self._build_conversational_system_prompt(conv_context, response_style)
                    yield json.dumps({"type": "data_summary", "data": None})
                    async for chunk in self.claude_service.stream_insight(
                        user_message=user_message,
                        system_prompt=conv_prompt,
                        context_data=None,
                        conversation_history=conversation_history,
                        endpoint="/llm/insights/google/smart/stream",
                        user_id=user_id,
                        organization_id=organization_id,
                        request_type="google_insight_conversational_fallback_stream",
                    ):
                        yield json.dumps({"type": "content", "text": chunk})
                    yield json.dumps({"type": "done"})
                    return
                else:
                    clarification_response_data = self._build_google_clarification_response(parsed, available_accounts)
                    yield json.dumps({"type": "early_return", "data": clarification_response_data})
                    return

            # Resolve campaign IDs
            effective_campaign_ids = list(campaign_ids) if campaign_ids else []
            effective_customer_ids = list(customer_ids) if customer_ids else []
            if parsed.facilities and not effective_campaign_ids:
                for facility in parsed.facilities:
                    result = registry.find_facility(facility, Platform.GOOGLE)
                    if result:
                        facility_mapping, _conf = result
                        effective_campaign_ids.extend(facility_mapping.google_campaign_ids)
                        effective_customer_ids.extend(facility_mapping.google_customer_ids)

            # Follow-up context fallback: re-use previous turn's Google Ads scope when
            # no facilities/IDs resolved from the current query.
            if not effective_campaign_ids and not effective_customer_ids:
                if conv_context.last_campaign_ids:
                    effective_campaign_ids = list(conv_context.last_campaign_ids)
                    logger.info(f"[stream][context] Applied campaign_ids from previous turn: {effective_campaign_ids}")
                if conv_context.last_customer_ids:
                    effective_customer_ids = [int(c) for c in conv_context.last_customer_ids]
                    logger.info(f"[stream][context] Applied customer_ids from previous turn: {effective_customer_ids}")

            if not effective_customer_ids and not effective_campaign_ids:
                org_allowed = self._get_org_allowed_customer_ids(organization_id)
                if org_allowed:
                    effective_customer_ids = [int(c) for c in org_allowed]

            # Date range
            if parsed.date_range:
                start_date_dt, end_date_dt = parsed.date_range.to_dates(user_tz=user_tz)
            else:
                try:
                    end_date_dt = datetime.now(ZoneInfo(user_tz)).date()
                except Exception:
                    end_date_dt = datetime.now(ZoneInfo("America/New_York")).date()
                start_date_dt = end_date_dt - timedelta(days=days)

            # What to include
            should_include_keywords = (
                include_keywords or
                getattr(parsed, 'include_keywords', False) or
                parsed.intent in ["keyword_analysis", "recommendation"] or
                any("keyword" in m for m in parsed.metrics)
            )
            should_include_search_terms = (
                include_search_terms or
                getattr(parsed, 'include_search_terms', False) or
                "search_terms" in parsed.metrics
            )
            should_include_calls = (
                include_calls or
                parsed.intent == "audience_analysis" or
                "calls" in parsed.metrics
            )
            should_include_ad_groups = (
                getattr(parsed, 'include_ad_groups', False) or
                any(m in ("ad_groups", "ad_group") for m in parsed.metrics)
            )
            if not should_include_ad_groups and re.search(r'\bad\s*group', user_message.lower()):
                should_include_ad_groups = True
            metrics_focus = parsed.metrics if parsed.metrics else ['performance']
            if should_include_keywords:
                metrics_focus.append('keywords')
            if should_include_search_terms:
                metrics_focus.append('search_terms')
            if should_include_calls:
                metrics_focus.append('calls')
            if should_include_ad_groups and 'ad_groups' not in metrics_focus:
                metrics_focus.append('ad_groups')
            if re.search(r'\badmit|admissions?\b', user_message.lower()) and not any(
                m in metrics_focus for m in ('admits', 'admit', 'admissions', 'cost_per_admit', 'admission_rate')
            ):
                metrics_focus.append('admits')
            if re.search(r'\bkeywords?\b', user_message.lower()) and 'keywords' not in metrics_focus:
                metrics_focus.append('keywords')

            # SF/CTM/attribution gates (streaming — mirrors non-streaming logic)
            should_include_salesforce = (
                getattr(parsed, 'include_salesforce', False) or
                bool({'salesforce', 'salesforce_leads', 'salesforce_pipeline', 'salesforce_campaigns',
                      'sf_status', 'sf_leads', 'sf_campaigns', 'opportunities', 'win_rate',
                      'revenue', 'forecast', 'deals'} & set(metrics_focus))
            )
            if not should_include_salesforce and re.search(
                r'\b(salesforce|sf leads?|pipeline|opportunities?|win rate|'
                r'deal size|revenue forecast|closed.?won|sf status)\b', user_message.lower()
            ):
                should_include_salesforce = True
            should_include_ctm = (
                getattr(parsed, 'include_ctm', False) or
                bool({'tracking_sources', 'tracking_numbers', 'call_sources'} & set(metrics_focus))
            )
            if not should_include_ctm and re.search(
                r'\b(tracking source|tracking number|ctm|call source|'
                r'first.?call|call attribution)\b', user_message.lower()
            ):
                should_include_ctm = True
            should_include_cross_attribution = (
                getattr(parsed, 'include_cross_attribution', False) or
                bool({'cross_attribution', 'full_funnel', 'gclid_chain', 'ad_to_revenue'} & set(metrics_focus))
            )
            if not should_include_cross_attribution and re.search(
                r'\b(attribution chain|gclid|end.?to.?end|ad.?to.?revenue|'
                r'cross.?system|full funnel attribution)\b', user_message.lower()
            ):
                should_include_cross_attribution = True
            if should_include_salesforce and 'salesforce' not in metrics_focus:
                metrics_focus.append('salesforce')
            if should_include_ctm and 'tracking_sources' not in metrics_focus:
                metrics_focus.append('tracking_sources')
            if should_include_cross_attribution and 'cross_attribution' not in metrics_focus:
                metrics_focus.append('cross_attribution')

            # Fetch data
            comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
                campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                customer_ids=effective_customer_ids if effective_customer_ids else None,
                start_date=start_date_dt,
                end_date=end_date_dt,
                metrics_focus=metrics_focus
            )

            # Build context
            context = {
                **comprehensive_data,
                "account_info": [
                    {"name": acc.get("name"), "customer_id": acc.get("account_id")}
                    for acc in available_accounts
                ],
                "query_understanding": {
                    "original_query": user_message,
                    "parsed_intent": parsed.intent,
                    "facilities_requested": parsed.facilities,
                    "metrics_requested": parsed.metrics,
                    "date_range": {"start": str(start_date_dt), "end": str(end_date_dt)},
                    "is_follow_up": conv_context.turn_count > 0,
                    "parse_confidence": parsed.confidence,
                    "parse_method": parsed.parse_method
                }
            }

            # Wire DataBudget truncation warnings into Claude's context
            _budget = comprehensive_data.get('_data_budget')
            _truncation_warnings = _budget.get_truncation_warnings() if _budget else []
            if _truncation_warnings:
                context['data_truncation_notes'] = _truncation_warnings
                logger.info(f"[DataBudget] {len(_truncation_warnings)} truncation warning(s) injected into stream context")

            # Build system prompt additions
            campaign_perf = comprehensive_data.get("campaign_performance", [])
            smart_system_prompt = MARKETING_ANALYST_SYSTEM_PROMPT
            if not campaign_perf:
                smart_system_prompt += (
                    f"\n\n## ⚠️ NO DATA AVAILABLE FOR THIS DATE RANGE — MANDATORY\n"
                    f"No campaign performance records were found for {start_date_dt} to {end_date_dt}.\n"
                    f"You MUST NOT report $0.00 spend or any zeroed metrics.\n"
                    f"Instead, tell the user that data for this period is not yet available.\n"
                    f"Explain that Google Ads data typically syncs within a few hours after the day ends.\n"
                    f"Suggest they check back later or ask about a confirmed past date range."
                )
            if campaign_perf:
                enabled = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "ENABLED"]
                paused = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "PAUSED"]
                if paused:
                    enabled_list = "\n".join(f"  - {n}" for n in enabled)
                    paused_list = "\n".join(f"  - {n}" for n in paused)
                    smart_system_prompt += f"""

## ⚠️ CAMPAIGN STATUS FOR THIS RESPONSE — MANDATORY:
The data includes {len(campaign_perf)} campaigns total, but their statuses differ:

ENABLED (actively running — count these as "active" or "running"):
{enabled_list}

PAUSED (NOT running — do NOT call these active or running):
{paused_list}

RULE: When asked "what's running" or "what's active", say "{len(enabled)} active campaigns" (ENABLED only).
Do NOT say "{len(campaign_perf)} campaigns" as if all are running.
You MAY mention the {len(paused)} paused campaigns separately as context."""

            # Data freshness
            data_freshness = self._get_google_data_freshness(
                campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                customer_ids=effective_customer_ids if effective_customer_ids else None,
            )
            data_age_hours = data_freshness.get("data_age_hours") or 0

            if data_age_hours >= 720:
                days_old = round(data_age_hours / 24)
                yield json.dumps({"type": "early_return", "data": {
                    "response": (
                        f"⚠️ **Data Too Stale to Answer Reliably**\n\n"
                        f"The Google Ads data for the requested account(s) is **{days_old} days old** "
                        f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}).\n\n"
                        f"Answering this question with {days_old}-day-old data would likely produce "
                        f"misleading recommendations. Please contact support to trigger a data sync "
                        f"before using the AI Analyst for this account."
                    ),
                    "needs_clarification": False,
                    "clarification": None,
                    "data_summary": {"data_freshness": data_freshness, "data_blocked": True},
                    "timestamp": datetime.utcnow().isoformat(),
                }})
                return

            global_freshness_warning = data_freshness.get("freshness_warning")
            if global_freshness_warning:
                days_old = round(data_age_hours / 24)
                smart_system_prompt += (
                    f"\n\n## ⚠️ DATA FRESHNESS WARNING\n"
                    f"IMPORTANT: You MUST start your response with this exact notice:\n"
                    f"\"⚠️ Note: This data is {days_old} days old (last synced: "
                    f"{data_freshness.get('latest_data_date', 'unknown')}). "
                    f"Recommendations reflect the most recent available data but may not "
                    f"represent current performance.\"\nDo not skip or paraphrase this warning.\n"
                )
            per_account = data_freshness.get("per_account", {})
            stale_accounts = [
                (cust_id, info) for cust_id, info in per_account.items()
                if (info.get("data_age_hours") or 0) > 48
            ]
            if stale_accounts:
                stale_lines = "\n".join(
                    f"- Account {cust_id}: last synced {info.get('latest_data_date', 'unknown')} "
                    f"({round((info.get('data_age_hours') or 0) / 24, 1)} days ago)"
                    for cust_id, info in stale_accounts
                )
                smart_system_prompt += (
                    f"\n\n## ⚠️ PER-ACCOUNT DATA STALENESS WARNING\n"
                    f"The following Google Ads accounts have not synced recently. "
                    f"Any metrics you report for these accounts reflect OLD data — "
                    f"you MUST warn the user explicitly:\n{stale_lines}\n"
                    f"Begin your response by naming these accounts and their last sync date "
                    f"so the user knows their data is outdated before reading your analysis.\n"
                )
            context["data_freshness"] = data_freshness

            # SF/CTM/attribution system prompt sections (streaming)
            sf_leads = comprehensive_data.get('salesforce_leads', {})
            sf_opps = comprehensive_data.get('salesforce_opportunities', {})
            sf_pipeline = comprehensive_data.get('salesforce_pipeline', {})
            if sf_leads or sf_opps or sf_pipeline:
                sf_sections = []
                if sf_leads:
                    sf_sections.append(f"leads ({sf_leads.get('total_leads', 0)} total)")
                if sf_opps:
                    sf_sections.append(f"opportunities ({sf_opps.get('total_opportunities', 0)} total)")
                if sf_pipeline:
                    sf_sections.append("pipeline summary")
                smart_system_prompt += (
                    "\n\n## SALESFORCE CRM DATA\n"
                    "The following Salesforce data is available for this organization. "
                    "This is OPERATIONAL CRM data, distinct from the marketing CRM (crm_enhancement).\n"
                    f"Sections included: {', '.join(sf_sections)}\n\n"
                    "**Rules:**\n"
                    "- Pipeline values and win rates come from Salesforce opportunities\n"
                    "- Lead status distribution shows the current SF lead funnel\n"
                    "- When the user asks about 'pipeline', 'deals', or 'revenue forecast', "
                    "use Salesforce data (not Google Ads conversions)\n"
                    "- Do NOT expose PII (emails, phone numbers, full names) from SF records\n"
                    "- Revenue figures are from SF opportunity amounts — these are actual/projected revenue, "
                    "not ad spend\n"
                )
            tracking_sources = comprehensive_data.get('tracking_source_performance', [])
            tracking_numbers = comprehensive_data.get('tracking_number_performance', [])
            first_call = comprehensive_data.get('first_call_analysis', {})
            if tracking_sources or tracking_numbers or first_call:
                ctm_sections = []
                if tracking_sources:
                    ctm_sections.append(f"tracking sources ({len(tracking_sources)} sources)")
                if tracking_numbers:
                    ctm_sections.append(f"tracking numbers ({len(tracking_numbers)} numbers)")
                if first_call and first_call.get('total_calls', 0) > 0:
                    ctm_sections.append("first-call analysis")
                smart_system_prompt += (
                    "\n\n## CALL TRACKING (CTM) DATA\n"
                    "CTM (Call Tracking Metrics) data shows which marketing sources drive phone calls.\n"
                    f"Sections included: {', '.join(ctm_sections)}\n\n"
                    "**Rules:**\n"
                    "- tracking_source = the marketing channel that drove the call\n"
                    "- tracking_number = the phone number the caller dialed\n"
                    "- first_call_rate = percentage of calls from new callers\n"
                    "- These metrics complement Google Ads conversion data\n"
                )
            xattr_data = comprehensive_data.get('google_ads_sf_attribution', [])
            gclid_chain = comprehensive_data.get('gclid_attribution_chain', [])
            funnel_data = comprehensive_data.get('full_funnel_attribution', {})
            if xattr_data or gclid_chain or funnel_data:
                smart_system_prompt += (
                    "\n\n## CROSS-SYSTEM ATTRIBUTION DATA\n"
                    "This data bridges Google Ads spend → CTM calls → CRM leads → Salesforce pipeline.\n\n"
                    "**Rules:**\n"
                    "- google_ads_sf_attribution: per-campaign ad spend matched to SF lead/opportunity counts\n"
                    "- gclid_attribution_chain: individual click-to-lead-to-opportunity chains via gclid\n"
                    "- full_funnel_attribution: end-to-end metrics from ad spend to closed-won revenue\n"
                    "- Attribution is based on gclid matching — not all conversions have gclids\n"
                )

            if parsed.intent == "account_info":
                account_info_ids = effective_customer_ids or [
                    acc.get("account_id", "") for acc in available_accounts if acc.get("account_id")
                ]
                if account_info_ids:
                    smart_system_prompt += (
                        f"\n\n## ACCOUNT INFORMATION\n"
                        f"Google Ads Customer ID(s): {', '.join(str(c) for c in account_info_ids)}\n"
                        f"Organization: {available_accounts[0]['name'] if available_accounts else 'unknown'}\n"
                        f"Answer account-info questions ONLY using the exact Customer ID(s) listed above. "
                        f"Do NOT make up or guess any IDs."
                    )
            smart_system_prompt += (
                f"\n\n## REQUESTED DATE RANGE (MANDATORY)\n"
                f"The user asked about: {start_date_dt} to {end_date_dt} (year {start_date_dt.year}).\n"
                f"You MUST use this exact date range and year in your response header."
            )
            if conv_context.last_data_summary and conv_context.turn_count > 0:
                prev_context = ConversationContextExtractor.format_data_summary_for_prompt(
                    conv_context.last_data_summary
                )
                if prev_context:
                    smart_system_prompt += "\n" + prev_context + "\n"

            # Inject response style hints for all non-conversational streaming queries
            if response_style["length"] == "brief":
                smart_system_prompt += "\n\n## RESPONSE STYLE\nBe concise. Answer in 3-5 sentences or less."
            if response_style["format"] == "bullets":
                smart_system_prompt += "\n\n## RESPONSE STYLE\nRespond using bullet points only. No prose paragraphs."
            if response_style["tone"] == "simple":
                smart_system_prompt += "\n\n## RESPONSE STYLE\nExplain in plain English. Avoid jargon."

            # Pre-build data_summary (before Claude runs — needed for first SSE event)
            _smart_campaigns = comprehensive_data.get("campaign_performance", [])
            _smart_metrics = comprehensive_data.get("summary", {})
            _smart_days = (end_date_dt - start_date_dt).days
            _smart_unique_campaigns = len(set(
                c.get("campaign_id") for c in _smart_campaigns if c.get("campaign_id")
            ))
            data_summary = {
                "time_period_days": _smart_days,
                "date_range": {"start": str(start_date_dt), "end": str(end_date_dt)},
                "campaigns_analyzed": _smart_unique_campaigns,
                "keywords_analyzed": len(comprehensive_data.get("keyword_performance", [])) if should_include_keywords else 0,
                "search_terms_analyzed": len(comprehensive_data.get("search_term_performance", [])) if should_include_search_terms else 0,
                "calls_analyzed": len(comprehensive_data.get("call_data", {}).get("calls", [])) if should_include_calls else 0,
                "data_sources": comprehensive_data.get("data_sources", []),
                "summary_metrics": _smart_metrics,
                "confidence_score": self._calculate_confidence_score(
                    data_points=len(_smart_campaigns),
                    campaigns_analyzed=_smart_unique_campaigns,
                    days=_smart_days,
                    has_cost_data=bool(_smart_metrics.get("total_cost") or _smart_metrics.get("total_spend")),
                    has_conversion_data=bool(_smart_metrics.get("total_conversions") or _smart_metrics.get("total_leads")),
                ),
                "anomaly_detection_available": False,
                "anomaly_detection_warning": "Anomaly detection is not yet available for Google Ads.",
                "context_memory": ConversationContextExtractor.build_data_summary(comprehensive_data),
                "data_freshness": data_freshness,
                "truncation_warnings": _truncation_warnings,
            }

            # Filter to only intent-relevant sections
            _relevant = self._get_relevant_summary_sections(parsed.intent)
            data_summary = self._filter_data_summary(data_summary, _relevant)

            # Yield data_summary first so the frontend can render metadata immediately
            yield json.dumps({"type": "data_summary", "data": data_summary})

            # Stream Claude response
            async for chunk in self.claude_service.stream_insight(
                user_message=user_message,
                system_prompt=smart_system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/google/smart/stream",
                user_id=user_id,
                organization_id=organization_id,
                request_type="google_insight_smart_stream",
                extra_data={"campaign_ids": effective_campaign_ids, "days": _smart_days}
            ):
                yield json.dumps({"type": "content", "text": chunk})

            yield json.dumps({"type": "done"})

        except Exception as e:
            import traceback
            logger.error(f"[stream] Error in stream_google_insight_smart: {e}\n{traceback.format_exc()}")
            yield json.dumps({"type": "error", "message": "Failed to generate insight. Please try again."})

    def _build_conversational_system_prompt(
        self,
        conv_context: "ConversationContext",
        response_style: dict,
    ) -> str:
        """
        Lightweight system prompt for conversational responses.

        Used when the query is a follow-up refinement (e.g. "make that shorter",
        "what does CPA mean?", "give me just the top 3") that can be answered
        from conversation history without fetching new data.
        """
        from app.llm.prompts import MARKETING_ANALYST_SYSTEM_PROMPT
        prompt = MARKETING_ANALYST_SYSTEM_PROMPT

        # Inject the previous turn's data summary so Claude can reference it
        if conv_context.last_data_summary:
            prev_context = ConversationContextExtractor.format_data_summary_for_prompt(
                conv_context.last_data_summary
            )
            if prev_context:
                prompt += "\n" + prev_context + "\n"

        # Apply style hints
        if response_style.get("length") == "brief":
            prompt += "\n\n## RESPONSE STYLE\nBe concise. Answer in 3-5 sentences or less."
        if response_style.get("format") == "bullets":
            prompt += "\n\n## RESPONSE STYLE\nRespond using bullet points only. No prose paragraphs."
        if response_style.get("tone") == "simple":
            prompt += "\n\n## RESPONSE STYLE\nExplain in plain English. Avoid jargon."

        return prompt

    def _generate_google_clarification_question(self, parsed: ParsedQuery) -> str:
        """Generate a clarification question for Google Ads context."""
        questions = {
            "facility": "Which Google Ads account would you like to analyze?",
            "date": "What time period would you like to look at?",
            "metric": "Which metrics are you most interested in?",
            "intent": "What would you like me to help you with?",
            "timeout": "I'm having trouble understanding. Could you try rephrasing?",
            "error": "Something went wrong. Could you try again?",
            "parse_error": "I couldn't understand that. Could you rephrase?",
        }
        return questions.get(parsed.ambiguity, "Could you please clarify your request?")

    def _build_google_clarification_response(
        self,
        parsed: ParsedQuery,
        available_accounts: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Build a clarification request response for Google Ads."""
        clarification = {
            "type": parsed.ambiguity,
            "question": parsed.suggested_clarification or self._generate_google_clarification_question(parsed),
            "options": [],
            "allow_custom": True,
            "partial_understanding": parsed.to_dict()
        }

        # Build options based on ambiguity type
        if parsed.ambiguity == "facility":
            if parsed.suggested_options:
                clarification["options"] = [
                    {"value": opt, "label": opt}
                    for opt in parsed.suggested_options
                ]
            else:
                # Suggest available accounts
                clarification["options"] = [
                    {"value": acc["account_id"], "label": acc["name"]}
                    for acc in available_accounts[:5]  # Limit to 5 options
                ]
            clarification["options"].append({"value": "all", "label": "All accounts"})

        elif parsed.ambiguity == "date":
            clarification["options"] = [
                {"value": "last_7_days", "label": "Last 7 days"},
                {"value": "last_30_days", "label": "Last 30 days"},
                {"value": "last_month", "label": "Last month"},
                {"value": "this_month", "label": "This month"},
            ]

        elif parsed.ambiguity == "metric":
            clarification["options"] = [
                {"value": "all", "label": "All metrics"},
                {"value": "conversions", "label": "Conversions"},
                {"value": "cost", "label": "Cost/Spend"},
                {"value": "cpa", "label": "Cost Per Acquisition (CPA)"},
                {"value": "roas", "label": "Return on Ad Spend (ROAS)"},
            ]

        elif parsed.ambiguity == "intent":
            clarification["options"] = [
                {"value": "performance", "label": "Performance report"},
                {"value": "recommendation", "label": "Recommendations"},
                {"value": "troubleshooting", "label": "Troubleshoot issues"},
                {"value": "comparison", "label": "Compare campaigns"},
            ]

        elif parsed.ambiguity in ["timeout", "error", "parse_error"]:
            # For timeout/error cases, provide retry options
            clarification["options"] = [
                {"value": "retry", "label": "Try again"},
                {"value": "simplify", "label": "I'll simplify my question"},
            ]

        # Defensive guard: if facility ambiguity produced no real account options,
        # don't return an unanswerable dialog — return a clear error instead.
        real_options = [o for o in clarification["options"] if o.get("value") != "all"]
        if parsed.ambiguity == "facility" and not real_options:
            logger.warning("_build_google_clarification_response: facility ambiguity but no account options — returning error")
            return {
                "response": (
                    "No Google Ads accounts are connected to your organization. "
                    "Please connect a Google Ads account in Settings to use the AI Analyst."
                ),
                "needs_clarification": False,
                "error": "no_accounts_connected",
                "data_summary": None,
                "parsed_query": parsed.to_dict(),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }

        return {
            "response": None,
            "needs_clarification": True,
            "clarification": clarification,
            "data_summary": None,
            "parsed_query": parsed.to_dict(),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    async def _fetch_campaign_data(
        self,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30
    ) -> List[Dict[str, Any]]:
        """
        Fetch campaign data from database.

        Args:
            campaign_ids: Optional list of campaign IDs
            days: Number of days of historical data

        Returns:
            List of campaign data dictionaries
        """
        # Import here to avoid circular imports
        from app.models.sqlalchemy_models import CampaignPerformance

        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

            query = self.db.query(CampaignPerformance).filter(
                CampaignPerformance.date >= cutoff_date
            )

            if campaign_ids:
                query = query.filter(CampaignPerformance.campaign_id.in_(campaign_ids))

            campaigns = query.all()

            # Convert to dictionaries
            return [
                {
                    "campaign_id": c.campaign_id,
                    "campaign_name": c.campaign_name,
                    "date": c.date.isoformat() if c.date else None,
                    "impressions": c.impressions,
                    "clicks": c.clicks,
                    "conversions": c.conversions,
                    "cost": float(c.cost_micros) / 1_000_000 if c.cost_micros else 0,
                    "conversion_value": float(c.conversion_value) if c.conversion_value else 0,
                    "ctr": float(c.clicks / c.impressions * 100) if c.impressions > 0 else 0,
                    "cpa": float(c.cost_micros) / 1_000_000 / c.conversions if c.cost_micros and c.conversions else 0,
                    "roas": float(c.conversion_value) / (float(c.cost_micros) / 1_000_000) if c.cost_micros and c.conversion_value else 0
                }
                for c in campaigns
            ]

        except Exception as e:
            logger.error(f"Error fetching campaign data: {str(e)}")
            return []

    async def _fetch_keyword_data(
        self,
        campaign_id: Optional[int] = None,
        keyword_ids: Optional[List[int]] = None,
        days: int = 30,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Fetch keyword data from database.

        Args:
            campaign_id: Optional campaign ID filter
            keyword_ids: Optional specific keyword IDs
            days: Number of days of historical data
            limit: Maximum keywords to return

        Returns:
            List of keyword data dictionaries
        """
        # Import here to avoid circular imports
        from app.models.sqlalchemy_models import KeywordPerformance

        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

            query = self.db.query(KeywordPerformance).filter(
                KeywordPerformance.date >= cutoff_date
            )

            if campaign_id:
                query = query.filter(KeywordPerformance.campaign_id == campaign_id)

            if keyword_ids:
                query = query.filter(KeywordPerformance.keyword_id.in_(keyword_ids))

            keywords = query.limit(limit).all()

            # Convert to dictionaries
            return [
                {
                    "keyword_id": k.keyword_id,
                    "keyword_text": k.keyword_text,
                    "campaign_id": k.campaign_id,
                    "date": k.date.isoformat() if k.date else None,
                    "impressions": k.impressions,
                    "clicks": k.clicks,
                    "conversions": k.conversions,
                    "cost": float(k.cost_micros) / 1_000_000 if k.cost_micros else 0,
                    "quality_score": k.quality_score,
                    "ctr": float(k.clicks / k.impressions * 100) if k.impressions > 0 else 0,
                    "conversion_rate": float(k.conversions / k.clicks * 100) if k.clicks > 0 else 0
                }
                for k in keywords
            ]

        except Exception as e:
            logger.error(f"Error fetching keyword data: {str(e)}")
            return []

    async def _fetch_day_of_week_data(
        self,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30
    ) -> List[Dict[str, Any]]:
        """
        Fetch campaign performance aggregated by day of week.

        Args:
            campaign_ids: Optional list of campaign IDs to filter
            days: Number of days of historical data

        Returns:
            List of day-of-week performance dictionaries
        """
        from app.models.sqlalchemy_models import AdGroupPerformance
        from sqlalchemy import func

        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

            query = self.db.query(
                AdGroupPerformance.day_of_week,
                func.sum(AdGroupPerformance.clicks).label('total_clicks'),
                func.sum(AdGroupPerformance.impressions).label('total_impressions'),
                func.sum(AdGroupPerformance.cost_micros).label('total_cost'),
                func.sum(AdGroupPerformance.conversions).label('total_conversions'),
                func.sum(AdGroupPerformance.conversion_value).label('total_conv_value')
            ).filter(
                AdGroupPerformance.date >= cutoff_date,
                AdGroupPerformance.day_of_week.isnot(None)
            )

            if campaign_ids:
                query = query.filter(AdGroupPerformance.campaign_id.in_(campaign_ids))

            query = query.group_by(AdGroupPerformance.day_of_week)

            results = query.all()

            # Define day order for sorting
            day_order = ['MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY']

            # Convert to dictionaries and calculate metrics
            data = []
            for row in results:
                total_cost = float(row.total_cost or 0) / 1_000_000  # Convert micros to dollars
                total_clicks = int(row.total_clicks or 0)
                total_impressions = int(row.total_impressions or 0)
                total_conversions = float(row.total_conversions or 0)
                total_conv_value = float(row.total_conv_value or 0)

                data.append({
                    "day": row.day_of_week,
                    "clicks": total_clicks,
                    "impressions": total_impressions,
                    "cost": round(total_cost, 2),
                    "conversions": round(total_conversions, 2),
                    "conversion_value": round(total_conv_value, 2),
                    "ctr": round((total_clicks / total_impressions * 100), 2) if total_impressions > 0 else 0,
                    "conversion_rate": round((total_conversions / total_clicks * 100), 2) if total_clicks > 0 else 0,
                    "cpc": round((total_cost / total_clicks), 2) if total_clicks > 0 else 0,
                    "roas": round((total_conv_value / total_cost), 2) if total_cost > 0 else 0
                })

            # Sort by day order
            data.sort(key=lambda x: day_order.index(x['day']) if x['day'] in day_order else 999)

            logger.info(f"Fetched day-of-week data: {len(data)} days with data")
            return data

        except Exception as e:
            logger.error(f"Error fetching day-of-week data: {str(e)}")
            return []
