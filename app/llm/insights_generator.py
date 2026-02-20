"""
Insights Generator

Combines Claude AI with marketing data to generate actionable insights.
"""

from typing import Optional, Dict, Any, List
import json
from loguru import logger
from sqlalchemy.orm import Session
from datetime import date as date_type, datetime, timedelta

from app.llm.llm_service import ClaudeService
from app.llm.prompts import (
    MARKETING_ANALYST_SYSTEM_PROMPT,
    SEARCH_TERM_OPPORTUNITY_ANALYSIS_PROMPT,
    META_ANALYST_SYSTEM_PROMPT,
    CROSS_PLATFORM_SYSTEM_PROMPT,
    build_context_prompt
)
from app.llm.facility_matcher import FacilityMatcher
from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.meta_query_parser import MetaQueryParser, Platform
from app.llm.meta_data_fetcher import MetaDataFetcher
from app.llm.smart_query_parser import SmartQueryParser, ParsedQuery, DateRange
from app.llm.conversation_context import ConversationContextExtractor, ConversationContext
from app.llm.proven_patterns import fetch_proven_patterns, format_patterns_for_prompt
from app.llm.ga4_fetcher import GA4DataFetcher
from app.llm.rep_data_fetcher import RepDataFetcher
from app.llm.budget_optimizer import CrossPlatformBudgetOptimizer
from app.llm.facility_registry import FacilityRegistry


def _fetch_recent_anomalies(
    db: Session,
    account_ids: Optional[List[str]] = None,
    days_back: int = 7,
) -> Optional[Dict[str, Any]]:
    """
    Fetch recent anomaly detection results for Meta Ads accounts.

    Returns a compact summary suitable for injection into Claude's context,
    or None if anomaly detection is unavailable or finds nothing.
    """
    try:
        from app.ml.meta_anomaly_detection import MetaAnomalyDetector, MetaAnomalyAnalyzer

        detector = MetaAnomalyDetector()
        try:
            detector.load()
        except FileNotFoundError:
            logger.debug("No trained anomaly model found — skipping anomaly check")
            return None

        analyzer = MetaAnomalyAnalyzer(db, detector)

        all_anomalies = []
        for account_id in (account_ids or []):
            try:
                result = analyzer.analyze_account_anomalies(
                    account_id=account_id,
                    lookback_days=days_back,
                )
                if result.get("status") == "success":
                    summary = result.get("summary", {})
                    if summary.get("anomaly_days", 0) > 0:
                        # Include only the most important anomalies
                        recent = result.get("recent_anomalies", [])[:3]
                        all_anomalies.append({
                            "account_id": account_id,
                            "anomaly_days": summary["anomaly_days"],
                            "total_days": summary["total_days_analyzed"],
                            "critical_count": summary.get("critical_anomalies", 0),
                            "high_count": summary.get("high_anomalies", 0),
                            "recent": [
                                {
                                    "date": a.get("date"),
                                    "severity": a.get("severity"),
                                    "metrics": [
                                        f"{m['metric']}: {m['direction']} ({m['z_score']:.1f} std devs)"
                                        for m in a.get("anomalous_metrics", [])[:3]
                                    ],
                                }
                                for a in recent
                            ],
                            "today_status": result.get("today_status", {}),
                        })
            except Exception as e:
                logger.warning(f"Anomaly check failed for account {account_id}: {e}")

        if not all_anomalies:
            return None

        return {"anomalies": all_anomalies}

    except ImportError:
        logger.debug("Meta anomaly detection not available")
        return None
    except Exception as e:
        logger.warning(f"Anomaly detection error: {e}")
        return None


def _format_anomalies_for_prompt(anomaly_data: Dict[str, Any]) -> str:
    """Format detected anomalies into a prompt section for Claude."""
    if not anomaly_data or not anomaly_data.get("anomalies"):
        return ""

    parts = ["\n## Detected Anomalies (Last 7 Days)"]
    parts.append("The anomaly detection system (Isolation Forest) flagged the following:\n")

    for acct in anomaly_data["anomalies"]:
        parts.append(f"**Account {acct['account_id']}:** "
                     f"{acct['anomaly_days']}/{acct['total_days']} anomalous days "
                     f"({acct['critical_count']} critical, {acct['high_count']} high)")

        for a in acct.get("recent", []):
            metrics_str = ", ".join(a.get("metrics", []))
            parts.append(f"  - {a['date']} [{a['severity']}]: {metrics_str}")

        today = acct.get("today_status", {})
        if today.get("is_anomaly"):
            parts.append(f"  - **TODAY is anomalous** ({today.get('severity', 'unknown')} severity)")

    parts.append("")
    parts.append("If relevant to the user's question, mention these anomalies and their potential impact.")
    parts.append("Do NOT repeat anomaly information that was already discussed in previous turns.\n")

    return "\n".join(parts)


