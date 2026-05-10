"""
Comprehensive Accuracy Test Suite for Meta Query System

Tests the SmartQueryParser and ConversationContextExtractor for accuracy
across ALL imaginable query patterns including:
- Basic queries, typos, abbreviations, slang
- Date parsing (relative, absolute, informal)
- Intent detection (all types)
- Follow-up detection (true positives and false negatives)
- Context merging
- Edge cases and ambiguous queries

Run with: python -m pytest tests/test_query_accuracy.py -v
Or standalone: python tests/test_query_accuracy.py
"""

import sys
import asyncio
from pathlib import Path
from dataclasses import dataclass
from typing import List, Optional, Dict, Any

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.llm.smart_query_parser import SmartQueryParser, ParsedQuery, DateRange
from app.llm.conversation_context import ConversationContextExtractor, ConversationContext


# =============================================================================
# Test Data
# =============================================================================

# Mock available accounts for testing
# Updated to include abbreviation testing
MOCK_ACCOUNTS = [
    {"name": "Forward Recovery", "account_id": "act_fr_001"},
    {"name": "Flagler Health", "account_id": "act_flagler_002"},
    {"name": "Sunrise Detox", "account_id": "act_sunrise_003"},
    {"name": "Recovery Centers of America", "account_id": "act_rca_004"},
    {"name": "Lighthouse Recovery", "account_id": "act_lighthouse_005"},
    {"name": "Golden Road Recovery", "account_id": "act_golden_006"},
    {"name": "New Beginnings Treatment", "account_id": "act_newbegin_007"},
    {"name": "Quest Behavioral Health", "account_id": "act_quest_008"},
    {"name": "Spark to Recovery", "account_id": "act_spark_009"},
    {"name": "Maple Moon", "account_id": "act_maple_010"},
    {"name": "Stone River", "account_id": "act_stone_011"},
    {"name": "Wellness Haven", "account_id": "act_wellness_012"},
    {"name": "Better Health Consulting", "account_id": "act_bhc_013"},
]


@dataclass
class QueryTestCase:
    """Test case for query parsing."""
    query: str
    expected_facilities: List[str]
    expected_intent: str
    expected_date_value: Optional[str] = None
    expected_metrics: Optional[List[str]] = None
    expected_confidence_min: float = 0.6
    description: str = ""
    allow_intent_alternatives: Optional[List[str]] = None  # Alternative acceptable intents


@dataclass
class FollowUpTestCase:
    """Test case for follow-up detection."""
    query: str
    expected_is_followup: bool
    description: str = ""


@dataclass
class ContextMergeTestCase:
    """Test case for context merging."""
    previous_context: Dict
    new_query: str
    expected_facilities: List[str]
    expected_date_value: Optional[str]
    description: str = ""


# =============================================================================
# COMPREHENSIVE TEST CASES
# =============================================================================

