"""
Smart Query Parser - Claude-powered query parsing for advertising analytics.

Uses Claude (sonnet model via settings.ANTHROPIC_MODEL) to extract structured data from natural language
queries with high accuracy, including handling typos, slang, and complex patterns.

Platform-agnostic: Works for both Google Ads and Meta Ads queries.
No regex fallback: Returns clarification request on timeout/error instead of guessing.
"""

import json
import asyncio
import re as _re
import time
from datetime import datetime, timedelta, date as _date_type
from zoneinfo import ZoneInfo
from collections import deque
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum
from uuid import uuid4
import anthropic
from loguru import logger
from prometheus_client import Counter

from app.core.config import settings
from app.llm.prompt_security import sanitize_user_input
from app.services.token_usage_service import TokenUsageTracker
# Note: MetaQueryParser and QueryParser imports removed - no longer using regex fallback

# ---------------------------------------------------------------------------
# Absolute date range regex extractor (fallback when Claude misses inline dates)
# Handles patterns like "Feb 23 to Mar 2", "January 15 - February 28", etc.
# ---------------------------------------------------------------------------
_MONTH_MAP = {
    'jan': 1, 'january': 1, 'feb': 2, 'february': 2,
    'mar': 3, 'march': 3, 'apr': 4, 'april': 4,
    'may': 5, 'jun': 6, 'june': 6, 'jul': 7, 'july': 7,
    'aug': 8, 'august': 8, 'sep': 9, 'sept': 9, 'september': 9,
    'oct': 10, 'october': 10, 'nov': 11, 'november': 11, 'dec': 12, 'december': 12,
}
_MONTH_PAT = (
    r'(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|'
    r'aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
)
_ABS_DATE_RE = _re.compile(
    _MONTH_PAT + r'\s+(\d{1,2})(?:st|nd|rd|th)?'
    r'\s*(?:to|-|through|–)\s*'
    + _MONTH_PAT + r'\s+(\d{1,2})(?:st|nd|rd|th)?',
    _re.IGNORECASE,
)
# Same-month range: "March 1 - 15", "Feb 3-28", "January 5th to 20th"
_ABS_DATE_SAME_MONTH_RE = _re.compile(
    _MONTH_PAT + r'\s+(\d{1,2})(?:st|nd|rd|th)?\s*(?:to|-|through|–)\s*(\d{1,2})(?:st|nd|rd|th)?',
    _re.IGNORECASE,
)


def _extract_absolute_date_range(query: str) -> 'Optional[DateRange]':
    """
    Extract an explicit date range from query text.
    Handles two patterns:
    - Two-month: 'Feb 23 to Mar 2', 'January 15 - February 28'
    - Same-month: 'March 1 - 15', 'Feb 3-28'
    Returns a DateRange with type='absolute' if found, else None.
    Only called when Claude's parse didn't return start_date/end_date.
    """
    # Try two-month pattern first (more specific)
    match = _ABS_DATE_RE.search(query)
    if match:
        m1_str, d1, m2_str, d2 = match.group(1), int(match.group(2)), match.group(3), int(match.group(4))
        month1 = _MONTH_MAP.get(m1_str.lower())
        month2 = _MONTH_MAP.get(m2_str.lower())
        if not month1 or not month2:
            return None
        today = datetime.now().date()
        year = today.year
        try:
            start = _date_type(year, month1, d1)
            end = _date_type(year, month2, d2)
            # Span crosses year boundary (e.g. Dec 28 to Jan 5)
            if start > end:
                end = _date_type(year + 1, month2, d2)
            # Both dates are in the future — try previous year
            if start > today and end > today:
                start = _date_type(year - 1, month1, d1)
                end = _date_type(year - 1, month2, d2)
        except ValueError:
            return None
        return {"type": "absolute", "start_date": start.strftime("%Y-%m-%d"), "end_date": end.strftime("%Y-%m-%d")}

    # Try same-month pattern: "March 1 - 15"
    match = _ABS_DATE_SAME_MONTH_RE.search(query)
    if not match:
        return None
    m_str, d1, d2 = match.group(1), int(match.group(2)), int(match.group(3))
    month = _MONTH_MAP.get(m_str.lower())
    if not month:
        return None
    today = datetime.now().date()
    year = today.year
    try:
        start = _date_type(year, month, d1)
        end = _date_type(year, month, d2)
        if start > end:
            # e.g. "March 15 - 1" — invalid, return None
            return None
        # Both dates are in the future — try previous year
        if start > today and end > today:
            start = _date_type(year - 1, month, d1)
            end = _date_type(year - 1, month, d2)
    except ValueError:
        return None
    # Forward import — DateRange is defined later in this module; we return a dict sentinel
    # that _apply_absolute_date_override() converts after DateRange is available.
    return {"type": "absolute", "start_date": start.strftime("%Y-%m-%d"), "end_date": end.strftime("%Y-%m-%d")}


# Tracks JSON parse failures per platform — used to detect prompt regressions via monitoring
PARSE_FAILURE_COUNTER = Counter(
    "smart_query_parser_parse_failures_total",
    "Total number of JSON parse failures in SmartQueryParser",
    ["platform"],
)


class QueryIntent(Enum):
    """Types of query intents."""
    PERFORMANCE = "performance"
    COMPARISON = "comparison"
    TROUBLESHOOTING = "troubleshooting"
    RECOMMENDATION = "recommendation"
    CREATIVE_ANALYSIS = "creative_analysis"
    AUDIENCE_ANALYSIS = "audience_analysis"
    COST_ANALYSIS = "cost_analysis"
    SEARCH = "search"  # "which facility has...", "find the creative...", "where is..."


class SearchType(Enum):
    """Types of entities that can be searched."""
    CREATIVE = "creative"
    CAMPAIGN = "campaign"
    AD = "ad"
    ADSET = "adset"


class AmbiguityType(Enum):
    """Types of ambiguity in queries."""
    FACILITY = "facility"
    DATE = "date"
    METRIC = "metric"
    INTENT = "intent"
    NONE = None


