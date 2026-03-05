"""
Google Ads Insights Mixin

Provides Google Ads insight generation methods for the InsightsGenerator class.
Includes campaign, keyword, search term, smart, and general insights.
"""

import re
from typing import Optional, Dict, Any, List
from datetime import datetime, date as date_type, timedelta
from loguru import logger

from app.llm.prompts import (
    MARKETING_ANALYST_SYSTEM_PROMPT,
    SEARCH_TERM_OPPORTUNITY_ANALYSIS_PROMPT,
)
from app.llm.smart_query_parser import ParsedQuery, DateRange
from app.llm.conversation_context import ConversationContextExtractor, ConversationContext
from app.llm.proven_patterns import fetch_proven_patterns, format_patterns_for_prompt
from app.llm.facility_registry import FacilityRegistry
from app.llm.meta_query_parser import Platform
from app.llm.tracer import llm_tracer, StatusCode, Status
from opentelemetry import context as otel_context, trace as otel_trace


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
                    "timestamp": datetime.utcnow().isoformat(),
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
                "timestamp": datetime.utcnow().isoformat()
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
                    "timestamp": datetime.utcnow().isoformat(),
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
                "timestamp": datetime.utcnow().isoformat()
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

        Uses FacilityMatcher's cached campaign list (from GoogleAdsData) and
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
    ) -> Dict[str, Any]:
        """
        SMART insight generation that automatically parses the query.

        This method:
        1. Parses the user's natural language query
        2. Extracts facility names and matches to campaigns
        3. Extracts date ranges
        4. Fetches relevant data
        5. Generates insights with Claude

        Examples:
        - "Give me Wellnesshaven metric report for oct 17-24"
        - "Show Serenity Lodge performance last week"
        - "Compare Recovery Center vs Healing Haven"

        Args:
            user_message: Natural language query
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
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
            logger.info(f"Smart insight generation for: {user_message}")

            # 1. Get available Google accounts for smart parser context.
            # Per-org registry returns only this org's linked accounts — no cross-tenant leakage.
            registry = FacilityRegistry.get_instance(self.db, organization_id=organization_id)
            available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)
            campaign_map = self._build_campaign_map(registry)
            logger.info(f"[org-scope] Org {organization_id}: {len(available_accounts)} Google accounts visible")

            # 2. Extract conversation context for follow-up queries
            conv_context = self.context_extractor.extract_context(conversation_history)
            # Attach previous turn's data summary for pronoun resolution
            if last_data_summary:
                conv_context.last_data_summary = last_data_summary
                logger.info(f"Previous turn data summary attached ({len(last_data_summary)} keys)")
            if conv_context.has_context():
                logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            # 3. Parse query with Claude-powered smart parser
            with llm_tracer.start_as_current_span("llm.parse_query") as parse_span:
                parse_span.set_attribute("llm.platform", "google")
                parse_span.set_attribute("llm.query_len", len(user_message))
                parsed = await self.google_smart_parser.parse(
                    query=user_message,
                    available_accounts=available_accounts,
                    conversation_context=conv_context.to_dict() if conv_context.has_context() else None,
                    user_id=user_id,
                    organization_id=organization_id,
                    campaign_map=campaign_map,
                    db=self.db,
                )
                parse_span.set_attribute("llm.parse_confidence", float(parsed.confidence))
                parse_span.set_attribute("llm.parse_method", parsed.parse_method or "")
                parse_span.set_attribute("llm.parse_intent", parsed.intent or "")
                parse_span.set_attribute("llm.facilities_count", len(parsed.facilities or []))
            logger.info(f"Smart parser result: confidence={parsed.confidence}, "
                       f"facilities={parsed.facilities}, intent={parsed.intent}, "
                       f"method={parsed.parse_method}")

            # 4. Merge with conversation context for follow-up queries
            if conv_context.has_context():
                parsed = self.context_extractor.merge_with_parsed_query(
                    parsed_query=parsed,
                    context=conv_context,
                    query=user_message,
                    available_accounts=available_accounts
                )
                logger.info(f"After context merge: facilities={parsed.facilities}")

            # 5. Map parsed facilities to campaign IDs and customer IDs
            matched_campaigns = []
            campaign_ids = None
            customer_ids = None

            # ISS-010 FIX: When user explicitly asks for "all campaigns", ensure no campaign filter
            user_wants_all = any(phrase in user_message.lower() for phrase in [
                'all campaigns', 'all campaign', 'every campaign', 'all accounts',
                'all facilities', 'entire account', 'whole account', 'everything'
            ])

            if user_wants_all:
                logger.info("User explicitly wants ALL campaigns - setting campaign_ids=None to fetch all data")
            elif parsed.facilities:
                for facility_name in parsed.facilities:
                    result = registry.find_facility(facility_name, Platform.GOOGLE)
                    if result:
                        facility_mapping, confidence = result
                        for cid in facility_mapping.google_campaign_ids:
                            matched_campaigns.append({
                                'campaign_id': cid,
                                'campaign_name': facility_mapping.canonical_name,
                                'confidence': confidence
                            })
                        if facility_mapping.google_customer_ids:
                            if customer_ids is None:
                                customer_ids = []
                            customer_ids.extend(facility_mapping.google_customer_ids)
                if matched_campaigns:
                    campaign_ids = [c['campaign_id'] for c in matched_campaigns]
                logger.info(f"Matched campaigns: {campaign_ids}, customers: {customer_ids}")

            # Also check account_ids from smart parser
            if parsed.account_ids and not customer_ids:
                customer_ids = list(parsed.account_ids)
                logger.info(f"Account filter from smart parser: {customer_ids}")

            # 6. Calculate date range from parsed query
            if parsed.date_range:
                start_date, end_date = parsed.date_range.to_dates()
            else:
                end_date = datetime.utcnow().date()
                start_date = end_date - timedelta(days=30)
            days = (end_date - start_date).days
            date_description = f"{start_date} to {end_date} ({days} days)"

            # 7. Determine metrics focus from parsed intent
            metrics_focus = parsed.metrics if parsed.metrics else ['performance']

            # Safety net: if query mentions admits/admissions, ensure admit metric is included
            # (LLM parser may extract only one metric for multi-metric queries)
            import re
            query_lower = user_message.lower()
            if re.search(r'\badmit|admissions?\b', query_lower) and not any(
                m in metrics_focus for m in ('admits', 'admit', 'admissions', 'cost_per_admit', 'admission_rate')
            ):
                metrics_focus.append('admits')
                logger.info(f"  Added 'admits' to metrics_focus (detected in query but not parsed)")

            logger.info("=" * 80)
            logger.info("INSIGHTS GENERATOR - Smart Query Context")
            logger.info(f"  User Query: {user_message}")
            logger.info(f"  Parsed Facilities: {parsed.facilities}")
            logger.info(f"  Parsed Intent: {parsed.intent}")
            logger.info(f"  Matched Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs: {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date} ({days} days)")
            logger.info(f"  Metrics Focus: {metrics_focus}")
            logger.info(f"  Parse Confidence: {parsed.confidence}")
            logger.info("=" * 80)

            # 8. Fetch comprehensive data
            with llm_tracer.start_as_current_span("llm.fetch_data") as fetch_span:
                fetch_span.set_attribute("llm.platform", "google")
                fetch_span.set_attribute("llm.date_range_days", days)
                fetch_span.set_attribute("llm.campaign_ids_count",
                                         len(campaign_ids) if campaign_ids else 0)
                fetch_span.set_attribute("llm.customer_ids_count",
                                         len(customer_ids) if customer_ids else 0)
                comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
                    campaign_ids=campaign_ids,
                    customer_ids=customer_ids,
                    start_date=start_date,
                    end_date=end_date,
                    metrics_focus=metrics_focus
                )
                fetch_span.set_attribute("llm.campaigns_fetched",
                                         len(comprehensive_data.get("campaign_performance", [])))
                fetch_span.set_attribute("llm.keywords_fetched",
                                         len(comprehensive_data.get("keyword_performance", [])))

            # 9. Fetch GA4 data if the user's query mentions website/GA4-related terms
            ga4_trigger_terms = {'landing page', 'bounce rate', 'website', 'traffic source',
                                 'session', 'device', 'site search', 'ga4', 'google analytics',
                                 'web analytics', 'page performance', 'mobile vs desktop'}
            query_lower = user_message.lower()
            if any(term in query_lower for term in ga4_trigger_terms):
                try:
                    ga4_start = (
                        datetime.combine(start_date, datetime.min.time())
                        if isinstance(start_date, date_type)
                        else start_date
                    )
                    ga4_end = (
                        datetime.combine(end_date, datetime.min.time())
                        if isinstance(end_date, date_type)
                        else end_date
                    )
                    ga4_data = self.ga4_fetcher.fetch_comprehensive_ga4_data(
                        customer_ids=customer_ids,
                        start_date=ga4_start,
                        end_date=ga4_end,
                    )
                    comprehensive_data.update(ga4_data)
                except Exception as e:
                    logger.warning(f"Could not fetch GA4 data: {e}")

            # 9b. Fetch rep/dialer data if query mentions rep-related terms
            rep_trigger_terms = {'rep ', 'reps ', 'representative', 'follow up time',
                                 'speed to call', 'response time', 'dialer', 'call back time',
                                 'call attempts', 'answer rate', 'transfer rate', 'ring time',
                                 'talk time', 'calls per rep', 'rep performance', 'speed to lead'}
            if any(term in query_lower for term in rep_trigger_terms):
                try:
                    rep_start = (
                        datetime.combine(start_date, datetime.min.time())
                        if isinstance(start_date, date_type)
                        else start_date
                    )
                    rep_end = (
                        datetime.combine(end_date, datetime.min.time())
                        if isinstance(end_date, date_type)
                        else end_date
                    )
                    rep_data = self.rep_data_fetcher.fetch_comprehensive_rep_data(
                        start_date=rep_start,
                        end_date=rep_end,
                    )
                    comprehensive_data.update(rep_data)
                except Exception as e:
                    logger.warning(f"Could not fetch rep data: {e}")

            # 9c. Fetch landing page attribution if query mentions page performance
            lp_trigger_terms = {'landing page', 'which page', 'best page', 'worst page',
                                'page convert', 'page admission', 'page lead',
                                'page performance', 'page attribution'}
            if any(term in query_lower for term in lp_trigger_terms):
                try:
                    lp_start = (
                        datetime.combine(start_date, datetime.min.time())
                        if isinstance(start_date, date_type)
                        else start_date
                    )
                    lp_end = (
                        datetime.combine(end_date, datetime.min.time())
                        if isinstance(end_date, date_type)
                        else end_date
                    )
                    lp_attribution = self.ga4_fetcher.fetch_landing_page_attribution(
                        customer_ids=customer_ids,
                        start_date=lp_start,
                        end_date=lp_end,
                    )
                    if lp_attribution:
                        comprehensive_data["landing_page_attribution"] = lp_attribution
                except Exception as e:
                    logger.warning(f"Could not fetch landing page attribution: {e}")

            # 9d. Fetch insurance-by-campaign if query mentions insurance/coverage terms
            ins_trigger_terms = {'insurance', 'coverage', 'deductible', 'oop',
                                 'insured', 'uninsured', 'eligibility', 'vob',
                                 'payer', 'ben ', 'b.e.n'}
            if any(term in query_lower for term in ins_trigger_terms):
                try:
                    insurance_campaigns = await self.data_fetcher.fetch_insurance_by_campaign(
                        campaign_ids=campaign_ids,
                        start_date=start_date,
                        end_date=end_date,
                    )
                    if insurance_campaigns:
                        comprehensive_data["insurance_by_campaign"] = insurance_campaigns
                except Exception as e:
                    logger.warning(f"Could not fetch insurance by campaign: {e}")

            # 9e. Fetch full funnel if query mentions funnel/pipeline terms
            funnel_trigger_terms = {'funnel', 'full funnel', 'attribution', 'pipeline',
                                    'spend to admit', 'end to end', 'cost per stage',
                                    'cost per admit', 'stages', 'conversion funnel'}
            if any(term in query_lower for term in funnel_trigger_terms):
                try:
                    google_funnel = await self.data_fetcher.fetch_full_funnel(
                        campaign_ids=campaign_ids,
                        start_date=start_date,
                        end_date=end_date,
                    )
                    if google_funnel:
                        comprehensive_data["full_funnel"] = {"google": google_funnel}
                except Exception as e:
                    logger.warning(f"Could not fetch Google funnel: {e}")

            # Log what data was actually fetched
            logger.info("DATA FETCHED:")
            for table_name, table_data in comprehensive_data.items():
                if table_name != 'summary' and table_data:
                    if isinstance(table_data, list):
                        logger.info(f"  - {table_name}: {len(table_data)} records")
                    elif isinstance(table_data, dict):
                        logger.info(f"  - {table_name}: {table_data.get('total_calls', 'N/A')} items")
            logger.info("=" * 80)

            # 10. Extract budget metadata before building context
            data_budget = comprehensive_data.pop('_data_budget', None)
            truncation_warnings = data_budget.get_truncation_warnings() if data_budget else []

            # 10b. Build enriched context (after popping _data_budget)
            context = {
                **comprehensive_data,
                "query_understanding": {
                    "original_query": user_message,
                    "parsed_intent": parsed.intent,
                    "facilities_requested": parsed.facilities,
                    "matched_campaigns": [
                        {
                            "name": c['campaign_name'],
                            "match_confidence": c['confidence']
                        }
                        for c in matched_campaigns
                    ] if matched_campaigns else [],
                    "date_range": date_description,
                    "metrics_focus": metrics_focus,
                    "is_follow_up": conv_context.turn_count > 0,
                    "parse_confidence": parsed.confidence,
                    "parse_method": parsed.parse_method
                }
            }

            if truncation_warnings:
                context["data_truncation_notes"] = truncation_warnings

            # 10c. Inject campaign status summary so Claude uses accurate counts
            campaign_perf = comprehensive_data.get("campaign_performance", [])
            if campaign_perf:
                enabled = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "ENABLED"]
                paused = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") == "PAUSED"]
                removed = [c["campaign_name"] for c in campaign_perf if c.get("campaign_status") not in ("ENABLED", "PAUSED", None)]
                context["campaign_status_summary"] = {
                    "IMPORTANT": "Use these EXACT counts when describing how many campaigns are active/running/paused",
                    "total_campaigns_with_data": len(campaign_perf),
                    "enabled_count": len(enabled),
                    "paused_count": len(paused),
                    "enabled_campaigns": enabled,
                    "paused_campaigns": paused,
                    "removed_campaigns": removed,
                    "note": f"Only the {len(enabled)} ENABLED campaigns are currently running/serving ads. The {len(paused)} PAUSED campaigns are NOT running."
                }

            # 11. Build data_sources list for the prompt
            data_sources = []
            if 'campaign_performance' in comprehensive_data or 'google_ads_data' in comprehensive_data:
                data_sources.append("Campaign Performance (impressions, clicks, conversions, cost, ROAS, impression share metrics)")
            if 'keyword_performance' in comprehensive_data:
                data_sources.append("Keyword Performance (quality scores, bids, CTR)")
            if 'search_term_performance' in comprehensive_data and comprehensive_data['search_term_performance']:
                data_sources.append(f"Search Term Performance ({len(comprehensive_data['search_term_performance'])} unique search terms with clicks, conversions, cost)")
            if 'call_data' in comprehensive_data:
                data_sources.append("Call Tracking (call duration, outcomes, demographics)")
            if 'crm_data' in comprehensive_data:
                crm = comprehensive_data['crm_data']
                if isinstance(crm, dict) and crm.get('insurance'):
                    ins = crm['insurance']
                    data_sources.append(
                        f"CRM Data (leads, VOB verification, admissions) + Insurance Data "
                        f"({ins.get('coverage_rate', 0)}% coverage rate, "
                        f"avg deductible remaining: ${ins.get('avg_deductible_remaining', 'N/A')})"
                    )
                else:
                    data_sources.append("CRM Data (leads, VOB verification, admissions)")
            if 'day_of_week_performance' in comprehensive_data and comprehensive_data['day_of_week_performance']:
                data_sources.append("Day-of-Week Performance (aggregate metrics for each weekday: Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday)")
            if 'change_events' in comprehensive_data and comprehensive_data['change_events']:
                data_sources.append(f"Change History ({len(comprehensive_data['change_events'])} recent changes — who changed what, when, and why)")
            if 'admit_attribution' in comprehensive_data and comprehensive_data['admit_attribution']:
                attr = comprehensive_data['admit_attribution']
                totals = attr.get('totals', {})
                data_sources.append(
                    f"Admission Attribution ({totals.get('admitted', 0)} admits from "
                    f"{totals.get('leads', 0)} leads, overall cost-per-admit: "
                    f"${totals.get('cost_per_admit', 'N/A')})"
                )
            if 'keyword_admit_attribution' in comprehensive_data and comprehensive_data['keyword_admit_attribution']:
                data_sources.append(
                    f"Keyword Admit Attribution ({len(comprehensive_data['keyword_admit_attribution'])} keywords with lead-to-admit data)"
                )
            if 'search_term_admit_attribution' in comprehensive_data and comprehensive_data['search_term_admit_attribution']:
                data_sources.append(
                    f"Search Term Admit Attribution ({len(comprehensive_data['search_term_admit_attribution'])} search terms with lead-to-admit data)"
                )
            if 'call_attribution_chain' in comprehensive_data and comprehensive_data['call_attribution_chain']:
                data_sources.append(
                    f"Call Attribution Chains ({len(comprehensive_data['call_attribution_chain'])} keyword→call→lead→admit chains)"
                )
            if 'geographic_performance' in comprehensive_data and comprehensive_data['geographic_performance']:
                data_sources.append(
                    f"Geographic Performance ({len(comprehensive_data['geographic_performance'])} locations with spend, conversions, and call origin cross-reference)"
                )
            if 'ga4_landing_pages' in comprehensive_data and comprehensive_data['ga4_landing_pages']:
                data_sources.append(
                    f"GA4 Landing Pages ({len(comprehensive_data['ga4_landing_pages'])} pages with bounce rate, session duration, conversions)"
                )
            if 'ga4_traffic_sources' in comprehensive_data and comprehensive_data['ga4_traffic_sources']:
                data_sources.append(
                    f"GA4 Traffic Sources ({len(comprehensive_data['ga4_traffic_sources'])} source/medium combinations)"
                )
            if 'ga4_devices' in comprehensive_data and comprehensive_data['ga4_devices']:
                data_sources.append(
                    f"GA4 Device Performance ({len(comprehensive_data['ga4_devices'])} device categories — mobile vs desktop gaps)"
                )
            if 'ga4_site_search' in comprehensive_data and comprehensive_data['ga4_site_search']:
                data_sources.append(
                    f"GA4 Site Search ({len(comprehensive_data['ga4_site_search'])} on-site search terms — user intent signals)"
                )
            if 'rep_summary' in comprehensive_data and comprehensive_data['rep_summary']:
                rep_info = comprehensive_data['rep_summary']
                data_sources.append(
                    f"Rep Performance ({len(rep_info.get('reps', []))} reps — answer rates, "
                    f"transfer rates, avg talk time)"
                )
            if 'speed_to_call' in comprehensive_data and comprehensive_data['speed_to_call']:
                stc = comprehensive_data['speed_to_call']
                data_sources.append(
                    f"Speed to Call (avg: {stc.get('overall_avg_response_minutes', 'N/A')} min, "
                    f"{stc.get('total_leads_measured', 0)} leads measured)"
                )
            if 'rep_facility_breakdown' in comprehensive_data and comprehensive_data['rep_facility_breakdown']:
                data_sources.append(
                    f"Rep Facility Breakdown ({len(comprehensive_data['rep_facility_breakdown'])} facilities with call/transfer counts)"
                )

            # Determine campaign context for the prompt
            if parsed.facilities:
                campaign_context = ', '.join(parsed.facilities)
            elif matched_campaigns:
                campaign_context = ', '.join([c['campaign_name'] for c in matched_campaigns])
            else:
                campaign_context = 'all campaigns'

            enhanced_prompt = f"""{MARKETING_ANALYST_SYSTEM_PROMPT}