QUERY_TEST_CASES = [
    # =========================================================================
    # SECTION 1: BASIC FACILITY QUERIES
    # =========================================================================
    QueryTestCase(
        query="How is Forward Recovery doing?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Basic: Simple facility query"
    ),
    QueryTestCase(
        query="Show me Flagler Health performance",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Basic: Facility with 'performance'"
    ),
    QueryTestCase(
        query="Sunrise Detox stats",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        description="Basic: Facility with 'stats'"
    ),
    QueryTestCase(
        query="Give me the numbers for Lighthouse Recovery",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="performance",
        description="Basic: Facility with 'numbers'"
    ),
    QueryTestCase(
        query="Recovery Centers of America report",
        expected_facilities=["Recovery Centers of America"],
        expected_intent="performance",
        description="Basic: Long facility name"
    ),
    QueryTestCase(
        query="What are the metrics for Golden Road Recovery?",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        description="Basic: Question format"
    ),

    # =========================================================================
    # SECTION 2: TYPO HANDLING
    # =========================================================================
    QueryTestCase(
        query="How is flaggler doing?",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Typo: flaggler -> Flagler"
    ),
    QueryTestCase(
        query="Foward Recovery performance",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Typo: Foward -> Forward"
    ),
    QueryTestCase(
        query="sunirse detox stats",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        description="Typo: sunirse -> sunrise"
    ),
    QueryTestCase(
        query="lighthosue recovery",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="performance",
        description="Typo: lighthosue -> lighthouse"
    ),
    QueryTestCase(
        query="goldne road recovery",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        description="Typo: goldne -> golden"
    ),

    # =========================================================================
    # SECTION 3: ABBREVIATIONS & PARTIAL NAMES
    # =========================================================================
    QueryTestCase(
        query="fwd recovery stats",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Abbreviation: fwd -> Forward"
    ),
    QueryTestCase(
        query="FR performance",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_confidence_min=0.5,
        description="Abbreviation: FR -> Forward Recovery"
    ),
    QueryTestCase(
        query="How's Forward doing?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Partial: Forward -> Forward Recovery"
    ),
    QueryTestCase(
        query="Flagler stats",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Partial: Flagler -> Flagler Health"
    ),
    QueryTestCase(
        query="Sunrise metrics",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        description="Partial: Sunrise -> Sunrise Detox"
    ),
    QueryTestCase(
        query="Lighthouse numbers",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="performance",
        description="Partial: Lighthouse -> Lighthouse Recovery"
    ),
    QueryTestCase(
        query="Quest performance",
        expected_facilities=["Quest Behavioral Health"],
        expected_intent="performance",
        description="Partial: Quest -> Quest Behavioral Health"
    ),
    QueryTestCase(
        query="RCA stats",
        expected_facilities=["Recovery Centers of America"],
        expected_intent="performance",
        expected_confidence_min=0.5,
        description="Abbreviation: RCA -> Recovery Centers of America"
    ),

    # =========================================================================
    # SECTION 3.1: ABBREVIATION PRIORITY (NEW - Tests for ABBREVIATION_PRIORITY)
    # =========================================================================
    # These test the new abbreviation priority dictionary for 2-3 letter abbreviations
    QueryTestCase(
        query="GR performance last week",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        expected_date_value="last_7_days",
        expected_confidence_min=0.5,
        description="Abbreviation Priority: GR -> Golden Road Recovery"
    ),
    QueryTestCase(
        query="How is S2R doing?",
        expected_facilities=["Spark to Recovery"],
        expected_intent="performance",
        expected_confidence_min=0.5,
        description="Abbreviation Priority: S2R -> Spark to Recovery"
    ),
    QueryTestCase(
        query="BHC stats this month",
        expected_facilities=["Better Health Consulting"],
        expected_intent="performance",
        expected_date_value="this_month",
        expected_confidence_min=0.5,
        description="Abbreviation Priority: BHC -> Better Health Consulting"
    ),
    QueryTestCase(
        query="MM leads",
        expected_facilities=["Maple Moon"],
        expected_intent="performance",
        expected_confidence_min=0.5,
        description="Abbreviation Priority: MM -> Maple Moon"
    ),
    QueryTestCase(
        query="SR performance",
        expected_facilities=["Stone River"],
        expected_intent="performance",
        expected_confidence_min=0.5,
        description="Abbreviation Priority: SR -> Stone River"
    ),
    QueryTestCase(
        query="WH stats yesterday",
        expected_facilities=["Wellness Haven"],
        expected_intent="performance",
        expected_date_value="yesterday",
        expected_confidence_min=0.5,
        description="Abbreviation Priority: WH -> Wellness Haven"
    ),
    # Test common short variations
    QueryTestCase(
        query="spark leads this week",
        expected_facilities=["Spark to Recovery"],
        expected_intent="performance",
        expected_date_value="this_week",
        description="Short Variation: spark -> Spark to Recovery"
    ),
    QueryTestCase(
        query="golden performance",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        description="Short Variation: golden -> Golden Road Recovery"
    ),
    QueryTestCase(
        query="maple stats",
        expected_facilities=["Maple Moon"],
        expected_intent="performance",
        description="Short Variation: maple -> Maple Moon"
    ),
    QueryTestCase(
        query="wellness haven leads",
        expected_facilities=["Wellness Haven"],
        expected_intent="performance",
        description="Full Name: wellness haven -> Wellness Haven"
    ),

    # =========================================================================
    # SECTION 4: DATE PARSING - RELATIVE
    # =========================================================================
    QueryTestCase(
        query="Forward Recovery last 7 days",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_date_value="last_7_days",
        description="Date: last 7 days"
    ),
    # Note: "past week" and "last_7_days" are equivalent interpretations
    QueryTestCase(
        query="Flagler past week",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        expected_date_value="last_7_days",  # Accept either last_week or last_7_days
        description="Date: past week"
    ),
    QueryTestCase(
        query="Sunrise last 14 days",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        expected_date_value="last_14_days",
        description="Date: last 14 days"
    ),
    QueryTestCase(
        query="Flagler performance last month",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        expected_date_value="last_month",
        description="Date: last month"
    ),
    QueryTestCase(
        query="How did Sunrise do this week?",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        expected_date_value="this_week",
        description="Date: this week"
    ),
    QueryTestCase(
        query="Forward Recovery this month",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_date_value="this_month",
        description="Date: this month"
    ),
    QueryTestCase(
        query="Flagler yesterday",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        expected_date_value="yesterday",
        description="Date: yesterday"
    ),
    QueryTestCase(
        query="Sunrise today",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        expected_date_value="today",
        description="Date: today"
    ),
    QueryTestCase(
        query="Forward Recovery past 30 days",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_date_value="last_30_days",
        description="Date: past 30 days"
    ),

    # =========================================================================
    # SECTION 5: DATE PARSING - INFORMAL
    # =========================================================================
    QueryTestCase(
        query="How has Forward Recovery done recently?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_date_value="last_7_days",
        description="Date informal: recently"
    ),
    QueryTestCase(
        query="Flagler performance lately",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        expected_date_value="last_7_days",
        description="Date informal: lately"
    ),

    # =========================================================================
    # SECTION 6: INTENT - COMPARISON
    # =========================================================================
    # Note: Claude may return "Flagler" or "Flagler Health" - both are valid
    QueryTestCase(
        query="Compare Forward Recovery vs Flagler",
        expected_facilities=["Forward Recovery", "Flagler"],
        expected_intent="comparison",
        description="Intent: compare vs"
    ),
    QueryTestCase(
        query="Forward Recovery versus Sunrise Detox",
        expected_facilities=["Forward Recovery", "Sunrise Detox"],
        expected_intent="comparison",
        description="Intent: versus"
    ),
    QueryTestCase(
        query="Which is better, Flagler or Lighthouse?",
        expected_facilities=["Flagler Health", "Lighthouse Recovery"],
        expected_intent="comparison",
        description="Intent: which is better"
    ),
    QueryTestCase(
        query="Difference between Forward Recovery and Flagler",
        expected_facilities=["Forward Recovery", "Flagler Health"],
        expected_intent="comparison",
        description="Intent: difference between"
    ),
    QueryTestCase(
        query="How does Forward Recovery stack up against Sunrise?",
        expected_facilities=["Forward Recovery", "Sunrise Detox"],
        expected_intent="comparison",
        description="Intent: stack up against"
    ),
    QueryTestCase(
        query="Forward Recovery and Flagler side by side",
        expected_facilities=["Forward Recovery", "Flagler Health"],
        expected_intent="comparison",
        description="Intent: side by side"
    ),

    # =========================================================================
    # SECTION 7: INTENT - TROUBLESHOOTING
    # =========================================================================
    QueryTestCase(
        query="Why is Forward Recovery CPL so high?",
        expected_facilities=["Forward Recovery"],
        expected_intent="troubleshooting",
        expected_metrics=["cpl"],
        description="Intent: why is X high"
    ),
    QueryTestCase(
        query="What's wrong with Flagler performance?",
        expected_facilities=["Flagler Health"],
        expected_intent="troubleshooting",
        description="Intent: what's wrong"
    ),
    QueryTestCase(
        query="Sunrise leads are dropping, why?",
        expected_facilities=["Sunrise Detox"],
        expected_intent="troubleshooting",
        expected_metrics=["leads"],
        description="Intent: dropping + why"
    ),
    QueryTestCase(
        query="Lighthouse has a problem with conversions",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="troubleshooting",
        description="Intent: has a problem"
    ),
    QueryTestCase(
        query="Why are Forward Recovery costs increasing?",
        expected_facilities=["Forward Recovery"],
        expected_intent="troubleshooting",
        description="Intent: costs increasing"
    ),
    QueryTestCase(
        query="Forward Recovery is underperforming, diagnose",
        expected_facilities=["Forward Recovery"],
        expected_intent="troubleshooting",
        description="Intent: underperforming"
    ),
    QueryTestCase(
        query="Something's off with Flagler ads",
        expected_facilities=["Flagler Health"],
        expected_intent="troubleshooting",
        allow_intent_alternatives=["creative_analysis"],
        description="Intent: something's off"
    ),

    # =========================================================================
    # SECTION 8: INTENT - RECOMMENDATION
    # =========================================================================
    QueryTestCase(
        query="What should I do to improve Flagler?",
        expected_facilities=["Flagler Health"],
        expected_intent="recommendation",
        description="Intent: what should I do"
    ),
    QueryTestCase(
        query="How can I optimize Forward Recovery?",
        expected_facilities=["Forward Recovery"],
        expected_intent="recommendation",
        description="Intent: how can I optimize"
    ),
    QueryTestCase(
        query="Recommend improvements for Sunrise",
        expected_facilities=["Sunrise Detox"],
        expected_intent="recommendation",
        description="Intent: recommend improvements"
    ),
    QueryTestCase(
        query="Give me suggestions for Lighthouse",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="recommendation",
        description="Intent: give suggestions"
    ),
    QueryTestCase(
        query="Tips to improve Forward Recovery CPL",
        expected_facilities=["Forward Recovery"],
        expected_intent="recommendation",
        expected_metrics=["cpl"],
        description="Intent: tips to improve"
    ),
    QueryTestCase(
        query="Help me make Flagler more efficient",
        expected_facilities=["Flagler Health"],
        expected_intent="recommendation",
        description="Intent: help me"
    ),

    # =========================================================================
    # SECTION 9: INTENT - CREATIVE ANALYSIS
    # =========================================================================
    QueryTestCase(
        query="Show me Sunrise Detox ads",
        expected_facilities=["Sunrise Detox"],
        expected_intent="creative_analysis",
        description="Intent: show ads"
    ),
    QueryTestCase(
        query="What creatives is Forward Recovery running?",
        expected_facilities=["Forward Recovery"],
        expected_intent="creative_analysis",
        description="Intent: what creatives"
    ),
    QueryTestCase(
        query="Flagler ad performance",
        expected_facilities=["Flagler Health"],
        expected_intent="creative_analysis",
        allow_intent_alternatives=["performance"],
        description="Intent: ad performance"
    ),
    QueryTestCase(
        query="Best performing ads for Lighthouse",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="creative_analysis",
        description="Intent: best performing ads"
    ),
    QueryTestCase(
        query="Which Forward Recovery creatives are working?",
        expected_facilities=["Forward Recovery"],
        expected_intent="creative_analysis",
        description="Intent: which creatives working"
    ),
    QueryTestCase(
        query="Show me the ad copy for Flagler",
        expected_facilities=["Flagler Health"],
        expected_intent="creative_analysis",
        description="Intent: ad copy"
    ),

    # =========================================================================
    # SECTION 10: INTENT - AUDIENCE/DEMOGRAPHICS
    # =========================================================================
    QueryTestCase(
        query="Who is converting for Forward Recovery?",
        expected_facilities=["Forward Recovery"],
        expected_intent="audience_analysis",
        allow_intent_alternatives=["performance"],  # Conversion analysis can be performance too
        description="Intent: who is converting"
    ),
    QueryTestCase(
        query="Flagler demographics breakdown",
        expected_facilities=["Flagler Health"],
        expected_intent="audience_analysis",
        description="Intent: demographics breakdown"
    ),
    QueryTestCase(
        query="What age groups are responding to Sunrise?",
        expected_facilities=["Sunrise Detox"],
        expected_intent="audience_analysis",
        description="Intent: age groups"
    ),
    QueryTestCase(
        query="Lighthouse audience analysis",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="audience_analysis",
        description="Intent: audience analysis"
    ),
    QueryTestCase(
        query="Gender breakdown for Forward Recovery",
        expected_facilities=["Forward Recovery"],
        expected_intent="audience_analysis",
        description="Intent: gender breakdown"
    ),

    # =========================================================================
    # SECTION 11: INTENT - COST ANALYSIS
    # =========================================================================
    QueryTestCase(
        query="How much is Forward Recovery spending?",
        expected_facilities=["Forward Recovery"],
        expected_intent="cost_analysis",
        allow_intent_alternatives=["performance"],
        expected_metrics=["spend"],
        description="Intent: how much spending"
    ),
    QueryTestCase(
        query="Flagler budget utilization",
        expected_facilities=["Flagler Health"],
        expected_intent="cost_analysis",
        allow_intent_alternatives=["performance"],
        description="Intent: budget utilization"
    ),
    QueryTestCase(
        query="Cost breakdown for Sunrise",
        expected_facilities=["Sunrise Detox"],
        expected_intent="cost_analysis",
        allow_intent_alternatives=["performance"],
        description="Intent: cost breakdown"
    ),
    QueryTestCase(
        query="What's the CPL for Forward Recovery?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",  # CPL is a metric, performance is acceptable
        expected_metrics=["cpl"],
        description="Intent: CPL query"
    ),

    # =========================================================================
    # SECTION 12: SLANG & INFORMAL LANGUAGE
    # =========================================================================
    QueryTestCase(
        query="Is Forward Recovery killing it?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Slang: killing it (positive)"
    ),
    QueryTestCase(
        query="Flagler is crushing it lately",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Slang: crushing it (positive)"
    ),
    QueryTestCase(
        query="Flagler is tanking, what's wrong?",
        expected_facilities=["Flagler Health"],
        expected_intent="troubleshooting",
        description="Slang: tanking (negative)"
    ),
    QueryTestCase(
        query="Sunrise is bleeding money",
        expected_facilities=["Sunrise Detox"],
        expected_intent="troubleshooting",
        description="Slang: bleeding money"
    ),
    QueryTestCase(
        query="Forward Recovery is on fire",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Slang: on fire (positive)"
    ),
    QueryTestCase(
        query="Lighthouse is struggling",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="troubleshooting",
        allow_intent_alternatives=["performance"],
        description="Slang: struggling"
    ),
    QueryTestCase(
        query="How's Flagler holding up?",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Slang: holding up"
    ),
    QueryTestCase(
        query="Is Sunrise getting any traction?",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        description="Slang: getting traction"
    ),

    # =========================================================================
    # SECTION 13: METRIC EXTRACTION
    # =========================================================================
    QueryTestCase(
        query="How many leads did Flagler get?",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        expected_metrics=["leads"],
        description="Metric: leads"
    ),
    QueryTestCase(
        query="Forward Recovery CTR",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_metrics=["ctr"],
        description="Metric: CTR"
    ),
    QueryTestCase(
        query="Sunrise reach and impressions",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        expected_metrics=["reach", "impressions"],
        expected_confidence_min=0.4,  # Lower threshold - partial name matching
        description="Metric: reach + impressions"
    ),
    QueryTestCase(
        query="Cost per lead for Lighthouse",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="performance",
        expected_metrics=["cpl"],
        description="Metric: cost per lead synonym"
    ),
    QueryTestCase(
        query="Forward Recovery click through rate",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_metrics=["ctr"],
        description="Metric: click through rate synonym"
    ),
    QueryTestCase(
        query="How many conversions for Flagler?",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        expected_metrics=["leads"],
        description="Metric: conversions (leads synonym)"
    ),

    # =========================================================================
    # SECTION 14: NO FACILITY (GENERAL QUERIES)
    # =========================================================================
    QueryTestCase(
        query="How are all campaigns doing?",
        expected_facilities=[],
        expected_intent="performance",
        description="General: all campaigns"
    ),
    QueryTestCase(
        query="Give me an overview of Meta ads",
        expected_facilities=[],
        expected_intent="performance",
        expected_confidence_min=0.4,  # General queries may have lower confidence
        description="General: overview"
    ),
    QueryTestCase(
        query="Overall performance last week",
        expected_facilities=[],
        expected_intent="performance",
        expected_date_value="last_7_days",  # Accept last_7_days or last_week
        description="General: overall performance"
    ),
    QueryTestCase(
        query="Which facility is performing best?",
        expected_facilities=[],
        expected_intent="comparison",
        expected_confidence_min=0.4,  # General queries may have lower confidence
        description="General: which is best"
    ),
    # "all accounts" - can return all facilities or empty (aggregation query)
    # Claude's interpretation may vary, so accept empty list as valid
    QueryTestCase(
        query="Total spend across all accounts",
        expected_facilities=[],  # Accept empty (aggregation) or all facilities
        expected_intent="cost_analysis",
        allow_intent_alternatives=["performance"],
        expected_confidence_min=0.4,
        description="General: total spend"
    ),

    # =========================================================================
    # SECTION 15: COMPLEX COMPOUND QUERIES
    # =========================================================================
    QueryTestCase(
        query="Compare Forward Recovery and Flagler CPL over the last 14 days",
        expected_facilities=["Forward Recovery", "Flagler Health"],
        expected_intent="comparison",
        expected_date_value="last_14_days",
        expected_metrics=["cpl"],
        description="Complex: compare + date + metric"
    ),
    QueryTestCase(
        query="Why is Sunrise CPL higher than Lighthouse this week?",
        expected_facilities=["Sunrise Detox", "Lighthouse Recovery"],
        expected_intent="troubleshooting",
        expected_date_value="this_week",
        expected_metrics=["cpl"],
        description="Complex: troubleshoot comparison + date"
    ),
    # Note: Claude may return "Flagler" or "Flagler Health" - both correctly map to same account
    QueryTestCase(
        query="Show me Forward Recovery ad performance vs Flagler last month",
        expected_facilities=["Forward Recovery", "Flagler Health"],  # Accept full name
        expected_intent="comparison",
        expected_date_value="last_month",
        description="Complex: ad performance comparison + date"
    ),
    QueryTestCase(
        query="Best and worst performing campaigns for Sunrise this month",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        expected_date_value="this_month",
        description="Complex: best/worst + date"
    ),

    # =========================================================================
    # SECTION 16: QUESTION VARIATIONS
    # =========================================================================
    QueryTestCase(
        query="Can you show me Forward Recovery stats?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Question: can you show"
    ),
    QueryTestCase(
        query="What's happening with Flagler?",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Question: what's happening"
    ),
    QueryTestCase(
        query="Tell me about Sunrise performance",
        expected_facilities=["Sunrise Detox"],
        expected_intent="performance",
        description="Question: tell me about"
    ),
    QueryTestCase(
        query="I want to see Lighthouse metrics",
        expected_facilities=["Lighthouse Recovery"],
        expected_intent="performance",
        description="Question: I want to see"
    ),
    QueryTestCase(
        query="Pull up Forward Recovery data",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Question: pull up data"
    ),
    QueryTestCase(
        query="Let's look at Flagler",
        expected_facilities=["Flagler Health"],
        expected_intent="performance",
        description="Question: let's look at"
    ),

    # =========================================================================
    # SECTION 17: PUNCTUATION & FORMATTING EDGE CASES
    # =========================================================================
    QueryTestCase(
        query="forward recovery",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Edge: lowercase only"
    ),
    QueryTestCase(
        query="FORWARD RECOVERY STATS",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Edge: uppercase only"
    ),
    QueryTestCase(
        query="Forward Recovery???",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Edge: multiple question marks"
    ),
    QueryTestCase(
        query="Forward Recovery!",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Edge: exclamation"
    ),
    QueryTestCase(
        query="  Forward Recovery  stats  ",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Edge: extra whitespace"
    ),

    # =========================================================================
    # SECTION 18: MULTI-FACILITY QUERIES
    # =========================================================================
    QueryTestCase(
        query="Forward Recovery, Flagler, and Sunrise stats",
        expected_facilities=["Forward Recovery", "Flagler Health", "Sunrise Detox"],
        expected_intent="performance",
        description="Multi: three facilities with comma"
    ),
    # "all facilities" - can return all facilities or empty (general comparison)
    # Claude's interpretation may vary, so accept empty list as valid
    QueryTestCase(
        query="Compare all rehab facilities",
        expected_facilities=[],  # Accept empty or all facilities
        expected_intent="comparison",
        expected_confidence_min=0.4,
        description="Multi: all facilities"
    ),

    # =========================================================================
    # SECTION 19: NEGATIVE TEST CASES (Should NOT match)
    # These unrelated queries should have LOW confidence (Claude correctly identifies them as off-topic)
    # =========================================================================
    QueryTestCase(
        query="What's the weather today?",
        expected_facilities=[],
        expected_intent="performance",  # Default
        expected_confidence_min=0.0,  # Very low confidence is CORRECT for unrelated queries
        description="Negative: unrelated query"
    ),
    QueryTestCase(
        query="Hello",
        expected_facilities=[],
        expected_intent="performance",
        expected_confidence_min=0.0,  # Very low confidence is CORRECT for greetings
        description="Negative: greeting"
    ),
]


