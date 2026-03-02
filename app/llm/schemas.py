"""
Pydantic Schemas for LLM API

Request and response models for the LLM insights endpoints.
"""

from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


class Message(BaseModel):
    """A single message in the conversation."""
    role: str = Field(..., description="Role: 'user' or 'assistant'")
    content: str = Field(..., description="Message content")
    timestamp: Optional[datetime] = Field(default_factory=datetime.utcnow)


class InsightRequest(BaseModel):
    """Request model for generating insights."""
    message: str = Field(..., description="User's question or request", min_length=1)
    conversation_history: Optional[List[Message]] = Field(
        default=None,
        description="Previous conversation messages for context"
    )
    campaign_ids: Optional[List[int]] = Field(
        default=None,
        description="Specific campaign IDs to analyze"
    )
    keyword_ids: Optional[List[int]] = Field(
        default=None,
        description="Specific keyword IDs to analyze"
    )
    days: Optional[int] = Field(
        default=30,
        description="Number of days of historical data to include",
        ge=1,
        le=365
    )
    include_recommendations: Optional[bool] = Field(
        default=True,
        description="Whether to include actionable recommendations"
    )
    last_data_summary: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Data summary from the previous turn (context_memory from data_summary). "
                    "Enables follow-up queries to reference previously shown data."
    )

    class Config:
        json_schema_extra = {
            "example": {
                "message": "How did my campaigns perform last week?",
                "days": 7,
                "include_recommendations": True
            }
        }


class InsightResponse(BaseModel):
    """Response model for insight generation."""
    response: str = Field(..., description="Claude's insight response")
    data_summary: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Summary of data used for analysis"
    )
    conversation_id: Optional[str] = Field(
        default=None,
        description="Conversation ID for follow-up questions"
    )
    timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="Response timestamp"
    )
    tokens_used: Optional[int] = Field(
        default=None,
        description="Number of tokens used in the request"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "response": "Based on your campaign data from the last 7 days...",
                "data_summary": {
                    "campaigns_analyzed": 5,
                    "total_impressions": 15000,
                    "total_conversions": 120
                },
                "conversation_id": "conv_123456",
                "timestamp": "2025-01-15T10:30:00Z"
            }
        }


class StreamInsightRequest(BaseModel):
    """Request model for streaming insights."""
    message: str = Field(..., description="User's question or request", min_length=1)
    conversation_history: Optional[List[Message]] = Field(
        default=None,
        description="Previous conversation messages"
    )
    days: Optional[int] = Field(
        default=30,
        description="Number of days of data to analyze",
        ge=1,
        le=365
    )


class CampaignAnalysisRequest(BaseModel):
    """Request model for campaign-specific analysis."""
    campaign_id: int = Field(..., description="Campaign ID to analyze")
    question: Optional[str] = Field(
        default="Analyze this campaign's performance",
        description="Specific question about the campaign"
    )
    days: int = Field(
        default=30,
        description="Days of historical data",
        ge=1,
        le=365
    )
    compare_to_previous_period: Optional[bool] = Field(
        default=False,
        description="Compare to previous period"
    )


class KeywordAnalysisRequest(BaseModel):
    """Request model for keyword analysis."""
    campaign_id: Optional[int] = Field(
        default=None,
        description="Campaign ID to filter keywords"
    )
    keyword_ids: Optional[List[int]] = Field(
        default=None,
        description="Specific keyword IDs to analyze"
    )
    question: Optional[str] = Field(
        default="Analyze keyword performance",
        description="Specific question about keywords"
    )
    days: int = Field(
        default=30,
        description="Days of historical data",
        ge=1,
        le=365
    )
    limit: int = Field(
        default=100,
        description="Maximum keywords to analyze",
        ge=1,
        le=1000
    )


class ComparisonRequest(BaseModel):
    """Request model for comparing performance across periods or campaigns."""
    comparison_type: str = Field(
        ...,
        description="Type of comparison: 'time_period' or 'campaigns'"
    )
    campaign_ids: Optional[List[int]] = Field(
        default=None,
        description="Campaign IDs to compare"
    )
    period_1_days: Optional[int] = Field(
        default=30,
        description="Days for first period",
        ge=1
    )
    period_2_days: Optional[int] = Field(
        default=30,
        description="Days for second period",
        ge=1
    )
    question: Optional[str] = Field(
        default="Compare the performance",
        description="Specific comparison question"
    )


class HealthCheckResponse(BaseModel):
    """Response model for LLM service health check."""
    status: str = Field(..., description="Service status: healthy | degraded | unhealthy")
    claude_api_connected: bool = Field(..., description="Claude API connection status")
    model: str = Field(..., description="Claude model being used")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    error_category: Optional[str] = Field(
        default=None,
        description="Failure category when not healthy: timeout | rate_limited | auth_error | connection_error | unknown"
    )