class InsightsGenerator:
    """
    Generates marketing insights by combining Claude AI with campaign data.

    This class orchestrates the flow:
    1. Fetch relevant data from database
    2. Format data for Claude
    3. Generate insights using Claude
    4. Return formatted response
    """

    def __init__(self, db: Session):
        """
        Initialize the insights generator.

        Args:
            db: SQLAlchemy database session
        """
        self.db = db
        self.claude_service = ClaudeService()
        self.facility_matcher = FacilityMatcher(db)
        self.data_fetcher = EnhancedDataFetcher(db)
        # Meta Ads integration
        self.meta_query_parser = MetaQueryParser()
        self.meta_data_fetcher = MetaDataFetcher(db)
        # Smart parsing with Claude (for 95%+ accuracy) - cached per platform
        self.smart_parser = SmartQueryParser(platform="meta")  # Default for Meta
        self.google_smart_parser = SmartQueryParser(platform="google")  # For Google Ads
        self.context_extractor = ConversationContextExtractor()
        # GA4 website analytics
        self.ga4_fetcher = GA4DataFetcher(db)
        # Rep/dialer performance analytics
        self.rep_data_fetcher = RepDataFetcher(db)
        # Cross-platform budget optimizer
        self.budget_optimizer = CrossPlatformBudgetOptimizer()
        # Facility registry for facility name extraction from text
        self._registry = FacilityRegistry.get_instance(db)
        logger.info("InsightsGenerator initialized with smart parser and conversation context support")

    async def generate_campaign_insight(
        self,
        user_message: str,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None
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

            # Build context for Claude
            context = {
                "campaigns": campaign_data,
                "metrics": self._calculate_aggregate_metrics(campaign_data)
            }

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=MARKETING_ANALYST_SYSTEM_PROMPT,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/campaign",
                user_id=user_id,
                request_type="campaign_insight",
                extra_data={"campaign_ids": campaign_ids, "days": days}
            )

            return {
                "response": response,
                "data_summary": {
                    "campaigns_analyzed": len(campaign_data) if campaign_data else 0,
                    "time_period_days": days,
                    "data_points": len(campaign_data) if campaign_data else 0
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
        user_id: Optional[int] = None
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

            # Build context for Claude
            context = {
                "keywords": keyword_data,
                "summary": self._summarize_keyword_performance(keyword_data)
            }

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=MARKETING_ANALYST_SYSTEM_PROMPT,
                context_data=context,
                endpoint="/llm/insights/keywords",
                user_id=user_id,
                request_type="keyword_insight",
                extra_data={"campaign_id": campaign_id, "days": days}
            )

            return {
                "response": response,
                "data_summary": {
                    "keywords_analyzed": len(keyword_data) if keyword_data else 0,
                    "time_period_days": days,
                    "campaign_id": campaign_id
                },
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating keyword insight: {str(e)}")
            raise

    async def generate_smart_insight(
        self,
        user_message: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None,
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
        try:
            logger.info(f"Smart insight generation for: {user_message}")

            # 1. Get available Google accounts for smart parser context
            registry = FacilityRegistry.get_instance(self.db)
            available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)

            # 2. Extract conversation context for follow-up queries
            conv_context = self.context_extractor.extract_context(conversation_history)
            # Attach previous turn's data summary for pronoun resolution
            if last_data_summary:
                conv_context.last_data_summary = last_data_summary
                logger.info(f"Previous turn data summary attached ({len(last_data_summary)} keys)")
            if conv_context.has_context():
                logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            # 3. Parse query with Claude-powered smart parser
            parsed = await self.google_smart_parser.parse(
                query=user_message,
                available_accounts=available_accounts,
                conversation_context=conv_context.to_dict() if conv_context.has_context() else None
            )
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
            comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
                campaign_ids=campaign_ids,
                customer_ids=customer_ids,
                start_date=start_date,
                end_date=end_date,
                metrics_focus=metrics_focus
            )

            # 9. Fetch GA4 data if the user's query mentions website/GA4-related terms
            ga4_trigger_terms = {'landing page', 'bounce rate', 'website', 'traffic source',
                                 'session', 'device', 'site search', 'ga4', 'google analytics',
                                 'web analytics', 'page performance', 'mobile vs desktop'}
            query_lower = user_message.lower()
            if any(term in query_lower for term in ga4_trigger_terms):
                try:
                    ga4_start = (
                        datetime.combine(start_date, datetime.min.time())
                        if type(start_date) is date_type
                        else start_date
                    )
                    ga4_end = (
                        datetime.combine(end_date, datetime.min.time())
                        if type(end_date) is date_type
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
                        if type(start_date) is date_type
                        else start_date
                    )
                    rep_end = (
                        datetime.combine(end_date, datetime.min.time())
                        if type(end_date) is date_type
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
                        if type(start_date) is date_type
                        else start_date
                    )
                    lp_end = (
                        datetime.combine(end_date, datetime.min.time())
                        if type(end_date) is date_type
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
                patterns = fetch_proven_patterns(self.db, limit=10)
                patterns_section = format_patterns_for_prompt(patterns)
                if patterns_section:
                    enhanced_prompt += patterns_section
                    logger.info(f"Injected {len(patterns)} proven patterns into Google Ads prompt")
            except Exception as e:
                logger.warning(f"Could not inject proven patterns: {e}")

            # 13. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/smart",
                user_id=user_id,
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

            return {
                "response": response,
                "data_summary": data_summary,
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating smart insight: {str(e)}")
            raise

    async def generate_search_term_insight(
        self,
        user_message: str,
        campaign_ids: Optional[List[int]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None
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
                    optimizer = SearchTermKeywordOptimizer(
                        self.db, lookback_days=30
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
                patterns = fetch_proven_patterns(self.db, limit=10)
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
        user_id: Optional[int] = None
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
                request_type="general_insight",
                extra_data={"days": days}
            )

            return {
                "response": response,
                "data_summary": {
                    "time_period_days": days,
                    "total_campaigns": len(campaign_data) if campaign_data else 0
                },
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating general insight: {str(e)}")
            raise

    async def generate_meta_insight(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Generate AI insights for Meta (Facebook/Instagram) Ads data.

        Args:
            user_message: User's question about Meta Ads
            account_ids: Optional list of Meta ad account IDs
            campaign_ids: Optional list of Meta campaign IDs
            days: Number of days of historical data (default 30)
            include_creatives: Whether to include creative content analysis
            compare_with_google: Whether to compare with Google Ads data
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with insight response and metadata
        """
        try:
            logger.info(f"Generating Meta insight: accounts={account_ids}, campaigns={campaign_ids}, "
                       f"days={days}, include_creatives={include_creatives}, compare_google={compare_with_google}")

            # 1. Parse the query to extract context
            facility_names = self._registry.find_facilities_in_text(user_message)
            meta_context = self.meta_query_parser.extract_meta_context(user_message)

            logger.info(f"Query parsed: platform={meta_context.platform}, "
                       f"demographics={meta_context.demographic_breakdown_requested}, "
                       f"creatives={meta_context.creative_analysis_requested}")

            # 2. If no account IDs provided, try to match from facilities in query
            if not account_ids and facility_names:
                matched = self.facility_matcher.match_meta_accounts(facility_names)
                account_ids = [m["account_id"] for m in matched]
                logger.info(f"Matched Meta accounts from facilities: {account_ids}")

            # 3. Calculate date range
            end_date = datetime.utcnow()
            start_date = end_date - timedelta(days=days)

            # 4. Fetch Meta data
            meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                account_ids=account_ids,
                campaign_ids=campaign_ids,
                start_date=start_date,
                end_date=end_date,
                include_demographics=meta_context.demographic_breakdown_requested,
                include_creatives=include_creatives or meta_context.creative_analysis_requested
            )

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads, "
                       f"{len(meta_data.get('demographics', []))} demographic rows")

            # 5. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or meta_context.platform == Platform.BOTH:
                google_campaigns = self.facility_matcher.match_facilities(facility_names)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )
                    logger.info(f"Google data fetched for comparison: {len(google_campaigns)} campaigns")

            # 6. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "facilities_requested": facility_names,
                    "platform": meta_context.platform.value,
                    "demographics_requested": meta_context.demographic_breakdown_requested,
                    "creative_analysis_requested": meta_context.creative_analysis_requested
                }
            }

            if google_data:
                context["google_data"] = google_data

            # 7. Select appropriate system prompt
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
                logger.info("Using cross-platform system prompt")
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT
                logger.info("Using Meta analyst system prompt")

            # 8. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights",
                user_id=user_id,
                request_type="meta_insight",
                extra_data={"account_ids": account_ids, "days": days}
            )

            # 9. Build response summary
            data_summary = {
                "time_period_days": days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(meta_data.get("campaigns", [])),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "data_sources": meta_data.get("data_sources", []),
                "summary_metrics": meta_data.get("summary", {})
            }

            return {
                "response": response,
                "data_summary": data_summary,
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating Meta insight: {str(e)}")
            raise

    async def stream_meta_insight(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None
    ):
        """
        Stream AI insights for Meta (Facebook/Instagram) Ads data.

        Uses Server-Sent Events (SSE) format to stream response chunks in real-time.

        SSE Event Types:
        - data_summary: Initial data summary (JSON)
        - content: Streaming text chunks from Claude
        - done: Completion signal

        Args:
            user_message: User's question about Meta Ads
            account_ids: Optional list of Meta ad account IDs
            campaign_ids: Optional list of Meta campaign IDs
            days: Number of days of historical data (default 30)
            include_creatives: Whether to include creative content analysis
            compare_with_google: Whether to compare with Google Ads data
            conversation_history: Previous conversation for context

        Yields:
            SSE-formatted strings (event: type\\ndata: content\\n\\n)
        """
        try:
            logger.info(f"Streaming Meta insight: accounts={account_ids}, campaigns={campaign_ids}, "
                       f"days={days}, include_creatives={include_creatives}, compare_google={compare_with_google}")

            # 1. Extract facility names from query text using registry
            facility_names = self._registry.find_facilities_in_text(user_message)
            meta_context = self.meta_query_parser.extract_meta_context(user_message)

            # 2. If no account IDs provided, try to match from facilities in query
            if not account_ids and facility_names:
                matched = self.facility_matcher.match_meta_accounts(facility_names)
                account_ids = [m["account_id"] for m in matched]
                logger.info(f"Matched Meta accounts from facilities: {account_ids}")

            # 3. Calculate date range
            end_date = datetime.utcnow()
            start_date = end_date - timedelta(days=days)

            # 4. Fetch Meta data
            meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                account_ids=account_ids,
                campaign_ids=campaign_ids,
                start_date=start_date,
                end_date=end_date,
                include_demographics=meta_context.demographic_breakdown_requested,
                include_creatives=include_creatives or meta_context.creative_analysis_requested
            )

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads")

            # 5. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or meta_context.platform == Platform.BOTH:
                google_campaigns = self.facility_matcher.match_facilities(facility_names)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )
                    logger.info(f"Google data fetched for comparison: {len(google_campaigns)} campaigns")

            # 6. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "facilities_requested": facility_names,
                    "platform": meta_context.platform.value,
                    "demographics_requested": meta_context.demographic_breakdown_requested,
                    "creative_analysis_requested": meta_context.creative_analysis_requested
                }
            }

            if google_data:
                context["google_data"] = google_data

            # 7. Select appropriate system prompt
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT

            # 8. Build data summary and yield it first
            data_summary = {
                "time_period_days": days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(meta_data.get("campaigns", [])),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "summary_metrics": meta_data.get("summary", {}),
                "timestamp": datetime.utcnow().isoformat()
            }

            # Yield data summary as first SSE event
            yield f"event: data_summary\ndata: {json.dumps(data_summary)}\n\n"

            # 9. Stream insight using Claude
            logger.info("Starting Claude streaming response")
            async for chunk in self.claude_service.stream_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights/stream",
                user_id=user_id,
                request_type="meta_insight_stream",
                extra_data={"account_ids": account_ids, "days": days}
            ):
                # Yield each text chunk as SSE content event
                yield f"event: content\ndata: {json.dumps({'text': chunk})}\n\n"

            # 10. Yield completion signal
            yield f"event: done\ndata: {json.dumps({'status': 'complete'})}\n\n"
            logger.info("Streaming Meta insight completed")

        except Exception as e:
            logger.error(f"Error streaming Meta insight: {str(e)}")
            # Yield error event
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
            raise

    async def generate_meta_insight_smart(
        self,
        user_message: str,
        account_ids: Optional[List[str]] = None,
        campaign_ids: Optional[List[str]] = None,
        days: int = 30,
        include_creatives: bool = False,
        include_demographics: bool = False,
        compare_with_google: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        clarification_response: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Generate AI insights for Meta Ads with smart parsing and clarification support.

        This is the enhanced version that uses Claude for query parsing,
        supports follow-up queries with conversation context, and can request
        clarification when the query is ambiguous.

        Args:
            user_message: User's question about Meta Ads
            account_ids: Optional list of Meta ad account IDs
            campaign_ids: Optional list of Meta campaign IDs
            days: Number of days of historical data (default 30)
            include_creatives: Whether to include creative content analysis
            include_demographics: Whether to include demographic breakdown
            compare_with_google: Whether to compare with Google Ads data
            conversation_history: Previous conversation for context
            clarification_response: User's response to a clarification request

        Returns:
            Dictionary with insight response, clarification request, or error
        """
        try:
            logger.info(f"Smart Meta insight: query='{user_message[:50]}...'")

            # 1. Get available Meta accounts for parsing context
            available_accounts = self.facility_matcher.get_all_meta_accounts()
            logger.info(f"Available accounts for parsing: {len(available_accounts)}")

            # 2. Extract conversation context for follow-up queries
            conv_context = self.context_extractor.extract_context(conversation_history)
            if conv_context.has_context():
                logger.info(f"Conversation context: {self.context_extractor.get_context_summary(conv_context)}")

            # 3. Handle clarification response if provided
            if clarification_response:
                logger.info(f"Processing clarification response: {clarification_response}")
                # Merge clarification into the query context
                # (The frontend would have collected the user's choice)

            # 4. Parse query with Claude-powered smart parser
            parsed = await self.smart_parser.parse(
                query=user_message,
                available_accounts=available_accounts,
                conversation_context=conv_context.to_dict() if conv_context.has_context() else None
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

            # 6. Check if clarification is needed
            if parsed.needs_clarification():
                logger.info(f"Query needs clarification: {parsed.ambiguity}")
                return self._build_clarification_response(parsed, available_accounts)

            # 6.5 Handle SEARCH intent - search across all accounts without asking for facility
            if parsed.intent == "search" and parsed.search_term:
                logger.info(f"Handling search query: type={parsed.search_type}, term='{parsed.search_term}'")
                return await self._handle_search_query(
                    parsed_query=parsed,
                    account_ids=account_ids,  # Optional filter
                    user_message=user_message
                )

            # 7. Use parsed account IDs or fall back to provided ones
            effective_account_ids = parsed.account_ids if parsed.account_ids else account_ids

            # If still no accounts but we have facilities, try to match
            if not effective_account_ids and parsed.facilities:
                matched = self.facility_matcher.match_meta_accounts(parsed.facilities)
                effective_account_ids = [m["account_id"] for m in matched]
                logger.info(f"Matched accounts from parsed facilities: {effective_account_ids}")

            # 8. Calculate date range from parsed query
            if parsed.date_range:
                start_date_dt, end_date_dt = parsed.date_range.to_dates()
                start_date = datetime.combine(start_date_dt, datetime.min.time())
                end_date = datetime.combine(end_date_dt, datetime.max.time())
            else:
                end_date = datetime.utcnow()
                start_date = end_date - timedelta(days=days)

            # 9. Determine what data to include
            should_include_demographics = (
                include_demographics or
                parsed.include_demographics or
                parsed.intent == "audience_analysis"
            )
            should_include_creatives = (
                include_creatives or
                parsed.include_creatives or
                parsed.intent == "creative_analysis"
            )

            # 10. Fetch Meta data
            meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                account_ids=effective_account_ids,
                campaign_ids=campaign_ids,
                start_date=start_date,
                end_date=end_date,
                include_demographics=should_include_demographics,
                include_creatives=should_include_creatives
            )

            logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns, "
                       f"{len(meta_data.get('ads', []))} ads")

            # 10b. Fetch admit attribution for Meta
            try:
                admit_attr = self.meta_data_fetcher.fetch_admit_attribution(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
                if admit_attr:
                    meta_data["admit_attribution"] = admit_attr
                    totals = admit_attr.get("totals", {})
                    logger.info(
                        f"Meta admit attribution: {totals.get('admitted', 0)} admits, "
                        f"CPA=${totals.get('cost_per_admit', 'N/A')}"
                    )

                ad_attr = self.meta_data_fetcher.fetch_ad_level_attribution(
                    account_ids=effective_account_ids,
                    campaign_ids=campaign_ids,
                    start_date=start_date,
                    end_date=end_date,
                )
                if ad_attr:
                    meta_data["ad_level_attribution"] = ad_attr
                    logger.info(f"Meta ad-level attribution: {len(ad_attr)} ads with lead data")
            except Exception as e:
                logger.warning(f"Could not fetch Meta admit attribution: {e}")

            # 10c. Fetch recent anomalies for proactive surfacing
            anomaly_data = None
            try:
                anomaly_data = _fetch_recent_anomalies(
                    self.db,
                    account_ids=effective_account_ids,
                    days_back=7,
                )
                if anomaly_data:
                    logger.info(f"Anomalies detected for {len(anomaly_data['anomalies'])} accounts")
            except Exception as e:
                logger.warning(f"Anomaly fetch failed (non-blocking): {e}")

            # 11. Optionally fetch Google data for comparison
            google_data = None
            if compare_with_google or (parsed.comparison and parsed.comparison.type == "platform"):
                google_campaigns = self.facility_matcher.match_facilities(parsed.facilities)
                if google_campaigns:
                    google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                    google_data = await self.data_fetcher.fetch_comprehensive_data(
                        campaign_ids=google_campaign_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date()
                    )
                    logger.info(f"Google data fetched for comparison")

            # 12. Build context for Claude
            context = {
                "meta_data": meta_data,
                "query_understanding": {
                    "original_query": user_message,
                    "parsed_intent": parsed.intent,
                    "facilities_requested": parsed.facilities,
                    "metrics_requested": parsed.metrics,
                    "date_range": parsed.date_range.to_dict() if hasattr(parsed.date_range, 'to_dict') else None,
                    "is_follow_up": conv_context.turn_count > 0,
                    "parse_confidence": parsed.confidence,
                    "parse_method": parsed.parse_method
                }
            }

            if google_data:
                context["google_data"] = google_data

            # 13. Select appropriate system prompt
            if google_data:
                system_prompt = CROSS_PLATFORM_SYSTEM_PROMPT
            else:
                system_prompt = META_ANALYST_SYSTEM_PROMPT

            # Inject proven patterns from ML feedback loop
            try:
                patterns = fetch_proven_patterns(self.db, limit=10)
                patterns_section = format_patterns_for_prompt(patterns)
                if patterns_section:
                    system_prompt += patterns_section
                    logger.info(f"Injected {len(patterns)} proven patterns into Meta Ads prompt")
            except Exception as e:
                logger.warning(f"Could not inject proven patterns: {e}")

            # 13b. Inject anomaly context if detected
            if anomaly_data:
                anomaly_section = _format_anomalies_for_prompt(anomaly_data)
                if anomaly_section:
                    system_prompt += anomaly_section
                    logger.info("Injected anomaly context into Meta Ads prompt")

            # 14. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=system_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/meta-analyst/insights/smart",
                user_id=user_id,
                request_type="meta_insight_smart",
                extra_data={"account_ids": effective_account_ids, "days": (end_date - start_date).days}
            )

            # 15. Build response with parsed query info for transparency
            data_summary = {
                "time_period_days": (end_date - start_date).days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "accounts_analyzed": len(meta_data.get("accounts", [])),
                "campaigns_analyzed": len(meta_data.get("campaigns", [])),
                "ads_analyzed": len(meta_data.get("ads", [])),
                "demographics_available": len(meta_data.get("demographics", [])) > 0,
                "creatives_available": len(meta_data.get("creatives", [])) > 0,
                "compared_with_google": google_data is not None,
                "data_sources": meta_data.get("data_sources", []),
                "summary_metrics": meta_data.get("summary", {}),
                "data_freshness": meta_data.get("data_freshness"),
                "data_warnings": meta_data.get("data_warnings")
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
            logger.error(f"Error generating smart Meta insight: {str(e)}")
            raise

    def _build_clarification_response(
        self,
        parsed: ParsedQuery,
        available_accounts: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Build a clarification request response."""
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
                {"value": "cpl", "label": "Cost Per Lead (CPL)"},
                {"value": "leads", "label": "Lead count"},
                {"value": "spend", "label": "Spend/Budget"},
            ]

        elif parsed.ambiguity == "intent":
            clarification["options"] = [
                {"value": "performance", "label": "Performance report"},
                {"value": "recommendation", "label": "Recommendations"},
                {"value": "troubleshooting", "label": "Troubleshoot issues"},
                {"value": "comparison", "label": "Compare data"},
            ]

        return {
            "response": None,
            "needs_clarification": True,
            "clarification": clarification,
            "data_summary": None,
            "parsed_query": parsed.to_dict(),
            "timestamp": datetime.utcnow().isoformat()
        }

    def _generate_clarification_question(self, parsed: ParsedQuery) -> str:
        """Generate a clarification question based on ambiguity type."""
        questions = {
            "facility": "Which facility or account would you like to analyze?",
            "date": "What time period would you like to look at?",
            "metric": "Which metrics are you most interested in?",
            "intent": "What would you like me to help you with?",
            "timeout": "I'm having trouble understanding. Could you try rephrasing?",
            "error": "Something went wrong. Could you try again?",
            "parse_error": "I couldn't understand that. Could you rephrase?",
        }
        return questions.get(parsed.ambiguity, "Could you please clarify your request?")

    async def _handle_search_query(
        self,
        parsed_query: ParsedQuery,
        account_ids: Optional[List[str]] = None,
        user_message: str = ""
    ) -> Dict[str, Any]:
        """
        Handle search/discovery queries (e.g., "which facility has creative X").

        Instead of asking for facility clarification, this searches across all
        accounts to find the requested entity.

        Args:
            parsed_query: The parsed query with search_term and search_type
            account_ids: Optional filter by account IDs (None = search all)
            user_message: Original user query for response context

        Returns:
            Dictionary with search results formatted as insight response
        """
        search_term = parsed_query.search_term
        search_type = parsed_query.search_type or "creative"  # Default to creative

        logger.info(f"Executing search: type={search_type}, term='{search_term}'")

        # Execute the search across all accounts
        results = self.meta_data_fetcher.search_by_name(
            search_term=search_term,
            search_type=search_type,
            account_ids=account_ids
        )

        # Format the response
        if results:
            # Group results by facility for clear presentation
            facilities_found = {}
            for result in results:
                facility_name = result.get("facility_name", "Unknown")
                if facility_name not in facilities_found:
                    facilities_found[facility_name] = []
                facilities_found[facility_name].append(result)

            # Build human-readable response
            entity_type_names = {
                "creative": "creative",
                "campaign": "campaign",
                "ad": "ad",
                "adset": "ad set"
            }
            entity_name = entity_type_names.get(search_type, "item")

            if len(facilities_found) == 1:
                facility_name = list(facilities_found.keys())[0]
                count = len(results)
                response_text = f"Found **{count}** {entity_name}(s) matching \"{search_term}\" in **{facility_name}**:\n\n"
            else:
                response_text = f"Found \"{search_term}\" in **{len(facilities_found)}** facilities:\n\n"

            # Add details for each facility
            for facility_name, facility_results in facilities_found.items():
                response_text += f"### {facility_name}\n"
                for r in facility_results[:5]:  # Limit to 5 per facility
                    if search_type == "creative":
                        name = r.get("creative_name", "Unknown")
                        headline = r.get("headline", "")
                        response_text += f"- **{name}**"
                        if headline:
                            response_text += f" - \"{headline}\""
                        response_text += "\n"
                    elif search_type == "campaign":
                        name = r.get("campaign_name", "Unknown")
                        status = r.get("status", "")
                        response_text += f"- **{name}** ({status})\n"
                    elif search_type == "ad":
                        name = r.get("ad_name", "Unknown")
                        status = r.get("status", "")
                        response_text += f"- **{name}** ({status})\n"
                    elif search_type == "adset":
                        name = r.get("adset_name", "Unknown")
                        status = r.get("status", "")
                        response_text += f"- **{name}** ({status})\n"

                if len(facility_results) > 5:
                    response_text += f"- ... and {len(facility_results) - 5} more\n"
                response_text += "\n"

        else:
            response_text = f"No {search_type}s found matching \"{search_term}\" across any accounts.\n\n"
            response_text += "**Suggestions:**\n"
            response_text += "- Check the spelling of the name\n"
            response_text += "- Try a partial name (e.g., \"Image\" instead of \"Image Ad 5\")\n"
            response_text += "- The entity may have been deleted or renamed\n"

        return {
            "response": response_text,
            "needs_clarification": False,
            "clarification": None,
            "data_summary": {
                "search_type": search_type,
                "search_term": search_term,
                "results_count": len(results),
                "facilities_found": list(facilities_found.keys()) if results else []
            },
            "search_results": results,
            "parsed_query": parsed_query.to_dict(),
            "timestamp": datetime.utcnow().isoformat()
        }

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
        user_id: Optional[int] = None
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
        try:
            logger.info(f"Smart Google insight: query='{user_message[:50]}...'")

            # 1. Get available Google accounts/campaigns for parsing context
            # Use FacilityRegistry for this
            from app.llm.facility_registry import FacilityRegistry, Platform
            registry = FacilityRegistry.get_instance(self.db)
            available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)
            logger.info(f"Available Google accounts for parsing: {len(available_accounts)}")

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
                selected_value = clarification_response.get("selected")
                clarification_type = clarification_response.get("type", "facility")

                if selected_value and clarification_type == "facility":
                    # User selected a facility - create ParsedQuery directly
                    # Find the facility in available accounts
                    matched_facility = None
                    matched_account_id = None

                    for acc in available_accounts:
                        # Match by value (account_id) or label (name)
                        if selected_value == acc["account_id"] or selected_value.lower() == acc["name"].lower():
                            matched_facility = acc["name"]
                            matched_account_id = acc["account_id"]
                            break

                    if matched_facility:
                        logger.info(f"Clarification resolved: facility={matched_facility}, account_id={matched_account_id}")
                        # Create ParsedQuery from clarification response
                        parsed = ParsedQuery(
                            raw_query=user_message,
                            facilities=[matched_facility],
                            account_ids=[matched_account_id],
                            metrics=["performance"],
                            date_range=DateRange(type="relative", value="last_30_days"),
                            intent="performance",
                            confidence=0.95,  # High confidence since user explicitly selected
                            parse_method="clarification",
                        )
                    else:
                        logger.warning(f"Clarification value not matched: {selected_value}")

            # 4. Parse query with Claude-powered smart parser (platform="google")
            # Only parse if we didn't already create ParsedQuery from clarification
            if parsed is None:
                # Use cached parser instance for better performance
                parsed = await self.google_smart_parser.parse(
                    query=user_message,
                    available_accounts=available_accounts,
                    conversation_context=conv_context.to_dict() if conv_context.has_context() else None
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

            # 6. Check if clarification is needed (includes timeout/error cases)
            if parsed.needs_clarification():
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
                "keyword" in parsed.metrics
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

            # 11. Fetch comprehensive Google data
            comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
                campaign_ids=effective_campaign_ids if effective_campaign_ids else None,
                customer_ids=effective_customer_ids if effective_customer_ids else None,
                start_date=start_date_dt,
                end_date=end_date_dt,
                metrics_focus=metrics_focus
            )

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

            # 13. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=MARKETING_ANALYST_SYSTEM_PROMPT,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/google/smart",
                user_id=user_id,
                request_type="google_insight_smart",
                extra_data={"campaign_ids": effective_campaign_ids, "days": (end_date_dt - start_date_dt).days}
            )

            # 14. Build response with parsed query info for transparency
            data_summary = {
                "time_period_days": (end_date_dt - start_date_dt).days,
                "date_range": {
                    "start": str(start_date_dt),
                    "end": str(end_date_dt)
                },
                "campaigns_analyzed": len(comprehensive_data.get("campaign_performance", [])),
                "keywords_analyzed": len(comprehensive_data.get("keyword_performance", [])) if should_include_keywords else 0,
                "search_terms_analyzed": len(comprehensive_data.get("search_term_performance", [])) if should_include_search_terms else 0,
                "calls_analyzed": len(comprehensive_data.get("call_data", {}).get("calls", [])) if should_include_calls else 0,
                "data_sources": comprehensive_data.get("data_sources", []),
                "summary_metrics": comprehensive_data.get("summary", {})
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
            logger.error(f"Error generating smart Google insight: {str(e)}")
            raise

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

        return {
            "response": None,
            "needs_clarification": True,
            "clarification": clarification,
            "data_summary": None,
            "parsed_query": parsed.to_dict(),
            "timestamp": datetime.utcnow().isoformat()
        }

    async def generate_cross_platform_insight(
        self,
        user_message: str,
        facility_names: Optional[List[str]] = None,
        meta_account_ids: Optional[List[str]] = None,
        google_campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        include_demographics: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Generate cross-platform insights comparing Google Ads and Meta Ads.

        This method fetches data from both platforms and provides comparative analysis
        with proper attribution window disclaimers.

        Args:
            user_message: User's question about cross-platform comparison
            facility_names: Facility names to match to both platforms
            meta_account_ids: Explicit Meta ad account IDs
            google_campaign_ids: Explicit Google campaign IDs
            days: Number of days of historical data (default 30)
            include_demographics: Include Meta demographic breakdown
            conversation_history: Previous conversation for context

        Returns:
            Dictionary with cross-platform insight and comparison data
        """
        try:
            logger.info(f"Generating cross-platform insight: facilities={facility_names}, "
                       f"meta_accounts={meta_account_ids}, google_campaigns={google_campaign_ids}, days={days}")

            # 1. Extract facility names from query text
            detected_facilities = self._registry.find_facilities_in_text(user_message)

            # Use facility names from parameter or detected from query
            facilities = facility_names or detected_facilities

            # 2. Match facilities to both platforms
            matched_meta = []
            matched_google = []

            if facilities:
                matched_meta = self.facility_matcher.match_meta_accounts(facilities)
                matched_google = self.facility_matcher.match_facilities(facilities)
                logger.info(f"Matched {len(matched_meta)} Meta accounts, {len(matched_google)} Google campaigns")

            # Use explicit IDs if provided, otherwise use matched
            # If no facilities specified and no explicit IDs, set to None to fetch ALL data
            final_meta_ids = meta_account_ids or ([m["account_id"] for m in matched_meta] if matched_meta else None)
            final_google_ids = google_campaign_ids or ([c["campaign_id"] for c in matched_google] if matched_google else None)

            # Log whether we're fetching all data or filtered data
            if final_google_ids is None:
                logger.info("No specific campaigns requested - will fetch ALL Google Ads campaigns")
            if final_meta_ids is None:
                logger.info("No specific Meta accounts requested - will fetch ALL Meta accounts")

            # 3. Calculate date range
            end_date = datetime.utcnow()
            start_date = end_date - timedelta(days=days)

            # 4. Fetch data from both platforms
            meta_data = None
            google_data = None

            # Fetch Meta data (None means fetch all accounts)
            if final_meta_ids is not None or not facilities:  # Fetch if we have IDs OR if no facilities specified (fetch all)
                meta_data = self.meta_data_fetcher.fetch_comprehensive_data(
                    account_ids=final_meta_ids,
                    start_date=start_date,
                    end_date=end_date,
                    include_demographics=include_demographics,
                    include_creatives=False
                )
                logger.info(f"Meta data fetched: {len(meta_data.get('campaigns', []))} campaigns")
            else:
                logger.warning("No Meta account IDs available for comparison")

            # Fetch Google data (None means fetch all campaigns)
            # Always fetch Google data - either specific campaigns or all campaigns
            google_data = await self.data_fetcher.fetch_comprehensive_data(
                campaign_ids=final_google_ids,  # None = fetch all
                start_date=start_date.date(),
                end_date=end_date.date()
            )
            logger.info(f"Google data fetched: {len(google_data.get('campaign_performance', []))} campaigns")

            # 4b. Fetch full funnels for both platforms if query mentions funnel terms
            query_lower = user_message.lower()
            context_full_funnel = None
            context_budget_optimization = None
            funnel_terms = {'funnel', 'pipeline', 'attribution', 'spend to admit',
                            'end to end', 'cost per stage', 'cost per admit', 'stages'}
            if any(term in query_lower for term in funnel_terms):
                full_funnel = {}
                try:
                    google_funnel = await self.data_fetcher.fetch_full_funnel(
                        campaign_ids=final_google_ids,
                        start_date=start_date.date(),
                        end_date=end_date.date(),
                    )
                    if google_funnel:
                        full_funnel["google"] = google_funnel
                except Exception as e:
                    logger.warning(f"Could not fetch Google funnel: {e}")

                try:
                    meta_funnel = self.meta_data_fetcher.fetch_full_funnel(
                        account_ids=final_meta_ids,
                        campaign_ids=None,
                        start_date=start_date,
                        end_date=end_date,
                    )
                    if meta_funnel:
                        full_funnel["meta"] = meta_funnel
                except Exception as e:
                    logger.warning(f"Could not fetch Meta funnel: {e}")

                if full_funnel:
                    context_full_funnel = full_funnel

            # 4c. Budget optimization if query mentions budget/allocate terms
            budget_terms = {'budget', 'allocat', 'split', 'how much', 'spend between',
                            'rebalance', 'redistribute'}
            if any(term in query_lower for term in budget_terms):
                try:
                    g_funnel = context_full_funnel.get("google") if context_full_funnel else None
                    m_funnel = context_full_funnel.get("meta") if context_full_funnel else None

                    # If funnels not already fetched, fetch them now
                    if not g_funnel:
                        g_funnel = await self.data_fetcher.fetch_full_funnel(
                            campaign_ids=final_google_ids,
                            start_date=start_date.date(),
                            end_date=end_date.date(),
                        )
                    if not m_funnel:
                        m_funnel = self.meta_data_fetcher.fetch_full_funnel(
                            account_ids=final_meta_ids,
                            start_date=start_date,
                            end_date=end_date,
                        )

                    budget_rec = self.budget_optimizer.recommend_allocation(
                        google_funnel=g_funnel,
                        meta_funnel=m_funnel,
                    )
                    if budget_rec:
                        context_budget_optimization = budget_rec
                except Exception as e:
                    logger.warning(f"Could not generate budget optimization: {e}")

            # 5. Build unified comparison context
            comparison_summary = self._build_cross_platform_comparison(
                meta_data=meta_data,
                google_data=google_data,
                days=days
            )

            context = {
                "cross_platform_comparison": comparison_summary,
                "meta_data": meta_data,
                "google_data": google_data,
                "query_understanding": {
                    "original_query": user_message,
                    "facilities_requested": facilities,
                    "matched_meta_accounts": [
                        {"name": m.get("name"), "account_id": m.get("account_id"), "confidence": m.get("confidence")}
                        for m in matched_meta
                    ] if matched_meta else [],
                    "matched_google_campaigns": [
                        {"name": c.get("campaign_name"), "campaign_id": c.get("campaign_id"), "confidence": c.get("confidence")}
                        for c in matched_google
                    ] if matched_google else [],
                    "date_range": parsed.get("date_range", {}),
                    "days_analyzed": days
                },
                "attribution_disclaimer": {
                    "google": "30-day click attribution window",
                    "meta": "7-day click / 1-day view attribution window",
                    "note": "Direct CPL/CPA comparisons should account for different attribution models"
                }
            }

            if context_full_funnel:
                context["full_funnel"] = context_full_funnel
            if context_budget_optimization:
                context["budget_optimization"] = context_budget_optimization

            # 6. Enhanced system prompt with comparison context
            enhanced_prompt = f"""{CROSS_PLATFORM_SYSTEM_PROMPT}

## Current Query Context:
- Facilities analyzed: {', '.join(facilities) if facilities else 'All available'}
- Date range: Last {days} days ({start_date.date()} to {end_date.date()})
- Meta accounts: {len(final_meta_ids) if final_meta_ids else 'All'} accounts
- Google campaigns: {len(final_google_ids) if final_google_ids else 'All'} campaigns

## Data Available:
- Meta Ads: {'✅ Available' if meta_data else '❌ Not available'}
- Google Ads: {'✅ Available' if google_data else '❌ Not available'}

## CRITICAL COMPARISON RULES:
1. ALWAYS mention attribution window differences when comparing CPL/CPA
2. Meta's shorter attribution window typically shows LOWER lead counts
3. Google's intent-based model typically has HIGHER conversion intent
4. Compare cost efficiency within context of lead quality
5. Include a unified metrics table with side-by-side comparison
"""

            # 7. Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history,
                endpoint="/llm/insights/cross-platform",
                user_id=user_id,
                request_type="cross_platform_insight",
                extra_data={"facilities": facilities, "days": days}
            )

            # 8. Build response summary
            data_summary = {
                "time_period_days": days,
                "date_range": {
                    "start": start_date.isoformat(),
                    "end": end_date.isoformat()
                },
                "platforms_compared": {
                    "meta": {
                        "available": meta_data is not None,
                        "accounts": len(final_meta_ids) if final_meta_ids else "All",
                        "campaigns": len(meta_data.get("campaigns", [])) if meta_data else 0,
                        "total_spend": meta_data.get("summary", {}).get("total_spend", 0) if meta_data else 0,
                        "total_leads": meta_data.get("summary", {}).get("total_leads", 0) if meta_data else 0
                    },
                    "google": {
                        "available": google_data is not None,
                        "campaigns": len(final_google_ids) if final_google_ids else "All",
                        "total_spend": google_data.get("summary", {}).get("total_cost", 0) if google_data else 0,
                        "total_conversions": google_data.get("summary", {}).get("total_conversions", 0) if google_data else 0
                    }
                },
                "comparison_summary": comparison_summary,
                "facilities_analyzed": facilities
            }

            return {
                "response": response,
                "data_summary": data_summary,
                "timestamp": datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating cross-platform insight: {str(e)}")
            raise

    def _build_cross_platform_comparison(
        self,
        meta_data: Optional[Dict],
        google_data: Optional[Dict],
        days: int
    ) -> Dict[str, Any]:
        """
        Build a unified comparison summary between platforms.

        Returns structured comparison data for Claude to analyze.
        """
        comparison = {
            "platforms_available": [],
            "unified_metrics": {},
            "meta_summary": None,
            "google_summary": None,
            "performance_indicators": {}
        }

        # Meta summary
        if meta_data and meta_data.get("summary"):
            meta_summary = meta_data["summary"]
            comparison["platforms_available"].append("Meta (Facebook/Instagram)")
            comparison["meta_summary"] = {
                "spend": meta_summary.get("total_spend", 0),
                "leads": meta_summary.get("total_leads", 0),
                "impressions": meta_summary.get("total_impressions", 0),
                "clicks": meta_summary.get("total_clicks", 0),
                "reach": meta_summary.get("total_reach", 0),
                "cpl": meta_summary.get("overall_cpl"),
                "ctr": meta_summary.get("overall_ctr", 0),
                "cpm": meta_summary.get("overall_cpm", 0),
                "frequency": meta_summary.get("overall_frequency", 0),
                "attribution_window": "7-day click / 1-day view"
            }

        # Google summary
        if google_data and google_data.get("summary"):
            google_summary = google_data["summary"]
            comparison["platforms_available"].append("Google Ads")
            comparison["google_summary"] = {
                "spend": google_summary.get("total_cost", 0),
                "conversions": google_summary.get("total_conversions", 0),
                "impressions": google_summary.get("total_impressions", 0),
                "clicks": google_summary.get("total_clicks", 0),
                "cpa": google_summary.get("overall_cpa"),
                "ctr": google_summary.get("overall_ctr", 0),
                "roas": google_summary.get("overall_roas", 0),
                "attribution_window": "30-day click"
            }

        # Unified metrics (when both available)
        if comparison["meta_summary"] and comparison["google_summary"]:
            meta = comparison["meta_summary"]
            google = comparison["google_summary"]

            total_spend = meta["spend"] + google["spend"]
            total_leads_conversions = (meta.get("leads", 0) or 0) + (google.get("conversions", 0) or 0)

            comparison["unified_metrics"] = {
                "total_combined_spend": round(total_spend, 2),
                "total_combined_actions": total_leads_conversions,  # Meta leads + Google conversions
                "spend_allocation": {
                    "meta_percent": round((meta["spend"] / total_spend * 100), 1) if total_spend > 0 else 0,
                    "google_percent": round((google["spend"] / total_spend * 100), 1) if total_spend > 0 else 0
                },
                "action_allocation": {
                    "meta_percent": round(((meta.get("leads", 0) or 0) / total_leads_conversions * 100), 1) if total_leads_conversions > 0 else 0,
                    "google_percent": round(((google.get("conversions", 0) or 0) / total_leads_conversions * 100), 1) if total_leads_conversions > 0 else 0
                }
            }

            # Performance indicators
            meta_cpl = meta.get("cpl") or 0
            google_cpa = google.get("cpa") or 0

            if meta_cpl and google_cpa:
                comparison["performance_indicators"]["cpl_cpa_comparison"] = {
                    "meta_cpl": meta_cpl,
                    "google_cpa": google_cpa,
                    "difference_percent": round(((meta_cpl - google_cpa) / google_cpa * 100), 1) if google_cpa > 0 else 0,
                    "note": "Attribution windows differ - Meta (7d click/1d view) vs Google (30d click)"
                }

            # CTR comparison
            comparison["performance_indicators"]["ctr_comparison"] = {
                "meta_ctr": meta.get("ctr", 0),
                "google_ctr": google.get("ctr", 0),
                "note": "CTR comparison is more directly comparable between platforms"
            }

        return comparison

    async def _fetch_campaign_data_by_dates(
        self,
        campaign_ids: Optional[List[int]] = None,
        start_date: datetime.date = None,
        end_date: datetime.date = None
    ) -> List[Dict[str, Any]]:
        """
        Fetch campaign data for specific date range.

        Args:
            campaign_ids: Optional list of campaign IDs
            start_date: Start date for data
            end_date: End date for data

        Returns:
            List of campaign data dictionaries
        """
        from app.models.sqlalchemy_models import CampaignPerformance

        try:
            query = self.db.query(CampaignPerformance).filter(
                CampaignPerformance.date >= start_date,
                CampaignPerformance.date <= end_date
            )

            if campaign_ids:
                query = query.filter(CampaignPerformance.campaign_id.in_(campaign_ids))

            campaigns = query.all()

            return [
                {
                    "campaign_id": c.campaign_id,
                    "campaign_name": c.campaign_name,
                    "date": c.date.isoformat() if c.date else None,
                    "impressions": c.impressions,
                    "clicks": c.clicks,
                    "conversions": c.conversions,
                    "cost": float(c.cost) if c.cost else 0,
                    "conversion_value": float(c.conversion_value) if c.conversion_value else 0,
                    "ctr": float(c.clicks / c.impressions * 100) if c.impressions > 0 else 0,
                    "cpa": float(c.cost / c.conversions) if c.conversions > 0 else 0,
                    "roas": float(c.conversion_value / c.cost) if c.cost > 0 else 0
                }
                for c in campaigns
            ]

        except Exception as e:
            logger.error(f"Error fetching campaign data by dates: {str(e)}")
            return []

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
                    "cost": float(c.cost) if c.cost else 0,
                    "conversion_value": float(c.conversion_value) if c.conversion_value else 0,
                    "ctr": float(c.clicks / c.impressions * 100) if c.impressions > 0 else 0,
                    "cpa": float(c.cost / c.conversions) if c.conversions > 0 else 0,
                    "roas": float(c.conversion_value / c.cost) if c.cost > 0 else 0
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
                    "cost": float(k.cost) if k.cost else 0,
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

    def _calculate_aggregate_metrics(self, campaign_data: List[Dict]) -> Dict[str, Any]:
        """Calculate aggregate metrics from campaign data."""
        if not campaign_data:
            return {}

        total_impressions = sum(c.get("impressions", 0) for c in campaign_data)
        total_clicks = sum(c.get("clicks", 0) for c in campaign_data)
        total_conversions = sum(c.get("conversions", 0) for c in campaign_data)
        total_cost = sum(c.get("cost", 0) for c in campaign_data)
        total_value = sum(c.get("conversion_value", 0) for c in campaign_data)

        return {
            "total_impressions": total_impressions,
            "total_clicks": total_clicks,
            "total_conversions": total_conversions,
            "total_cost": round(total_cost, 2),
            "total_conversion_value": round(total_value, 2),
            "overall_ctr": round(total_clicks / total_impressions * 100, 2) if total_impressions > 0 else 0,
            "overall_cpa": round(total_cost / total_conversions, 2) if total_conversions > 0 else 0,
            "overall_roas": round(total_value / total_cost, 2) if total_cost > 0 else 0
        }

    def _summarize_keyword_performance(self, keyword_data: List[Dict]) -> Dict[str, Any]:
        """Summarize keyword performance data."""
        if not keyword_data:
            return {}

        quality_scores = [k.get("quality_score") for k in keyword_data if k.get("quality_score")]
        avg_quality_score = sum(quality_scores) / len(quality_scores) if quality_scores else 0

        return {
            "total_keywords": len(keyword_data),
            "average_quality_score": round(avg_quality_score, 1),
            "keywords_with_conversions": len([k for k in keyword_data if k.get("conversions", 0) > 0])
        }

    def _generate_overview_stats(self, campaign_data: List[Dict]) -> Dict[str, Any]:
        """Generate overview statistics."""
        if not campaign_data:
            return {"message": "No data available for the specified period"}

        unique_campaigns = set(c.get("campaign_id") for c in campaign_data)
        metrics = self._calculate_aggregate_metrics(campaign_data)

        return {
            "total_campaigns": len(unique_campaigns),
            "data_points": len(campaign_data),
            **metrics
        }
