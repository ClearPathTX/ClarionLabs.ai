"""
Meta Ads AI Analyst API endpoints.
Provides AI-powered insights for Meta (Facebook/Instagram) advertising data.

Data Isolation:
- Internal users (ClearPath employees): Full access to all Meta accounts
- SaaS users: Only see data from their connected Meta accounts
"""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime
from loguru import logger
import json
import re

from app.db.session import get_db
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.llm.insights_generator import InsightsGenerator
from app.core.security import get_current_user
from app.models.sqlalchemy_models import User, OrganizationOAuthConnection, OrganizationMember, OrganizationMetaAdsAccount
from app.llm.facility_matcher import META_ACCOUNT_MAPPINGS
from app.llm.creative_analyzer import CreativeAnalyzer
from app.services.s3_meta_media import get_ad_media_urls
from app.llm.schemas import (
    MetaInsightResponse as SmartMetaInsightResponse,
    ClarificationRequest,
    ParsedQueryResponse
)
from app.llm.llm_service import ClaudeService
from app.llm.rag_service import RAGService
from app.services.circuit_breaker import CircuitBreakerOpen
import anthropic
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from sqlalchemy import text
import httpx


def _bypass_rls_for_internal_user(db: Session, current_user: User):
    """
    Bypass RLS for internal/platform users so they can see all Meta Ads data
    across organizations. SaaS users keep RLS active for tenant isolation.
    """
    if current_user.user_type == "internal":
        try:
            db.execute(text("RESET ROLE"))
        except Exception:
            # SQLite (used in tests) does not support RESET ROLE — silently skip
            pass


def get_saas_user_meta_accounts(db: Session, user_id: int) -> List[str]:
    """
    Get the list of Meta ad account IDs that a SaaS user's organization has connected.

    Queries OrganizationMetaAdsAccount directly (all active accounts) rather than reading
    account_id from OrganizationOAuthConnection, which only stores the first selected account.
    Inactive accounts (is_active=False) are excluded — this enforces disconnect behavior.

    Returns empty list if no active Meta accounts exist.
    """
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not member:
        return []

    accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == member.organization_id,
        OrganizationMetaAdsAccount.is_active == True,
    ).all()

    return [a.account_id for a in accounts]


def validate_saas_data_access(
    current_user: User,
    app_db: Session,
    requested_account_ids: Optional[List[str]] = None
) -> Optional[List[str]]:
    """
    Validate and return the account IDs a user can access.

    For internal users: Returns requested_account_ids or None (all access)
    For SaaS users: Returns only their connected accounts, filtered by requested_account_ids

    Raises HTTPException if SaaS user has no connected accounts.
    """
    if current_user.user_type == "internal":
        # Internal users have full access
        return requested_account_ids

    # SaaS user - get their connected accounts
    connected_accounts = get_saas_user_meta_accounts(app_db, current_user.id)

    if not connected_accounts:
        raise HTTPException(
            status_code=403,
            detail="No Meta Ads accounts connected. Please connect your Meta Ads account in Settings to view your data."
        )

    # If specific accounts requested, filter to only ones they have access to
    if requested_account_ids:
        accessible = [aid for aid in requested_account_ids if aid in connected_accounts]
        if not accessible:
            raise HTTPException(
                status_code=403,
                detail="You don't have access to the requested Meta Ads accounts."
            )
        return accessible

    # Return all their connected accounts
    return connected_accounts


router = APIRouter(prefix="/meta-analyst", tags=["Meta AI Analyst"])


# Request/Response Models
class MetaInsightRequest(BaseModel):
    """Request model for Meta Ads AI insights."""
    message: str = Field(..., description="User's question about Meta Ads performance")
    account_ids: Optional[List[str]] = Field(None, description="Filter by specific Meta ad account IDs")
    campaign_ids: Optional[List[str]] = Field(None, description="Filter by specific Meta campaign IDs")
    days: int = Field(30, ge=1, le=365, description="Number of days of historical data")
    include_creatives: bool = Field(False, description="Include creative content in analysis")
    compare_with_google: bool = Field(False, description="Compare with Google Ads performance")
    conversation_history: Optional[List[Dict[str, str]]] = Field(
        None, description="Previous conversation messages for context"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "message": "How are my Facebook campaigns performing?",
                "days": 30,
                "include_creatives": False,
                "compare_with_google": False
            }
        }


class MetaInsightResponse(BaseModel):
    """Response model for Meta Ads AI insights."""
    response: str
    data_summary: Dict[str, Any]
    timestamp: str


class MetaAccountResponse(BaseModel):
    """Response model for Meta ad account info."""
    account_id: str
    name: str
    status: Optional[str] = None