# =============================================================================
# Smart Query Parser Schemas
# =============================================================================

class ParsedDateRange(BaseModel):
    """Parsed date range from query."""
    type: str = Field(default="relative", description="Date type: 'relative' or 'absolute'")
    value: Optional[str] = Field(default=None, description="Relative value like 'last_7_days'")
    start_date: Optional[str] = Field(default=None, description="Start date YYYY-MM-DD")
    end_date: Optional[str] = Field(default=None, description="End date YYYY-MM-DD")


class ParsedComparison(BaseModel):
    """Parsed comparison information."""
    type: Optional[str] = Field(default=None, description="Comparison type")
    entities: List[str] = Field(default_factory=list, description="Entities being compared")


class ParsedQueryResponse(BaseModel):
    """Response showing how the query was parsed."""
    raw_query: str = Field(..., description="Original user query")
    facilities: List[str] = Field(default_factory=list, description="Detected facilities")
    account_ids: List[str] = Field(default_factory=list, description="Matched account IDs")
    metrics: List[str] = Field(default_factory=list, description="Requested metrics")
    date_range: Optional[ParsedDateRange] = Field(default=None, description="Date range")
    intent: str = Field(default="performance", description="Query intent")
    comparison: Optional[ParsedComparison] = Field(default=None, description="Comparison info")
    confidence: float = Field(default=1.0, description="Parsing confidence 0-1")
    parse_method: str = Field(default="claude", description="Parser used: claude or regex")
    # Search query fields
    search_term: Optional[str] = Field(default=None, description="Search term for search queries")
    search_type: Optional[str] = Field(default=None, description="Type of entity to search: creative, campaign, ad, adset")


class ClarificationOption(BaseModel):
    """A single clarification option."""
    value: str = Field(..., description="Option value to return if selected")
    label: str = Field(..., description="Human-readable label")
    description: Optional[str] = Field(default=None, description="Additional context")


class ClarificationRequest(BaseModel):
    """Request for user clarification when query is ambiguous."""
    type: str = Field(..., description="Clarification type: facility, date, metric, intent")
    question: str = Field(..., description="Question to ask the user")
    options: List[ClarificationOption] = Field(..., description="Available options")
    allow_custom: bool = Field(default=True, description="Allow custom text input")
    partial_understanding: Optional[ParsedQueryResponse] = Field(
        default=None,
        description="What we understood so far"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "type": "facility",
                "question": "Which facility would you like to analyze?",
                "options": [
                    {"value": "forward_recovery", "label": "Forward Recovery"},
                    {"value": "flagler", "label": "Flagler Health"},
                    {"value": "all", "label": "All facilities"}
                ],
                "allow_custom": True
            }
        }


class MetaInsightRequest(BaseModel):
    """Request model for Meta Ads insights."""
    message: str = Field(..., description="User's question", min_length=1)
    account_ids: Optional[List[str]] = Field(
        default=None,
        description="Specific Meta account IDs to analyze"
    )
    campaign_ids: Optional[List[str]] = Field(
        default=None,
        description="Specific campaign IDs"
    )
    days: Optional[int] = Field(
        default=30,
        description="Days of data to analyze",
        ge=1,
        le=365
    )
    include_creatives: Optional[bool] = Field(
        default=False,
        description="Include creative/ad content analysis"
    )
    include_demographics: Optional[bool] = Field(
        default=False,
        description="Include demographic breakdown"
    )
    compare_with_google: Optional[bool] = Field(
        default=False,
        description="Cross-platform comparison with Google Ads"
    )
    conversation_history: Optional[List[Message]] = Field(
        default=None,
        description="Previous conversation for context"
    )
    # For clarification follow-up
    clarification_response: Optional[Dict[str, Any]] = Field(
        default=None,
        description="User's response to clarification request"
    )


class SearchResultItem(BaseModel):
    """A single search result item."""
    facility_name: str = Field(..., description="Facility/account name")
    account_id: str = Field(..., description="Account ID")
    # Creative-specific fields
    creative_id: Optional[str] = Field(default=None, description="Creative ID")
    creative_name: Optional[str] = Field(default=None, description="Creative name")
    headline: Optional[str] = Field(default=None, description="Creative headline")
    # Campaign-specific fields
    campaign_id: Optional[str] = Field(default=None, description="Campaign ID")
    campaign_name: Optional[str] = Field(default=None, description="Campaign name")
    objective: Optional[str] = Field(default=None, description="Campaign objective")
    # Ad-specific fields
    ad_id: Optional[str] = Field(default=None, description="Ad ID")
    ad_name: Optional[str] = Field(default=None, description="Ad name")
    # Ad set-specific fields
    adset_id: Optional[str] = Field(default=None, description="Ad set ID")
    adset_name: Optional[str] = Field(default=None, description="Ad set name")
    # Common fields
    status: Optional[str] = Field(default=None, description="Entity status")