@dataclass
class DateRange:
    """Parsed date range from query."""
    type: str  # "relative", "absolute", "context"
    value: Optional[str] = None  # "last_7_days", "last_month", etc.
    start_date: Optional[str] = None  # YYYY-MM-DD
    end_date: Optional[str] = None  # YYYY-MM-DD

    def to_dates(self, user_tz: str = "America/New_York") -> tuple:
        """Convert to actual date objects using the user's local timezone."""
        try:
            today = datetime.now(ZoneInfo(user_tz)).date()
        except Exception:
            today = datetime.now(ZoneInfo("America/New_York")).date()

        if self.start_date and self.end_date:
            start = datetime.strptime(self.start_date, "%Y-%m-%d").date()
            end = datetime.strptime(self.end_date, "%Y-%m-%d").date()

            # Year correction: Claude occasionally returns the previous year for
            # partial date expressions like "Feb 23 - March 2" even when
            # TODAY'S DATE is injected.  If both dates are in a prior year and
            # the same month/day combination in the current year would NOT be in
            # the future, bump both dates to the current year.
            if start.year < today.year:
                try:
                    corrected_start = start.replace(year=today.year)
                    # end may span the year boundary (e.g. Dec 28 → Jan 5); only
                    # correct end if it is also in a prior year.
                    if end.year < today.year:
                        corrected_end = end.replace(year=today.year)
                    else:
                        corrected_end = end
                    # Only apply if the corrected window doesn't extend into the future
                    if corrected_end <= today:
                        logger.debug(
                            f"DateRange year correction: {start}→{corrected_start}, "
                            f"{end}→{corrected_end} (today={today})"
                        )
                        return (corrected_start, corrected_end)
                except ValueError:
                    pass  # e.g. Feb 29 in a non-leap year – fall through

            return (start, end)

        # Handle relative dates
        relative_mappings = {
            "last_7_days": (today - timedelta(days=7), today),
            "last_14_days": (today - timedelta(days=14), today),
            "last_30_days": (today - timedelta(days=30), today),
            "last_90_days": (today - timedelta(days=90), today),
            "all_time": (today - timedelta(days=730), today),  # ~2 years of data
            "last_week": self._get_last_week(today),
            "this_week": self._get_this_week(today),
            "last_month": self._get_last_month(today),
            "this_month": self._get_this_month(today),
            "yesterday": (today - timedelta(days=1), today - timedelta(days=1)),
            "today": (today, today),
        }

        if self.value and self.value in relative_mappings:
            return relative_mappings[self.value]

        # Default to last 30 days
        return (today - timedelta(days=30), today)

    def _get_last_week(self, today):
        days_since_monday = today.weekday()
        last_monday = today - timedelta(days=days_since_monday + 7)
        last_sunday = last_monday + timedelta(days=6)
        return (last_monday, last_sunday)

    def _get_this_week(self, today):
        days_since_monday = today.weekday()
        this_monday = today - timedelta(days=days_since_monday)
        return (this_monday, today)

    def _get_last_month(self, today):
        first_of_this_month = today.replace(day=1)
        last_day_of_last_month = first_of_this_month - timedelta(days=1)
        first_of_last_month = last_day_of_last_month.replace(day=1)
        return (first_of_last_month, last_day_of_last_month)

    def _get_this_month(self, today):
        first_of_month = today.replace(day=1)
        return (first_of_month, today)


@dataclass
class ComparisonInfo:
    """Information about comparison queries."""
    type: Optional[str] = None  # "facility_vs_facility", "time_period", "platform"
    entities: List[str] = field(default_factory=list)


@dataclass
class ParsedQuery:
    """Structured output from query parsing."""
    raw_query: str
    facilities: List[str] = field(default_factory=list)
    account_ids: List[str] = field(default_factory=list)
    metrics: List[str] = field(default_factory=list)
    date_range: Optional[DateRange] = None
    intent: str = "performance"
    comparison: Optional[ComparisonInfo] = None
    include_demographics: bool = False
    include_creatives: bool = False
    include_ads: bool = False
    include_ad_groups: bool = False
    include_ga4: bool = False
    include_salesforce: bool = False
    include_ctm: bool = False
    include_cross_attribution: bool = False
    confidence: float = 1.0
    ambiguity: Optional[str] = None
    suggested_clarification: Optional[str] = None
    suggested_options: List[str] = field(default_factory=list)
    parse_method: str = "claude"  # "claude", "timeout", "error", "parse_error"
    # Unique ID so callers can link a clarification response back to this parse event
    parse_log_id: str = field(default_factory=lambda: str(uuid4()))
    # Search query fields
    search_term: Optional[str] = None  # The thing being searched for (e.g., "Image Ad 5")
    search_type: Optional[str] = None  # "creative", "campaign", "ad", "adset"

    def to_dict(self) -> Dict:
        """Convert to dictionary for API response."""
        result = {
            "raw_query": self.raw_query,
            "facilities": self.facilities,
            "account_ids": self.account_ids,
            "metrics": self.metrics,
            "intent": self.intent,
            "include_demographics": self.include_demographics,
            "include_creatives": self.include_creatives,
            "include_ads": self.include_ads,
            "include_ad_groups": self.include_ad_groups,
            "include_ga4": self.include_ga4,
            "include_salesforce": self.include_salesforce,
            "include_ctm": self.include_ctm,
            "include_cross_attribution": self.include_cross_attribution,
            "confidence": self.confidence,
            "ambiguity": self.ambiguity,
            "suggested_clarification": self.suggested_clarification,
            "suggested_options": self.suggested_options,
            "parse_method": self.parse_method,
            "parse_log_id": self.parse_log_id,
            "search_term": self.search_term,
            "search_type": self.search_type,
        }

        if self.date_range:
            result["date_range"] = {
                "type": self.date_range.type,
                "value": self.date_range.value,
                "start_date": self.date_range.start_date,
                "end_date": self.date_range.end_date,
            }

        if self.comparison:
            result["comparison"] = {
                "type": self.comparison.type,
                "entities": self.comparison.entities,
            }

        return result

    def needs_clarification(self) -> bool:
        """Check if this query needs user clarification with context-aware threshold."""
        if self.ambiguity is None:
            return False

        # Different thresholds based on ambiguity type
        # - facility: Critical ambiguity, lower threshold (trigger clarification sooner)
        # - date: Recoverable with defaults, higher threshold
        # - timeout/error: Always clarify
        thresholds = {
            "facility": 0.75,       # Account ambiguity is critical
            "date": 0.85,           # Date ambiguity is recoverable
            "metric": 0.90,         # Metrics have good defaults
            "intent": 0.80,         # Intent ambiguity - standard threshold
            "timeout": 0.60,        # Always clarify on timeout
            "error": 0.60,          # Always clarify on error
            "parse_error": 0.60,    # Always clarify on parse error
        }

        threshold = thresholds.get(self.ambiguity, 0.8)
        return self.confidence < threshold