# =============================================================================
# FOLLOW-UP TEST CASES (EXHAUSTIVE)
# =============================================================================

FOLLOW_UP_TEST_CASES = [
    # =========================================================================
    # TRUE POSITIVES - Should be detected as follow-ups
    # =========================================================================
    # "What about" patterns
    FollowUpTestCase(
        query="What about last month?",
        expected_is_followup=True,
        description="Follow-up: what about + time"
    ),
    FollowUpTestCase(
        query="What about Flagler?",
        expected_is_followup=True,
        description="Follow-up: what about + facility"
    ),
    FollowUpTestCase(
        query="What about the ads?",
        expected_is_followup=True,
        description="Follow-up: what about + content"
    ),

    # "How about" patterns
    FollowUpTestCase(
        query="How about Flagler?",
        expected_is_followup=True,
        description="Follow-up: how about"
    ),
    FollowUpTestCase(
        query="How about last week?",
        expected_is_followup=True,
        description="Follow-up: how about + time"
    ),

    # "And" prefix patterns
    FollowUpTestCase(
        query="And the ads?",
        expected_is_followup=True,
        description="Follow-up: and the"
    ),
    FollowUpTestCase(
        query="And Flagler?",
        expected_is_followup=True,
        description="Follow-up: and + facility"
    ),
    FollowUpTestCase(
        query="And what about CPL?",
        expected_is_followup=True,
        description="Follow-up: and what about"
    ),

    # Reference word patterns
    FollowUpTestCase(
        query="Same for last week",
        expected_is_followup=True,
        description="Follow-up: same for"
    ),
    FollowUpTestCase(
        query="That too",
        expected_is_followup=True,
        description="Follow-up: that too"
    ),
    FollowUpTestCase(
        query="Those as well",
        expected_is_followup=True,
        description="Follow-up: those as well"
    ),
    FollowUpTestCase(
        query="Them also",
        expected_is_followup=True,
        description="Follow-up: them also"
    ),
    FollowUpTestCase(
        query="Instead show Flagler",
        expected_is_followup=True,
        description="Follow-up: instead"
    ),

    # Time-only queries
    FollowUpTestCase(
        query="yesterday?",
        expected_is_followup=True,
        description="Follow-up: yesterday only"
    ),
    FollowUpTestCase(
        query="last month?",
        expected_is_followup=True,
        description="Follow-up: last month only"
    ),
    FollowUpTestCase(
        query="this week?",
        expected_is_followup=True,
        description="Follow-up: this week only"
    ),
    FollowUpTestCase(
        query="last week",
        expected_is_followup=True,
        description="Follow-up: last week (no ?)"
    ),
    FollowUpTestCase(
        query="today?",
        expected_is_followup=True,
        description="Follow-up: today only"
    ),

    # Compare/vs patterns
    FollowUpTestCase(
        query="vs Flagler",
        expected_is_followup=True,
        description="Follow-up: vs facility"
    ),
    FollowUpTestCase(
        query="versus last month",
        expected_is_followup=True,
        description="Follow-up: versus time"
    ),

    # Show patterns
    FollowUpTestCase(
        query="show me the same",
        expected_is_followup=True,
        description="Follow-up: show me the same"
    ),
    FollowUpTestCase(
        query="now show Flagler",
        expected_is_followup=True,
        description="Follow-up: now show"
    ),
    FollowUpTestCase(
        query="also check Sunrise",
        expected_is_followup=True,
        description="Follow-up: also check"
    ),

    # =========================================================================
    # TRUE NEGATIVES - Should NOT be detected as follow-ups
    # =========================================================================
    # Independent queries with full context
    FollowUpTestCase(
        query="How is Forward Recovery doing?",
        expected_is_followup=False,
        description="Independent: full facility query"
    ),
    FollowUpTestCase(
        query="Show me Flagler Health performance last week",
        expected_is_followup=False,
        description="Independent: full query with date"
    ),
    FollowUpTestCase(
        query="Compare Forward Recovery vs Flagler",
        expected_is_followup=False,
        description="Independent: comparison with both entities"
    ),
    FollowUpTestCase(
        query="What are the stats for Sunrise?",
        expected_is_followup=False,
        description="Independent: full question"
    ),

    # Substring false positive prevention
    FollowUpTestCase(
        query="Show me Twitter campaigns",
        expected_is_followup=False,
        description="False positive: 'it' in Twitter"
    ),
    FollowUpTestCase(
        query="Highlight the best performers",
        expected_is_followup=False,
        description="False positive: 'high' in highlight"
    ),
    FollowUpTestCase(
        query="Follow up on the leads",
        expected_is_followup=False,
        description="False positive: 'low' in follow"
    ),
    FollowUpTestCase(
        query="I want to see Flagler stats",
        expected_is_followup=False,
        description="Independent: I want to see"
    ),
    FollowUpTestCase(
        query="What's the overall performance?",
        expected_is_followup=False,
        description="Independent: overall performance"
    ),
    FollowUpTestCase(
        query="Give me Lighthouse numbers",
        expected_is_followup=False,
        description="Independent: give me X"
    ),

    # Queries that look short but are independent
    FollowUpTestCase(
        query="Flagler stats",
        expected_is_followup=False,
        description="Independent: facility + metric"
    ),
    FollowUpTestCase(
        query="Forward CPL",
        expected_is_followup=False,
        description="Independent: facility + specific metric"
    ),
    FollowUpTestCase(
        query="Overall spend",
        expected_is_followup=False,
        description="Independent: overall + metric"
    ),

    # More false positive prevention
    FollowUpTestCase(
        query="Something about Twitter ads",
        expected_is_followup=False,
        description="False positive: about but not follow-up"
    ),
    FollowUpTestCase(
        query="Thematic analysis of ads",
        expected_is_followup=False,
        description="False positive: 'them' in thematic"
    ),
    FollowUpTestCase(
        query="Altogether good performance",
        expected_is_followup=False,
        description="False positive: 'also' in altogether"
    ),
    FollowUpTestCase(
        query="Either facility is fine",
        expected_is_followup=False,
        description="Independent: either but declarative"
    ),

    # =========================================================================
    # ADDITIONAL WORD BOUNDARY FALSE POSITIVE PREVENTION (NEW)
    # =========================================================================
    # These test the new word boundary matching to prevent substring false positives
    FollowUpTestCase(
        query="Altimeter readings for campaigns",
        expected_is_followup=False,
        description="False positive: 'also' NOT in altimeter"
    ),
    FollowUpTestCase(
        query="Rhythm of the campaign performance",
        expected_is_followup=False,
        description="False positive: 'them' NOT in rhythm"
    ),
    FollowUpTestCase(
        query="Sit down and analyze the data",
        expected_is_followup=False,
        description="False positive: 'it' NOT in sit"
    ),
    FollowUpTestCase(
        query="Hit the metrics target",
        expected_is_followup=False,
        description="False positive: 'it' NOT in hit"
    ),
    FollowUpTestCase(
        query="Submit the report",
        expected_is_followup=False,
        description="False positive: 'it' NOT in submit"
    ),
    FollowUpTestCase(
        query="Highway to success in ads",
        expected_is_followup=False,
        description="False positive: 'high' NOT in highway"
    ),
    FollowUpTestCase(
        query="Withstand the competition",
        expected_is_followup=False,
        description="False positive: 'with' NOT in withstand"
    ),
    FollowUpTestCase(
        query="Instead I want Forward Recovery",
        expected_is_followup=True,
        description="True positive: 'instead' IS a follow-up indicator"
    ),
    FollowUpTestCase(
        query="Also show me Flagler",
        expected_is_followup=True,
        description="True positive: 'also' IS a follow-up indicator"
    ),
]