class MetaInsightResponse(BaseModel):
    """Response model for Meta Ads insights with clarification support."""
    # Standard response fields
    response: Optional[str] = Field(
        default=None,
        description="Claude's insight response (null if needs_clarification)"
    )
    data_summary: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Summary of data analyzed"
    )
    timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="Response timestamp"
    )

    # Clarification support
    needs_clarification: bool = Field(
        default=False,
        description="Whether user input is needed before proceeding"
    )
    clarification: Optional[ClarificationRequest] = Field(
        default=None,
        description="Clarification request if needs_clarification is True"
    )

    # Query understanding (for transparency)
    parsed_query: Optional[ParsedQueryResponse] = Field(
        default=None,
        description="How the query was interpreted"
    )

    # Search results (for search queries)
    search_results: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description="Search results when intent is 'search'"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "response": "Forward Recovery generated 156 leads at $42.50 CPL...",
                "needs_clarification": False,
                "data_summary": {
                    "accounts_analyzed": 1,
                    "total_leads": 156,
                    "total_spend": 6630.00,
                    "avg_cpl": 42.50
                },
                "timestamp": "2025-01-22T10:30:00Z"
            }
        }


# =============================================================================
# Google Ads Smart Insights Schemas
# =============================================================================

class GoogleSmartInsightRequest(BaseModel):
    """Request model for Google Ads smart insights with clarification support."""
    message: str = Field(
        ...,
        description="User's question about Google Ads performance",
        min_length=1
    )
    customer_ids: Optional[List[str]] = Field(
        default=None,
        description="Specific Google Ads customer IDs to analyze"
    )
    campaign_ids: Optional[List[int]] = Field(
        default=None,
        description="Specific campaign IDs to analyze"
    )
    days: int = Field(
        default=30,
        description="Days of data to analyze",
        ge=1,
        le=365
    )
    include_keywords: bool = Field(
        default=False,
        description="Include keyword-level analysis"
    )
    include_search_terms: bool = Field(
        default=False,
        description="Include search term analysis"
    )
    include_calls: bool = Field(
        default=False,
        description="Include call data analysis"
    )
    conversation_history: Optional[List[Dict[str, str]]] = Field(
        default=None,
        description="Previous conversation messages for context"
    )
    clarification_response: Optional[Dict[str, Any]] = Field(
        default=None,
        description="User's response to a previous clarification request"
    )
    last_data_summary: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Data summary from the previous turn (context_memory from data_summary). "
                    "Enables follow-up queries to reference previously shown data."
    )

    class Config:
        json_schema_extra = {
            "example": {
                "message": "How is Forward Recovery doing?",
                "days": 30,
                "include_keywords": True,
                "include_search_terms": False
            }
        }


class GoogleSmartInsightResponse(BaseModel):
    """Response model for Google Ads smart insights with clarification support."""
    response: Optional[str] = Field(
        default=None,
        description="AI-generated insight (null if needs_clarification)"
    )
    data_summary: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Summary of data analyzed"
    )
    timestamp: datetime = Field(
        default_factory=datetime.utcnow,
        description="Response timestamp"
    )

    # Clarification support (same as Meta)
    needs_clarification: bool = Field(
        default=False,
        description="Whether user input is needed before proceeding"
    )
    clarification: Optional[ClarificationRequest] = Field(
        default=None,
        description="Clarification request if needs_clarification is True"
    )

    # Query understanding for transparency
    parsed_query: Optional[ParsedQueryResponse] = Field(
        default=None,
        description="How the query was interpreted"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "response": "Forward Recovery generated 156 conversions at $42.50 CPA...",
                "needs_clarification": False,
                "data_summary": {
                    "campaigns_analyzed": 3,
                    "total_conversions": 156,
                    "total_cost": 6630.00,
                    "avg_cpa": 42.50
                },
                "timestamp": "2025-01-22T10:30:00Z"
            }
        }


# =============================================================================
# Conversation Context
# =============================================================================

class ConversationContextData(BaseModel):
    """Extracted context from conversation history."""
    last_facilities: List[str] = Field(default_factory=list)
    last_account_ids: List[str] = Field(default_factory=list)
    last_date_range: Optional[ParsedDateRange] = Field(default=None)
    last_metrics: List[str] = Field(default_factory=list)
    last_intent: Optional[str] = Field(default=None)
    turn_count: int = Field(default=0)
