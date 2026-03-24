"""
Analyst Tool Definitions and Executor for Agentic AI Analyst.

Defines the tools Claude can call to fetch marketing data, and the
executor that maps tool calls to existing data fetchers with
multi-tenant isolation.
"""

import json
from datetime import datetime, date, timedelta
from typing import Any, Dict, List, Optional

from loguru import logger
from sqlalchemy.orm import Session

from app.llm.facility_registry import FacilityRegistry, Platform


# ---------------------------------------------------------------------------
# Tool Definitions (Anthropic tools format)
# ---------------------------------------------------------------------------

ANALYST_TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "fetch_google_ads_data",
        "description": (
            "Fetch Google Ads performance data for a facility including campaigns, "
            "keywords, search terms, call tracking, conversion actions/goals "
            "(e.g. Approved VOB, Admits), CRM leads, geographic breakdowns, "
            "and Salesforce data. Always specify a date range."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "facility_name": {
                    "type": "string",
                    "description": (
                        "Name of the facility to fetch data for. "
                        "If omitted, fetches data for all available accounts."
                    ),
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date in YYYY-MM-DD format.",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date in YYYY-MM-DD format.",
                },
                "metrics_focus": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Which data to include. Options: 'keywords', 'search_terms', "
                        "'calls', 'geographic', 'crm', 'salesforce', 'ads', "
                        "'conversions', 'vob', 'admits', 'insurance', "
                        "'ga4', 'ctm', 'cross_attribution', 'campaign_catalog'. "
                        "Defaults to ['keywords', 'ads', 'conversions']. "
                        "Use 'conversions' for Google Ads goal/conversion action data "
                        "(Approved VOB, Admits, Phone Calls, etc.). "
                        "Use 'campaign_catalog' to get the full list of ALL campaigns "
                        "in the account with their current configuration (status, budget, "
                        "bidding strategy, channel type) — includes campaigns with zero "
                        "activity. Essential when the user asks 'what campaigns exist?', "
                        "'list all campaigns', or 'show paused campaigns'."
                    ),
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "fetch_meta_ads_data",
        "description": (
            "Fetch Meta (Facebook/Instagram) Ads performance data for a facility "
            "including campaigns, ad sets, ads, daily trends, demographics, "
            "creatives, and admission attribution."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "facility_name": {
                    "type": "string",
                    "description": (
                        "Name of the facility to fetch data for. "
                        "If omitted, fetches data for all available accounts."
                    ),
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date in YYYY-MM-DD format.",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date in YYYY-MM-DD format.",
                },
                "include_demographics": {
                    "type": "boolean",
                    "description": "Include age x gender breakdown. Default true.",
                },
                "include_creatives": {
                    "type": "boolean",
                    "description": "Include creative content analysis. Default true.",
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "fetch_ga4_website_data",
        "description": (
            "Fetch Google Analytics 4 website data including sessions, "
            "page views, bounce rates, landing pages, and traffic sources."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "facility_name": {
                    "type": "string",
                    "description": "Name of the facility.",
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date in YYYY-MM-DD format.",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date in YYYY-MM-DD format.",
                },
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "search_call_notes",
        "description": (
            "Search call transcripts and notes using semantic similarity "
            "to find patterns in admissions barriers, call outcomes, and "
            "patient conversations."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Semantic search query for call notes.",
                },
                "days": {
                    "type": "integer",
                    "description": "Search last N days of call notes. Default 180.",
                },
                "admitted_filter": {
                    "type": "boolean",
                    "description": (
                        "Filter by admission status: true=admitted only, "
                        "false=not admitted only, omit=all."
                    ),
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_available_ad_accounts",
        "description": (
            "List all advertising accounts available to this organization with their "
            "platform connections (Google Ads, Meta Ads, GA4). Use this when "
            "the user's query is ambiguous about which account to pull data from."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
]


def get_analyst_tool_definitions() -> List[Dict[str, Any]]:
    """Return a copy of tool definitions for the Anthropic API."""
    return list(ANALYST_TOOL_DEFINITIONS)


# ---------------------------------------------------------------------------
# Tool Executor
# ---------------------------------------------------------------------------

class AnalystToolExecutor:
    """
    Executes tool calls from Claude's agentic responses.

    Wraps existing data fetchers with multi-tenant isolation.
    Each tool call is validated for org-scoping before execution.
    """

    def __init__(
        self,
        db: Session,
        organization_id: str,
        user_id: int,
        accessible_meta_accounts: Optional[List[str]] = None,
        user_type: str = "saas",
    ):
        self.db = db
        self.organization_id = organization_id
        self.user_id = user_id
        self.accessible_meta_accounts = accessible_meta_accounts
        self.user_type = user_type
        self.fetched_summaries: List[Dict[str, Any]] = []

        # Initialize registry (lazy — loads from DB on first use)
        self.registry = FacilityRegistry.get_instance(
            db, organization_id=organization_id
        )

        # Data fetchers are initialized lazily to avoid import overhead
        self._google_fetcher = None
        self._meta_fetcher = None
        self._ga4_fetcher = None
        self._rag_service = None

    @property
    def google_fetcher(self):
        if self._google_fetcher is None:
            from app.llm.data_fetcher import EnhancedDataFetcher
            self._google_fetcher = EnhancedDataFetcher(
                self.db, organization_id=self.organization_id
            )
        return self._google_fetcher

    @property
    def meta_fetcher(self):
        if self._meta_fetcher is None:
            from app.llm.meta_data_fetcher import MetaDataFetcher
            self._meta_fetcher = MetaDataFetcher(
                self.db, organization_id=self.organization_id
            )
        return self._meta_fetcher

    @property
    def ga4_fetcher(self):
        if self._ga4_fetcher is None:
            from app.llm.ga4_fetcher import GA4DataFetcher
            self._ga4_fetcher = GA4DataFetcher(
                self.db, organization_id=self.organization_id
            )
        return self._ga4_fetcher

    @property
    def rag_service(self):
        if self._rag_service is None:
            from app.llm.rag_service import RAGService
            self._rag_service = RAGService()
        return self._rag_service

    async def execute(self, tool_use_blocks: List) -> List[Dict[str, Any]]:
        """
        Execute tool calls and return tool_result content blocks.

        Args:
            tool_use_blocks: List of tool_use content blocks from Claude's response.

        Returns:
            List of tool_result dicts ready for the Anthropic messages API.
        """
        results = []
        for block in tool_use_blocks:
            tool_name = block.name
            tool_input = block.input
            tool_id = block.id

            logger.info(
                f"Executing tool '{tool_name}' for org={self.organization_id} "
                f"user={self.user_id}"
            )

            try:
                result_content = await self._execute_one(tool_name, tool_input)
                results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_id,
                    "content": result_content,
                })
            except Exception as e:
                logger.error(f"Tool '{tool_name}' failed: {e}")
                results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_id,
                    "content": f"Error executing {tool_name}: {str(e)}",
                    "is_error": True,
                })

        return results

    async def _execute_one(self, name: str, params: Dict[str, Any]) -> str:
        """Route to the appropriate tool handler and return result as string."""
        handlers = {
            "fetch_google_ads_data": self._handle_google_ads,
            "fetch_meta_ads_data": self._handle_meta_ads,
            "fetch_ga4_website_data": self._handle_ga4,
            "search_call_notes": self._handle_call_notes,
            "get_available_ad_accounts": self._handle_get_ad_accounts,
        }

        handler = handlers.get(name)
        if not handler:
            return f"Unknown tool: {name}"

        return await handler(params)

    # ----- Tool Handlers -----

    async def _handle_google_ads(self, params: Dict[str, Any]) -> str:
        """Fetch Google Ads data with org-scoping."""
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        facility_name = params.get("facility_name")
        metrics_focus = params.get("metrics_focus", ["keywords", "ads", "conversions"])

        # Resolve facility to org-scoped campaign/customer IDs
        campaign_ids = None
        customer_ids = None

        if facility_name:
            match = self.registry.find_facility_smart(
                facility_name, platform=Platform.GOOGLE
            )
            if not match:
                return (
                    f"No Google Ads account found matching '{facility_name}'. "
                    f"Use the get_available_ad_accounts tool to see available accounts."
                )
            mapping, confidence = match
            campaign_ids = mapping.google_campaign_ids or None
            customer_ids = mapping.google_customer_ids or None
        else:
            # No facility specified — use org-level scoping
            customer_ids = self._get_org_google_customer_ids()

        data = await self.google_fetcher.fetch_comprehensive_data(
            campaign_ids=campaign_ids,
            customer_ids=customer_ids,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=metrics_focus,
        )

        # Fetch campaign catalog when explicitly requested
        if 'campaign_catalog' in metrics_focus:
            catalog = await self.google_fetcher.fetch_campaign_catalog(
                customer_ids=customer_ids,
            )
            if catalog:
                data['campaign_catalog'] = catalog

        summary = data.get("summary", {})
        self.fetched_summaries.append({
            "tool": "fetch_google_ads_data",
            "platform": "google",
            "date_range": {"start": str(start_date), "end": str(end_date)},
            "summary": summary,
        })

        return _format_data_for_claude(data, "Google Ads")

    async def _handle_meta_ads(self, params: Dict[str, Any]) -> str:
        """Fetch Meta Ads data with org-scoping."""
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        facility_name = params.get("facility_name")
        include_demographics = params.get("include_demographics", True)
        include_creatives = params.get("include_creatives", True)

        # Resolve facility to org-scoped account IDs
        account_ids = None

        if facility_name:
            match = self.registry.find_facility_smart(
                facility_name, platform=Platform.META
            )
            if not match:
                return (
                    f"No Meta Ads account found matching '{facility_name}'. "
                    f"Use the get_available_ad_accounts tool to see available accounts."
                )
            mapping, confidence = match
            account_ids = mapping.meta_account_ids or None
        else:
            # Use org-level or provided accessible accounts
            account_ids = self.accessible_meta_accounts

        # MetaDataFetcher uses datetime, not date
        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())

        data = self.meta_fetcher.fetch_comprehensive_data(
            account_ids=account_ids,
            start_date=start_dt,
            end_date=end_dt,
            include_demographics=include_demographics,
            include_creatives=include_creatives,
        )

        summary = data.get("summary", {})
        self.fetched_summaries.append({
            "tool": "fetch_meta_ads_data",
            "platform": "meta",
            "date_range": {"start": str(start_date), "end": str(end_date)},
            "summary": summary,
        })

        return _format_data_for_claude(data, "Meta Ads")

    async def _handle_ga4(self, params: Dict[str, Any]) -> str:
        """Fetch GA4 website data with org-scoping."""
        start_date = _parse_date(params["start_date"])
        end_date = _parse_date(params["end_date"])
        facility_name = params.get("facility_name")

        customer_ids = None
        if facility_name:
            match = self.registry.find_facility_smart(
                facility_name, platform=Platform.GOOGLE
            )
            if match:
                mapping, _ = match
                customer_ids = [int(cid) for cid in mapping.google_customer_ids] if mapping.google_customer_ids else None

        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())

        data = self.ga4_fetcher.fetch_comprehensive_ga4_data(
            customer_ids=customer_ids,
            start_date=start_dt,
            end_date=end_dt,
        )

        self.fetched_summaries.append({
            "tool": "fetch_ga4_website_data",
            "platform": "ga4",
            "date_range": {"start": str(start_date), "end": str(end_date)},
        })

        return _format_data_for_claude(data, "GA4 Website")

    async def _handle_call_notes(self, params: Dict[str, Any]) -> str:
        """Search call notes with org-scoping."""
        query = params["query"]
        days = params.get("days", 180)
        admitted_filter = params.get("admitted_filter")

        results = await self.rag_service.semantic_search(
            db=self.db,
            query=query,
            top_k=30,
            days=days,
            admitted_filter=admitted_filter,
            organization_id=self.organization_id,
        )

        self.fetched_summaries.append({
            "tool": "search_call_notes",
            "results_count": len(results),
            "query": query,
        })

        if not results:
            return f"No call notes found matching '{query}' in the last {days} days."

        # Format results for Claude
        lines = [f"## Call Notes Search Results ({len(results)} matches)\n"]
        for r in results[:20]:  # Cap at 20 for context window
            admitted = "Admitted" if r.get("admitted") else "Not admitted"
            similarity = r.get("similarity", 0)
            lines.append(
                f"- [{admitted}] (similarity: {similarity:.2f}) "
                f"{r.get('call_note', 'N/A')[:500]}"
            )
            if r.get("campaign"):
                lines.append(f"  Campaign: {r['campaign']}")

        return "\n".join(lines)

    async def _handle_get_ad_accounts(self, params: Dict[str, Any]) -> str:
        """List available facilities for this org."""
        # get_available_accounts_for_parser only handles GOOGLE or META individually
        google_accounts = self.registry.get_available_accounts_for_parser(Platform.GOOGLE)
        meta_accounts = self.registry.get_available_accounts_for_parser(Platform.META)

        if not google_accounts and not meta_accounts:
            return "No advertising accounts are connected for this organization."

        lines = ["## Available Ad Accounts\n"]
        seen_names: set = set()

        for acct in google_accounts:
            name = acct.get("name", "Unknown")
            account_id = acct.get("account_id", "")
            lines.append(f"- **{name}** (Google Ads, customer_id={account_id})")
            seen_names.add(name)

        for acct in meta_accounts:
            name = acct.get("name", "Unknown")
            account_id = acct.get("account_id", "")
            lines.append(f"- **{name}** (Meta Ads, account_id={account_id})")

        return "\n".join(lines)

    # ----- Helpers -----

    def _get_org_google_customer_ids(self) -> Optional[List[str]]:
        """Get all Google Ads customer IDs for this org."""
        accounts = self.registry.get_available_accounts_for_parser(Platform.GOOGLE)
        all_ids = []
        for acct in accounts:
            ids = acct.get("google_customer_ids", [])
            if isinstance(ids, list):
                all_ids.extend(ids)
            elif ids:
                all_ids.append(ids)
        return all_ids if all_ids else None


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _parse_date(date_str: str) -> date:
    """Parse YYYY-MM-DD string to date object."""
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        # Fallback: try common formats
        for fmt in ["%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"]:
            try:
                return datetime.strptime(date_str, fmt).date()
            except ValueError:
                continue
        # Default to today if unparseable
        logger.warning(f"Could not parse date '{date_str}', defaulting to today")
        return date.today()


def _format_data_for_claude(data: Dict[str, Any], platform_label: str) -> str:
    """
    Format fetched data as a readable string for Claude.

    Converts the dict to a structured text representation that fits
    within reasonable context window limits.
    """
    if not data:
        return f"No {platform_label} data found for the specified date range."

    # Use JSON with size limit for structured data
    try:
        text = json.dumps(data, indent=2, default=str)
        # Truncate if too large (keep ~200K chars ≈ ~50K tokens)
        max_chars = 200_000
        if len(text) > max_chars:
            text = text[:max_chars] + "\n\n... [data truncated for size]"
        return f"## {platform_label} Data\n\n```json\n{text}\n```"
    except (TypeError, ValueError) as e:
        logger.warning(f"Failed to serialize {platform_label} data: {e}")
        return f"Error formatting {platform_label} data: {str(e)}"
