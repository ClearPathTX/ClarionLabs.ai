"""
Conversation Context Extractor for Meta Ads Analytics.

Extracts implicit context from conversation history to support follow-up queries
like "what about last month?" or "how about Flagler?"
"""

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

# Cache for compiled regex patterns (performance optimization)
_WORD_BOUNDARY_CACHE: Dict[str, Pattern] = {}


def _word_boundary_match(keyword: str, text: str) -> bool:
    """
    Check if keyword appears as a whole word in text.

    Uses word boundaries (\\b) to avoid substring false positives.
    E.g., "it" won't match "Twitter", "high" won't match "highlight"

    Args:
        keyword: The keyword to search for
        text: The text to search in

    Returns:
        True if keyword found as whole word, False otherwise
    """
    if keyword not in _WORD_BOUNDARY_CACHE:
        # Multi-word phrases can use exact match, single words need boundaries
        if ' ' in keyword:
            pattern = re.compile(re.escape(keyword), re.IGNORECASE)
        else:
            pattern = re.compile(r'\b' + re.escape(keyword) + r'\b', re.IGNORECASE)
        _WORD_BOUNDARY_CACHE[keyword] = pattern

    return bool(_WORD_BOUNDARY_CACHE[keyword].search(text))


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
    last_date_range: Optional[Dict] = None  # {type, value, start_date, end_date}
    last_metrics: List[str] = field(default_factory=list)
    last_intent: Optional[str] = None
    last_include_demographics: bool = False
    last_include_creatives: bool = False
    turn_count: int = 0

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "last_facilities": self.last_facilities,
            "last_account_ids": self.last_account_ids,
            "last_date_range": self.last_date_range,
            "last_metrics": self.last_metrics,
            "last_intent": self.last_intent,
            "last_include_demographics": self.last_include_demographics,
            "last_include_creatives": self.last_include_creatives,
            "turn_count": self.turn_count,
        }

    def has_context(self) -> bool:
        """Check if there's meaningful context."""
        return (
            bool(self.last_facilities) or
            bool(self.last_account_ids) or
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
