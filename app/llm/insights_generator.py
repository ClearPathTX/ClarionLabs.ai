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
    build_context_prompt
)
from app.llm.query_parser import QueryParser
from app.llm.facility_matcher import FacilityMatcher
from app.llm.data_fetcher import EnhancedDataFetcher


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
        logger.info("InsightsGenerator initialized with enhanced data fetcher")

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

            if not campaign_ids and conversation_history and not user_wants_all:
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
            elif user_wants_all:
                logger.info("User explicitly wants ALL campaigns - not inheriting from conversation history")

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