# System prompt template for query parsing (platform-agnostic)
QUERY_PARSING_SYSTEM_PROMPT_TEMPLATE = """You are a precise query parser for a {platform} advertising analytics system. Extract structured data from natural language queries.

CRITICAL: Return ONLY valid JSON. No markdown, no explanation, just the JSON object.

JSON SCHEMA:
{{
  "facilities": ["ONLY accounts EXPLICITLY mentioned - use EXACT names from AVAILABLE ACCOUNTS"],
  "metrics": {metrics_list},
  "date_range": {{
    "type": "relative|absolute",
    "value": "yesterday|today|last_7_days|last_14_days|last_30_days|last_90_days|this_week|last_week|this_month|last_month|all_time|null",
    "start_date": "YYYY-MM-DD or null",
    "end_date": "YYYY-MM-DD or null"
  }},
  "intent": "performance|comparison|troubleshooting|recommendation|creative_analysis|audience_analysis|cost_analysis|search",
  "comparison": {{
    "type": "account_vs_account|time_period|platform|null",
    "entities": ["entities being compared"]
  }},
  "include_demographics": true/false,
  "include_creatives": true/false,
  "include_ads": true/false,
  "include_ad_groups": true/false,
  "include_keywords": true/false,
  "include_search_terms": true/false,
  "include_ga4": true/false,
  "include_salesforce": true/false,
  "include_ctm": true/false,
  "include_cross_attribution": true/false,
  "confidence": 0.0-1.0,
  "ambiguity": "facility|date|metric|intent|null",
  "suggested_clarification": "question if ambiguous, else null",
  "suggested_options": ["options if ambiguous"],
  "search_term": "the name/text being searched for, or null if not a search query",
  "search_type": "creative|campaign|ad|adset|null"
}}

=== CRITICAL RULES ===

1. SEARCH QUERIES (NEW - HIGHEST PRIORITY):
   When user is SEARCHING for something across accounts, use intent: "search"

   SEARCH PATTERNS - DO NOT ask for account clarification:
   - "which account has..." → intent: "search", extract search_term
   - "find the creative named..." → intent: "search", search_type: "creative"
   - "where is the ad called..." → intent: "search", search_type: "ad"
   - "who has a campaign named..." → intent: "search", search_type: "campaign"
   - "locate the..." → intent: "search"

   For search queries:
   - facilities: [] (empty - we search ALL)
   - ambiguity: null (NOT "facility" - user wants to FIND which account)
   - confidence: 0.9+ (search intent is clear)
   - search_term: extract the exact name being searched for
   - search_type: "creative", "campaign", "ad", or "adset"

2. ACCOUNT MATCHING (FOR NON-SEARCH QUERIES):
   ONLY return accounts that are EXPLICITLY mentioned in the query.
   - If user says "all accounts" or "every account" or "all facilities" or "every facility" → return EMPTY list [], ambiguity: null, confidence: 0.9
   - If the query is an INVENTORY/OVERVIEW query (see patterns below) → return EMPTY list [], ambiguity: null, confidence: 0.85
   - If user mentions NO account AND query asks about a SPECIFIC metric/performance context → return EMPTY list [] and set ambiguity: "facility"
   - NEVER infer or guess accounts. Only match what's explicitly stated.

   INVENTORY/OVERVIEW PATTERNS (do NOT ask for account clarification):
   These queries ask "what do I have" or "show everything" — they want ALL accounts:
   - "what do I have running" / "what ads do I have" / "what campaigns are running"
   - "what google ads do I have" / "what facebook ads do I have"
   - "show me all my campaigns" / "show all campaigns" / "list my campaigns"
   - "what campaigns are active" / "what's currently running" / "what's live"
   - "give me an overview" / "show me everything" / "what's my setup"
   - "how many campaigns" / "how many ads"
   - "how many leads" / "how many leads from meta" / "how many meta leads" / "total leads" / "lead count"
   → facilities: [], ambiguity: null, confidence: 0.85

   KNOWN ABBREVIATIONS (match these to full names):
   - "FR", "fwd recovery", "forward" → "Forward Recovery"
   - "flaggler", "flaglar", "flager" (typos) → "Flagler"
   - "spark", "s2r" → "Spark to Recovery"
   - "golden road", "gr", "golden" → "Golden Road Recovery"
   - "wellness haven", "wellness", "la wellness" → "Wellness Haven"
   - "maple moon", "maple" → "Maple Moon"
   - "stone river" → "Stone River"
   - "crossroads", "cross roads" → "Crossroads"
   - "cliffside", "cliff side" → "Cliffside"
   - "new beginnings" → "New Beginnings"
   - "quest", "quest behavioral" → "Quest Behavioral Health"
   - "better health", "bhc" → "Better Health Consulting"

3. DATE RANGE PARSING (NORMALIZE VALUES):
   Always use these EXACT values for relative dates:
   - "yesterday", "yday" → value: "yesterday"
   - "today", "right now" → value: "today"
   - "currently", "now", "at the moment", "at this time", "running now", "active now", "currently running", "what do I have running", "what's running" → value: "last_30_days"
   - "last week", "lst wek", "past week", "last 7 days", "past 7 days", "last seven days" → value: "last_7_days"
   - "this week" → value: "this_week"
   - "last 2 weeks", "past 2 weeks", "past 14 days", "last 14 days" → value: "last_14_days"
   - "last month", "past month" → value: "last_month"
   - "this month" → value: "this_month"
   - "last 30 days", "past 30 days", "past month" → value: "last_30_days"
   - "last 90 days", "past 90 days", "last quarter" → value: "last_90_days"
   - "recently", "lately" → value: "last_7_days"
   - If NO date mentioned → value: "last_30_days"

   For specific dates like "January 1 to January 15":
   - type: "absolute", start_date: "YYYY-MM-DD", end_date: "YYYY-MM-DD"

4. INTENT DETECTION:
   - "which account has", "find the", "where is", "locate" → "search" (PRIORITY)
   - "how is X doing", "performance", "stats", "metrics" → "performance"
   - "compare", "vs", "versus", "which is better" → "comparison"
   - "why", "what's wrong", "problem", "issue", "worst" → "troubleshooting"
   - "should I", "recommend", "suggest", "improve" → "recommendation"
   - "show ads", "creatives", "ad performance" → "creative_analysis"

5. TYPO TOLERANCE:
   Handle common typos: "performnce" → performance, "lst" → last, "wek" → week

6. DATA SOURCE FLAGS:
   - include_salesforce: Set true when query mentions salesforce, sf leads, sf status, pipeline (in Salesforce context), opportunities, deals, win rate, revenue forecast, sf campaigns
   - include_ctm: Set true when query mentions tracking sources, tracking numbers, call sources, CTM, phone routing
   - include_cross_attribution: Set true when query mentions attribution chain, gclid, end to end, ad to revenue, full funnel (cross-system), google to salesforce

7. CONFIDENCE SCORING:
   - 0.95-1.0: Account explicitly named, date clear, intent obvious
   - 0.85-0.94: Minor typos but account identifiable, OR inventory/overview query (all accounts intent)
   - 0.70-0.84: Account mentioned but slightly ambiguous
   - 0.50-0.69: Clearly asking about a SPECIFIC account's performance but NO account named → set ambiguity: "facility"
   - <0.50: Cannot understand query → set ambiguity

   KEY DISTINCTION:
   - "What do I have running?" = inventory query → confidence: 0.85, no ambiguity (wants all)
   - "How is performance?" = performance query for unknown account → confidence: 0.55, ambiguity: "facility"

8. METRICS ({platform}-specific):
{metrics_rules}

EXAMPLES:
- "for ad group Ad group 1, what are the metrics from March 1 - 15" → metrics: ["ad_groups"], include_ad_groups: true, date_range: {{type: "absolute", start_date: "2026-03-01", end_date: "2026-03-15"}}
- "spark leads yesterday" → facilities: ["Spark to Recovery"], date_range.value: "yesterday"
- "Forward Recovery and Flagler last week" → facilities: ["Forward Recovery", "Flagler"], date_range.value: "last_7_days"
- "How are all accounts doing?" → facilities: [], ambiguity: null, confidence: 0.9, date_range.value: "last_30_days"
- "What google ads do I have running currently?" → facilities: [], ambiguity: null, confidence: 0.85, date_range.value: "last_30_days"
- "What campaigns are active?" → facilities: [], ambiguity: null, confidence: 0.85
- "Show me all my campaigns" → facilities: [], ambiguity: null, confidence: 0.9
- "How is performance?" → facilities: [], ambiguity: "facility", confidence: 0.5
- "Show me performance" → facilities: [], ambiguity: "facility", confidence: 0.5
- "which account has a creative named Image Ad 5" → intent: "search", search_type: "creative", search_term: "Image Ad 5", facilities: [], ambiguity: null
- "find the campaign called Summer Promo" → intent: "search", search_type: "campaign", search_term: "Summer Promo"
- "where is the ad named Lead Gen V2" → intent: "search", search_type: "ad", search_term: "Lead Gen V2"
- "how many leads from meta" → facilities: [], ambiguity: null, confidence: 0.85, date_range.value: "last_30_days", metrics: ["leads"]
- "how many meta leads from yesterday" → facilities: [], ambiguity: null, confidence: 0.9, date_range.value: "yesterday", metrics: ["leads"]
- "total leads this month" → facilities: [], ambiguity: null, confidence: 0.85, date_range.value: "this_month", metrics: ["leads"]
- "how many leads did we get last week" → facilities: [], ambiguity: null, confidence: 0.85, date_range.value: "last_7_days", metrics: ["leads"]\""""