## Current Query Context:
- User asked about: {campaign_context}
- Date range: {date_description}
- Metrics focus: {', '.join(metrics_focus)}

## CRITICAL SCOPE RESTRICTION:
Your response MUST focus ONLY on "{campaign_context}".
- Do NOT mention, compare to, or reference any other campaigns
- Do NOT suggest looking at other campaigns for comparison
- Do NOT provide account-wide recommendations
- If user wants info about other campaigns, they will ask specifically
- All recommendations, metrics, and insights must be for "{campaign_context}" only

## Available Data Sources:
{chr(10).join(f'- {source}' for source in data_sources)}
{chr(10).join(f'⚠️ Note: {w}' for w in truncation_warnings) if truncation_warnings else ''}

## ✅ Impression Share Data IS AVAILABLE:
The campaign_performance records CONTAIN impression share metrics. Each record includes:
- search_impression_share: Decimal value (0.00-1.00) representing Search Network impression share
- search_top_impression_share: Decimal value for top position impression share
- search_absolute_top_impression_share: Decimal value for absolute top (position #1) impression share
- top_impression_percentage: Decimal value for top location percentage
- absolute_top_impression_percentage: Decimal value for absolute top location percentage

IMPORTANT: These are DECIMAL values, not percentages:
- 0.614 = 61.4% impression share
- 0.29 = 29% impression share
- 0.0 = 0% impression share (no data for that day, but this is NORMAL for aggregated data)

When you see search_impression_share field in the data, it MEANS impression share data IS AVAILABLE.
Report it as a percentage by multiplying by 100.

## ✅ DATA STRUCTURE - WHAT IS AVAILABLE:
The data provided includes FULL campaign attribution. DO NOT claim you cannot verify campaign-level data:
- **campaign_performance**: Contains campaign_id, campaign_name, daily/aggregated metrics (impressions, clicks, cost, conversions, etc.)
- **keyword_performance**: Each keyword record includes campaign_id and campaign_name - you CAN break down by campaign
- **call_data**: Contains call records with campaign attribution from call_level_data table
- **Record counts**: The number of records in each data source is shown - use these as verified counts

IMPORTANT: If the data is provided, it IS verified. Do not claim limitations that don't exist. The data comes directly from the database.

## ⚠️ DAY-OF-WEEK DATA INTERPRETATION (CRITICAL):
If day_of_week_performance data is provided, understand that:
- This is **DAY OF WEEK** data (Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday)
- Each record represents **aggregate performance for that specific weekday** across the ENTIRE date range
- The "day" field contains weekday names like "Monday", "Tuesday", etc.
- This is **NOT weekly data** (Week 1, Week 2, Week 3, etc.)
- Example: A record with "day": "Monday" shows the SUM of all Mondays in the date range
- Present this data as "Performance by Day of Week" showing which weekdays perform best
- Use the actual day names (Monday, Tuesday, etc.) in your response, NOT week numbers

## ⚠️ CRITICAL INSTRUCTIONS FOR THIS RESPONSE:
1. You will receive data with EXACT values from the database - USE THESE NUMBERS
2. DO NOT generate, estimate, or calculate any numbers that aren't explicitly provided
3. If you need to reference impressions, clicks, cost, ROAS, etc. - COPY them EXACTLY from the provided data
4. ⚠️ EXCEPTION: If you see search_impression_share, search_top_impression_share, or search_absolute_top_impression_share fields in campaign_performance records, impression share data IS AVAILABLE - report these values as percentages
5. Every number in your response must be traceable to the provided data
6. For impression share queries: Check EVERY campaign_performance record for search_impression_share field - if present, report it
7. DO NOT claim you "cannot verify" data that is explicitly provided in the context

## Response Format:
Use data from ALL available sources to give a comprehensive answer. Include:
1. Campaign performance metrics (use EXACT values from KEY METRICS section)
2. Call tracking insights if available (call volume, duration, outcomes)
3. Lead/CRM data if available (leads generated, admission rates, VOB rates)
4. Keyword insights if requested (quality scores, top performers)
5. **Search term insights if requested** (actual user queries, wasteful terms, opportunities)
6. Actionable recommendations based on the data

## ⚠️ SEARCH TERM ANALYSIS INSTRUCTIONS (when search_term_performance data is provided):
If the user asks about "search terms", you MUST analyze the search_term_performance data and include:
1. **Total unique search terms** and aggregate metrics (total clicks, cost, conversions)
2. **Top performing search terms** - terms with conversions, sorted by cost
3. **Wasteful search terms** - terms with clicks but ZERO conversions (potential negative keywords)
4. **Search term categories** - group by intent (branded, competitor, informational, location-based)
5. **Recommendations**:
   - Which search terms to add as negative keywords (0 conversions, high cost)
   - Which search terms to promote to keywords (high conversions)
   - Budget reallocation suggestions

Connect data across sources (e.g., "Campaign X generated Y leads with Z% admission rate") using ONLY the provided numbers.

## CHANGE HISTORY ANALYSIS INSTRUCTIONS (when change_events data is provided):
If the user asks about changes, modifications, or what happened to campaigns, analyze the change_events data:
1. **Timeline of changes** — List changes chronologically with dates, who made them, and what was changed
2. **Change types** — Group by resource type (CAMPAIGN, AD_GROUP, AD, KEYWORD, ASSET, etc.)
3. **Operations** — Summarize CREATE vs UPDATE vs REMOVE operations
4. **Who made changes** — Break down by user_email
5. **Impact context** — If campaign performance data is also available, note whether performance shifted around change dates
6. **Changed fields** — When changed_fields data is available, describe what specifically was modified (e.g., budget amount, bid strategy, keyword status)
Present changes in a clear markdown table when possible with columns: Date, Who, Resource Type, Operation, Campaign, Details.
"""

            # 11b. Inject previous turn data context for follow-up queries
            if conv_context.last_data_summary and conv_context.turn_count > 0:
                prev_context = ConversationContextExtractor.format_data_summary_for_prompt(
                    conv_context.last_data_summary
                )
                if prev_context:
                    enhanced_prompt += "\n" + prev_context + "\n"
                    logger.info("Injected previous turn data context for follow-up")

            # 12. Inject proven patterns from ML feedback loop
            try:
                patterns = fetch_proven_patterns(self.db, organization_id=organization_id, limit=10)
                patterns_section = format_patterns_for_prompt(patterns)
                if patterns_section:
                    enhanced_prompt += patterns_section
                    logger.info(f"Injected {len(patterns)} proven patterns into Google Ads prompt")
            except Exception as e:
                logger.warning(f"Could not inject proven patterns: {e}")

            # 13. Check data freshness BEFORE calling Claude so the warning can be injected
            data_freshness = self._get_google_data_freshness(
                campaign_ids=campaign_ids,
                customer_ids=customer_ids,
            )
            freshness_warning = data_freshness.get("freshness_warning")
            data_age_hours = data_freshness.get("data_age_hours") or 0

            # Hard block: data older than 30 days — return without calling Claude
            if data_age_hours >= 720:
                days_old = round(data_age_hours / 24)
                stale_response = (
                    f"⚠️ **Data Too Stale to Answer Reliably**\n\n"
                    f"The Google Ads data for the requested account(s) is **{days_old} days old** "
                    f"(last synced: {data_freshness.get('latest_data_date', 'unknown')}).\n\n"
                    f"Answering this question with {days_old}-day-old data would likely produce "
                    f"misleading recommendations. Please contact support to trigger a data sync "
                    f"before using the AI Analyst for this account."
                )
                return {
                    "response": stale_response,
                    "data_summary": {
                        "facilities_requested": parsed.facilities,
                        "matched_campaigns": matched_campaigns,
                        "date_range": date_description,
                        "data_freshness": data_freshness,
                        "data_blocked": True,
                        "block_reason": f"Data is {days_old} days old (threshold: 30 days)",
                    },
                    "timestamp": datetime.utcnow().isoformat(),
                }

            # Soft warning: data 7–30 days old — inject into prompt so Claude leads with it
            if freshness_warning:
                days_old = round(data_age_hours / 24)
                enhanced_prompt += (
                    f"\n\n## ⚠️ DATA FRESHNESS WARNING\n"
                    f"IMPORTANT: You MUST start your response with this exact notice:\n"
                    f"\"⚠️ Note: This data is {days_old} days old (last synced: "
                    f"{data_freshness.get('latest_data_date', 'unknown')}). "
                    f"Recommendations reflect the most recent available data but may not "
                    f"represent current performance.\"\n"
                    f"Do not skip or paraphrase this warning.\n"
                )

            # Per-account staleness check — fires even when the global is fresh.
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
                enhanced_prompt += (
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

            # 13b. Always anchor the date range so Claude never hallucinates a wrong year
            enhanced_prompt += (
                f"\n\n## REQUESTED DATE RANGE (MANDATORY)\n"
                f"The user asked about: {start_date} to {end_date} (year {start_date.year}).\n"
                f"You MUST use this exact date range and year in your response header."
            )

            # 13c. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/smart",
                user_id=user_id,
                organization_id=organization_id,
                request_type="google_insight_smart",
                extra_data={"campaign_ids": campaign_ids, "days": days}
            )

            # 14. Build comprehensive data summary
            data_summary = {
                "facilities_requested": parsed.facilities,
                "matched_campaigns": matched_campaigns,
                "date_range": date_description,
                "start_date": str(start_date),
                "end_date": str(end_date),
                "days_analyzed": days,
                "metrics_included": metrics_focus,
                "data_sources_used": data_sources,
                "data_freshness": data_freshness,
            }

            # Add summary metrics from comprehensive data
            if 'summary' in comprehensive_data:
                data_summary['metrics'] = comprehensive_data['summary']

            # Add counts
            if 'campaign_performance' in comprehensive_data:
                data_summary['campaigns_analyzed'] = len(comprehensive_data['campaign_performance'])
            elif 'google_ads_data' in comprehensive_data:
                data_summary['campaigns_analyzed'] = len(comprehensive_data['google_ads_data'])
            if 'call_data' in comprehensive_data:
                data_summary['total_calls'] = comprehensive_data['call_data'].get('total_calls', 0)
            if 'crm_data' in comprehensive_data:
                data_summary['total_leads'] = comprehensive_data['crm_data'].get('total_leads', 0)
            if 'keyword_performance' in comprehensive_data:
                data_summary['keywords_analyzed'] = len(comprehensive_data['keyword_performance'])

            # 15. Build compact data summary for multi-turn memory (Task 3.3)
            context_memory = ConversationContextExtractor.build_data_summary(comprehensive_data)
            data_summary['context_memory'] = context_memory
            data_summary['anomaly_detection_available'] = False
            data_summary['anomaly_detection_warning'] = "Anomaly detection is not yet available for Google Ads."

            # 16. Confidence score based on available data
            _campaign_list = comprehensive_data.get('campaign_performance') or comprehensive_data.get('google_ads_data') or []
            _metrics = comprehensive_data.get('summary', {})
            # campaign_performance is daily rows — compute unique campaign count
            _unique_campaigns = len(set(
                c.get('campaign_id') for c in _campaign_list if c.get('campaign_id')
            ))
            data_summary['campaigns_analyzed'] = _unique_campaigns
            data_summary['confidence_score'] = self._calculate_confidence_score(
                data_points=len(_campaign_list),
                campaigns_analyzed=_unique_campaigns,
                days=days,
                has_cost_data=bool(_metrics.get('total_cost') or _metrics.get('total_spend')),
                has_conversion_data=bool(_metrics.get('total_conversions') or _metrics.get('total_leads')),
            )

            return {
                "response": response,
                "data_summary": data_summary,
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            if _req_span:
                _req_span.record_exception(e)
                _req_span.set_status(Status(StatusCode.ERROR, str(e)))
            logger.error(f"Error generating smart insight: {str(e)}")
            raise
        finally:
            if _req_span:
                if _req_token:
                    otel_context.detach(_req_token)
                _req_span.end()

    async def generate_search_term_insight(
        self,
        user_message: str,
        campaign_ids: Optional[List[int]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None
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
            end_date = datetime.utcnow().date()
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
                "timestamp": datetime.utcnow().isoformat()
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
                "timestamp": datetime.utcnow().isoformat()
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
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating general insight: {str(e)}")
            raise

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
        organization_id: Optional[str] = None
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

            # 6. Check if clarification is needed (includes timeout/error cases)
            if parsed.needs_clarification():
                # Auto-resolve facility ambiguity when org has exactly one account
                if parsed.ambiguity == "facility" and len(available_accounts) == 1:
                    parsed.ambiguity = None
                    parsed.facilities = [available_accounts[0]["name"]]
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

            # 8. Calculate date range from parsed query
            if parsed.date_range:
                start_date_dt, end_date_dt = parsed.date_range.to_dates()
            else:
                end_date_dt = datetime.utcnow().date()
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

            # 10. Determine metrics focus
            metrics_focus = parsed.metrics if parsed.metrics else ['performance']
            if should_include_keywords:
                metrics_focus.append('keywords')
            if should_include_search_terms:
                metrics_focus.append('search_terms')
            if should_include_calls:
                metrics_focus.append('calls')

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

            # 12. Build context for Claude
            context = {
                **comprehensive_data,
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
                "data_freshness": data_freshness,
            }

            return {
                "response": response,
                "needs_clarification": False,
                "clarification": None,
                "data_summary": data_summary,
                "parsed_query": parsed.to_dict(),
                "timestamp": datetime.utcnow().isoformat()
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

    def _build_google_clarification_response(
        self,
        parsed: ParsedQuery,
        available_accounts: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Build a clarification request response for Google Ads."""
        clarification = {
            "type": parsed.ambiguity,
            "question": parsed.suggested_clarification or self._generate_clarification_question(parsed),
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
            clarification["options"].append({"value": "all", "label": "All campaigns"})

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
                "timestamp": datetime.utcnow().isoformat()
            }

        return {
            "response": None,
            "needs_clarification": True,
            "clarification": clarification,
            "data_summary": None,
            "parsed_query": parsed.to_dict(),
            "timestamp": datetime.utcnow().isoformat()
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
            cutoff_date = datetime.utcnow() - timedelta(days=days)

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
            cutoff_date = datetime.utcnow() - timedelta(days=days)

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
            cutoff_date = datetime.utcnow() - timedelta(days=days)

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
