"""
Conversation Context Extractor for Meta Ads Analytics.

Extracts implicit context from conversation history to support follow-up queries
like "what about last month?" or "how about Flagler?"
"""

import functools
import re
from typing import Dict, List, Optional, Any, TYPE_CHECKING, Pattern
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from loguru import logger

if TYPE_CHECKING:
    from app.llm.smart_query_parser import DateRange


# =============================================================================
# WORD BOUNDARY MATCHING UTILITIES
# =============================================================================
# These functions prevent false positives from substring matching.
# E.g., "it" should not match "Twitter", "high" should not match "highlight"

@functools.lru_cache(maxsize=512)
def _compile_word_boundary_pattern(keyword: str) -> Pattern:
    """Compile and cache a word-boundary regex for the given keyword (LRU, max 512 entries)."""
    if ' ' in keyword:
        return re.compile(re.escape(keyword), re.IGNORECASE)
    return re.compile(r'\b' + re.escape(keyword) + r'\b', re.IGNORECASE)


def _word_boundary_match(keyword: str, text: str) -> bool:
    """
    Check if keyword appears as a whole word in text.

    Uses word boundaries (\\b) to avoid substring false positives.
    E.g., "it" won't match "Twitter", "high" won't match "highlight"
    """
    return bool(_compile_word_boundary_pattern(keyword).search(text))


def _any_word_boundary_match(keywords: List[str], text: str) -> bool:
    """
    Check if any keyword matches with word boundaries.

    Args:
        keywords: List of keywords to search for
        text: The text to search in

    Returns:
        True if any keyword found as whole word, False otherwise
    """
    return any(_word_boundary_match(kw, text) for kw in keywords)


@dataclass
class ConversationContext:
    """Extracted context from conversation history."""
    last_facilities: List[str] = field(default_factory=list)
    last_account_ids: List[str] = field(default_factory=list)
    # Google Ads-specific context for follow-up queries
    last_customer_ids: List[str] = field(default_factory=list)
    last_campaign_ids: List[int] = field(default_factory=list)
    last_date_range: Optional[Dict] = None  # {type, value, start_date, end_date}
    last_metrics: List[str] = field(default_factory=list)
    last_intent: Optional[str] = None
    last_include_demographics: bool = False
    last_include_creatives: bool = False
    turn_count: int = 0
    last_data_summary: Optional[Dict] = None  # Compact summary of data from previous turn

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "last_facilities": self.last_facilities,
            "last_account_ids": self.last_account_ids,
            "last_customer_ids": self.last_customer_ids,
            "last_campaign_ids": self.last_campaign_ids,
            "last_date_range": self.last_date_range,
            "last_metrics": self.last_metrics,
            "last_intent": self.last_intent,
            "last_include_demographics": self.last_include_demographics,
            "last_include_creatives": self.last_include_creatives,
            "turn_count": self.turn_count,
            "last_data_summary": self.last_data_summary,
        }

    def has_context(self) -> bool:
        """Check if there's meaningful context."""
        return (
            bool(self.last_facilities) or
            bool(self.last_account_ids) or
            bool(self.last_customer_ids) or
            bool(self.last_campaign_ids) or
            self.last_date_range is not None or
            self.last_intent is not None
        )