# Platform-specific metric configurations
PLATFORM_METRICS = {
    "meta": {
        "list": '["cpl", "leads", "spend", "ctr", "reach", "impressions", "clicks", "cpm", "frequency", "admits", "admissions", "cost_per_admit", "admission_rate"]',
        "rules": """   - "CPL", "cost per lead", "lead cost" → cpl
   - "CTR", "click rate", "click through" → ctr
   - "spend", "cost", "budget" → spend
   - "leads", "conversions", "form fills" → leads
   - "reach", "unique users" → reach
   - "frequency", "times shown" → frequency
   - "CPM", "cost per thousand" → cpm
   - "admits", "admissions", "admitted", "admission count" → admits
   - "cost per admit", "cost per admission" → cost_per_admit
   - "admission rate", "admit rate", "conversion to admit" → admission_rate"""
    },
    "google": {
        "list": '["cost", "conversions", "cpa", "roas", "clicks", "impressions", "ctr", "quality_score", "keywords", "search_terms", "ad_groups", "admits", "admissions", "cost_per_admit", "admission_rate", "website", "landing_pages", "traffic_sources", "bounce_rate", "sessions", "page_views", "referrers", "scroll_depth", "events", "user_types", "hourly_patterns", "site_search", "engagement", "acquisition", "salesforce_leads", "salesforce_pipeline", "salesforce_campaigns", "sf_status", "tracking_sources", "tracking_numbers", "call_sources", "cross_attribution", "full_funnel", "gclid_chain", "ad_to_revenue", "opportunities", "win_rate", "revenue", "forecast"]',
        "rules": """   - "CPA", "cost per conversion", "cost per acquisition" → cpa
   - "ROAS", "return on ad spend", "return" → roas
   - "CTR", "click rate", "click through" → ctr
   - "spend", "cost", "budget" → cost
   - "conversions", "leads", "calls" → conversions
   - "quality score", "QS" → quality_score
   - "keywords", "keyword performance" → keywords
   - "search terms", "search queries", "what people searched" → search_terms
   - "ad group", "ad groups", "adgroup", "for ad group" → ad_groups (set include_ad_groups: true)
   - "admits", "admissions", "admitted", "admission count" → admits
   - "cost per admit", "cost per admission" → cost_per_admit
   - "admission rate", "admit rate", "conversion to admit" → admission_rate
   - "website", "site performance", "web analytics", "GA4" → website
   - "landing pages", "landing page performance" → landing_pages
   - "traffic sources", "where traffic comes from", "channels" → traffic_sources
   - "bounce rate", "bounces" → bounce_rate
   - "sessions", "visits", "website visits" → sessions
   - "page views", "pageviews", "pages viewed" → page_views
   - "referrers", "referral sources", "referring sites" → referrers
   - "scroll depth", "how far people scroll" → scroll_depth
   - "events", "site events", "key events" → events
   - "user types", "new vs returning", "returning users" → user_types
   - "hourly patterns", "time of day", "peak hours" → hourly_patterns
   - "site search", "on-site search", "what people search on site" → site_search
   - "engagement", "engagement rate", "user engagement" → engagement
   - "acquisition", "user acquisition", "new user sources" → acquisition
   - "salesforce leads", "sf leads", "sf lead status" → salesforce_leads
   - "salesforce pipeline", "sf pipeline", "pipeline stages" → salesforce_pipeline
   - "salesforce campaigns", "sf campaigns" → salesforce_campaigns
   - "sf status", "salesforce status" → sf_status
   - "tracking sources", "call tracking sources", "CTM sources" → tracking_sources
   - "tracking numbers", "call tracking numbers" → tracking_numbers
   - "call sources", "where calls come from" → call_sources
   - "cross attribution", "attribution chain" → cross_attribution
   - "full funnel", "end to end", "ad to revenue" → full_funnel
   - "gclid", "gclid chain", "click chain" → gclid_chain
   - "ad to revenue", "spend to revenue" → ad_to_revenue
   - "opportunities", "deals", "open deals" → opportunities
   - "win rate", "close rate" → win_rate
   - "revenue", "total revenue", "deal value" → revenue
   - "forecast", "revenue forecast", "pipeline forecast" → forecast"""
    }
}