@router.post("/insights", response_model=MetaInsightResponse)
async def generate_meta_insights(
    request: MetaInsightRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Generate AI-powered insights for Meta Ads data.

    Supports natural language queries like:
    - "How are my Meta campaigns performing?"
    - "Which demographics have the lowest CPL?"
    - "Compare my top 3 creatives"
    - "Show me Facebook ad performance for Forward Recovery"

    Data Isolation:
    - Internal users: Full access to all Meta accounts
    - SaaS users: Only see data from their connected Meta accounts
    """
    try:
        logger.info(f"Meta insight request from user {current_user.id} ({current_user.user_type}): {request.message[:100]}")

        # Internal users bypass RLS to see all Meta data across organizations
        _bypass_rls_for_internal_user(marketing_db, current_user)

        # Validate and get accessible account IDs
        accessible_account_ids = validate_saas_data_access(
            current_user, app_db, request.account_ids
        )

        generator = InsightsGenerator(marketing_db, organization_id=ctx.org_id)

        # Convert conversation history to expected format
        conversation_history = None
        if request.conversation_history:
            conversation_history = [
                {"role": msg.get("role", "user"), "content": msg.get("content", "")}
                for msg in request.conversation_history
            ]

        result = await generator.generate_meta_insight(
            user_message=request.message,
            account_ids=accessible_account_ids,
            campaign_ids=request.campaign_ids,
            days=request.days,
            include_creatives=request.include_creatives,
            compare_with_google=request.compare_with_google,
            conversation_history=conversation_history,
            user_id=current_user.id,
            organization_id=ctx.org_id
        )

        logger.info(f"Meta insight generated successfully for user {current_user.id}")

        return MetaInsightResponse(
            response=result["response"],
            data_summary=result["data_summary"],
            timestamp=result["timestamp"]
        )

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=503,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=504,
            detail="AI service timed out. Please try again."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error generating Meta insight")
        raise HTTPException(status_code=500, detail="Error generating insight")


# =============================================================================
# SMART INSIGHTS WITH CLARIFICATION (95-97% Accuracy)
# =============================================================================

class SmartMetaInsightRequest(BaseModel):
    """Request model for smart Meta Ads AI insights with clarification support."""
    message: str = Field(..., description="User's question about Meta Ads performance")
    account_ids: Optional[List[str]] = Field(None, description="Filter by specific Meta ad account IDs")
    campaign_ids: Optional[List[str]] = Field(None, description="Filter by specific Meta campaign IDs")
    days: int = Field(30, ge=1, le=365, description="Number of days of historical data")
    include_creatives: bool = Field(False, description="Include creative content in analysis")
    include_demographics: bool = Field(False, description="Include demographic breakdown")
    compare_with_google: bool = Field(False, description="Compare with Google Ads performance")
    conversation_history: Optional[List[Dict[str, str]]] = Field(
        None, description="Previous conversation messages for context"
    )
    clarification_response: Optional[Dict[str, Any]] = Field(
        None, description="User's response to a previous clarification request"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "message": "How is Forward Recovery doing?",
                "days": 30,
                "include_creatives": False,
                "conversation_history": [
                    {"role": "user", "content": "Show me Meta ads performance"},
                    {"role": "assistant", "content": "Here's your Meta Ads overview..."}
                ]
            }
        }


@router.post("/insights/smart")
async def generate_smart_meta_insights(
    request: SmartMetaInsightRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Generate AI-powered insights with smart query parsing and clarification.

    This enhanced endpoint provides:
    - 95-97% query parsing accuracy using Claude (vs ~85% with regex)
    - Automatic clarification when queries are ambiguous
    - Follow-up query support ("what about last month?", "how about Flagler?")
    - Typo and slang tolerance

    Response Types:
    1. Normal response: `needs_clarification=false`, `response` contains insight
    2. Clarification needed: `needs_clarification=true`, `clarification` contains question

    Clarification Flow:
    1. User sends ambiguous query → Response with clarification question
    2. User selects option → Send again with `clarification_response`
    3. System returns full insight

    Data Isolation:
    - Internal users: Full access to all Meta accounts
    - SaaS users: Only see data from their connected Meta accounts
    """
    try:
        logger.info(f"Smart Meta insight request from user {current_user.id} ({current_user.user_type}): {request.message[:100]}")

        # Internal users bypass RLS to see all Meta data across organizations
        _bypass_rls_for_internal_user(marketing_db, current_user)

        # Check if this is a call notes query and route accordingly
        if _is_call_notes_query(request.message):
            logger.info(f"Detected call notes query, routing to call notes analyzer")
            return await _fetch_call_notes_insights(
                user_message=request.message,
                marketing_db=marketing_db,
                days=request.days,
                organization_id=ctx.org_id,
            )

        # Validate and get accessible account IDs
        accessible_account_ids = validate_saas_data_access(
            current_user, app_db, request.account_ids
        )

        generator = InsightsGenerator(marketing_db, organization_id=ctx.org_id)

        # Convert conversation history to expected format
        conversation_history = None
        if request.conversation_history:
            conversation_history = [
                {"role": msg.get("role", "user"), "content": msg.get("content", "")}
                for msg in request.conversation_history
            ]

        result = await generator.generate_meta_insight_smart(
            user_message=request.message,
            account_ids=accessible_account_ids,
            campaign_ids=request.campaign_ids,
            days=request.days,
            include_creatives=request.include_creatives,
            include_demographics=request.include_demographics,
            compare_with_google=request.compare_with_google,
            conversation_history=conversation_history,
            clarification_response=request.clarification_response,
            user_id=current_user.id,
            organization_id=ctx.org_id,
            user_tz=getattr(current_user, "timezone", "America/New_York"),
        )

        logger.info(f"Smart Meta insight generated for user {current_user.id}, needs_clarification={result.get('needs_clarification', False)}")

        # Return the result directly - it matches SmartMetaInsightResponse schema
        return result

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=503,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=504,
            detail="AI service timed out. Please try again."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error generating smart Meta insight")
        raise HTTPException(status_code=500, detail="Error generating insight")


@router.post("/insights/smart/stream")
async def stream_smart_meta_insights(
    request: SmartMetaInsightRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Streaming version of /insights/smart.

    The parse + data-fetch phase is identical to the non-streaming endpoint.
    Once data is ready, Claude's response is streamed back as SSE-compatible JSON lines:

      {"type": "data_summary", "data": {...}}   — first event (metadata)
      {"type": "content",      "text": "..."}   — Claude text chunks
      {"type": "done"}                          — stream complete
      {"type": "early_return", "data": {...}}   — clarification / cross-org block / search
      {"type": "error",        "message": "..."} — unexpected failure

    Data Isolation:
    - Internal users: Full access to all Meta accounts
    - SaaS users: Only see data from their connected Meta accounts
    """
    # Internal users bypass RLS to see all Meta data across organizations
    _bypass_rls_for_internal_user(marketing_db, current_user)

    # Extract plain values from ORM objects NOW, before the async generator closure.
    # current_user / ctx may become detached instances once the generator runs.
    _user_id = current_user.id
    _org_id = ctx.org_id
    _user_tz = getattr(current_user, "timezone", "America/New_York") or "America/New_York"

    # Validate and get accessible account IDs
    accessible_account_ids = validate_saas_data_access(
        current_user, app_db, request.account_ids
    )

    # Convert conversation history to expected format
    conversation_history = None
    if request.conversation_history:
        conversation_history = [
            {"role": msg.get("role", "user"), "content": msg.get("content", "")}
            for msg in request.conversation_history
        ]

    generator = InsightsGenerator(marketing_db, organization_id=_org_id)

    async def event_stream():
        try:
            async for line in generator.stream_meta_insight_smart(
                user_message=request.message,
                account_ids=accessible_account_ids,
                campaign_ids=request.campaign_ids,
                days=request.days,
                include_creatives=request.include_creatives,
                include_demographics=request.include_demographics,
                compare_with_google=request.compare_with_google,
                conversation_history=conversation_history,
                clarification_response=request.clarification_response,
                user_id=_user_id,
                organization_id=_org_id,
                user_tz=_user_tz,
            ):
                yield f"data: {line}\n\n"
        except Exception as e:
            logger.error(f"Error in Meta smart stream: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Stream failed. Please try again.'})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


# =============================================================================
# CALL NOTES ANALYTICS INTEGRATION
# =============================================================================

def _is_call_notes_query(message: str) -> bool:
    """
    Detect call notes queries using hybrid approach with admit disambiguation:
    1. PRIMARY call-notes keywords → always call notes
    2. CONTEXTUAL keywords (admits/admissions) → disambiguate by surrounding context
    3. META-SPECIFIC keywords → route to Meta ads
    4. SECONDARY keywords → route to call notes

    Admits/admissions are contextual because they can mean:
    - Ad attribution: "cost per admit by campaign" → Meta ads analyzer
    - Call content: "why aren't people being admitted?" → call notes analyzer
    """
    import re

    message_lower = message.lower()

    # META-SPECIFIC keywords (strong signal it's NOT call notes)
    meta_keywords = [
        r'\bmeta\b', r'\bfacebook\b', r'\binstagram\b', r'\bfb\b', r'\big\b',
        r'\bcampaign\b', r'\bcreative\b', r'\bad\sperformance\b',
        r'\bcpl\b', r'\bctr\b', r'\broas\b', r'\bspend\b', r'\bbudget\b',
        r'\bimpressions\b', r'\bclicks\b'
    ]

    has_meta = any(re.search(pattern, message_lower) for pattern in meta_keywords)

    # AD PERFORMANCE keywords (signal that admits are in a metrics/attribution context)
    ad_performance_keywords = [
        r'\bcost\sper\b', r'\bcpa\b', r'\bcpl\b', r'\bspend\b', r'\bbudget\b',
        r'\bcampaign\b', r'\bads?\b', r'\badset\b',
        r'\broas\b', r'\broi\b', r'\bperformance\b',
        r'\bby\scampaign\b', r'\bper\scampaign\b',
    ]

    has_ad_performance = any(re.search(pattern, message_lower) for pattern in ad_performance_keywords)

    # PRIMARY call notes keywords (high confidence - unambiguously call content)
    # NOTE: admits/admissions moved to CONTEXTUAL (below) for disambiguation
    primary_call_keywords = [
        r'\bcall\snotes?\b', r'\bcall\sanalysis\b', r'\bcall\spatterns?\b',
        r'\bnot\s+admitted\b',
        r'\bbarriers?\b', r'\brejections?\b', r'\bnot\sinterested\b',
        r'\bvoicemails?\b', r'\blvm\b',
        r'\bsubstances?\b', r'\balcohols?\b', r'\bmeths?\b', r'\bcocaines?\b',
        r'\bmarijuanas?\b', r'\bopioids?\b', r'\bbenzos?\b',
        r'\bmedicaid\b', r'\binsurance\sproblems?\b',
        r'\bcost\sconcerns?\b', r'\bmental\shealth\b',
    ]

    has_primary = any(re.search(pattern, message_lower) for pattern in primary_call_keywords)

    # CONTEXTUAL keywords (admits/admissions - could be attribution or call content)
    contextual_keywords = [
        r'\badmissions?\b', r'\badmits?\b', r'\badmitted\b',
    ]

    has_contextual = any(re.search(pattern, message_lower) for pattern in contextual_keywords)

    # CALL CONTENT keywords (signal that admits are in a qualitative/content context)
    call_content_keywords = [
        r'\bpatterns?\b', r'\breasons?\b', r'\bwhy\b',
        r'\bblocking\b', r'\bpreventing\b', r'\bcall\b',
        r'\bsubstances?\b', r'\binsurance\b', r'\bmotivat',
    ]

    has_call_content = any(re.search(pattern, message_lower) for pattern in call_content_keywords)

    # SECONDARY keywords (lower confidence - need context)
    secondary_keywords = [
        r'\btreatment\b', r'\bleads?\b', r'\bfacility\b'
    ]

    has_secondary = any(re.search(pattern, message_lower) for pattern in secondary_keywords)

    # Meta-safe secondary keywords: "lead/leads" combined with Meta context = Meta Ads metric,
    # NOT a call notes signal. Only treatment/facility remain as call notes indicators when
    # Meta keywords are present.
    meta_safe_secondary_keywords = [
        r'\btreatment\b', r'\bfacility\b'
    ]

    has_meta_safe_secondary = any(re.search(pattern, message_lower) for pattern in meta_safe_secondary_keywords)

    # Decision logic:

    # 1. Primary call notes keyword → always call notes
    if has_primary:
        return True

    # 2. Contextual admits disambiguation
    if has_contextual:
        # Admits + ad performance/meta context → Meta ads analyzer (attribution data)
        if has_ad_performance or has_meta:
            return False
        # Admits + call content context → call notes analyzer
        if has_call_content:
            return True
        # Admits alone → Meta ads analyzer (fetches admit attribution by default)
        return False

    # 3. Meta-specific keywords → always Meta ads
    # A query mentioning Meta/Facebook/Instagram is never a call notes query,
    # regardless of secondary keywords like "lead", "treatment", or "facility".
    if has_meta:
        return False

    # 4. Secondary keywords without meta → call notes
    if has_secondary:
        return True

    # 5. Default: Meta ads analyzer
    return False


def _validate_call_notes_response(
    response: str,
    context_data: Dict[str, Any]
) -> Tuple[bool, Optional[str]]:
    """
    Validate call notes response quality.

    Ensures response contains:
    1. Sufficient length (100+ characters)
    2. Domain-specific keywords
    3. Specific metrics/numbers
    4. Not a generic fallback

    Returns:
        (is_valid, error_message)
    """
    if not response or len(response.strip()) < 100:
        return False, "Response too short"

    response_lower = response.lower()

    # Check 1: Contains domain keywords
    required_keywords = ['admission', 'barrier', 'call', 'treatment', 'lead', 'rate', 'percent']
    has_keyword = any(kw in response_lower for kw in required_keywords)

    if not has_keyword:
        return False, "Missing domain keywords"

    # Check 2: Contains specific numbers (at least 2)
    numbers = re.findall(r'\b\d+(?:,\d{3})*(?:\.\d+)?%?\b', response)

    if len(numbers) < 2:
        return False, "Missing specific metrics"

    # Check 3: Not a fallback/error message
    fallback_patterns = [
        'data not available', 'requires deeper analysis',
        'cannot determine', 'insufficient data', 'no data',
        'please note', 'sorry', 'unfortunately'
    ]
    is_fallback = any(pattern in response_lower for pattern in fallback_patterns)

    if is_fallback:
        return False, "Generic fallback detected"

    return True, None


def _generate_data_fallback(
    user_message: str,
    analytics_data: Dict[str, Any],
    days: int
) -> str:
    """
    Generate fallback response using ACTUAL data from context.

    This is used when Claude doesn't generate a good response.
    Better to provide data-driven fallback than generic text.
    """
    total_notes = analytics_data.get('total_notes', 0)
    total_admitted = analytics_data.get('total_admitted', 0)
    admission_rate = analytics_data.get('overall_admission_rate', 0)
    barriers = analytics_data.get('barriers', [])

    if total_notes == 0:
        return (
            f"No call notes found in the last {days} days to analyze. "
            f"Please check the time period or ensure call notes are being recorded."
        )

    response = f"""Based on analysis of {total_notes:,} call notes over the last {days} days:

Overall Statistics:
- Total admissions: {total_admitted:,} calls
- Admission rate: {admission_rate:.1f}%
- Barriers identified: {len(barriers)}
"""

    if barriers:
        response += "\nTop Barriers:\n"
        for i, barrier in enumerate(barriers[:5], 1):
            pattern = barrier.get('pattern', 'unknown')
            count = barrier.get('count', 0)
            rate = barrier.get('admission_rate', 0)
            response += f"{i}. {pattern}: {count:,} calls ({rate:.1f}% admission rate)\n"

    return response


async def _fetch_call_notes_insights(
    user_message: str,
    marketing_db: Session,
    days: int = 30,
    organization_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Fetch call notes data and generate insights using Claude.
    """
    try:
        # Determine time period from message
        if "180" in user_message or "6 month" in user_message or "all time" in user_message.lower():
            days = 180
        elif "90" in user_message or "3 month" in user_message:
            days = 90
        elif "last 30" in user_message or "this month" in user_message:
            days = 30
        elif "week" in user_message.lower() or "last 7" in user_message:
            days = 7

        # Fetch analytics data
        from app.routes.call_notes_analytics import _get_analytics_data, _get_timeseries_data
        logger.info(f"Fetching analytics data for {days} days...")
        analytics_data = await _get_analytics_data(marketing_db, days, include_trends=True)
        logger.info(f"Analytics data type: {type(analytics_data)}, keys: {list(analytics_data.keys()) if isinstance(analytics_data, dict) else 'N/A'}")

        # Fetch time-series data
        logger.info(f"Fetching timeseries data...")
        timeseries_data = await _get_timeseries_data(
            db=marketing_db,
            days=min(days, 180),  # timeseries requires min 30 days
            interval="week" if days <= 90 else "month"
        )
        logger.info(f"Timeseries data type: {type(timeseries_data)}, keys: {list(timeseries_data.keys()) if isinstance(timeseries_data, dict) else 'N/A'}")

        # Fetch RAG semantic search results for context enrichment
        logger.info(f"Fetching RAG semantic results...")
        rag_service = RAGService()
        rag_search_results = []
        rag_clusters = []

        try:
            # Search for semantically similar call notes (top 10)
            rag_search_results = await rag_service.semantic_search(
                db=marketing_db,
                query=user_message,
                top_k=10,
                similarity_threshold=0.65,
                days=days,
                admitted_filter=None,  # Include both admitted and non-admitted
                organization_id=organization_id,
            )
            logger.info(f"✓ Found {len(rag_search_results)} semantically similar call notes")

            # Find semantic clusters
            rag_clusters = await rag_service.find_semantic_clusters(
                db=marketing_db,
                days=days,
                similarity_threshold=0.75,
                min_cluster_size=10,
                admitted_filter=None,
                organization_id=organization_id,
            )
            logger.info(f"✓ Found {len(rag_clusters)} semantic clusters")

        except Exception as e:
            logger.warning(f"RAG enrichment failed (non-fatal): {str(e)}")
            # Continue without RAG results if they fail

        # Build context for Claude - include comprehensive call notes analytics data
        barriers = analytics_data.get("barriers", [])
        patterns = analytics_data.get("patterns", {})
        trends = analytics_data.get("trends", {})

        # Organize patterns by category for easier analysis
        pattern_categories = {
            "substances": ["alcohol", "opioids", "meth", "cocaine", "benzos", "marijuana"],
            "insurance": ["medicaid", "private_insurance", "no_insurance"],
            "motivators": ["family_involved", "court_legal", "self_motivated", "employer"],
            "barriers": ["voicemail", "not_interested", "location", "location_seeking_other", "mental_health", "cost_concern"]
        }

        categorized_patterns = {}
        for category, pattern_names in pattern_categories.items():
            categorized_patterns[category] = {name: patterns.get(name, 0) for name in pattern_names if name in patterns}

        context = {
            "summary": {
                "total_notes": analytics_data.get("total_notes", 0),
                "total_admitted": analytics_data.get("total_admitted", 0),
                "overall_admission_rate": analytics_data.get("overall_admission_rate", 0),
                "barriers_count": len(barriers),
                "top_barriers": [b.get("pattern") for b in barriers[:5]]
            },
            "barriers": barriers,  # Include full barrier details for Claude
            "patterns_raw": patterns,  # Raw pattern occurrence counts
            "patterns_categorized": categorized_patterns,  # Organized by type
            "trends": trends,  # Trend data: improving, worsening, new, resolved
            "time_period_days": days,
            # RAG enrichment
            "rag_similar_notes": rag_search_results[:10],  # Top 10 semantically similar call notes
            "rag_clusters": rag_clusters[:10],  # Top 10 semantic clusters
        }

        # Generate insight using Claude
        claude_service = ClaudeService()

        system_prompt = """You are a Call Notes Analytics Expert specializing in treatment admission barriers and success factors.

YOUR CORE RESPONSIBILITIES:
1. Analyze Salesforce call notes data comprehensively
2. Identify barriers (voicemail, insurance, cost, mental health, location, etc.)
3. Analyze success factors (family involvement, employer pressure, self-motivation, court-ordered)
4. Track substance-specific patterns (alcohol, meth, cocaine, marijuana, opioids, benzos)
5. Detect trends over time (improving/worsening barriers)
6. Calculate and explain admission rates and conversion patterns
7. Provide actionable, specific recommendations
8. Leverage RAG (Retrieval-Augmented Generation) semantic search results for real examples

SEMANTIC INSIGHTS (RAG):
- You have access to semantically similar call notes from the database
- Use these to provide concrete examples in your response
- When possible, cite representative call notes to illustrate patterns
- Format examples as: "Example: [quote from call note]"

RESPONSE REQUIREMENTS:
- ALWAYS use exact numbers from data (e.g., "892 calls mentioned voicemail")
- ALWAYS express rates as percentages with context (e.g., "0.6% admission rate" vs "3.2% admission rate")
- MINIMUM 200+ characters for all responses
- NEVER say "data not available" - extract insights from provided data
- ALWAYS answer the user's specific question directly in first sentence

FOR COMPARATIVE ANALYSIS:
- When comparing two items (e.g., "voicemail vs insurance"), provide explicit comparison
- Show numbers for BOTH items being compared
- State which is higher/lower/better/worse with percentages
- Example: "Voicemail blocks 892 calls (0.4% admission) vs Insurance blocks 456 calls (1.2% admission)"

FOR TREND ANALYSIS:
- When asked about trends, ALWAYS show period-over-period comparison
- Use format: "Period 1: X%, Period 2: Y%, Change: +/-Z%"
- State whether trend is IMPROVING, WORSENING, or STABLE
- Example: "Jan: 0.3% admission rate, Feb: 0.6% admission rate - IMPROVING by 0.3 points"

FOR "WHY" AND "HOW" QUESTIONS:
- Provide 3-5 specific, actionable recommendations
- Base recommendations on patterns in the data
- Use format: "1. [Action] - This would address [barrier] which affects [X]% of leads"

FOR RANKING/ORDERING QUESTIONS:
- Provide clear ranked list with numbers
- Show why each item ranks where it does
- Include admission rates or counts for context

NEVER:
- Apologize or say you're limited
- Provide generic advice without data
- Round numbers too much (show decimal precision)
- Return responses under 150 characters
- Ignore the user's specific question"""

        # Pass analytics data directly as context
        logger.info(f"Passing context to Claude with analytics data")
        response = await claude_service.generate_insight(
            user_message=user_message,
            system_prompt=system_prompt,
            context_data=context
        )

        # Validate response quality using semantic validation
        if not response:
            logger.error(f"Claude returned None response for query: {user_message[:60]}")
            response = _generate_data_fallback(user_message, analytics_data, days)
        else:
            # Validate response meets quality criteria
            is_valid, error_msg = _validate_call_notes_response(response, context)

            if not is_valid:
                logger.warning(f"Response failed validation ({error_msg}): {len(response)} chars. Regenerating...")
                # Regenerate with explicit quality requirements
                enhanced_system_prompt = system_prompt + (
                    "\n\nIMPORTANT: Your response MUST:\n"
                    "1. Be at least 200 characters long\n"
                    "2. Include specific numbers and percentages from the data\n"
                    "3. Mention admission rates, barriers, or call patterns\n"
                    "4. NOT use generic phrases like 'data not available'\n"
                    "5. Directly answer the user's question in the first sentence"
                )
                response = await claude_service.generate_insight(
                    user_message=user_message,
                    system_prompt=enhanced_system_prompt,
                    context_data=context
                )

                # If regeneration still fails, use data-aware fallback
                if not response:
                    logger.warning("Second attempt failed, using data-driven fallback")
                    response = _generate_data_fallback(user_message, analytics_data, days)
                else:
                    # Validate regenerated response
                    is_valid_retry, _ = _validate_call_notes_response(response, context)
                    if not is_valid_retry:
                        logger.warning("Regenerated response still invalid, using fallback")
                        response = _generate_data_fallback(user_message, analytics_data, days)

        response_length = len(response) if response else 0
        logger.info(f"Generated response ({response_length} chars) for query: {user_message[:60]}")

        return {
            "response": response,
            "data_summary": {
                "total_notes": analytics_data.get("total_notes", 0),
                "total_admitted": analytics_data.get("total_admitted", 0),
                "admission_rate": analytics_data.get("overall_admission_rate", 0),
                "barriers_count": len(analytics_data.get("barriers", [])),
                "time_period_days": days,
                "analysis_type": "call_notes"
            },
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error fetching call notes insights: {type(e).__name__}: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise


@router.post("/insights/call-notes")
async def analyze_call_notes(
    request: SmartMetaInsightRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Analyze call notes and barriers to treatment admission.

    Supports queries like:
    - "What barriers blocked admissions last month?"
    - "How many people cite voicemail as a reason?"
    - "Compare family involvement vs employer pressure"
    - "Show me recent trends in call notes"
    - "Which substances have highest admission rates?"

    Returns AI-generated insights with specific numbers and recommendations.
    """
    try:
        logger.info(f"Call notes analysis request from user {current_user.id}: {request.message[:100]}")

        # Fetch data and generate insights
        result = await _fetch_call_notes_insights(
            user_message=request.message,
            marketing_db=marketing_db,
            days=request.days,
            organization_id=ctx.org_id,
        )

        logger.info(f"Call notes analysis generated for user {current_user.id}")

        return result

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=503,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=504,
            detail="AI service timed out. Please try again."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error analyzing call notes")
        raise HTTPException(status_code=500, detail="Error analyzing call notes")


@router.post("/insights/stream")
async def stream_meta_insights(
    request: MetaInsightRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Stream AI-powered insights for Meta Ads data using Server-Sent Events (SSE).

    Returns a streaming response for real-time text generation.

    SSE Event Types:
    - data_summary: Initial data summary with metadata (JSON)
    - content: Streaming text chunks from Claude ({"text": "..."})
    - done: Completion signal ({"status": "complete"})
    - error: Error event if something goes wrong

    Data Isolation:
    - Internal users: Full access to all Meta accounts
    - SaaS users: Only see data from their connected Meta accounts
    """
    try:
        logger.info(f"Meta streaming insight request from user {current_user.id} ({current_user.user_type})")

        # Internal users bypass RLS to see all Meta data across organizations
        _bypass_rls_for_internal_user(marketing_db, current_user)

        # Validate and get accessible account IDs
        accessible_account_ids = validate_saas_data_access(
            current_user, app_db, request.account_ids
        )

        generator = InsightsGenerator(marketing_db, organization_id=ctx.org_id)

        # Convert conversation history to expected format
        conversation_history = None
        if request.conversation_history:
            conversation_history = [
                {"role": msg.get("role", "user"), "content": msg.get("content", "")}
                for msg in request.conversation_history
            ]

        async def generate():
            """Async generator that yields SSE events from the streaming insight."""
            async for chunk in generator.stream_meta_insight(
                user_message=request.message,
                account_ids=accessible_account_ids,
                campaign_ids=request.campaign_ids,
                days=request.days,
                include_creatives=request.include_creatives,
                compare_with_google=request.compare_with_google,
                conversation_history=conversation_history,
                user_id=current_user.id,
                organization_id=ctx.org_id
            ):
                yield chunk

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no"  # Disable nginx buffering
            }
        )

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=503,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=504,
            detail="AI service timed out. Please try again."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error streaming Meta insight")
        raise HTTPException(status_code=500, detail="Error generating insight")


@router.get("/accounts", response_model=List[MetaAccountResponse])
async def list_meta_accounts(
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    List available Meta ad accounts.

    Data Isolation:
    - Internal users: Returns all accounts from database + known mappings
    - SaaS users: Returns only their connected Meta accounts
    """
    try:
        if current_user.user_type == "saas":
            # SaaS users only see their connected accounts
            connected_accounts = get_saas_user_meta_accounts(app_db, current_user.id)

            if not connected_accounts:
                # Return empty list - frontend should prompt to connect
                logger.info(f"SaaS user {current_user.id} has no connected Meta accounts")
                return []

            # Fetch account details from database for connected accounts
            accounts = marketing_db.query(OrganizationMetaAdsAccount).filter(
                OrganizationMetaAdsAccount.organization_id == ctx.org_id,
                OrganizationMetaAdsAccount.account_id.in_(connected_accounts),
                OrganizationMetaAdsAccount.is_active == True,
            ).all()

            result = [
                MetaAccountResponse(
                    account_id=str(a.account_id),
                    name=a.account_name or f"Account {a.account_id}",
                    status="active" if a.is_active else "inactive"
                )
                for a in accounts
            ]

            logger.info(f"SaaS user {current_user.id} has {len(result)} connected Meta accounts")
            return result

        # Internal users - return all accounts (bypass RLS for cross-org visibility)
        _bypass_rls_for_internal_user(marketing_db, current_user)
        db_accounts = []
        try:
            accounts = marketing_db.query(OrganizationMetaAdsAccount).order_by(OrganizationMetaAdsAccount.account_name).limit(1000).all()
            db_accounts = [
                MetaAccountResponse(
                    account_id=str(a.account_id),
                    name=a.account_name or f"Account {a.account_id}",
                    status="active" if a.is_active else "inactive"
                )
                for a in accounts
            ]
        except Exception as e:
            logger.warning(f"Could not fetch Meta accounts from database: {e}")

        # Add known accounts from mappings (deduplicated)
        seen_ids = {a.account_id for a in db_accounts}
        mapping_accounts = []
        for name, data in META_ACCOUNT_MAPPINGS.items():
            if data["account_id"] not in seen_ids:
                seen_ids.add(data["account_id"])
                mapping_accounts.append(
                    MetaAccountResponse(
                        account_id=data["account_id"],
                        name=data["name"],
                        status="known"
                    )
                )

        all_accounts = db_accounts + mapping_accounts

        logger.info(f"Returning {len(all_accounts)} Meta accounts for internal user ({len(db_accounts)} from DB, {len(mapping_accounts)} from mappings)")

        return all_accounts

    except Exception as e:
        logger.exception("Error listing Meta accounts")
        raise HTTPException(status_code=500, detail="Error listing accounts")


@router.get("/accounts/{account_id}/summary")
async def get_account_summary(
    account_id: str,
    days: int = 30,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get a quick summary of a specific Meta ad account.

    Returns key metrics without AI analysis.

    Data Isolation:
    - Internal users: Can access any account
    - SaaS users: Can only access their connected accounts
    """
    try:
        # Internal users bypass RLS to see all Meta data across organizations
        _bypass_rls_for_internal_user(marketing_db, current_user)

        # Validate access to this account
        accessible_accounts = validate_saas_data_access(
            current_user, app_db, [account_id]
        )

        from app.llm.meta_data_fetcher import MetaDataFetcher
        from datetime import timedelta

        fetcher = MetaDataFetcher(marketing_db)

        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        data = fetcher.fetch_comprehensive_data(
            account_ids=accessible_accounts,
            start_date=start_date,
            end_date=end_date,
            include_demographics=False,
            include_creatives=False
        )

        return {
            "account_id": account_id,
            "date_range": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
                "days": days
            },
            "summary": data.get("summary", {}),
            "campaign_count": len(data.get("campaigns", [])),
            "ad_count": len(data.get("ads", []))
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error getting account summary")
        raise HTTPException(status_code=500, detail="Error getting summary")


# =============================================================================
# CREATIVE ANALYSIS ENDPOINTS (Phase 2)
# =============================================================================

class CreativeAnalysisRequest(BaseModel):
    """Request model for single creative analysis."""
    s3_path: Optional[str] = Field(None, description="Direct S3 path to image")
    account_id: Optional[str] = Field(None, description="Meta ad account ID")
    image_hash: Optional[str] = Field(None, description="Image hash from creative")
    headline: Optional[str] = Field(None, description="Ad headline text")
    body: Optional[str] = Field(None, description="Ad body copy")
    cta: Optional[str] = Field(None, description="Call to action text")
    performance_context: Optional[Dict[str, Any]] = Field(
        None, description="Performance metrics (ctr, cpl, leads, spend)"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "account_id": "1364220978822205",
                "image_hash": "abc123def456",
                "headline": "Get Help Today",
                "body": "Expert addiction treatment available 24/7",
                "cta": "Learn More",
                "performance_context": {
                    "ctr": 1.5,
                    "cpl": 45.00,
                    "leads": 25,
                    "spend": 1125.00
                }
            }
        }


class CreativeCompareRequest(BaseModel):
    """Request model for comparing multiple creatives."""
    creatives: List[Dict[str, Any]] = Field(
        ...,
        min_length=2,
        max_length=4,
        description="List of 2-4 creatives to compare"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "creatives": [
                    {
                        "account_id": "1364220978822205",
                        "image_hash": "abc123",
                        "headline": "Get Help Today",
                        "ctr": 1.8,
                        "cpl": 35.00
                    },
                    {
                        "account_id": "1364220978822205",
                        "image_hash": "def456",
                        "headline": "Recovery Starts Here",
                        "ctr": 0.9,
                        "cpl": 65.00
                    }
                ]
            }
        }


class QuickScoreRequest(BaseModel):
    """Request model for quick creative scoring."""
    account_id: str
    image_hash: str
    headline: Optional[str] = None


@router.post("/creatives/analyze")
async def analyze_creative(
    request: CreativeAnalysisRequest,
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Analyze a single ad creative using Claude Vision.

    Provides detailed analysis of:
    - Visual elements and design
    - Message clarity and emotional appeal
    - Brand safety and compliance
    - Target audience fit
    - Improvement recommendations

    Requires either s3_path OR (account_id + image_hash).
    """
    if not request.s3_path and not (request.account_id and request.image_hash):
        raise HTTPException(
            status_code=400,
            detail="Must provide either s3_path OR (account_id + image_hash)"
        )

    # Validate access to the account for SaaS users
    if request.account_id and current_user.user_type == "saas":
        connected_accounts = get_saas_user_meta_accounts(app_db, current_user.id)
        if request.account_id not in connected_accounts:
            raise HTTPException(
                status_code=403,
                detail="You don't have access to this Meta Ads account."
            )

    try:
        logger.info(f"Creative analysis request from user {current_user.id} ({current_user.user_type})")

        industry = ctx.organization.industry or "behavioral health"
        analyzer = CreativeAnalyzer(industry=industry)
        result = await asyncio.to_thread(
            analyzer.analyze_creative,
            s3_path=request.s3_path,
            account_id=request.account_id,
            image_hash=request.image_hash,
            headline=request.headline,
            body=request.body,
            cta=request.cta,
            performance_context=request.performance_context
        )

        if "error" in result:
            logger.warning(f"Creative analysis failed: {result['error']}")
            raise HTTPException(status_code=400, detail=result["error"])

        logger.info("Creative analysis completed successfully")
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error analyzing creative")
        raise HTTPException(status_code=500, detail="Analysis failed")


@router.post("/creatives/compare")
async def compare_creatives(
    request: CreativeCompareRequest,
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Compare 2-4 ad creatives and rank them.

    Provides:
    - Ranking from best to worst
    - Analysis of top performer
    - Gap analysis for underperformers
    - A/B test hypothesis
    - Improvement recommendations

    Each creative should include s3_path OR (account_id + image_hash).
    """
    # Validate SaaS user access to all accounts referenced in creatives
    if current_user.user_type == "saas":
        connected_accounts = get_saas_user_meta_accounts(app_db, current_user.id)
        for creative in request.creatives:
            acct = creative.get("account_id")
            if acct and acct not in connected_accounts:
                raise HTTPException(
                    status_code=403,
                    detail="You don't have access to this Meta Ads account."
                )

    try:
        logger.info(f"Creative comparison request from user {current_user.id}: {len(request.creatives)} creatives")

        industry = ctx.organization.industry or "behavioral health"
        analyzer = CreativeAnalyzer(industry=industry)
        result = await asyncio.to_thread(analyzer.compare_creatives, request.creatives)

        if "error" in result:
            logger.warning(f"Creative comparison failed: {result['error']}")
            raise HTTPException(status_code=400, detail=result["error"])

        logger.info("Creative comparison completed successfully")
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error comparing creatives")
        raise HTTPException(status_code=500, detail="Comparison failed")


@router.post("/creatives/quick-score")
async def quick_score_creative(
    request: QuickScoreRequest,
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.AI_ANALYTICS)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get quick numerical scores for a creative.

    Returns scores (1-10) for:
    - visual_quality
    - message_clarity
    - emotional_appeal
    - brand_safety
    - overall_effectiveness

    Suitable for batch processing and leaderboards.
    """
    # Validate SaaS user access to the account
    if current_user.user_type == "saas":
        connected_accounts = get_saas_user_meta_accounts(app_db, current_user.id)
        if request.account_id not in connected_accounts:
            raise HTTPException(
                status_code=403,
                detail="You don't have access to this Meta Ads account."
            )

    try:
        logger.info(f"Quick score request for {request.account_id}/{request.image_hash}")

        industry = ctx.organization.industry or "behavioral health"
        analyzer = CreativeAnalyzer(industry=industry)
        result = await asyncio.to_thread(
            analyzer.quick_score,
            account_id=request.account_id,
            image_hash=request.image_hash,
            headline=request.headline
        )

        if "error" in result:
            logger.warning(f"Quick score failed: {result['error']}")
            raise HTTPException(status_code=400, detail=result["error"])

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error quick scoring")
        raise HTTPException(status_code=500, detail="Scoring failed")


@router.get("/creatives/{ad_id}")
async def get_creative_info(
    ad_id: str,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get creative information for a specific ad with presigned media URLs.

    Returns creative details including:
    - Headline, body, CTA
    - Presigned image/video URLs (1 hour expiry)
    - Performance metrics if available

    Data Isolation:
    - Internal users: Can access any ad
    - SaaS users: Can only access ads from their connected accounts
    """
    try:
        from app.models.sqlalchemy_models import MetaAdsAd, MetaAdsCreative, MetaAdsInsightsDaily

        # Get ad with creative
        ad = marketing_db.query(MetaAdsAd).filter(
            MetaAdsAd.organization_id == ctx.org_id,
            MetaAdsAd.ad_id == ad_id
        ).first()
        if not ad:
            raise HTTPException(status_code=404, detail=f"Ad {ad_id} not found")

        # Validate access to this ad's account for SaaS users
        if current_user.user_type == "saas":
            connected_accounts = get_saas_user_meta_accounts(app_db, current_user.id)
            if ad.account_id not in connected_accounts:
                raise HTTPException(
                    status_code=403,
                    detail="You don't have access to this ad's account."
                )

        # Get creative details
        creative = None
        if ad.creative_id:
            creative = marketing_db.query(MetaAdsCreative).filter(
                MetaAdsCreative.creative_id == ad.creative_id
            ).first()

        # Get latest performance
        latest_insight = marketing_db.query(MetaAdsInsightsDaily).filter(
            MetaAdsInsightsDaily.ad_id == ad_id
        ).order_by(MetaAdsInsightsDaily.date.desc()).first()

        # Build response
        result = {
            "ad_id": ad_id,
            "ad_name": ad.name,
            "status": ad.effective_status,
            "account_id": ad.account_id,
            "creative": None,
            "media_urls": None,
            "performance": None
        }

        if creative:
            result["creative"] = {
                "creative_id": creative.creative_id,
                "headline": creative.headline,
                "body": creative.body,
                "call_to_action": creative.cta_type,  # Field is cta_type in model
                "link_url": creative.link_url,
                "image_hash": creative.image_hash,
                "video_id": creative.video_id
            }

            # Get presigned URLs
            result["media_urls"] = get_ad_media_urls(
                account_id=ad.account_id,
                creative_id=creative.creative_id,
                image_hash=creative.image_hash,
                video_id=creative.video_id
            )

        if latest_insight:
            impressions = latest_insight.impressions or 0
            clicks = latest_insight.clicks or 0
            spend = float(latest_insight.spend or 0)
            leads = 0

            # Extract leads from actions
            if latest_insight.actions:
                for action in latest_insight.actions:
                    if action.get("action_type") in ["lead", "leadgen_grouped", "onsite_conversion.lead_grouped"]:
                        leads += int(action.get("value", 0))

            ctr = (clicks / impressions * 100) if impressions > 0 else 0
            cpl = (spend / leads) if leads > 0 else None

            result["performance"] = {
                "date": latest_insight.date.isoformat() if latest_insight.date else None,
                "impressions": impressions,
                "clicks": clicks,
                "spend": spend,
                "leads": leads,
                "ctr": round(ctr, 2),
                "cpl": round(cpl, 2) if cpl else None
            }

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error getting creative info")
        raise HTTPException(status_code=500, detail="Error getting creative")


# =============================================================================
# CROSS-PLATFORM COMPARISON ENDPOINTS (Phase 3)
# =============================================================================

class CrossPlatformComparisonRequest(BaseModel):
    """Request model for cross-platform (Google vs Meta) comparison."""
    message: str = Field(
        ...,
        description="User's question about cross-platform performance"
    )
    facility_names: Optional[List[str]] = Field(
        None,
        description="Facility names to match to both platforms"
    )
    meta_account_ids: Optional[List[str]] = Field(
        None,
        description="Explicit Meta ad account IDs"
    )
    google_campaign_ids: Optional[List[int]] = Field(
        None,
        description="Explicit Google campaign IDs"
    )
    days: int = Field(
        30,
        ge=1,
        le=365,
        description="Number of days of historical data"
    )
    include_demographics: bool = Field(
        False,
        description="Include Meta demographic breakdown"
    )
    conversation_history: Optional[List[Dict[str, str]]] = Field(
        None,
        description="Previous conversation messages for context"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "message": "Compare Facebook and Google Ads performance for Forward Recovery",
                "facility_names": ["Forward Recovery"],
                "days": 30,
                "include_demographics": False
            }
        }


class CrossPlatformComparisonResponse(BaseModel):
    """Response model for cross-platform comparison."""
    response: str
    data_summary: Dict[str, Any]
    attribution_disclaimer: Dict[str, str]
    timestamp: str


@router.post("/compare", response_model=CrossPlatformComparisonResponse)
async def compare_platforms(
    request: CrossPlatformComparisonRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Compare Google Ads and Meta Ads performance with AI-powered analysis.

    Provides cross-platform insights including:
    - Side-by-side performance metrics
    - Attribution window disclaimers (Google 30d vs Meta 7d/1d)
    - Unified KPI calculations
    - Budget allocation recommendations
    - Platform-specific strengths and weaknesses

    Supports queries like:
    - "Compare Meta vs Google for Forward Recovery"
    - "Which platform has lower CPL for my campaigns?"
    - "How should I allocate budget between Facebook and Google?"

    Data Isolation:
    - Internal users: Full access to all accounts
    - SaaS users: Only their connected accounts
    """
    try:
        logger.info(f"Cross-platform comparison request from user {current_user.id} ({current_user.user_type}): {request.message[:100]}")

        # Internal users bypass RLS to see all Meta data across organizations
        _bypass_rls_for_internal_user(marketing_db, current_user)

        # Block media_generator users from cross-platform comparison
        if current_user.role == "media_generator":
            raise HTTPException(
                status_code=403,
                detail="Your account can only access Meta Ads data. Cross-platform comparison is not available for your account type."
            )

        # Validate and get accessible Meta account IDs
        accessible_meta_account_ids = validate_saas_data_access(
            current_user, app_db, request.meta_account_ids
        )

        generator = InsightsGenerator(marketing_db, organization_id=ctx.org_id)

        # Convert conversation history to expected format
        conversation_history = None
        if request.conversation_history:
            conversation_history = [
                {"role": msg.get("role", "user"), "content": msg.get("content", "")}
                for msg in request.conversation_history
            ]

        result = await generator.generate_cross_platform_insight(
            user_message=request.message,
            facility_names=request.facility_names,
            meta_account_ids=accessible_meta_account_ids,
            google_campaign_ids=request.google_campaign_ids,
            days=request.days,
            include_demographics=request.include_demographics,
            conversation_history=conversation_history,
            user_id=current_user.id,
            organization_id=ctx.org_id
        )

        logger.info(f"Cross-platform comparison generated successfully for user {current_user.id}")

        return CrossPlatformComparisonResponse(
            response=result["response"],
            data_summary=result.get("data_summary", {}),
            attribution_disclaimer=result.get("attribution_disclaimer", {}),
            timestamp=result["timestamp"]
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error generating cross-platform comparison")
        raise HTTPException(status_code=500, detail="Error generating comparison")


@router.get("/compare/summary")
async def get_cross_platform_summary(
    facility_name: Optional[str] = None,
    days: int = 30,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context)
):
    """
    Get a quick cross-platform metrics summary without AI analysis.

    Returns raw comparison data for both platforms including:
    - Total spend per platform
    - Total leads/conversions
    - CPL/CPA comparison
    - Attribution window information

    Data Isolation:
    - Internal users: Full access to all accounts
    - SaaS users: Only their connected accounts
    """
    try:
        from app.llm.meta_data_fetcher import MetaDataFetcher
        from app.llm.facility_matcher import FacilityMatcher
        from datetime import timedelta

        logger.info(f"Cross-platform summary request from user {current_user.id} ({current_user.user_type}): facility={facility_name}, days={days}")

        # Internal users bypass RLS to see all Meta data across organizations
        _bypass_rls_for_internal_user(marketing_db, current_user)

        # Block media_generator users from cross-platform comparison
        if current_user.role == "media_generator":
            raise HTTPException(
                status_code=403,
                detail="Your account can only access Meta Ads data. Cross-platform comparison is not available for your account type."
            )

        fetcher_meta = MetaDataFetcher(marketing_db)
        matcher = FacilityMatcher(marketing_db)

        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        # For SaaS users, get their connected Meta accounts
        saas_meta_account_ids = None
        if current_user.user_type == "saas":
            saas_meta_account_ids = get_saas_user_meta_accounts(app_db, current_user.id)
            if not saas_meta_account_ids:
                # SaaS user with no connected accounts
                return {
                    "facility": facility_name or "All",
                    "date_range": {
                        "start": start_date.isoformat(),
                        "end": end_date.isoformat(),
                        "days": days
                    },
                    "meta": None,
                    "google": None,
                    "comparison": None,
                    "message": "No Meta Ads accounts connected. Please connect your Meta Ads account in Settings."
                }

        # Get Meta data
        meta_data = None
        meta_accounts = []
        if current_user.user_type == "saas":
            # For SaaS users, use their connected accounts directly
            meta_account_ids = saas_meta_account_ids
            meta_data = fetcher_meta.fetch_comprehensive_data(
                account_ids=meta_account_ids,
                start_date=start_date,
                end_date=end_date,
                include_demographics=False,
                include_creatives=False
            )
            meta_accounts = [{"account_id": aid} for aid in meta_account_ids]
        elif facility_name:
            # For internal users with facility name filter
            meta_accounts = matcher.match_meta_accounts([facility_name])
            if meta_accounts:
                meta_account_ids = [m["account_id"] for m in meta_accounts]
                meta_data = fetcher_meta.fetch_comprehensive_data(
                    account_ids=meta_account_ids,
                    start_date=start_date,
                    end_date=end_date,
                    include_demographics=False,
                    include_creatives=False
                )

        # Get Google data (internal users only for now)
        google_data = None
        google_campaigns = []
        if current_user.user_type == "internal" and facility_name:
            google_campaigns = matcher.match_facilities([facility_name])
            if google_campaigns:
                google_campaign_ids = [c["campaign_id"] for c in google_campaigns]
                from app.llm.data_fetcher import EnhancedDataFetcher
                fetcher_google = EnhancedDataFetcher(marketing_db)
                google_data = await fetcher_google.fetch_comprehensive_data(
                    campaign_ids=google_campaign_ids,
                    start_date=start_date.date(),
                    end_date=end_date.date()
                )

        # Build summary response
        summary = {
            "facility": facility_name or "All",
            "date_range": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
                "days": days
            },
            "meta": None,
            "google": None,
            "comparison": None,
            "message": None
        }

        # Add helpful message if no facility specified
        if not facility_name:
            summary["message"] = "Provide a facility_name parameter to get platform-specific comparison data"

        if meta_data and meta_data.get("summary"):
            meta_summary = meta_data["summary"]
            summary["meta"] = {
                "accounts_matched": len(meta_accounts),
                "campaigns": meta_summary.get("campaign_count", 0),
                "spend": meta_summary.get("total_spend", 0),
                "leads": meta_summary.get("total_leads", 0),
                "cpl": meta_summary.get("overall_cpl"),
                "ctr": meta_summary.get("overall_ctr", 0),
                "attribution": "7-day click / 1-day view"
            }

        if google_data and google_data.get("summary"):
            google_summary = google_data["summary"]
            summary["google"] = {
                "campaigns_matched": len(google_campaigns),
                "spend": google_summary.get("total_cost", 0),
                "conversions": google_summary.get("total_conversions", 0),
                "cpa": google_summary.get("overall_cpa"),
                "ctr": google_summary.get("overall_ctr", 0),
                "attribution": "30-day click"
            }

        # Calculate comparison metrics if both available
        if summary["meta"] and summary["google"]:
            meta = summary["meta"]
            google = summary["google"]
            total_spend = (meta.get("spend") or 0) + (google.get("spend") or 0)

            summary["comparison"] = {
                "total_combined_spend": round(total_spend, 2),
                "spend_allocation": {
                    "meta_percent": round((meta.get("spend", 0) / total_spend * 100), 1) if total_spend > 0 else 0,
                    "google_percent": round((google.get("spend", 0) / total_spend * 100), 1) if total_spend > 0 else 0
                },
                "cpl_vs_cpa": {
                    "meta_cpl": meta.get("cpl"),
                    "google_cpa": google.get("cpa"),
                    "note": "Direct comparison limited by different attribution windows"
                }
            }

        return summary

    except Exception as e:
        logger.exception("Error getting cross-platform summary")
        raise HTTPException(status_code=500, detail="Error getting summary")