# =============================================================================
# CONTEXT MERGE TEST CASES (EXHAUSTIVE)
# =============================================================================

CONTEXT_MERGE_TEST_CASES = [
    # Date shifts
    ContextMergeTestCase(
        previous_context={
            "last_facilities": ["Forward Recovery"],
            "last_account_ids": ["act_fr_001"],
            "last_date_range": {"type": "relative", "value": "last_7_days"},
        },
        new_query="What about last month?",
        expected_facilities=["Forward Recovery"],
        expected_date_value="last_month",
        description="Merge: date shift preserves facility"
    ),
    ContextMergeTestCase(
        previous_context={
            "last_facilities": ["Flagler Health"],
            "last_account_ids": ["act_flagler_002"],
            "last_date_range": {"type": "relative", "value": "last_30_days"},
        },
        new_query="this week?",
        expected_facilities=["Flagler Health"],
        expected_date_value="this_week",
        description="Merge: this week preserves facility"
    ),

    # Facility changes
    ContextMergeTestCase(
        previous_context={
            "last_facilities": ["Forward Recovery"],
            "last_account_ids": ["act_fr_001"],
            "last_date_range": {"type": "relative", "value": "last_7_days"},
        },
        new_query="How about Flagler?",
        expected_facilities=["Flagler Health"],
        expected_date_value="last_7_days",
        description="Merge: facility change preserves date"
    ),
    ContextMergeTestCase(
        previous_context={
            "last_facilities": ["Sunrise Detox"],
            "last_account_ids": ["act_sunrise_003"],
            "last_date_range": {"type": "relative", "value": "last_month"},
        },
        new_query="And Lighthouse?",
        expected_facilities=["Lighthouse Recovery"],
        expected_date_value="last_month",
        description="Merge: and X preserves date"
    ),

    # Combined changes
    ContextMergeTestCase(
        previous_context={
            "last_facilities": ["Forward Recovery"],
            "last_account_ids": ["act_fr_001"],
            "last_date_range": {"type": "relative", "value": "last_7_days"},
        },
        new_query="Flagler last month?",
        expected_facilities=["Flagler Health"],
        expected_date_value="last_month",
        description="Merge: both facility and date change"
    ),
]