def get_system_prompt(platform: str) -> str:
    """Generate platform-specific system prompt."""
    platform_lower = platform.lower()
    config = PLATFORM_METRICS.get(platform_lower, PLATFORM_METRICS["meta"])

    return QUERY_PARSING_SYSTEM_PROMPT_TEMPLATE.format(
        platform=platform.title(),
        metrics_list=config["list"],
        metrics_rules=config["rules"]
    )


class SmartQueryParser:
    """
    Claude-powered query parser for high-accuracy extraction.

    Uses Claude Haiku for fast parsing (~100ms).
    Platform-agnostic: Works for both Google Ads and Meta Ads.
    No regex fallback: Returns clarification request on timeout/error.
    """

    # Class-level shared state for adaptive timeout (persists across instances)
    # deque(maxlen=20) is thread-safe for append and auto-evicts oldest entries
    _shared_response_times: deque = deque(maxlen=20)
    _timeout_base: float = 25.0
    _timeout_min: float = 25.0
    _timeout_max: float = 45.0

    def __init__(self, platform: str = "meta"):
        """
        Initialize SmartQueryParser.

        Args:
            platform: "meta" or "google" - affects system prompt and metrics
        """
        self.client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        self.platform = platform.lower()
        # Use the project's default model (sonnet) for better conversational query understanding
        self.model = settings.ANTHROPIC_MODEL

    @property
    def timeout(self) -> float:
        """Adaptive timeout based on recent response performance (shared across instances)."""
        if not self._shared_response_times:
            return self._timeout_base

        # Calculate average of last 10 response times (convert deque to list first — deque doesn't support slicing)
        recent = list(self._shared_response_times)[-10:]
        avg_time = sum(recent) / len(recent)

        # Set timeout to 2x average, bounded by min/max
        adaptive = max(self._timeout_min, min(self._timeout_max, avg_time * 2))
        return adaptive

    def _record_response_time(self, elapsed: float):
        """Record response time for adaptive timeout calculation (shared across instances)."""
        SmartQueryParser._shared_response_times.append(elapsed)

    def _get_account_aliases_text(self, organization_id: Optional[str] = None, db=None) -> str:
        """
        Generate account aliases text from FacilityRegistry.

        Uses org-scoped registry when organization_id is provided so only
        that org's account aliases appear in the Claude system prompt.

        Returns formatted string like:
        - "spark", "s2r" → Spark to Recovery
        - "flaggler", "flager" → Flagler
        """
        try:
            from app.llm.facility_registry import FacilityRegistry
            registry = FacilityRegistry.get_instance(db=db, organization_id=organization_id)

            aliases_lines = []
            for facility in registry.get_all_facilities():
                # Get variations that differ from canonical name
                variations = [v for v in facility.variations
                             if v.lower() != facility.canonical_name.lower()]
                if variations:
                    # Take up to 4 variations to keep prompt concise
                    var_text = ", ".join([f'"{v}"' for v in variations[:4]])
                    aliases_lines.append(f'- {var_text} → {facility.canonical_name}')

            return "\n".join(aliases_lines)
        except Exception as e:
            logger.warning(f"Could not load facility aliases: {e}")
            return ""

    async def parse(
        self,
        query: str,
        available_accounts: List[Dict[str, str]],
        conversation_context: Optional[Dict] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
        campaign_map: Optional[List[Dict[str, str]]] = None,
        db=None,
        user_tz: str = "America/New_York",
    ) -> ParsedQuery:
        """
        Parse a query using Claude for high accuracy.

        Args:
            query: User's natural language query
            available_accounts: List of available Meta accounts [{name, account_id}, ...]
            conversation_context: Optional context from previous messages
            user_id: User ID for accuracy log attribution
            organization_id: Organization ID for accuracy log attribution

        Returns:
            ParsedQuery with extracted information
        """
        parse_start = time.time()
        parsed: Optional[ParsedQuery] = None
        try:
            # SECURITY: Sanitize user input to detect/log prompt injection attempts
            sanitized_query = sanitize_user_input(query)

            # Build the prompt with facility variations
            account_list = "\n".join([
                f"- {acc['name']} (ID: {acc['account_id']})"
                for acc in available_accounts
            ])

            # Get facility variations from org-scoped registry for better matching
            facility_aliases = self._get_account_aliases_text(organization_id=organization_id, db=db)

            context_summary = ""
            if conversation_context:
                context_summary = f"""
PREVIOUS CONTEXT:
- Last facility: {conversation_context.get('last_facility', 'None')}
- Last date range: {conversation_context.get('last_date_range', 'None')}
- Last intent: {conversation_context.get('last_intent', 'None')}
"""

            # Build optional campaign→facility mapping block
            campaign_map_text = ""
            if campaign_map:
                lines = [
                    f'- "{m["campaign_name"]}" → {m["facility_name"]}'
                    for m in campaign_map
                    if m.get("campaign_name") and m.get("facility_name")
                ]
                if lines:
                    campaign_map_text = (
                        "\nCAMPAIGN TO FACILITY MAPPING "
                        "(use this to resolve campaign names back to a facility when the user mentions a campaign by name):\n"
                        + "\n".join(lines)
                        + "\n"
                    )

            # SECURITY: Use sanitized query to prevent prompt injection
            try:
                today_str = datetime.now(ZoneInfo(user_tz)).strftime("%Y-%m-%d")
            except Exception:
                today_str = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
            user_message = f"""TODAY'S DATE: {today_str} (use this year when inferring years for partial dates like "Feb 23 - March 2")

AVAILABLE ACCOUNTS:
{account_list}

ACCOUNT ALIASES (use these to match abbreviations/typos to proper names):
{facility_aliases}
{campaign_map_text}{context_summary}
USER QUERY: "{sanitized_query}"

IMPORTANT: Only return accounts that are EXPLICITLY mentioned. "spark" = "Spark to Recovery", "flaggler" = "Flagler", etc.

Parse this query and return ONLY the JSON:"""

            # Call Claude with adaptive timeout and track response time
            start_time = time.time()

            response = await asyncio.wait_for(
                self._call_claude(user_message, user_id=user_id, organization_id=organization_id),
                timeout=self.timeout
            )

            # Record successful response time for adaptive timeout
            elapsed = time.time() - start_time
            self._record_response_time(elapsed)

            # Parse JSON response
            parsed_json = self._extract_json(response)

            if parsed_json:
                parsed = self._json_to_parsed_query(query, parsed_json, available_accounts,
                                                     organization_id=organization_id, db=db)
            else:
                logger.warning("Failed to parse JSON from Claude response, requesting clarification")
                logger.debug(f"Raw Claude response (parse failure): {response!r}")
                PARSE_FAILURE_COUNTER.labels(platform=self.platform).inc()
                parsed = self._build_parse_error_response(query, "Could not understand the response format")

            # Absolute date override: if Claude returned a relative/default date range
            # but the query contains an explicit absolute date pattern (e.g. "Feb 23 to Mar 2"),
            # override with regex-extracted dates. This is a pure safety net — Claude should
            # handle this, but doesn't reliably when confidence is low or intent is uncertain.
            if parsed.date_range and not parsed.date_range.start_date:
                extracted = _extract_absolute_date_range(query)
                if extracted:
                    parsed.date_range = DateRange(
                        type=extracted["type"],
                        start_date=extracted["start_date"],
                        end_date=extracted["end_date"],
                    )
                    logger.info(
                        f"[date-override] Regex extracted absolute dates from query: "
                        f"{extracted['start_date']} to {extracted['end_date']}"
                    )

            return parsed

        except asyncio.TimeoutError:
            logger.warning(f"Claude parsing timed out after {self.timeout}s, requesting clarification")
            parsed = self._build_timeout_response(query)
            return parsed
        except Exception as e:
            import traceback as _tb
            logger.error(f"Error in smart parsing: {e}\n{_tb.format_exc()}")
            parsed = self._build_error_response(query, str(e))
            return parsed
        finally:
            if parsed is not None:
                response_time_ms = int((time.time() - parse_start) * 1000)
                try:
                    from app.services.parser_accuracy_service import ParserAccuracyService
                    ParserAccuracyService.log_parse(
                        parsed=parsed,
                        response_time_ms=response_time_ms,
                        platform=self.platform,
                        user_id=user_id,
                        organization_id=organization_id,
                    )
                except Exception as log_err:
                    logger.error(f"Parser accuracy logging failed (non-blocking): {log_err}")

    async def _call_claude(
        self,
        user_message: str,
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> str:
        """Call Claude API for parsing."""
        system_prompt = get_system_prompt(self.platform)
        start_time = time.time()
        # Run synchronous API call in thread pool
        response = await asyncio.to_thread(
            lambda: self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=system_prompt,
                messages=[{"role": "user", "content": user_message}]
            )
        )

        # Track token usage to DB via canonical tracker
        if hasattr(response, 'usage'):
            TokenUsageTracker.track_usage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                model=self.model,
                endpoint="/llm/query-parsing",
                call_type="non_streaming",
                user_id=user_id,
                organization_id=organization_id,
                request_type="query_parsing",
                response_time_ms=int((time.time() - start_time) * 1000),
            )

        return response.content[0].text

    def _extract_json(self, response: str) -> Optional[Dict]:
        """Extract JSON from Claude's response."""
        try:
            # Try direct JSON parse
            return json.loads(response.strip())
        except json.JSONDecodeError:
            pass

        # Try to find JSON in the response using non-greedy matching
        try:
            import re
            # Use non-greedy pattern and try to find balanced braces
            # First try to find JSON that starts at beginning or after whitespace/newline
            json_match = re.search(r'(?:^|\s)(\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})', response)
            if json_match:
                return json.loads(json_match.group(1))
            # Fallback: try simple non-greedy match
            json_match = re.search(r'\{[\s\S]*?\}(?=\s*$)', response)
            if json_match:
                return json.loads(json_match.group())
        except (json.JSONDecodeError, AttributeError):
            pass

        return None

    def _json_to_parsed_query(
        self,
        query: str,
        parsed: Dict,
        available_accounts: List[Dict],
        organization_id: Optional[str] = None,
        db=None,
    ) -> ParsedQuery:
        """Convert parsed JSON to ParsedQuery object."""
        from app.llm.facility_registry import FacilityRegistry, ABBREVIATION_PRIORITY, Platform

        # Map facility names to account IDs
        account_ids = []
        facilities = parsed.get("facilities") or []
        matched_facilities = []  # Track canonical names for better accuracy

        # Ensure facilities is a list and filter out None/non-string values
        if not isinstance(facilities, list):
            facilities = []
        facilities = [f for f in facilities if f and isinstance(f, str)]

        # Get org-scoped registry for smart lookups (prevents cross-tenant data leakage)
        registry = FacilityRegistry.get_instance(db=db, organization_id=organization_id)
        platform = Platform.META if self.platform == "meta" else Platform.GOOGLE

        for facility in facilities:
            matched = False
            facility_lower = facility.lower().strip()

            # 0. PRIORITY: Check abbreviation lookup first (highest priority)
            if facility_lower in ABBREVIATION_PRIORITY:
                canonical = ABBREVIATION_PRIORITY[facility_lower]
                # Find matching account for this canonical name
                for acc in available_accounts:
                    if acc["name"].lower().strip() == canonical.lower():
                        account_ids.append(acc["account_id"])
                        matched_facilities.append(canonical)
                        matched = True
                        logger.debug(f"Abbreviation match: '{facility}' → '{canonical}'")
                        break
                # If no direct account match, try registry lookup
                if not matched:
                    result = registry.find_facility_smart(canonical, platform)
                    if result:
                        facility_mapping, _ = result
                        ids = facility_mapping.meta_account_ids if self.platform == "meta" else facility_mapping.google_customer_ids
                        if ids:
                            account_ids.extend(ids)
                            matched_facilities.append(facility_mapping.canonical_name)
                            matched = True

            if matched:
                continue

            # 1. Try exact match in available accounts
            for acc in available_accounts:
                if facility_lower == acc["name"].lower().strip():
                    account_ids.append(acc["account_id"])
                    matched_facilities.append(acc["name"])
                    matched = True
                    break

            if matched:
                continue

            # 2. Try registry smart lookup (includes fuzzy matching)
            result = registry.find_facility_smart(facility, platform, min_confidence=0.7)
            if result:
                facility_mapping, confidence = result
                ids = facility_mapping.meta_account_ids if self.platform == "meta" else facility_mapping.google_customer_ids
                if ids:
                    account_ids.extend(ids)
                    matched_facilities.append(facility_mapping.canonical_name)
                    matched = True
                    logger.debug(f"Registry match: '{facility}' → '{facility_mapping.canonical_name}' (confidence: {confidence:.2f})")

            if matched:
                continue

            # 3. Try starts-with match (for partial names like "Forward" -> "Forward Recovery")
            for acc in available_accounts:
                acc_name_lower = acc["name"].lower().strip()
                if acc_name_lower.startswith(facility_lower) or facility_lower.startswith(acc_name_lower):
                    account_ids.append(acc["account_id"])
                    matched_facilities.append(acc["name"])
                    matched = True
                    break

            if matched:
                continue

            # 4. Try word-based matching (all words in facility must be in account name)
            facility_words = set(facility_lower.split())
            for acc in available_accounts:
                acc_words = set(acc["name"].lower().split())
                # At least 50% of facility words must match, and at least one significant word
                matching_words = facility_words & acc_words
                significant_matches = [w for w in matching_words if len(w) >= 4]
                if len(matching_words) >= len(facility_words) * 0.5 and significant_matches:
                    account_ids.append(acc["account_id"])
                    matched_facilities.append(acc["name"])
                    break

        # Use canonical facility names when available (more accurate for downstream)
        final_facilities = matched_facilities if matched_facilities else facilities

        # Parse date range
        date_range_data = parsed.get("date_range", {})
        date_range = DateRange(
            type=date_range_data.get("type", "relative"),
            value=date_range_data.get("value", "last_30_days"),
            start_date=date_range_data.get("start_date"),
            end_date=date_range_data.get("end_date"),
        )

        # Parse comparison
        comparison_data = parsed.get("comparison", {})
        comparison = None
        if comparison_data and comparison_data.get("type"):
            comparison = ComparisonInfo(
                type=comparison_data.get("type"),
                entities=comparison_data.get("entities", [])
            )

        # Validate and clamp confidence to 0.0-1.0 range
        raw_confidence = parsed.get("confidence", 0.9)
        try:
            confidence = float(raw_confidence)
            confidence = max(0.0, min(1.0, confidence))
        except (ValueError, TypeError):
            confidence = 0.9  # Default if invalid

        # Apply multi-factor confidence calibration
        # Pass parsed data for intent/date clarity analysis
        parsed_with_query = {**parsed, "raw_query": query}
        confidence = self._calibrate_confidence(confidence, final_facilities, account_ids, parsed_with_query)

        # Ensure intent has a valid value (Claude might return null for unrelated queries)
        intent = parsed.get("intent") or "performance"

        result = ParsedQuery(
            raw_query=query,
            facilities=final_facilities,
            account_ids=account_ids,
            metrics=parsed.get("metrics") or [],
            date_range=date_range,
            intent=intent,
            comparison=comparison,
            include_demographics=parsed.get("include_demographics", False),
            include_creatives=parsed.get("include_creatives", False),
            include_ads=parsed.get("include_ads", False),
            include_ad_groups=parsed.get("include_ad_groups", False),
            include_ga4=parsed.get("include_ga4", False),
            include_salesforce=parsed.get("include_salesforce", False),
            include_ctm=parsed.get("include_ctm", False),
            include_cross_attribution=parsed.get("include_cross_attribution", False),
            confidence=confidence,
            ambiguity=parsed.get("ambiguity"),
            suggested_clarification=parsed.get("suggested_clarification"),
            suggested_options=parsed.get("suggested_options", []),
            parse_method="claude",
            search_term=parsed.get("search_term"),
            search_type=parsed.get("search_type"),
        )

        # Post-parse detection: ensure data source flags are set even if Claude missed them
        query_lower = query.lower()
        metrics_lower = {m.lower() for m in (result.metrics or [])}

        # Salesforce detection
        sf_keywords = {'salesforce', 'sf_leads', 'sf_status', 'salesforce_leads', 'salesforce_pipeline',
                       'salesforce_campaigns', 'opportunities', 'win_rate', 'revenue', 'forecast',
                       'pipeline', 'deals', 'sf_campaigns'}
        if any(m in sf_keywords for m in metrics_lower) or _re.search(
            r'\b(salesforce|sf leads?|sf status|opportunit|pipeline|win rate|deal|forecast|sf campaign)\b',
            query_lower
        ):
            result.include_salesforce = True

        # CTM detection
        ctm_keywords = {'tracking_sources', 'tracking_numbers', 'call_sources'}
        if any(m in ctm_keywords for m in metrics_lower) or _re.search(
            r'\b(tracking source|tracking number|ctm|call source|phone rout)\b',
            query_lower
        ):
            result.include_ctm = True

        # Cross-attribution detection
        attr_keywords = {'cross_attribution', 'full_funnel', 'gclid_chain', 'ad_to_revenue'}
        if any(m in attr_keywords for m in metrics_lower) or _re.search(
            r'\b(attribution chain|gclid|end.to.end|ad.to.revenue|google.to.salesforce|full funnel)\b',
            query_lower
        ):
            result.include_cross_attribution = True

        return result

    def _calibrate_confidence(
        self,
        raw_confidence: float,
        facilities: List[str],
        account_ids: List[str],
        parsed_data: Optional[Dict] = None
    ) -> float:
        """
        Calibrate confidence scores based on multiple factors.

        Multi-factor calibration considers:
        1. Facility mapping success (existing)
        2. Match ratio for partial matches (NEW)
        3. Intent clarity (NEW)
        4. Date parsing clarity (NEW)

        Updated Testing Results (Jan 2026 after FacilityRegistry fixes):
        - Query parsing accuracy: 100% (6/6 tests)
        - Registry mapping accuracy: 100% (4/4 facilities)
        - Full pipeline accuracy: 100% (3/3 tests)
        """
        calibrated = raw_confidence

        # Factor 1: Facility mapping success with match ratio
        if facilities and account_ids:
            match_ratio = len(account_ids) / len(facilities)
            if match_ratio >= 1.0:
                # All facilities matched - small boost
                calibrated = min(1.0, calibrated + 0.03)
            elif match_ratio >= 0.5:
                # Partial match - neutral
                pass
            else:
                # Poor match ratio - slight penalty
                calibrated = max(0.5, calibrated - 0.10)
        elif facilities and not account_ids:
            # Found facility names but couldn't match to accounts - significant penalty
            calibrated = max(0.4, calibrated - 0.20)

        # Factor 2: Intent clarity (if parsed_data available)
        if parsed_data:
            intent = parsed_data.get("intent")
            ambiguity = parsed_data.get("ambiguity")

            # Ambiguous intents that are often inferred
            ambiguous_intents = ["recommendation", "troubleshooting"]

            if intent in ambiguous_intents and ambiguity is None:
                # Intent may be inferred incorrectly, slight penalty
                calibrated = max(0.6, calibrated - 0.05)

            # Factor 3: Date clarity
            date_range = parsed_data.get("date_range", {})
            raw_query = parsed_data.get("raw_query", "").lower()

            if date_range.get("type") == "absolute":
                # Absolute dates are explicit - slight boost
                calibrated = min(1.0, calibrated + 0.02)
            elif date_range.get("value") == "last_30_days":
                # Check if default was assumed (no date terms in query)
                date_terms = ["day", "week", "month", "yesterday", "today", "last", "this"]
                if not any(term in raw_query for term in date_terms):
                    # Default date was assumed - slight penalty
                    calibrated = max(0.5, calibrated - 0.03)

        # Light compression only for very high raw scores to prevent overconfidence
        if raw_confidence >= 0.98:
            calibrated = min(calibrated, 0.95)

        # Ensure reasonable bounds
        calibrated = max(0.0, min(1.0, calibrated))

        if abs(raw_confidence - calibrated) > 0.01:
            logger.debug(f"Confidence calibrated: {raw_confidence:.2f} → {calibrated:.2f}")

        return calibrated

    def _build_timeout_response(self, query: str) -> ParsedQuery:
        """
        Build a response requesting clarification when Claude times out.

        Instead of falling back to regex (which may produce incorrect results),
        we ask the user to try again or be more specific.
        """
        return ParsedQuery(
            raw_query=query,
            facilities=[],
            account_ids=[],
            metrics=[],
            date_range=DateRange(type="relative", value="last_30_days"),
            intent="performance",
            confidence=0.5,
            ambiguity="timeout",
            suggested_clarification="I'm having trouble understanding your request. Could you please try again or be more specific?",
            suggested_options=["Try again", "Simplify your question"],
            parse_method="timeout",
        )

    def _build_error_response(self, query: str, error: str) -> ParsedQuery:
        """
        Build a response requesting clarification when parsing fails.

        Instead of guessing with regex, we ask the user to rephrase.
        """
        logger.warning(f"Building error response for query: {query}, error: {error}")
        return ParsedQuery(
            raw_query=query,
            facilities=[],
            account_ids=[],
            metrics=[],
            date_range=DateRange(type="relative", value="last_30_days"),
            intent="performance",
            confidence=0.4,
            ambiguity="error",
            suggested_clarification="I encountered an issue understanding your request. Could you please rephrase your question?",
            suggested_options=["Rephrase question"],
            parse_method="error",
        )

    def _build_parse_error_response(self, query: str, error: str) -> ParsedQuery:
        """
        Build a response when JSON parsing fails.

        This is a fallback when Claude returns an unparseable response.
        """
        logger.warning(f"Building parse error response for query: {query}, error: {error}")
        return ParsedQuery(
            raw_query=query,
            facilities=[],
            account_ids=[],
            metrics=[],
            date_range=DateRange(type="relative", value="last_30_days"),
            intent="performance",
            confidence=0.5,
            ambiguity="parse_error",
            suggested_clarification="I had trouble processing your request. Could you try rephrasing it?",
            suggested_options=["Try a simpler question", "Be more specific about what you want to know"],
            parse_method="parse_error",
        )
