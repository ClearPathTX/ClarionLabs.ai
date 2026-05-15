"""
ML-Powered Call Analysis API

This module provides endpoints for AI-driven call analysis and recommendations.
Uses trained ML models to answer questions like:
- "What worked and didn't work to generate calls last week?"
- "What do you recommend I do to increase calls?"
"""

from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
import os
import re
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from anthropic import Anthropic

from app.core.security import get_current_user
from app.models.sqlalchemy_models import User
from app.core.config import settings
from app.db.session import get_db
from app.ml.call_prediction import (
    CallPredictionFeatureEngineer,
    CallPredictionModel,
    CallOptimizationEngine
)
from app.utils.ad_group_categorizer import AdGroupCostCategorizer, categorize_recommendation_cost
from app.utils.recommendation_conflict_checker import RecommendationConflictChecker
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/call-analysis", tags=["Call Analysis"])


# Cache campaign mapping for 5 minutes to avoid frequent DB queries
@lru_cache(maxsize=1)
def get_campaign_mapping_cached(cache_key: int) -> Dict[str, int]:
    """
    Fetch all campaigns from database and create a mapping of campaign names to IDs.
    Cache key is timestamp // 300 (5 minutes) to refresh every 5 minutes.
    """
    from app.db.session import get_db

    db = next(get_db())
    result = db.execute(text("""
        SELECT DISTINCT campaign_id, campaign_name
        FROM campaign_performance
        ORDER BY campaign_name
    """))

    mapping = {}
    for row in result:
        campaign_id = row.campaign_id
        campaign_name = row.campaign_name.lower()

        # Add full name
        mapping[campaign_name] = campaign_id

        # Add variations without special characters/pipes
        clean_name = re.sub(r'[|_\-\s]+', '', campaign_name)
        mapping[clean_name] = campaign_id

        # Extract key words (e.g., "ForwardRecovery" from "ForwardRecovery|CPTS | Search Campaign")
        words = re.findall(r'\w+', campaign_name)
        for word in words:
            if len(word) > 3 and word.lower() not in ['cpts', 'search', 'campaign', 'leads', 'pmax']:
                mapping[word.lower()] = campaign_id

        # Handle CamelCase names like "ForwardRecovery" -> "forward recovery"
        # Split camelCase into separate words
        for word in words:
            if len(word) > 6:  # Only for longer words that might be CamelCase
                # Insert space before capital letters: "ForwardRecovery" -> "Forward Recovery"
                spaced = re.sub(r'([a-z])([A-Z])', r'\1 \2', word).lower()
                if ' ' in spaced:
                    mapping[spaced] = campaign_id

    return mapping