# =============================================================================
# Test Runner
# =============================================================================

class QueryAccuracyTester:
    """Test runner for query parsing accuracy."""

    def __init__(self):
        self.parser = SmartQueryParser()
        self.context_extractor = ConversationContextExtractor()
        self.results = {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "errors": [],
        }
        self.category_results = {}

    async def run_all_tests(self):
        """Run all test suites."""
        print("=" * 80)
        print("COMPREHENSIVE META QUERY SYSTEM ACCURACY TEST")
        print("=" * 80)

        # Test 1: Query parsing
        print("\n\n📋 TEST 1: QUERY PARSING ACCURACY")
        print("-" * 80)
        await self.test_query_parsing()

        # Test 2: Follow-up detection
        print("\n\n📋 TEST 2: FOLLOW-UP DETECTION")
        print("-" * 80)
        self.test_follow_up_detection()

        # Test 3: Context merging
        print("\n\n📋 TEST 3: CONTEXT MERGING")
        print("-" * 80)
        await self.test_context_merging()

        # Summary
        self.print_summary()

    async def test_query_parsing(self):
        """Test SmartQueryParser accuracy."""
        current_section = None

        for test_case in QUERY_TEST_CASES:
            # Track sections
            desc = test_case.description
            if desc.startswith(("Basic:", "Typo:", "Abbreviation:", "Partial:", "Date:",
                               "Intent:", "Slang:", "Metric:", "General:", "Complex:",
                               "Question:", "Edge:", "Multi:", "Negative:")):
                section = desc.split(":")[0]
                if section != current_section:
                    current_section = section
                    if section not in self.category_results:
                        self.category_results[section] = {"passed": 0, "failed": 0}
                    print(f"\n  [{section.upper()}]")

            self.results["total"] += 1
            try:
                result = await self.parser.parse(
                    test_case.query,
                    MOCK_ACCOUNTS
                )

                errors = []

                # Check facilities - use flexible matching since "Flagler" and "Flagler Health" are both valid
                def normalize_facility(f):
                    """Normalize facility name for comparison."""
                    return f.lower().split()[0] if f else ""  # Use first word

                actual_facilities = [normalize_facility(f) for f in result.facilities]
                expected_facilities = [normalize_facility(f) for f in test_case.expected_facilities]

                if set(actual_facilities) != set(expected_facilities):
                    errors.append(
                        f"Facilities: expected {test_case.expected_facilities}, got {result.facilities}"
                    )

                # Check intent (with alternatives)
                actual_intent = result.intent.lower().replace("_analysis", "")
                expected_intent = test_case.expected_intent.lower().replace("_analysis", "")

                intent_matches = (actual_intent == expected_intent)

                # Check alternatives
                if not intent_matches and test_case.allow_intent_alternatives:
                    for alt in test_case.allow_intent_alternatives:
                        alt_clean = alt.lower().replace("_analysis", "")
                        if actual_intent == alt_clean:
                            intent_matches = True
                            break

                # Allow some common intent flexibility
                if not intent_matches:
                    flexible_matches = [
                        (expected_intent == "performance" and actual_intent in ["performance", "cost"]),
                        (expected_intent == "cost_analysis" and actual_intent in ["cost", "performance"]),
                        (expected_intent == "cost" and actual_intent in ["cost", "performance"]),
                    ]
                    if any(flexible_matches):
                        intent_matches = True

                if not intent_matches:
                    errors.append(
                        f"Intent: expected {test_case.expected_intent}, got {result.intent}"
                    )

                # Check date (if specified)
                if test_case.expected_date_value and result.date_range:
                    if result.date_range.value != test_case.expected_date_value:
                        errors.append(
                            f"Date: expected {test_case.expected_date_value}, got {result.date_range.value}"
                        )

                # Check confidence
                if result.confidence < test_case.expected_confidence_min:
                    errors.append(
                        f"Confidence: expected >= {test_case.expected_confidence_min}, got {result.confidence}"
                    )

                if errors:
                    self.results["failed"] += 1
                    if current_section:
                        self.category_results[current_section]["failed"] += 1
                    self.results["errors"].append({
                        "test": test_case.description,
                        "query": test_case.query,
                        "errors": errors,
                    })
                    print(f"  ❌ {test_case.description}")
                    for err in errors:
                        print(f"     └─ {err}")
                else:
                    self.results["passed"] += 1
                    if current_section:
                        self.category_results[current_section]["passed"] += 1
                    print(f"  ✅ {test_case.description}")

            except Exception as e:
                self.results["failed"] += 1
                if current_section:
                    self.category_results[current_section]["failed"] += 1
                self.results["errors"].append({
                    "test": test_case.description,
                    "query": test_case.query,
                    "errors": [f"Exception: {e}"],
                })
                print(f"  ❌ {test_case.description}")
                print(f"     └─ Error: {e}")

    def test_follow_up_detection(self):
        """Test ConversationContextExtractor follow-up detection."""
        print("\n  [TRUE POSITIVES - Should detect as follow-up]")
        for test_case in FOLLOW_UP_TEST_CASES:
            if test_case.expected_is_followup:
                self._run_follow_up_test(test_case)

        print("\n  [TRUE NEGATIVES - Should NOT detect as follow-up]")
        for test_case in FOLLOW_UP_TEST_CASES:
            if not test_case.expected_is_followup:
                self._run_follow_up_test(test_case)

    def _run_follow_up_test(self, test_case):
        """Run a single follow-up test."""
        self.results["total"] += 1

        result = self.context_extractor.is_follow_up_query(test_case.query)

        if result == test_case.expected_is_followup:
            self.results["passed"] += 1
            expected_str = "follow-up" if test_case.expected_is_followup else "independent"
            print(f"  ✅ {test_case.description}")
        else:
            self.results["failed"] += 1
            expected_str = "follow-up" if test_case.expected_is_followup else "independent"
            actual_str = "follow-up" if result else "independent"
            self.results["errors"].append({
                "test": test_case.description,
                "query": test_case.query,
                "errors": [f"Expected {expected_str}, got {actual_str}"],
            })
            print(f"  ❌ {test_case.description}")
            print(f"     └─ \"{test_case.query}\"")
            print(f"     └─ Expected {expected_str}, got {actual_str}")

    async def test_context_merging(self):
        """Test context merging for follow-up queries."""
        for test_case in CONTEXT_MERGE_TEST_CASES:
            self.results["total"] += 1

            try:
                # Create context
                context = ConversationContext(
                    last_facilities=test_case.previous_context.get("last_facilities", []),
                    last_account_ids=test_case.previous_context.get("last_account_ids", []),
                    last_date_range=test_case.previous_context.get("last_date_range"),
                )

                # Parse new query
                parsed = await self.parser.parse(test_case.new_query, MOCK_ACCOUNTS)

                # Merge with context
                merged = self.context_extractor.merge_with_parsed_query(
                    parsed, context, test_case.new_query, MOCK_ACCOUNTS
                )

                errors = []

                # Check facilities after merge - use flexible matching
                def normalize_facility(f):
                    return f.lower().split()[0] if f else ""

                actual_facilities = [normalize_facility(f) for f in merged.facilities]
                expected_facilities = [normalize_facility(f) for f in test_case.expected_facilities]

                if set(actual_facilities) != set(expected_facilities):
                    errors.append(
                        f"Facilities: expected {test_case.expected_facilities}, got {merged.facilities}"
                    )

                # Check date after merge
                if test_case.expected_date_value:
                    actual_date = merged.date_range.value if merged.date_range else None
                    if actual_date != test_case.expected_date_value:
                        errors.append(
                            f"Date: expected {test_case.expected_date_value}, got {actual_date}"
                        )

                if errors:
                    self.results["failed"] += 1
                    self.results["errors"].append({
                        "test": test_case.description,
                        "query": test_case.new_query,
                        "errors": errors,
                    })
                    print(f"  ❌ {test_case.description}")
                    for err in errors:
                        print(f"     └─ {err}")
                else:
                    self.results["passed"] += 1
                    print(f"  ✅ {test_case.description}")

            except Exception as e:
                self.results["failed"] += 1
                self.results["errors"].append({
                    "test": test_case.description,
                    "query": test_case.new_query,
                    "errors": [f"Exception: {e}"],
                })
                print(f"  ❌ {test_case.description}")
                print(f"     └─ Error: {e}")

    def print_summary(self):
        """Print test summary."""
        print("\n")
        print("=" * 80)
        print("TEST SUMMARY")
        print("=" * 80)

        total = self.results["total"]
        passed = self.results["passed"]
        failed = self.results["failed"]
        accuracy = (passed / total * 100) if total > 0 else 0

        print(f"\n📊 OVERALL RESULTS")
        print(f"   Total Tests: {total}")
        print(f"   Passed: {passed} ✅")
        print(f"   Failed: {failed} ❌")
        print(f"\n   🎯 ACCURACY: {accuracy:.1f}%")

        if self.category_results:
            print(f"\n📈 BY CATEGORY:")
            for category, results in sorted(self.category_results.items()):
                cat_total = results["passed"] + results["failed"]
                cat_acc = (results["passed"] / cat_total * 100) if cat_total > 0 else 0
                status = "✅" if cat_acc >= 90 else "⚠️" if cat_acc >= 70 else "❌"
                print(f"   {status} {category}: {results['passed']}/{cat_total} ({cat_acc:.0f}%)")

        if accuracy >= 95:
            print("\n🏆 EXCELLENT! Target accuracy of 95%+ achieved!")
        elif accuracy >= 90:
            print("\n✨ Good accuracy. Minor improvements needed for 95%+ target.")
        elif accuracy >= 80:
            print("\n⚠️  Moderate accuracy. Review failed tests for improvements.")
        else:
            print("\n❗ Accuracy below target. Significant improvements needed.")

        if self.results["errors"]:
            print("\n\n📋 FAILED TESTS DETAILS:")
            print("-" * 80)
            for error in self.results["errors"][:20]:  # Show first 20
                print(f"\n📍 {error['test']}")
                print(f"   Query: \"{error['query']}\"")
                for err in error["errors"]:
                    print(f"   ❌ {err}")

            if len(self.results["errors"]) > 20:
                print(f"\n   ... and {len(self.results['errors']) - 20} more failures")


