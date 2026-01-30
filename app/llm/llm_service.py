"""
Claude API Service

Handles all interactions with Anthropic's Claude API for generating
marketing insights, campaign analysis, and AI-powered recommendations.
"""

from typing import Optional, List, Dict, Any
import anthropic
from loguru import logger
from app.core.config import settings


class ClaudeService:
    """
    Service class for interacting with Anthropic's Claude API.

    This class manages API calls, conversation context, and response formatting
    for the ClearPath Marketing Analytics platform.
    """

    def __init__(self):
        """Initialize the Claude service with API credentials."""
        self.api_key = settings.ANTHROPIC_API_KEY
        if not self.api_key:
            logger.warning("ANTHROPIC_API_KEY not found in environment variables")
            raise ValueError("ANTHROPIC_API_KEY must be set in environment")

        self.client = anthropic.Anthropic(api_key=self.api_key)
        self.model = settings.ANTHROPIC_MODEL
        self.max_tokens = settings.ANTHROPIC_MAX_TOKENS
        logger.info(f"ClaudeService initialized with model: {self.model}")

    async def generate_insight(
        self,
        user_message: str,
        system_prompt: str,
        context_data: Optional[Dict[str, Any]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None
    ) -> str:
        """
        Generate an insight using Claude based on user query and context data.

        Args:
            user_message: The user's question or request
            system_prompt: System instructions for Claude
            context_data: Optional dictionary containing campaign/keyword data
            conversation_history: Optional list of previous messages for context

        Returns:
            Claude's response as a string
        """
        try:
            # Build the messages list
            messages = []

            # Add conversation history if provided
            if conversation_history:
                messages.extend(conversation_history)

            # Build user message with context
            full_user_message = user_message
            if context_data:
                full_user_message = self._format_message_with_context(
                    user_message,
                    context_data
                )

            messages.append({
                "role": "user",
                "content": full_user_message
            })

            logger.info(f"Sending request to Claude API with {len(messages)} messages")

            # Call Claude API
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system_prompt,
                messages=messages
            )

            # Extract text from response
            response_text = response.content[0].text

            logger.info(f"Received response from Claude: {len(response_text)} characters")
            return response_text

        except anthropic.APIError as e:
            logger.error(f"Anthropic API error: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error generating insight: {str(e)}")
            raise

    async def stream_insight(
        self,
        user_message: str,
        system_prompt: str,
        context_data: Optional[Dict[str, Any]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None
    ):
        """
        Stream an insight using Claude for real-time responses.

        Args:
            user_message: The user's question or request
            system_prompt: System instructions for Claude
            context_data: Optional dictionary containing campaign/keyword data
            conversation_history: Optional list of previous messages for context

        Yields:
            Chunks of Claude's response as they arrive
        """
        try:
            # Build messages
            messages = []
            if conversation_history:
                messages.extend(conversation_history)

            full_user_message = user_message
            if context_data:
                full_user_message = self._format_message_with_context(
                    user_message,
                    context_data
                )

            messages.append({
                "role": "user",
                "content": full_user_message
            })

            logger.info("Starting streaming request to Claude API")

            # Stream response
            with self.client.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system_prompt,
                messages=messages
            ) as stream:
                for text in stream.text_stream:
                    yield text

            logger.info("Streaming response completed")

        except anthropic.APIError as e:
            logger.error(f"Anthropic API error during streaming: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error streaming insight: {str(e)}")
            raise

    def _format_message_with_context(
        self,
        message: str,
        context_data: Dict[str, Any]
    ) -> str:
        """
        Format user message with contextual data for Claude.

        CRITICAL: This method formats data in a way that makes it IMPOSSIBLE
        for Claude to miss the actual numbers. We provide metrics in a clear,
        labeled format at the TOP of the message.

        Args:
            message: Original user message
            context_data: Dictionary containing relevant data

        Returns:
            Formatted message string with context
        """
        import json

        context_parts = [message, "\n\n"]

        # ========================================================================
        # CRITICAL: FACILITY DATA AVAILABILITY WARNING (Most Important!)
        # ========================================================================
        # Alert Claude about facilities with NO data so it doesn't guess/hallucinate

        if context_data.get("facilities_with_no_data"):
            no_data_facilities = context_data["facilities_with_no_data"]
            context_parts.append("🚨" + "=" * 76 + "🚨\n")
            context_parts.append("⚠️  CRITICAL DATA AVAILABILITY WARNING  ⚠️\n")
            context_parts.append("🚨" + "=" * 76 + "🚨\n\n")
            context_parts.append(f"The following facilities have **NO DATA** for this time period:\n")
            for facility in no_data_facilities:
                context_parts.append(f"  ❌ {facility} - NO Google Ads data found\n")
            context_parts.append("\n")
            context_parts.append("**IMPORTANT INSTRUCTIONS:**\n")
            context_parts.append("- Do NOT report metrics for facilities with no data\n")
            context_parts.append("- Do NOT guess or attribute campaigns to these facilities\n")
            context_parts.append("- Do NOT use similar-sounding campaign names as substitutes\n")
            context_parts.append("- Clearly state that no data is available for these facilities\n")
            context_parts.append("- Only report on facilities that have actual data below\n\n")
            context_parts.append("=" * 80 + "\n\n")

        # Show facility data status if available
        if context_data.get("facility_data_availability"):
            context_parts.append("📊 **FACILITY DATA STATUS:**\n")
            for facility_name, status in context_data["facility_data_availability"].items():
                if status.get("has_data"):
                    context_parts.append(f"  ✅ {facility_name}: {status.get('campaign_count', 0)} campaigns found\n")
                else:
                    context_parts.append(f"  ❌ {facility_name}: NO DATA\n")
            context_parts.append("\n")

        # ========================================================================
        # CRITICAL: SUMMARY METRICS AT THE TOP (Most Important!)
        # ========================================================================

        # Check for Meta Ads data (nested in meta_data)
        if "meta_data" in context_data and context_data["meta_data"]:
            meta_data = context_data["meta_data"]
            summary = meta_data.get("summary", {})
            campaigns = meta_data.get("campaigns", [])
            ads = meta_data.get("ads", [])

            context_parts.append("=" * 80 + "\n")
            context_parts.append("📱 META ADS METRICS - USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")

            # Add date range prominently so Claude uses correct dates in response
            date_range = meta_data.get("date_range", {})
            if date_range:
                start_date = date_range.get("start", "")[:10]  # Get YYYY-MM-DD
                end_date = date_range.get("end", "")[:10]
                if start_date and end_date:
                    context_parts.append(f"📅 **DATA PERIOD: {start_date} to {end_date}**\n")
                    context_parts.append("⚠️ IMPORTANT: Use these EXACT dates when describing the time period.\n\n")

            context_parts.append("**OVERALL PERFORMANCE:**\n")
            context_parts.append(f"- Total Spend: ${summary.get('total_spend', 0):,.2f}\n")
            context_parts.append(f"- Total Leads: {summary.get('total_leads', 0)}\n")
            context_parts.append(f"- Cost Per Lead (CPL): ${summary.get('overall_cpl', 0) or 0:,.2f}\n")
            context_parts.append(f"- Total Impressions: {summary.get('total_impressions', 0):,}\n")
            context_parts.append(f"- Total Clicks: {summary.get('total_clicks', 0):,}\n")
            context_parts.append(f"- Click-Through Rate (CTR): {summary.get('overall_ctr', 0):.2f}%\n")
            context_parts.append(f"- CPM: ${summary.get('overall_cpm', 0):.2f}\n")
            context_parts.append(f"- Reach: {summary.get('total_reach', 0):,}\n")
            context_parts.append(f"- Frequency: {summary.get('overall_frequency', 0):.2f}\n")
            context_parts.append(f"- Campaigns: {summary.get('campaign_count', 0)}\n")
            context_parts.append(f"- Ads: {summary.get('ad_count', 0)}\n\n")

            # ========================================================================
            # ACCOUNT-LEVEL COMPARISON (for multi-account queries)
            # ========================================================================
            if campaigns:
                # Aggregate metrics by account
                from collections import defaultdict
                account_metrics = defaultdict(lambda: {
                    'spend': 0, 'impressions': 0, 'clicks': 0, 'reach': 0, 'leads': 0
                })

                for c in campaigns:
                    acc_id = c.get('account_id')
                    acc_name = c.get('account_name', 'Unknown')
                    if acc_id:
                        account_metrics[acc_id]['name'] = acc_name
                        account_metrics[acc_id]['spend'] += c.get('spend', 0)
                        account_metrics[acc_id]['impressions'] += c.get('impressions', 0)
                        account_metrics[acc_id]['clicks'] += c.get('clicks', 0)
                        account_metrics[acc_id]['reach'] += c.get('reach', 0)
                        account_metrics[acc_id]['leads'] += c.get('leads', 0)

                # Only show account comparison if multiple accounts
                if len(account_metrics) > 1:
                    context_parts.append("**📊 ACCOUNT COMPARISON (ALL ACCOUNTS RANKED BY CTR):**\n")
                    context_parts.append("| Rank | Account | Spend | Impressions | Clicks | CTR | CPM | Leads | CPL |\n")
                    context_parts.append("|------|---------|-------|-------------|--------|-----|-----|-------|-----|\n")

                    # Calculate derived metrics and sort by CTR
                    accounts_list = []
                    for acc_id, metrics in account_metrics.items():
                        spend = metrics['spend']
                        impr = metrics['impressions']
                        clicks = metrics['clicks']
                        leads = metrics['leads']

                        ctr = (clicks / impr * 100) if impr > 0 else 0
                        cpm = (spend / impr * 1000) if impr > 0 else 0
                        cpl = (spend / leads) if leads > 0 else 0

                        accounts_list.append({
                            'name': metrics['name'],
                            'spend': spend,
                            'impressions': impr,
                            'clicks': clicks,
                            'ctr': ctr,
                            'cpm': cpm,
                            'leads': leads,
                            'cpl': cpl
                        })

                    # Sort by CTR descending
                    accounts_list.sort(key=lambda x: x['ctr'], reverse=True)

                    for rank, acc in enumerate(accounts_list, 1):
                        cpl_str = f"${acc['cpl']:.2f}" if acc['cpl'] > 0 else "N/A"
                        context_parts.append(
                            f"| {rank} | {acc['name']} | ${acc['spend']:,.2f} | "
                            f"{acc['impressions']:,} | {acc['clicks']:,} | "
                            f"{acc['ctr']:.2f}% | ${acc['cpm']:.2f} | "
                            f"{acc['leads']} | {cpl_str} |\n"
                        )
                    context_parts.append("\n")

            # Add campaign details
            if campaigns:
                context_parts.append("**CAMPAIGN BREAKDOWN:**\n")
                for c in campaigns[:10]:
                    context_parts.append(f"- {c.get('name', 'Unknown')}: ")
                    context_parts.append(f"${c.get('spend', 0):.2f} spend, ")
                    context_parts.append(f"{c.get('leads', 0)} leads, ")
                    context_parts.append(f"CPL: ${c.get('cpl', 0) or 0:.2f}\n")
                context_parts.append("\n")

            # Add top ads
            if ads:
                context_parts.append("**TOP ADS BY SPEND:**\n")
                for a in ads[:10]:
                    context_parts.append(f"- {a.get('name', 'Unknown')}: ")
                    context_parts.append(f"${a.get('spend', 0):.2f} spend, ")
                    context_parts.append(f"{a.get('leads', 0)} leads, ")
                    context_parts.append(f"CTR: {a.get('ctr', 0):.2f}%\n")
                context_parts.append("\n")

            context_parts.append("⚠️ IMPORTANT: Use these EXACT values in your response.\n")
            context_parts.append("=" * 80 + "\n\n")

        # Check for Google Ads data in cross-platform context (google_data key)
        if "google_data" in context_data and context_data["google_data"]:
            google_data = context_data["google_data"]
            summary = google_data.get("summary", {})
            campaigns = google_data.get("campaign_performance", [])

            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 GOOGLE ADS METRICS - USE THESE EXACT VALUES\n")
            context_parts.append("=" * 80 + "\n\n")

            context_parts.append("**OVERALL GOOGLE ADS PERFORMANCE:**\n")
            context_parts.append(f"- Total Spend: ${summary.get('total_cost', 0):,.2f}\n")
            context_parts.append(f"- Total Conversions: {summary.get('total_conversions', 0):,.1f}\n")
            context_parts.append(f"- Total Impressions: {summary.get('total_impressions', 0):,}\n")
            context_parts.append(f"- Total Clicks: {summary.get('total_clicks', 0):,}\n")
            context_parts.append(f"- Click-Through Rate (CTR): {summary.get('overall_ctr', 0):.2f}%\n")
            context_parts.append(f"- Cost Per Conversion (CPA): ${summary.get('overall_cpa', 0):,.2f}\n")
            context_parts.append(f"- Return on Ad Spend (ROAS): {summary.get('overall_roas', 0):.2f}x\n")
            context_parts.append(f"- Conversion Value: ${summary.get('total_conversion_value', 0):,.2f}\n")
            context_parts.append(f"- Campaigns: {len(campaigns)}\n\n")

            # Add campaign breakdown
            if campaigns:
                context_parts.append("**GOOGLE ADS CAMPAIGN BREAKDOWN:**\n")
                for c in campaigns[:10]:
                    context_parts.append(f"- {c.get('campaign_name', 'Unknown')}: ")
                    context_parts.append(f"${c.get('cost', 0):,.2f} spend, ")
                    context_parts.append(f"{c.get('conversions', 0):.1f} conv, ")
                    context_parts.append(f"CPA: ${c.get('cpa', 0) or 0:,.2f}\n")
                context_parts.append("\n")

            context_parts.append("⚠️ IMPORTANT: Use these EXACT Google Ads values in your response.\n")
            context_parts.append("=" * 80 + "\n\n")

        # Check for Google Ads summary (existing behavior - for non-cross-platform queries)
        elif "summary" in context_data and "meta_data" not in context_data:
            summary = context_data["summary"]
            context_parts.append("=" * 80 + "\n")
            context_parts.append("📊 KEY METRICS - USE THESE EXACT VALUES IN YOUR RESPONSE\n")
            context_parts.append("=" * 80 + "\n\n")

            context_parts.append("**CAMPAIGN PERFORMANCE:**\n")
            context_parts.append(f"- Total Impressions: {summary.get('total_impressions', 0):,}\n")
            context_parts.append(f"- Total Clicks: {summary.get('total_clicks', 0):,}\n")
            context_parts.append(f"- Click-Through Rate (CTR): {summary.get('overall_ctr', 0):.2f}%\n")
            context_parts.append(f"- Total Conversions: {summary.get('total_conversions', 0)}\n")
            context_parts.append(f"- Total Cost: ${summary.get('total_cost', 0):,.2f}\n")
            context_parts.append(f"- Conversion Value: ${summary.get('total_conversion_value', 0):,.2f}\n")
            context_parts.append(f"- Return on Ad Spend (ROAS): {summary.get('overall_roas', 0):.2f}x\n")
            context_parts.append(f"- Cost per Conversion: ${summary.get('cost_per_conversion', 0):,.2f}\n")
            context_parts.append(f"- Average Cost per Click (CPC): ${summary.get('average_cpc', 0):.2f}\n\n")

            context_parts.append("⚠️ IMPORTANT: These are the ONLY metrics you should reference.\n")
            context_parts.append("⚠️ Do NOT generate or estimate any other numbers.\n\n")
            context_parts.append("=" * 80 + "\n\n")

        # ========================================================================
        # Additional Context (CRM, Calls, Keywords, etc.)
        # ========================================================================

        # Add CRM data if present
        if "crm_data" in context_data:
            crm = context_data["crm_data"]
            context_parts.append("**CRM & LEAD DATA:**\n")
            context_parts.append(f"- Total Leads: {crm.get('total_leads', 0)}\n")
            context_parts.append(f"- VOB Verified: {crm.get('vob_verified', 0)}\n")
            context_parts.append(f"- VOB Rate: {crm.get('vob_rate', 0):.1f}%\n")
            context_parts.append(f"- Admitted: {crm.get('admitted', 0)}\n")
            context_parts.append(f"- Admission Rate: {crm.get('admission_rate', 0):.1f}%\n\n")

        # Add call data if present
        if "call_data" in context_data:
            calls = context_data["call_data"]
            context_parts.append("**CALL TRACKING DATA:**\n")
            context_parts.append(f"- Total Calls: {calls.get('total_calls', 0)}\n")
            context_parts.append(f"- Average Call Duration: {calls.get('avg_duration_seconds', 0):.1f} seconds\n")

            # State-level call metrics (sorted by avg duration)
            if "state_metrics" in calls and calls["state_metrics"]:
                context_parts.append("\n**CALL DURATION BY STATE (sorted by avg duration):**\n")
                for state_data in calls["state_metrics"][:10]:  # Top 10 states
                    state = state_data.get('state', 'Unknown')
                    call_count = state_data.get('call_count', 0)
                    avg_duration = state_data.get('avg_duration_seconds', 0)
                    context_parts.append(
                        f"  • {state}: {call_count} calls, "
                        f"avg duration {avg_duration:.1f} seconds\n"
                    )
                context_parts.append("\n")

            # City-level call metrics
            if "city_metrics" in calls and calls["city_metrics"]:
                context_parts.append("**TOP CITIES BY CALL VOLUME:**\n")
                for city_data in calls["city_metrics"][:5]:  # Top 5 cities
                    city = city_data.get('city', 'Unknown')
                    state = city_data.get('state', '')
                    call_count = city_data.get('call_count', 0)
                    avg_duration = city_data.get('avg_duration_seconds', 0)
                    context_parts.append(
                        f"  • {city}, {state}: {call_count} calls, "
                        f"avg duration {avg_duration:.1f} seconds\n"
                    )
                context_parts.append("\n")

            if "call_outcomes" in calls:
                context_parts.append("**CALL OUTCOMES:**\n")
                for outcome, count in calls["call_outcomes"].items():
                    context_parts.append(f"  • {outcome}: {count}\n")
            context_parts.append("\n")

        # Add search term data if present (what users actually searched for)
        if "search_term_performance" in context_data:
            search_terms = context_data["search_term_performance"]
            if search_terms:
                context_parts.append("=" * 80 + "\n")
                context_parts.append("🔍 **SEARCH TERM PERFORMANCE DATA**\n")
                context_parts.append("=" * 80 + "\n")
                context_parts.append("(These are the actual queries users searched on Google)\n\n")
                context_parts.append(f"- Total Unique Search Terms: {len(search_terms)}\n")

                # Calculate aggregate metrics
                total_clicks = sum(st.get('clicks', 0) for st in search_terms)
                total_cost = sum(st.get('cost', 0) for st in search_terms)
                total_conversions = sum(st.get('conversions', 0) for st in search_terms)
                total_impressions = sum(st.get('impressions', 0) for st in search_terms)

                context_parts.append(f"- Total Clicks: {total_clicks:,}\n")
                context_parts.append(f"- Total Cost: ${total_cost:,.2f}\n")
                context_parts.append(f"- Total Conversions: {total_conversions:.1f}\n")
                context_parts.append(f"- Total Impressions: {total_impressions:,}\n\n")

                # Top search terms by cost (highest spend)
                top_by_cost = sorted(search_terms, key=lambda x: x.get('cost', 0), reverse=True)[:20]
                context_parts.append("**TOP 20 SEARCH TERMS BY COST (Highest Spend):**\n")
                context_parts.append("| Search Term | Clicks | Cost | Conv | CPA | Action |\n")
                context_parts.append("|-------------|--------|------|------|-----|--------|\n")
                for st in top_by_cost:
                    term = st.get('search_term', 'N/A')[:50]  # Truncate long terms
                    clicks = st.get('clicks', 0)
                    cost = st.get('cost', 0)
                    conv = st.get('conversions', 0)
                    cpa = f"${st.get('cpa'):.2f}" if st.get('cpa') else "N/A"
                    action = "✅ KEEP" if conv > 0 else "🚨 REVIEW"
                    context_parts.append(f"| {term} | {clicks} | ${cost:.2f} | {conv:.1f} | {cpa} | {action} |\n")
                context_parts.append("\n")

                # Search terms with conversions (performers)
                with_conversions = [st for st in search_terms if st.get('conversions', 0) > 0]
                if with_conversions:
                    top_converters = sorted(with_conversions, key=lambda x: x.get('conversions', 0), reverse=True)[:10]
                    context_parts.append("**TOP CONVERTING SEARCH TERMS (These Work!):**\n")
                    for st in top_converters:
                        term = st.get('search_term', 'N/A')
                        conv = st.get('conversions', 0)
                        cost = st.get('cost', 0)
                        cpa = cost / conv if conv > 0 else 0
                        context_parts.append(f"  ✅ [{term}]: {conv:.1f} conversions, ${cost:.2f} cost, CPA: ${cpa:.2f}\n")
                    context_parts.append("\n")

                # Search terms with 0 conversions but high cost (wasteful)
                zero_conv = [st for st in search_terms if st.get('conversions', 0) == 0 and st.get('cost', 0) > 10]
                if zero_conv:
                    worst_performers = sorted(zero_conv, key=lambda x: x.get('cost', 0), reverse=True)[:15]
                    context_parts.append("**🚨 WASTEFUL SEARCH TERMS (0 Conversions, High Cost - Add as Negative Keywords!):**\n")
                    for st in worst_performers:
                        term = st.get('search_term', 'N/A')
                        clicks = st.get('clicks', 0)
                        cost = st.get('cost', 0)
                        context_parts.append(f"  🚨 [{term}]: ${cost:.2f} wasted, {clicks} clicks, 0 conversions\n")
                    context_parts.append("\n")

                context_parts.append("=" * 80 + "\n\n")

        # Add keyword data if present
        if "keyword_performance" in context_data:
            keywords = context_data["keyword_performance"]
            if keywords:
                context_parts.append("**KEYWORD PERFORMANCE:**\n")
                context_parts.append(f"- Total Keywords Analyzed: {len(keywords)}\n\n")

                # Show top 10 keywords by clicks
                top_keywords_clicks = sorted(keywords, key=lambda k: k.get('clicks', 0), reverse=True)[:10]
                if top_keywords_clicks:
                    context_parts.append("**Top 10 Keywords by Clicks:**\n")
                    for kw in top_keywords_clicks:
                        # Get CPA from database field, or calculate if needed
                        cpa = kw.get('cost_per_conversion')
                        if not cpa and kw.get('conversions', 0) > 0 and kw.get('cost', 0) > 0:
                            cpa = kw.get('cost') / kw.get('conversions')
                        cpa_str = f"${cpa:.2f}" if cpa else "N/A"
                        context_parts.append(
                            f"  • {kw.get('keyword_text', 'N/A')}: "
                            f"{kw.get('clicks', 0)} clicks, "
                            f"{kw.get('conversions', 0):.1f} conversions, "
                            f"CPA: {cpa_str}, "
                            f"QS: {kw.get('quality_score', 'N/A')}\n"
                        )
                    context_parts.append("\n")

                # Show top 10 keywords by BEST cost per conversion (lowest CPA)
                keywords_with_cpa = [k for k in keywords if k.get('cost_per_conversion') and k.get('cost_per_conversion') > 0]
                if keywords_with_cpa:
                    top_keywords_cpa = sorted(keywords_with_cpa, key=lambda k: k.get('cost_per_conversion', float('inf')))[:10]
                    context_parts.append("**Top 10 Keywords by BEST Cost Per Conversion (Lowest CPA):**\n")
                    for kw in top_keywords_cpa:
                        context_parts.append(
                            f"  • {kw.get('keyword_text', 'N/A')}: "
                            f"CPA: ${kw.get('cost_per_conversion', 0):.2f}, "
                            f"{kw.get('conversions', 0)} conversions, "
                            f"{kw.get('clicks', 0)} clicks, "
                            f"QS: {kw.get('quality_score', 'N/A')}\n"
                        )
                    context_parts.append("\n")

                # Show top 10 keywords by conversions
                keywords_with_conv = [k for k in keywords if k.get('conversions', 0) > 0]
                if keywords_with_conv:
                    top_keywords_conv = sorted(keywords_with_conv, key=lambda k: k.get('conversions', 0), reverse=True)[:10]
                    context_parts.append("**Top 10 Keywords by Conversions:**\n")
                    for kw in top_keywords_conv:
                        # Get CPA from database field, or calculate if needed
                        cpa = kw.get('cost_per_conversion')
                        if not cpa and kw.get('conversions', 0) > 0 and kw.get('cost', 0) > 0:
                            cpa = kw.get('cost') / kw.get('conversions')
                        cpa_str = f"${cpa:.2f}" if cpa else "N/A"
                        context_parts.append(
                            f"  • {kw.get('keyword_text', 'N/A')}: "
                            f"{kw.get('conversions', 0):.1f} conversions, "
                            f"CPA: {cpa_str}, "
                            f"{kw.get('clicks', 0)} clicks\n"
                        )
                context_parts.append("\n")

        # Add campaign/ad group details if present
        # IMPORTANT: Prioritize google_ads_data if it contains ad group data (has ad_group_id)
        campaign_data = None
        google_ads_data = context_data.get("google_ads_data")
        campaign_performance_data = context_data.get("campaign_performance")

        # Check if google_ads_data contains ad group level data
        if google_ads_data and len(google_ads_data) > 0 and 'ad_group_id' in google_ads_data[0]:
            campaign_data = google_ads_data  # Use ad group data
        else:
            # Otherwise use campaign performance or google_ads_data (campaign level)
            campaign_data = campaign_performance_data or google_ads_data

        if campaign_data:
            # Check if this is ad group data (has ad_group_id) or campaign data
            if campaign_data and len(campaign_data) > 0 and 'ad_group_id' in campaign_data[0]:
                # ============================================================================
                # AD GROUP LEVEL DATA - Critical for "What Worked/Didn't Work" questions
                # ============================================================================
                context_parts.append("=" * 80 + "\n")
                context_parts.append("**📊 AD GROUP PERFORMANCE BREAKDOWN**\n")
                context_parts.append("=" * 80 + "\n")
                context_parts.append(f"Total Ad Groups: {len(campaign_data)}\n\n")

                # Sort by ROAS descending (best first) for "what worked"
                by_roas = sorted(campaign_data, key=lambda x: x.get('roas', 0), reverse=True)

                # Sort by ROAS ascending (worst first) for "what didn't work"
                worst_by_roas = sorted(campaign_data, key=lambda x: x.get('roas', 0))

                # Top performers
                context_parts.append("**✅ TOP PERFORMING AD GROUPS (by ROAS - Highest Return):**\n")
                for i, ag in enumerate(by_roas[:5], 1):  # Top 5
                    roas_str = f"{ag.get('roas', 0):.2f}x" if ag.get('roas') is not None else "N/A"
                    cpa_str = f"${ag.get('cpa', 0):.2f}" if ag.get('cpa') and ag.get('cpa') > 0 else "N/A"
                    context_parts.append(
                        f"{i}. Ad Group: {ag.get('ad_group_name', 'N/A')} "
                        f"(Campaign: {ag.get('campaign_name', 'N/A')})\n"
                        f"   Clicks: {ag.get('clicks', 0)}, Conversions: {ag.get('conversions', 0):.1f}, "
                        f"Cost: ${ag.get('cost', 0):,.2f}, ROAS: {roas_str}, CPA: {cpa_str}\n\n"
                    )

                # Bottom performers
                context_parts.append("**🚨 WORST PERFORMING AD GROUPS (by ROAS - Lowest Return):**\n")
                for i, ag in enumerate(worst_by_roas[:5], 1):  # Bottom 5
                    roas_str = f"{ag.get('roas', 0):.2f}x" if ag.get('roas') is not None else "N/A"
                    cpa_str = f"${ag.get('cpa', 0):.2f}" if ag.get('cpa') and ag.get('cpa') > 0 else "N/A"
                    context_parts.append(
                        f"{i}. Ad Group: {ag.get('ad_group_name', 'N/A')} "
                        f"(Campaign: {ag.get('campaign_name', 'N/A')})\n"
                        f"   Clicks: {ag.get('clicks', 0)}, Conversions: {ag.get('conversions', 0):.1f}, "
                        f"Cost: ${ag.get('cost', 0):,.2f}, ROAS: {roas_str}, CPA: {cpa_str}\n\n"
                    )

                # All ad groups for reference
                context_parts.append("**📋 ALL AD GROUPS (for reference, sorted by ROAS):**\n")
                for ag in by_roas:
                    roas_str = f"{ag.get('roas', 0):.2f}x" if ag.get('roas') is not None else "N/A"
                    cpa_str = f"${ag.get('cpa', 0):.2f}" if ag.get('cpa') and ag.get('cpa') > 0 else "N/A"
                    context_parts.append(
                        f"  • {ag.get('ad_group_name', 'N/A')}: "
                        f"Clicks={ag.get('clicks', 0)}, Conversions={ag.get('conversions', 0):.1f}, "
                        f"Cost=${ag.get('cost', 0):,.2f}, ROAS={roas_str}, CPA={cpa_str}\n"
                    )
                context_parts.append("\n" + "=" * 80 + "\n\n")
            else:
                # Campaign level data - aggregate by campaign and calculate conversion rates
                from collections import defaultdict
                campaign_aggregates = defaultdict(lambda: {
                    'impressions': 0,
                    'clicks': 0,
                    'conversions': 0,
                    'cost': 0,
                    'conversion_value': 0
                })

                for record in campaign_data:
                    campaign_id = record.get('campaign_id')
                    campaign_name = record.get('campaign_name', 'Unknown')
                    facility_owner = record.get('_facility_owner', 'Unknown')
                    campaign_aggregates[campaign_id]['name'] = campaign_name
                    campaign_aggregates[campaign_id]['facility_owner'] = facility_owner
                    campaign_aggregates[campaign_id]['customer_id'] = record.get('customer_id', '')
                    campaign_aggregates[campaign_id]['impressions'] += record.get('impressions', 0)
                    campaign_aggregates[campaign_id]['clicks'] += record.get('clicks', 0)
                    campaign_aggregates[campaign_id]['conversions'] += record.get('conversions', 0)
                    campaign_aggregates[campaign_id]['cost'] += record.get('cost', 0)
                    campaign_aggregates[campaign_id]['conversion_value'] += record.get('conversion_value', 0)

                # Calculate derived metrics and sort by conversion rate
                campaigns_list = []
                for campaign_id, metrics in campaign_aggregates.items():
                    clicks = metrics['clicks']
                    conversions = metrics['conversions']
                    cost = metrics['cost']
                    conversion_value = metrics['conversion_value']

                    conversion_rate = (conversions / clicks * 100) if clicks > 0 else 0
                    ctr = (clicks / metrics['impressions'] * 100) if metrics['impressions'] > 0 else 0
                    cpa = (cost / conversions) if conversions > 0 else 0
                    roas = (conversion_value / cost) if cost > 0 else 0

                    campaigns_list.append({
                        'name': metrics['name'],
                        'facility_owner': metrics.get('facility_owner', 'Unknown'),
                        'customer_id': metrics.get('customer_id', ''),
                        'conversion_rate': conversion_rate,
                        'conversions': conversions,
                        'clicks': clicks,
                        'impressions': metrics['impressions'],
                        'cost': cost,
                        'ctr': ctr,
                        'cpa': cpa,
                        'roas': roas
                    })

                # Sort by conversion rate (descending)
                campaigns_list.sort(key=lambda x: x['conversion_rate'], reverse=True)

                context_parts.append("**CAMPAIGN PERFORMANCE (sorted by CONVERSION RATE - HIGHEST FIRST):**\n")
                context_parts.append(f"- Total Campaigns: {len(campaigns_list)}\n\n")

                for i, camp in enumerate(campaigns_list[:20], 1):  # Show top 20
                    facility_tag = f" [FACILITY: {camp['facility_owner']}]" if camp.get('facility_owner') and camp['facility_owner'] != 'Unknown' else ""
                    context_parts.append(
                        f"{i}. **{camp['name']}**{facility_tag}\n"
                        f"   - OWNER: {camp.get('facility_owner', 'Unknown')} (customer_id: {camp.get('customer_id', 'N/A')})\n"
                        f"   - Conversion Rate: {camp['conversion_rate']:.2f}%\n"
                        f"   - Conversions: {camp['conversions']:.0f} from {camp['clicks']:,} clicks\n"
                        f"   - CTR: {camp['ctr']:.2f}%\n"
                        f"   - Impressions: {camp['impressions']:,}\n"
                        f"   - Cost: ${camp['cost']:,.2f}\n"
                        f"   - Cost per Conversion: ${camp['cpa']:,.2f}\n"
                        f"   - ROAS: {camp['roas']:.2f}x\n\n"
                    )

                context_parts.append("\n")

                # Also provide daily/weekly trend data for time-series analysis
                if campaign_data and len(campaign_data) > 3:  # Only if we have meaningful temporal data
                    from datetime import datetime, timedelta
                    from collections import defaultdict

                    # Group by campaign and week
                    weekly_data = defaultdict(lambda: defaultdict(lambda: {
                        'impressions': 0,
                        'clicks': 0,
                        'conversions': 0,
                        'cost': 0,
                        'conversion_value': 0,
                        'dates': []
                    }))

                    for record in campaign_data:
                        campaign_name = record.get('campaign_name', 'Unknown')
                        date_str = record.get('date')

                        if date_str:
                            # Parse date and determine week number
                            if isinstance(date_str, str):
                                record_date = datetime.fromisoformat(date_str.replace('Z', '+00:00')).date()
                            else:
                                record_date = date_str

                            # Calculate week number from start date
                            start_date = min(datetime.fromisoformat(r.get('date').replace('Z', '+00:00')).date()
                                           if isinstance(r.get('date'), str) else r.get('date')
                                           for r in campaign_data if r.get('date'))
                            week_num = ((record_date - start_date).days // 7) + 1

                            weekly_data[campaign_name][week_num]['impressions'] += record.get('impressions', 0)
                            weekly_data[campaign_name][week_num]['clicks'] += record.get('clicks', 0)
                            weekly_data[campaign_name][week_num]['conversions'] += record.get('conversions', 0)
                            weekly_data[campaign_name][week_num]['cost'] += record.get('cost', 0)
                            weekly_data[campaign_name][week_num]['conversion_value'] += record.get('conversion_value', 0)
                            weekly_data[campaign_name][week_num]['dates'].append(record_date)

                    # Display week-over-week data
                    context_parts.append("**WEEKLY PERFORMANCE TRENDS (for time-series analysis):**\n\n")

                    for campaign_name in sorted(weekly_data.keys()):
                        weeks = sorted(weekly_data[campaign_name].keys())
                        if len(weeks) > 1:  # Only show if multiple weeks
                            context_parts.append(f"**{campaign_name}:**\n")

                            for week_num in weeks:
                                week_data = weekly_data[campaign_name][week_num]
                                clicks = week_data['clicks']
                                conversions = week_data['conversions']
                                cost = week_data['cost']

                                conv_rate = (conversions / clicks * 100) if clicks > 0 else 0
                                cpa = (cost / conversions) if conversions > 0 else 0

                                date_range = f"{min(week_data['dates'])} to {max(week_data['dates'])}"

                                context_parts.append(
                                    f"  Week {week_num} ({date_range}): "
                                    f"{conversions:.0f} conv, {clicks:,} clicks, "
                                    f"{conv_rate:.2f}% conv rate, "
                                    f"${cost:,.2f} spend, ${cpa:,.2f} CPA\n"
                                )

                            # Calculate week-over-week change
                            if len(weeks) >= 2:
                                first_week = weekly_data[campaign_name][weeks[0]]
                                last_week = weekly_data[campaign_name][weeks[-1]]

                                first_conv_rate = (first_week['conversions'] / first_week['clicks'] * 100) if first_week['clicks'] > 0 else 0
                                last_conv_rate = (last_week['conversions'] / last_week['clicks'] * 100) if last_week['clicks'] > 0 else 0

                                conv_rate_change = last_conv_rate - first_conv_rate
                                trend = "📈 IMPROVING" if conv_rate_change > 0 else "📉 DECLINING" if conv_rate_change < 0 else "→ STABLE"

                                context_parts.append(
                                    f"  **Trend:** {trend} "
                                    f"(Week 1: {first_conv_rate:.2f}% → Week {weeks[-1]}: {last_conv_rate:.2f}%, "
                                    f"Change: {conv_rate_change:+.2f}pp)\n\n"
                                )

                    context_parts.append("\n")

        # Add query understanding if present
        if "query_understanding" in context_data:
            qu = context_data["query_understanding"]
            context_parts.append("**QUERY CONTEXT:**\n")
            context_parts.append(f"- Date Range: {qu.get('date_range', 'N/A')}\n")
            context_parts.append(f"- Report Type: {qu.get('report_type', 'N/A')}\n")
            if qu.get('facilities_requested'):
                context_parts.append(f"- Facilities: {', '.join(qu['facilities_requested'])}\n")
            context_parts.append("\n")

        context_parts.append("=" * 80 + "\n")
        context_parts.append("⚠️ REMINDER: Use ONLY the metrics shown above. Do not generate any other numbers.\n")
        context_parts.append("=" * 80 + "\n")

        return "".join(context_parts)

    def validate_connection(self) -> bool:
        """
        Validate that the Claude API connection is working.

        Returns:
            True if connection successful, False otherwise
        """
        try:
            # Simple test message
            response = self.client.messages.create(
                model=self.model,
                max_tokens=50,
                messages=[{
                    "role": "user",
                    "content": "Hello"
                }]
            )
            logger.info("Claude API connection validated successfully")
            return True
        except Exception as e:
            logger.error(f"Claude API connection validation failed: {str(e)}")
            return False