class ConversationContextExtractor:
    """
    Extracts context from conversation history for follow-up queries.

    Enables natural conversations like:
    - User: "How is Forward Recovery doing?"
    - Assistant: [provides analysis]
    - User: "What about last month?"  # Uses same facility, previous month
    - User: "How about Flagler?"  # Uses same date range, different facility
    """

    # Patterns that indicate a follow-up query
    FOLLOW_UP_PATTERNS = [
        r"^what about\s+",
        r"^how about\s+",
        r"^and\s+(?:the|for|what about)\s+",
        r"^show me\s+(?:the\s+)?(?:same|that)\s+",
        # Only "vs X" or "versus X" at start (not "compare X vs Y" which is a full query)
        # Allow multi-word like "versus last month"
        r"^(?:vs|versus)\s+[\w\s]+\s*\??$",
        r"^(?:now|also)\s+(?:show|check|look at)\s+",
        # "What's their X" implies reference to previous context, but NOT "What's the overall X"
        r"^what(?:'s| is| are)\s+their\s+",
    ]

    # Patterns for date reference changes
    DATE_SHIFT_PATTERNS = {
        "last_month": r"(?:last|previous)\s+month",
        "this_month": r"this\s+month",
        "last_week": r"(?:last|previous)\s+week",
        "this_week": r"this\s+week",
        "yesterday": r"yesterday",
        "last_7_days": r"(?:last|past)\s+(?:7|seven)\s+days",
        "last_14_days": r"(?:last|past)\s+(?:14|fourteen|2)\s+(?:days|weeks)",
        "last_30_days": r"(?:last|past)\s+(?:30|thirty)\s+days",
    }

    # Patterns for facility references
    FACILITY_REFERENCE_PATTERNS = [
        r"^(?:what|how)\s+about\s+([A-Za-z\s]+?)(?:\?|$|\s+(?:too|as well|instead))",
        r"^(?:show|check|analyze)\s+([A-Za-z\s]+?)(?:\?|$|\s+(?:too|as well|instead))",
        r"^([A-Za-z\s]+?)(?:'s|')\s+(?:performance|stats|metrics|data)",
    ]

    # Patterns for content type requests
    CONTENT_TYPE_PATTERNS = {
        "ads": [r"\bads?\b", r"\bcreatives?\b", r"\bad\s+performance\b"],
        "demographics": [r"\bdemographics?\b", r"\bage\b", r"\bgender\b", r"\baudience\b"],
        "campaigns": [r"\bcampaigns?\b"],
        "trends": [r"\btrends?\b", r"\bover\s+time\b", r"\bdaily\b"],
    }

    def __init__(self):
        pass

    def extract_context(
        self,
        conversation_history: Optional[List[Dict[str, str]]]
    ) -> ConversationContext:
        """
        Extract context from conversation history.

        Args:
            conversation_history: List of {"role": "user"/"assistant", "content": "..."}

        Returns:
            ConversationContext with extracted information
        """
        if not conversation_history:
            return ConversationContext()

        context = ConversationContext(turn_count=len(conversation_history))

        # Process messages in reverse to get most recent context
        for msg in reversed(conversation_history):
            role = msg.get("role", "")
            content = msg.get("content", "")

            if role == "assistant":
                # Extract context from assistant's data summary if available
                self._extract_from_assistant_message(content, context)
            elif role == "user":
                # Extract context from user's query
                self._extract_from_user_message(content, context)

            # Stop if we have enough context
            if context.last_facilities and context.last_date_range:
                break

        return context

    def _extract_from_assistant_message(
        self,
        content: str,
        context: ConversationContext
    ) -> None:
        """Extract context from assistant's response."""
        # Look for facility mentions in the response
        # Common patterns: "Forward Recovery generated...", "For Flagler Health..."
        facility_patterns = [
            r"(?:For|Analyzing|Looking at)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)",
            r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+(?:generated|spent|had|achieved)",
        ]

        # Expanded list of non-facility words to filter out
        non_facility_words = {
            # Common words
            "the", "this", "that", "your", "their", "our", "my",
            # Platforms
            "meta", "google", "facebook", "instagram", "tiktok",
            # Time references
            "last", "this", "past", "next", "previous",
            "week", "month", "year", "day", "today", "yesterday",
            "january", "february", "march", "april", "may", "june",
            "july", "august", "september", "october", "november", "december",
            # Metrics and analytics terms
            "total", "average", "overall", "combined", "aggregate",
            "spend", "cost", "budget", "leads", "conversions",
            "performance", "results", "data", "analytics", "metrics",
            "campaign", "campaigns", "ad", "ads", "creative", "creatives",
            # Common report terms
            "summary", "report", "breakdown", "analysis", "overview",
        }

        for pattern in facility_patterns:
            match = re.search(pattern, content)
            if match and not context.last_facilities:
                facility = match.group(1).strip()
                facility_words = facility.lower().split()
                # Check if any word in the match is a non-facility word
                if not any(word in non_facility_words for word in facility_words):
                    # Additional check: must have at least 2 characters and look like a proper name
                    if len(facility) >= 2 and facility[0].isupper():
                        context.last_facilities = [facility]
                        break

        # Look for date range mentions
        date_patterns = [
            (r"(?:from|between)\s+(\w+\s+\d+)\s+(?:to|and|-)\s+(\w+\s+\d+)", "absolute"),
            (r"(?:last|past)\s+(\d+)\s+days", "relative"),
            (r"(?:in|for|during)\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})?", "month"),
        ]

        for pattern, date_type in date_patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match and not context.last_date_range:
                if date_type == "relative":
                    days = int(match.group(1))
                    context.last_date_range = {
                        "type": "relative",
                        "value": f"last_{days}_days",
                    }
                break

    def _extract_from_user_message(
        self,
        content: str,
        context: ConversationContext
    ) -> None:
        """
        Extract context from user's query using word boundary matching.

        Uses word boundaries to prevent false positives from substring matching.
        E.g., "it" won't match "Twitter", "high" won't match "highlight".
        """
        content_lower = content.lower()

        # Extract metrics mentioned (with word boundaries)
        metric_keywords = {
            "cpl": ["cpl", "cost per lead", "lead cost"],
            "leads": ["leads", "conversions", "form fills"],
            "spend": ["spend", "spending", "cost", "budget"],
            "ctr": ["ctr", "click rate", "click-through"],
            "reach": ["reach", "audience size"],
            "impressions": ["impressions", "views"],
        }

        for metric, keywords in metric_keywords.items():
            if _any_word_boundary_match(keywords, content_lower):
                if metric not in context.last_metrics:
                    context.last_metrics.append(metric)

        # Extract intent (with word boundaries)
        intent_keywords = {
            "performance": ["how is", "how are", "performance", "doing", "stats"],
            "comparison": ["compare", "vs", "versus", "better", "worse"],
            "troubleshooting": ["why is", "why are", "problem", "issue", "wrong"],
            "recommendation": ["recommend", "suggest", "should", "improve"],
        }

        for intent, keywords in intent_keywords.items():
            if _any_word_boundary_match(keywords, content_lower):
                context.last_intent = intent
                break

        # Check for demographics/creatives requests (with word boundaries)
        demographics_keywords = ["demographic", "demographics", "age", "gender", "audience"]
        creatives_keywords = ["ad", "ads", "creative", "creatives"]

        if _any_word_boundary_match(demographics_keywords, content_lower):
            context.last_include_demographics = True
        if _any_word_boundary_match(creatives_keywords, content_lower):
            context.last_include_creatives = True

    def is_follow_up_query(self, query: str) -> bool:
        """
        Detect if a query is a follow-up to previous context.

        Args:
            query: Current user query

        Returns:
            True if query appears to be a follow-up
        """
        query_lower = query.lower().strip()

        # Check explicit follow-up patterns
        for pattern in self.FOLLOW_UP_PATTERNS:
            if re.match(pattern, query_lower):
                return True

        # Short queries may rely on context, but need more careful detection
        words = query.split()
        if len(words) <= 4:
            # "and X?" patterns are clear follow-ups
            if query_lower.startswith("and "):
                return True

            # Check for reference words that imply context dependency
            # Uses cached word boundary matching to avoid false positives (e.g., "it" in "twitter")
            # Note: "either" removed as it catches independent statements like "Either facility is fine"
            reference_indicators = [
                "same", "that", "those", "them", "it",  # "it" added back with word boundary protection
                "too", "also", "instead",
            ]
            if _any_word_boundary_match(reference_indicators, query_lower):
                return True

            # Time shift references without a subject ("last month?", "this week?")
            time_only_patterns = [
                r"^(?:last|this|past|previous)\s+(?:week|month|year|day)\??$",
                r"^yesterday\??$",
                r"^today\??$",
            ]
            for pattern in time_only_patterns:
                if re.match(pattern, query_lower):
                    return True

        return False

    def detect_date_shift(self, query: str) -> Optional[str]:
        """
        Detect if query requests a different time period.

        Args:
            query: User query

        Returns:
            Date value if shift detected, None otherwise
        """
        query_lower = query.lower()

        for date_value, pattern in self.DATE_SHIFT_PATTERNS.items():
            if re.search(pattern, query_lower):
                return date_value

        return None

    def detect_facility_change(
        self,
        query: str,
        available_accounts: List[Dict[str, str]]
    ) -> Optional[str]:
        """
        Detect if query mentions a different facility.

        Args:
            query: User query
            available_accounts: List of available accounts

        Returns:
            Account ID if facility change detected, None otherwise
        """
        query_lower = query.lower()

        # Check if any account name is mentioned using word boundary matching
        for account in available_accounts:
            account_name = account["name"].lower()

            # First try full name match with word boundaries
            full_name_pattern = r'\b' + re.escape(account_name) + r'\b'
            if re.search(full_name_pattern, query_lower):
                return account["account_id"]

            # Then try significant name parts with word boundaries
            name_parts = account_name.split()
            for part in name_parts:
                # Only match parts that are 5+ chars and use word boundaries
                if len(part) >= 5:
                    part_pattern = r'\b' + re.escape(part) + r'\b'
                    if re.search(part_pattern, query_lower):
                        return account["account_id"]

        return None

    def merge_with_parsed_query(
        self,
        parsed_query: Any,  # ParsedQuery from smart_query_parser
        context: ConversationContext,
        query: str,
        available_accounts: List[Dict[str, str]]
    ) -> Any:
        """
        Merge current parsed query with conversation context.

        This enables follow-up queries by filling in missing information
        from previous conversation turns.

        Args:
            parsed_query: Result from SmartQueryParser
            context: Extracted conversation context
            query: Original user query
            available_accounts: Available Meta accounts

        Returns:
            Updated ParsedQuery with context merged in
        """
        if not context.has_context():
            return parsed_query

        # Check if this is a follow-up query
        is_follow_up = self.is_follow_up_query(query)

        # Handle date shifts (e.g., "what about last month?")
        date_shift = self.detect_date_shift(query)
        if date_shift and is_follow_up:
            # Update date range
            if hasattr(parsed_query, 'date_range') and parsed_query.date_range:
                parsed_query.date_range.value = date_shift
                parsed_query.date_range.type = "relative"
                parsed_query.date_range.start_date = None
                parsed_query.date_range.end_date = None

            # Keep facility from context if not specified in query
            if not parsed_query.facilities and context.last_facilities:
                parsed_query.facilities = context.last_facilities
                parsed_query.account_ids = context.last_account_ids

        # Handle facility changes (e.g., "how about Flagler?")
        facility_change = self.detect_facility_change(query, available_accounts)
        if facility_change and is_follow_up:
            # Update facility
            for acc in available_accounts:
                if acc["account_id"] == facility_change:
                    parsed_query.facilities = [acc["name"]]
                    parsed_query.account_ids = [facility_change]
                    break

            # Keep date range from context if not specified
            if (not parsed_query.date_range or
                parsed_query.date_range.value == "last_30_days") and context.last_date_range:
                try:
                    # Import at runtime to avoid circular dependency
                    from app.llm.smart_query_parser import DateRange
                    parsed_query.date_range = DateRange(
                        type=context.last_date_range.get("type", "relative"),
                        value=context.last_date_range.get("value", "last_30_days"),
                        start_date=context.last_date_range.get("start_date"),
                        end_date=context.last_date_range.get("end_date"),
                    )
                except ImportError:
                    logger.warning("Could not import DateRange, skipping date range context merge")

        # Fill in missing context for any follow-up
        if is_follow_up:
            # Use previous facilities if none specified
            if not parsed_query.facilities and context.last_facilities:
                parsed_query.facilities = context.last_facilities
                parsed_query.account_ids = context.last_account_ids

            # Use previous intent only if query doesn't express its own intent
            # Check if the query explicitly indicates an intent
            query_lower = query.lower()
            # Multi-word phrases can use substring matching, single words need word boundaries
            explicit_intent_phrases = [
                "how is", "how are", "how's", "why is", "why are", "why's",
            ]
            explicit_intent_words = [
                "stats", "numbers", "compare", "versus", "better", "worse",
                "difference", "problem", "issue", "wrong", "recommend",
                "suggest", "improve", "optimize",
            ]

            has_explicit_intent = False
            # Check phrases (substring is fine for multi-word)
            if any(phrase in query_lower for phrase in explicit_intent_phrases):
                has_explicit_intent = True
            # Check single words with word boundaries
            if not has_explicit_intent:
                for word in explicit_intent_words:
                    if re.search(r'\b' + re.escape(word) + r'\b', query_lower):
                        has_explicit_intent = True
                        break

            # Only inherit intent if no explicit intent detected in query
            if not has_explicit_intent and context.last_intent:
                parsed_query.intent = context.last_intent

            # Carry forward demographic/creative preferences
            if context.last_include_demographics:
                parsed_query.include_demographics = True
            if context.last_include_creatives:
                parsed_query.include_creatives = True

        return parsed_query

    def get_context_summary(self, context: ConversationContext) -> str:
        """
        Generate a human-readable summary of the conversation context.

        Used for debugging and transparency.
        """
        parts = []

        if context.last_facilities:
            parts.append(f"Facility: {', '.join(context.last_facilities)}")
        if context.last_date_range:
            dr = context.last_date_range
            if dr.get("value"):
                parts.append(f"Date: {dr['value']}")
            elif dr.get("start_date") and dr.get("end_date"):
                parts.append(f"Date: {dr['start_date']} to {dr['end_date']}")
        if context.last_intent:
            parts.append(f"Intent: {context.last_intent}")
        if context.last_metrics:
            parts.append(f"Metrics: {', '.join(context.last_metrics)}")

        if parts:
            return "Previous context: " + " | ".join(parts)
        return "No previous context"

    # =========================================================================
    # Multi-Turn Data Memory (Task 3.3)
    # =========================================================================

    @staticmethod
    def build_data_summary(comprehensive_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Build a compact summary of the data returned in the current turn.

        This summary is stored in ConversationContext.last_data_summary so
        follow-up queries can reference what was discussed previously.

        The summary is intentionally compact (<500 tokens) to fit in context.
        """
        summary: Dict[str, Any] = {}

        # Campaign names, IDs, and customer IDs shown (Google Ads context for follow-up queries)
        for key in ("campaign_performance", "ad_group_performance"):
            if key in comprehensive_data and comprehensive_data[key]:
                campaigns = comprehensive_data[key]
                if isinstance(campaigns, list):
                    names = list({c.get("campaign_name", "Unknown") for c in campaigns if c.get("campaign_name")})
                    summary["campaigns_shown"] = names[:20]
                    summary["campaign_count"] = len(campaigns)
                    # Capture Google Ads IDs for follow-up query scoping.
                    # Only set if not already populated — campaign_performance is the
                    # authoritative source; ad_group_performance must not overwrite it.
                    if "campaign_ids" not in summary:
                        cids = list({c["campaign_id"] for c in campaigns if c.get("campaign_id")})
                        if cids:
                            summary["campaign_ids"] = cids
                    if "customer_ids" not in summary:
                        cuids = list({str(c["customer_id"]) for c in campaigns if c.get("customer_id")})
                        if cuids:
                            summary["customer_ids"] = cuids

        # Keywords shown
        if "keyword_performance" in comprehensive_data and comprehensive_data["keyword_performance"]:
            kws = comprehensive_data["keyword_performance"]
            summary["keywords_shown"] = [k.get("keyword_text", "") for k in kws[:20]]
            summary["keyword_count"] = len(kws)

        # Search terms shown
        if "search_term_performance" in comprehensive_data and comprehensive_data["search_term_performance"]:
            sts = comprehensive_data["search_term_performance"]
            # Top 10 by cost for quick reference
            top_by_cost = sorted(sts, key=lambda x: x.get("cost", 0), reverse=True)[:10]
            summary["top_search_terms_by_spend"] = [
                {"term": t["search_term"], "cost": t.get("cost", 0), "conversions": t.get("conversions", 0)}
                for t in top_by_cost
            ]
            # Top 10 zero-conversion (wasteful)
            wasteful = [t for t in sts if t.get("conversions", 0) == 0 and t.get("cost", 0) > 0]
            wasteful.sort(key=lambda x: x.get("cost", 0), reverse=True)
            if wasteful:
                summary["wasteful_search_terms"] = [
                    {"term": t["search_term"], "cost": t.get("cost", 0)}
                    for t in wasteful[:10]
                ]
            summary["search_term_count"] = len(sts)

        # Call data summary
        if "call_data" in comprehensive_data and comprehensive_data["call_data"]:
            cd = comprehensive_data["call_data"]
            if isinstance(cd, dict):
                summary["call_summary"] = {
                    "total_calls": cd.get("total_calls", 0),
                    "avg_duration": cd.get("average_duration_seconds", 0),
                    "outcomes": cd.get("call_outcomes", {}),
                }

        # CRM/lead summary
        if "crm_data" in comprehensive_data and comprehensive_data["crm_data"]:
            crm = comprehensive_data["crm_data"]
            if isinstance(crm, dict):
                summary["crm_summary"] = {
                    "total_leads": crm.get("total_leads", 0),
                    "admitted": crm.get("admitted", 0),
                    "admission_rate": crm.get("admission_rate", 0),
                    "vob_rate": crm.get("vob_verification_rate", 0),
                }

        # Admit attribution summary
        if "admit_attribution" in comprehensive_data and comprehensive_data["admit_attribution"]:
            attr = comprehensive_data["admit_attribution"]
            if isinstance(attr, dict):
                summary["attribution_summary"] = attr.get("totals", {})

        # Overall summary metrics
        if "summary" in comprehensive_data:
            s = comprehensive_data["summary"]
            summary["overall_metrics"] = {
                k: v for k, v in s.items()
                if isinstance(v, (int, float, str))
            }

        # Ad groups shown
        if "ad_group_performance" in comprehensive_data and comprehensive_data["ad_group_performance"]:
            ags = comprehensive_data["ad_group_performance"]
            summary["ad_groups_shown"] = [ag.get("ad_group_name", "") for ag in ags[:15]]

        # Meta campaigns/ads (when Meta data is nested)
        if "meta_data" in comprehensive_data:
            meta = comprehensive_data["meta_data"]
            if isinstance(meta, dict):
                if meta.get("campaigns"):
                    summary["meta_campaigns_shown"] = [c.get("name", "") for c in meta["campaigns"][:15]]
                if meta.get("ads"):
                    summary["meta_ads_shown"] = [a.get("name", "") for a in meta["ads"][:15]]

        return summary

    @staticmethod
    def format_data_summary_for_prompt(data_summary: Optional[Dict]) -> str:
        """
        Format the previous turn's data summary into a prompt section.

        This is injected into follow-up queries so Claude knows what data
        was discussed in the previous turn.
        """
        if not data_summary:
            return ""

        parts = ["## Previous Turn Data Context"]
        parts.append("The following data was shown in the previous response:\n")

        if "campaigns_shown" in data_summary:
            parts.append(f"- **Campaigns discussed:** {', '.join(data_summary['campaigns_shown'][:10])}")
            if data_summary.get("campaign_count", 0) > 10:
                parts.append(f"  ({data_summary['campaign_count']} total)")

        if "keywords_shown" in data_summary:
            parts.append(f"- **Keywords shown:** {', '.join(data_summary['keywords_shown'][:10])}")
            if data_summary.get("keyword_count", 0) > 10:
                parts.append(f"  ({data_summary['keyword_count']} total)")

        if "top_search_terms_by_spend" in data_summary:
            terms = data_summary["top_search_terms_by_spend"]
            term_strs = [f'"{t["term"]}" (${t["cost"]:.2f})' for t in terms[:5]]
            parts.append(f"- **Top search terms by spend:** {', '.join(term_strs)}")
            if data_summary.get("search_term_count", 0) > 5:
                parts.append(f"  ({data_summary['search_term_count']} total search terms)")

        if "wasteful_search_terms" in data_summary:
            w = data_summary["wasteful_search_terms"]
            w_strs = [f'"{t["term"]}" (${t["cost"]:.2f} wasted)' for t in w[:5]]
            parts.append(f"- **Wasteful terms (0 conversions):** {', '.join(w_strs)}")

        if "call_summary" in data_summary:
            cs = data_summary["call_summary"]
            parts.append(
                f"- **Calls:** {cs.get('total_calls', 0)} total, "
                f"{cs.get('avg_duration', 0):.0f}s avg duration"
            )

        if "crm_summary" in data_summary:
            crm = data_summary["crm_summary"]
            parts.append(
                f"- **Leads:** {crm.get('total_leads', 0)} leads, "
                f"{crm.get('admitted', 0)} admitted ({crm.get('admission_rate', 0)}% rate)"
            )

        if "attribution_summary" in data_summary:
            attr = data_summary["attribution_summary"]
            cpa = attr.get("cost_per_admit")
            parts.append(
                f"- **Attribution:** {attr.get('admitted', 0)} admits, "
                f"cost-per-admit: {'$' + str(cpa) if cpa else 'N/A'}"
            )

        if "overall_metrics" in data_summary:
            om = data_summary["overall_metrics"]
            if "total_cost" in om:
                parts.append(f"- **Total spend:** ${om['total_cost']:,.2f}")
            if "total_conversions" in om:
                parts.append(f"- **Total conversions:** {om['total_conversions']}")

        if "ad_groups_shown" in data_summary:
            parts.append(f"- **Ad groups discussed:** {', '.join(data_summary['ad_groups_shown'][:10])}")

        if "meta_campaigns_shown" in data_summary:
            parts.append(f"- **Meta campaigns discussed:** {', '.join(data_summary['meta_campaigns_shown'][:10])}")

        parts.append("")
        parts.append('When the user says "those", "them", "the bottom ones", "that campaign", '
                      'etc., resolve to the entities listed above.')
        parts.append("")

        return "\n".join(parts)


# =============================================================================
# CONVERSATIONAL QUERY HELPERS
# =============================================================================

import re as _re

# Patterns that strongly indicate a conversational follow-up (no new data needed)
_CONVERSATIONAL_SIGNALS = _re.compile(
    r'\b('
    r'shorter|briefer|brief|briefly'
    r'|tldr|tl;?dr'
    r'|summarize (that|it|your|the (response|answer|report|analysis|output))'
    r'|summarise (that|it)'
    r'|reword (that|it)|rephrase (that|it)|reformat (that|it)'
    r'|bullet points?|put (that|it) in (a )?list'
    r'|simpler|simplify|plain english|eli5|laymans? terms?'
    r'|what (is|are|does) [A-Z]{2,6}'
    r'|what did you mean'
    r'|explain (that|it|what you (just |)?said|what you meant)'
    r'|can you expand on that'
    r'|more detail(s?) (on|about) (that|this)'
    r'|in other words'
    r'|say that again'
    r'|repeat that'
    r')\b',
    _re.IGNORECASE,
)

# Patterns that indicate a NEW data query — always skip conversational path
_DATA_SIGNALS = _re.compile(
    r'\b('
    r'last|this week|this month|past|yesterday|today'
    r'|january|february|march|april|may|june|july|august|september|october|november|december'
    r'|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec'
    r'|q1|q2|q3|q4|quarter'
    r'|spend|spending|cost|budget|paid'
    r'|conversions?|ctr|cpa|roas|cpl'
    r'|campaign|keyword|search term|impression|click'
    r'|show me|give me|what (is|are|was|were) (my|the)'
    r'|how (is|are|did|does|was|were)'
    r'|compare|vs\.?|versus'
    r')\b',
    _re.IGNORECASE,
)


# Patterns that indicate a conversational follow-up referencing prior data/response.
# Broader than _CONVERSATIONAL_SIGNALS (which only catches reformatting requests).
# Catches questions about previous results, drill-downs, gratitude, and explanations.
_FOLLOWUP_REFERENCE_SIGNALS = _re.compile(
    r'(?:'
    # Questions referencing prior data: "what campaigns did you...", "which ones are..."
    r'(?:what|which|where|who)\s+(?:campaigns?|ads?|keywords?|ones?|accounts?|facilities?|creatives?)\s+(?:did|do|does|were|are|was|is|had|have)'
    r'|(?:what|which)\s+(?:did you|were those|are those|was that|is that|about those|of those)'
    # Drill-down requests: "can you break/drill/expand/explain..."
    r'|(?:can you|could you)\s+(?:break|drill|dig|dive|elaborate|go deeper|expand|explain|clarify|list|detail|specify)'
    # "tell me more about..." / "say more about..."
    r'|(?:tell|say)\s+(?:me\s+)?more\s+(?:about|on)'
    # Causal follow-ups: "why is that...", "how come..."
    r'|(?:why|how come)\s+(?:is|are|was|were|did|does|do)\s+(?:that|it|the|this|they)'
    # Recommendation requests referencing prior context
    r'|(?:what would you|what do you|what should)\s+(?:recommend|suggest|advise|do)'
    r'|(?:based on|given)\s+(?:that|this|the above|what you|these)'
    # Ordinal/demonstrative references: "the first one", "those top campaigns"
    r'|(?:which|what)\s+(?:ones?|of\s+(?:those|them|these))'
    r'|(?:the|that|those|these|this)\s+(?:first|second|third|last|top|bottom|worst|best|highest|lowest)\s+(?:one|campaign|ad|keyword|account)'
    # Gratitude / acknowledgment (conversation continues naturally)
    r'|(?:thanks|thank you|great|perfect|got it|okay|makes sense|understood|good to know|helpful|nice|awesome)'
    # General explanation requests about prior response
    r'|(?:can you|could you)\s+(?:explain\s+(?:that|this|it|why|how|what)|clarify\s+(?:that|this|it))'
    r'|what\s+(?:does|did)\s+(?:that|this)\s+mean'
    r'|(?:where|how)\s+did\s+(?:you|that)\s+(?:get|come|pull|find)'
    r')',
    _re.IGNORECASE,
)


def is_general_conversational_followup(
    message: str,
    conv_context: "ConversationContext",
) -> bool:
    """
    Returns True if the query is a general conversational follow-up that
    references the previous response/data but does NOT need new data fetched.

    This is broader than is_conversational_query() which only catches
    reformatting requests (e.g., "make it shorter"). This catches:
    - "what campaigns did you get this information from?"
    - "can you break that down by campaign?"
    - "why is that CPL so high?"
    - "which ones are performing the worst?"
    - "thanks, that helps"

    Requirements:
    - Conversation context must exist with data (last_data_summary)
    - Message must contain a follow-up reference signal
    - Message must NOT contain strong data signals indicating a new query
    """
    # Must have prior context WITH data to reference
    if not conv_context.has_context():
        return False
    if not conv_context.last_data_summary:
        return False

    # Check for follow-up reference signals
    if not _FOLLOWUP_REFERENCE_SIGNALS.search(message):
        return False

    # If message contains strong data signals, it's a new query, not a follow-up
    if _DATA_SIGNALS.search(message):
        return False

    return True


def detect_response_style(message: str) -> dict:
    """
    Detect if the user is requesting a specific response style (brevity, format, tone).

    Returns a dict with hints to inject into the system prompt:
        length: "brief" | "normal"
        format: "bullets" | "auto"
        tone: "simple" | "normal"
    """
    msg = message.lower()
    style = {"length": "normal", "format": "auto", "tone": "normal"}

    if _re.search(r'\b(shorter|brief(ly)?|tldr|tl;?dr|quick|concise|in short|summary)\b', msg):
        style["length"] = "brief"

    if _re.search(r'\b(bullet points?|bullets?|put (that |it )?in (a )?list|list (it|that|them) out)\b', msg):
        style["format"] = "bullets"

    if _re.search(r'\b(simpl(y|er|ify)|plain english|eli5|laymans? terms?|easy to understand)\b', msg):
        style["tone"] = "simple"

    return style


def is_conversational_query(message: str, parsed, conv_context: "ConversationContext") -> bool:
    """
    Returns True if the query can be answered from conversation history alone,
    without fetching new data from the database.

    Criteria:
    - Strong conversational signal present (brevity request, follow-up refinement, etc.)
    - Prior conversation context exists (there's something to reference)
    - No new data signals (no date references, no explicit facility names, no metric queries)
    """
    # Must have a prior turn to reference — cold start always needs data
    if not conv_context.has_context():
        return False

    # Must have a conversational signal
    if not _CONVERSATIONAL_SIGNALS.search(message):
        return False

    # If message also contains strong data signals, it's a new data query
    # (e.g., "give me a shorter summary of last week's spend" — needs data)
    if _DATA_SIGNALS.search(message):
        return False

    # If the parser detected an explicit facility, it's a targeted data query
    if parsed is not None and getattr(parsed, 'facilities', None):
        return False

    # If the parser is highly confident this is a data intent, trust it
    data_intents = {'performance', 'recommendation', 'troubleshooting', 'comparison'}
    if (
        parsed is not None
        and getattr(parsed, 'intent', None) in data_intents
        and getattr(parsed, 'confidence', 0) >= 0.75
    ):
        return False

    return True