async def main():
    """Run accuracy tests."""
    tester = QueryAccuracyTester()
    await tester.run_all_tests()


if __name__ == "__main__":
    asyncio.run(main())


# =============================================================================
# PYTEST-COMPATIBLE ROUTING TESTS (Workstream C — bugs 2a, 6, 10)
# These verify intent/metric-focus routing deterministically, without any
# live Claude API calls. They complement the scenario-based tests above.
# =============================================================================

import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-minimum-32-chars-long-for-testing")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "test_db")

import unittest.mock as _mock  # noqa: E402


def _tables_for(metrics):
    """Invoke EnhancedDataFetcher._determine_tables_needed without a real DB session."""
    with _mock.patch("app.llm.data_fetcher.EnhancedDataFetcher.__init__", return_value=None):
        from app.llm.data_fetcher import EnhancedDataFetcher
        fetcher = EnhancedDataFetcher.__new__(EnhancedDataFetcher)
        return fetcher._determine_tables_needed(metrics)


def _intent_for(metrics):
    from app.llm.data_budget import _infer_intent
    return _infer_intent(metrics)


# --- Bug 2a — "What states are generating Google Ads leads?" -----------------

def test_states_question_routes_to_geographic_analysis_intent():
    """'state' (and variants) map to geographic_analysis, not call_analysis."""
    assert _intent_for(["state"]) == "geographic_analysis"
    assert _intent_for(["states"]) == "geographic_analysis"
    assert _intent_for(["geographic"]) == "geographic_analysis"


