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
    status: str = Field(..., description="Service status")
    claude_api_connected: bool = Field(..., description="Claude API connection status")
    model: str = Field(..., description="Claude model being used")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
