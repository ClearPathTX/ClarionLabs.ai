"""
Insights Generator

Combines Claude AI with marketing data to generate actionable insights.
"""

from typing import Optional, Dict, Any, List
import json
from loguru import logger
from sqlalchemy.orm import Session
from datetime import datetime, timedelta

from app.llm.llm_service import ClaudeService
from app.llm.prompts import (
    MARKETING_ANALYST_SYSTEM_PROMPT,
    SEARCH_TERM_OPPORTUNITY_ANALYSIS_PROMPT,
    META_ANALYST_SYSTEM_PROMPT,
    CROSS_PLATFORM_SYSTEM_PROMPT,
    build_context_prompt
)
from app.llm.query_parser import QueryParser
from app.llm.facility_matcher import FacilityMatcher
from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.meta_query_parser import MetaQueryParser, Platform
from app.llm.meta_data_fetcher import MetaDataFetcher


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
        self.query_parser = QueryParser()
        self.facility_matcher = FacilityMatcher(db)
        self.data_fetcher = EnhancedDataFetcher(db)
        # Meta Ads integration
        self.meta_query_parser = MetaQueryParser()
        self.meta_data_fetcher = MetaDataFetcher(db)
        logger.info("InsightsGenerator initialized with enhanced data fetcher and Meta support")

    async def generate_campaign_insight(
        self,
        user_message: str,
        campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        conversation_history: Optional[List[Dict[str, str]]] = None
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
                conversation_history=conversation_history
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
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Generate insights about keyword performance.

        Args:
            user_message: User's question
            campaign_id: Optional campaign ID to filter keywords
            keyword_ids: Optional specific keyword IDs
            days: Number of days of historical data
            limit: Maximum number of keywords to analyze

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
                context_data=context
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
        conversation_history: Optional[List[Dict[str, str]]] = None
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

            # Parse the query
            parsed = self.query_parser.parse(user_message)
            logger.info(f"Parsed query: {parsed}")

            # Match facilities to campaigns
            matched_campaigns = []
            if parsed['facilities']:
                matched_campaigns = self.facility_matcher.match_facilities(
                    parsed['facilities']
                )
                logger.info(f"Matched campaigns: {matched_campaigns}")

            # Extract campaign IDs
            campaign_ids = [c['campaign_id'] for c in matched_campaigns] if matched_campaigns else None

            # Extract customer IDs (account filtering)
            customer_ids = None
            if parsed.get('accounts'):
                customer_ids = [a['customer_id'] for a in parsed['accounts']]
                logger.info(f"Account filter detected - customer_ids: {customer_ids}")

            logger.info(f"Initial campaign_ids: {campaign_ids}")
            logger.info(f"Conversation history provided: {conversation_history is not None}, length: {len(conversation_history) if conversation_history else 0}")

            # If no campaigns detected, try to extract from conversation history
            # This enables follow-up questions like "what about those 5 keywords?"
            # BUT: Don't inherit if user explicitly wants "all campaigns" or "all" data
            user_wants_all = any(phrase in user_message.lower() for phrase in [
                'all campaigns', 'all campaign', 'every campaign', 'all accounts',
                'all facilities', 'entire account', 'whole account', 'everything'
            ])

            # ISS-010 FIX: When user explicitly asks for "all campaigns", ensure no campaign filter is applied
            if user_wants_all:
                campaign_ids = None  # Explicitly set to None to fetch ALL campaigns
                matched_campaigns = []  # Clear any matched campaigns
                logger.info("User explicitly wants ALL campaigns - setting campaign_ids=None to fetch all data")
            elif not campaign_ids and conversation_history:
                logger.info("No campaigns detected, checking conversation history for context")
                for i, msg in enumerate(reversed(conversation_history)):
                    logger.info(f"  Checking history[{i}]: role={msg.get('role')}, content preview: {msg.get('content', '')[:80]}...")
                for msg in reversed(conversation_history):
                    if msg.get('role') == 'user':
                        # Try to parse previous user messages for campaign context
                        prev_parsed = self.query_parser.parse(msg.get('content', ''))
                        if prev_parsed['facilities']:
                            prev_matched = self.facility_matcher.match_facilities(
                                prev_parsed['facilities']
                            )
                            if prev_matched:
                                campaign_ids = [c['campaign_id'] for c in prev_matched]
                                matched_campaigns = prev_matched
                                logger.info(f"Inherited campaign context from history: {campaign_ids}")
                                break

            # Get date range
            date_info = parsed['date_range']
            start_date = date_info['start_date']
            end_date = date_info['end_date']
            days = date_info['days']

            # Build filters from parsed query entities and comparisons
            filters = {}

            # Add entity filters
            if parsed['entities'].get('states'):
                filters['states'] = parsed['entities']['states']

            if parsed['entities'].get('zip_codes'):
                filters['zip_codes'] = parsed['entities']['zip_codes']

            if parsed['entities'].get('keywords'):
                filters['keywords'] = parsed['entities']['keywords']

            if parsed['entities'].get('outcomes'):
                filters['outcomes'] = parsed['entities']['outcomes']

            # Add duration filters from comparisons
            if parsed['comparisons']:
                for comparison in parsed['comparisons']:
                    if comparison['operator'] == 'greater':
                        filters['duration_min'] = comparison['value_seconds']
                    elif comparison['operator'] == 'less':
                        filters['duration_max'] = comparison['value_seconds']

            logger.info("=" * 80)
            logger.info("INSIGHTS GENERATOR - Enhanced Query Context")
            logger.info(f"  User Query: {user_message}")
            logger.info(f"  Parsed Facilities: {parsed['facilities']}")
            logger.info(f"  Parsed Accounts: {parsed.get('accounts', [])}")
            logger.info(f"  Matched Campaign IDs: {campaign_ids}")
            logger.info(f"  Customer IDs (Account Filter): {customer_ids}")
            logger.info(f"  Date Range: {start_date} to {end_date} ({days} days)")
            logger.info(f"  Metrics Focus: {parsed['metrics']}")
            logger.info(f"  Entities: {parsed['entities']}")
            logger.info(f"  Aggregation: {parsed['aggregation']}")
            logger.info(f"  Dimensions: {parsed['dimensions']}")
            logger.info(f"  Comparisons: {parsed['comparisons']}")
            logger.info(f"  Filters Applied: {filters}")
            logger.info("=" * 80)

            # Fetch comprehensive data from ALL tables with enhanced filters, aggregations, and dimensions
            comprehensive_data = await self.data_fetcher.fetch_comprehensive_data(
                campaign_ids=campaign_ids,
                customer_ids=customer_ids,
                start_date=start_date,
                end_date=end_date,
                metrics_focus=parsed['metrics'],
                filters=filters if filters else None,
                aggregation=parsed['aggregation'],
                dimensions=parsed['dimensions'],
                comparisons=parsed['comparisons']
            )

            # Log what data was actually fetched
            logger.info("DATA FETCHED:")
            for table_name, table_data in comprehensive_data.items():
                if table_name != 'summary' and table_data:
                    if isinstance(table_data, list):
                        logger.info(f"  - {table_name}: {len(table_data)} records")
                    elif isinstance(table_data, dict):
                        logger.info(f"  - {table_name}: {table_data.get('total_calls', 'N/A')} items")
            logger.info("=" * 80)

            # Build enriched context with ALL data sources and enhanced query understanding
            context = {
                **comprehensive_data,  # Include all fetched data
                "query_understanding": {
                    "facilities_requested": parsed['facilities'],
                    "matched_campaigns": [
                        {
                            "name": c['campaign_name'],
                            "match_confidence": c['confidence']
                        }
                        for c in matched_campaigns
                    ] if matched_campaigns else [],
                    "date_range": date_info['description'],
                    "metrics_focus": parsed['metrics'],
                    "report_type": parsed['report_type'],
                    "aggregation_type": parsed['aggregation'],
                    "dimensions": parsed['dimensions'],
                    "filters_applied": filters if filters else {}
                }
            }

            # Enhanced system prompt with query context and available data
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
                data_sources.append("CRM Data (leads, VOB verification, admissions)")
            if 'day_of_week_performance' in comprehensive_data and comprehensive_data['day_of_week_performance']:
                data_sources.append("Day-of-Week Performance (aggregate metrics for each weekday: Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday)")

            # Determine campaign context for the prompt
            # Use parsed facilities if available, otherwise use inherited matched_campaigns
            if parsed['facilities']:
                campaign_context = ', '.join(parsed['facilities'])
            elif matched_campaigns:
                campaign_context = ', '.join([c['campaign_name'] for c in matched_campaigns])
            else:
                campaign_context = 'all campaigns'

            enhanced_prompt = f"""{MARKETING_ANALYST_SYSTEM_PROMPT}

## Current Query Context:
- User asked about: {campaign_context}
- Date range: {date_info['description']}
- Report type: {parsed['report_type']}
- Metrics focus: {', '.join(parsed['metrics'])}

## CRITICAL SCOPE RESTRICTION:
Your response MUST focus ONLY on "{campaign_context}".
- Do NOT mention, compare to, or reference any other campaigns
- Do NOT suggest looking at other campaigns for comparison
- Do NOT provide account-wide recommendations
- If user wants info about other campaigns, they will ask specifically
- All recommendations, metrics, and insights must be for "{campaign_context}" only

## Available Data Sources:
{chr(10).join(f'- {source}' for source in data_sources)}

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
Provide a {parsed['report_type']} focusing on the requested metrics. Use data from ALL available sources to give a comprehensive answer. Include:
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
"""

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history
            )

            # Build comprehensive data summary
            data_summary = {
                "facilities_requested": parsed['facilities'],
                "matched_campaigns": matched_campaigns,
                "date_range": date_info['description'],
                "start_date": str(start_date),
                "end_date": str(end_date),
                "days_analyzed": days,
                "report_type": parsed['report_type'],
                "metrics_included": parsed['metrics'],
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
        conversation_history: Optional[List[Dict[str, str]]] = None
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

            # Parse the query to extract campaign context
            parsed = self.query_parser.parse(user_message)
            logger.info(f"Parsed query: {parsed}")

            # Match facilities to campaigns if provided
            matched_campaigns = []
            if parsed['facilities']:
                matched_campaigns = self.facility_matcher.match_facilities(
                    parsed['facilities']
                )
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

            # Build comprehensive context
            context = {
                "search_term_keyword_recommendations": keyword_recs,
                "search_term_negative_recommendations": negative_recs,
                "search_term_performance": search_term_perf,
                "query_understanding": {
                    "user_query": user_message,
                    "facilities_requested": parsed['facilities'],
                    "matched_campaigns": [
                        {
                            "name": c['campaign_name'],
                            "id": c['campaign_id'],
                            "match_confidence": c['confidence']
                        }
                        for c in matched_campaigns
                    ] if matched_campaigns else [],
                    "metrics_focus": parsed['metrics'],
                    "report_type": parsed['report_type']
                }
            }

            # Build enhanced system prompt with keyword recommendation context
            enhanced_prompt = f"""{SEARCH_TERM_OPPORTUNITY_ANALYSIS_PROMPT}

## Campaign Context:
{parsed['facilities'] if parsed['facilities'] else 'All campaigns'}

## Report Type Requested:
{parsed['report_type']}

## Key Data Available:
- {len(keyword_recs)} high-confidence keyword opportunities to add
- {len(negative_recs)} high-risk keywords to block
- {len(search_term_perf)} recent search term performance records
"""

            # Generate insight using Claude
            response = await self.claude_service.generate_insight(
                user_message=user_message,
                system_prompt=enhanced_prompt,
                context_data=context,
                conversation_history=conversation_history
            )

            # Build data summary
            data_summary = {
                "facilities_requested": parsed['facilities'],
                "matched_campaigns": matched_campaigns,
                "report_type": parsed['report_type'],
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
        conversation_history: Optional[List[Dict[str, str]]] = None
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
                conversation_history=conversation_history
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
        conversation_history: Optional[List[Dict[str, str]]] = None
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
            parsed = self.query_parser.parse(user_message)
            meta_context = self.meta_query_parser.extract_meta_context(user_message)

            logger.info(f"Query parsed: platform={meta_context.platform}, "
                       f"demographics={meta_context.demographic_breakdown_requested}, "
                       f"creatives={meta_context.creative_analysis_requested}")

            # 2. If no account IDs provided, try to match from facilities in query
            if not account_ids and parsed.get("facilities"):
                matched = self.facility_matcher.match_meta_accounts(parsed["facilities"])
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
                # Match facilities to Google campaigns
                google_campaigns = self.facility_matcher.match_facilities(parsed.get("facilities", []))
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
                    "facilities_requested": parsed.get("facilities", []),
                    "date_range": parsed.get("date_range", {}),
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
                conversation_history=conversation_history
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

    async def generate_cross_platform_insight(
        self,
        user_message: str,
        facility_names: Optional[List[str]] = None,
        meta_account_ids: Optional[List[str]] = None,
        google_campaign_ids: Optional[List[int]] = None,
        days: int = 30,
        include_demographics: bool = False,
        conversation_history: Optional[List[Dict[str, str]]] = None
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

            # 1. Parse the query to extract context
            parsed = self.query_parser.parse(user_message)

            # Use facility names from parameter or parsed query
            facilities = facility_names or parsed.get("facilities", [])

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
                conversation_history=conversation_history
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