def get_campaign_mapping() -> Dict[str, int]:
    """Get campaign mapping with 5-minute cache."""
    cache_key = int(datetime.now().timestamp() // 300)  # Changes every 5 minutes
    return get_campaign_mapping_cached(cache_key)


def extract_campaign_id_from_question(question: str, db: Session) -> Optional[int]:
    """
    Intelligently extract campaign ID from a natural language question.
    Automatically works for all past and future campaigns.
    """
    # First try using FacilityRegistry + FacilityMatcher for better accuracy
    from app.llm.facility_matcher import FacilityMatcher
    from app.llm.facility_registry import FacilityRegistry

    try:
        # Use FacilityRegistry to extract facility names from query text
        registry = FacilityRegistry.get_instance(db)
        facility_names = registry.find_facilities_in_text(question)

        if facility_names:
            # Use FacilityMatcher for accurate campaign matching
            matcher = FacilityMatcher(db)
            matches = matcher.match_facilities(facility_names)
            if matches and matches[0].get('confidence', 0) >= 0.6:
                campaign_id = matches[0]['campaign_id']
                logger.info(f"FacilityMatcher found campaign {campaign_id} for '{facility_names[0]}'")
                return campaign_id
    except Exception as e:
        logger.warning(f"FacilityMatcher failed: {e}, falling back to simple mapping")

    # Fallback to original simple mapping
    question_lower = question.lower()
    question_no_spaces = re.sub(r'\s+', '', question_lower)

    # Get dynamic campaign mapping
    campaign_mapping = get_campaign_mapping()

    # Try to match campaign names in the question
    # Sort by length (longest first) to match "Wellness Haven" before "Wellness"
    for name in sorted(campaign_mapping.keys(), key=len, reverse=True):
        if name in question_lower:
            return campaign_mapping[name]

    # Also try matching without spaces (e.g., "forward recovery" -> "forwardrecovery")
    for name in sorted(campaign_mapping.keys(), key=len, reverse=True):
        name_no_spaces = re.sub(r'\s+', '', name)
        if name_no_spaces in question_no_spaces and len(name_no_spaces) > 5:
            return campaign_mapping[name]

    # If no match, try to extract numeric campaign ID
    match = re.search(r'campaign\s+(\d+)', question_lower)
    if match:
        return int(match.group(1))

    return None


# Pydantic Models
class CallAnalysisRequest(BaseModel):
    """Request for call analysis"""
    campaign_id: int
    lookback_days: int = 14
    question: Optional[str] = None


class ComparisonRequest(BaseModel):
    """Request for period comparison"""
    campaign_id: int
    current_days: int = 7
    previous_days: int = 7


class RecommendationRequest(BaseModel):
    """Request for ML recommendations"""
    campaign_id: int
    top_n: int = 10


class ChatRequest(BaseModel):
    """Natural language query about calls"""
    question: str
    campaign_id: Optional[int] = None
    lookback_days: Optional[int] = 14
    context: Optional[Dict[str, Any]] = None


class CallAnalysisResponse(BaseModel):
    """Response with analysis results"""
    status: str
    campaign_id: int
    analysis: Dict[str, Any]
    summary: Optional[str] = None


class RecommendationResponse(BaseModel):
    """Response with recommendations"""
    status: str
    campaign_id: int
    recommendations: List[Dict[str, Any]]
    summary: Optional[str] = None


# Legacy module-level singleton, kept ONLY for /model-info introspection
# and as the disk-fallback path when the registry is empty/unreachable.
# Request-time endpoints route through _load_call_model() below so a
# newly-registered version is picked up without a service restart.
_model: Optional[CallPredictionModel] = None


def _legacy_load_from_disk() -> CallPredictionModel:
    """Load the call-prediction model from the hardcoded ./models path.
    Cached as a module-level singleton — only used as the fallback path."""
    global _model
    if _model is None:
        model_dir = "./models/call_prediction"
        if not os.path.exists(os.path.join(model_dir, 'classifier.pkl')):
            raise HTTPException(
                status_code=503,
                detail="ML model not trained yet. Please run train_call_prediction_model.py first."
            )
        _model = CallPredictionModel(model_dir=model_dir)
        _model.load()
        logger.info("Call-prediction model loaded from legacy disk path")
    return _model


def _load_call_model(
    db: Session, routing_key: str
) -> tuple[CallPredictionModel, Optional[int], Optional[int]]:
    """
    Resolve which call_prediction version to serve, then load it.

    Returns (model, version_id_used, ab_test_id_used). version_id_used is
    None when we fall back to the legacy disk path; callers gate
    log_prediction on that being non-None (Fix #3).

    Flow:
      1. Ask PredictionRouter which version_id this request should hit
         (A/B routing if a test is running, otherwise the active version).
      2. Hydrate a fresh CallPredictionModel from that version's pkls via
         UnifiedModelVersionManager.load_version().
      3. If the registry has no row for call_prediction (cold start), or
         routing raises for any reason, fall back to the disk singleton.
         The fallback emits logger.warning so it surfaces in Cloudwatch.

    Mirrors the meta_ml_api lead-prediction pattern.
    """
    try:
        from app.ml.model_registry import PredictionRouter, UnifiedModelVersionManager
        from app.models.sqlalchemy_models import MLModelVersion

        version_id_used, ab_test_id_used = PredictionRouter(db).get_version_for_request(
            "call_prediction", routing_key
        )
        if version_id_used:
            vrow = db.query(MLModelVersion).filter_by(id=version_id_used).first()
            if vrow:
                mgr = UnifiedModelVersionManager("call_prediction", db)
                pkls, _ = mgr.load_version(version_string=vrow.version_string)
                model = CallPredictionModel(model_dir="./models/call_prediction")
                model.classifier = pkls.get("classifier")
                model.regressor = pkls.get("regressor")
                model.feature_columns = pkls.get("feature_columns") or model.feature_columns
                if model.classifier is not None:
                    return model, version_id_used, ab_test_id_used
                logger.warning(
                    f"call_prediction v{vrow.version_string} (id={vrow.id}) "
                    f"loaded without a classifier — falling back to disk"
                )
    except Exception as route_err:
        # Logged at WARNING per Fix #4 — silent fallbacks are how the
        # 8-week creative outage went undetected.
        logger.warning(
            f"PredictionRouter unavailable for call_prediction, "
            f"falling back to disk: {route_err}"
        )

    # Fallback path: no version_id to log against.
    return _legacy_load_from_disk(), None, None


def get_ml_model() -> CallPredictionModel:
    """Deprecated — kept for /model-info only. Request endpoints use
    _load_call_model(db, routing_key) so retrains are picked up without
    a service restart."""
    return _legacy_load_from_disk()


@router.post("/analyze", response_model=CallAnalysisResponse)
async def analyze_campaign_performance(
    request: CallAnalysisRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Analyze campaign performance for call generation

    Returns detailed analysis of what's working and what's not
    """
    try:
        model, _, _ = _load_call_model(db, routing_key=str(request.campaign_id))
        engine = CallOptimizationEngine(db, model)

        analysis = engine.analyze_campaign_performance(
            campaign_id=request.campaign_id,
            lookback_days=request.lookback_days
        )

        if analysis['status'] != 'success':
            raise HTTPException(status_code=404, detail=analysis.get('message', 'No data found'))

        return CallAnalysisResponse(
            status="success",
            campaign_id=request.campaign_id,
            analysis=analysis
        )

    except Exception as e:
        logger.error(f"Error analyzing campaign: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/compare")
async def compare_periods(
    request: ComparisonRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Compare two time periods (e.g., this week vs last week)

    Returns metrics comparison showing what improved and what declined
    """
    try:
        model, _, _ = _load_call_model(db, routing_key=str(request.campaign_id))
        engine = CallOptimizationEngine(db, model)

        comparison = engine.compare_periods(
            campaign_id=request.campaign_id,
            current_days=request.current_days,
            previous_days=request.previous_days
        )

        return {
            "status": "success",
            "campaign_id": request.campaign_id,
            "comparison": comparison
        }

    except Exception as e:
        logger.error(f"Error comparing periods: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/recommendations", response_model=RecommendationResponse)
async def get_recommendations(
    request: RecommendationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get ML-powered recommendations to increase calls

    Returns actionable recommendations ranked by priority
    """
    try:
        model, version_id_used, ab_test_id_used = _load_call_model(
            db, routing_key=str(request.campaign_id)
        )
        engine = CallOptimizationEngine(db, model)

        result = engine.generate_recommendations(
            campaign_id=request.campaign_id,
            top_n=request.top_n
        )

        if result['status'] != 'success':
            raise HTTPException(status_code=404, detail="No data available for recommendations")

        # Log the prediction for A/B + version-perf tracking (Fix #3).
        # prediction_value = mean call_probability across the returned
        # recommendations, since that's the ML signal driving this
        # endpoint's output. Back-fill comes from the call-outcome loop.
        if version_id_used:
            try:
                from app.ml.model_registry import ABTestManager
                probs = [
                    float(r.get("call_probability", 0))
                    for r in result.get("recommendations", [])
                    if r.get("call_probability") is not None
                ]
                mean_prob = sum(probs) / len(probs) if probs else 0.0
                ABTestManager(db).log_prediction(
                    ab_test_id=ab_test_id_used,
                    model_version_id=version_id_used,
                    model_type="call_prediction",
                    prediction_value=mean_prob,
                    user_id=current_user.id,
                    campaign_id=str(request.campaign_id),
                )
            except Exception as log_err:
                logger.debug(f"Prediction log failed (non-fatal): {log_err}")

        return RecommendationResponse(
            status="success",
            campaign_id=request.campaign_id,
            recommendations=result['recommendations']
        )

    except Exception as e:
        logger.error(f"Error generating recommendations: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chat")
async def chat_analysis(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    # RecommendationFeedback is now in clarion_postgres (marketing_db)
    """
    Natural language interface for call analysis

    Ask questions like:
    - "Comparing last two weeks, what worked and didn't work for campaign 12345?"
    - "What do you recommend I do to increase calls?"
    - "Which keywords generate the most calls?"
    """
    try:
        # Block media_generator users from call analysis
        if current_user.role == "media_generator":
            raise HTTPException(
                status_code=403,
                detail="Your account can only access Meta Ads data. Call analysis is not available for your account type."
            )

        # Try to load ML model, but fall back to LLM-only mode if not trained
        model = None
        engine = None
        ml_available = False
        try:
            chat_routing_key = str(request.campaign_id or current_user.id)
            model, _, _ = _load_call_model(db, routing_key=chat_routing_key)
            engine = CallOptimizationEngine(db, model)
            ml_available = True
        except HTTPException as e:
            if e.status_code == 503:
                logger.warning("ML model not trained - falling back to LLM-only mode")
                ml_available = False
            else:
                raise

        # Determine intent and gather relevant data
        question_lower = request.question.lower()

        # Context dictionary to pass to Claude
        context_data = {}

        # Load conversation history for context (last 5 messages)
        conversation_history = []
        if hasattr(request, 'context') and request.context and request.context.get('conversation_id'):
            conv_id = request.context['conversation_id']
            history_query = text("""
                SELECT role, content, data_summary
                FROM messages
                WHERE conversation_id = :conv_id
                ORDER BY created_at DESC
                LIMIT 5
            """)
            history_result = db.execute(history_query, {'conv_id': conv_id}).fetchall()
            conversation_history = [
                {'role': row[0], 'content': row[1], 'data': row[2]}
                for row in reversed(list(history_result))
            ]
            if conversation_history:
                logger.info(f"Loaded {len(conversation_history)} messages from conversation history")
                context_data['conversation_history'] = conversation_history

        # Extract campaign IDs (can be multiple for comparisons)
        campaign_ids = []

        # ISS-011 FIX: Detect if user wants ALL campaigns
        question_lower = request.question.lower()
        user_wants_all = any(phrase in question_lower for phrase in [
            'all campaigns', 'all campaign', 'every campaign', 'all accounts',
            'all facilities', 'entire account', 'whole account', 'everything'
        ])

        if user_wants_all:
            logger.info("User explicitly wants ALL campaigns - skipping campaign filter")
            campaign_ids = None  # None means fetch all campaigns
        elif request.campaign_id:
            campaign_ids = [request.campaign_id]
            logger.info(f"Using campaign_id from request: {request.campaign_id}")
        else:
            # First try using FacilityRegistry + FacilityMatcher for better accuracy
            from app.llm.facility_matcher import FacilityMatcher
            from app.llm.facility_registry import FacilityRegistry

            try:
                registry = FacilityRegistry.get_instance(db)
                facility_names = registry.find_facilities_in_text(request.question)

                if facility_names:
                    matcher = FacilityMatcher(db)
                    matches = matcher.match_facilities(facility_names)
                    for match in matches:
                        if match.get('confidence', 0) >= 0.6:
                            cid = match['campaign_id']
                            if cid not in campaign_ids:
                                campaign_ids.append(cid)
                                logger.info(f"FacilityMatcher found campaign {cid} for '{match.get('matched_name')}'")
            except Exception as e:
                logger.warning(f"FacilityMatcher failed: {e}")

            # If no campaigns found via FacilityMatcher, fall back to simple mapping
            if not campaign_ids:
                # Extract all campaign mentions from question
                campaign_mapping = get_campaign_mapping()
                question_lower = request.question.lower()

                # Sort by length to match longer names first (e.g., "Wellness Haven" before "Wellness")
                for name in sorted(campaign_mapping.keys(), key=len, reverse=True):
                    if name in question_lower and campaign_mapping[name] not in campaign_ids:
                        campaign_ids.append(campaign_mapping[name])

            if campaign_ids:
                logger.info(f"Auto-detected campaign_ids from question: {campaign_ids}")
            else:
                logger.warning(f"Could not detect campaigns from question: {request.question}")

        # For backwards compatibility, set campaign_id to first found
        # campaign_ids can be: None (all campaigns), [] (no match), or [id1, id2, ...] (specific campaigns)
        campaign_id = campaign_ids[0] if campaign_ids and len(campaign_ids) > 0 else None

        # Gather relevant data based on question
        # If ML model is available, use it for analysis. Otherwise, fetch raw data.
        if ml_available and engine:
            # ISS-011: If user wants ALL campaigns, use InsightsGenerator which handles this properly
            if campaign_ids is None:
                # User wants all campaigns - use InsightsGenerator for comprehensive data fetch
                from app.llm.insights_generator import InsightsGenerator
                logger.info("Using InsightsGenerator for ALL campaigns query")

                insights_gen = InsightsGenerator(db, organization_id=ctx.org_id)
                result = await insights_gen.generate_smart_insight(
                    user_message=request.question,
                    conversation_history=conversation_history if conversation_history else None
                )

                return {
                    "status": "success",
                    "question": request.question,
                    "answer": result.get("response", ""),
                    "data_sources": ["llm_insights"],
                    "campaign_id": None,
                    "campaign_ids": None,
                    "recommendations_saved": 0,
                    "ml_mode": "all_campaigns",
                    "conflict_summary": {
                        "total_recommendations": 0,
                        "recommendations_with_conflicts": 0,
                        "high_severity_conflicts": 0,
                        "recommendations": []
                    }
                }

            # If multiple campaigns detected (e.g., "X vs Y"), analyze all of them
            elif len(campaign_ids) > 1:
                # Multi-campaign comparison
                context_data['campaigns'] = {}
                for cid in campaign_ids:
                    context_data['campaigns'][cid] = {
                        'analysis': engine.analyze_campaign_performance(
                            campaign_id=cid,
                            lookback_days=request.lookback_days
                        )
                    }
                    # Get campaign name for context
                    campaign_query = text("SELECT campaign_name FROM campaign_performance WHERE campaign_id = :cid LIMIT 1")
                    result = db.execute(campaign_query, {'cid': cid}).fetchone()
                    if result:
                        context_data['campaigns'][cid]['name'] = result[0]

            elif campaign_ids:
                # Single campaign analysis
                if any(word in question_lower for word in ['compar', 'last week', 'previous']):
                    context_data['comparison'] = engine.compare_periods(
                        campaign_id=campaign_id,
                        current_days=7,
                        previous_days=7
                    )
                    context_data['analysis'] = engine.analyze_campaign_performance(
                        campaign_id=campaign_id,
                        lookback_days=request.lookback_days
                    )

                if any(word in question_lower for word in ['recommend', 'should', 'increase', 'improve']):
                    context_data['recommendations'] = engine.generate_recommendations(
                        campaign_id=campaign_id,
                        top_n=10
                    )

                if any(word in question_lower for word in ['what worked', 'what didn\'t work', 'perform']):
                    context_data['analysis'] = engine.analyze_campaign_performance(
                        campaign_id=campaign_id,
                        lookback_days=request.lookback_days
                    )
        else:
            # ML model not available - use InsightsGenerator for LLM-only analysis
            from app.llm.insights_generator import InsightsGenerator
            logger.info("Using LLM-only mode (InsightsGenerator) for chat analysis")

            insights_gen = InsightsGenerator(db, organization_id=ctx.org_id)

            # Use the smart insight generation which handles all query parsing
            result = await insights_gen.generate_smart_insight(
                user_message=request.question,
                conversation_history=conversation_history if conversation_history else None
            )

            # Return the LLM-only response directly
            return {
                "status": "success",
                "question": request.question,
                "answer": result.get("response", ""),
                "data_sources": ["llm_insights"],
                "campaign_id": campaign_id,
                "campaign_ids": campaign_ids,
                "recommendations_saved": 0,
                "ml_mode": "llm_only",
                "conflict_summary": {
                    "total_recommendations": 0,
                    "recommendations_with_conflicts": 0,
                    "high_severity_conflicts": 0,
                    "recommendations": []
                }
            }

        # Inject proven patterns from ML feedback loop
        proven_patterns_section = ""
        try:
            from app.llm.proven_patterns import fetch_proven_patterns, format_patterns_for_prompt
            patterns = fetch_proven_patterns(db, limit=10)
            proven_patterns_section = format_patterns_for_prompt(patterns)
            if patterns:
                logger.info(f"Injected {len(patterns)} proven patterns into call analysis prompt")
        except Exception as e:
            logger.warning(f"Could not inject proven patterns: {e}")

        # Generate AI response using Claude
        client = Anthropic(api_key=settings.ANTHROPIC_API_KEY)

        system_prompt = """You are an expert marketing analyst specializing in Google Ads call tracking and optimization.

You have access to ML-powered insights about campaign performance, including:
- Week-over-week comparisons of key metrics
- Analysis of which keywords generate calls
- ML predictions of call probability
- Data-driven recommendations
- Multi-campaign comparisons
- Conversation history from this session

When answering questions:
1. Be specific and data-driven
2. Highlight what's working AND what's not working
3. Provide actionable recommendations
4. Use percentages and numbers from the data
5. Prioritize high-impact opportunities
6. When comparing multiple campaigns, contrast their performance clearly
7. Reference relevant information from previous questions in this conversation when applicable
8. Build upon previous insights - don't repeat information already discussed unless specifically asked

IMPORTANT - Keyword Formatting:
- Keywords are provided with Google Ads match type notation:
  * [keyword] = EXACT match
  * "keyword" = PHRASE match
  * keyword = BROAD match
- ALWAYS show keywords with their brackets/quotes as provided in the data
- ALWAYS include these metrics when mentioning keyword performance:
  * Leads - total leads generated
  * VOBs - VOB (Verification of Benefits) completed
  * Admits - actual admissions/conversions
  * Conversions (total_conversions from Google Ads)
  * Average CPC (avg_cpc)
  * Calls
  * Total cost
- Format: [keyword] - X leads, Y VOBs, Z admits, A conversions, B calls, $C.CC avg CPC, $DEF total cost
- VOBs and admits are THE MOST IMPORTANT metrics - prioritize keywords with actual admissions

Keep responses concise but comprehensive."""

        # Append proven patterns if available
        if proven_patterns_section:
            system_prompt += proven_patterns_section

        # Inject proven combination patterns into system prompt if available
        try:
            combo_rows = db.execute(text("""
                SELECT group_pattern, success_count, avg_impact_score, confidence
                FROM ml_change_learnings
                WHERE is_combination = true AND confidence >= 50
                ORDER BY avg_impact_score DESC
                LIMIT 10
            """)).fetchall()

            if combo_rows:
                combo_lines = []
                for pattern, count, avg_impact, conf in combo_rows:
                    display = pattern.replace('+', ' + ')
                    success_pct = round(avg_impact * 100)
                    combo_lines.append(f'- "{display}" → {success_pct}% avg impact ({count} samples)')
                system_prompt += "\n\n## Proven Combination Patterns\nThese action combinations have historically worked well together:\n" + "\n".join(combo_lines)
        except Exception as e:
            logger.debug(f"Could not load combination patterns: {e}")

        user_message = f"""Question: {request.question}

Available Data:
{context_data}

Please analyze the data and provide a clear, actionable answer."""

        # Build messages array with conversation history for proper context
        messages = []
        if conversation_history:
            for msg in conversation_history:
                role = msg.get('role', 'user')
                content = msg.get('content', '')
                if role in ['user', 'assistant'] and content:
                    messages.append({"role": role, "content": content})
            logger.info(f"Including {len(messages)} messages from conversation history")

        # Add current question with data context
        messages.append({"role": "user", "content": user_message})

        message = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=system_prompt,
            messages=messages
        )

        response_text = message.content[0].text

        # Parse and save recommendations if present
        recommendations_saved = []
        # Check for recommendation-related keywords in question
        has_rec_keywords = any(word in question_lower for word in ['recommend', 'should', 'increase', 'improve', 'what do', 'suggestion', 'advice', 'action'])

        # Get ML predictions for confidence scoring
        ml_confidence_map = {}
        if has_rec_keywords and 'recommendations' in context_data and context_data['recommendations'].get('recommendations'):
            for ml_rec in context_data['recommendations']['recommendations']:
                keyword = ml_rec.get('keyword', '').lower()
                if keyword:
                    # Use call_probability from ML model as confidence (0-1 range)
                    call_prob = ml_rec.get('call_probability', 0.5)
                    ml_confidence_map[keyword] = call_prob
                    logger.debug(f"ML confidence for '{keyword}': {call_prob}")

        if has_rec_keywords:
            try:
                # Parse recommendations from response
                import re
                import uuid
                from app.models.recommendation_feedback import RecommendationFeedback

                # Generate ONE group_id for all recommendations from this Claude response
                recommendation_group_id = str(uuid.uuid4())

                # Only capture truly actionable recommendations
                # Look for numbered action items with verbs
                action_verbs = r'(?:pause|stop|cut|reduce|increase|scale|add|remove|reallocate|shift|optimize|test|implement|create|review|fix|improve|adjust|target|exclude|launch|expand|enable|disable|focus|prioritize)'

                # Patterns for actionable recommendations - capture full section headers
                rec_patterns = [
                    # Main numbered sections: "1. Scale Your Winner" or "### 1. Reallocate Budget"
                    (r'^(?:#{1,3}\s*)?\d+\.\s*(.{10,150})', True),  # (pattern, is_section_header)
                    # ACTION/Action: lines
                    (rf'(?i)^\s*\*?\*?ACTION:\*?\*?\s*(.{{15,200}})', False),
                ]

                lines = response_text.split('\n')
                seen_recs = set()  # Avoid duplicates
                max_recommendations = 10  # Limit to top 10 recommendations
                logger.debug(f"Parsing {len(lines)} lines for recommendations")

                for i, line in enumerate(lines):
                    if len(recommendations_saved) >= max_recommendations:
                        break

                    line = line.strip()
                    if not line or len(line) < 20:
                        continue

                    rec_text = None

                    # Try recommendation patterns
                    for pattern_tuple in rec_patterns:
                        pattern, is_section = pattern_tuple
                        match = re.match(pattern, line, re.IGNORECASE)
                        if match:
                            rec_text = match.group(1).strip()

                            # For section headers, capture the full section content
                            if is_section:
                                section_content = [rec_text]
                                for j in range(i + 1, min(i + 25, len(lines))):
                                    next_line = lines[j].strip()
                                    # Stop at next numbered section or header
                                    if re.match(r'^(?:#{1,3}\s*)?\d+\.', next_line):
                                        break
                                    # Capture content lines (keywords, bullets, etc)
                                    if next_line:
                                        # Extract keywords in brackets or quotes
                                        keyword_match = re.search(r'["\[]([^"\]]+)["\]]', next_line)
                                        if keyword_match:
                                            section_content.append(keyword_match.group(1))
                                        # Also capture Action lines
                                        elif 'action:' in next_line.lower():
                                            action_text = re.sub(r'(?i)action:\s*', '', next_line).strip()
                                            if action_text:
                                                section_content.append(f"Action: {action_text}")

                                # Build full recommendation text
                                if len(section_content) > 1:
                                    # Header + keywords/actions
                                    keywords = [s for s in section_content[1:] if not s.startswith('Action:')]
                                    actions = [s for s in section_content[1:] if s.startswith('Action:')]

                                    rec_text = section_content[0]
                                    if keywords:
                                        rec_text += ': ' + ', '.join(keywords[:5])
                                    if actions:
                                        rec_text += ' - ' + actions[0]
                            else:
                                # For ACTION lines, check for list items
                                if rec_text.endswith(':'):
                                    list_items = []
                                    for j in range(i + 1, min(i + 10, len(lines))):
                                        next_line = lines[j].strip()
                                        if next_line.startswith('-') or next_line.startswith('•') or next_line.startswith('*'):
                                            item = next_line.lstrip('-•* ').strip()
                                            if item:
                                                list_items.append(item)
                                        elif next_line.startswith('#') or re.match(r'^\d+\.', next_line):
                                            break
                                    if list_items:
                                        rec_text = rec_text + ' ' + ', '.join(list_items[:5])
                            break

                    if rec_text and len(rec_text) > 20 and rec_text.lower() not in seen_recs:
                        seen_recs.add(rec_text.lower())

                        # Clean up markdown
                        rec_text = re.sub(r'\*\*', '', rec_text)  # Remove bold
                        rec_text = re.sub(r'__', '', rec_text)    # Remove underline
                        rec_text = re.sub(r'\s+', ' ', rec_text)  # Normalize whitespace

                        # Determine recommendation type based on action verb AND context
                        rec_lower = rec_text.lower()

                        # First check for specific action verbs
                        if any(word in rec_lower for word in ['pause', 'stop', 'cut', 'remove', 'exclude', 'immediately']):
                            rec_type = 'Pause Keyword'
                            # Prepend "PAUSE: " if not already present
                            if not rec_text.upper().startswith('PAUSE'):
                                rec_text = f"PAUSE: {rec_text}"
                        elif any(word in rec_lower for word in ['triple', 'increase budget', 'scale', 'expand', 'boost']):
                            rec_type = 'Scale Campaign'
                            # Prepend "SCALE UP: " if not already present
                            if not rec_text.upper().startswith('SCALE'):
                                rec_text = f"SCALE UP: {rec_text}"
                        elif any(word in rec_lower for word in ['budget', 'reallocate', 'shift', 'redirect']):
                            rec_type = 'Budget Adjustment'
                            if not rec_text.upper().startswith('BUDGET'):
                                rec_text = f"BUDGET SHIFT: {rec_text}"
                        elif any(word in rec_lower for word in ['reduce bid', 'lower bid', 'decrease cpc', 'adjust cpc']):
                            rec_type = 'Bid Adjustment'
                            if not rec_text.upper().startswith('BID'):
                                rec_text = f"BID ADJUSTMENT: {rec_text}"
                        elif any(word in rec_lower for word in ['add keyword', 'new keyword', 'expand keyword']):
                            rec_type = 'Add Keywords'
                            if not rec_text.upper().startswith('ADD'):
                                rec_text = f"ADD KEYWORDS: {rec_text}"
                        elif any(word in rec_lower for word in ['negative keyword', 'exclude term']):
                            rec_type = 'Negative Keywords'
                            if not rec_text.upper().startswith('NEGATIVE'):
                                rec_text = f"ADD NEGATIVE KEYWORDS: {rec_text}"
                        elif any(word in rec_lower for word in ['target', 'geographic', 'location', 'audience']):
                            rec_type = 'Targeting Update'
                            if not rec_text.upper().startswith('TARGET'):
                                rec_text = f"TARGETING: {rec_text}"
                        elif any(word in rec_lower for word in ['landing page', 'ad copy', 'creative', 'headline']):
                            rec_type = 'Creative Update'
                            if not rec_text.upper().startswith('CREATIVE'):
                                rec_text = f"CREATIVE: {rec_text}"
                        # Check for performance indicators that suggest action needed
                        elif '0 calls' in rec_lower or '0 conversions' in rec_lower:
                            rec_type = 'Pause Keyword'
                            rec_text = f"PAUSE: {rec_text} - Zero performance"
                        elif 'spent' in rec_lower and ('no calls' in rec_lower or '0 calls' in rec_lower):
                            rec_type = 'Pause Keyword'
                            rec_text = f"PAUSE: {rec_text}"
                        elif 'vob' in rec_lower or 'admit' in rec_lower or 'conversion' in rec_lower:
                            if any(word in rec_lower for word in ['generated', 'achieved', 'drove']):
                                rec_type = 'Scale Campaign'
                                rec_text = f"SCALE UP: {rec_text}"
                            else:
                                rec_type = 'Monitor Performance'
                                rec_text = f"MONITOR: {rec_text}"
                        else:
                            # Default to "Review" for unclear recommendations
                            rec_type = 'Review Required'
                            rec_text = f"REVIEW: {rec_text}"

                        # Get campaign info
                        target_campaign_id = campaign_id
                        target_campaign_name = None

                        if target_campaign_id:
                            campaign_query = text("SELECT campaign_name FROM campaign_performance WHERE campaign_id = :cid LIMIT 1")
                            result = db.execute(campaign_query, {'cid': target_campaign_id}).fetchone()
                            target_campaign_name = result[0] if result else None
                        elif campaign_ids and len(campaign_ids) > 0:
                            target_campaign_id = campaign_ids[0]
                            campaign_query = text("SELECT campaign_name FROM campaign_performance WHERE campaign_id = :cid LIMIT 1")
                            result = db.execute(campaign_query, {'cid': target_campaign_id}).fetchone()
                            target_campaign_name = result[0] if result else None

                        if target_campaign_id:
                            # Calculate confidence score from ML predictions
                            # Look for keyword mentions in the recommendation text
                            confidence = 0.75  # Default confidence
                            rec_text_lower = rec_text.lower()

                            # Check if any ML-analyzed keywords are mentioned
                            for keyword, ml_prob in ml_confidence_map.items():
                                if keyword in rec_text_lower:
                                    # Convert ML call_probability to confidence score
                                    # High probability (>0.7) = high confidence to scale
                                    # Low probability (<0.3) = high confidence to pause
                                    if ml_prob > 0.5:
                                        # Scale up recommendations
                                        confidence = min(0.95, 0.70 + (ml_prob * 0.25))
                                    else:
                                        # Pause recommendations - invert probability
                                        confidence = min(0.95, 0.70 + ((1 - ml_prob) * 0.25))
                                    break

                            # Boost confidence for high-priority action types
                            if rec_type in ['Pause Keyword', 'Budget Adjustment', 'Scale Campaign']:
                                confidence = min(0.95, confidence + 0.05)
                            # Even higher confidence for clear zero-performance cases
                            if '0 calls' in rec_text_lower or '0 conversions' in rec_text_lower:
                                confidence = min(0.95, confidence + 0.10)

                            # Categorize ad group cost
                            cost_category = categorize_recommendation_cost(
                                recommendation_data=None,  # Will be populated from context if needed
                                ad_group_name=target_campaign_name
                            )

                            # Check for conflicting recommendations in the last 30 days
                            conflict_result = RecommendationConflictChecker.check_conflicts(
                                db=db,
                                user_id=current_user.id,
                                campaign_id=target_campaign_id,
                                recommendation_type=rec_type,
                                recommendation_text=rec_text,
                                recommendation_data=None,
                                organization_id=ctx.org_id,
                            )

                            # Filter out recommendations with high-severity Google Ads conflicts
                            # If a keyword is already paused in Google Ads, don't recommend pausing it
                            should_skip = False
                            skip_reason = None

                            if conflict_result['has_conflict']:
                                logger.info(
                                    f"Recommendation conflict detected for user {current_user.id}, "
                                    f"campaign {target_campaign_id}: {conflict_result['message']} "
                                    f"(severity: {conflict_result['severity']})"
                                )

                                # Check if this is a high-severity Google Ads conflict for Pause Keyword
                                if rec_type == 'Pause Keyword' and conflict_result['severity'] == 'high':
                                    # Check if any conflicts are from Google Ads showing keyword already paused
                                    for conflict in conflict_result['conflicts']:
                                        if conflict.get('source') == 'google_ads':
                                            should_skip = True
                                            skip_reason = f"Keyword already paused in Google Ads: {conflict['matching_keywords']}"
                                            logger.info(f"Skipping pause recommendation - {skip_reason}")
                                            break

                            # Skip this recommendation if it has a blocking conflict
                            if should_skip:
                                logger.debug(f"Filtered out recommendation: {skip_reason}")
                                continue

                            # Save recommendation with source question
                            recommendation = RecommendationFeedback(
                                user_id=current_user.id,
                                conversation_id=request.context.get('conversation_id') if hasattr(request, 'context') and request.context else None,
                                message_id=request.context.get('message_id') if hasattr(request, 'context') and request.context else None,
                                campaign_id=target_campaign_id,
                                campaign_name=target_campaign_name,
                                source_question=request.question,  # Save the original question
                                recommendation_group_id=recommendation_group_id,
                                recommendation_type=rec_type,
                                recommendation_text=rec_text,
                                feedback_status='pending',
                                confidence_score=confidence,  # ML-informed confidence score
                                cost_category=cost_category  # Ad group cost category
                            )
                            db.add(recommendation)
                            recommendations_saved.append({
                                'type': rec_type,
                                'text': rec_text,
                                'confidence': confidence,
                                'cost_category': cost_category,
                                'has_conflict': conflict_result['has_conflict'],
                                'conflict_severity': conflict_result['severity'],
                                'conflict_message': conflict_result['message'] if conflict_result['has_conflict'] else None
                            })

                if recommendations_saved:
                    db.commit()
                    logger.info(f"Saved {len(recommendations_saved)} actionable recommendations for user {current_user.id}")

            except Exception as e:
                logger.error(f"Error saving recommendations: {e}")
                # Don't fail the request if recommendation saving fails
                db.rollback()

        # Calculate conflict statistics
        total_conflicts = sum(1 for rec in recommendations_saved if rec.get('has_conflict', False))
        high_severity_conflicts = sum(1 for rec in recommendations_saved if rec.get('conflict_severity') == 'high')

        return {
            "status": "success",
            "question": request.question,
            "answer": response_text,
            "data_sources": list(context_data.keys()),
            "campaign_id": campaign_id,
            "campaign_ids": campaign_ids,
            "recommendations_saved": len(recommendations_saved),
            "conflict_summary": {
                "total_recommendations": len(recommendations_saved),
                "recommendations_with_conflicts": total_conflicts,
                "high_severity_conflicts": high_severity_conflicts,
                "recommendations": recommendations_saved
            }
        }

    except Exception as e:
        logger.error(f"Error in chat analysis: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/model-info")
async def get_model_info(
    current_user: User = Depends(get_current_user)
):
    """
    Get information about the trained ML model

    Returns model metrics and feature importance
    """
    try:
        model = get_ml_model()

        return {
            "status": "loaded",
            "model_dir": model.model_dir,
            "num_features": len(model.feature_columns) if model.feature_columns else 0,
            "features": model.feature_columns if model.feature_columns else []
        }

    except HTTPException as e:
        return {
            "status": "not_trained",
            "message": str(e.detail)
        }
    except Exception as e:
        logger.error(f"Error getting model info: {e}")
        raise HTTPException(status_code=500, detail=str(e))