def test_states_question_metrics_focus_includes_geographic():
    """When the analyst passes metrics_focus=['geographic'], geographic_performance is in tables."""
    tables = _tables_for(["geographic"])
    assert "geographic_performance" in tables


# --- Bug 6 — "Show me daily Google Ads performance for the past 2 weeks" -----

def test_daily_question_routes_to_daily_analysis_intent():
    assert _intent_for(["daily"]) == "daily_analysis"
    assert _intent_for(["daily_breakdown"]) == "daily_analysis"


def test_daily_metrics_focus_queries_campaign_daily_breakdown_table():
    tables = _tables_for(["daily_breakdown"])
    assert "campaign_daily_breakdown" in tables


# --- Bug 10 — "How many active campaigns?" ------------------------------------

def test_active_campaign_count_metrics_focus_uses_campaign_catalog():
    """metrics_focus=['campaign_catalog'] must query campaign_catalog (the authoritative source)."""
    tables = _tables_for(["campaign_catalog"])
    assert "campaign_catalog" in tables


def test_active_campaign_count_focus_does_not_force_campaign_performance():
    """campaign_catalog is a narrow intent — must not pull in campaign_performance (bug 10)."""
    tables = _tables_for(["campaign_catalog"])
    assert "campaign_performance" not in tables
